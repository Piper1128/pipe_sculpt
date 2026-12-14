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
PART_ATTR = "marv_face_part"  # H077: which part of the face a vertex is (PART_* below)
PART_UPPER_LIP, PART_LOWER_LIP, PART_CORNER, PART_NOSE = 1, 2, 3, 4
PART_EYE_HOLE = {"left": 5, "right": 6}
PART_EYEBALL = {"left": 7, "right": 8}
PART_TONGUE = 9          # H081: the tongue, in the mouth bag, all the jaw's
INDEX_ATTR = "marv_face_index"  # H081: 1 + the vertex's index in the head OBJ (then the tongue); 0 = none
EYE_BONE = {"left": "eye.L", "right": "eye.R"}   # Marv's left (x < 0) is Blender's +X
UNITY_EYE = {"left": "LeftEye", "right": "RightEye"}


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


def find_cut(points, neck, end_y, band_mm):
    """The highest level y <= end_y - band_mm (1 mm steps, down to the frustum's bottom +
    SLAB_MM) where every point (Marv's frame, mm) within SLAB_MM of y lies within ON_NECK_MM
    of Marv's frustum. The retopo rounds the corner under the jaw (H074: 7.5 mm for the
    man, 15 mm under the end), so the cut is found on the body, not assumed (H075)."""
    import face_core  # the neck's sections (H083: an ellipse off the axis, or round)
    y = end_y - band_mm
    floor = neck["bottom"]["y"] + SLAB_MM
    while y >= floor:
        slab = [p for p in points if abs(p[1] - y) <= SLAB_MM]
        if slab and max(abs(face_core.neck_offset(neck, p)) for p in slab) <= ON_NECK_MM:
            return y
        y -= 1.0
    raise RuntimeError("no level under the head's neck where the body is Marv's neck")


def join_face(context, body, verts, faces, neck, end_y, joints_doc, core, band_mm, report,
              at_junction=False, fixed_cut=False, parts=None, head_offset_mm=0.0, match_ring=False,
              seam_rings=0, seam_iterations=10, seam_head_rings=None, seam_falloff=False):
    """Replace the body's head by the head (verts, faces in Blender's frame), whose own
    neck ends in a level ring at end_y (Marv mm). The body is cut at find_cut's level, at
    least band_mm under it (fixed_cut: exactly band_mm, H074's cut, the control of H075).
    at_junction: the control of H073/H074, the first version's cut at the junction plane;
    with a head cut head_offset_mm over it (H094: MakeHuman's neck, fitted to the head's
    own section in the plane, is cut there and the band between is bridged)."""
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
    ix = head.data.attributes.new(name=INDEX_ATTR, type='INT', domain='POINT')
    for i in range(len(head.data.vertices)):
        ix.data[i].value = i + 1
    if parts is not None:
        pa = head.data.attributes.new(name=PART_ATTR, type='INT', domain='POINT')
        for i, v in enumerate(parts):
            pa.data[i].value = v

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
                 and all(abs((v.co - co).dot(no) - head_offset_mm * s) < 1.0 * s for v in e.verts)]
    if match_ring and 0 < len(bmesh_ring) < len(head_ring):
        # H094: the body's ring split at its longest edges to the head's count, so the bridge
        # is quads (a fan of triangles where the counts differ bends the seam)
        extra = len(head_ring) - len(bmesh_ring)
        longest = sorted(bmesh_ring, key=lambda e: -e.calc_length())
        k = len(bmesh_ring)
        cuts = {e: extra // k + (1 if i < extra % k else 0) for i, e in enumerate(longest)}
        for c in sorted(set(cuts.values())):
            if c:
                bmesh.ops.subdivide_edges(bm, edges=[e for e, x in cuts.items() if x == c], cuts=c)
        bmesh_ring = [e for e in bm.edges if e.is_boundary
                      and all(on_ring(v) and near_neck(v) for v in e.verts)]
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
    if seam_rings > 0:
        # H094: the throat's corner spread over the seam's neighbourhood: the bridge's
        # vertices and seam_rings rings either side relaxed (the outermost ring held), so
        # the chin-neck angle is not taken in one edge
        lay0 = bm.verts.layers.int.get(FACE_ATTR)
        bm.verts.ensure_lookup_table()
        ring = {v for f in bm.faces if {x[lay0] for x in f.verts} == {0, 1} for v in f.verts}
        seen = set(ring)
        layers = [ring]
        for _ in range(seam_rings):
            nxt = {w for v in layers[-1] for e in v.link_edges for w in e.verts} - seen
            seen |= nxt
            layers.append(nxt)
        # H095: seam_head_rings caps how far into the head the relaxation reaches (None: as
        # far as the body); the head's vertices beyond it are held like the outermost ring
        hr = seam_rings if seam_head_rings is None else seam_head_rings
        depth = {v: i for i, layer in enumerate(layers) for v in layer}
        free = [v for v in seen if v not in layers[-1] and (v[lay0] != 1 or depth[v] < hr)]
        # H095: with seam_falloff the factor falls linearly with the ring's depth (0.5 at the
        # bridge, 0 at the held ring), so the held ring is not a crease
        groups = ([[v for v in free if depth[v] == k] for k in range(len(layers))] if seam_falloff
                  else [free])
        for _ in range(seam_iterations):
            for k, g in enumerate(groups):
                fac = 0.5 * (1.0 - k / (len(layers) - 1)) if seam_falloff else 0.5
                if g and fac > 0:
                    bmesh.ops.smooth_vert(bm, verts=g, factor=fac, use_axis_x=True, use_axis_y=True,
                                          use_axis_z=True)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    # H095: the bend over every edge with a face touching a moved vertex (the bridge's
    # measure alone missed folds in the relaxed rings)
    region_bend = []
    if seam_rings > 0:
        moved = set(free)
        for e in bm.edges:
            fs = e.link_faces
            if len(fs) == 2 and any(v in moved for f in fs for v in f.verts):
                region_bend.append(math.degrees(fs[0].normal.angle(fs[1].normal, 0.0)))
    bm.to_mesh(body.data)
    borders = sum(1 for e in bm.edges if e.is_boundary)
    # The bridge: faces with a vertex of the head and one of the body. On a neck its faces
    # stand like the neck's own (normal near the horizontal, outward from the axis); a
    # ledge lies flat (normal near the axis). The tilt is the normal's angle out of the
    # plane square to the neck's axis.
    lay = bm.verts.layers.int.get(FACE_ATTR)
    tilt = []
    bend = []
    bend_at = []
    for f in bm.faces:
        marks = {v[lay] for v in f.verts}
        if marks == {0, 1}:
            n = f.normal
            along = abs(n.dot(axis))
            tilt.append(math.degrees(math.asin(min(1.0, along))))
            # H094: the seam's bend, the largest angle between a bridge face and a face
            # beside it (a ledge is a bend; a smooth seam has the neck's own)
            for e in f.edges:
                for g in e.link_faces:
                    if g is not f:
                        bend.append(math.degrees(n.angle(g.normal, 0.0)))
                        # (angle, the bridge face's centre in Blender's frame / scale, its
                        # vertex count, whether the face beside it is the head's)
                        bend_at.append((bend[-1], [round(x / s, 1) for x in f.calc_center_median()],
                                        len(f.verts), {v[lay] for v in g.verts} == {1}))
    bm.free()
    report["face"] = {"head_verts": len(verts), "head_faces": len(faces),
                      "body_faces_removed": removed, "body_ring_edges": len(bmesh_ring),
                      "head_ring_edges": len(head_ring), "boundary_edges_after": borders,
                      "cut_below_end_mm": drop, "bridge_cuts": cuts,
                      "bridge_faces": len(tilt),
                      "bridge_max_tilt_deg": max(tilt) if tilt else None,
                      "bridge_max_bend_deg": max(bend) if bend else None,
                      "bridge_bend_p95_deg": sorted(bend)[int(0.95 * (len(bend) - 1))] if bend else None,
                      "bridge_bend_median_deg": sorted(bend)[len(bend) // 2] if bend else None,
                      "bridge_bend_worst": sorted(bend_at, key=lambda x: -x[0])[:8],
                      "seam_region_edges": len(region_bend),
                      "seam_region_max_bend_deg": max(region_bend) if region_bend else None,
                      "seam_region_folds_30": sum(1 for b in region_bend if b >= 30.0)}


# --------------------------------------------------------------- the jaw and the eyes (H077)

JAW_BAND_MM = 4.0        # assumed: the jaw's weight goes 1 -> 0 across this either side
JAW_FADE_MM = 8.0        # assumed: and fades out over this behind the jaw joint, above the throat
JAW_FREE_MM = 15.0       # assumed (H080): the jaw's weights are solved within this of the plane
CHIN_TOL_MM = 0.01       # H085: the chin's 1 reaches this far behind the menton's z: the menton
                         # vertex is fitted to the landmark and stored in float32 (as INDEX_ATTR's 0.01)
EYEBALL_N = 6            # the eyeball's cube-sphere resolution (6 x 6 quads per side)


def read_obj_marv(obj_text):
    """The head OBJ in Marv's frame: (verts, {tag: [0-based vertex ids]}) from
    face_core.write_obj's '# tag' lines."""
    verts, tags = [], {}
    for line in obj_text.splitlines():
        if line.startswith("v "):
            verts.append(tuple(float(x) for x in line.split()[1:4]))
        elif line.startswith("# tag "):
            f = line.split()
            tags[f[2]] = [int(t) - 1 for t in f[3:]]
    return verts, tags


def face_parts(verts, tags):
    """PART_* per head vertex (Marv's frame): the lip loop split at its corners (its
    extreme x) into upper and lower halves by their mean height, the nose, the eye holes."""
    parts = [0] * len(verts)
    lip = tags["lip_line"]
    n = len(lip)
    i0 = min(range(n), key=lambda k: verts[lip[k]][0])
    i1 = max(range(n), key=lambda k: verts[lip[k]][0])
    a = [lip[(i0 + k) % n] for k in range(1, (i1 - i0) % n)]
    b = [lip[(i1 + k) % n] for k in range(1, (i0 - i1) % n)]

    def mean_y(vs):
        return sum(verts[v][1] for v in vs) / len(vs)

    upper, lower = (a, b) if mean_y(a) > mean_y(b) else (b, a)
    for v in upper:
        parts[v] = PART_UPPER_LIP
    for v in lower:
        parts[v] = PART_LOWER_LIP
    parts[lip[i0]] = parts[lip[i1]] = PART_CORNER
    for v in tags.get("nose", []):
        parts[v] = PART_NOSE
    for side in ("left", "right"):
        for v in tags.get("eye_hole_" + side, []):
            parts[v] = PART_EYE_HOLE[side]
    return parts


def _face_joints(face_doc):
    j = {b["name"]: b for b in face_doc.get("joints", [])}
    missing = {"Jaw", "LeftEye", "RightEye"} - set(j)
    if missing:
        raise RuntimeError(f"marv.face/1 has no joint {sorted(missing)} (Marv H077)")
    return j


def add_face_bones(mesh, face_doc, joints_doc, core, meta_prop, report):
    """Jaw, LeftEye, RightEye from marv.face/1 into the mesh's bone metadata (meta_prop:
    rigging.META_PROP), parented to the head, before Generate Rig."""
    import json

    parsed = core.parse_joints(joints_doc)
    m, s = parsed["matrix"], parsed["scale"]
    payload = json.loads(mesh[meta_prop])
    ids = {b["id"] for b in payload["bones"]}
    if "head" not in ids:
        raise RuntimeError("the bone metadata has no head")
    added = []
    for name, b in _face_joints(face_doc).items():
        bone = core.UNITY_TO_PIPESCULPT[name]
        if bone in ids:
            continue
        payload["bones"].append({
            "id": bone, "parent": core.UNITY_TO_PIPESCULPT[b["parent"]],
            "head": list(core._transform(m, s, tuple(b["center"]))),
            "tail": list(core._transform(m, s, tuple(b["tail"]))),
            "kind": 'D',
        })
        added.append(bone)
    mesh[meta_prop] = json.dumps(payload)

    # one eyeball per eye, a separate island of the mesh, marked PART_EYEBALL
    import bmesh
    me = mesh.data
    if me.attributes.get(PART_ATTR) is None:
        raise RuntimeError(f"the mesh has no '{PART_ATTR}' (join_face marks it)")
    fj = _face_joints(face_doc)
    bm = bmesh.new()
    bm.from_mesh(me)
    layer = bm.verts.layers.int.get(PART_ATTR)
    counts = {}
    for side in ("left", "right"):
        j = fj[UNITY_EYE[side]]
        ev, ef = eyeball(j["center"], math.dist(j["center"], j["tail"]))
        new = [bm.verts.new(core._transform(m, s, tuple(p))) for p in ev]
        for v in new:
            v[layer] = PART_EYEBALL[side]
        for f in ef:
            bm.faces.new([new[k] for k in f])
        counts[side] = len(new)
    bm.to_mesh(me)
    bm.free()
    report.setdefault("face_bones", {}).update({"added": sorted(added), "eyeball_vertices": counts})


def _clamp01(x):
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def jaw_weight(p, jaw, corner, throat_z):
    """The jaw's weight at p (Marv's frame, mm): 1 under the plane through the jaw joints'
    line (along x through jaw) and the mouth's corners, 0 over it, linear across
    JAW_BAND_MM either side; faded to 0 over JAW_FADE_MM behind the jaw joint and over
    JAW_FADE_MM in front of the throat (the neck's front, under the jaw; the throat lies
    about as low as the menton, so a fade by height would take the chin, H077)."""
    dy, dz = corner[1] - jaw[1], corner[2] - jaw[2]
    k = math.hypot(dy, dz)
    ny, nz = -dz / k, dy / k          # perpendicular to (dy, dz) in the y-z plane
    if ny < 0.0:
        ny, nz = -ny, -nz             # pointing up
    d = (p[1] - jaw[1]) * ny + (p[2] - jaw[2]) * nz
    w = _clamp01(0.5 - d / (2.0 * JAW_BAND_MM))
    w *= _clamp01(1.0 + (p[2] - jaw[2]) / JAW_FADE_MM)
    w *= _clamp01((p[2] - throat_z) / JAW_FADE_MM)
    return w


def eyeball(centre, radius, n=EYEBALL_N):
    """A quad sphere (face_core.cube_sphere) of the radius about centre, Marv's frame:
    (verts, faces)."""
    import face_core
    m, _ = face_core.cube_sphere(n)
    return ([[centre[k] + radius * p[k] for k in range(3)] for p in m.verts],
            [list(f) for f in m.faces])


def mouth_box(points):
    """The box round the lips and the mouth bag (Marv's frame): |x| within the lips + 2 mm,
    y within the lips +- 3 mm, z from the lips' back less the bag's depth + 2 mm."""
    import face_core
    lx = max(abs(p[0]) for p in points) + 2.0
    ly0, ly1 = min(p[1] for p in points) - 3.0, max(p[1] for p in points) + 3.0
    z0 = min(p[2] for p in points) - face_core.MOUTH_BAG_DEPTH_MM - 2.0
    return lambda p: abs(p[0]) <= lx and ly0 <= p[1] <= ly1 and p[2] >= z0


def jaw_plane_d(p, jaw, corner):
    """Signed distance (mm, positive above) from the plane through the jaw joints' line
    (along x through jaw) and the mouth's corners."""
    dy, dz = corner[1] - jaw[1], corner[2] - jaw[2]
    k = math.hypot(dy, dz)
    ny, nz = -dz / k, dy / k
    if ny < 0.0:
        ny, nz = -ny, -nz
    return (p[1] - jaw[1]) * ny + (p[2] - jaw[2]) * nz


def solve_harmonic(fixed, free, nb, tol=1e-6, max_sweeps=5000):
    """Gauss-Seidel: every free vertex the mean of its neighbours (fixed or free) until no
    weight changes by tol. fixed {vertex: weight}; returns ({vertex: weight}, sweeps)."""
    w = dict(fixed)
    for i in free:
        w[i] = 0.5
    free_nb = {i: [j for j in nb[i] if j in w] for i in free}
    for sweep in range(1, max_sweeps + 1):
        change = 0.0
        for i in free:
            ns = free_nb[i]
            if not ns:
                continue
            x = sum(w[j] for j in ns) / len(ns)
            change = max(change, abs(x - w[i]))
            w[i] = x
        if change < tol:
            return w, sweep
    return w, max_sweeps


def jaw_weights(pm, parts, head, nb, jaw, corner, throat_z, free_mm=JAW_FREE_MM, chin_z=None,
                open_lips=False):
    """The jaw's weight per head vertex (Marv's frame), H080: fixed where the answer is
    known (the plane rule in the mouth's box and at the corners, 0 on the upper lip, the
    nose, free_mm over the plane, at the throat and behind the joint; 1 on the lower lip
    and free_mm under the plane), solved harmonically between; free_mm 0 keeps H077's
    plane rule. chin_z (Marv H084, the menton's z): the 1 under the plane only at z >=
    chin_z, the chin; under it, back to the throat, the weights are solved. Returns
    ({vertex: weight}, free vertices, sweeps). open_lips (Marv H092, ICT-FaceKit's open
    mouth: the lip border has an upper and a lower half of its own): the mouth's box is not
    used (its plane rule held the lower
    lip's skin at ~0.7 against a border of 1, and the lip rolled): the skin and the mouth
    socket between the lips are solved; the lips keep their 0 and 1 and the corners the
    plane rule."""
    plane_w = {i: jaw_weight(pm[i], jaw, corner, throat_z) for i in head}
    lips = [pm[i] for i in head if parts[i] in (PART_UPPER_LIP, PART_LOWER_LIP, PART_CORNER)]
    in_mouth = mouth_box(lips)
    fixed = {}
    for i in head:
        pv, p = parts[i], pm[i]
        d = jaw_plane_d(p, jaw, corner)
        if pv == PART_CORNER or (not open_lips and in_mouth(p)):
            fixed[i] = plane_w[i]
        elif pv in (PART_UPPER_LIP, PART_NOSE) or d >= free_mm or p[2] <= throat_z \
                or p[2] <= jaw[2] - JAW_FADE_MM:
            fixed[i] = 0.0
        elif pv == PART_LOWER_LIP or (d <= -free_mm and plane_w[i] == 1.0
                                      and (chin_z is None or p[2] >= chin_z - CHIN_TOL_MM)):
            fixed[i] = 1.0
    free = [i for i in head if i not in fixed]
    if free_mm > 0.0 and free:
        w, sweeps = solve_harmonic(fixed, free, nb)
        return w, free, sweeps
    return plane_w, [], 0


def weight_face(mesh, face_doc, joints_doc, core, report, heat_only=False, free_mm=JAW_FREE_MM,
                chin=True, open_lips=False):
    """After Generate Rig (Heat): the jaw's weights on the head's vertices from jaw_weight,
    the other bones' scaled by 1 minus it; one eyeball per eye joined to the mesh, every
    vertex 100 % its eye bone; no other vertex keeps an eye weight. heat_only: the jaw's
    weights stay Heat's (H077's control); the eyes are done the same."""
    import bmesh

    parsed = core.parse_joints(joints_doc)
    m, s = parsed["matrix"], parsed["scale"]

    def to_marv(v):
        return tuple(sum(m[i][k] * v[i] for i in range(3)) / s for k in range(3))

    fj = _face_joints(face_doc)
    lm = {l["name"]: l["at"] for l in face_doc["landmarks"]}
    jaw = fj["Jaw"]["center"]
    me = mesh.data
    part = me.attributes.get(PART_ATTR)
    mark = me.attributes.get(FACE_ATTR)
    if part is None or mark is None:
        raise RuntimeError(f"the mesh has no '{PART_ATTR}' / '{FACE_ATTR}' (join_face marks them)")
    head = [i for i in range(len(me.vertices)) if mark.data[i].value]
    pm = [to_marv(v.co) for v in me.vertices]
    corners = [pm[i] for i in head if part.data[i].value == PART_CORNER]
    if len(corners) != 2:
        raise RuntimeError(f"{len(corners)} mouth corners marked, 2 expected")
    corner = [(corners[0][k] + corners[1][k]) / 2 for k in range(3)]
    throat_z = face_doc["neck"]["throat"][2]

    for g in ("jaw", "eye.L", "eye.R"):
        if g not in mesh.vertex_groups:
            raise RuntimeError(f"no vertex group {g} (add_face_bones before Generate Rig)")
    gname = {g.index: g.name for g in mesh.vertex_groups}
    eye_groups = set(EYE_BONE.values())
    nb = [[] for _ in me.vertices]
    for e in me.edges:
        a, b = e.vertices
        nb[a].append(b)
        nb[b].append(a)
    # H084: the chin's rule (chin False: H080's, the control)
    chin_z = lm["menton"][2] if chin else None
    jaw_w, free, sweeps = jaw_weights(pm, [part.data[i].value for i in range(len(pm))], head, nb,
                                      jaw, corner, throat_z, free_mm, chin_z, open_lips)
    for i in head if not heat_only else []:
        w = jaw_w[i]
        old = {gname[g.group]: g.weight for g in me.vertices[i].groups
               if g.weight > 0.0 and gname[g.group] not in eye_groups and gname[g.group] != "jaw"}
        # Unity skins with 4 bones: the jaw takes one of them
        keep = 3 if w > 0.0 else 4
        old = dict(sorted(old.items(), key=lambda kv: -kv[1])[:keep])
        tot = sum(old.values())
        for g in mesh.vertex_groups:
            g.remove([i])
        if tot <= 0.0 and w < 1.0:
            old, tot = {"head": 1.0}, 1.0
        for b, x in old.items():
            if (1.0 - w) * x / tot > 0.0:
                mesh.vertex_groups[b].add([i], (1.0 - w) * x / tot, 'REPLACE')
        if w > 0.0:
            mesh.vertex_groups["jaw"].add([i], w, 'REPLACE')
    # no vertex but an eyeball's keeps an eye weight, and none off the head a jaw weight
    head_set = set(head)
    for i in range(len(me.vertices)):
        ws = {gname[g.group]: g.weight for g in me.vertices[i].groups if g.weight > 0.0}
        strip = eye_groups | ({"jaw"} if i not in head_set and not heat_only else set())
        if not strip & set(ws):
            continue
        for e in strip & set(ws):
            mesh.vertex_groups[e].remove([i])
        rest = {b: x for b, x in ws.items() if b not in strip}
        tot = sum(rest.values())
        if tot <= 0.0:
            mesh.vertex_groups["head"].add([i], 1.0, 'REPLACE')
            continue
        for b, x in rest.items():
            mesh.vertex_groups[b].add([i], x / tot, 'REPLACE')

    added = {side: [i for i in range(len(me.vertices)) if part.data[i].value == PART_EYEBALL[side]]
             for side in ("left", "right")}
    radius = {side: math.dist(fj[UNITY_EYE[side]]["center"], fj[UNITY_EYE[side]]["tail"])
              for side in ("left", "right")}
    for side, vs in added.items():
        if not vs:
            raise RuntimeError(f"no {side} eyeball (add_face_bones joins them)")
        for e in eye_groups:
            mesh.vertex_groups[e].remove(vs)
        for g in mesh.vertex_groups:
            g.remove(vs)
        mesh.vertex_groups[EYE_BONE[side]].add(vs, 1.0, 'REPLACE')
    tongue = [i for i in range(len(me.vertices)) if part.data[i].value == PART_TONGUE]
    if tongue:
        for g in mesh.vertex_groups:
            g.remove(tongue)
        mesh.vertex_groups["jaw"].add(tongue, 1.0, 'REPLACE')
    n0 = len(me.vertices)
    eyeball_set = {i for vs in added.values() for i in vs} | set(tongue)

    # the report: what H077 (3) and (4) read
    gname = {g.index: g.name for g in mesh.vertex_groups}
    pm = [to_marv(v.co) for v in me.vertices]

    def wt(i, b):
        return sum(g.weight for g in me.vertices[i].groups if gname[g.group] == b)

    lips = [i for i in head if part.data[i].value in (PART_UPPER_LIP, PART_LOWER_LIP)]
    half = (max(pm[i][0] for i in lips) - min(pm[i][0] for i in lips)) / 6.0
    up_mid = [i for i in head if part.data[i].value == PART_UPPER_LIP and abs(pm[i][0]) <= half]
    lo_mid = [i for i in head if part.data[i].value == PART_LOWER_LIP and abs(pm[i][0]) <= half]
    nose = [i for i in head if part.data[i].value == PART_NOSE]
    eye_y = min(lm["pupil_left"][1], lm["pupil_right"][1])
    above = [i for i in head if pm[i][1] > eye_y]
    ment = min(head, key=lambda i: math.dist(pm[i], lm["menton"]))
    eye_other = [i for i in range(n0) if i not in eyeball_set and any(gname[g.group] in eye_groups and g.weight > 0.0
                                             for g in me.vertices[i].groups)]
    ball_ok = all(abs(wt(i, EYE_BONE[side]) - 1.0) < 1e-6 and
                  sum(g.weight for g in me.vertices[i].groups if g.weight > 0.0) < 1.0 + 1e-6
                  for side, vs in added.items() for i in vs)
    hole_out = {}
    for side in ("left", "right"):
        c = fj[UNITY_EYE[side]]["center"]
        hole = [i for i in head if part.data[i].value == PART_EYE_HOLE[side]]
        hole_out[side] = max(math.dist(pm[i], c) - radius[side] for i in hole) if hole else None
    report["face_weights"] = {
        "heat_only": heat_only,
        "free_mm": free_mm,
        "free_vertices": len(free),
        "sweeps": sweeps,
        "jaw_lower_lip_middle_min": min(wt(i, "jaw") for i in lo_mid) if lo_mid else None,
        "jaw_upper_lip_middle_max": max(wt(i, "jaw") for i in up_mid) if up_mid else None,
        "jaw_menton_vertex": wt(ment, "jaw"),
        "jaw_menton_vertex_mm": math.dist(pm[ment], lm["menton"]),
        "jaw_nose_max": max(wt(i, "jaw") for i in nose) if nose else None,
        "jaw_above_eyes_max": max(wt(i, "jaw") for i in above) if above else None,
        "lip_middle_vertices": [len(up_mid), len(lo_mid)],
        "eyeballs_all_eye_bone": ball_ok,
        "eye_weight_outside_eyeballs": len(eye_other),
        "eye_hole_outside_eyeball_mm": hole_out,
        "head_vertices_inside_eyeballs": sum(
            1 for i in head for side in ("left", "right")
            if math.dist(pm[i], fj[UNITY_EYE[side]]["center"]) < radius[side] - 1e-6),
    }


def pose_jaw_check(context, mesh, face_doc, joints_doc, core, deg, report, glide_mm=0.0):
    """Turn the jaw deg about the jaw joints' line (Marv's x) and measure the evaluated mesh:
    the menton's vertex, the upper lip's middle, and the head faces that turn over outside
    a box round the lips and the mouth bag. glide_mm (Marv H092): the jaw also glides this
    far forward and face_shapes_core.JAW_GLIDE_DOWN per mm down, as jawOpen does (H084).
    The pose is reset after."""
    import mathutils

    parsed = core.parse_joints(joints_doc)
    m, s = parsed["matrix"], parsed["scale"]

    def to_marv(v):
        return tuple(sum(m[i][k] * v[i] for i in range(3)) / s for k in range(3))

    arm = mesh.modifiers["GTR Armature"].object
    pb = arm.pose.bones["jaw"]
    me = mesh.data
    part = me.attributes[PART_ATTR]
    mark = me.attributes[FACE_ATTR]
    head = [i for i in range(len(me.vertices)) if mark.data[i].value]
    lm = {l["name"]: l["at"] for l in face_doc["landmarks"]}

    def evaluated():
        dg = context.evaluated_depsgraph_get()
        ev = mesh.evaluated_get(dg)
        em = ev.to_mesh()
        co = [to_marv(mesh.matrix_world @ v.co) for v in em.vertices]
        nrm = [tuple(p.normal) for p in em.polygons]
        ev.to_mesh_clear()
        return co, nrm

    rest, n0 = evaluated()

    # H092: the head's faces that pass through each other (faces sharing a vertex left out),
    # at rest and posed; ICT-FaceKit's head has 64 such pairs of its own (H091)
    from mathutils.bvhtree import BVHTree
    hs = set(head)
    hpolys = [list(p.vertices) for p in me.polygons if all(v in hs for v in p.vertices)]

    def overlap(X):
        tree = BVHTree.FromPolygons([tuple(p) for p in X], hpolys)
        return [(a, b) for a, b in tree.overlap(tree)
                if a < b and not set(hpolys[a]) & set(hpolys[b])]

    def at(pairs, X):
        # each pair's centre at rest (Marv's frame) and its two faces' mean jaw weight
        jg = mesh.vertex_groups["jaw"].index
        jw = {}
        for p in hpolys:
            for v in p:
                if v not in jw:
                    jw[v] = sum(g.weight for g in me.vertices[v].groups if g.group == jg)
        out = []
        for a, b in pairs:
            vs = hpolys[a] + hpolys[b]
            c = [sum(rest[v][k] for v in vs) / len(vs) for k in range(3)]
            out.append([round(x, 1) for x in c]
                       + [round(sum(jw[v] for v in hpolys[f]) / len(hpolys[f]), 2) for f in (a, b)])
        return out
    axis = mathutils.Vector(core._transform(m, 1.0, (1.0, 0.0, 0.0))).normalized()
    head_co = arm.data.bones["jaw"].head_local  # armature space
    rot = (mathutils.Matrix.Translation(head_co) @ mathutils.Matrix.Rotation(math.radians(deg), 4, axis)
           @ mathutils.Matrix.Translation(-head_co))
    if glide_mm:
        import face_shapes_core as fsc
        g = core._transform(m, s, (0.0, -fsc.JAW_GLIDE_DOWN * glide_mm, glide_mm))
        g = arm.matrix_world.inverted().to_3x3() @ mathutils.Vector(g)
        rot = mathutils.Matrix.Translation(g) @ rot
    pb.matrix = rot @ pb.matrix
    context.view_layer.update()
    posed, n1 = evaluated()
    pb.matrix_basis = mathutils.Matrix.Identity(4)
    context.view_layer.update()

    lips = [i for i in head if part.data[i].value in (PART_UPPER_LIP, PART_LOWER_LIP, PART_CORNER)]
    in_box = mouth_box([rest[i] for i in lips])

    head_set = set(head)
    flips = 0
    turned = []  # [x, y, z (Marv, the face's centre), the jaw weight's min and max on it]
    for fi, poly in enumerate(me.polygons):
        vs = list(poly.vertices)
        if not all(v in head_set for v in vs) or any(in_box(rest[v]) for v in vs):
            continue
        if sum(a * b for a, b in zip(n0[fi], n1[fi])) < 0.0:
            flips += 1
            c = [sum(rest[v][k] for v in vs) / len(vs) for k in range(3)]
            jw = [sum(g.weight for g in me.vertices[v].groups
                      if mesh.vertex_groups[g.group].name == "jaw") for v in vs]
            turned.append([round(x, 1) for x in c] + [round(min(jw), 3), round(max(jw), 3)])
    ment = min(head, key=lambda i: math.dist(rest[i], lm["menton"]))
    up = [i for i in head if part.data[i].value == PART_UPPER_LIP]
    up_mid = min(up, key=lambda i: abs(rest[i][0]))
    lo = [i for i in head if part.data[i].value == PART_LOWER_LIP]
    lo_mid = min(lo, key=lambda i: abs(rest[i][0]))
    report["jaw_pose"] = {
        "deg": deg,
        "glide_mm": glide_mm,
        "menton_moved_mm": math.dist(rest[ment], posed[ment]),
        # Marv's frame, so the sign says which way the jaw turned (down: opens)
        "menton_move_marv": [posed[ment][k] - rest[ment][k] for k in range(3)],
        "upper_lip_middle_moved_mm": math.dist(rest[up_mid], posed[up_mid]),
        "lower_lip_middle_moved_mm": math.dist(rest[lo_mid], posed[lo_mid]),
        "head_faces_turned_outside_mouth": flips,
        "self_overlap_rest": len(overlap(rest)),
        "self_overlap_posed": len(overlap(posed)),
        "self_overlap_posed_at": at([p for p in overlap(posed) if p not in set(overlap(rest))], posed),
        "turned": turned,
    }


# --------------------------------------------------------------- the ARKit 52 shapes (H081)

def add_tongue(mesh, tongue_verts, tongue_faces, n_head, joints_doc, core, report):
    """The tongue (face_shapes_core.tongue, Marv's frame) as an island of the mesh, marked
    PART_TONGUE, its INDEX_ATTR continuing the head's (n_head + 1 ...)."""
    import bmesh

    parsed = core.parse_joints(joints_doc)
    m, s = parsed["matrix"], parsed["scale"]
    me = mesh.data
    if me.attributes.get(INDEX_ATTR) is None:
        raise RuntimeError(f"the mesh has no '{INDEX_ATTR}' (join_face marks it)")
    bm = bmesh.new()
    bm.from_mesh(me)
    lp = bm.verts.layers.int.get(PART_ATTR)
    li = bm.verts.layers.int.get(INDEX_ATTR)
    new = [bm.verts.new(core._transform(m, s, tuple(p))) for p in tongue_verts]
    for k, v in enumerate(new):
        v[lp] = PART_TONGUE
        v[li] = n_head + k + 1
    for f in tongue_faces:
        bm.faces.new([new[k] for k in f])
    bm.to_mesh(me)
    bm.free()
    report.setdefault("face_shapes", {})["tongue_vertices"] = len(new)


NECK_CARRY_K = 3


def neck_opening_of(faces):
    """The head OBJ's longest boundary loop by vertex count (its neck opening; the others are
    the eyes' holes), as a set of head indices."""
    use = {}
    for f in faces:
        for a in range(len(f)):
            e = (min(f[a], f[(a + 1) % len(f)]), max(f[a], f[(a + 1) % len(f)]))
            use[e] = use.get(e, 0) + 1
    adj = {}
    for (a, b), c in use.items():
        if c == 1:
            adj.setdefault(a, set()).add(b)
            adj.setdefault(b, set()).add(a)
    best, seen = set(), set()
    for s0 in adj:
        if s0 in seen:
            continue
        st, comp = [s0], set()
        while st:
            x = st.pop()
            if x not in comp:
                comp.add(x)
                st.extend(adj[x])
        seen |= comp
        if len(comp) > len(best):
            best = comp
    return best


def neck_carry(me, to_mesh, faces, sh, to_marv, reach):
    """{name: {mesh vertex: (dx, dy, dz)}} for the vertices off the head within reach (mm,
    Marv's frame) of the head's neck opening: the opening's moves, inverse-distance from its
    NECK_CARRY_K nearest vertices, times a smoothstep 1 at the opening, 0 at reach."""
    ring = sorted(neck_opening_of(faces))
    on_head = set(to_mesh.values())
    R = [to_marv(me.vertices[to_mesh[k]].co) for k in ring]
    near = []
    for i in range(len(me.vertices)):
        if i in on_head:
            continue
        p = to_marv(me.vertices[i].co)
        ds = sorted((math.dist(p, q), j) for j, q in enumerate(R))[:NECK_CARRY_K]
        if ds[0][0] >= reach:
            continue
        t = ds[0][0] / reach
        w = 1.0 - t * t * (3.0 - 2.0 * t)
        inv = [(1.0 / max(d, 1e-6), j) for d, j in ds]
        tot = sum(a for a, _ in inv)
        near.append((i, w, [(a / tot, ring[j]) for a, j in inv]))
    out = {}
    for name, d in sh.items():
        dd = {}
        for i, w, mix in near:
            v = [0.0, 0.0, 0.0]
            for a, k in mix:
                x = d.get(k)
                if x:
                    for c in range(3):
                        v[c] += a * x[c]
            if any(v):
                dd[i] = tuple(w * c for c in v)
        if dd:
            out[name] = dd
    return out


def add_shapes(mesh, verts, faces, parts, face_doc, joints_doc, core, shapes_core, report,
               sabotage_mirror=None, shapes_from=None, neck_carry_mm=0.0):
    """The ARKit 52 as shape keys on the mesh. verts, faces, parts: the head OBJ's (Marv's
    frame, doubles) followed by the tongue's; the jaw's weights are read from the mesh
    (weight_face), through INDEX_ATTR. Also measures H081 (2)-(5) on the keys as stored.
    shapes_from (H098): {ARKit name: {head vertex: (dx, dy, dz)}} (tools/ict_head.py --shapes,
    ICT's expressions carried through the fit); every name it has replaces the made one, and
    a head vertex the seam's relaxation moved still takes its index. neck_carry_mm (H099/H100):
    the head's neck opening moves with ICT's expressions (its throat); every vertex off the
    head within this distance of the opening takes the move of its nearest opening vertices
    (inverse-distance, 3), scaled by a smoothstep falling to 0 at the distance: the body's
    side of the seam goes with it."""
    parsed = core.parse_joints(joints_doc)
    m, s = parsed["matrix"], parsed["scale"]

    def to_marv(v):
        return tuple(sum(m[i][k] * v[i] for i in range(3)) / s for k in range(3))

    me = mesh.data
    ix = me.attributes.get(INDEX_ATTR)
    if ix is None:
        raise RuntimeError(f"the mesh has no '{INDEX_ATTR}'")
    # an index is taken only where the vertex still stands where the OBJ put it: a bridge's
    # new vertices may carry an interpolated index
    to_mesh, stray = {}, 0
    fa = me.attributes.get(FACE_ATTR)
    for i in range(len(me.vertices)):
        k = ix.data[i].value
        relaxed = shapes_from is not None and fa is not None and fa.data[i].value == 1
        if 0 < k <= len(verts) and (relaxed or math.dist(to_marv(me.vertices[i].co), verts[k - 1]) < 0.01):
            if k - 1 in to_mesh:
                raise RuntimeError(f"two vertices carry the index {k}")
            to_mesh[k - 1] = i
        elif k > 0:
            stray += 1
    if len(to_mesh) != len(verts):
        raise RuntimeError(f"{len(to_mesh)} vertices carry an index, {len(verts)} expected ({stray} stray)")
    report.setdefault("face_shapes", {})["stray_index_vertices"] = stray
    gj = mesh.vertex_groups["jaw"].index
    jaw_w = []
    for k in range(len(verts)):
        v = me.vertices[to_mesh[k]]
        jaw_w.append(sum(g.weight for g in v.groups if g.group == gj))
    if shapes_from is None:
        sh = shapes_core.shapes(verts, faces, parts, jaw_w, face_doc, sabotage_mirror=sabotage_mirror)
    else:
        # H098: ICT's carried shapes; tongueOut (ICT has none) made on Marv's tongue
        sh = {name: {int(k): tuple(v) for k, v in d.items()} for name, d in shapes_from.items()}
        sh["tongueOut"] = shapes_core.tongue_out(shapes_core._Face(verts, faces, parts, jaw_w, face_doc))
        missing = sorted(set(shapes_core.ARKIT_52) - set(sh))
        if missing:
            raise RuntimeError(f"shapes_from lacks {missing}")
        report.setdefault("face_shapes", {})["made_not_carried"] = ["tongueOut"]
    mmap = shapes_core.mirror_map(verts)
    mirror = shapes_core.mirror_error(sh, mmap)
    carry = neck_carry(me, to_mesh, faces, sh, to_marv, neck_carry_mm) if neck_carry_mm > 0.0 else {}
    if neck_carry_mm > 0.0:
        report.setdefault("face_shapes", {})["neck_carry"] = {
            "mm": neck_carry_mm, "vertices": len({i for d in carry.values() for i in d}),
            "max_mm": round(max((math.sqrt(sum(x * x for x in v)) for d in carry.values() for v in d.values()),
                                default=0.0), 3)}

    basis = mesh.shape_key_add(name="Basis", from_mix=False)
    for name in shapes_core.ARKIT_52:
        key = mesh.shape_key_add(name=name, from_mix=False)
        # Blender 5 gives a new key the value 1.0, and the FBX writes it as the channel's
        # DeformPercent: Unity would show every expression at 100 at rest
        key.value = 0.0
        for k, d in sh[name].items():
            i = to_mesh[k]
            dv = core._transform(m, s, d)
            co = basis.data[i].co
            key.data[i].co = (co[0] + dv[0], co[1] + dv[1], co[2] + dv[2])
        for i, d in carry.get(name, {}).items():
            dv = core._transform(m, s, d)
            co = basis.data[i].co
            key.data[i].co = (co[0] + dv[0], co[1] + dv[1], co[2] + dv[2])
    me.shape_keys.use_relative = True

    # H081 (2)-(5), on the keys as stored (float32, Blender's frame read back to Marv's)
    rest = [to_marv(basis.data[i].co) for i in range(len(me.vertices))]
    keys = me.shape_keys.key_blocks

    def posed(*ws):
        out = [list(p) for p in rest]
        for name, w in ws:
            kb = keys[name]
            for k in sh[name]:
                i = to_mesh[k]
                q = to_marv(kb.data[i].co)
                for a in range(3):
                    out[i][a] += w * (q[a] - rest[i][a])
        return out

    head_set = {i for i in range(len(me.vertices)) if me.attributes[FACE_ATTR].data[i].value}
    part = me.attributes[PART_ATTR]
    polys = [list(p.vertices) for p in me.polygons if all(v in head_set for v in p.vertices)]

    def normals(X):
        res = []
        for f in polys:
            nx = ny = nz = 0.0
            for a in range(len(f)):
                p, q = X[f[a]], X[f[(a + 1) % len(f)]]
                nx += (p[1] - q[1]) * (p[2] + q[2])
                ny += (p[2] - q[2]) * (p[0] + q[0])
                nz += (p[0] - q[0]) * (p[1] + q[1])
            res.append((nx, ny, nz))
        return res

    lips = [rest[i] for i in head_set if part.data[i].value in (PART_UPPER_LIP, PART_LOWER_LIP, PART_CORNER)]
    in_box = mouth_box(lips)
    outside = [fi for fi, f in enumerate(polys) if not any(in_box(rest[v]) for v in f)]
    n0 = normals(rest)
    moved, turned = {}, {}
    for name in shapes_core.ARKIT_52:
        X = posed((name, 1.0))
        moved[name] = max((math.dist(X[to_mesh[k]], rest[to_mesh[k]]) for k in sh[name]), default=0.0)
        n1 = normals(X)
        t = [fi for fi in outside if sum(a * b for a, b in zip(n0[fi], n1[fi])) < 0.0]
        if t:
            turned[name] = [len(t)] + [[round(sum(rest[v][a] for v in polys[fi]) / len(polys[fi]), 1)
                                        for a in range(3)] for fi in t[:6]]

    from mathutils.bvhtree import BVHTree
    out_set = set(outside)

    def overlap(X):
        # H084: pairs of head faces outside the mouth that pass through each other (faces
        # sharing a vertex are left out)
        tree = BVHTree.FromPolygons([tuple(p) for p in X], polys)
        return sum(1 for a, b in tree.overlap(tree)
                   if a < b and a in out_set and b in out_set and not set(polys[a]) & set(polys[b]))

    F = shapes_core._Face(verts, faces, parts, jaw_w, face_doc)
    blink = {}
    for nm, sd in shapes_core.SIDES:
        u, l = to_mesh[F.rim_middle(sd, True)], to_mesh[F.rim_middle(sd, False)]
        for w in (1.0, 0.5):
            X = posed(("eyeBlink" + nm, w))
            blink[f"{nm}@{w}"] = math.dist(X[u], X[l])
    # H087: the lids' gap where the eye is and the greatest along the opening, and the
    # head's self-overlap with both eyes shut
    lid_gap, lid_gap_max = {}, {}
    for nm, sd in shapes_core.SIDES:
        for w in (1.0, 0.5):
            X = posed(("eyeBlink" + nm, w))
            lid_gap[f"{nm}@{w}"] = F.lid_gap_at_centre(sd, lambda k, X=X: X[to_mesh[k]])
            lid_gap_max[f"{nm}@{w}"] = F.lid_gap_max(sd, lambda k, X=X: X[to_mesh[k]])
    Xb = posed(("eyeBlinkLeft", 1.0), ("eyeBlinkRight", 1.0))
    U = to_mesh[min(F.upper, key=lambda k: abs(verts[k][0]))]
    L = to_mesh[min(F.lower, key=lambda k: abs(verts[k][0]))]
    lm = {x["name"]: x["at"] for x in face_doc["landmarks"]}
    k_ment = min(range(len(verts)), key=lambda k: math.dist(verts[k], lm["menton"])
                 if parts[k] != shapes_core.PART_TONGUE else math.inf)
    ment = to_mesh[k_ment]
    Xo = posed(("jawOpen", 1.0))
    Xc = posed(("jawOpen", 1.0), ("mouthClose", 1.0))
    Xt = posed(("tongueOut", 1.0))
    tongue = [to_mesh[k] for k in F.tongue]
    tip = max(tongue, key=lambda i: Xt[i][2]) if tongue else None
    report.setdefault("face_shapes", {}).update({
        "keys": [kb.name for kb in keys],
        "mirror_error_mm": mirror,
        "mirror_pairs": len(mmap),
        "max_move_mm": moved,
        "turned_outside_mouth": turned,
        "blink_rim_middles_mm": blink,
        "blink_lid_gap_centre_mm": lid_gap,
        "blink_lid_gap_max_mm": lid_gap_max,
        "self_overlap_blink": overlap(Xb),
        "self_overlap_rest": overlap(rest),
        "self_overlap_jaw_open": overlap(Xo),
        "jaw_weight_menton": jaw_w[k_ment],
        "jaw_open_menton_mm": math.dist(Xo[ment], rest[ment]),
        "jaw_open_menton_move": [Xo[ment][a] - rest[ment][a] for a in range(3)],
        "lips_rest_mm": math.dist(rest[U], rest[L]),
        "lips_open_close_mm": math.dist(Xc[U], Xc[L]),
        "tongue_tip_z": Xt[tip][2] if tip is not None else None,
        "lower_lip_middle_z": rest[L][2],
        "sabotage_mirror": sabotage_mirror,
    })
