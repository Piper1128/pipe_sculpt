"""face_ict_core: ICT-FaceKit's head carried onto Marv's measures (Marv lab H091).

Each check has a control that must fail beside it. Fixture: mv-cli face, female, with cranium,
neck and joints (copied from Marv lab H090's run).
"""
from __future__ import annotations

import json
import math
import os

import pytest

import face_ict_core as fi
import face_ref_core as fr

DATA = os.path.join(os.path.dirname(__file__), "data", "marv_face_female_ict.json")


@pytest.fixture(scope="module")
def face():
    with open(DATA, encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture(scope="module")
def ref():
    return fr.load_reference(obj=fi.REF_OBJ)


def _err(r, name):
    t = r["targets"][name]
    return r[{"head_circumference": "head_circumference_mm", "bitragion_chin_arc": "chin_arc_mm",
              "bitragion_submandibular_arc": "submandibular_arc_mm"}[name]] / t - 1.0


def test_picks_are_the_rules_vertices(ref):
    # the rules' picks on ICT as read 2026-12-08 (H091 development); a change in a rule shows here
    ids = fi.picks(ref)
    assert (ids["back"], ids["nape"], ids["throat"]) == (10270, 10853, 1598)
    assert (ids["ear_rim_right"], ids["ear_top_right"], ids["ear_bottom_right"]) == (7620, 7571, 7486)
    assert (ids["ear_rim_left"], ids["ear_top_left"], ids["ear_bottom_left"]) == (6893, 6844, 6759)
    v = ref["verts"]
    for k in ids:                       # every pick mirrors its partner
        if k.endswith("_right"):
            a, b = v[ids[k]], v[ids[k[:-6] + "_left"]]
            assert math.dist([-a[0], a[1], a[2]], b) < 1e-6


def test_measures_hold_and_the_seven_pairs_alone_miss_them(face, ref):
    _, _, r = fi.build(face, ref=ref)
    assert abs(_err(r, "head_circumference")) <= 0.01
    assert abs(_err(r, "bitragion_chin_arc")) <= 0.03
    assert abs(_err(r, "bitragion_submandibular_arc")) <= 0.05
    face_lm = ("vertex", "menton", "sellion", "pupil_left", "pupil_right", "zygion_left", "zygion_right")
    # the spline passes through them; the cranium's scale reaches the
    # zygia (0.3 mm into its ramp): 0.025 mm on this face
    assert max(r["landmark_error_mm"][k] for k in face_lm) < 0.1
    _, _, c = fi.build(face, ref=ref, pairs=False)
    assert abs(_err(c, "bitragion_submandibular_arc")) > 0.05


def test_no_skin_inside_the_eyeballs_and_without_the_rims_there_is(face, ref):
    _, _, r = fi.build(face, ref=ref)
    assert r["vertices_inside_eyeballs"] == {"eye_hole_left": 0, "eye_hole_right": 0}
    _, _, c = fi.build(face, ref=ref, eyes=False)
    assert min(c["vertices_inside_eyeballs"].values()) > 0


def test_the_ears_take_marvs_length_and_without_the_scale_keep_icts(face, ref):
    _, _, r = fi.build(face, ref=ref)
    for side in ("left", "right"):
        assert abs(r["ear_length_mm"][side] - r["ear_length_target_mm"][side]) < 1.0
    _, _, c = fi.build(face, ref=ref, ears=False)
    assert all(abs(c["ear_length_mm"][s] - c["ear_length_target_mm"][s]) > 3.0 for s in ("left", "right"))


def _tube(dz, n=8):
    """A tube round the z axis (radius 10): rings at z -2 (under the plane z = 0), dz over
    it and 3, one vertex of the middle ring exactly on the plane; quads facing out."""
    rows = [-2.0, dz, 3.0]
    verts = [[10.0 * math.cos(2 * math.pi * i / n), 10.0 * math.sin(2 * math.pi * i / n), z]
             for z in rows for i in range(n)]
    verts[n + 2][2] = 0.0
    faces = [[r * n + i, r * n + (i + 1) % n, (r + 1) * n + (i + 1) % n, (r + 1) * n + i]
             for r in range(2) for i in range(n)]
    return verts, faces


def test_clip_leaves_no_sliver_and_no_double_on_the_plane():
    """Marv lab H092: a vertex on the plane (ICT 1598, Marv's throat) is the cut itself, and a
    vertex 0.5 mm over it is moved onto it: the opening is row 1, no new vertex, no edge under
    snap. The control, snap 0: a new vertex at the on-plane vertex's place (a zero-length
    edge, Blender's heat fails) and a 0.5 mm sliver."""
    verts, faces = _tube(0.5)
    v, f, loops = fi.clip_below(verts, faces, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), range(len(faces)))
    assert len(v) == len(verts) and len(loops) == 1 and sorted(loops[0]) == list(range(8, 16))
    assert all(abs(v[i][2]) < 1e-12 for i in loops[0])
    edges = {(min(a, b), max(a, b)) for g in f for a, b in zip(g, g[1:] + g[:1])}
    assert min(math.dist(v[a], v[b]) for a, b in edges) >= 3.0 - 1e-9
    v0, f0, loops0 = fi.clip_below(verts, faces, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
                                   range(len(faces)), snap=0.0)
    edges0 = {(min(a, b), max(a, b)) for g in f0 for a, b in zip(g, g[1:] + g[:1])}
    short = min(math.dist(v0[a], v0[b]) for a, b in edges0)
    assert len(v0) > len(verts) and short < 0.5 + 1e-9


def test_neck_cut_only_keeps_the_opening_on_the_plane(face, ref):
    """H094: --neck-cut-only, the opening as the junction plane cuts ICT (no move onto Marv's
    frustum); control: the H092 cut moves it."""
    import face_core as fc
    v, f, rep = fi.build(face, ref=ref, neck=True, neck_onto_frustum=False)
    n = face["neck"]
    T, B = n["throat"], n["nape"]
    nn = [0.0, -(B[2] - T[2]), B[1] - T[1]]
    ln = math.sqrt(sum(x * x for x in nn))
    on = [p for p in v if abs(sum((p[k] - T[k]) * nn[k] for k in range(3)) / ln) < 1e-6]
    assert rep["neck"]["opening_max_move_mm"] == 0.0 and rep["neck"]["neck_rings"] == 0
    assert len(on) >= rep["neck"]["opening_vertices"]   # (snapped vertices off the opening lie there too)
    assert rep["mesh"]["borders"] == 3 and rep["inconsistent_edges"] == 0
    v2, f2, rep2 = fi.build(face, ref=ref, neck=True)
    assert rep2["neck"]["opening_max_move_mm"] > 1.0


def test_ict_names_become_arkits_with_the_subjects_left_and_the_halves_summed():
    """H098: ICT's 53 -> ARKit's 51 (52 less tongueOut): X_L -> XLeft, browInnerUp and
    cheekPuff summed from their halves. Control: the same map with L and R swapped puts
    eyeBlink_L's move on eyeBlinkRight."""
    deltas = {n: {0: (0.0, 0.0, 1.0)} for n in fi.ICT_EXPRESSIONS}
    deltas["eyeBlink_L"] = {7: (1.0, 0.0, 0.0)}
    deltas["browInnerUp_L"] = {3: (0.0, 1.0, 0.0)}
    deltas["browInnerUp_R"] = {3: (0.0, 2.0, 0.0), 4: (0.0, 1.0, 0.0)}
    out = fi.arkit_from_ict(deltas)
    assert len(fi.ICT_EXPRESSIONS) == 53 and len(out) == 51 and "tongueOut" not in out
    assert all(n.endswith(("Left", "Right")) or "_" not in n for n in out)
    assert out["eyeBlinkLeft"] == {7: (1.0, 0.0, 0.0)}
    assert out["browInnerUp"] == {3: (0.0, 3.0, 0.0), 4: (0.0, 1.0, 0.0)}
    swapped = fi.arkit_from_ict({n.replace("_L", "_X").replace("_R", "_L").replace("_X", "_R"): d
                                 for n, d in deltas.items()})
    assert swapped["eyeBlinkLeft"] != out["eyeBlinkLeft"]


def test_clip_carries_an_expression_with_the_cut():
    """H098: an expression aligned with the verts (here the verts moved by a constant) comes
    out of the cut still aligned: a snapped vertex keeps its offset, a new one sits at its
    edge's fraction (seen red: without the new vertices' carry, and without the snap's)."""
    verts, faces = _tube(0.5)
    off = (1.0, 2.0, 3.0)
    c = [[p[k] + off[k] for k in range(3)] for p in verts]
    v, f, loops = fi.clip_below(verts, faces, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), range(len(faces)),
                                snap=0.0, carry=[c])
    assert len(c) == len(v) > len(verts)
    assert all(math.dist([v[i][k] + off[k] for k in range(3)], c[i]) < 1e-9 for i in range(len(v)))
    c2 = [[p[k] + off[k] for k in range(3)] for p in verts]
    v2, _, _ = fi.clip_below(verts, faces, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), range(len(faces)), carry=[c2])
    assert all(math.dist([v2[i][k] + off[k] for k in range(3)], c2[i]) < 1e-9 for i in range(len(v2)))


def test_expressions_fade_to_nothing_at_the_neck_opening():
    """H099: a move is 0 on the opening, rises without falling back, and is whole from
    `rings` rings on. Control: rings 0 leaves the opening's move as it was."""
    n, rows = 8, 8
    verts = [[10.0 * math.cos(2 * math.pi * i / n), 10.0 * math.sin(2 * math.pi * i / n), float(z)]
             for z in range(rows) for i in range(n)]
    faces = [[r * n + i, r * n + (i + 1) % n, (r + 1) * n + (i + 1) % n, (r + 1) * n + i]
             for r in range(rows - 1) for i in range(n)]
    opening = list(range(n))
    d = {"jawOpen": {v: (0.0, -2.0, 0.0) for v in range(len(verts))}}
    out = fi.fade_at_opening(len(verts), faces, opening, d, rings=4)["jawOpen"]
    assert all(v not in out for v in opening)
    col = [out.get(r * n, (0.0, 0.0, 0.0))[1] for r in range(rows)]
    assert all(a >= b for a, b in zip(col, col[1:])) and col[4] == -2.0 and col[7] == -2.0 and -2.0 < col[2] < 0.0
    same = fi.fade_at_opening(len(verts), faces, opening, d, rings=0)["jawOpen"]
    assert same[0] == (0.0, -2.0, 0.0)
