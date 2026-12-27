"""Add shape keys to a rigged body FBX from other FBXs with the same meshes and vertex order.

    BPY_PYTHON tools/add_shape_keys.py RIG.fbx OUT.fbx --key NAME=SRC.fbx [--key ...] [--report R.json]

Each SRC must have the same meshes as RIG (matched by the name's last '_' part), each with the
same vertex count and identical polygon vertex indices (the vertex order; tools/same_order.py's
'faces'). For every mesh a shape key NAME is added, relative to the basis, holding SRC's rest
positions (world, mapped into RIG's object frame), value 0. Nothing else is touched; the meshes
are exported smooth as RIG had them, with the addon's Unity exporter.

Use: body variants (tools/body_variant.py) as blend shapes on Hreyfa's straightened rig. A SRC
in Marv's turned_out rest is straightened with tools/straighten_rest.py first, with the joints
file the rig was straightened to.

Checks on OUT imported again: every key present with value 0; per mesh and key, the key's points
equal SRC's rest within 1e-5 m; the basis equals RIG's within 1e-5 m; the other keys unchanged.
Before export the meshes' object rotation and scale are applied (their world positions kept), so
OUT's mesh nodes carry scale 1. Without it every pass through Blender multiplied the node scale by
0.01: 1e-4 in Hreyfa's first rig, 1e-12 after four passes, and 1e-14 moved Head points 0.8 mm
(measured 2026-12-27; IronCore's body mask searches node scales 1e-6..1e2 only). OUT's
'Lcl Scaling' per mesh node is read back from the file into the report ("fbx_node_scale") and
must be 1 within 1e-5. --no-bake-scale skips the apply: the sabotage, which must fail.
Normals: every corner normal of OUT (world frame) lies within 1 degree of RIG's. At node scale
1e-12 Blender lost the smooth normals (worst corner 127 degrees in Body) while every position
held, and nothing here looked at normals. --judge OUT runs only the checks that need no SRC
(basis, old keys, node scale, normals) on an existing OUT against RIG: the known case is
Hreyfa c4db872's rig (sha e077e036) against 3498e86, which must fail on normals.
Exit 0 = written and all hold; 1 = a check failed or a SRC's order differs; 2 = could not run.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

_ADDON_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ADDON_PARENT = os.path.dirname(_ADDON_ROOT)
_ADDON_NAME = os.path.basename(_ADDON_ROOT)
TOL_M = 1e-5
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fbx_scale  # noqa: E402


class CannotRun(RuntimeError):
    pass


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser(prog="add_shape_keys")
    p.add_argument("rig")
    p.add_argument("out")
    p.add_argument("--key", action="append", default=[], metavar="NAME=SRC.fbx")
    p.add_argument("--judge", default="", metavar="OUT.fbx", help="judge an existing OUT against RIG; no keys")
    p.add_argument("--report", default="")
    p.add_argument("--no-bake-scale", action="store_true", help="sabotage: keep the object scale")
    return p.parse_args(argv)


def _import(bpy, path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if not os.path.isfile(path):
        raise CannotRun(f"no file {path}")
    bpy.ops.import_scene.fbx(filepath=path)
    return {o.name.rsplit("_", 1)[-1]: o for o in bpy.data.objects if o.type == 'MESH'}


def _snapshot(meshes):
    out = {}
    for tag, o in meshes.items():
        me = o.data
        # normals into the world frame by the rotation alone: inverting a 3x3 with scale 1e-12
        # underflows float32 (determinant 1e-36), and the scale is uniform within 1e-7
        n3 = o.matrix_world.to_quaternion().to_matrix()
        out[tag] = {"co": [tuple(o.matrix_world @ v.co) for v in me.vertices],
                    "faces": [tuple(p.vertices) for p in me.polygons],
                    "keys": {k.name: [tuple(o.matrix_world @ d.co) for d in k.data]
                             for k in (me.shape_keys.key_blocks if me.shape_keys else [])},
                    "normals": [tuple((n3 @ c.vector).normalized()) for c in me.corner_normals]}
    return out


def _worst_deg(a, b):
    import math
    return max(math.degrees(math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(p, q))))))
               for p, q in zip(a, b))


def _worst(a, b):
    return max(sum((x - y) ** 2 for x, y in zip(p, q)) ** 0.5 for p, q in zip(a, b))


def main():
    a = _args()
    try:
        import bpy
        from mathutils import Vector
    except ImportError:
        print("add_shape_keys -- could not run: needs bpy")
        return 2
    rep = {"keys": {}, "checks": {}}
    if not a.key and not a.judge:
        print("add_shape_keys -- could not run: give --key NAME=SRC.fbx (or --judge OUT.fbx)")
        return 2
    try:
        pairs = []
        for k in a.key:
            if "=" not in k:
                raise CannotRun(f"--key {k!r}: expected NAME=SRC.fbx")
            pairs.append(tuple(k.split("=", 1)))
        srcs = {}
        for name, path in pairs:
            srcs[name] = _snapshot(_import(bpy, path))
        meshes = _import(bpy, a.rig)
        before = _snapshot(meshes)
        for name, S in srcs.items():
            if set(S) != set(before):
                raise CannotRun(f"{name}: meshes {sorted(S)} against the rig's {sorted(before)}")
            for tag in before:
                if S[tag]["faces"] != before[tag]["faces"]:
                    print(f"add_shape_keys: {name}: {tag}'s vertex order or topology differs from the rig's")
                    return 1
            if name in before[next(iter(before))]["keys"]:
                raise CannotRun(f"the rig already has a key {name!r}")
        if _ADDON_PARENT not in sys.path:
            sys.path.insert(0, _ADDON_PARENT)
        import addon_utils
        if addon_utils.enable(_ADDON_NAME, default_set=True) is None:
            raise CannotRun(f"could not enable addon '{_ADDON_NAME}'")
        for name, S in srcs.items():
            for tag, o in meshes.items():
                if o.data.shape_keys is None:
                    o.shape_key_add(name="Basis", from_mix=False)
                kb = o.shape_key_add(name=name, from_mix=False)
                kb.value = 0.0
                inv = o.matrix_world.inverted()
                for j, p in enumerate(S[tag]["co"]):
                    kb.data[j].co = inv @ Vector(p)
                rep["keys"].setdefault(name, {})[tag] = {
                    "moved_max_mm": round(_worst(S[tag]["co"], before[tag]["co"]) * 1000.0, 3)}
        if a.judge:
            a.out = a.judge
        arm = next((o for o in bpy.data.objects if o.type == 'ARMATURE'), None)
        if a.judge:
            pass
        elif not a.no_bake_scale:
            fbx_scale.bake(bpy, list(meshes.values()))
        if not a.judge:
            bpy.ops.object.select_all(action='DESELECT')
            for o in list(meshes.values()) + ([arm] if arm else []):
                o.select_set(True)
            bpy.context.view_layer.objects.active = arm or next(iter(meshes.values()))
            res = bpy.ops.pipe_sculpt.export_unity_fbx(filepath=a.out, only_selected=True)
            if res != {'FINISHED'}:
                raise CannotRun(f"export_unity_fbx returned {sorted(res)}")
        after_meshes = _import(bpy, a.out)
        values = {tag: {k.name: k.value for k in o.data.shape_keys.key_blocks} for tag, o in after_meshes.items()}
        after = _snapshot(after_meshes)
        node_scale = fbx_scale.node_scales(a.out)
    except CannotRun as e:
        print(f"add_shape_keys -- could not run: {e}")
        return 2
    ok = True
    for tag in before:
        c = {"basis_mm": round(_worst(after[tag]["co"], before[tag]["co"]) * 1000.0, 5)}
        good = c["basis_mm"] <= TOL_M * 1000.0
        c["normals_worst_deg"] = round(_worst_deg(after[tag]["normals"], before[tag]["normals"]), 4)
        good = good and c["normals_worst_deg"] <= 1.0
        old = [k for k in before[tag]["keys"] if k != "Basis"]
        c["old_keys_worst_mm"] = round(max((_worst(after[tag]["keys"].get(k, [(9e9,) * 3]), before[tag]["keys"][k])
                                            for k in old), default=0.0) * 1000.0, 5)
        good = good and c["old_keys_worst_mm"] <= TOL_M * 1000.0
        for name, S in srcs.items():
            got = after[tag]["keys"].get(name)
            c[name + "_mm"] = None if got is None else round(_worst(got, S[tag]["co"]) * 1000.0, 5)
            c[name + "_value"] = values[tag].get(name)
            good = good and got is not None and c[name + "_mm"] <= TOL_M * 1000.0 and values[tag].get(name) == 0.0
        ns = node_scale.get(tag)
        c["fbx_node_scale"] = ns
        good = good and fbx_scale.is_one(ns)
        c["holds"] = good
        ok = ok and good
        rep["checks"][tag] = c
        print(f"  {tag}: " + ", ".join(f"{k} {v}" for k, v in c.items()))
    for name, d in rep["keys"].items():
        print(f"  key {name}: largest move " + ", ".join(f"{t} {v['moved_max_mm']} mm" for t, v in d.items()))
    if a.report:
        json.dump(rep, open(a.report, "w"), indent=1)
    print(f"add_shape_keys: {'holds' if ok else 'FAILS'}, wrote {a.out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
