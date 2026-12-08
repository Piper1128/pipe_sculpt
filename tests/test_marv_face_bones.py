"""tools/marv_face.py's face bones without Blender (Marv lab H077): the mouth's parts read
back from face_core's OBJ, and the jaw's weight field. Each check has its control."""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

import face_core as fc  # noqa: E402
import marv_face as mf  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), "data", "marv_face_female_p0_cranium.json")


def _lower_at(chain, x):
    """y of chain (points) at x, linear between the points sorted by x, held at the ends."""
    c = sorted(chain)
    if x <= c[0][0]:
        return c[0][1]
    for a, b in zip(c, c[1:]):
        if x <= b[0]:
            t = 0.0 if b[0] == a[0] else (x - a[0]) / (b[0] - a[0])
            return a[1] + t * (b[1] - a[1])
    return c[-1][1]


def test_face_parts_split_the_lips_at_their_corners(tmp_path):
    with open(DATA, encoding="utf-8") as fh:
        face = json.load(fh)
    m, _ = fc.build_head(face)
    obj = tmp_path / "head.obj"
    fc.write_obj(m, str(obj))
    verts, tags = mf.read_obj_marv(obj.read_text(encoding="utf-8"))
    assert set(tags) == set(fc.OBJ_TAGS)
    parts = mf.face_parts(verts, tags)
    up = [verts[i] for i, p in enumerate(parts) if p == mf.PART_UPPER_LIP]
    lo = [verts[i] for i, p in enumerate(parts) if p == mf.PART_LOWER_LIP]
    assert parts.count(mf.PART_CORNER) == 2 and up and lo
    # each lip mirrors onto itself and the corners onto each other (Marv lab H088: on the
    # two-pass head the lateral-most point lies 2 vertices into the lower lip, so the
    # halves need not have as many vertices: 21 / 17)
    def mirrored(pts):
        return all(min(abs(-p[0] - q[0]) + abs(p[1] - q[1]) + abs(p[2] - q[2]) for q in pts) < 1e-4 for p in pts)
    cs = [verts[i] for i, p in enumerate(parts) if p == mf.PART_CORNER]
    assert mirrored(up) and mirrored(lo) and mirrored(cs)
    # at each x the upper lip is over the lower (H087: with ICT-FaceKit's mouth corners the
    # upper lip near a corner lies 0.33 mm under the lower lip's middle, so the lips' y
    # ranges overlap; the split is still right where it is compared at the same x)
    assert all(p[1] > _lower_at(lo, p[0]) - 1e-9 for p in up)
    assert not all(p[1] > _lower_at(up, p[0]) - 1e-9 for p in lo)   # the control: swapped, red
    # the control: without the corners' split the halves are one loop, not two lips
    lip = tags["lip_line"]
    assert len(up) + len(lo) + 2 == len(lip)


def test_jaw_weight_takes_the_chin_not_the_lip_above_nor_the_neck():
    jaw, corner, throat_z = (0.0, 0.0, 10.0), (0.0, -50.0, 90.0), 56.0
    chin = (0.0, -95.0, 76.0)          # under the plane, in front of the throat
    above = (0.0, -40.0, 92.0)         # over the corners' line in front
    neck = (0.0, -100.0, 40.0)         # behind the throat
    behind = (0.0, -60.0, -5.0)        # behind the jaw joint
    assert mf.jaw_weight(chin, jaw, corner, throat_z) == 1.0
    assert mf.jaw_weight(above, jaw, corner, throat_z) == 0.0
    assert mf.jaw_weight(neck, jaw, corner, throat_z) == 0.0
    assert mf.jaw_weight(behind, jaw, corner, throat_z) == 0.0
    # the control: H077's first fade, by height over the throat, takes the chin
    throat_y = -97.0
    assert min(1.0, max(0.0, (chin[1] - throat_y) / mf.JAW_FADE_MM)) > 0.0
    assert min(1.0, max(0.0, (-99.0 - throat_y) / mf.JAW_FADE_MM)) == 0.0


JOINTS = os.path.join(os.path.dirname(__file__), "data", "marv_face_female_p12_joints.json")


def test_lids_lay_the_eye_holes_on_the_eyeballs():
    """Marv lab H078: every rim vertex on the eyeball's sphere plus the gap, no head vertex
    inside it; with lids=False (the control) the rim stands off it."""
    with open(JOINTS, encoding="utf-8") as fh:
        face = json.load(fh)
    joints = {j["name"]: j for j in face["joints"]}
    for lids in (True, False):
        m, r = fc.build_head(face, lids=lids)
        for side, name in (("left", "LeftEye"), ("right", "RightEye")):
            c = joints[name]["center"]
            rad = fc.math.dist(c, joints[name]["tail"]) + fc.LID_GAP_MM
            rim = fc._loop_now(m, m.tags["eye_hole_" + side])
            off = max(abs(fc.math.dist(m.verts[v], c) - rad) for v in rim)
            inside = sum(1 for p in m.verts if fc.math.dist(p, c) < rad - 1e-6)
            if lids:
                assert off < 1e-6 and inside == 0
                assert r["flipped_faces_lids"] == 0
            else:
                assert off > 1.0 or inside > 0


def test_solve_harmonic_spreads_the_step_between_the_fixed():
    # a path 0..9: 0 fixed at vertex 0, 1 at vertex 9, the rest solved -> a straight ramp
    nb = [[j for j in (i - 1, i + 1) if 0 <= j < 10] for i in range(10)]
    w, sweeps = mf.solve_harmonic({0: 0.0, 9: 1.0}, list(range(1, 9)), nb, tol=1e-9)
    assert w[0] == 0.0 and w[9] == 1.0 and sweeps < 5000
    assert max(abs(w[i] - i / 9.0) for i in range(10)) < 1e-6
    # the control: everything fixed (H077's step) keeps the step
    step = {i: (0.0 if i < 5 else 1.0) for i in range(10)}
    w0, _ = mf.solve_harmonic(step, [], nb)
    assert max(abs(w0[i + 1] - w0[i]) for i in range(9)) == 1.0


def test_jaw_plane_d_is_positive_above():
    jaw, corner = (0.0, 0.0, 10.0), (0.0, -50.0, 90.0)
    assert mf.jaw_plane_d((0.0, 0.0, 90.0), jaw, corner) > 0.0
    assert mf.jaw_plane_d((0.0, -95.0, 76.0), jaw, corner) < 0.0
    assert abs(mf.jaw_plane_d(corner, jaw, corner)) < 1e-12


def test_jaw_weights_fix_one_only_on_the_chin():
    """Marv lab H084: with chin_z the 1 under the plane holds only at z >= chin_z; a vertex
    under the plane between the throat and the chin is solved. Without it (the control,
    H080's rule) that vertex is fixed 1."""
    jaw, corner, throat_z = (0.0, 0.0, 10.0), (0.0, -50.0, 90.0), 40.0
    # a strip under the jaw from the throat (z 41) to the chin (z 80), at one height
    pm = [(0.0, -110.0, 41.0 + 3.0 * k) for k in range(14)]
    nb = [[j for j in (i - 1, i + 1) if 0 <= j < len(pm)] for i in range(len(pm))]
    parts = [0] * len(pm)
    # two lips far above, unconnected: the mouth's box is theirs
    pm += [(0.0, -45.0, 92.0), (0.0, -55.0, 91.0)]
    parts += [mf.PART_UPPER_LIP, mf.PART_LOWER_LIP]
    nb += [[], []]
    head = list(range(len(pm)))
    mid = 6                                     # z 59, under the plane, behind the chin
    assert mf.jaw_plane_d(pm[mid], jaw, corner) <= -mf.JAW_FREE_MM
    w_old, _, _ = mf.jaw_weights(pm, parts, head, nb, jaw, corner, throat_z)
    w_new, _, _ = mf.jaw_weights(pm, parts, head, nb, jaw, corner, throat_z, chin_z=74.0)
    assert w_old[mid] == 1.0
    assert 0.0 < w_new[mid] < 1.0
    assert w_new[13] == 1.0                     # z 80 >= chin_z: the chin, fixed 1


def test_jaw_weights_take_the_menton_a_hair_behind_its_landmark():
    """Marv lab H085: the menton vertex, fitted to the landmark and stored in float32, may lie
    a hair behind chin_z; it is still the chin's, fixed 1. With no margin (H084) it was not."""
    jaw, corner, throat_z, chin_z = (0.0, 0.0, 10.0), (0.0, -50.0, 90.0), 40.0, 74.0
    pm = [(0.0, -110.0, 41.0 + 3.0 * k) for k in range(11)] + [(0.0, -110.0, chin_z - 1e-5)]
    nb = [[j for j in (i - 1, i + 1) if 0 <= j < len(pm)] for i in range(len(pm))]
    parts = [0] * len(pm)
    pm += [(0.0, -45.0, 92.0), (0.0, -55.0, 91.0)]
    parts += [mf.PART_UPPER_LIP, mf.PART_LOWER_LIP]
    nb += [[], []]
    head = list(range(len(pm)))
    w, _, _ = mf.jaw_weights(pm, parts, head, nb, jaw, corner, throat_z, chin_z=chin_z)
    assert w[11] == 1.0


def test_jaw_weights_open_lips_take_the_whole_lower_lip():
    """Marv lab H092 (ICT-FaceKit's open mouth): open_lips fixes the lower lip 1 and the upper
    lip 0 before the mouth's box, and the box's plane rule is not used, so the lower lip's
    skin is solved against its border. The control (H080's box): the border inside the box
    takes the plane rule, under 1 near the plane."""
    jaw, corner, throat_z = (0.0, 0.0, 10.0), (0.0, -50.0, 90.0), 40.0
    # upper lip border, lower lip border, lower lip skin (inside the mouth's box), chin
    pm = [(0.0, -48.0, 92.0), (0.0, -52.0, 92.0), (0.0, -54.5, 92.0), (0.0, -80.0, 88.0)]
    parts = [mf.PART_UPPER_LIP, mf.PART_LOWER_LIP, 0, 0]
    nb = [[1], [0, 2], [1, 3], [2]]
    head = list(range(len(pm)))
    w_box, _, _ = mf.jaw_weights(pm, parts, head, nb, jaw, corner, throat_z, chin_z=80.0)
    w_open, _, _ = mf.jaw_weights(pm, parts, head, nb, jaw, corner, throat_z, chin_z=80.0,
                                  open_lips=True)
    assert w_open[0] == 0.0 and w_open[1] == 1.0 and w_open[2] > 0.99
    assert w_box[1] < 1.0 and w_box[2] < 0.99
