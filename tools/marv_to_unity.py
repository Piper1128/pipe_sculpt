"""Headless Marv -> Unity Humanoid FBX: import, retopo, UV, Generate Rig, validate, export.

Runs the addon's own operators in order, so it measures the shipped code,
not a copy. Works in Blender or with the `bpy` module from pip:

    blender -b --python tools/marv_to_unity.py -- joints.json out.fbx [options]
    python  tools/marv_to_unity.py joints.json out.fbx [options]      # pip bpy

Options:
    --obj PATH           body mesh (default: 'mesh' field in joints.json)
    --target-faces N     retopo target; skipped if the mesh is already below it
    --retopo METHOD      QUADRIFLOW (default) or DECIMATE
    --no-untangle        keep Quadriflow's mesh as it comes, crumples and all
                         (workflow_retopo's untangle step; tests/verify_folds.py)
    --weights METHOD     HEAT (default) or GTR: Generate Rig's skin weights. HEAT is
                         the default here because GTR Tags tear Marv bodies at
                         shoulder and hip (tests/verify_stretch.py)
    --heat-scale S       bone heat's world scale (default rigging.HEAT_SCALE, 1000: Blender's
                         cotangent weight is 0 under FLT_EPSILON in world units; Marv lab H092)
    --report PATH        write the measured report as JSON
    --fixture DIR        write tests/marv_fixture.py's body to DIR first and use it
    --fixture-drop NAME  leave a bone out of the fixture (repeatable)
    --box-mesh MM        no OBJ yet: write one axis-aligned box per joint (head..tail,
                         grown by MM in the file's unit) and use it. Tests the joints
                         and the chain, not a body.
    --face FACE.json --face-obj HEAD.obj [--face-band MM]
                         sew the quad head (tools/face_head.py's OBJ from FACE.json)
                         onto the body at Marv's neck junction (tools/marv_face.py)
    --split-viewmodel    export three skinned meshes, <name>_Arms, <name>_Head and
                         <name>_Body, each face going where its heaviest bone puts it
                         (viewmodel_core.py), so IronCore's player builder layers the
                         arms on the viewmodel and hides the head (GHT lab 0064)

Exit code 0 = validator passed and the FBX re-imports with every deform
bone and one normal per vertex (smooth); 1 = it did not; 2 = import failed. The report says which.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

_ADDON_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ADDON_PARENT = os.path.dirname(_ADDON_ROOT)
_ADDON_NAME = os.path.basename(_ADDON_ROOT)


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser(prog="marv_to_unity")
    p.add_argument("joints")
    p.add_argument("fbx")
    p.add_argument("--obj", default="")
    p.add_argument("--target-faces", type=int, default=22000)
    p.add_argument("--retopo", choices=("QUADRIFLOW", "DECIMATE"), default="QUADRIFLOW")
    p.add_argument("--no-untangle", action="store_true")
    p.add_argument("--weights", choices=("HEAT", "GTR"), default="HEAT")
    # bone heat's world scale (rigging.HEAT_SCALE; Marv lab H092, 1 is the control)
    p.add_argument("--heat-scale", type=float, default=None)
    p.add_argument("--report", default="")
    p.add_argument("--fixture", default="")
    p.add_argument("--fixture-drop", action="append", default=[])
    p.add_argument("--box-mesh", type=float, default=0.0)
    # Hands meshed apart by Marv (exterior ... fingers, a cube around each hand),
    # joined at the plane y = --hand-cut mm in Marv's frame (tools/marv_hands.py).
    p.add_argument("--hand", action="append", default=[])
    p.add_argument("--hand-cut", type=float, default=0.0)
    p.add_argument("--hand-band", type=float, default=8.0)
    p.add_argument("--hand-faces", type=int, default=6000)
    # The hands' weights from Marv's bone groups (exterior ... fingers meshed with its
    # groups around each hand) instead of Heat; the body keeps Heat (Marv lab H069).
    p.add_argument("--hand-groups", action="append", default=[])
    p.add_argument("--face-shapes-from", default=None)  # H098: ict_head.py --shapes JSON (ICT's expressions)
    p.add_argument("--face-shapes-neck-carry", type=float, default=60.0)  # H100: mm the expressions' neck move reaches onto the body (0: none)
    p.add_argument("--hand-groups-by-tags", action="store_true")  # H095: the region from the tags, no welded hand
    p.add_argument("--hand-groups-passes", type=int, default=3)  # smoothing rounds of the hand's weights
    p.add_argument("--hand-groups-hold-fingers", action="store_true")  # H096 development: only the palm blends
    p.add_argument("--hand-joint-band", type=float, default=0.0)  # H096: mm; blend across joints by position
    p.add_argument("--hand-islands", action="store_true")  # H097: drop tagged pieces not joined to the hand
    p.add_argument("--split-viewmodel", action="store_true")
    # The quad head (tools/face_head.py OBJ) sewn on at Marv's neck junction, from the
    # marv.face/1 file it was built from (tools/marv_face.py; Marv lab H072, H073).
    p.add_argument("--face", default="")
    p.add_argument("--face-obj", default="")
    p.add_argument("--face-band", type=float, default=8.0)
    p.add_argument("--face-at-junction", action="store_true")  # H073/H074's control; H094's cut
    p.add_argument("--face-head-offset", type=float, default=0.0)  # H094: the head's opening this far over the plane
    p.add_argument("--face-match-ring", action="store_true")  # H094: the body's ring split to the head's count
    p.add_argument("--face-seam-rings", type=int, default=0)  # H094: rings either side of the seam relaxed
    p.add_argument("--face-seam-iterations", type=int, default=10)
    p.add_argument("--face-seam-falloff", action="store_true")  # H095: relaxation fades with the ring's depth
    p.add_argument("--face-seam-head-rings", type=int, default=None)  # H095: rings into the head relaxed (default: as --face-seam-rings)
    p.add_argument("--face-fixed-cut", action="store_true")    # H075's control only
    # The face bones (marv.face/1 'joints': Jaw, LeftEye, RightEye; Marv lab H077): the
    # jaw weighted under the plane through the jaw joints and the mouth's corners, an
    # eyeball per eye. --face-heat-only leaves the jaw's weights as Heat gives them (the
    # control); --face-jaw-check DEG turns the jaw and measures the posed mesh.
    p.add_argument("--face-heat-only", action="store_true")
    p.add_argument("--face-jaw-check", type=float, default=0.0)
    p.add_argument("--face-jaw-free", type=float, default=-1.0)  # mm; 0 is H077's weights (H080)
    p.add_argument("--face-jaw-chin-off", action="store_true")  # H084's control: H080's 1 under the plane
    # Marv H092: ICT-FaceKit's open mouth: lower lip 1, upper lip 0 before the mouth's box
    p.add_argument("--face-open-lips", action="store_true")
    # Marv H092: the jaw check also glides forward (mm), as jawOpen does (H084: 15 deg + 10 mm)
    p.add_argument("--face-jaw-glide", type=float, default=0.0)
    # The ARKit 52 as shape keys and a tongue (face_shapes_core; Marv lab H081).
    # --face-no-shapes leaves both out (the control); --face-shapes-sabotage-mirror NAME
    # builds that Left shape with the Right side's sign (the mirror's control).
    p.add_argument("--face-no-shapes", action="store_true")
    p.add_argument("--face-shapes-sabotage-mirror", default=None)
    # Marv lab H082's control: split by the heaviest bone alone, the shapes' faces too
    p.add_argument("--split-by-bone-only", action="store_true")
    return p.parse_args(argv)


def _write_fixture(directory, drop):
    sys.path.insert(0, os.path.join(_ADDON_ROOT, "tests"))
    import marv_fixture
    os.makedirs(directory, exist_ok=True)
    doc = marv_fixture.joints_doc(drop=tuple(drop))
    doc["mesh"] = "body.obj"
    joints = os.path.join(directory, "joints.json")
    with open(joints, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    with open(os.path.join(directory, "body.obj"), "w", encoding="utf-8") as f:
        f.write(marv_fixture.obj_text(drop=tuple(drop)))
    return joints


def _write_box_mesh(joints_path, half_width):
    """One box per joint from its centre to its tail (only child's centre if absent)."""
    import tempfile
    with open(joints_path, encoding="utf-8") as f:
        doc = json.load(f)
    by_name = {j["name"]: j for j in doc["joints"]}
    children = {}
    for j in doc["joints"]:
        children.setdefault(j.get("parent"), []).append(j["name"])
    lines = [f"# box mesh from {os.path.basename(joints_path)}, half-width {half_width}"]
    base = 1
    for j in doc["joints"]:
        c = j["center"]
        t = j.get("tail") or by_name[children[j["name"]][0]]["center"]
        lo = [min(c[i], t[i]) - half_width for i in range(3)]
        hi = [max(c[i], t[i]) + half_width for i in range(3)]
        lines.append(f"g {j['name']}")
        for x in (lo[0], hi[0]):
            for y in (lo[1], hi[1]):
                for z in (lo[2], hi[2]):
                    lines.append(f"v {x!r} {y!r} {z!r}")
        for q in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1),
                  (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)):
            lines.append("f " + " ".join(str(base + k) for k in q))
        base += 8
    path = os.path.join(tempfile.mkdtemp(prefix="marv_boxes_"), "boxes.obj")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def _run(args, report):
    import bpy
    sys.path.insert(0, _ADDON_PARENT)
    # Factory settings first: it resets preferences, which would drop the addon.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import addon_utils
    addon = addon_utils.enable(_ADDON_NAME, default_set=True)
    if addon is None:  # enable() reports and returns None on failure
        raise RuntimeError(f"could not enable addon '{_ADDON_NAME}' from {_ADDON_PARENT}")
    rigging = sys.modules[f"{_ADDON_NAME}.rigging"]
    if args.heat_scale is not None:
        rigging.HEAT_SCALE = args.heat_scale
        report["heat_scale"] = args.heat_scale
    validator_core = sys.modules[f"{_ADDON_NAME}.validator_core"]
    validator_ops = sys.modules[f"{_ADDON_NAME}.validator_ops"]

    t0 = time.perf_counter()

    def step(name, call):
        # An operator that reports ERROR raises RuntimeError under bpy; keep its text.
        entry = {"step": name}
        try:
            result = call()
        except RuntimeError as e:
            result, entry["error"] = {'CANCELLED'}, str(e).strip()
        entry.update(result=sorted(result), t_s=round(time.perf_counter() - t0, 3))
        report["steps"].append(entry)
        return result == {'FINISHED'}

    if not step("import_marv", lambda: bpy.ops.pipe_sculpt.import_marv(filepath=args.joints, obj_path=args.obj)):
        return 2
    src = bpy.context.active_object
    report["source"] = {"verts": len(src.data.vertices), "faces": len(src.data.polygons)}

    mesh = src
    if len(src.data.polygons) > args.target_faces:
        bpy.context.scene.pipe_sculpt_preset = 'CHARACTER'
        prefs = bpy.context.preferences.addons.get(_ADDON_NAME)
        if prefs is not None:
            prefs.preferences.target_faces_character = args.target_faces
        else:
            report["notes"].append(
                f"addon preferences absent; retopo uses the preset default target")
        if not step("workflow_retopo", lambda: bpy.ops.pipe_sculpt.workflow_retopo(
                method=args.retopo, untangle=not args.no_untangle)):
            return 1
        mesh = bpy.context.active_object
        if "pipe_sculpt_untangle" in mesh:
            report["untangle"] = mesh["pipe_sculpt_untangle"]
        if len(mesh.data.polygons) > args.target_faces * 1.5:
            report["notes"].append(
                f"retopo left {len(mesh.data.polygons)} faces for a target of {args.target_faces}")
            return 1
    if args.hand:
        import json as _json
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import marv_hands
        core = sys.modules[f"{_ADDON_NAME}.marv_import_core"]
        with open(args.joints, encoding="utf-8") as fh:
            doc = _json.load(fh)
        parsed = core.parse_joints(doc)
        hands, info = [], []
        for path in args.hand:
            with open(path, encoding="utf-8") as fh:
                verts, faces, side, meta = marv_hands.read_hand(fh.read(), doc, core)
            hands.append((verts, faces, side))
            info.append(dict(meta, path=path, side=side))
        report["hand_sources"] = info
        # The plane y = hand_cut (Marv, mm) is z = scale * hand_cut in Blender:
        # Marv's up is +y, and the joints' matrix sends up to +z.
        up = core._transform(parsed["matrix"], parsed["scale"], (0.0, args.hand_cut, 0.0))
        try:
            wops = sys.modules[f"{_ADDON_NAME}.workflow_ops"]
            marv_hands.join_hands(bpy.context, mesh, hands, up[2],
                                  args.hand_band * parsed["scale"], args.hand_faces, report,
                                  untangle=None if args.no_untangle else wops._untangle)
        except Exception as e:  # noqa: BLE001 -- the report carries it
            report["notes"].append(f"join_hands: {e!r}")
            return 1
        bpy.context.view_layer.objects.active = mesh
    shape_in = None
    if args.face:
        import json as _json
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import marv_face
        core = sys.modules[f"{_ADDON_NAME}.marv_import_core"]
        with open(args.joints, encoding="utf-8") as fh:
            doc = _json.load(fh)
        with open(args.face, encoding="utf-8") as fh:
            face_doc = _json.load(fh)
        if "neck" not in face_doc:
            report["notes"].append("--face: the marv.face/1 file has no neck (Marv H072)")
            return 2
        sys.path.insert(0, _ADDON_ROOT)
        import face_core
        with open(args.face_obj, encoding="utf-8") as fh:
            obj_text = fh.read()
        verts, faces = marv_face.read_head(obj_text, doc, core)
        mv, tags = marv_face.read_obj_marv(obj_text)
        parts = marv_face.face_parts(mv, tags) if "lip_line" in tags else None
        try:
            marv_face.join_face(bpy.context, mesh, verts, faces, face_doc["neck"],
                                face_core.neck_end_y(face_doc), doc, core, args.face_band, report,
                                at_junction=args.face_at_junction,
                                fixed_cut=args.face_fixed_cut, parts=parts,
                                head_offset_mm=args.face_head_offset,
                                match_ring=args.face_match_ring,
                                seam_rings=args.face_seam_rings,
                                seam_iterations=args.face_seam_iterations,
                                seam_head_rings=args.face_seam_head_rings,
                                seam_falloff=args.face_seam_falloff)
            if "joints" in face_doc:
                rigging = sys.modules[f"{_ADDON_NAME}.rigging"]
                marv_face.add_face_bones(mesh, face_doc, doc, core, rigging.META_PROP, report)
                if not args.face_no_shapes and parts is not None:
                    sys.path.insert(0, _ADDON_ROOT)
                    import face_shapes_core
                    tv, tf = face_shapes_core.tongue(mv, parts, face_doc)
                    marv_face.add_tongue(mesh, tv, tf, len(mv), doc, core, report)
                    n_head = len(mv)
                    shape_in = (list(mv) + list(tv), [list(f) for f in faces] + [[n_head + k for k in f] for f in tf],
                                list(parts) + [face_shapes_core.PART_TONGUE] * len(tv))
        except Exception as e:  # noqa: BLE001 -- the report carries it
            report["notes"].append(f"join_face: {e!r}")
            return 1
        bpy.context.view_layer.objects.active = mesh
    report["mesh"] = {"verts": len(mesh.data.vertices), "faces": len(mesh.data.polygons)}

    bpy.context.view_layer.objects.active = mesh
    step("uv_smart_unwrap", bpy.ops.pipe_sculpt.uv_smart_unwrap)
    bpy.context.view_layer.objects.active = mesh
    report["weights_method"] = args.weights
    if not step("generate_rig", lambda: bpy.ops.pipe_sculpt.generate_rig(weights=args.weights)):
        return 1
    if args.hand_groups:
        import json as _json
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import marv_hands
        core = sys.modules[f"{_ADDON_NAME}.marv_import_core"]
        with open(args.joints, encoding="utf-8") as fh:
            doc = _json.load(fh)
        texts = []
        for path in args.hand_groups:
            with open(path, encoding="utf-8") as fh:
                texts.append(fh.read())
        try:
            marv_hands.weight_hands(mesh, texts, doc, core, report, passes=args.hand_groups_passes,
                                    by_tags=args.hand_groups_by_tags, hold_fingers=args.hand_groups_hold_fingers,
                                    joint_band_mm=args.hand_joint_band, islands=args.hand_islands)
        except Exception as e:  # noqa: BLE001 -- the report carries it
            report["notes"].append(f"weight_hands: {e!r}")
            return 1
    if args.face and "joints" in face_doc:
        try:
            free = {} if args.face_jaw_free < 0 else {"free_mm": args.face_jaw_free}
            marv_face.weight_face(mesh, face_doc, doc, core, report, heat_only=args.face_heat_only,
                                  chin=not args.face_jaw_chin_off, open_lips=args.face_open_lips,
                                  **free)
            if args.face_jaw_check:
                marv_face.pose_jaw_check(bpy.context, mesh, face_doc, doc, core,
                                         args.face_jaw_check, report, glide_mm=args.face_jaw_glide)
            if not args.face_no_shapes and shape_in is not None:
                sf = None
                if args.face_shapes_from:
                    with open(args.face_shapes_from, encoding="utf-8") as fh:
                        sf = _json.load(fh)
                marv_face.add_shapes(mesh, *shape_in, face_doc, doc, core, face_shapes_core, report,
                                     sabotage_mirror=args.face_shapes_sabotage_mirror, shapes_from=sf,
                                     neck_carry_mm=args.face_shapes_neck_carry if sf else 0.0)
        except Exception as e:  # noqa: BLE001 -- the report carries it
            import traceback
            report["notes"].append(f"weight_face: {e!r}")
            report["notes"].append(traceback.format_exc()[-800:])
            return 1
    arm = mesh.modifiers["GTR Armature"].object
    report["armature"] = {
        "bones": len(arm.data.bones),
        "deform": sorted(b.name for b in arm.data.bones if b.use_deform),
    }

    influences = [sum(1 for g in v.groups if g.weight > 0.001) for v in mesh.data.vertices]
    group_names = {g.index: g.name for g in mesh.vertex_groups}
    populated = {group_names[g.group] for v in mesh.data.vertices for g in v.groups if g.weight > 0.001}
    report["weights"] = {
        "multi_influence_verts": sum(1 for n in influences if n > 1),
        "max_influences": max(influences, default=0),
        "deform_bones_without_vertices": sorted(set(report["armature"]["deform"]) - populated),
    }

    data = validator_ops._gather_validator_data(mesh)
    result = validator_core.validate(data)
    report["validator"] = {
        "passing": result.is_passing,
        "issues": [str(i) for i in result.issues],
        "tris": data["mesh_tris"],
        "unskinned": data["unskinned_vert_count"],
        "facing_y": data["mesh_facing_y"],
    }

    exported = [mesh]
    if args.split_viewmodel:
        exported = _split_viewmodel(bpy, mesh, report, by_bone_only=args.split_by_bone_only)
        if exported is None:
            return 1
        bpy.ops.object.select_all(action='DESELECT')
        for o in exported:
            o.select_set(True)
        arm.select_set(True)
    # One normal per vertex: a mesh built with from_pydata is flat-shaded, and
    # Unity then splits every corner (166 850 vertices against 51 615 for the MH
    # body, IronCore lab 0934). Smooth, with no custom split normals.
    for o in exported:
        bpy.context.view_layer.objects.active = o
        if o.data.has_custom_normals:
            bpy.ops.mesh.customdata_custom_splitnormals_clear()
        o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
        o.data.update()
    bpy.context.view_layer.objects.active = exported[0]
    if not step("export_unity_fbx", lambda: bpy.ops.pipe_sculpt.export_unity_fbx(filepath=args.fbx)):
        return 1
    report["fbx"] = {"path": args.fbx, "bytes": os.path.getsize(args.fbx)}

    # Round trip: what actually reached the file.
    deform = set(report["armature"]["deform"])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=args.fbx)
    fbx_bones, fbx_groups, fbx_meshes, fbx_keys = set(), set(), {}, {}
    for ob in bpy.data.objects:
        if ob.type == 'ARMATURE':
            fbx_bones |= {b.name for b in ob.data.bones}
        elif ob.type == 'MESH':
            fbx_groups |= {g.name for g in ob.vertex_groups}
            per = {}
            for i, loop in enumerate(ob.data.loops):
                per.setdefault(loop.vertex_index, set()).add(
                    tuple(round(c, 4) for c in ob.data.corner_normals[i].vector))
            fbx_meshes[ob.name] = {"verts": len(ob.data.vertices), "faces": len(ob.data.polygons),
                                   "vertex_normals": sum(len(n) for n in per.values())}
            sk = ob.data.shape_keys
            if sk is not None:
                # per key: how many vertices it moves off its reference by more than 1e-4
                moved = {}
                for kb in sk.key_blocks[1:]:
                    ref = kb.relative_key
                    moved[kb.name] = sum(1 for a, b in zip(kb.data, ref.data) if (a.co - b.co).length > 1e-4)
                fbx_keys[ob.name] = moved
    report["fbx"].update({
        "shape_keys": fbx_keys,
        "bones": sorted(fbx_bones),
        "missing_deform_bones": sorted(deform - fbx_bones),
        "extra_bones": sorted(fbx_bones - deform),
        "vertex_groups": len(fbx_groups),
        "meshes": fbx_meshes,
    })
    # Smooth: each vertex has one normal in the file (rounded to 1e-4).
    report["fbx"]["normals_smooth"] = all(m["vertex_normals"] == m["verts"] for m in fbx_meshes.values())
    ok = result.is_passing and not report["fbx"]["missing_deform_bones"] and report["fbx"]["normals_smooth"]
    return 0 if ok else 1


def _split_viewmodel(bpy, mesh, report, by_bone_only=False):
    """Split the rigged mesh into _Arms, _Head and _Body copies by viewmodel_core."""
    import bmesh
    sys.path.insert(0, _ADDON_ROOT)
    import viewmodel_core as vc
    names = {g.index: g.name for g in mesh.vertex_groups}
    weights = [{names[g.group]: g.weight for g in v.groups} for v in mesh.data.vertices]
    faces = [tuple(p.vertices) for p in mesh.data.polygons]
    moved = set()
    sk = mesh.data.shape_keys
    if sk is not None and not by_bone_only:
        # Marv lab H082: the faces a shape key moves stay together in the head
        for kb in sk.key_blocks[1:]:
            ref = kb.relative_key
            moved |= {i for i, (a, b) in enumerate(zip(kb.data, ref.data)) if (a.co - b.co).length > 0.0}
    parts = vc.split_faces(faces, weights, head_vertices=moved)
    report["viewmodel_split_shape_vertices"] = len(moved)
    report["viewmodel_split"] = {k: len(v) for k, v in parts.items()}
    if not parts[vc.BODY] or not parts[vc.ARMS]:
        report["notes"].append("viewmodel split left the arms or the body empty")
        return None
    base = mesh.name
    out = []
    for part in (vc.ARMS, vc.HEAD, vc.BODY):
        if not parts[part]:
            continue
        ob = mesh.copy()
        ob.data = mesh.data.copy()
        ob.name = ob.data.name = "%s_%s" % (base, part)
        bpy.context.scene.collection.objects.link(ob)
        keep = set(parts[part])
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in keep], context='FACES')
        loose = [v for v in bm.verts if not v.link_faces]
        bmesh.ops.delete(bm, geom=loose, context='VERTS')
        bm.to_mesh(ob.data)
        bm.free()
        out.append(ob)
    bpy.data.objects.remove(mesh, do_unlink=True)
    report["viewmodel_meshes"] = {o.name: {"verts": len(o.data.vertices),
                                           "faces": len(o.data.polygons)} for o in out}
    return out


def main():
    args = _args()
    if args.fixture:
        args.joints = _write_fixture(args.fixture, args.fixture_drop)
    if args.box_mesh > 0 and not args.obj:
        args.obj = _write_box_mesh(args.joints, args.box_mesh)
    report = {"joints": args.joints, "obj": args.obj, "steps": [], "notes": []}
    try:
        code = _run(args, report)
    except Exception as e:  # report the failure instead of a bare traceback
        report["exception"] = f"{type(e).__name__}: {e}"
        code = 2
    report["exit"] = code
    text = json.dumps(report, indent=1)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(text)
    print(text)
    sys.exit(code)


if __name__ == "__main__":
    main()
