"""Hreyfa hr.clip/1 -> an animated Unity FBX, checked by re-import.

Hreyfa's HR-000 D-000.4: the road to Unity is a baked FBX through PipeSculpt,
over a file boundary. This tool keys each clip on a rig whose rest pose is the
clip's own rest (the skeleton the clip names), exports it with the addon's own
Unity exporter (pipe_sculpt.export_unity_fbx, bake_anim on), imports the file
again into an empty scene and compares every mapped bone's head, every frame,
with the clip's forward kinematics (hreyfa_clip_core.forward_positions, which
reproduces Hreyfa's forward_all).

    blender -b --python tools/hr_clip_to_fbx.py -- RIG.fbx JOINTS.json CLIP.json [...] --out-dir DIR
    python  tools/hr_clip_to_fbx.py RIG.fbx JOINTS.json CLIP.json [...] --out-dir DIR   # pip bpy

RIG.fbx: an armature whose bone heads sit at the joints file's centres (e.g.
tools/marv_to_unity.py JOINTS.json rig.fbx --box-mesh 40). A rig with another
rest pose is refused: the clip's rotations are relative to ITS rest, and on a
rig with spread legs the same numbers make another pose.

Output: one FBX per clip, <out-dir>/<clip name>.fbx, armature only (--keep-mesh: with the rig's meshes),
frames 0..N-1 keyed and, for a looping clip, frame N keyed equal to frame 0.

Exit 0 = every clip exported and re-imported within --tol-mm; 1 = a clip came
back off; 2 = could not run (rig refused, md5 mismatch, import failed). The
JSON report says which.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time

_ADDON_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ADDON_PARENT = os.path.dirname(_ADDON_ROOT)
_ADDON_NAME = os.path.basename(_ADDON_ROOT)


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser(prog="hr_clip_to_fbx")
    p.add_argument("rig")
    p.add_argument("joints")
    p.add_argument("clips", nargs="+")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--tol-mm", type=float, default=1.0)
    p.add_argument("--rest-tol-mm", type=float, default=1.0)
    p.add_argument("--keep-mesh", action="store_true",
                   help="export the rig's meshes with the animation (default: armature only)")
    p.add_argument("--report", default="")
    return p.parse_args(argv)


class CannotRun(RuntimeError):
    pass


def _enable_addon(bpy):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import addon_utils
    if addon_utils.enable(_ADDON_NAME, default_set=True) is None:
        raise CannotRun(f"could not enable addon '{_ADDON_NAME}' from {_ADDON_PARENT}")
    import importlib
    return (importlib.import_module(f"{_ADDON_NAME}.hreyfa_clip_core"),
            importlib.import_module(f"{_ADDON_NAME}.marv_import_core"))


def _armature(bpy):
    arms = [o for o in bpy.data.objects if o.type == 'ARMATURE']
    if len(arms) != 1:
        raise CannotRun(f"expected one armature, found {len(arms)}")
    return arms[0]


def _world(arm, v):
    """A point in armature space to world space, as a tuple."""
    w = arm.matrix_world @ v
    return (w[0], w[1], w[2])


def _worst_head(bpy, hc, joints, clip, arm, m, s, names, first, last):
    """Worst distance (mm) between posed bone heads and s*M*FK over frames 0..last
    (scene frame first+f), and where it was."""
    n = len(clip["rotations"])
    scene = bpy.context.scene
    worst, where = 0.0, None
    for f in range(last + 1):
        scene.frame_set(first + f)
        truth = hc.forward_positions(joints, clip, f % n)
        for u, p in names.items():
            want = tuple(s * c for c in hc._apply(m, truth[u]))
            got = _world(arm, arm.pose.bones[p].head)
            d = max(abs(a - b) for a, b in zip(got, want)) * 1000.0
            if d > worst:
                worst, where = d, [f, p]
    return worst, where


# Points in the prop's own axes (clip unit, mm) whose landing is compared: the
# origin and one metre along each axis, so a rotation error shows as mm.
_PROP_PROBES = ((0.0, 0.0, 0.0), (1000.0, 0.0, 0.0), (0.0, 1000.0, 0.0), (0.0, 0.0, 1000.0))


def _worst_prop(bpy, hc, clip, arm, m, s, first, last):
    """Worst distance (mm) between where the posed prop bones put the probe
    points (bone frame: s*M*x, as hc.prop_pose defines it) and s*M*(the clip's
    prop_point), over frames 0..last."""
    import mathutils
    n = len(clip["rotations"])
    scene = bpy.context.scene
    worst, where = 0.0, None
    for f in range(last + 1):
        scene.frame_set(first + f)
        for pr in clip["props"]:
            mat = arm.matrix_world @ arm.pose.bones[pr["name"]].matrix
            for x in _PROP_PROBES:
                bx = mathutils.Vector(tuple(s * c for c in hc._apply(m, x)))
                got = mat @ bx
                want = tuple(s * c for c in hc._apply(m, hc.prop_point(pr, f % n, x)))
                d = max(abs(got[i] - want[i]) for i in range(3)) * 1000.0
                if d > worst:
                    worst, where = d, [f, pr["name"], list(x)]
    return worst, where


def _bake(bpy, hc, mic, args, joints, clip, clip_path, report_clip):
    m = mic.axis_matrix(clip["up"], clip["forward"], clip["right"])
    s = 0.001 if clip["unit"] == "mm" else 1.0
    names = {n: mic.UNITY_TO_PIPESCULPT.get(n) for n in joints}

    bpy.ops.import_scene.fbx(filepath=args.rig)
    keep = {'ARMATURE', 'MESH'} if args.keep_mesh else {'ARMATURE'}
    for o in [o for o in bpy.data.objects if o.type not in keep]:
        bpy.data.objects.remove(o, do_unlink=True)
    arm = _armature(bpy)
    report_clip["meshes"] = sorted(o.name for o in bpy.data.objects if o.type == 'MESH')
    bones = arm.data.bones
    missing = sorted(f"{u} -> {p}" for u, p in names.items() if p is None or p not in bones)
    if missing:
        raise CannotRun(f"rig lacks bones for the joints file: {missing}")

    # Props (Hreyfa 7098436; the game thread's choice 2026-12-26): one
    # parentless bone per prop, rest = identity (head at the origin, tail
    # along +Y, roll 0), so the pose IS the prop's world transform
    # (hc.prop_pose). A rig that already has the name is refused. Done before
    # anything holds a bone: an edit-mode round trip invalidates Bone
    # references (measured 2026-12-26: a root bone held across it keyed the
    # hips up to 5.8 mm off).
    if clip["props"]:
        clash = [pr["name"] for pr in clip["props"] if pr["name"] in bones]
        if clash:
            raise CannotRun(f"the rig already has bones named {clash}")
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode='EDIT')
        for pr in clip["props"]:
            eb = arm.data.edit_bones.new(pr["name"])
            eb.head, eb.tail, eb.roll = (0.0, 0.0, 0.0), (0.0, 0.1, 0.0), 0.0
            eb.parent = None
            eb.use_deform = True  # export_unity_fbx writes deform bones only
        bpy.ops.object.mode_set(mode='OBJECT')
        bones = arm.data.bones
        report_clip["props"] = [pr["name"] for pr in clip["props"]]

    # The rest check: the rig's rest heads must be the joints' centres.
    worst_rest, worst_name = 0.0, ""
    for u, p in names.items():
        want = tuple(s * c for c in hc._apply(m, joints[u]["center"]))
        got = _world(arm, bones[p].head_local)
        d = max(abs(a - b) for a, b in zip(got, want)) * 1000.0
        if d > worst_rest:
            worst_rest, worst_name = d, p
    report_clip["rest_worst_mm"] = round(worst_rest, 4)
    report_clip["rest_worst_bone"] = worst_name
    if worst_rest > args.rest_tol_mm:
        raise CannotRun(f"rig rest pose is not the clip's: {worst_name} {worst_rest:.1f} mm off")
    if any(abs(arm.matrix_world[i][j] - (1.0 if i == j else 0.0)) > 1e-6 for i in range(4) for j in range(4)):
        raise CannotRun("the rig's armature object is not at identity; keying assumes it")

    roots = [u for u, j in joints.items() if j["parent"] is None]
    if len(roots) != 1:
        raise CannotRun(f"joints file must have one root, has {roots}")
    root_u = roots[0]
    root_bone = bones[names[root_u]]
    if root_bone.parent is not None and root_bone.parent.name in {names.get(u) for u in clip["bones"]}:
        raise CannotRun("the clip's root bone has a keyed parent")

    # The root's translation: Blender ignores a connected bone's location, so a
    # root connected to an unmapped parent (marv_to_unity's 'root' control bone)
    # moves through that parent. Measured 2026-12-16: pelvis is connected to root
    # in the box rig; keying pelvis.location left the hips 437 mm off (knael_begge).
    loc_bone = root_bone
    if root_bone.use_connect:
        loc_bone = root_bone.parent
        if loc_bone.parent is not None or loc_bone.name in names.values():
            raise CannotRun(f"{root_bone.name} is connected to {loc_bone.name}, which is not a free top bone")
    report_clip["translation_bone"] = loc_bone.name


    scene = bpy.context.scene
    scene.render.fps = int(round(clip["fps"]))
    scene.render.fps_base = scene.render.fps / clip["fps"]
    n = len(clip["rotations"])
    last = n if clip["loop"] else n - 1
    scene.frame_start, scene.frame_end = 0, last
    bpy.context.preferences.edit.keyframe_new_interpolation_type = 'LINEAR'

    bpy.context.view_layer.objects.active = arm
    rest_rot = {b.name: tuple(tuple(b.matrix_local[i][j] for j in range(3)) for i in range(3)) for b in bones}
    for f in range(last + 1):
        src = f % n
        for b, q in zip(clip["bones"], clip["rotations"][src]):
            p = names.get(b)
            if p is None:
                raise CannotRun(f"clip bone {b} is not in the joints file")
            pb = arm.pose.bones[p]
            pb.rotation_mode = 'QUATERNION'
            pb.rotation_quaternion = hc.pose_basis(q, m, rest_rot[p])
            pb.keyframe_insert("rotation_quaternion", frame=f)
        pb = arm.pose.bones[loc_bone.name]
        pb.location = hc.hips_location(clip["root"][src], joints[root_u]["center"], m, s, rest_rot[pb.name])
        pb.keyframe_insert("location", frame=f)
        for pr in clip["props"]:
            pp = arm.pose.bones[pr["name"]]
            pp.rotation_mode = 'QUATERNION'
            pp.location, pp.rotation_quaternion = hc.prop_pose(pr["position"][src], pr["rotation"][src], m, s)
            pp.keyframe_insert("location", frame=f)
            pp.keyframe_insert("rotation_quaternion", frame=f)
    arm.animation_data.action.name = clip["name"]
    # Before export: the keyed scene itself, so an error localises to keying or to the file.
    rc_worst = _worst_head(bpy, hc, joints, clip, arm, m, s, names, 0, last)
    report_clip["keyed_worst_mm"], report_clip["keyed_worst_at"] = round(rc_worst[0], 4), rc_worst[1]
    if clip["props"]:
        pw = _worst_prop(bpy, hc, clip, arm, m, s, 0, last)
        report_clip["keyed_prop_worst_mm"], report_clip["keyed_prop_worst_at"] = round(pw[0], 4), pw[1]

    out = os.path.join(args.out_dir, clip["name"] + ".fbx")
    bpy.ops.object.select_all(action='DESELECT')
    for o in bpy.data.objects:
        o.select_set(True)
    bpy.context.view_layer.objects.active = arm
    result = bpy.ops.pipe_sculpt.export_unity_fbx(filepath=out, bake_anim=True, only_selected=True)
    if result != {'FINISHED'}:
        raise CannotRun(f"export_unity_fbx returned {sorted(result)}")
    report_clip["fbx"] = out
    report_clip["bytes"] = os.path.getsize(out)
    report_clip["frames_keyed"] = last + 1
    return out, m, s, names


def _verify(bpy, hc, args, joints, clip, out, m, s, names, report_clip):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=out)
    arm = _armature(bpy)
    act = arm.animation_data.action if arm.animation_data else None
    if act is None:
        report_clip["reimport"] = "no action"
        return False
    lo, hi = act.frame_range
    report_clip["reimport_frame_range"] = [lo, hi]
    n = len(clip["rotations"])
    last = n if clip["loop"] else n - 1
    worst, where = _worst_head(bpy, hc, joints, clip, arm, m, s, names, int(lo), last)
    report_clip["reimport_worst_mm"] = round(worst, 4)
    report_clip["reimport_worst_at"] = where
    report_clip["reimport_frames"] = last + 1
    good = worst <= args.tol_mm and (hi - lo) == last
    if clip["props"]:
        missing = [pr["name"] for pr in clip["props"] if pr["name"] not in arm.pose.bones]
        if missing:
            report_clip["reimport_props_missing"] = missing
            return False
        pw, pat = _worst_prop(bpy, hc, clip, arm, m, s, int(lo), last)
        report_clip["reimport_prop_worst_mm"], report_clip["reimport_prop_worst_at"] = round(pw, 4), pat
        good = good and pw <= args.tol_mm
    return good


def _run(args, report):
    import bpy
    sys.path.insert(0, _ADDON_PARENT)
    os.makedirs(args.out_dir, exist_ok=True)
    with open(args.joints, "rb") as fh:
        raw = fh.read()
    md5 = hashlib.md5(raw).hexdigest()
    doc = json.loads(raw)
    joints = {j["name"]: {"parent": j["parent"], "center": tuple(j["center"])} for j in doc["joints"]}
    report["joints_md5"] = md5
    ok = True
    for path in args.clips:
        t0 = time.perf_counter()
        hc, mic = _enable_addon(bpy)
        with open(path, encoding="utf-8") as fh:
            clip = hc.parse_clip(json.load(fh))
        rc = {"clip": path, "name": clip["name"], "frames": len(clip["rotations"]), "loop": clip["loop"]}
        report["clips"].append(rc)
        if clip["skeleton_md5"] != md5:
            raise CannotRun(f"{path} names skeleton md5 {clip['skeleton_md5']}, joints file is {md5}")
        out, m, s, names = _bake(bpy, hc, mic, args, joints, clip, path, rc)
        good = _verify(bpy, hc, args, joints, clip, out, m, s, names, rc)
        rc["ok"] = good
        rc["t_s"] = round(time.perf_counter() - t0, 2)
        ok = ok and good
    return 0 if ok else 1


def main():
    args = _args()
    report = {"rig": args.rig, "joints": args.joints, "tol_mm": args.tol_mm, "clips": []}
    try:
        code = _run(args, report)
    except Exception as e:  # noqa: BLE001 -- the report carries it
        report["exception"] = f"{type(e).__name__}: {e}"
        code = 2
    report["exit"] = code
    text = json.dumps(report, indent=1)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(text)
    print(text)
    sys.exit(code)


if __name__ == "__main__":
    main()
