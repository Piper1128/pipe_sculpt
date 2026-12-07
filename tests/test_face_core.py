"""face_core: the quad head on Marv's face landmarks (Marv lab H071).

Every check here has a control beside it that must fail: a check that cannot fail reads
the same as one that passes. The fixture is Marv's own output (mv-cli face, female, 1628.5
mm, pose 0; marv 5e9301a), copied byte for byte.
"""
from __future__ import annotations

import json
import math
import os

import pytest

import face_core as fc

DATA = os.path.join(os.path.dirname(__file__), "data", "marv_face_female_p0.json")


@pytest.fixture(scope="module")
def face():
    with open(DATA, encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture(scope="module")
def head(face):
    return fc.build_head(face)


def test_cube_sphere_is_closed_quads():
    m, _ = fc.cube_sphere(4)
    t = fc.topology(m)
    assert t["non_quads"] == 0 and t["non_manifold_edges"] == 0
    assert t["borders"] == 0 and t["euler"] == 2 and t["poles"] == 8
    assert fc.inconsistent_edges(m) == 0


def test_inconsistent_edges_sees_one_flipped_face():
    m, _ = fc.cube_sphere(4)
    m.faces[5] = list(reversed(m.faces[5]))
    assert fc.inconsistent_edges(m) == 4


def test_cage_topology(face):
    cage = fc.build_cage(face)
    t = fc.topology(cage)
    # two eye holes and the neck; the mouth bag is closed
    assert t["non_quads"] == 0 and t["non_manifold_edges"] == 0
    assert t["borders"] == 3 and t["euler"] == -1
    assert fc.inconsistent_edges(cage) == 0


def test_rings_around_eyes_and_mouth(face):
    cage = fc.build_cage(face)
    r = fc.mouth_eye_rings(cage)
    assert r == {"eye_hole_right": 3, "eye_hole_left": 3, "lip_line": 3}


def test_rings_control_plain_grid_has_none():
    m, grid = fc.cube_sphere(fc.N)
    cells = [grid["+z"][(i, fc.EYE_ROW)] for i in fc.EYE_COLS_RIGHT]
    loop = fc.boundary_loop(m, cells)
    inside = {v for fi in cells for v in m.faces[fi]} - set(loop)
    assert fc.rings_around(m, loop, inside=inside) == 0


def test_subdivided_head(head):
    m, r = head
    assert r["mesh"]["non_quads"] == 0 and r["mesh"]["non_manifold_edges"] == 0
    assert r["mesh"]["borders"] == 3 and r["mesh"]["euler"] == -1
    assert r["inconsistent_edges"] == 0
    assert min(r["mesh_rings"].values()) >= 6
    assert r["flipped_faces"] == {"fit": 0, "ears": 0, "squaring": 0}


def test_landmarks_within_1_mm(head):
    _, r = head
    assert max(r["landmark_error_mm"].values()) < 1.0


def test_landmarks_control_without_fit(face):
    _, r = fc.build_head(face, fit=False, widen=False)
    assert max(r["landmark_error_mm"].values()) > 1.0


def test_head_circumference_and_axes_kept(head):
    _, r = head
    target = r["targets"]["head_circumference"]
    assert abs(r["head_circumference_mm"] - target) / target < 0.01
    for before, after in zip(r["breadth_length_above_before_mm"], r["breadth_length_above_after_mm"]):
        assert abs(after - before) < 0.5


def test_head_circumference_control_without_squaring(face):
    _, r = fc.build_head(face, widen=False)
    target = r["targets"]["head_circumference"]
    assert abs(r["head_circumference_mm"] - target) / target > 0.01


def test_chin_arc_within_3_percent(head):
    _, r = head
    target = r["targets"]["bitragion_chin_arc"]
    assert abs(r["chin_arc_mm"] - target) / target < 0.03


def test_chin_arc_control_without_fit(face):
    _, r = fc.build_head(face, fit=False, widen=False)
    target = r["targets"]["bitragion_chin_arc"]
    assert abs(r["chin_arc_mm"] - target) / target > 0.03


def test_swapped_pupils_fold_the_fit(face):
    _, r = fc.build_head(face, swap_targets=("pupil_left", "pupil_right"))
    assert r["flipped_faces"]["fit"] > 0


def test_obj_is_deterministic(face, tmp_path):
    a, b = tmp_path / "a.obj", tmp_path / "b.obj"
    fc.write_obj(fc.build_head(face)[0], str(a))
    fc.write_obj(fc.build_head(face)[0], str(b))
    assert a.read_bytes() == b.read_bytes()
