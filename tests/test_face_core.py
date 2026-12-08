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
    assert {k: v for k, v in r["flipped_faces"].items() if k != "reference"} == {"fit": 0, "ears": 0, "squaring": 0}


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
    _, r = fc.build_head(face, swap_targets=("pupil_left", "pupil_right"), reference=False)
    assert r["flipped_faces"]["fit"] > 0


def test_obj_is_deterministic(face, tmp_path):
    a, b = tmp_path / "a.obj", tmp_path / "b.obj"
    fc.write_obj(fc.build_head(face)[0], str(a))
    fc.write_obj(fc.build_head(face)[0], str(b))
    assert a.read_bytes() == b.read_bytes()


CRANIUM = os.path.join(os.path.dirname(__file__), "data", "marv_face_female_p0_cranium.json")


def _cranium_residual(cr, p):
    t = (p[1] - cr["girth_y"]) / (cr["up"] if p[1] >= cr["girth_y"] else cr["down"])
    return (p[0] / cr["semi_x"]) ** 2 + (p[2] / cr["semi_z"]) ** 2 + t * t - 1.0


def test_cage_on_marvs_cranium_and_squaring_on_its_plane():
    """Marv lab H076: with marv.face/1's cranium the cube-sphere's vertices lie on it and
    (46) is measured on its girth plane; with cranium=False (the control) they do not."""
    with open(CRANIUM, encoding="utf-8") as fh:
        face = json.load(fh)
    cr = face["cranium"]
    # the anchors: lattice corners away from every feature, which no inset moves
    on = fc.build_cage(face)
    worst = max(abs(_cranium_residual(cr, on.verts[v])) for v in on.tags["anchor"])
    assert worst < 1e-9
    _, r = fc.build_head(face, reference=False)
    assert r["cranium"] and abs(r["girth_plane_y"] - cr["girth_y"]) < 1e-9
    off_face = {k: v for k, v in face.items() if k != "cranium"}
    off = fc.build_cage(off_face)
    assert max(abs(_cranium_residual(cr, off.verts[v])) for v in off.tags["anchor"]) > 1e-3
    _, r0 = fc.build_head(face, cranium=False, reference=False)
    assert not r0["cranium"] and abs(r0["girth_plane_y"] - cr["girth_y"]) > 1e-3
