"""face_shapes_core: Apple's ARKit 52 on the quad head, without Blender (Marv lab H081).
The female head with joints (H077's fixture); the jaw's weights solved as weight_face does.
Each check has its control, run in the same test."""
from __future__ import annotations

import json
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

import face_core as fc  # noqa: E402
import face_shapes_core as fs  # noqa: E402
import marv_face as mf  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), "data", "marv_face_female_p12_joints.json")


@pytest.fixture(scope="module")
def head(tmp_path_factory):
    with open(DATA, encoding="utf-8") as fh:
        face = json.load(fh)
    m, _ = fc.build_head(face)
    obj = tmp_path_factory.mktemp("h081") / "head.obj"
    fc.write_obj(m, str(obj))
    text = obj.read_text(encoding="utf-8")
    v, tags = mf.read_obj_marv(text)
    faces = [[int(t) - 1 for t in line.split()[1:]] for line in text.splitlines() if line.startswith("f ")]
    parts = mf.face_parts(v, tags)
    tv, tf = fs.tongue(v, parts, face)
    n = len(v)
    j = {b["name"]: b for b in face["joints"]}
    cs = [v[i] for i in range(n) if parts[i] == mf.PART_CORNER]
    corner = [(cs[0][k] + cs[1][k]) / 2 for k in range(3)]
    jw, _, _ = mf.jaw_weights(v, parts, list(range(n)), fs.neighbours(n, faces), j["Jaw"]["center"],
                              corner, face["neck"]["throat"][2])
    V = list(v) + list(tv)
    F = faces + [[n + k for k in f] for f in tf]
    P = list(parts) + [fs.PART_TONGUE] * len(tv)
    W = [jw[i] for i in range(n)] + [1.0] * len(tv)
    return {"face": face, "V": V, "F": F, "P": P, "W": W, "n": n,
            "sh": fs.shapes(V, F, P, W, face)}


def posed(h, *ws):
    out = [list(p) for p in h["V"]]
    for name, w in ws:
        for i, d in h["sh"][name].items():
            for k in range(3):
                out[i][k] += w * d[k]
    return out


def test_the_52_names_are_apples_and_each_moves_a_vertex_1_mm(head):
    assert list(head["sh"]) == list(fs.ARKIT_52) and len(set(fs.ARKIT_52)) == 52
    moved = fs.max_move(head["sh"])
    assert min(moved.values()) >= 1.0, {k: v for k, v in moved.items() if v < 1.0}


def test_every_pair_mirrors_in_x_and_the_sabotage_is_seen(head):
    mmap = fs.mirror_map(head["V"])
    assert len(mmap) == len(head["V"])
    err = fs.mirror_error(head["sh"], mmap)
    assert max(err.values()) <= 1e-4, err
    # the control: one Left rule built with the Right side's sign
    bad = fs.shapes(head["V"], head["F"], head["P"], head["W"], head["face"], sabotage_mirror="mouthSmileLeft")
    assert fs.mirror_error(bad, mmap)["mouthSmile"] > 1.0


def test_blink_closes_the_eye_and_half_a_blink_does_not(head):
    f = fs._Face(head["V"], head["F"], head["P"], head["W"], head["face"])
    for nm, s in fs.SIDES:
        u, l = f.rim_middle(s, True), f.rim_middle(s, False)
        assert math.dist(*(posed(head, ("eyeBlink" + nm, 1.0))[i] for i in (u, l))) <= 1.0
        assert math.dist(*(posed(head, ("eyeBlink" + nm, 0.5))[i] for i in (u, l))) > 1.0


def test_blink_shuts_the_lids_at_the_eyes_centre(head):
    # H087: the lids' edges meet where the eye is and along the whole opening, not only
    # at the rim's middle vertices
    f = fs._Face(head["V"], head["F"], head["P"], head["W"], head["face"])
    for nm, s in fs.SIDES:
        rest = f.lid_gap_at_centre(s, lambda i: head["V"][i])
        X = posed(head, ("eyeBlink" + nm, 1.0))
        assert rest > 5.0
        assert f.lid_gap_at_centre(s, lambda i: X[i]) <= 0.5
        assert f.lid_gap_max(s, lambda i: X[i]) <= 1.0
        # the control: nine tenths of a blink leaves the eye open
        X9 = posed(head, ("eyeBlink" + nm, 0.9))
        assert f.lid_gap_at_centre(s, lambda i: X9[i]) > 0.5
        up, lo = f.rim_chains(s)
        assert up[0] == lo[0] and up[-1] == lo[-1] and not set(up[1:-1]) & set(lo[1:-1])


def test_jaw_open_drops_the_menton_and_mouth_close_seals_the_lips(head):
    lm = {x["name"]: x["at"] for x in head["face"]["landmarks"]}
    n = head["n"]
    ment = min(range(n), key=lambda i: math.dist(head["V"][i], lm["menton"]))
    X = posed(head, ("jawOpen", 1.0))
    assert X[ment][1] < head["V"][ment][1] - 10.0  # down: the opening way (errata 0013)
    assert math.dist(X[ment], head["V"][ment]) >= 20.0
    f = fs._Face(head["V"], head["F"], head["P"], head["W"], head["face"])
    U = min(f.upper, key=lambda i: abs(head["V"][i][0]))
    L = min(f.lower, key=lambda i: abs(head["V"][i][0]))
    Xc = posed(head, ("jawOpen", 1.0), ("mouthClose", 1.0))
    assert math.dist(Xc[U], Xc[L]) <= 1.0
    # the control: jawOpen alone leaves them apart
    assert math.dist(X[U], X[L]) > 10.0


def test_the_tongue_comes_out_past_the_lower_lip(head):
    f = fs._Face(head["V"], head["F"], head["P"], head["W"], head["face"])
    L = min(f.lower, key=lambda i: abs(head["V"][i][0]))
    z_lip = head["V"][L][2]
    assert max(head["V"][i][2] for i in f.tongue) < z_lip  # at rest behind the lips
    X = posed(head, ("tongueOut", 1.0))
    assert max(X[i][2] for i in f.tongue) > z_lip


def test_left_is_the_faces_own_left(head):
    """Apple's Left is the face's left, Marv's x < 0: mouthLeft moves the lips to -x,
    jawLeft the chin to -x, eyeBlinkLeft only the eye at x < 0."""
    sh = head["sh"]
    assert all(d[0] < 0 for d in sh["mouthLeft"].values())
    lm = {x["name"]: x["at"] for x in head["face"]["landmarks"]}
    ment = min(range(head["n"]), key=lambda i: math.dist(head["V"][i], lm["menton"]))
    assert sh["jawLeft"][ment][0] < 0
    assert all(head["V"][i][0] < 0 for i in sh["eyeBlinkLeft"])


def test_tongue_out_moves_the_tip_and_keeps_the_root():
    """H098: tongueOut alone (made for ICT's head, which has none): the tip TONGUE_OUT_MM
    forward, the root still. Control: an empty tongue moves nothing."""
    class F:
        v = [[0.0, 0.0, 10.0], [0.0, 0.0, 30.0], [0.0, 0.0, 20.0]]
        tongue = [0, 1, 2]
    d = fs.tongue_out(F)
    assert d[0] == (0.0, 0.0, 0.0) and d[1][2] == fs.TONGUE_OUT_MM and 0 < d[2][2] < fs.TONGUE_OUT_MM
    F.tongue = []
    assert fs.tongue_out(F) == {}


def test_the_neck_opening_is_the_longest_border():
    """H100: marv_face.neck_opening_of picks the head's neck opening, not an eye's hole: a tube
    open at both ends, the lower ring 8 vertices, the upper 4 (seen red: taking the shortest)."""
    lo = list(range(8))
    hi = [8, 9, 10, 11]
    faces = [[lo[2 * i], lo[2 * i + 1], hi[(i + 1) % 4], hi[i]] for i in range(4)]
    faces += [[lo[2 * i + 1], lo[(2 * i + 2) % 8], hi[(i + 1) % 4]] for i in range(4)]
    assert mf.neck_opening_of(faces) == set(lo)
