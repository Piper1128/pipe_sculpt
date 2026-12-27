"""Give a rigged body smooth normals: one normal per vertex, as Unity computes them.

    python tools/smooth_normals.py RIG.fbx OUT_RIG.fbx [--report R.json] [--sabotage keep]

A body whose polygons are flat-shaded (or carry flat custom split normals)
makes Unity split every corner into its own vertex: the MH body came in at
166 850 Unity vertices with the file's normals and 51 615 with Unity's own
(IronCore lab 0934). The tool clears the custom split normals, marks every
polygon smooth, and exports with the addon's Unity exporter. Nothing else
is touched: no vertex, weight, shape key or bone moves.

Checks, on the exported file imported again:
  normals  every vertex has one normal across its corners (the worst angle of
           a corner from its vertex's mean <= --tol-deg),
  order    every mesh's vertices in the same order and place (<= 1e-5 m),
  weights  every vertex's groups and weights unchanged (<= 1e-6),
  keys     the shape keys' names and points unchanged (<= 1e-5 m),
  bones    every bone's rest head and tail unchanged (<= 1e-5 m).

  scale    every mesh node's 'Lcl Scaling' in the written file is 1 (tools/fbx_scale.py:
           the meshes' rotation and scale are applied before export; without it each pass
           multiplied the node scale by 0.01).

--sabotage keep: exports without smoothing; 'normals' must fail.
--sabotage scale: exports without applying the scale; 'scale' must fail.

Exit 0 = all hold; 1 = one failed; 2 = could not run.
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
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fbx_scale  # noqa: E402


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser(prog="smooth_normals")
    p.add_argument("rig")
    p.add_argument("out_rig")
    p.add_argument("--tol-deg", type=float, default=0.01)
    p.add_argument("--report", default="")
    p.add_argument("--sabotage", choices=("keep", "scale"), default="")
    return p.parse_args(argv)


class CannotRun(RuntimeError):
    pass


def _load(bpy, path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if _ADDON_PARENT not in sys.path:
        sys.path.insert(0, _ADDON_PARENT)
    import addon_utils
    if addon_utils.enable(_ADDON_NAME, default_set=True) is None:
        raise CannotRun(f"could not enable addon '{_ADDON_NAME}'")
    bpy.ops.import_scene.fbx(filepath=path)
    arms = [o for o in bpy.data.objects if o.type == 'ARMATURE']
    meshes = sorted((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: o.name)
    if len(arms) != 1 or not meshes:
        raise CannotRun(f"expected one armature and meshes, found {len(arms)} and {len(meshes)}")
    return arms[0], meshes


def _normals(o):
    """Corners, distinct (vertex, normal) pairs and the worst corner angle from its vertex's mean."""
    from mathutils import Vector
    me = o.data
    per = {}
    for i, loop in enumerate(me.loops):
        per.setdefault(loop.vertex_index, []).append(Vector(me.corner_normals[i].vector))
    worst, distinct = 0.0, 0
    for ns in per.values():
        mean = sum(ns, Vector()).normalized()
        worst = max(worst, max(math.degrees(n.angle(mean, 0.0)) for n in ns))
        distinct += len({tuple(round(c, 5) for c in n) for n in ns})
    return {"corners": len(me.loops), "vertices": len(me.vertices), "distinct_vertex_normals": distinct,
            "worst_corner_deg": round(worst, 4)}


def _state(arm, meshes):
    aw = arm.matrix_world
    s = {"bones": {b.name: (tuple(aw @ b.head_local), tuple(aw @ b.tail_local)) for b in arm.data.bones},
         "meshes": {}}
    for o in meshes:
        me = o.data
        names = [g.name for g in o.vertex_groups]
        mw = o.matrix_world  # local co differs between import and re-import (the unit scale)
        s["meshes"][o.name] = {
            "co": [tuple(mw @ v.co) for v in me.vertices],
            "groups": [sorted((names[g.group], g.weight) for g in v.groups) for v in me.vertices],
            "keys": {k.name: [tuple(mw @ p.co) for p in k.data] for k in me.shape_keys.key_blocks}
            if me.shape_keys else {},
        }
    return s


def _far(a, b):
    return max((abs(x - y) for x, y in zip(a, b)), default=0.0)


def _run(args, report):
    import bpy

    arm, meshes = _load(bpy, args.rig)
    report["before"] = {o.name: _normals(o) for o in meshes}
    before = _state(arm, meshes)
    if args.sabotage != "keep":
        for o in meshes:
            bpy.context.view_layer.objects.active = o
            if o.data.has_custom_normals:
                bpy.ops.mesh.customdata_custom_splitnormals_clear()
            o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
            o.data.update()
    if args.sabotage != "scale":
        fbx_scale.bake(bpy, meshes)
    bpy.ops.object.select_all(action='DESELECT')
    for o in meshes + [arm]:
        o.select_set(True)
    bpy.context.view_layer.objects.active = arm
    result = bpy.ops.pipe_sculpt.export_unity_fbx(filepath=args.out_rig, only_selected=True)
    if result != {'FINISHED'}:
        raise CannotRun(f"export_unity_fbx returned {sorted(result)}")
    report["out_rig_bytes"] = os.path.getsize(args.out_rig)
    report["fbx_node_scale"] = fbx_scale.node_scales(args.out_rig)

    arm2, meshes2 = _load(bpy, args.out_rig)
    report["after"] = {o.name: _normals(o) for o in meshes2}
    after = _state(arm2, meshes2)
    if sorted(before["meshes"]) != sorted(after["meshes"]):
        raise CannotRun(f"meshes differ: {sorted(before['meshes'])} -> {sorted(after['meshes'])}")
    order = weights = keys = 0.0
    keys_same = True
    for name, b in before["meshes"].items():
        a = after["meshes"][name]
        if len(a["co"]) != len(b["co"]):
            order = float("inf")
            continue
        order = max(order, max(_far(p, q) for p, q in zip(b["co"], a["co"])))
        for gb, ga in zip(b["groups"], a["groups"]):
            if [n for n, _ in gb] != [n for n, _ in ga]:
                weights = float("inf")
            else:
                weights = max(weights, _far([w for _, w in gb], [w for _, w in ga]))
        keys_same = keys_same and sorted(b["keys"]) == sorted(a["keys"])
        for k, pts in b["keys"].items():
            if k in a["keys"]:
                keys = max(keys, max(_far(p, q) for p, q in zip(pts, a["keys"][k])))
    bones = max(max(_far(h, after["bones"][n][0]), _far(t, after["bones"][n][1]))
                for n, (h, t) in before["bones"].items()) if set(before["bones"]) == set(after["bones"]) else float("inf")
    worst_n = max(v["worst_corner_deg"] for v in report["after"].values())
    report["order_worst_m"], report["weights_worst"], report["keys_worst_m"], report["bones_worst_m"] = (
        order, weights, keys, bones)
    # 1e-5 m: an export and re-import alone, without smoothing (--sabotage keep),
    # moves shape key points 1.3e-6 m (float32 through the unit scale).
    report["checks"] = {"normals": worst_n <= args.tol_deg, "order": order <= 1e-5, "weights": weights <= 1e-6,
                        "keys": keys_same and keys <= 1e-5, "bones": bones <= 1e-5,
                        "scale": bool(report["fbx_node_scale"]) and all(fbx_scale.is_one(v) for v in report["fbx_node_scale"].values())}
    return 0 if all(report["checks"].values()) else 1


def main():
    args = _args()
    report = {"rig": args.rig, "out_rig": args.out_rig, "sabotage": args.sabotage}
    try:
        code = _run(args, report)
    except Exception as e:  # noqa: BLE001 -- the report carries it
        report["exception"] = f"{type(e).__name__}: {e}"
        code = 2
    report["exit"] = code
    text = json.dumps(report, indent=1)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(text)
    print(text)
    sys.exit(code)


if __name__ == "__main__":
    main()
