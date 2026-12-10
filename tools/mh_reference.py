"""Cut MakeHuman's base mesh down to the body reference mh_body_core.py reads (Marv lab H093).

    python3 tools/mh_reference.py BASE_OBJ [OUT_DIR] [--targets DIR --gender G --muscle M --weight W]

BASE_OBJ is MakeHuman's makehuman/data/3dobjs/base.obj (github.com/makehumancommunity/makehuman,
basemesh hm08). Its header: "This asset was explicitly released as CC0 in september 2020".
OUT_DIR (default data/makehuman) gets body.obj -- the group `body` alone (13380 vertices,
13378 quads), positions as in the source (dm, +y up, +z forward, the subject's left at +x),
no texture coordinates -- and joints.json: each `joint-*` helper group's centroid (MakeHuman
places its skeleton's joints there), in the same frame, the source's sha256 and its licence
lines. Pure Python. Exit 0 written, 2 input missing or not hm08.

--targets (Marv lab H101; the owner's card 2026-12-10 11:48:20 UTC »MakeHumans muskelformer + 1
underdeling«): MakeHuman's macro targets (makehuman/data/targets/macrodetails, CC0 per their
headers) applied to the whole base mesh before the cut, so the joint helpers move with the body,
weighted as MakeHuman 1.1 does (apps/human.py _setGenderVals/_setMuscleVals/_setWeightVals): a
young adult (age 0.5 = 25 years, youngVal 1), the three ethnic targets 1/3 each (MakeHuman's
default), gender G (0 female, 1 male), muscle M and weight W (0.5 average). Files read:
universal-{female,male}-young-{min,average,max}muscle-{min,average,max}weight.target and
{african,asian,caucasian}-{female,male}-young.target; a missing file a non-zero weight needs
gives exit 2. Without --targets the output is the bare base mesh as before.

The hands keep their bare shape (--keep-hands, on by default): from HAND_RAMP_DM before each wrist
joint outward (along elbow -> wrist, within HAND_REACH_DM of the wrist) a vertex's own target move
fades into its wrist's move, so the hand rides with the arm unchanged. Why (development
2026-12-10, male): the male targets thicken the fingers, and the fitted body's index and middle
fingers passed through each other (70 of 98 face pairs); the hands' weights and fingers are
tuned on the bare hand (H095-H097).
"""
from __future__ import annotations

import hashlib
import math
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


HAND_RAMP_DM = 0.3     # assumed: 30 mm over which the wrist's move takes over
HAND_REACH_DM = 2.5    # assumed: the hand lies within 250 mm of its wrist joint
GENDERS = ("female", "male")
LEVELS = ("min", "average", "max")
RACES = ("african", "asian", "caucasian")


def _levels(x):
    """MakeHuman's min/average/max split of a 0..1 macro value (apps/human.py)."""
    hi = max(0.0, x * 2 - 1)
    lo = max(0.0, 1 - x * 2)
    return {"min": lo, "average": 1 - (hi + lo), "max": hi}


def macro_weights(gender, muscle, weight):
    """Target file name -> weight, for a young adult with the default ethnic mix."""
    g = {"female": 1 - gender, "male": gender}
    m, w = _levels(muscle), _levels(weight)
    out = {}
    for s in GENDERS:
        for r in RACES:
            out["%s-%s-young.target" % (r, s)] = g[s] / 3.0
        for a in LEVELS:
            for b in LEVELS:
                out["universal-%s-young-%smuscle-%sweight.target" % (s, a, b)] = g[s] * m[a] * w[b]
    return {k: v for k, v in out.items() if v > 1e-9}


def read_target(path):
    """index -> (dx, dy, dz) from a MakeHuman .target file."""
    d = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            p = s.split()
            d[int(p[0])] = (float(p[1]), float(p[2]), float(p[3]))
    return d


def apply_targets(verts, tdir, weights):
    """The base mesh with the weighted targets added; and the files with their sha256."""
    out = [list(p) for p in verts]
    used = {}
    for name, wt in sorted(weights.items()):
        path = os.path.join(tdir, name)
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        used[name] = {"weight": wt, "sha256": sha256(path)}
        for i, dv in read_target(path).items():
            for k in range(3):
                out[i][k] += wt * dv[k]
    return out, used


def keep_hands(base, moved, groups):
    """`moved` with each hand's own target move replaced by its wrist's (smoothstep over
    HAND_RAMP_DM before the wrist); returns the new vertices and the count changed per side."""
    def centroid(V, name):
        vs = sorted({v for f in groups[JOINT_PREFIX + name] for v in f})
        return [sum(V[v][k] for v in vs) / len(vs) for k in range(3)]
    out = [list(p) for p in moved]
    count = {}
    for s in ("l", "r"):
        w0, e0 = centroid(base, s + "-hand"), centroid(base, s + "-elbow")
        w1 = centroid(moved, s + "-hand")
        dw = [w1[k] - w0[k] for k in range(3)]
        ax = [w0[k] - e0[k] for k in range(3)]
        n = math.sqrt(sum(a * a for a in ax))
        ax = [a / n for a in ax]
        c = 0
        for i, p in enumerate(base):
            r = [p[k] - w0[k] for k in range(3)]
            if sum(x * x for x in r) > HAND_REACH_DM ** 2:
                continue
            s_ = sum(r[k] * ax[k] for k in range(3))
            if s_ <= -HAND_RAMP_DM:
                continue
            u = min(1.0, (s_ + HAND_RAMP_DM) / HAND_RAMP_DM)
            f = u * u * (3 - 2 * u)
            own = [moved[i][k] - p[k] for k in range(3)]
            out[i] = [p[k] + (1 - f) * own[k] + f * dw[k] for k in range(3)]
            c += 1
        count[s] = c
    return out, count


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
    import argparse
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("src", nargs="?")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--targets")
    ap.add_argument("--gender", type=float, default=0.5)
    ap.add_argument("--muscle", type=float, default=0.5)
    ap.add_argument("--weight", type=float, default=0.5)
    ap.add_argument("--no-keep-hands", action="store_true", help="the targets on the hands too (control)")
    a = ap.parse_args(argv)
    if not a.src:
        print(__doc__)
        return 2
    src = a.src
    out = a.out or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "data", "makehuman")
    if not os.path.isfile(src):
        print("missing:", src)
        return 2
    verts, groups, header = read_groups(src)
    if BODY not in groups:
        print("no group 'body': not MakeHuman's base mesh")
        return 2
    macro = None
    if a.targets:
        weights = macro_weights(a.gender, a.muscle, a.weight)
        try:
            moved, used = apply_targets(verts, a.targets, weights)
        except FileNotFoundError as e:
            print("missing target:", e)
            return 2
        hands = None
        if not a.no_keep_hands:
            moved, hands = keep_hands(verts, moved, groups)
        verts = moved
        macro = {"gender": a.gender, "age": 0.5, "muscle": a.muscle, "weight": a.weight,
                 "ethnic": "1/3 each", "dir": "makehuman/data/targets/macrodetails", "targets": used,
                 "hands_kept": hands, "hand_ramp_dm": HAND_RAMP_DM, "hand_reach_dm": HAND_REACH_DM}
    v, f, joints = cut(verts, groups)
    if (len(v), len(f)) != (BODY_VERTS, BODY_FACES):
        print("body %d vertices %d faces, hm08 has %d %d" % (len(v), len(f), BODY_VERTS, BODY_FACES))
        return 2
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "body.obj"), "w") as fh:
        fh.write("# MakeHuman base.obj (hm08), group body%s; CC0 (see joints.json 'licence')\n"
                 % (", macro targets (see joints.json 'macro')" if macro else ""))
        for p in v:
            fh.write("v %.4f %.4f %.4f\n" % tuple(p))
        for g in f:
            fh.write("f " + " ".join(str(i + 1) for i in g) + "\n")
    lic = [h for h in header if h]
    doc = {"source": "makehuman/data/3dobjs/base.obj", "sha256": sha256(src), "unit": "dm",
           "frame": "+y up, +z forward, the subject's left at +x", "licence": lic,
           "joints": joints}
    if macro:
        doc["macro"] = macro
    with open(os.path.join(out, "joints.json"), "w") as fh:
        json.dump(doc, fh, indent=1)
    print("body %d vertices %d faces, %d joints -> %s" % (len(v), len(f), len(joints), out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
