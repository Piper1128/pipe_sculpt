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
    assert parts.count(mf.PART_CORNER) == 2 and len(up) == len(lo) > 0
    assert min(p[1] for p in up) > max(p[1] for p in lo) - 1e-9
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
