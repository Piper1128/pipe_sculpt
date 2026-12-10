"""mh_body_core: MakeHuman's body carried onto Marv's joints and measures (Marv lab H093).

Each check has a control beside it that must fail. The whole chain (posing in Blender, the
fit on Marv's bodies) is Marv lab H093's experiment, not a unit test.
"""
from __future__ import annotations

import importlib.util
import math
import os

import pytest

import mh_body_core as mb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tube(r, y0, y1, n=24, rings=6):
    """A closed tube (capped) of radius r about the y axis: vertices, quads and two n-gons."""
    V = [[r * math.cos(2 * math.pi * k / n), y0 + (y1 - y0) * i / (rings - 1), r * math.sin(2 * math.pi * k / n)]
         for i in range(rings) for k in range(n)]
    F = [[i * n + k, i * n + (k + 1) % n, (i + 1) * n + (k + 1) % n, (i + 1) * n + k]
         for i in range(rings - 1) for k in range(n)]
    F += [list(range(n))[::-1], [(rings - 1) * n + k for k in range(n)]]
    return V, F


def test_section_reads_a_tube_as_its_polygon():
    import numpy as np
    V, F = _tube(50.0, 0.0, 100.0)
    s = mb.section(np.array(V), F, [0, 40.0, 0], [0, 1.0, 0])
    polygon = 24 * 2 * 50.0 * math.sin(math.pi / 24)
    assert abs(s["perimeter"] - polygon) < 1e-3   # the cut's points are joined at 1e-4 mm
    assert abs(s["breadth"] - 100.0) < 1e-6
    # control: a plane past the tube's end cuts nothing
    assert mb.section(np.array(V), F, [0, 140.0, 0], [0, 1.0, 0]) is None


def test_topology_of_a_closed_tube_and_of_one_turned_face():
    V, F = _tube(10.0, 0.0, 10.0)
    t = mb.topology(F)
    assert t["borders"] == 0 and t["non_manifold"] == 0 and t["inconsistent_edges"] == 0
    # control: one face turned is seen
    F2 = [f[::-1] if i == 3 else f for i, f in enumerate(F)]
    assert mb.topology(F2)["inconsistent_edges"] > 0


def test_to_marv_mirrors_and_keeps_the_faces_consistent():
    V, F = _tube(10.0, 0.0, 10.0)
    Vm, Fm, Jm = mb.to_marv(V, F, {"a": [3.0, 1.0, 5.0]}, 2.0)
    assert Jm["a"] == [-3.0, 1.0, 3.0]
    assert mb.topology(Fm)["inconsistent_edges"] == 0

    # outward normals stay outward after the mirror: the turned faces are what keeps them so
    def outward(V, F):
        f = F[0]
        a, b, c = (V[f[0]], V[f[1]], V[f[2]])
        n = mb._cross(mb._sub(b, a), mb._sub(c, a))
        ctr = [sum(V[v][k] for v in f) / len(f) for k in range(3)]
        return mb._dot(n, [ctr[0], 0, ctr[2]]) > 0
    assert outward(V, F) == outward(Vm, Fm)
    # control: mirrored without turning the faces flips them
    assert outward(V, F) != outward(Vm, F)


def test_segment_stretches_along_the_bone_and_keeps_the_girth():
    T = mb.segment([0, 0, 0], [0, 100, 0], [0, 0, 0], [0, 0, 200])
    p = T([5.0, 50.0, 0.0])
    assert all(abs(x - y) < 1e-9 for x, y in zip(p, [5.0, 0.0, 100.0]))


def test_segment_knot_carries_the_crotch_level():
    # the H093 case: MakeHuman's crotch 91 mm under the hip joint, Marv's 58 mm
    T = mb.segment([0, 0, 0], [0, -400, 0], [0, 0, 0], [0, -400, 0], knot=(91.0, 58.0))
    assert abs(T([0, -91.0, 0])[1] + 58.0) < 1e-9
    assert abs(T([0, -400.0, 0])[1] + 400.0) < 1e-9      # the knee stays
    # control: without the knot the crotch level stays where MakeHuman has it
    T0 = mb.segment([0, 0, 0], [0, -400, 0], [0, 0, 0], [0, -400, 0])
    assert abs(T0([0, -91.0, 0])[1] + 91.0) < 1e-9


def test_piecewise_extends_by_the_end_slopes():
    k = [(-91.0, -58.0), (0.0, 0.0), (540.0, 613.0)]
    assert abs(mb._piecewise(-120.0, k) - (-58.0 - 29.0 * 58.0 / 91.0)) < 1e-9
    assert abs(mb._piecewise(600.0, k) - (613.0 + 60.0 * 613.0 / 540.0)) < 1e-9


def test_thin_plate_takes_its_points_exactly():
    import numpy as np
    rng = np.random.default_rng(1)
    S = rng.normal(size=(30, 3)) * 100
    D = S + rng.normal(size=(30, 3)) * 5
    f = mb.thin_plate(S, D)
    assert np.abs(f(S) - D).max() < 1e-6


def _tool(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "tools", name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_reference_cut_keeps_the_body_and_the_joint_centroids():
    ref = _tool("mh_reference")
    verts = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [5, 5, 5], [7, 5, 5], [7, 7, 5]]
    groups = {"body": [[0, 1, 2, 3]], "joint-neck": [[4, 5, 6]], "helper-tights": [[4, 5, 6]]}
    v, f, j = ref.cut(verts, groups)
    assert len(v) == 4 and f == [[0, 1, 2, 3]]
    assert list(j) == ["neck"] and j["neck"] == pytest.approx([19 / 3, 17 / 3, 5])



# ---------------------------------------------------------------- H101: MakeHuman's macro targets

def test_macro_weights_split_as_makehuman_and_sum_to_one():
    ref = _tool("mh_reference")
    w = ref.macro_weights(1.0, 0.5, 0.5)
    assert w["caucasian-male-young.target"] == pytest.approx(1 / 3)
    assert w["universal-male-young-averagemuscle-averageweight.target"] == pytest.approx(1.0)
    assert not any("female" in k for k in w)
    w = ref.macro_weights(0.0, 0.75, 0.5)
    assert w["universal-female-young-maxmuscle-averageweight.target"] == pytest.approx(0.5)
    assert w["universal-female-young-averagemuscle-averageweight.target"] == pytest.approx(0.5)
    for g in (0.0, 0.3, 1.0):
        w = ref.macro_weights(g, 0.2, 0.9)
        assert sum(v for k, v in w.items() if k.startswith("universal")) == pytest.approx(1.0)


def test_keep_hands_gives_the_hand_its_wrists_move():
    ref = _tool("mh_reference")
    # forearm along +x: elbow at x 0, wrist at x 3 (dm); a hand vertex at x 4, an arm vertex at x 1
    base = [[0, 0, 0], [3, 0, 0], [4, 0, 0], [1, 0, 0], [0, 0, 9], [3, 0, 9]]
    groups = {"joint-l-elbow": [[0]], "joint-l-hand": [[1]], "joint-r-elbow": [[4]], "joint-r-hand": [[5]]}
    moved = [[0, 0, 0], [3, 1, 0], [4, 5, 0], [1, 2, 0], [0, 0, 9], [3, 0, 9]]
    out, count = ref.keep_hands(base, moved, groups)
    assert out[2] == pytest.approx([4, 1, 0])   # the hand rides the wrist, not its own +5
    assert out[3] == pytest.approx([1, 2, 0])   # the forearm keeps its own move
    assert count["l"] == 2                       # wrist and hand

# ---------------------------------------------------------------- H094: the neck's seam

def _ring(r, n=16, y=0.0):
    import numpy as np
    return np.array([[r * math.cos(2 * math.pi * k / n), y, r * math.sin(2 * math.pi * k / n)] for k in range(n)])


def test_on_polygon_meets_the_ring_on_each_ray():
    import numpy as np
    R = _ring(40.0, n=64)
    u, v = mb.frame([0, 1.0, 0])
    for a in (0.0, 1.0, 2.5, -2.0):
        p = mb._on_polygon(R, R.mean(0), u, v, a)
        assert abs(np.linalg.norm(p - R.mean(0)) - 40.0) < 0.3   # a 64-gon of radius 40


def test_neck_gap_reads_the_distance_between_two_sections():
    import numpy as np
    V, F = _tube(50.0, -10.0, 10.0, n=48)
    ring = _ring(50.0, n=48)
    assert mb.neck_gap(np.array(V), F, ring, [0, 0, 0], [0, 1.0, 0])[0] < 0.01
    # control: the opening 5 mm smaller leaves a 5 mm gap
    assert abs(mb.neck_gap(np.array(V), F, _ring(45.0, n=48), [0, 0, 0], [0, 1.0, 0])[0] - 5.0) < 0.1
    off = mb.neck_offset(np.array(V), F, ring + [0, 0, 7.0], [0, 0, 0], [0, 1.0, 0])
    assert abs(off[2] - 7.0) < 0.1


def test_junction_plane_holds_the_x_axis_and_points_up():
    p0, n = mb.junction_plane({"throat": [0, 1460.0, 44.0], "nape": [0, 1555.0, -64.0]})
    assert abs(n[0]) < 1e-12 and n[1] > 0
    assert abs((([0, 1555.0, -64.0] - p0) @ n)) < 1e-9


def test_marv_groups_take_the_nearest_bone():
    joints = [{"name": "Hips", "center": [0, 0, 0], "parent": None, "tail": [0, 100, 0]},
              {"name": "LeftUpperLeg", "center": [-50, 0, 0], "parent": "Hips", "tail": None},
              {"name": "LeftLowerLeg", "center": [-50, -400, 0], "parent": "LeftUpperLeg", "tail": [-50, -800, 0]}]
    V = [[0, 50, 0], [1, 50, 0], [0, 51, 0], [-50, -200, 0], [-49, -200, 0], [-50, -199, 0]]
    F = [[0, 1, 2], [3, 4, 5]]
    assert mb.marv_groups(V, F, joints) == ["Hips", "LeftUpperLeg"]


def test_bones_give_each_finger_three_phalanges_and_the_control_none():
    B = {b[0]: b for b in mb.bones()}
    for s in "lr":
        assert B[f"hand.{s}"][2] == f"{s}-finger-3-1"
        for k in range(1, 6):
            assert [B[f"f{k}{i}.{s}"][1:] for i in (1, 2, 3)] == [
                (f"{s}-finger-{k}-1", f"{s}-finger-{k}-2", f"hand.{s}"),
                (f"{s}-finger-{k}-2", f"{s}-finger-{k}-3", f"f{k}1.{s}"),
                (f"{s}-finger-{k}-3", f"{s}-finger-{k}-4", f"f{k}2.{s}")]
    old = {b[0]: b for b in mb.bones(fingers=False)}
    assert not [n for n in old if n[:2] in {f"f{k}" for k in range(1, 6)}]   # control: no finger bones
    assert old["hand.l"][2] == "l-finger-3-2"


def test_marv_tip_continues_the_distal_by_makehumans_ratio():
    MJ = {"LeftIndexIntermediate": [0.0, 0.0, 0.0], "LeftIndexDistal": [0.0, -20.0, 0.0]}
    JP = {f"l-finger-2-{i}": [0.0, -y, 0.0] for i, y in ((2, 0.0), (3, 25.0), (4, 45.0))}
    # MakeHuman's distal 20 over its middle 25: Marv's tip 0.8 x his middle (20) past his distal
    assert mb.marv_tip(MJ, "Left", "Index", JP, "l", 2) == pytest.approx([0.0, -36.0, 0.0])
