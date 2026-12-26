"""A body variant (thin, heavy) of a finished Marv MH body FBX, with its vertex order kept.

    BPY_PYTHON tools/body_variant.py REF.fbx OUT.fbx --fit FIT.obj --base BASE.obj --variant VAR.obj
        [--joints JOINTS.json --quantities Q.json] [--neck-fade-mm 60] [--report R.json]

Why not run the chain again with other MakeHuman macros: the chain does not keep the vertex
order between body shapes (Blender's subdivision returns the faces in another order and
marv_to_unity splits Arms/Body/Head by geometry), and mh_body's girth fit has only been seen to
converge on the average body. So the variant moves the vertices of the finished file:

  FIT.obj   mh_body's fitted body that REF.fbx was exported from (same chain, same args);
  BASE.obj  mh_body with --iterations 0 on the average MakeHuman reference (carried, posed,
            untangled, subdivided, not fitted);
  VAR.obj   the same with the variant's MakeHuman reference (other muscle/weight macros).
BASE and VAR share their vertex order (one base mesh, one procedure). Each REF vertex is
matched to its nearest FIT vertex (frame: obj = (-x, z, -y) * 1000 of Blender's world) and
moved by VAR - BASE at that vertex, faded to 0 towards the head: the head mesh keeps its place
and every other vertex is weighted by smoothstep(distance to the head mesh / --neck-fade-mm)
(assumed). Every shape key gets the same move, so the expressions stay deltas on the new rest.
Weights, bones, groups and the order are not touched. Exported with smooth normals (cc28445).

The report: per mesh, how many vertices matched FIT exactly (< 0.01 mm), the move (max,
median mm); with --joints/--quantities, the trunk's chest, waist and buttock section (C, B, D,
mm) on the Body mesh at the quantities' heights less pose_drop, for REF and OUT.

Exit 0 written; 2 could not run.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

_ADDON_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ADDON_PARENT = os.path.dirname(_ADDON_ROOT)
_ADDON_NAME = os.path.basename(_ADDON_ROOT)
sys.path.insert(0, _ADDON_ROOT)

TRUNK = (("chest", "chest_height"), ("waist", "waist_height"), ("buttock", "buttock_height"))


class CannotRun(RuntimeError):
    pass


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser(prog="body_variant")
    p.add_argument("ref")
    p.add_argument("out")
    p.add_argument("--fit", required=True)
    p.add_argument("--base", required=True)
    p.add_argument("--variant", required=True)
    p.add_argument("--joints", default="")
    p.add_argument("--quantities", default="")
    p.add_argument("--neck-fade-mm", type=float, default=60.0)
    p.add_argument("--report", default="")
    return p.parse_args(argv)


def read_obj_verts(path):
    if not os.path.isfile(path):
        raise CannotRun(f"no file {path}")
    return [tuple(map(float, l.split()[1:4])) for l in open(path, encoding="utf-8") if l.startswith("v ")]


def to_obj(p):
    return (-p[0] * 1000.0, p[2] * 1000.0, -p[1] * 1000.0)


def to_world(d):
    """A move in obj mm as a move in Blender's world (m)."""
    return (-d[0] / 1000.0, -d[2] / 1000.0, d[1] / 1000.0)


def smoothstep(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def trunk_sections(meshes, Q, drop):
    import numpy as np
    import mh_body_core as mb
    o = meshes["Body"]
    V = np.array([to_obj(tuple(o.matrix_world @ v.co)) for v in o.data.vertices])
    F = [list(p.vertices) for p in o.data.polygons]
    out = {}
    for nm, hk in TRUNK:
        s = mb.section(V, F, [0.0, Q[hk] - drop, 0.0], [0.0, 1.0, 0.0])
        out[nm] = None if s is None else {"C": round(s["perimeter"], 1), "B": round(s["breadth"], 1),
                                          "D": round(s["depth"], 1), "height": round(Q[hk] - drop, 1)}
    return out


def main():
    a = _args()
    try:
        import bpy
        from mathutils import Vector
        from mathutils.kdtree import KDTree
    except ImportError:
        print("body_variant -- could not run: needs bpy")
        return 2
    rep = {"args": vars(a)}
    try:
        fit, base, var = read_obj_verts(a.fit), read_obj_verts(a.base), read_obj_verts(a.variant)
        if not (len(fit) == len(base) == len(var)):
            raise CannotRun(f"vertex counts differ: fit {len(fit)}, base {len(base)}, variant {len(var)}")
        bpy.ops.wm.read_factory_settings(use_empty=True)
        if _ADDON_PARENT not in sys.path:
            sys.path.insert(0, _ADDON_PARENT)
        import addon_utils
        if addon_utils.enable(_ADDON_NAME, default_set=True) is None:
            raise CannotRun(f"could not enable addon '{_ADDON_NAME}'")
        if not os.path.isfile(a.ref):
            raise CannotRun(f"no file {a.ref}")
        bpy.ops.import_scene.fbx(filepath=a.ref)
        meshes = {o.name.rsplit("_", 1)[-1]: o for o in bpy.data.objects if o.type == 'MESH'}
        arm = next((o for o in bpy.data.objects if o.type == 'ARMATURE'), None)
        if set(meshes) != {"Arms", "Body", "Head"} or arm is None:
            raise CannotRun(f"expected Arms, Body, Head and an armature, found {sorted(meshes)}")
        Q = drop = None
        if a.joints and a.quantities:
            qs = json.load(open(a.quantities))
            qs = qs if isinstance(qs, list) else qs["quantities"]
            Q = {q["name"]: q["value"] for q in qs}
            drop = {q["name"]: q["value"] for q in json.load(open(a.joints))["quantities"]}["pose_drop"]
            rep["trunk_ref"] = trunk_sections(meshes, Q, drop)
        kd = KDTree(len(fit))
        for i, p in enumerate(fit):
            kd.insert(p, i)
        kd.balance()
        H = [to_obj(tuple(meshes["Head"].matrix_world @ v.co)) for v in meshes["Head"].data.vertices]
        kh = KDTree(len(H))
        for i, p in enumerate(H):
            kh.insert(p, i)
        kh.balance()
        rep["meshes"] = {}
        for tag in ("Arms", "Body", "Head"):
            o = meshes[tag]
            me = o.data
            inv = o.matrix_world.inverted().to_3x3()
            moves, exact = [], 0
            for v in me.vertices:
                if tag == "Head":
                    moves.append(Vector((0.0, 0.0, 0.0)))
                    continue
                p = to_obj(tuple(o.matrix_world @ v.co))
                _, i, dist = kd.find(p)
                exact += dist < 0.01
                w = smoothstep(kh.find(p)[2] / a.neck_fade_mm) if a.neck_fade_mm > 0 else 1.0
                d = [(var[i][k] - base[i][k]) * w for k in range(3)]
                moves.append(inv @ Vector(to_world(d)))
            blocks = list(me.shape_keys.key_blocks) if me.shape_keys else []
            for kb in blocks:
                for j, mv in enumerate(moves):
                    kb.data[j].co = kb.data[j].co + mv
            for j, mv in enumerate(moves):
                me.vertices[j].co = me.vertices[j].co + mv
            me.update()
            mm = sorted((o.matrix_world.to_3x3() @ mv).length * 1000.0 for mv in moves)
            rep["meshes"][tag] = {"vertices": len(me.vertices), "matched_exactly": exact if tag != "Head" else None,
                                  "moved_mm": {"max": round(mm[-1], 2), "median": round(mm[len(mm) // 2], 2)},
                                  "shape_keys_moved": len(blocks)}
        for o in meshes.values():
            bpy.context.view_layer.objects.active = o
            if o.data.has_custom_normals:
                bpy.ops.mesh.customdata_custom_splitnormals_clear()
            o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
            o.data.update()
        if Q is not None:
            rep["trunk_out"] = trunk_sections(meshes, Q, drop)
        bpy.ops.object.select_all(action='DESELECT')
        for o in list(meshes.values()) + [arm]:
            o.select_set(True)
        bpy.context.view_layer.objects.active = arm
        res = bpy.ops.pipe_sculpt.export_unity_fbx(filepath=a.out, only_selected=True)
        if res != {'FINISHED'}:
            raise CannotRun(f"export_unity_fbx returned {sorted(res)}")
    except CannotRun as e:
        print(f"body_variant -- could not run: {e}")
        return 2
    for tag, r in rep["meshes"].items():
        print(f"  {tag}: {r['vertices']} vertices, matched exactly {r['matched_exactly']}, moved max "
              f"{r['moved_mm']['max']} mm, median {r['moved_mm']['median']} mm, {r['shape_keys_moved']} keys")
    for k in ("trunk_ref", "trunk_out"):
        if k in rep:
            print(f"  {k}: " + ", ".join(f"{n} C {s['C']} B {s['B']} D {s['D']}" for n, s in rep[k].items() if s))
    if a.report:
        json.dump(rep, open(a.report, "w"), indent=1)
    print(f"body_variant: wrote {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
