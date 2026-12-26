"""Do two body FBXs have the same meshes, topology and vertex order?

    BPY_PYTHON tools/same_order.py REF.fbx OTHER.fbx [--report R.json]
    BPY_PYTHON tools/same_order.py --make-reordered IN.fbx OUT.fbx [--mesh _Body]

Body variants (thin, heavy) are meant to share the reference body's vertex order, so that
anything keyed by vertex index (masks, source_vertex tables, blend data) carries over. The
check reads both files and, per mesh (matched by the name's last '_' part: Arms, Body, Head),
requires:
  counts    the same number of vertices and polygons,
  faces     every polygon's vertex indices identical, in order (the order and the topology),
  groups    the same vertex-group names, in order,
  keys      the same shape-key names, in order.
It also reports, per mesh, how far the vertices moved (max and median, mm) -- read, not judged.

--make-reordered: the sabotage. Reverses one mesh's vertex order with Blender's own
mesh.sort_elements (weights and shape keys follow the vertices) and exports with the addon's
Unity exporter. The check must then fail on 'faces' for that mesh and hold for the others.

Exit 0 = same; 1 = differs; 2 = could not run.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

_ADDON_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ADDON_PARENT = os.path.dirname(_ADDON_ROOT)
_ADDON_NAME = os.path.basename(_ADDON_ROOT)


class CannotRun(RuntimeError):
    pass


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser(prog="same_order")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--report", default="")
    p.add_argument("--make-reordered", action="store_true")
    p.add_argument("--mesh", default="Body")
    return p.parse_args(argv)


def _import(bpy, path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if not os.path.isfile(path):
        raise CannotRun(f"no file {path}")
    bpy.ops.import_scene.fbx(filepath=path)
    meshes = {o.name.rsplit("_", 1)[-1]: o for o in bpy.data.objects if o.type == 'MESH'}
    if not meshes:
        raise CannotRun(f"no mesh in {path}")
    return meshes


def _read(bpy, path):
    out = {}
    for tag, o in _import(bpy, path).items():
        me = o.data
        mw = o.matrix_world
        out[tag] = {
            "name": o.name,
            "co": [tuple(mw @ v.co) for v in me.vertices],
            "faces": [tuple(p.vertices) for p in me.polygons],
            "groups": [g.name for g in o.vertex_groups],
            "keys": [k.name for k in me.shape_keys.key_blocks] if me.shape_keys else [],
        }
    return out


def compare(A, B):
    """Per mesh tag: the four judged properties and the read displacement."""
    rep = {"meshes": {}, "same": True}
    for tag in sorted(set(A) | set(B)):
        if tag not in A or tag not in B:
            rep["meshes"][tag] = {"present": [tag in A, tag in B]}
            rep["same"] = False
            continue
        a, b = A[tag], B[tag]
        r = {
            "vertices": [len(a["co"]), len(b["co"])],
            "polygons": [len(a["faces"]), len(b["faces"])],
        }
        r["counts"] = r["vertices"][0] == r["vertices"][1] and r["polygons"][0] == r["polygons"][1]
        diff = [i for i, (fa, fb) in enumerate(zip(a["faces"], b["faces"])) if fa != fb]
        r["faces"] = r["counts"] and not diff
        r["faces_differing"] = len(diff) if r["counts"] else None
        r["first_differing_face"] = diff[0] if diff else None
        r["groups"] = a["groups"] == b["groups"]
        r["keys"] = a["keys"] == b["keys"]
        if r["counts"]:
            d = sorted(sum((x - y) ** 2 for x, y in zip(p, q)) ** 0.5 * 1000.0 for p, q in zip(a["co"], b["co"]))
            r["moved_mm"] = {"max": d[-1], "median": d[len(d) // 2]}
        ok = r["counts"] and r["faces"] and r["groups"] and r["keys"]
        r["same"] = ok
        rep["same"] = rep["same"] and ok
        rep["meshes"][tag] = r
    return rep


def make_reordered(bpy, src, dst, tag):
    meshes = _import(bpy, src)
    if tag not in meshes:
        raise CannotRun(f"no mesh *_{tag} in {src}")
    if _ADDON_PARENT not in sys.path:
        sys.path.insert(0, _ADDON_PARENT)
    import addon_utils
    if addon_utils.enable(_ADDON_NAME, default_set=True) is None:
        raise CannotRun(f"could not enable addon '{_ADDON_NAME}'")
    o = meshes[tag]
    first = tuple(o.data.vertices[0].co)
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.sort_elements(type='REVERSE', elements={'VERT'})
    bpy.ops.object.mode_set(mode='OBJECT')
    if tuple(o.data.vertices[-1].co) != first:
        raise CannotRun("sort_elements did not reverse the vertices")
    bpy.ops.object.select_all(action='SELECT')
    arms = [x for x in bpy.data.objects if x.type == 'ARMATURE']
    if arms:
        bpy.context.view_layer.objects.active = arms[0]
    res = bpy.ops.pipe_sculpt.export_unity_fbx(filepath=dst, only_selected=True)
    if 'FINISHED' not in res:
        raise CannotRun(f"export_unity_fbx returned {sorted(res)}")


def main():
    a = _args()
    try:
        import bpy
    except ImportError:
        print("same_order -- could not run: needs bpy")
        return 2
    try:
        if a.make_reordered:
            make_reordered(bpy, a.a, a.b, a.mesh)
            print(f"same_order: wrote {a.b} with *_{a.mesh}'s vertices reversed")
            return 0
        rep = compare(_read(bpy, a.a), _read(bpy, a.b))
    except CannotRun as e:
        print(f"same_order -- could not run: {e}")
        return 2
    rep["files"] = [os.path.abspath(a.a), os.path.abspath(a.b)]
    for tag, r in rep["meshes"].items():
        if "present" in r:
            print(f"  {tag}: present in A/B {r['present']} -> DIFFERS")
            continue
        mv = r.get("moved_mm", {})
        print(f"  {tag}: vertices {r['vertices']}, polygons {r['polygons']}, faces identical {r['faces']} "
              f"(differing {r['faces_differing']}), groups {r['groups']}, keys {r['keys']}; moved max "
              f"{mv.get('max', float('nan')):.2f} mm, median {mv.get('median', float('nan')):.2f} mm "
              f"-> {'same' if r['same'] else 'DIFFERS'}")
    print(f"same_order: {'same order' if rep['same'] else 'ORDER DIFFERS'}")
    if a.report:
        with open(a.report, "w") as fh:
            json.dump(rep, fh, indent=1)
    return 0 if rep["same"] else 1


if __name__ == "__main__":
    sys.exit(main())
