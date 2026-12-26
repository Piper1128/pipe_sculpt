"""hreyfa_clip_core: hr.clip/1 parsing and the arithmetic that keys it in Blender.

The central test simulates Blender's pose composition (pose_b = pose_parent
L_parent^-1 L_b basis_b, L = bone.matrix_local) on a chain whose bones carry
arbitrary rest rolls, keys it with pose_basis/hips_location, and requires the
posed heads to equal s * M * (the clip's forward kinematics). It needs no bpy.
"""
import copy
import math
import random

import pytest

import hreyfa_clip_core as hc
import marv_import_core as mic


def _clip(frames=2, bones=("Hips", "Spine", "Chest")):
    return {
        "schema": "hr.clip/1", "unit": "mm", "up": "+Y", "forward": "+Z", "right": "+X",
        "name": "t", "fps": 30, "loop": True,
        "skeleton": {"schema": "marv.joints/1", "md5": "x"},
        "bones": list(bones),
        "root": [[0.0, 900.0 + f, 0.0] for f in range(frames)],
        "rotations": [[[1.0, 0.0, 0.0, 0.0] for _ in bones] for _ in range(frames)],
    }


def test_parse_accepts_a_minimal_clip():
    c = hc.parse_clip(_clip())
    assert c["bones"] == ["Hips", "Spine", "Chest"] and len(c["rotations"]) == 2


@pytest.mark.parametrize("mutate, phrase", [
    (lambda d: d.update(schema="hr.clip/2"), "schema"),
    (lambda d: d.pop("fps"), "missing 'fps'"),
    (lambda d: d.update(fps=0), "'fps'"),
    (lambda d: d.update(unit="cm"), "'unit'"),
    (lambda d: d.update(bones=["Hips", "Hips", "Chest"]), "twice"),
    (lambda d: d["root"].pop(), "one length"),
    (lambda d: d["rotations"][1].pop(), "one rotation per bone"),
    (lambda d: d["rotations"][0].__setitem__(1, [1.0, 0.1, 0.0, 0.0]), "unit quaternion"),
    (lambda d: d["rotations"][0].__setitem__(1, [True, 0, 0, 0]), "numbers"),
    (lambda d: d.update(skeleton={"schema": "marv.joints/1"}), "'skeleton'"),
])
def test_parse_refuses(mutate, phrase):
    d = _clip()
    mutate(d)
    with pytest.raises(hc.ClipError, match=phrase):
        hc.parse_clip(d)


def _rand_quat(rng):
    v = [rng.gauss(0, 1) for _ in range(4)]
    n = math.sqrt(sum(c * c for c in v))
    return tuple(c / n for c in v)


def test_matrix_quat_round_trip():
    rng = random.Random(7)
    for _ in range(200):
        q = _rand_quat(rng)
        q = q if q[0] >= 0 else tuple(-c for c in q)
        back = hc.matrix_to_quat(hc.quat_to_matrix(q))
        assert max(abs(a - b) for a, b in zip(q, back)) < 1e-12


def test_pose_basis_of_identity_is_identity_whatever_the_rest():
    m = mic.axis_matrix("+Y", "+Z", "+X")
    rng = random.Random(3)
    for _ in range(20):
        rest = hc.quat_to_matrix(_rand_quat(rng))
        b = hc.pose_basis((1.0, 0.0, 0.0, 0.0), m, rest)
        assert max(abs(a - e) for a, e in zip(b, (1.0, 0.0, 0.0, 0.0))) < 1e-12


# --- Blender's composition, simulated with 4x4 matrices ----------------------

def _m4(r, t):
    return [[r[0][0], r[0][1], r[0][2], t[0]], [r[1][0], r[1][1], r[1][2], t[1]],
            [r[2][0], r[2][1], r[2][2], t[2]], [0.0, 0.0, 0.0, 1.0]]


def _mm4(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _inv4(a):
    r = [[a[j][i] for j in range(3)] for i in range(3)]
    t = [-sum(r[i][k] * a[k][3] for k in range(3)) for i in range(3)]
    return _m4(r, t)


JOINTS = {  # a hip, two legs segments and a spine, Hreyfa's frame (mm)
    "Hips": {"parent": None, "center": (0.0, 903.0, 0.0)},
    "LeftUpperLeg": {"parent": "Hips", "center": (-80.0, 903.0, 0.0)},
    "LeftLowerLeg": {"parent": "LeftUpperLeg", "center": (-80.0, 491.0, 0.0)},
    "LeftFoot": {"parent": "LeftLowerLeg", "center": (-80.0, 73.0, 0.0)},
    "Spine": {"parent": "Hips", "center": (0.0, 1060.0, 0.0)},
    "Chest": {"parent": "Spine", "center": (0.0, 1250.0, 10.0)},
}


def _posed_heads(clip, frame, m, s, rests):
    """Key the frame with hreyfa_clip_core and pose it as Blender would."""
    local = dict(zip(clip["bones"], clip["rotations"][frame]))
    L = {n: _m4(rests[n], tuple(s * c for c in hc._apply(m, j["center"]))) for n, j in JOINTS.items()}
    pose = {}

    def solve(n):
        if n in pose:
            return
        q = local.get(n, (1.0, 0.0, 0.0, 0.0))
        basis_r = hc.quat_to_matrix(hc.pose_basis(q, m, rests[n]))
        p = JOINTS[n]["parent"]
        if p is None:
            loc = hc.hips_location(clip["root"][frame], JOINTS[n]["center"], m, s, rests[n])
            pose[n] = _mm4(L[n], _m4(basis_r, loc))  # parent = the unposed root bone
            return
        solve(p)
        pose[n] = _mm4(_mm4(_mm4(pose[p], _inv4(L[p])), L[n]), _m4(basis_r, (0.0, 0.0, 0.0)))

    for n in JOINTS:
        solve(n)
    return {n: (pose[n][0][3], pose[n][1][3], pose[n][2][3]) for n in JOINTS}


def _random_clip(rng, frames=4):
    bones = ["Hips", "LeftUpperLeg", "LeftLowerLeg", "Spine", "Chest"]  # LeftFoot not named
    d = _clip(frames, bones)
    d["root"] = [[rng.uniform(-300, 300), rng.uniform(100, 900), rng.uniform(-300, 300)]
                 for _ in range(frames)]
    d["rotations"] = [[list(_rand_quat(rng)) for _ in bones] for _ in range(frames)]
    return hc.parse_clip(d)


def test_keyed_pose_reproduces_the_clips_forward_kinematics():
    rng = random.Random(11)
    m = mic.axis_matrix("+Y", "+Z", "+X")     # Unity's frame: det -1
    s = 0.001
    rests = {n: hc.quat_to_matrix(_rand_quat(rng)) for n in JOINTS}  # arbitrary bone rolls
    clip = _random_clip(rng)
    worst = 0.0
    for f in range(len(clip["rotations"])):
        truth = hc.forward_positions(JOINTS, clip, f)
        got = _posed_heads(clip, f, m, s, rests)
        for n in JOINTS:
            want = tuple(s * c for c in hc._apply(m, truth[n]))
            worst = max(worst, max(abs(a - b) for a, b in zip(got[n], want)))
    assert worst < 1e-9, worst


def test_forward_positions_rest_is_the_joint_centres():
    d = _clip(1, ["Hips"])
    d["root"] = [[0.0, 903.0, 0.0]]
    pos = hc.forward_positions(JOINTS, hc.parse_clip(d), 0)
    for n, j in JOINTS.items():
        assert max(abs(a - b) for a, b in zip(pos[n], j["center"])) < 1e-12


def test_forward_positions_turns_the_child_about_its_parent():
    # Hips +90 deg about +X (w = x = sqrt(1/2)) takes +Y to +Z: the spine, 157 mm
    # above the hips at rest, ends 157 mm in front of them.
    d = _clip(1, ["Hips"])
    d["root"] = [[0.0, 903.0, 0.0]]
    h = math.sqrt(0.5)
    d["rotations"] = [[[h, h, 0.0, 0.0]]]
    pos = hc.forward_positions(JOINTS, hc.parse_clip(d), 0)
    assert pos["Spine"] == pytest.approx((0.0, 903.0, 157.0), abs=1e-9)


# --- props (Hreyfa 7098436): hand-held objects as top-level bones -------------

def _with_props(frames=2):
    d = _clip(frames)
    d["props"] = [{"name": "Prop_Musket", "frames": [[[100.0, 900.0, 250.0], [1.0, 0.0, 0.0, 0.0]] for _ in range(frames)]}]
    return d


def test_parse_reads_props_and_defaults_to_none():
    assert hc.parse_clip(_clip())["props"] == []
    c = hc.parse_clip(_with_props())
    assert c["props"][0]["name"] == "Prop_Musket" and c["props"][0]["position"][1] == (100.0, 900.0, 250.0)


@pytest.mark.parametrize("mutate, phrase", [
    (lambda d: d.update(props={}), "must be a list"),
    (lambda d: d["props"][0].update(name="Hips"), "bone's or another prop's"),
    (lambda d: d["props"].append(copy.deepcopy(d["props"][0])), "bone's or another prop's"),
    (lambda d: d["props"][0]["frames"].pop(), "frames, the clip"),
    (lambda d: d["props"][0]["frames"][0].pop(), r"\[\[x, y, z\]"),
    (lambda d: d["props"][0]["frames"][0].__setitem__(1, [1.0, 0.2, 0.0, 0.0]), "unit quaternion"),
])
def test_parse_refuses_props(mutate, phrase):
    d = _with_props()
    mutate(d)
    with pytest.raises(hc.ClipError, match=phrase):
        hc.parse_clip(d)


def test_prop_pose_places_the_props_own_points():
    """Blender's pose of a parentless bone with identity rest is its basis:
    world = (R_basis, location). A point x in the prop's axes, put in the
    bone's frame as s*M*x, must land at s*M*(clip's prop_point)."""
    rng = random.Random(5)
    s = 0.001
    for m in (mic.axis_matrix("+Y", "+Z", "+X"), mic.axis_matrix("+Z", "-Y", "-X")):
        for _ in range(20):
            q = _rand_quat(rng)
            p = (rng.uniform(-500, 500), rng.uniform(0, 1800), rng.uniform(-500, 500))
            prop = {"position": [p], "rotation": [q]}
            loc, basis = hc.prop_pose(p, q, m, s)
            for x in ((0.0, 0.0, 0.0), (0.0, 0.0, 1000.0), (37.0, -12.0, 400.0)):
                bx = tuple(s * c for c in hc._apply(m, x))
                got = tuple(loc[i] + hc._apply(hc.quat_to_matrix(basis), bx)[i] for i in range(3))
                want = tuple(s * c for c in hc._apply(m, hc.prop_point(prop, 0, x)))
                assert max(abs(a - b) for a, b in zip(got, want)) < 1e-12
