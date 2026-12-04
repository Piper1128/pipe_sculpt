"""Join separately meshed hands onto a retopologised Marv body (Blender, bpy).

Marv's `exterior ... fingers` has fingers about 18 mm across with 4 mm between
them. The body's mesh (7 mm cells) and its Quadriflow retopo (about 10 mm
edges at the hand) cannot hold them, so each hand is meshed apart by Marv
(2 mm cells), closed by a flat cap where a cuboid's top face cuts the forearm.
Here, after the body's own retopo:

1. each hand OBJ is read (Marv's frame, mm) into Blender's frame with the same
   axis matrix and unit as the joints file. Marv writes it closed: the hand's
   exterior intersected with a box whose top is the cut plane, so the forearm
   ends in a flat cap (Quadriflow refuses an open mesh: measured, it returned
   CANCELLED and left 108 162 faces as they were);
2. the hand gets its own Quadriflow retopo and is cut clean 2 mm under the
   plane, which takes the cap off;
3. the body's own hand is cut away: the body is bisected `band` above that
   plane and the faces below it that are connected to the old hand are deleted;
4. the hand is joined to the body and the two rings are bridged.

The guides this follows: build the hand apart with the loops it needs, connect
it where little detail is needed (the forearm), weld the two (Lynda »Creating a
Game Character in Blender«, Packt »Squeaky Clean Topology in Blender« ch. 8,
the Polycount thread on wrist loops). Owner, 2026-12-04 14:10:14 UTC: »Vi prøver
med hele hånden for sig, se evt blender guides«.
"""
from __future__ import annotations

import collections


def _components(faces):
    """Connected components of a face list (vertex-shared), as lists of face indices."""
    parent = {}

    def find(a):
        while parent.setdefault(a, a) != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for f in faces:
        for v in f[1:]:
            ra, rb = find(f[0]), find(v)
            if ra != rb:
                parent[ra] = rb
    comps = collections.defaultdict(list)
    for i, f in enumerate(faces):
        comps[find(f[0])].append(i)
    return list(comps.values())


def read_hand(obj_text, joints_doc, core):
    """The hand's piece of a Marv OBJ in Blender's frame: (verts, faces, side, meta).

    `core` is marv_import_core. Marv writes the hand as its exterior intersected
    with a cuboid, without bone groups; the piece kept is the connected component
    with the most faces, and `side` is "L" when it lies at +X (PipeSculpt's .L)."""
    parsed = core.parse_joints(joints_doc)
    raw, faces = [], []
    for line in obj_text.splitlines():
        if line.startswith("v "):
            raw.append(tuple(float(x) for x in line.split()[1:4]))
        elif line.startswith("f "):
            faces.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
    m, s = parsed["matrix"], parsed["scale"]
    verts = [core._transform(m, s, p) for p in raw]

    comps = _components(faces)
    best = max(comps, key=len)
    xs = [verts[v][0] for i in best for v in faces[i]]
    side = "L" if sum(xs) > 0.0 else "R"  # PipeSculpt's .L bones sit at +X
    keep = sorted(best)
    used = sorted({v for i in keep for v in faces[i]})
    remap = {v: k for k, v in enumerate(used)}
    return ([verts[v] for v in used], [[remap[v] for v in faces[i]] for i in keep], side,
            {"components": len(comps), "kept_faces": len(keep)})


def _bisect_delete(bm, bmesh, z, keep_above):
    geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
    # bisect_plane's "outer" is the side the normal (+z) points to.
    bmesh.ops.bisect_plane(bm, geom=geom, dist=1e-7, plane_co=(0.0, 0.0, z),
                           plane_no=(0.0, 0.0, 1.0), clear_outer=not keep_above,
                           clear_inner=keep_above)


def join_hands(context, body, hands, cut_z, band, hand_faces, report):
    """Join each (verts, faces, side) hand onto `body` at the plane z = cut_z (m)."""
    import bmesh
    import bpy

    entries = []
    for verts, faces, side in hands:
        me = bpy.data.meshes.new(f"marv_hand_{side}")
        me.from_pydata(verts, [], faces)
        me.validate()
        ob = bpy.data.objects.new(me.name, me)
        context.scene.collection.objects.link(ob)
        bpy.ops.object.select_all(action='DESELECT')
        ob.select_set(True)
        context.view_layer.objects.active = ob
        source_faces = len(ob.data.polygons)
        bpy.ops.object.quadriflow_remesh(target_faces=hand_faces, use_preserve_boundary=False,
                                         use_mesh_symmetry=False, use_preserve_sharp=False,
                                         seed=0)
        retopo_faces = len(ob.data.polygons)
        if retopo_faces == source_faces:
            raise RuntimeError(f"Quadriflow left the {side} hand as it was ({source_faces} faces)")
        # A clean ring: everything at or above 2 mm under the cube's top goes.
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        _bisect_delete(bm, bmesh, cut_z - 0.002, keep_above=False)
        bm.to_mesh(ob.data)
        bm.free()
        hand_box = [min(v.co[k] for v in ob.data.vertices) for k in range(3)], \
                   [max(v.co[k] for v in ob.data.vertices) for k in range(3)]

        # The body: cut `band` higher; delete what hangs below it and touches the hand.
        bm = bmesh.new()
        bm.from_mesh(body.data)
        plane = cut_z + band
        lo, hi = hand_box
        # Bisect only the forearm: a plane through the whole body also splits the
        # hips' quads into n-gons, and the FBX's triangulation of those crossed
        # (measured: 308 crossing pairs at the hips against 0 before).
        def near_arm(f):
            return all(lo[0] - 0.03 <= v.co.x <= hi[0] + 0.03
                       and lo[1] - 0.03 <= v.co.y <= hi[1] + 0.03
                       and v.co.z <= plane + 0.03 for v in f.verts)
        faces = [f for f in bm.faces if near_arm(f)]
        geom = list({v for f in faces for v in f.verts}) + list({e for f in faces for e in f.edges}) + faces
        bmesh.ops.bisect_plane(bm, geom=geom, dist=1e-7, plane_co=(0.0, 0.0, plane),
                               plane_no=(0.0, 0.0, 1.0))
        cx, cy = (lo[0] + hi[0]) * 0.5, (lo[1] + hi[1]) * 0.5
        below = [f for f in bm.faces if all(v.co.z <= plane + 1e-6 for v in f.verts)]
        below_set = set(below)
        seed = min(below, key=lambda f: (f.calc_center_median().x - cx) ** 2
                   + (f.calc_center_median().y - cy) ** 2
                   + (f.calc_center_median().z - (lo[2] + hi[2]) * 0.5) ** 2)
        region, todo = {seed}, [seed]
        while todo:
            f = todo.pop()
            for e in f.edges:
                if abs(e.verts[0].co.z - plane) < 1e-6 and abs(e.verts[1].co.z - plane) < 1e-6:
                    continue  # the cut ring: do not cross it
                for g in e.link_faces:
                    if g in below_set and g not in region:
                        region.add(g)
                        todo.append(g)
        bmesh.ops.delete(bm, geom=list(region), context='FACES')
        bm.to_mesh(body.data)
        bm.free()
        entries.append({"side": side, "hand_retopo_faces": retopo_faces,
                        "hand_faces": len(ob.data.polygons),
                        "body_faces_removed": len(region)})

        # Join and bridge the two open rings nearest the plane.
        bpy.ops.object.select_all(action='DESELECT')
        ob.select_set(True)
        body.select_set(True)
        context.view_layer.objects.active = body
        bpy.ops.object.join()
        bm = bmesh.new()
        bm.from_mesh(body.data)
        boundary = [e for e in bm.edges if e.is_boundary]
        # Clear every selection flag: a face left selected (from_pydata selects all)
        # drags its edges into the bridge (measured: faces from one wrist to the other).
        for seq in (bm.faces, bm.edges, bm.verts):
            for x in seq:
                x.select = False
        def on_a_ring(v):
            return (min(abs(v.co.z - plane), abs(v.co.z - (cut_z - 0.002))) < 1e-4
                    and lo[0] - 0.05 <= v.co.x <= hi[0] + 0.05
                    and lo[1] - 0.05 <= v.co.y <= hi[1] + 0.05)
        near = [e for e in boundary if all(on_a_ring(v) for v in e.verts)]
        for e in near:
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
        entries[-1]["ring_edges"] = len(near)
    report["hands"] = entries
    bm = bmesh.new()
    bm.from_mesh(body.data)
    # The bridge and the hand's own retopo do not promise the body's winding.
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(body.data)
    report["hands_boundary_edges_after"] = sum(1 for e in bm.edges if e.is_boundary)
    bm.free()
