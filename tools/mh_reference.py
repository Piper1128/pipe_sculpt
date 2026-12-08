"""Cut MakeHuman's base mesh down to the body reference mh_body_core.py reads (Marv lab H093).

    python3 tools/mh_reference.py BASE_OBJ [OUT_DIR]

BASE_OBJ is MakeHuman's makehuman/data/3dobjs/base.obj (github.com/makehumancommunity/makehuman,
basemesh hm08). Its header: "This asset was explicitly released as CC0 in september 2020".
OUT_DIR (default data/makehuman) gets body.obj -- the group `body` alone (13380 vertices,
13378 quads), positions as in the source (dm, +y up, +z forward, the subject's left at +x),
no texture coordinates -- and joints.json: each `joint-*` helper group's centroid (MakeHuman
places its skeleton's joints there), in the same frame, the source's sha256 and its licence
lines. Pure Python. Exit 0 written, 2 input missing or not hm08.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

BODY = "body"
JOINT_PREFIX = "joint-"
BODY_VERTS = 13380         # hm08's body group (read 2026-12-08)
BODY_FACES = 13378


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        h.update(fh.read())
    return h.hexdigest()


def read_groups(path):
    """Vertices, faces by group, and the header's comment lines."""
    verts, groups, header, g = [], {}, [], None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.startswith("#") and not verts:
                header.append(line[1:].strip())
            elif line.startswith("v "):
                verts.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("g "):
                g = line.split()[1]
            elif line.startswith("f "):
                groups.setdefault(g, []).append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
    return verts, groups, header


def cut(verts, groups):
    """The body group renumbered, and the joint helpers' centroids by name (without prefix)."""
    body = groups[BODY]
    used = sorted({v for f in body for v in f})
    remap = {v: i for i, v in enumerate(used)}
    joints = {}
    for name, faces in groups.items():
        if name and name.startswith(JOINT_PREFIX):
            vs = sorted({v for f in faces for v in f})
            joints[name[len(JOINT_PREFIX):]] = [sum(verts[v][k] for v in vs) / len(vs) for k in range(3)]
    return [verts[v] for v in used], [[remap[v] for v in f] for f in body], joints


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    src = argv[0]
    out = argv[1] if len(argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                     "data", "makehuman")
    if not os.path.isfile(src):
        print("missing:", src)
        return 2
    verts, groups, header = read_groups(src)
    if BODY not in groups:
        print("no group 'body': not MakeHuman's base mesh")
        return 2
    v, f, joints = cut(verts, groups)
    if (len(v), len(f)) != (BODY_VERTS, BODY_FACES):
        print("body %d vertices %d faces, hm08 has %d %d" % (len(v), len(f), BODY_VERTS, BODY_FACES))
        return 2
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "body.obj"), "w") as fh:
        fh.write("# MakeHuman base.obj (hm08), group body; CC0 (see joints.json 'licence')\n")
        for p in v:
            fh.write("v %.4f %.4f %.4f\n" % tuple(p))
        for g in f:
            fh.write("f " + " ".join(str(i + 1) for i in g) + "\n")
    lic = [h for h in header if h]
    with open(os.path.join(out, "joints.json"), "w") as fh:
        json.dump({"source": "makehuman/data/3dobjs/base.obj", "sha256": sha256(src), "unit": "dm",
                   "frame": "+y up, +z forward, the subject's left at +x", "licence": lic,
                   "joints": joints}, fh, indent=1)
    print("body %d vertices %d faces, %d joints -> %s" % (len(v), len(f), len(joints), out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
