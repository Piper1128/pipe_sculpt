"""Marv's body on MakeHuman's mesh (Marv lab H093): posed, carried bone by bone, fitted to ANSUR.

    BPY_PYTHON tools/mh_body.py JOINTS QUANTITIES OUT.obj [--report R.json] [options]

JOINTS is mv-cli's humanoid joints JSON (its joints, arms_out_deg, legs_out_deg and the
quantity pose_drop); QUANTITIES the `exterior` verb's quantities (a list, or a result
holding one). Steps as mh_body_core.py's docstring; step 1 runs here, in Blender:
MakeHuman's joints as bones (mh_body_core.BONES), Blender's bone heat in mm (MakeHuman's
smallest triangles stay over Blender's cotangent epsilon at this scale: 0 unweighted is
reported, not assumed), the clavicles turned CLAV_SHARE of the arms' lowering, then arms and
legs set to Marv's angles in the frontal plane and each hand turned about its forearm so its
knuckles (index to little) run toward -z, as Marv's.

The report: unweighted vertices, the measures before and after the fit (limbs, trunk C/B/D,
crotch), the rounds' worst girth, topology, and the faces passing through each other
(faces sharing a vertex left out) in MakeHuman's own rest mesh and in the result.
Options for the controls: --iterations, --no-dense, --crotch-r, --no-crotch-knot, --arms-deg,
--legs-deg.
Exit 0 written, 2 could not run.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mh_body_core as mb  # noqa: E402


def args_after_dashes():
    return sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]


def overlaps(verts, faces):
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromPolygons([tuple(p) for p in verts], faces)
    return sum(1 for a, b in tree.overlap(tree) if a < b and not set(faces[a]) & set(faces[b]))


def crossing_corners(verts, faces, keep=None):
    """Corners of the face pairs passing through each other (sharing no vertex); with `keep`,
    only pairs whose two faces are both in it (face indices)."""
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromPolygons([tuple(p) for p in verts], faces)
    out = set()
    for a, b in tree.overlap(tree):
        if a < b and not set(faces[a]) & set(faces[b]) and (keep is None or (a in keep and b in keep)):
            out.update(faces[a])
            out.update(faces[b])
    return out


def untangle_crossings(verts, faces, keep=None):
    """H101: the faces passing through each other relaxed apart in place (PipeSculpt
    untangle_core, its region grown by rings; no source to project back on, so a corner
    stays where the relaxation puts it). Returns the vertices and untangle's log."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import untangle_core as uc
    edges = sorted({(min(a, b), max(a, b)) for f in faces for a, b in zip(f, f[1:] + f[:1])})
    coords, log = uc.untangle(verts, edges, lambda c: crossing_corners(c, faces, keep), lambda q: q)
    return [list(c) for c in coords], log


def subdivide(verts, faces, levels):
    """H102: Catmull-Clark `levels` times (Blender's subdivision surface, applied); the
    vertices and quads of the result."""
    import bpy
    me = bpy.data.meshes.new("sub")
    me.from_pydata([tuple(p) for p in verts], [], [list(f) for f in faces])
    ob = bpy.data.objects.new("sub", me)
    bpy.context.scene.collection.objects.link(ob)
    md = ob.modifiers.new("cc", "SUBSURF")
    md.levels = md.render_levels = levels
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    m2 = ev.to_mesh()
    V = [list(v.co) for v in m2.vertices]
    F = [list(p.vertices) for p in m2.polygons]
    ev.to_mesh_clear()
    bpy.data.objects.remove(ob)
    bpy.data.meshes.remove(me)
    return V, F


def pose(V, F, J, arms_deg, legs_deg, clav_share, fingers=True):
    """Step 1: MakeHuman's body (mm, its frame) posed as Marv; posed vertices, weights by
    bone, unweighted count and the joints carried by their bones."""
    import bpy
    from mathutils import Matrix, Vector
    bpy.ops.wm.read_factory_settings(use_empty=True)
    me = bpy.data.meshes.new("mh")
    me.from_pydata(V, [], F)
    ob = bpy.data.objects.new("mh", me)
    bpy.context.scene.collection.objects.link(ob)
    arm = bpy.data.armatures.new("A")
    ao = bpy.data.objects.new("A", arm)
    bpy.context.scene.collection.objects.link(ao)
    bpy.context.view_layer.objects.active = ao
    bpy.ops.object.mode_set(mode="EDIT")
    for name, h, t, parent in mb.bones(fingers):
        e = arm.edit_bones.new(name)
        e.head, e.tail = Vector(J[h]), Vector(J[t])
        if parent:
            e.parent = arm.edit_bones[parent]
    bpy.ops.object.mode_set(mode="OBJECT")
    ob.select_set(True)
    ao.select_set(True)
    bpy.context.view_layer.objects.active = ao
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    unweighted = sum(1 for v in ob.data.vertices if not any(x.weight > 1e-3 for x in v.groups))

    def target(sx, deg):
        a = math.radians(deg)
        return Vector((sx * math.sin(a), -math.cos(a), 0.0))

    def turn(pb, M):
        pb.matrix = M @ pb.matrix
        bpy.context.view_layer.update()

    about = lambda p, R: Matrix.Translation(p) @ R @ Matrix.Translation(-p)
    bpy.ops.object.mode_set(mode="POSE")
    P = ao.pose.bones
    sides = (("l", 1.0), ("r", -1.0))   # MakeHuman's left is +x
    for s, sx in sides:
        bpy.context.view_layer.update()
        cur = (P[f"uarm.{s}"].tail - P[f"uarm.{s}"].head).normalized()
        tgt = target(sx, arms_deg)
        turn(P[f"clav.{s}"], about(P[f"clav.{s}"].head, Matrix.Rotation(cur.angle(tgt) * clav_share, 4,
                                                                         cur.cross(tgt).normalized())))
    for s, sx in sides:
        for b, deg in ((f"uarm.{s}", arms_deg), (f"farm.{s}", arms_deg), (f"thigh.{s}", legs_deg),
                       (f"shin.{s}", legs_deg)):
            bpy.context.view_layer.update()
            cur = (P[b].tail - P[b].head).normalized()
            turn(P[b], about(P[b].head, cur.rotation_difference(target(sx, deg)).to_matrix().to_4x4()))

    def posed_point(bname, p):
        return P[bname].matrix @ arm.bones[bname].matrix_local.inverted() @ Vector(p)

    for s, sx in sides:
        bpy.context.view_layer.update()
        pb = P[f"hand.{s}"]
        axis = (pb.tail - pb.head).normalized()
        k = posed_point(pb.name, J[f"{s}-finger-5-2"]) - posed_point(pb.name, J[f"{s}-finger-2-2"])
        want = Vector((0.0, 0.0, -1.0))
        k_ = (k - axis * k.dot(axis)).normalized()
        w_ = (want - axis * want.dot(axis)).normalized()
        turn(pb, about(pb.head, Matrix.Rotation(math.atan2(axis.dot(k_.cross(w_)), k_.dot(w_)), 4, axis)))
    own = {}
    for k in J:
        for s in "lr":
            if k.startswith(f"{s}-finger") or k.startswith(f"{s}-hand-"):
                own[k] = f"hand.{s}"
            elif k == f"{s}-hand":
                own[k] = f"farm.{s}"
            elif k == f"{s}-elbow":
                own[k] = f"uarm.{s}"
            elif k in (f"{s}-shoulder", f"{s}-clavicle", f"{s}-scapula"):
                own[k] = f"clav.{s}"
            elif k == f"{s}-knee":
                own[k] = f"thigh.{s}"
            elif k == f"{s}-ankle":
                own[k] = f"shin.{s}"
            elif k.startswith(f"{s}-foot") or k.startswith(f"{s}-toe"):
                own[k] = f"foot.{s}"
    JP = {k: list(posed_point(own.get(k, "spine"), v)) for k, v in J.items()}
    bpy.ops.object.mode_set(mode="OBJECT")
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    m2 = ev.to_mesh()
    posed = [list(v.co) for v in m2.vertices]
    ev.to_mesh_clear()
    names = {g.index: g.name for g in ob.vertex_groups}
    W = [{names[x.group]: x.weight for x in v.groups if x.weight > 1e-4} for v in ob.data.vertices]
    return posed, W, unweighted, JP


def table(m):
    return {"limbs": {f"{a} {q}": [round(x, 2), round(y, 2)] for (a, q), (x, y) in m["limbs"].items()},
            "trunk": {k: {c: [round(x, 2), round(y, 2)] for c, (x, y) in d.items()} for k, d in m["trunk"].items()},
            "crotch": [round(x, 2) for x in m["crotch"]]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("joints")
    ap.add_argument("quantities")
    ap.add_argument("out")
    ap.add_argument("--report")
    ap.add_argument("--ref", default=mb.REF_DIR)
    ap.add_argument("--iterations", type=int, default=mb.ITERATIONS)
    ap.add_argument("--no-dense", action="store_true", help="only the measured stations (control)")
    ap.add_argument("--crotch-r", type=float, default=mb.CROTCH_R_MM, help="0: the crotch point alone (control)")
    ap.add_argument("--arms-deg", type=float, help="instead of the joints' arms_out_deg (control)")
    ap.add_argument("--legs-deg", type=float, help="instead of the joints' legs_out_deg (control)")
    ap.add_argument("--no-crotch-knot", action="store_true", help="the bones' stretch uniform (control)")
    ap.add_argument("--neck-head", help="H094: the head OBJ (ict_head.py --neck --neck-cut-only --neck-offset -24) "
                    "whose section in the junction plane the neck is fitted to")
    ap.add_argument("--seam-band", type=float, default=8.0,
                    help="H094: mm under the junction plane where the body is cut (marv_to_unity --face-band)")
    ap.add_argument("--head-shift", action="store_true",
                    help="H094 development: the head's carrier moved by the neck's offset before the spline "
                         "(male: 0, 38.8, -44.2 mm; seam bend 127 deg, so off by default)")
    ap.add_argument("--face", help="H094: marv.face/1 (the junction plane through throat and nape)")
    ap.add_argument("--clav-share", type=float, default=mb.CLAV_SHARE)
    ap.add_argument("--untangle", type=int, default=0, metavar="N",
                    help="H101: up to N cycles of relaxing faces that pass through each other after the fit "
                         "(with --neck-head, only below the seam band: the body's head is cut away); 0 = off")
    ap.add_argument("--untangle-refit", type=int, default=0, metavar="N",
                    help="after each untangle cycle, N more rounds of the section fit (0 = none)")
    ap.add_argument("--subdivide", type=int, default=0, metavar="N",
                    help="H102: Catmull-Clark N levels after the bone map, before the fit (0 = none)")
    ap.add_argument("--no-finger-bones", action="store_true",
                    help="H095 control: the hand carries MakeHuman's fingers whole (H093, H094)")
    a = ap.parse_args(args_after_dashes())
    rep = {"args": vars(a)}
    try:
        jd = json.load(open(a.joints))
        MJ = {j["name"]: j["center"] for j in jd["joints"]}
        drop = {q["name"]: q["value"] for q in jd["quantities"]}["pose_drop"]
        qd = json.load(open(a.quantities))
        quantities = qd if isinstance(qd, list) else qd["quantities"]
        Q = mb.targets(quantities, drop)
        V, F, J = mb.load_reference(a.ref)
    except (OSError, KeyError, ValueError) as e:
        print("could not run:", repr(e))
        return 2
    arms = jd["arms_out_deg"] if a.arms_deg is None else a.arms_deg
    legs = jd["legs_out_deg"] if a.legs_deg is None else a.legs_deg
    rep["mh_rest_overlaps"] = None
    posed, W, unw, JP = pose(V, F, J, arms, legs, a.clav_share, not a.no_finger_bones)
    rep["mh_rest_overlaps"] = overlaps(V, F)
    rep.update(arms_deg=arms, legs_deg=legs, pose_drop=drop, unweighted=unw)
    Vm, Fm, JPm = mb.to_marv(posed, F, JP, JP["l-upper-leg"][2])
    crotch = None if a.no_crotch_knot else Q["crotch_height"]
    Vb, heel = mb.bone_map(Vm, W, JPm, MJ, Q["foot_length"], crotch)
    rep["mh_heel_to_toe_mm"] = heel
    # H095: MakeHuman's finger joints (k-1..k-3) carried as the hand's or the phalanx's own
    # points, against Marv's (the knuckles land on his joints, or not)
    fb = not a.no_finger_bones
    pts, ws, want = [], [], []
    for s_, S in mb.SIDE.items():
        for k, Fn in enumerate(mb.FINGERS, start=1):
            for i, ph in enumerate(mb.PHALANGES, start=1):
                pts.append(JPm[f"{s_}-finger-{k}-{i}"])
                ws.append({f"f{k}{i}.{s_}" if fb else f"hand.{s_}": 1.0})
                want.append(MJ[f"{S}{Fn}{ph}"])
    Vj, _ = mb.bone_map(list(Vm) + pts, list(W) + ws, JPm, MJ, Q["foot_length"], crotch)
    err = sorted(math.dist(p, q) for p, q in zip(Vj[len(Vm):], want))
    rep["finger_joint_error_mm"] = [round(err[-1], 2), round(err[len(err) // 2], 2)]
    if a.subdivide:
        Vb, Fm = subdivide(Vb, Fm, a.subdivide)
        rep["subdivided"] = {"levels": a.subdivide, "verts": len(Vb), "faces": len(Fm)}
    rep["before"] = table(mb.measure(Vb, Fm, MJ, Q))
    neck = None
    if a.neck_head:
        nk = json.load(open(a.face))["neck"]
        p0, n0 = mb.junction_plane(nk)
        hv, hf = mb.read_obj(a.neck_head)
        neck = (hv, hf, p0, n0)
        ring = mb.neck_ring(hv, hf, p0, n0)
        if a.head_shift:
            # the head's carrier moved by the neck's offset, twice (the neck follows by its share)
            shift = [0.0, 0.0, 0.0]
            for _ in range(2):
                d = mb.neck_offset(Vb, Fm, ring, p0, n0)
                shift = [shift[k] + d[k] for k in range(3)]
                Vb, heel = mb.bone_map(Vm, W, JPm, MJ, Q["foot_length"], crotch, head_shift=shift)
            rep["head_shift_mm"] = [round(x, 2) for x in shift]
        rep["neck_gap_before_mm"] = [round(x, 2) for x in mb.neck_gap(Vb, Fm, ring, p0, n0)]
    Vf, rounds = mb.fit_sections(Vb, Fm, MJ, Q, a.iterations, dense=not a.no_dense, crotch_r=a.crotch_r,
                                 log=lambda s: print(s, flush=True), neck=neck)
    if neck is not None:
        rep["neck_gap_mm"] = [round(x, 2) for x in mb.neck_gap(Vf, Fm, ring, p0, n0)]
        # the faces that stay once the body is cut a.seam_band under the plane (H094)
        q = p0 - a.seam_band * n0
        kept = [f for f in Fm if all(sum((Vf[i][k] - q[k]) * n0[k] for k in range(3)) < 0 for i in f)]
        rep["overlaps_kept"] = overlaps(Vf, kept)
        rep["kept_faces"] = len(kept)
    if a.untangle:
        keep = None
        if neck is not None:
            q = p0 - a.seam_band * n0
            keep = {i for i, f in enumerate(Fm)
                    if all(sum((Vf[j][k] - q[k]) * n0[k] for k in range(3)) < 0 for j in f)}
        rep["overlaps_before_untangle"] = overlaps(Vf, Fm)
        rep["untangle"] = []
        for cycle in range(a.untangle):
            Vf, ulog = untangle_crossings(Vf, Fm, keep)
            c = {"untangle": ulog}
            if a.untangle_refit:
                # the relaxation moves the measured sections; fit them again from the untangled mesh
                Vf, rr = mb.fit_sections(Vf, Fm, MJ, Q, a.untangle_refit, dense=not a.no_dense,
                                         crotch_r=a.crotch_r, log=lambda s: print(s, flush=True), neck=neck)
                c["refit_rounds"] = [round(x, 5) for x in rr]
            c["crossing_corners"] = len(crossing_corners(Vf, Fm, keep))
            rep["untangle"].append(c)
            print("untangle cycle %d: %d crossing corners left" % (cycle, c["crossing_corners"]), flush=True)
            if not c["crossing_corners"]:
                break
    if neck is not None:
        # the kept faces' crossings as the body leaves (after any untangle; H101)
        rep["overlaps_kept_final"] = overlaps(Vf, kept)
    m = mb.measure(Vf, Fm, MJ, Q)
    rep["after"] = table(m)
    rep["rounds_worst_girth"] = [round(x, 5) for x in rounds]
    rep["worst_girth"] = round(mb.worst_girth(m), 5)
    rep["crotch_error"] = round(m["crotch"][0] / m["crotch"][1] - 1, 5)
    rep["topology"] = mb.topology(Fm)
    rep["overlaps"] = overlaps(Vf, Fm)
    rep["verts"] = len(Vf)
    groups = mb.marv_groups(Vf, Fm, jd["joints"])
    rep["groups"] = {g: groups.count(g) for g in sorted(set(groups))}
    with open(a.out, "w") as fh:
        fh.write("o MarvMakeHuman\n")
        for p in Vf:
            fh.write("v %.4f %.4f %.4f\n" % tuple(p))
        # faces by Marv bone, as mv-cli's body OBJ (marv_import_core needs the groups)
        for name in sorted(set(groups)):
            fh.write("g %s\n" % name)
            for g, b in zip(Fm, groups):
                if b == name:
                    fh.write("f " + " ".join(str(i + 1) for i in g) + "\n")
    if a.report:
        json.dump(rep, open(a.report, "w"), indent=1)
    print("unweighted %d, worst girth %.2f %%, crotch %+.2f %%, overlaps %d (MakeHuman's own %d), %s"
          % (unw, 100 * rep["worst_girth"], 100 * rep["crotch_error"], rep["overlaps"], rep["mh_rest_overlaps"],
             rep["topology"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
