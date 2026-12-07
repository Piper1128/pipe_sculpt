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
              at_junction=False, fixed_cut=False, parts=None):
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


# --------------------------------------------------------------- the jaw and the eyes (H077)

JAW_BAND_MM = 4.0        # assumed: the jaw's weight goes 1 -> 0 across this either side
JAW_FADE_MM = 8.0        # assumed: and fades out over this behind the jaw joint, above the throat
JAW_FREE_MM = 15.0       # assumed (H080): the jaw's weights are solved within this of the plane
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


def weight_face(mesh, face_doc, joints_doc, core, report, heat_only=False, free_mm=JAW_FREE_MM):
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
    plane_w = {i: jaw_weight(pm[i], jaw, corner, throat_z) for i in head}
    lips = [pm[i] for i in head if part.data[i].value in (PART_UPPER_LIP, PART_LOWER_LIP, PART_CORNER)]
    in_mouth = mouth_box(lips)
    # H080: fixed where the answer is known, solved between; free_mm 0 keeps H077's plane rule
    fixed = {}
    for i in head:
        pv, p = part.data[i].value, pm[i]
        d = jaw_plane_d(p, jaw, corner)
        if pv == PART_CORNER or in_mouth(p):
            fixed[i] = plane_w[i]
        elif pv in (PART_UPPER_LIP, PART_NOSE) or d >= free_mm or p[2] <= throat_z \
                or p[2] <= jaw[2] - JAW_FADE_MM:
            fixed[i] = 0.0
        elif pv == PART_LOWER_LIP or (d <= -free_mm and plane_w[i] == 1.0):
            fixed[i] = 1.0
    free = [i for i in head if i not in fixed]
    sweeps = 0
    if free_mm > 0.0 and free:
        nb = [[] for _ in me.vertices]
        for e in me.edges:
            a, b = e.vertices
            nb[a].append(b)
            nb[b].append(a)
        jaw_w, sweeps = solve_harmonic(fixed, free, nb)
    else:
        jaw_w = plane_w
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
    n0 = len(me.vertices)
    eyeball_set = {i for vs in added.values() for i in vs}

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
        "free_vertices": len(free) if free_mm > 0.0 else 0,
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


def pose_jaw_check(context, mesh, face_doc, joints_doc, core, deg, report):
    """Turn the jaw deg about the jaw joints' line (Marv's x) and measure the evaluated mesh:
    the menton's vertex, the upper lip's middle, and the head faces that turn over outside
    a box round the lips and the mouth bag. The pose is reset after."""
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
    axis = mathutils.Vector(core._transform(m, 1.0, (1.0, 0.0, 0.0))).normalized()
    head_co = arm.data.bones["jaw"].head_local  # armature space
    rot = (mathutils.Matrix.Translation(head_co) @ mathutils.Matrix.Rotation(math.radians(deg), 4, axis)
           @ mathutils.Matrix.Translation(-head_co))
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
        "menton_moved_mm": math.dist(rest[ment], posed[ment]),
        "upper_lip_middle_moved_mm": math.dist(rest[up_mid], posed[up_mid]),
        "lower_lip_middle_moved_mm": math.dist(rest[lo_mid], posed[lo_mid]),
        "head_faces_turned_outside_mouth": flips,
        "turned": turned,
    }
