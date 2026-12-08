"""Headless tests for Marv's finger names and tools/marv_hands.read_hand."""
from __future__ import annotations

import importlib.util

import pytest
import os
import sys

import marv_import_core as mic  # noqa: E402  (preloaded by conftest.py)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import marv_fixture as fx  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "marv_hands", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "tools", "marv_hands.py"))
mh = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mh)

# rigging.FINGER_NAMES and _finger_bone_name (rigging imports bpy).
OURS = ("thumb", "index", "middle", "ring", "pinky")


def test_thirty_unity_finger_names_map_onto_the_rig():
    fingers = {u: p for u, p in mic.UNITY_TO_PIPESCULPT.items()
               if p.split("_")[0] in OURS}
    assert len(fingers) == 30
    assert set(fingers.values()) == {f"{f}_{i:02d}.{s}" for s in "LR" for f in OURS
                                     for i in (1, 2, 3)}
    assert fingers["LeftThumbProximal"] == "thumb_01.L"
    assert fingers["RightLittleDistal"] == "pinky_03.R"
    assert fingers["LeftMiddleIntermediate"] == "middle_02.L"


def _cube(x0, n0):
    """An axis-aligned 10 mm cube at x0 (Marv mm) as OBJ lines, vertex base n0."""
    v = [f"v {x0 + dx} {800 + dy} {dz}" for dx in (0, 10) for dy in (0, 10) for dz in (0, 10)]
    q = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    f = []
    for a, b, c, d in q:
        f += [f"f {n0 + a} {n0 + b} {n0 + c}", f"f {n0 + a} {n0 + c} {n0 + d}"]
    return v, f


def _obj(pieces):
    vs, fs, n = [], [], 1
    for x0, copies in pieces:
        for k in range(copies):
            v, f = _cube(x0 + 20 * k, n)
            vs += v
            fs += f
            n += 8
    return "\n".join(vs + fs) + "\n"


def test_read_hand_keeps_the_largest_piece_and_its_side():
    doc = fx.joints_doc()  # already in Blender's frame: x stays x
    text = _obj([(-300, 1)])
    # A second, smaller piece: half a cube's faces, separate vertices.
    v, f = _cube(-100, 9)
    text += "\n".join(v + f[:6]) + "\n"
    verts, faces, side, meta = mh.read_hand(text, doc, mic)
    assert meta == {"components": 2, "kept_faces": 12}
    assert len(verts) == 8 and len(faces) == 12
    parsed = mic.parse_joints(doc)
    want = mic._transform(parsed["matrix"], parsed["scale"], (-300.0, 800.0, 0.0))
    assert want in verts
    assert side == "R"  # at -X: the character's right


def test_read_hand_side_follows_x():
    doc = fx.joints_doc()
    assert mh.read_hand(_obj([(-300.0, 1)]), doc, mic)[2] == "R"
    assert mh.read_hand(_obj([(290.0, 1)]), doc, mic)[2] == "L"


def test_finger_of():
    assert mh.finger_of("ring_02.L") == "ring.L"
    assert mh.finger_of("pinky_01.R") == "pinky.R"
    assert mh.finger_of("hand.L") is None
    assert mh.finger_of("index") is None


def test_vertex_tags_takes_the_group_with_most_triangles():
    text = "\n".join(["v 0 0 0", "v 1 0 0", "v 0 1 0", "v 1 1 0", "v 5 5 5",
                      "g LeftHand", "f 1 2 3",
                      "g LeftIndexProximal", "f 2 4 3", "f 2 4 1"]) + "\n"
    verts, tags = mh.vertex_tags(text)
    assert len(verts) == 5
    # v1: Hand 1, Index 1 -> tie, first seen (Hand); v2: Index 2 > Hand 1.
    assert tags == ["LeftHand", "LeftIndexProximal", "LeftHand", "LeftIndexProximal", None]


def _strip():
    """A strip: body 0 - palm 1 - palm 2 - ring 3 - ring 4, palm 2 - pinky 5 - pinky 6,
    and palm 1 - ring 3 directly, so ring and pinky both reach the palm."""
    nb = {0: [1], 1: [0, 2, 3], 2: [1, 3, 5], 3: [1, 2, 4], 4: [3], 5: [2, 6], 6: [5]}
    heat = {0: {"forearm.L": 1.0},
            1: {"hand.L": 0.6, "ring_01.L": 0.3, "pinky_01.L": 0.1},
            2: {"hand.L": 0.5, "pinky_01.L": 0.5},
            3: {"ring_01.L": 0.6, "pinky_01.L": 0.4},
            4: {"ring_02.L": 0.7, "pinky_02.L": 0.3},
            5: {"pinky_01.L": 0.7, "ring_01.L": 0.3},
            6: {"pinky_02.L": 1.0}}
    tags = {1: "hand.L", 2: "hand.L", 3: "ring_01.L", 4: "ring_02.L", 5: "pinky_01.L",
            6: "pinky_02.L"}
    weights = [heat[i] for i in range(7)]
    return weights, [1, 2, 3, 4, 5, 6], tags, [nb[i] for i in range(7)]


def test_hand_weights_keep_each_finger_to_itself():
    weights, region, tags, nb = _strip()
    out = mh.hand_weights(weights, region, tags, nb, passes=3, factor=0.5)
    assert set(out) == set(region)  # the body (0) is not returned, so not touched
    for v in region:
        own = mh.finger_of(tags[v])
        assert abs(sum(out[v].values()) - 1.0) < 1e-9
        assert len(out[v]) <= 4
        if own:
            assert all(mh.finger_of(b) in (None, own) for b in out[v]), (v, out[v])
    # A palm vertex starts from Heat without finger bones and then takes some back.
    assert max(out[1], key=out[1].get) == "hand.L"
    # The finger keeps its own bones on top.
    assert mh.finger_of(max(out[4], key=out[4].get)) == "ring.L"  # its own finger on top


def test_hand_weights_without_passes_are_the_tags():
    weights, region, tags, nb = _strip()
    out = mh.hand_weights(weights, region, tags, nb, passes=0)
    assert out[3] == {"ring_01.L": 1.0}
    assert out[1] == {"hand.L": 1.0}  # Heat's hand weight without the finger bones


def test_joint_band_blends_across_the_knuckle_by_position():
    # H096: palm hand.L along x to the index's knuckle at x=10, index_01..03 on to x=40
    bones = {"hand.L": ((0, 0, 0), (10, 0, 0)), "index_01.L": ((10, 0, 0), (20, 0, 0)),
             "index_02.L": ((20, 0, 0), (30, 0, 0)), "index_03.L": ((30, 0, 0), (40, 0, 0)),
             "middle_01.L": ((10, 0, 5), (20, 0, 5)), "index_01.R": ((9, 0, 0.5), (19, 0, 0.5))}
    pts = [(10, 0, 0), (15, 0, 0), (2, 0, 0), (9, 0, 0), (35, 0, 0)]
    tags = {0: "index_01.L", 1: "index_01.L", 2: "hand.L", 3: "hand.L", 4: "index_03.L"}
    w = mh.joint_band_weights(pts, range(5), tags, bones, 4.0)
    assert w[0] == pytest.approx({"hand.L": 0.5, "index_01.L": 0.5})   # on the knuckle: half each
    assert w[1] == {"index_01.L": 1.0}                                  # mid-phalanx: its own
    assert w[2] == {"hand.L": 1.0}                                      # palm, far from a knuckle
    assert set(w[3]) == {"hand.L", "index_01.L"}                         # nearest knuckle only
    assert w[3]["index_01.L"] < 0.5
    assert w[4] == {"index_03.L": 1.0}
    assert not any(k.startswith("middle") for x in w.values() for k in x)


def test_hand_islands_keep_each_sides_largest_piece():
    # H097: a chain 0-1-2-3 (the left hand), 4-5 apart (a thigh's faces tagged thumb), 6-7 right
    nb = [[1], [0, 2], [1, 3], [2], [5], [4], [7], [6]]
    tags = {0: "hand.L", 1: "index_01.L", 2: "index_02.L", 3: "index_03.L", 4: "thumb_03.L",
            5: "thumb_03.L", 6: "hand.R", 7: "thumb_01.R"}
    kept, dropped = mh.hand_islands(range(8), tags, nb)
    assert kept == [0, 1, 2, 3, 6, 7]
    assert dropped == [4, 5]
