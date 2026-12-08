"""Fold check on an exported FBX: does the skin cross itself, at rest and when
one bone turns?

Rest: triangle pairs that intersect without sharing a corner (BVH overlap), and
edges whose two triangles face against each other (cos < -0.5): the crumpled
seams a layer pushed out along the normals (Spant's mail, lab/data/0314) crosses.

Bend: every corner of the body pushed PUSH cm out along its area-weighted normal,
the body and the pushed points posed together by linear blend skinning with the
body's own weights, and the pushed points counted that end inside the posed body
(ray parity). A point half a millimetre outside the skin that ends inside it is
skin folding into skin. The pose is Spant's tools/boej_frit.py convention:
BONE:AXIS:DEG, a right-hand turn of BONE and every bone below it about its head,
AXIS in the FBX's own frame (centimetres, y up, z forward, as Unity reads it).

Run (pip bpy or Blender):
    python tests/verify_folds.py character.fbx [--pose B:A:D ...] [--push CM]
           [--max-overlap N] [--max-fold N] [--max-bend B:A:D=N ...]

Exit: 0 every count within its limit, 1 one is not, 2 could not run. With no
--max-* given, every count must be 0.

The parity ray is unbounded. Spant's numpy count (tools/drej_frit.inside_count)
stops its ray at 100 cm; with the left arm raised the hand lies past that, and a
point in the right armpit whose last crossing is cut off counts as inside.

Known case (2026-12-03): marv-male-trunk-heat.fbx (eksempel-trunk OBJ, Quadriflow
22k, heat weights; rebuilt bit for bit by tools/marv_to_unity.py --no-untangle)
gives overlap 25 (all in the right armpit), fold 23 (trunk/leg seam, right hip,
right armpit), rest inside 19, and inside the bent body upper_arm.L:z:60 19,
upper_arm.L:x:-60 19, forearm.L:x:-100 60: the arm poses add nothing to the 19
already there at rest. With the ray stopped at 100 cm the same points give 79 / 19
/ 60; Spant lab/data/0314 had 78 / 18 / 59. Built with Untangle (the default):
0 / 0 / 0 at rest, 0 in both arm poses, elbow 41 (forearm skin meets upper arm).
"""
import argparse
import collections
import sys

import bpy
import bmesh
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

POSES = ["upper_arm.L:z:60", "upper_arm.L:x:-60", "forearm.L:x:-100"]
DIR = np.array([1.0, 0.0123, 0.0071])   # parity ray: nearly +x, off every axis
DIR /= np.linalg.norm(DIR)
# Three rays for the majority (inside()): nearly +x, nearly +y, nearly -z.
RAYS = [DIR] + [r / np.linalg.norm(r) for r in (np.array([0.0071, 1.0, 0.0123]),
                                                   np.array([0.0123, 0.0071, -1.0]))]


def to_fbx_frame(co):
    # Blender world (metres, z up, -y forward) -> the FBX's own (cm, y up, z forward).
    return np.array([co.x, co.z, -co.y]) * 100.0


def load(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=path)
    arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    me = next(o for o in bpy.data.objects if o.type == 'MESH')
    bm = bmesh.new()
    bm.from_mesh(me.data)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.verts.ensure_lookup_table()
    V = np.array([to_fbx_frame(me.matrix_world @ v.co) for v in bm.verts])
    F = np.array([[v.index for v in f.verts] for f in bm.faces])
    bm.free()
    names = [g.name for g in me.vertex_groups]
    W = np.zeros((len(V), len(names)))
    for v in me.data.vertices:
        for g in v.groups:
            W[v.index, g.group] = g.weight
    s = W.sum(1)
    W[s > 0] /= s[s > 0, None]
    head = {b.name: to_fbx_frame(arm.matrix_world @ b.head_local) for b in arm.data.bones}
    parent = {b.name: b.parent.name for b in arm.data.bones if b.parent}
    return V, F, names, W, head, parent


def normals(V, F):
    fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    n = np.zeros_like(V)
    for k in range(3):
        np.add.at(n, F[:, k], fn)
    return n / np.linalg.norm(n, axis=1, keepdims=True), fn


def rest_counts(V, F):
    t = BVHTree.FromPolygons([Vector(p) for p in V], F.tolist(), all_triangles=True)
    over = [(a, b) for a, b in t.overlap(t) if a < b and not set(F[a]) & set(F[b])]
    _, fn = normals(V, F)
    fn = fn / np.linalg.norm(fn, axis=1, keepdims=True)
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    fi = np.tile(np.arange(len(F)), 3)
    s = np.sort(e, 1)
    key = s[:, 0] * (len(V) + 1) + s[:, 1]
    o = np.argsort(key, kind="stable")
    key, fi, s = key[o], fi[o], s[o]
    same = key[1:] == key[:-1]
    a, b = fi[:-1][same], fi[1:][same]
    c = np.einsum("ij,ij->i", fn[a], fn[b])
    fold_edges = s[:-1][same][c < -0.5]
    return over, fold_edges


def boxes(points):
    c = collections.Counter(tuple(int(x) for x in np.round(p / 5) * 5) for p in points)
    return ", ".join("(%d,%d,%d) %d" % (k + (n,)) for k, n in c.most_common(8))


def rot(axis, deg):
    k = np.zeros(3)
    k["xyz".index(axis)] = 1
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + s * K + (1 - c) * K @ K


def below(bone, parent):
    out, grew = {bone}, True
    while grew:
        grew = False
        for c, p in parent.items():
            if p in out and c not in out:
                out.add(c)
                grew = True
    return out


def skin(P, W, names, moved, R, pivot):
    # Bones in `moved` turn by R about pivot, the rest stay: LBS of two transforms.
    w = W[:, [i for i, n in enumerate(names) if n in moved]].sum(1)[:, None]
    turned = (P - pivot) @ R.T + pivot
    return (1 - w) * P + w * turned


def _parity(t, points, d):
    out = np.zeros(len(points), bool)
    for i, p in enumerate(points):
        # mathutils is float32: step 1e-3 cm past each hit, or the ray
        # finds the same triangle again at distance 0.
        o, n = Vector(p), 0
        while n < 200:
            hit, _nrm, _idx, _dist = t.ray_cast(o, d)
            if hit is None:
                break
            n += 1
            o = hit + d * 1e-3
        out[i] = n % 2 == 1
    return out


def inside(points, V, F):
    """Inside by ray parity along RAYS rays, decided by the majority.

    One ray alone lied (Marv lab errata 0013, 2026-12-08): on H069's FBX all five
    rest 'inside' points were outside along five other rays. Two causes were
    seen: a ray grazing a triangle met it twice (the 1e-3 cm step stayed within
    float32 of its plane), and a ray leaving a finger found no exit. A point is
    inside only when most rays say so."""
    t = BVHTree.FromPolygons([Vector(p) for p in V], F.tolist(), all_triangles=True)
    votes = sum(_parity(t, points, Vector(d)).astype(int) for d in RAYS)
    return votes * 2 > len(RAYS)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser(prog="verify_folds")
    ap.add_argument("fbx")
    ap.add_argument("--pose", action="append")
    ap.add_argument("--push", type=float, default=0.05)
    ap.add_argument("--max-overlap", type=int, default=0)
    ap.add_argument("--max-fold", type=int, default=0)
    ap.add_argument("--max-bend", action="append", default=[])
    a = ap.parse_args(argv)
    poses = a.pose or POSES
    limits = {}
    try:
        for m in a.max_bend:
            k, v = m.rsplit("=", 1)
            limits[k] = int(v)
        V, F, names, W, head, parent = load(a.fbx)
        specs = []
        for p in poses:
            bone, axis, deg = p.split(":")
            if bone not in head or axis not in "xyz":
                raise ValueError("pose %s" % p)
            specs.append((p, bone, axis, float(deg)))
    except (ValueError, StopIteration, RuntimeError) as e:
        print("could not run: %s" % e)
        return 2
    bad = 0
    over, fold = rest_counts(V, F)
    print("%s: %d corners, %d triangles" % (a.fbx.split("/")[-1], len(V), len(F)))
    print("rest overlap %d  [%s]" % (len(over), boxes([V[F[x]].mean(0) for x, _ in over])))
    print("rest fold    %d  [%s]" % (len(fold), boxes([V[e].mean(0) for e in fold])))
    bad += len(over) > a.max_overlap
    bad += len(fold) > a.max_fold
    N, _ = normals(V, F)
    P = V + N * a.push
    ins = inside(P, V, F)
    print("rest inside  %d  [%s]" % (int(ins.sum()), boxes(V[ins])))
    bad += int(ins.sum()) > a.max_overlap
    for spec, bone, axis, deg in specs:
        R, piv, moved = rot(axis, deg), head[bone], below(bone, parent)
        Vb, Pb = skin(V, W, names, moved, R, piv), skin(P, W, names, moved, R, piv)
        ins = inside(Pb, Vb, F)
        n = int(ins.sum())
        lim = limits.get(spec, 0)
        print("bend %-20s inside %3d (max %d)  [%s]" % (spec, n, lim, boxes(V[ins])))
        bad += n > lim
    print("RED" if bad else "GREEN")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
