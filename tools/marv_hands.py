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


HAND_ATTR = "marv_hand"  # 1 = .L, 2 = .R, 0 = the body
FINGERS = ("thumb", "index", "middle", "ring", "pinky")


def finger_of(bone):
    """'ring_02.L' -> 'ring.L'; None for a bone that is not a finger's."""
    head = bone.split("_", 1)[0]
    if head in FINGERS and "_" in bone and bone[-2:] in (".L", ".R"):
        return head + bone[-2:]
    return None


def vertex_tags(obj_text):
    """Per-vertex bone of a Marv OBJ with groups (`g` per bone): (verts, tags).

    Marv assigns each triangle to a bone; a vertex takes the group that holds the
    most of its triangles (the first such group on a tie). Unused vertices: None."""
    verts, count, cur = [], [], None
    for line in obj_text.splitlines():
        if line.startswith("v "):
            verts.append(tuple(float(x) for x in line.split()[1:4]))
            count.append({})
        elif line.startswith("g "):
            cur = line.split(None, 1)[1].strip()
        elif line.startswith("f ") and cur is not None:
            for t in line.split()[1:]:
                c = count[int(t.split("/")[0]) - 1]
                c[cur] = c.get(cur, 0) + 1
    return verts, [_most(c) for c in count]


def _most(c):
    """The key with the largest count; the first inserted on a tie; None if empty."""
    best = None
    for g, n in c.items():
        if best is None or n > c[best]:
            best = g
    return best


def _normalise(w, keep=4):
    w = {b: x for b, x in w.items() if x > 1e-3}
    w = dict(sorted(w.items(), key=lambda kv: -kv[1])[:keep])
    total = sum(w.values())
    return {b: x / total for b, x in w.items()} if total > 0 else {}


def hand_weights(weights, region, tags, neighbours, passes=3, factor=0.5, hold_fingers=False):
    """New weights for the hand's vertices from their Marv bone tags.

    weights: per vertex {bone: w} (Heat's, all vertices); region: the hand's vertex
    indices; tags: {vertex: our bone name} for the region; neighbours: per vertex the
    adjacent vertex indices. A finger-tagged vertex starts at 1.0 on its bone and never
    takes weight of another finger's bones; any other tag keeps Heat's weights without
    finger bones (its own bone at 1.0 if nothing is left). Then `passes` rounds of
    smoothing inside the region (neighbours outside it count with their fixed weights),
    at most 4 bones per vertex. Returns {vertex: {bone: w}} for the region only."""
    out = {}
    for v in region:
        t = tags[v]
        if finger_of(t):
            out[v] = {t: 1.0}
        else:
            w = _normalise({b: x for b, x in weights[v].items() if not finger_of(b)})
            out[v] = w or {t: 1.0}
    for _ in range(passes):
        new = {}
        for v in region:
            own = finger_of(tags[v])
            if own and hold_fingers:
                # H096: a finger's own vertices keep their bone; only the palm blends
                new[v] = out[v]
                continue
            acc, n = {}, 0
            for u in neighbours[v]:
                wu = out.get(u, weights[u])
                n += 1
                for b, x in wu.items():
                    f = finger_of(b)
                    if own and f and f != own:
                        continue
                    acc[b] = acc.get(b, 0.0) + x
            mixed = {b: (1.0 - factor) * x for b, x in out[v].items()}
            if n:
                for b, x in acc.items():
                    mixed[b] = mixed.get(b, 0.0) + factor * x / n
            new[v] = _normalise(mixed)
        out = new
    return out


def hand_islands(region, tags, neighbours):
    """H097: the region taken from the tags, less what is not joined to its hand: per side
    the largest connected piece of region vertices; a piece elsewhere (a thigh's faces
    nearer the hanging thumb than the thigh's own bone) is dropped. Returns (kept, dropped)."""
    left = set(region)
    pieces = []
    while left:
        v0 = left.pop()
        piece, todo = [v0], [v0]
        while todo:
            v = todo.pop()
            for u in neighbours[v]:
                if u in left:
                    left.discard(u)
                    piece.append(u)
                    todo.append(u)
        pieces.append(piece)
    best = {}
    for p in pieces:
        side = collections.Counter(tags[v][-2:] for v in p).most_common(1)[0][0]
        if len(p) > len(best.get(side, [])):
            best[side] = p
    kept = sorted(v for p in best.values() for v in p)
    return kept, sorted(set(region) - set(kept))


def _smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3.0 - 2.0 * x)


def joint_band_weights(points, region, tags, bones, band, base=None):
    """H096: the hand's weights blended across each finger joint by position, not diffused.

    points: per vertex (x, y, z); region: the hand's vertex indices; tags: {vertex: bone};
    bones: {bone: (head, tail)} for 'hand.L'/'hand.R' and the fingers' 'index_01.L' ...;
    band: half the width over which a joint blends (the points' unit). A finger's vertex
    blends with its parent within band of its bone's head and with its child within band of
    the child's head, by a smoothstep along the bone; a palm vertex blends with the finger
    whose first joint is nearest. No vertex takes a second finger. base: per vertex the
    palm's own weights without finger bones (Heat's, for the wrist); {hand: 1} if missing.
    Returns {vertex: {bone: w}} for the region."""
    def along(x, b):
        h, t = bones[b]
        u = [t[k] - h[k] for k in range(3)]
        n = sum(c * c for c in u) ** 0.5
        return sum((x[k] - h[k]) * u[k] for k in range(3)) / n

    def ramp(x, b):  # 0 before the joint at b's head, 1 past it
        return _smooth((along(x, b) + band) / (2.0 * band))

    firsts = [b for b in bones if b[:-2].endswith("_01")]
    out = {}
    for v in region:
        t, x = tags[v], points[v]
        f = finger_of(t)
        if f:
            name, side = t[:-2], t[-2:]
            fing, i = name.split("_")
            i = int(i)
            parent = f"{fing}_{i - 1:02d}{side}" if i > 1 else f"hand{side}"
            child = f"{fing}_{i + 1:02d}{side}" if f"{fing}_{i + 1:02d}{side}" in bones else None
            wp = 1.0 - ramp(x, t) if parent in bones else 0.0
            wc = ramp(x, child) if child else 0.0
            w = {t: max(0.0, 1.0 - wp - wc)}
            if wp > 0:
                w[parent] = wp
            if wc > 0:
                w[child] = wc
        else:
            side = t[-2:] if t and t[-2:] in (".L", ".R") else None
            own = [b for b in firsts if b.endswith(side)] if side else []
            near = min(own, key=lambda b: sum((x[k] - bones[b][0][k]) ** 2 for k in range(3))) if own else None
            wc = ramp(x, near) if near else 0.0
            w = {b: y * (1.0 - wc) for b, y in ((base or {}).get(v) or {t: 1.0}).items()}
            if wc > 0:
                w[near] = w.get(near, 0.0) + wc
        tot = sum(w.values())
        out[v] = {b: y / tot for b, y in w.items() if y > 0}
    return out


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


def join_hands(context, body, hands, cut_z, band, hand_faces, report, untangle=None):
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
        # Quadriflow replaces the mesh in place; keep Marv's for Untangle to project onto.
        source = bpy.data.objects.new(me.name + "_source", me.copy()) if untangle else None
        bpy.ops.object.quadriflow_remesh(target_faces=hand_faces, use_preserve_boundary=False,
                                         use_mesh_symmetry=False, use_preserve_sharp=False,
                                         seed=0)
        retopo_faces = len(ob.data.polygons)
        if retopo_faces == source_faces:
            raise RuntimeError(f"Quadriflow left the {side} hand as it was ({source_faces} faces)")
        # The body's retopo is untangled (workflow_retopo); the hand's was not, and
        # its thumb root kept 2 folded edges at rest (Marv lab H068 (6), errata 0013).
        # Untangle on the closed hand, before the cap comes off.
        hand_untangle = None
        # Quadriflow's hand came out wound inwards: every corner pushed out along
        # its normal landed inside, and Untangle relaxed the whole hand (measured
        # 2026-12-08: 5652 of 5652 corners "bad" in every round). Wind it outwards.
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.to_mesh(ob.data)
        bm.free()
        if untangle:
            hand_untangle = untangle(ob, source)
            bpy.data.objects.remove(source)
        # A clean ring: everything at or above 2 mm under the cube's top goes.
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        _bisect_delete(bm, bmesh, cut_z - 0.002, keep_above=False)
        bm.to_mesh(ob.data)
        bm.free()
        # Mark the hand's own vertices: the join keeps the attribute (0 on the body),
        # and weight_hands reads it after Generate Rig, which clears vertex groups.
        mark = ob.data.attributes.new(name=HAND_ATTR, type='INT', domain='POINT')
        for i in range(len(ob.data.vertices)):
            mark.data[i].value = 1 if side == "L" else 2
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
                        "hand_untangle": str(hand_untangle) if untangle else "off",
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


def weight_hands(mesh, group_texts, doc, core, report, passes=3, factor=0.5, by_tags=False,
                 hold_fingers=False, joint_band_mm=0.0, islands=False):
    """Replace Heat's weights on the hand's own vertices with Marv's bone tags.

    group_texts: Marv OBJs with bone groups (`exterior ... fingers` meshed around each
    hand). Each vertex marked by join_hands takes the tag of the nearest vertex in
    them; hand_weights does the rest. Vertices of the body are not touched."""
    import mathutils

    parsed = core.parse_joints(doc)
    m, s = parsed["matrix"], parsed["scale"]
    pts, names = [], []
    for text in group_texts:
        verts, tags = vertex_tags(text)
        for p, t in zip(verts, tags):
            ours = core.UNITY_TO_PIPESCULPT.get(t) if t else None
            if ours:
                pts.append(core._transform(m, s, p))
                names.append(ours)
    if not pts:
        raise RuntimeError("no tagged vertex in the hand group OBJs")
    kd = mathutils.kdtree.KDTree(len(pts))
    for i, p in enumerate(pts):
        kd.insert(p, i)
    kd.balance()

    me = mesh.data
    if by_tags:
        # H095: no welded hand (MakeHuman's body has its own): the region is every vertex
        # whose nearest tagged vertex is a finger's or a hand's
        hands = {core.UNITY_TO_PIPESCULPT.get(f"{S}Hand") for S in ("Left", "Right")}
        region = [i for i in range(len(me.vertices))
                  if (lambda t: finger_of(t) or t in hands)(names[kd.find(me.vertices[i].co)[1]])]
        if islands:
            nb0 = [[] for _ in me.vertices]
            for e in me.edges:
                a, b = e.vertices
                nb0[a].append(b)
                nb0[b].append(a)
            tg = {i: names[kd.find(me.vertices[i].co)[1]] for i in region}
            region, dropped = hand_islands(region, tg, nb0)
            report.setdefault("notes", []).append(f"hand_islands dropped {len(dropped)}")
            report["hand_islands_dropped"] = len(dropped)
    else:
        mark = me.attributes.get(HAND_ATTR)
        if mark is None:
            raise RuntimeError(f"the mesh has no '{HAND_ATTR}' attribute (join_hands marks it)")
        region = [i for i in range(len(me.vertices)) if mark.data[i].value]
    gname = {g.index: g.name for g in mesh.vertex_groups}
    weights = [{gname[g.group]: g.weight for g in v.groups if g.weight > 0.0} for v in me.vertices]
    tags, dist = {}, []
    for i in region:
        _, j, d = kd.find(me.vertices[i].co)
        tags[i] = names[j]
        dist.append(d / s)  # the joints' unit (mm)
    nb = [[] for _ in me.vertices]
    for e in me.edges:
        a, b = e.vertices
        nb[a].append(b)
        nb[b].append(a)
    if joint_band_mm > 0:
        # H096: blend across each joint by position (the armature's bones, the mesh's frame)
        arm = mesh.modifiers["GTR Armature"].object
        M = mesh.matrix_world.inverted() @ arm.matrix_world
        bones = {b.name: (tuple(M @ b.head_local), tuple(M @ b.tail_local)) for b in arm.data.bones
                 if finger_of(b.name) or b.name.startswith("hand.")}
        base = {i: _normalise({b: x for b, x in weights[i].items() if not finger_of(b)}) for i in region}
        new = joint_band_weights([tuple(v.co) for v in me.vertices], region, tags, bones,
                                 joint_band_mm * s, base)
    else:
        new = hand_weights(weights, region, tags, nb, passes, factor, hold_fingers)
    for i, w in new.items():
        for g in mesh.vertex_groups:
            g.remove([i])
        for bone, x in w.items():
            if bone not in mesh.vertex_groups:
                raise RuntimeError(f"no vertex group for {bone}")
            mesh.vertex_groups[bone].add([i], x, 'REPLACE')
    dist.sort()
    report["hand_weights"] = {
        "region_vertices": len(region),
        "finger_tagged": sum(1 for i in region if finger_of(tags[i])),
        "tag_distance_mm_median": round(dist[len(dist) // 2], 3),
        "tag_distance_mm_max": round(dist[-1], 3),
        "passes": passes, "factor": factor, "hold_fingers": hold_fingers, "joint_band_mm": joint_band_mm,
    }
