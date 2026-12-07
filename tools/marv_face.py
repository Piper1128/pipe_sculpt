"""Sew the quad head (face_core / tools/face_head.py) onto a retopologised Marv body (bpy).

Marv's body carries the exterior's head: an ellipsoid on the neck frustum, no face. The
head built from `marv.face/1` ends in an opening that lies on Marv's neck, in the plane
through the throat and the nape (Marv lab H072). Here, after the body's own retopo, the
same way tools/marv_hands.py joins a hand:

1. the head OBJ (Marv's frame, mm) is read into Blender's frame with the joints file's
   axis matrix and unit, and every vertex is marked (attribute `marv_face` = 1). The head
   runs its own neck down Marv's frustum to a level ring at face_core.neck_end_y, under
   which the body's surface is the frustum alone (H073);
2. the body is bisected by the level plane `band` under that ring, only near the neck (a
   plane through the whole body would split the shoulders' quads too), and the faces
   above the cut that are connected to the old head are deleted;
3. the head is joined to the body and the two rings are bridged.

A first version cut the body at the tilted junction plane itself: there the body's
surface at the sides is the head ellipsoid's bulge (x 66 mm) and not the neck (53 mm), and
the bridge stood as a 13 mm ledge round the jaw (seen in a render, 2026-12-07).
"""
from __future__ import annotations

import math

FACE_ATTR = "marv_face"  # 1 = a vertex of the sewn-on head, 0 = the body


def junction_plane(neck):
    """The plane through Marv's throat and nape that holds the x axis, in Marv's frame:
    (point, unit normal pointing up). Only the control cuts there (H073): the head's
    opening lies in it when the head has no neck of its own (face_head --no-neck-down)."""
    T, B = neck["throat"], neck["nape"]
    dy, dz = B[1] - T[1], B[2] - T[2]
    n = (0.0, -dz, dy)
    if n[1] < 0.0:
        n = (0.0, dz, -dy)
    k = (n[1] ** 2 + n[2] ** 2) ** 0.5
    return tuple(T), (0.0, n[1] / k, n[2] / k)


def read_head(obj_text, joints_doc, core):
    """The head OBJ in Blender's frame: (verts, faces). `core` is marv_import_core."""
    parsed = core.parse_joints(joints_doc)
    m, s = parsed["matrix"], parsed["scale"]
    verts, faces = [], []
    for line in obj_text.splitlines():
        if line.startswith("v "):
            verts.append(core._transform(m, s, tuple(float(x) for x in line.split()[1:4])))
        elif line.startswith("f "):
            faces.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
    return verts, faces


def join_face(context, body, verts, faces, neck, end_y, joints_doc, core, band_mm, report,
              at_junction=False):
    """Replace the body's head by the head (verts, faces in Blender's frame), whose own
    neck ends in a level ring at end_y (Marv mm). band_mm: how far under it the body is cut.
    at_junction: the control, the first version's cut at the tilted junction plane."""
    import bmesh
    import bpy
    from mathutils import Vector

    parsed = core.parse_joints(joints_doc)
    m, s = parsed["matrix"], parsed["scale"]
    p0, n0 = junction_plane(neck) if at_junction else ((0.0, end_y, 0.0), (0.0, 1.0, 0.0))
    co = Vector(core._transform(m, s, p0))
    no = Vector(core._transform(m, 1.0, n0)).normalized()
    cut_co = co - no * (band_mm * s)
    axis_lo = Vector(core._transform(m, s, (0.0, neck["bottom"]["y"], 0.0)))
    axis_hi = Vector(core._transform(m, s, (0.0, neck["top"]["y"] + 400.0, 0.0)))
    axis = (axis_hi - axis_lo).normalized()
    reach = (max(neck["bottom"]["r"], neck["top"]["r"]) + 120.0) * s  # the head's breadth too

    me = bpy.data.meshes.new("marv_face_head")
    me.from_pydata(verts, [], faces)
    me.validate()
    head = bpy.data.objects.new(me.name, me)
    context.scene.collection.objects.link(head)
    mark = head.data.attributes.new(name=FACE_ATTR, type='INT', domain='POINT')
    for i in range(len(head.data.vertices)):
        mark.data[i].value = 1

    bm = bmesh.new()
    bm.from_mesh(body.data)

    def near_neck(v):
        d = v.co - axis_lo
        along = d.dot(axis)
        return along >= -10.0 * s and (d - axis * along).length <= reach

    near = [f for f in bm.faces if all(near_neck(v) for v in f.verts)]
    geom = list({v for f in near for v in f.verts}) + list({e for f in near for e in f.edges}) + near
    bmesh.ops.bisect_plane(bm, geom=geom, dist=1e-7, plane_co=cut_co, plane_no=no)

    def above(v):
        return (v.co - cut_co).dot(no) >= -1e-6

    def on_ring(v):
        return abs((v.co - cut_co).dot(no)) < 1e-6

    up = [f for f in bm.faces if all(above(v) for v in f.verts) and all(near_neck(v) for v in f.verts)]
    up_set = set(up)
    top = max(up, key=lambda f: (f.calc_center_median() - axis_lo).dot(axis))
    region, todo = {top}, [top]
    while todo:
        f = todo.pop()
        for e in f.edges:
            if on_ring(e.verts[0]) and on_ring(e.verts[1]):
                continue  # the cut ring: do not cross it
            for g in e.link_faces:
                if g in up_set and g not in region:
                    region.add(g)
                    todo.append(g)
    removed = len(region)
    bmesh.ops.delete(bm, geom=list(region), context='FACES')
    bm.to_mesh(body.data)
    bm.free()
    if body.data.attributes.get(FACE_ATTR) is None:
        body.data.attributes.new(name=FACE_ATTR, type='INT', domain='POINT')

    bpy.ops.object.select_all(action='DESELECT')
    head.select_set(True)
    body.select_set(True)
    context.view_layer.objects.active = body
    bpy.ops.object.join()

    bm = bmesh.new()
    bm.from_mesh(body.data)
    for seq in (bm.faces, bm.edges, bm.verts):
        for x in seq:
            x.select = False
    lay = bm.verts.layers.int.get(FACE_ATTR)
    bmesh_ring = [e for e in bm.edges if e.is_boundary
                  and all(on_ring(v) and near_neck(v) for v in e.verts)]
    # the head's opening: its border edges that lie on the junction plane (the eyes' holes
    # are borders too, far above it)
    head_ring = [e for e in bm.edges if e.is_boundary and all(v[lay] == 1 for v in e.verts)
                 and all(abs((v.co - co).dot(no)) < 1.0 * s for v in e.verts)]
    for e in bmesh_ring + head_ring:
        e.select = True
        for v in e.verts:
            v.select = True
    bm.to_mesh(body.data)
    bm.free()
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_mode(type='EDGE')
    try:
        bpy.ops.mesh.bridge_edge_loops()
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
    bm = bmesh.new()
    bm.from_mesh(body.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(body.data)
    borders = sum(1 for e in bm.edges if e.is_boundary)
    # The bridge: faces with a vertex of the head and one of the body. On a neck its faces
    # stand like the neck's own (normal near the horizontal, outward from the axis); a
    # ledge lies flat (normal near the axis). The tilt is the normal's angle out of the
    # plane square to the neck's axis.
    lay = bm.verts.layers.int.get(FACE_ATTR)
    tilt = []
    for f in bm.faces:
        marks = {v[lay] for v in f.verts}
        if marks == {0, 1}:
            n = f.normal
            along = abs(n.dot(axis))
            tilt.append(math.degrees(math.asin(min(1.0, along))))
    bm.free()
    report["face"] = {"head_verts": len(verts), "head_faces": len(faces),
                      "body_faces_removed": removed, "body_ring_edges": len(bmesh_ring),
                      "head_ring_edges": len(head_ring), "boundary_edges_after": borders,
                      "bridge_faces": len(tilt),
                      "bridge_max_tilt_deg": max(tilt) if tilt else None}
