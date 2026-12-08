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
