"""face_ref_core: the face between Marv's landmarks laid on ICT-FaceKit's head (Marv lab H086).

Each check has a control that must fail beside it. The fixture is the one test_face_core
uses (mv-cli face, female, pose 0).
"""
from __future__ import annotations

import json
import math
import os

import pytest

import face_core as fc
import face_ref_core as fr

DATA = os.path.join(os.path.dirname(__file__), "data", "marv_face_female_p0.json")


@pytest.fixture(scope="module")
def face():
    with open(DATA, encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture(scope="module")
def heads(face):
    return fc.build_head(face), fc.build_head(face, reference=False)


def test_reference_data_is_ict_cut_and_licensed():
    ref = fr.load_reference()
    assert len(ref["verts"]) == 11248 and len(ref["faces"]) == 11144 and ref["face_polygons"] == 9230
    with open(os.path.join(fr.REF_DIR, "LICENSE"), encoding="utf-8") as fh:
        text = fh.read()
    assert "MIT License" in text and "USC Institute for Creative Technologies" in text
    # mirrored into Marv's frame: the subject's left pupil at -x
    assert ref["landmarks"]["pupil_left"][0] < 0 < ref["landmarks"]["pupil_right"][0]


def test_reference_loops_are_the_mouth_and_the_eyes():
    ref = fr.load_reference()
    rl = fr.reference_loops(ref)
    v = ref["verts"]
    cx = lambda lp: sum(v[i][0] for i in lp) / len(lp)
    assert abs(cx(rl["lip_line"])) < 1e-6
    assert cx(rl["eye_hole_left"]) < -20 and cx(rl["eye_hole_right"]) > 20
    assert len(rl["outer"]) > max(len(rl[k]) for k in ("lip_line", "eye_hole_left", "eye_hole_right"))


def test_loop_rays_mirror_with_the_loop():
    loop = [[30 + 10 * math.cos(a) + 2 * math.sin(3 * a), 5 * math.sin(a), 0.0]
            for a in (2 * math.pi * k / 23 for k in range(23))]
    mirrored = [[-p[0], p[1], p[2]] for p in reversed(loop)]
    a, b = fr.loop_rays(loop), fr.loop_rays(mirrored)
    k = fr.LOOP_RAYS
    # the ray at angle j on one is the ray at angle pi - j on the other
    worst = max(math.dist(a[j], [-b[(k // 2 - j) % k][0], b[(k // 2 - j) % k][1], 0.0]) for j in range(k))
    assert worst < 1e-9


def test_surface_along_finds_the_plane_in_front():
    verts = [[-50, -50, 10], [50, -50, 10], [50, 50, 10], [-50, 50, 10]]
    s = fr.Surface(verts, [[0, 1, 2, 3]])
    q, fi, t = s.along([3.0, 4.0, 0.0], [0.0, 0.0, 1.0])
    assert fi == 0 and abs(t - 10.0) < 1e-9 and abs(q[2] - 10.0) < 1e-9
    # control: facing away (normal outside NORMAL_COS) it is not taken
    assert s.along([3.0, 4.0, 0.0], [0.0, 0.0, -1.0]) is None


def test_reference_moves_the_cheeks_and_not_the_landmarks(heads):
    (m, r), (m0, r0) = heads
    assert r["reference"] is not None and r0["reference"] is None
    lm, lm0 = fc.landmark_points(m), fc.landmark_points(m0)
    moved = {k: math.dist(lm[k], lm0[k]) for k in lm if not k.startswith("pupil_")}
    assert max(moved.values()) < 1e-6
    # the cheeks: vertices in front of the tragia, beside the nose, between the eyes and the chin
    py, my = lm["pupil_left"][1], lm["menton"][1]
    cheek = [i for i, p in enumerate(m0.verts[:len(m.verts)])
             if 25 < abs(p[0]) < 60 and my + 25 < p[1] < py - 10 and p[2] > lm["sellion"][2] - 60]
    out = sum(m.verts[i][2] - m0.verts[i][2] for i in cheek) / len(cheek)
    assert out > 3.0   # forward: the template's cheeks lay too deep (2026-12-08 comparison)


def test_reference_keeps_the_arcs(heads):
    (_, r), (_, r0) = heads
    t = r["targets"]
    assert abs(r["head_circumference_mm"] / t["head_circumference"] - 1) < 0.01
    assert abs(r["chin_arc_mm"] / t["bitragion_chin_arc"] - 1) < 0.03
    # turned faces are reported, not judged (the nose wedge turns its underside by design,
    # Marv lab H086); the mesh stays consistently wound
    assert r["inconsistent_edges"] == 0


def test_pupils_stay_over_the_eye_holes(heads):
    """The pupil landmark is its eye hole's centre; laid on the reference's lid opening it
    sits behind the cornea (anatomy, not a miss), so only x and y are held."""
    (_, r), _ = heads
    assert max(r["pupil_xy_error_after_reference_mm"].values()) < 2.0   # H086 (2)


def test_overlapping_faces_finds_two_quads_through_each_other():
    # H087: a quad in z = 0 and one standing through it in x = 0
    verts = [[-5, -5, 0], [5, -5, 0], [5, 5, 0], [-5, 5, 0],
             [0, -2, -3], [0, 2, -3], [0, 2, 3], [0, -2, 3],
             [20, -2, -3], [20, 2, -3], [20, 2, 3], [20, -2, 3]]
    faces = [[0, 1, 2, 3], [4, 5, 6, 7], [8, 9, 10, 11]]
    assert fr.overlapping_faces(verts, faces, [0, 1, 2]) == [(0, 1)]
    # the control: the standing quad moved out to x = 20 is the third, which misses
    assert fr.overlapping_faces(verts, faces, [0, 2]) == []


def test_chain_pairs_keep_every_loop_vertex_and_land_on_the_other_loop():
    src = [[30 + 10 * math.cos(a), 5 * math.sin(a), 0.0] for a in (2 * math.pi * k / 12 for k in range(12))]
    dst = [[31 + 14 * math.cos(a) + 2 * math.sin(3 * a), 1 + 4 * math.sin(a), 0.0]
           for a in (2 * math.pi * k / 40 for k in range(40))]
    a, b = fr.chain_pairs(src, dst)
    assert a == src and len(b) == len(src)
    # every target lies on a segment of dst
    def on_loop(p):
        return min(math.dist(p, [q[0] + t * (r[0] - q[0]), q[1] + t * (r[1] - q[1]), 0.0])
                   for q, r in zip(dst, dst[1:] + dst[:1]) for t in [k / 200 for k in range(201)])
    assert max(on_loop(p) for p in b) < 0.1


def test_the_eye_holes_stay_marvs_and_the_laid_skin_does_not_pass_through_itself(heads):
    (_, r), _ = heads
    ref = r["reference"]
    assert not fr.EYE_LOOPS_FROM_REFERENCE   # H087: the reference's eyeballs are 30 mm, Marv's 24
    assert ref["overlap_back_off"][-1] == 0


def test_lip_contact_ring_is_where_the_reference_lips_meet():
    # H090: ICT's lip border lies inside the mouth, 9 mm between the lips at the midline;
    # rings further out the lips meet (about 1 mm, 2026-12-08 sections) and then part
    # again over their fronts. Control: searched only 3 rings out, the gap stays wide.
    ref = fr.load_reference()
    faces = ref["faces"][:ref["face_polygons"]]
    border = fr.reference_loops(ref)["lip_line"]
    k, ring, cut, gaps = fr.lip_contact_ring(ref["verts"], faces, border)
    assert gaps[0] > 5.0
    assert gaps[k - 1] < 1.5
    assert len(ring) == len(border)
    assert gaps[-1] > gaps[k - 1] + 5.0      # parted again over the fronts
    k3, _, _, g3 = fr.lip_contact_ring(ref["verts"], faces, border, max_rings=3)
    assert g3[k3 - 1] > 3.0


def test_folded_faces_finds_a_quad_turned_over_its_neighbour():
    flat = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [2, 0, 0], [2, 1, 0]]
    faces = [[0, 1, 2, 3], [1, 4, 5, 2]]
    assert fr.folded_faces(flat, faces) == []
    folded = [list(p) for p in flat]
    folded[4] = [0.2, 0, 0.3]       # the second quad turned back over the first, past 90 degrees
    folded[5] = [0.2, 1, 0.3]
    assert fr.folded_faces(folded, faces) == [0, 1]
    bent = [list(p) for p in flat]
    bent[4] = [1.5, 0, 0.8]         # bent 58 degrees: not a fold
    bent[5] = [1.5, 1, 0.8]
    assert fr.folded_faces(bent, faces) == []


def test_chain_pairs_by_length_pair_halves_corner_to_corner():
    # H090: a wavy, non-star loop (upper and lower half cross in front view) still pairs.
    import math as _m
    src = [[_m.cos(a) * 20, _m.sin(a) * 4, 0.0] for a in [2 * _m.pi * k / 24 for k in range(24)]]
    dst = []
    for k in range(40):
        t = k / 20 if k <= 20 else (40 - k) / 20
        x = -25 + 50 * t
        y = (0.4 if k <= 20 else -0.4) + 1.2 * _m.sin(t * 9)   # halves cross: rays from the centre miss
        dst.append([x, y, 1.0])
    with pytest.raises(ValueError):
        fr.chain_pairs(src, dst)
    s, d = fr.chain_pairs_by_length(src, dst)
    assert len(s) == len(src)
    corner = max(range(len(s)), key=lambda i: s[i][0])
    assert abs(d[corner][0] - 25) < 1e-9
    top = max(range(len(s)), key=lambda i: s[i][1])     # the upper middle onto the upper half's middle
    assert abs(d[top][0]) < 2.5 and d[top][1] > -0.8
