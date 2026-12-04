"""Headless tests for Marv's finger names and tools/marv_hands.read_hand."""
from __future__ import annotations

import importlib.util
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
