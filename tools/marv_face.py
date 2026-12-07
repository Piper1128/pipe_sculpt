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


SLAB_MM = 3.0        # assumed: the body's vertices within this of a level are its ring there
ON_NECK_MM = 0.5     # assumed: a level is the neck's when every such vertex is this close
RING_GAP_MM = 8.0    # assumed: the bridge's rings about this far apart


def neck_radius(neck, y):
    b, t = neck["bottom"], neck["top"]
    return b["r"] + (y - b["y"]) / (t["y"] - b["y"]) * (t["r"] - b["r"])


def find_cut(points, neck, end_y, band_mm):
    """The highest level y <= end_y - band_mm (1 mm steps, down to the frustum's bottom +
    SLAB_MM) where every point (Marv's frame, mm) within SLAB_MM of y lies within ON_NECK_MM
    of Marv's frustum. The retopo rounds the corner under the jaw (H074: 7.5 mm for the
    man, 15 mm under the end), so the cut is found on the body, not assumed (H075)."""
    y = end_y - band_mm
    floor = neck["bottom"]["y"] + SLAB_MM
    while y >= floor:
        slab = [p for p in points if abs(p[1] - y) <= SLAB_MM]
        if slab and max(abs((p[0] ** 2 + p[2] ** 2) ** 0.5 - neck_radius(neck, p[1]))
                        for p in slab) <= ON_NECK_MM:
            return y
        y -= 1.0
    raise RuntimeError("no level under the head's neck where the body is Marv's neck")


def join_face(context, body, verts, faces, neck, end_y, joints_doc, core, band_mm, report,
              at_junction=False, fixed_cut=False):
    """Replace the body's head by the head (verts, faces in Blender's frame), whose own
    neck ends in a level ring at end_y (Marv mm). The body is cut at find_cut's level, at
    least band_mm under it (fixed_cut: exactly band_mm, H074's cut, the control of H075).
    at_junction: the control of H073/H074, the first version's cut at the junction plane."""
    import bmesh
    import bpy
    from mathutils import Vector

    parsed = core.parse_joints(joints_doc)
    m, s = parsed["matrix"], parsed["scale"]
    p0, n0 = junction_plane(neck) if at_junction else ((0.0, end_y, 0.0), (0.0, 1.0, 0.0))
    co = Vector(core._transform(m, s, p0))
    no = Vector(core._transform(m, 1.0, n0)).normalized()
    drop = band_mm
    if not at_junction and not fixed_cut:
        # Marv's frame from Blender's: m is a signed axis permutation, its inverse m^T
        def to_marv(v):
            return tuple(sum(m[i][k] * v[i] for i in range(3)) / s for k in range(3))
        r_top = max(neck["bottom"]["r"], neck["top"]["r"]) + 40.0
        pts = [p for p in (to_marv(v.co) for v in body.data.vertices)
               if (p[0] ** 2 + p[2] ** 2) ** 0.5 < r_top and p[1] < end_y]
        drop = end_y - find_cut(pts, neck, end_y, band_mm)
    cut_co = co - no * (drop * s)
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
    cuts = 0 if at_junction else max(0, int(round(drop / RING_GAP_MM)) - 1)
    try:
        bpy.ops.mesh.bridge_edge_loops(number_cuts=cuts)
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
                      "cut_below_end_mm": drop, "bridge_cuts": cuts,
                      "bridge_faces": len(tilt),
                      "bridge_max_tilt_deg": max(tilt) if tilt else None}
