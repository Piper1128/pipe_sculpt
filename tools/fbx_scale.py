"""Keep mesh node scale at 1 through a Blender FBX round trip (shared by the tools that re-export).

Blender's FBX import puts the file's unit scale into each mesh object's scale; the addon's Unity
exporter writes that scale back as the node's 'Lcl Scaling' and grows the vertices to match. So
every import/export pass multiplied the mesh node scale by 0.01: 1e-4 in Hreyfa's first rig,
1e-12 after four passes, and at 1e-14 Head points moved 0.8 mm (measured 2026-12-27, Hreyfa
journal #45-#46). bake() applies the meshes' rotation and scale before export (world positions
kept); node_scales() reads 'Lcl Scaling' of every mesh node back from the written file.
"""
from __future__ import annotations

TOL = 1e-5


def bake(bpy, meshes):
    bpy.ops.object.select_all(action='DESELECT')
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)


def node_scales(path):
    """{mesh name's last '_' part: [sx, sy, sz]} from the FBX file itself (default 1 when absent)."""
    from io_scene_fbx import parse_fbx
    root, _ver = parse_fbx.parse(path)
    objs = next(e for e in root.elems if e.id == b'Objects')
    out = {}
    for m in (e for e in objs.elems if e.id == b'Model' and e.props[2] == b'Mesh'):
        name = m.props[1].split(b'\x00')[0].decode()
        sc = [1.0, 1.0, 1.0]
        for pr in (e for e in m.elems if e.id == b'Properties70'):
            for q in pr.elems:
                if q.props[0] == b'Lcl Scaling':
                    sc = [float(x) for x in q.props[-3:]]
        out[name.rsplit("_", 1)[-1]] = sc
    return out


def is_one(sc):
    return sc is not None and all(abs(x - 1.0) <= TOL for x in sc)
