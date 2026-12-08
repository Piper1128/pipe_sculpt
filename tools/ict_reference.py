"""Cut ICT-FaceKit's neutral head down to the reference face_ref_core.py reads.

    python3 tools/ict_reference.py ICT_DIR [OUT_DIR]

ICT_DIR holds ICT-FaceKit's FaceXModel/generic_neutral_mesh.obj and vertex_indices.json
(github.com/ICT-VGL/ICT-FaceKit, MIT, USC Institute for Creative Technologies 2020).
OUT_DIR (default data/ict_facekit) gets face_head_mouth.obj (also #2 Mouth socket, polygons
11144..13225, vertices to 13293: Marv lab H092) and face_head.obj -- geometry #0 Face and #1 Head and
Neck of the README's table, vertices 0..11247 and polygons 0..11143, positions as in the
source (cm, +y up, +z forward, the subject's left at +x), no texture coordinates -- and
landmarks.json: seven landmarks named as in marv.face/1, the face part's polygon count and
the sha256 of the two source files. Pure Python. Exit 0 written, 2 input missing.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

FACE_POLYS = 9230          # README: #0 Face, polygons [0:9229]
HEAD_POLYS = 11144         # + #1 Head and Neck, polygons [9230:11143]
HEAD_VERTS = 11248         # vertices [0:11247]
MOUTH_POLYS = 13226        # + #2 Mouth socket, polygons [11144:13225] (Marv lab H092)
MOUTH_VERTS = 13294        # its vertices [11248:13293]; its rim is the face's lip border
EYEBALLS = ((21451, 23021), (23021, 24591))   # README: #7, #8 eyeball vertex ranges
SELLION = 27               # Multi-PIE 68: the top of the nose bridge
MENTON_MIN_Z_CM = 8.55     # assumed: the soft-tissue menton is the lowest midline point in
                           # front of this depth, where the chin's underside has turned to
                           # about 15 degrees off horizontal (profile read 2026-12-08)
MIDLINE_CM = 0.1


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        h.update(fh.read())
    return h.hexdigest()


def read_obj(path):
    verts, faces = [], []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.startswith("v "):
                verts.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("f "):
                faces.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
    return verts, faces


def landmarks(verts, faces, lm68):
    head = sorted({v for f in faces[:HEAD_POLYS] for v in f})
    mid = [verts[v] for v in head if abs(verts[v][0]) < MIDLINE_CM]
    out = {"vertex": max(mid, key=lambda p: p[1]),
           "menton": min((p for p in mid if p[2] > MENTON_MIN_Z_CM), key=lambda p: p[1]),
           "sellion": verts[lm68[SELLION]]}
    for a, b in EYEBALLS:
        front = max(verts[a:b], key=lambda p: p[2])
        out["pupil_left" if front[0] > 0 else "pupil_right"] = front  # subject's left at +x here
    py = (out["pupil_left"][1] + out["pupil_right"][1]) / 2
    # assumed: zygion = the widest point 1.0-2.5 cm under the pupils, at most 7.5 cm behind the sellion
    band = [verts[v] for v in head
            if py - 2.5 < verts[v][1] < py - 1.0 and verts[v][2] > out["sellion"][2] - 7.5]
    out["zygion_left"] = max(band, key=lambda p: p[0])
    out["zygion_right"] = min(band, key=lambda p: p[0])
    return {k: list(v) for k, v in out.items()}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    src = argv[0]
    out = argv[1] if len(argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "ict_facekit")
    obj = os.path.join(src, "FaceXModel", "generic_neutral_mesh.obj")
    idx = os.path.join(src, "FaceXModel", "vertex_indices.json")
    if not (os.path.isfile(obj) and os.path.isfile(idx)):
        obj, idx = os.path.join(src, "generic_neutral_mesh.obj"), os.path.join(src, "vertex_indices.json")
    if not (os.path.isfile(obj) and os.path.isfile(idx)):
        print("missing generic_neutral_mesh.obj / vertex_indices.json under %s" % src, file=sys.stderr)
        return 2
    verts, faces = read_obj(obj)
    with open(idx, encoding="utf-8") as fh:
        lm68 = json.load(fh)["idx_to_landmark_verts"]
    lm = landmarks(verts, faces, lm68)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "face_head.obj"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# ICT-FaceKit generic_neutral_mesh.obj, geometry #0 Face + #1 Head and Neck (MIT, see LICENSE)\n")
        for p in verts[:HEAD_VERTS]:
            fh.write("v %.6f %.6f %.6f\n" % tuple(p))
        for f in faces[:HEAD_POLYS]:
            fh.write("f " + " ".join(str(v + 1) for v in f) + "\n")
    # the head with its mouth socket, for face_ict_core (H092): the socket shares the face's
    # 74 lip border vertices, so face + socket close the mouth
    with open(os.path.join(out, "face_head_mouth.obj"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# ICT-FaceKit generic_neutral_mesh.obj, geometry #0 Face + #1 Head and Neck + #2 Mouth socket (MIT, see LICENSE)\n")
        for p in verts[:MOUTH_VERTS]:
            fh.write("v %.6f %.6f %.6f\n" % tuple(p))
        for f in faces[:MOUTH_POLYS]:
            fh.write("f " + " ".join(str(v + 1) for v in f) + "\n")
    meta = {"source": "https://github.com/ICT-VGL/ICT-FaceKit FaceXModel/",
            "sha256": {"generic_neutral_mesh.obj": sha256(obj), "vertex_indices.json": sha256(idx)},
            "units": "cm", "frame": "+y up, +z forward, subject's left at +x",
            "face_polygons": FACE_POLYS, "polygons": HEAD_POLYS, "vertices": HEAD_VERTS,
            "landmarks": lm,
            "assumed": {"menton": "lowest midline point with z > %.2f cm" % MENTON_MIN_Z_CM,
                        "zygion": "widest point 1.0-2.5 cm under the pupils, within 7.5 cm behind the sellion",
                        "pupil": "each eyeball's frontmost vertex", "sellion": "Multi-PIE 68 point 27"}}
    with open(os.path.join(out, "landmarks.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(meta, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print(json.dumps({"out": out, "landmarks": {k: [round(x, 3) for x in v] for k, v in lm.items()}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
