"""Face shapes for Marv's ICT head from ICT-FaceKit's identity modes, carried through the same fit.

    python3 tools/face_identity.py FACE.json HEAD.obj OUT_DIR --ict DIR [--count 8] [--seed 1805]
        [--modes 100] [--sigma 1.0] [--fade-rings 8] [--crown-y MM --crown-band MM] [--only face_NN,...]

HEAD.obj is ict_head.py's output for FACE.json with --neck --neck-cut-only (the head the body
FBX was exported with). ICT-FaceKit's model is the neutral plus a weighted sum of its 100 PCA
identity modes (FaceXModel/identity000..099.obj, each the neutral plus one mode), weights drawn
from the normal distribution (ICT's own randomize_identity); here N(0, sigma) with a fixed seed.
Each sampled identity is carried through face_ict_core.build exactly as ict_head carries an
expression (H098), so the result is aligned vertex for vertex with HEAD.obj; the move is faded
to 0 at the neck opening over --fade-rings rings (face_ict_core.fade_at_opening; assumed), so
the ring sewn to the body stays.

--crown-y: the move is also faded to 0 going up, from crown_y - crown_band (full) to crown_y
(none, and nothing above), by the head's own height (y, mm): the skull over the brow stays the
reference's, so hats built to it still fit (Spant lab 1347: the rundhat's foot at y 1611 mm).

Writes per identity: OUT_DIR/face_NN.obj (HEAD.obj's tags and faces, moved vertices) and
OUT_DIR/faces.json (seed, sigma, weights, largest move per face). First it checks that build()
returns HEAD.obj's vertices (the known case); if not, exit 2.

Exit 0 written; 2 could not run.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import face_ict_core  # noqa: E402
import face_ref_core  # noqa: E402
from ict_head import read_ict  # noqa: E402


def read_head(path):
    V, lines = [], []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("v "):
                V.append(tuple(float(x) for x in line.split()[1:4]))
            else:
                lines.append(line)
    return V, lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("face")
    ap.add_argument("head")
    ap.add_argument("out")
    ap.add_argument("--ict", required=True)
    ap.add_argument("--count", type=int, default=8)
    ap.add_argument("--seed", type=int, default=1805)
    ap.add_argument("--modes", type=int, default=100)
    ap.add_argument("--sigma", type=float, default=1.0)
    ap.add_argument("--fade-rings", type=int, default=8)
    ap.add_argument("--crown-y", type=float, default=None)
    ap.add_argument("--crown-band", type=float, default=20.0)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    try:
        face = json.load(open(a.face, encoding="utf-8"))
        head, rest = read_head(a.head)
        n_ref = len(face_ref_core.load_reference(obj=face_ict_core.REF_OBJ)["verts"])
        N = read_ict(os.path.join(a.ict, "generic_neutral_mesh.obj"), n_ref)
        modes = [read_ict(os.path.join(a.ict, "identity", "identity%03d.obj" % k), n_ref) for k in range(a.modes)]
    except (OSError, ValueError, KeyError) as e:
        print("face_identity -- could not run: %s" % e, file=sys.stderr)
        return 2
    rng = random.Random(a.seed)
    weights, cand = {}, {}
    for j in range(a.count):
        w = [rng.gauss(0.0, a.sigma) for _ in range(a.modes)]
        name = "face_%02d" % (j + 1)
        weights[name] = [round(x, 6) for x in w]
        X = [list(p) for p in N]
        for wk, M in zip(w, modes):
            for i in range(n_ref):
                X[i][0] += wk * (M[i][0] - N[i][0])
                X[i][1] += wk * (M[i][1] - N[i][1])
                X[i][2] += wk * (M[i][2] - N[i][2])
        cand[name] = X
    verts, faces, rep = face_ict_core.build(face, neck=True, neck_onto_frustum=False, carry=cand)
    worst = max(math.dist(p, q) for p, q in zip(verts, head)) if len(verts) == len(head) else float("inf")
    if worst > 1e-5:
        print("face_identity -- could not run: build() does not give HEAD.obj back (%d vs %d vertices, "
              "worst %.6f mm)" % (len(verts), len(head), worst), file=sys.stderr)
        return 2
    carried = rep.pop("carried")
    deltas = {nm: {i: tuple(q[k] - p[k] for k in range(3)) for i, (p, q) in enumerate(zip(verts, c))}
              for nm, c in carried.items()}
    if a.fade_rings > 0:
        deltas = face_ict_core.fade_at_opening(len(verts), faces, rep["neck_opening"], deltas, rings=a.fade_rings)
    if a.crown_y is not None:
        def crown(y):
            t = min(max((y - (a.crown_y - a.crown_band)) / a.crown_band, 0.0), 1.0)
            return 1.0 - t * t * (3 - 2 * t)
        deltas = {nm: {i: tuple(x * crown(verts[i][1]) for x in v) for i, v in d.items()} for nm, d in deltas.items()}
    if a.only:
        keep = set(a.only.split(","))
        deltas = {nm: d for nm, d in deltas.items() if nm in keep}
    os.makedirs(a.out, exist_ok=True)
    summary = {"face": os.path.abspath(a.face), "head": os.path.abspath(a.head), "seed": a.seed,
               "sigma": a.sigma, "modes": a.modes, "fade_rings": a.fade_rings,
               "crown_y": a.crown_y, "crown_band": a.crown_band,
               "known_case_worst_mm": worst, "faces": {}}
    for nm, d in deltas.items():
        X = [list(p) for p in verts]
        for i, v in d.items():
            for k in range(3):
                X[i][k] += v[k]
        path = os.path.join(a.out, nm + ".obj")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(rest[0] if rest and rest[0].startswith("o ") else "o Head\n")
            for line in rest:
                if line.startswith("# tag "):
                    fh.write(line)
            for p in X:
                fh.write("v %.6f %.6f %.6f\n" % tuple(p))
            for line in rest:
                if line.startswith("f "):
                    fh.write(line)
        mv = sorted(math.sqrt(sum(x * x for x in v)) for v in d.values())
        summary["faces"][nm] = {"weights": weights[nm], "moved_max_mm": round(mv[-1], 3),
                                "moved_median_mm": round(mv[len(mv) // 2], 3)}
        print("%s: moved max %.2f mm, median %.2f mm" % (nm, mv[-1], mv[len(mv) // 2]))
    json.dump(summary, open(os.path.join(a.out, "faces.json"), "w"), indent=1)
    print("face_identity: known case %.2e mm; %d faces in %s" % (worst, len(deltas), a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
