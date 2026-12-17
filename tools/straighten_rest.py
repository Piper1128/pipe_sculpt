"""Straighten a turned-out Marv FBX to a joints file's rest pose, mesh and shape keys with it.

Marv's MakeHuman body (marv-*-mh.fbx) is rigged in Marv's 'turned_out' rest
(mv-anat apply_pose: each leg turned out about z through its hip, each arm
about z through its acromion, the body lowered so the ankles keep their height,
the foot moved and not turned). Hreyfa's clips are rotations relative to the
straight rest of marv.joints/1 (rest_pose arms_down). This tool poses the
armature so every mapped bone head lands on the joints file's centre, writes
the posed mesh into the mesh data (basis and every shape key, by the armature
modifier's own linear blend), and applies the pose as the new rest:

    python tools/straighten_rest.py BODY.fbx JOINTS.json OUT.fbx [--report R.json]

The pose: the top bone ('root') moves the hips onto the joints' hips; each bone
of LIMB_CHAINS turns by the shortest rotation that points it at its child's
centre; each bone of KEEP_ORIENTATION gets back its rest orientation (the foot
was moved, not turned). Bones the joints file does not name follow their parent.

Exit 0 = every mapped head within --tol-mm of the joints file after the rest is
applied, the feet's rest orientation unchanged (0.01 deg), the linear blend agrees with Blender's own evaluated mesh within 0.01 mm,
and the applied mesh equals the posed one, also with sampled shape keys at 1; 1 = one of those failed; 2 = could not run.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

_ADDON_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ADDON_PARENT = os.path.dirname(_ADDON_ROOT)
_ADDON_NAME = os.path.basename(_ADDON_ROOT)

# Unity names, parent before child.
LIMB_CHAINS = ("LeftUpperLeg", "LeftLowerLeg", "RightUpperLeg", "RightLowerLeg",
               "LeftUpperArm", "LeftLowerArm", "RightUpperArm", "RightLowerArm")
KEEP_ORIENTATION = ("LeftFoot", "RightFoot")


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser(prog="straighten_rest")
    p.add_argument("body")
    p.add_argument("joints")
    p.add_argument("out")
    p.add_argument("--tol-mm", type=float, default=1.0)
    p.add_argument("--report", default="")
    p.add_argument("--sabotage-skip-keys", action="store_true",
                   help="leave the shape keys unposed (the check must go red)")
    p.add_argument("--sabotage-skip-feet", action="store_true",
                   help="let the feet turn with the legs (the check must go red)")
    return p.parse_args(argv)


class CannotRun(RuntimeError):
    pass


def _lbs(np, arm, obj, coords, skin):
    """The armature modifier's deform of `coords` (N x 3, object local), as
    Blender computes it without preserve volume: per vertex, the weights of the
    deform bones' groups, normalised, blending pose @ rest^-1 in armature space."""
    to_arm = np.array(arm.matrix_world.inverted() @ obj.matrix_world)
    from_arm = np.array(obj.matrix_world.inverted() @ arm.matrix_world)
    h = np.c_[coords, np.ones(len(coords))] @ to_arm.T
    out = np.zeros_like(h)
    idx, bone_mats, weights = skin
    for b, m in bone_mats.items():
        w = weights[:, idx[b]]
        nz = w > 0
        if nz.any():
            out[nz] += w[nz, None] * (h[nz] @ m.T)
    total = weights.sum(axis=1)
    out[total == 0] = h[total == 0]
    return (out @ from_arm.T)[:, :3]


def _evaluated(bpy, np, obj, only_key=None):
    """Blender's own evaluated vertices (object local), with every shape key at 0
    except `only_key` at 1."""
    keys = obj.data.shape_keys.key_blocks if obj.data.shape_keys else []
    saved = [k.value for k in keys]
    for k in keys[1:]:
        k.value = 1.0 if k.name == only_key else 0.0
    bpy.context.view_layer.update()
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    em = ev.to_mesh()
    co = np.array([v.co for v in em.vertices])
    ev.to_mesh_clear()
    for k, val in zip(keys, saved):
        k.value = val
    bpy.context.view_layer.update()
    return co


def _sample_keys(obj):
    keys = [k.name for k in obj.data.shape_keys.key_blocks[1:]] if obj.data.shape_keys else []
    if not keys:
        return []
    pick = {keys[0], keys[len(keys) // 2], keys[-1]}
    pick |= {k for k in keys if k in ("jawOpen", "eyeBlinkLeft")}
    return sorted(pick)


def _skin(np, arm, obj):
    deform = {b.name for b in arm.data.bones if b.use_deform}
    names = [g.name for g in obj.vertex_groups if g.name in deform]
    idx = {n: i for i, n in enumerate(names)}
    gi = {g.index: g.name for g in obj.vertex_groups}
    weights = np.zeros((len(obj.data.vertices), len(names)))
    for v in obj.data.vertices:
        for g in v.groups:
            n = gi.get(g.group)
            if n in idx:
                weights[v.index, idx[n]] = g.weight
    total = weights.sum(axis=1)
    weights[total > 0] /= total[total > 0, None]
    mats = {n: np.array(arm.pose.bones[n].matrix @ arm.data.bones[n].matrix_local.inverted()) for n in names}
    return idx, mats, weights


def _run(args, report):
    import bpy
    import numpy as np
    from mathutils import Matrix, Vector
    sys.path.insert(0, _ADDON_PARENT)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import addon_utils
    import importlib
    if addon_utils.enable(_ADDON_NAME, default_set=True) is None:
        raise CannotRun(f"could not enable addon '{_ADDON_NAME}'")
    mic = importlib.import_module(f"{_ADDON_NAME}.marv_import_core")

    with open(args.joints, encoding="utf-8") as fh:
        doc = json.load(fh)
    m = mic.axis_matrix(doc["up"], doc["forward"], doc["right"])
    s = 0.001 if doc.get("unit", "mm") == "mm" else 1.0
    target = {j["name"]: Vector([s * sum(m[i][k] * j["center"][k] for k in range(3)) for i in range(3)])
              for j in doc["joints"]}
    names = {u: mic.UNITY_TO_PIPESCULPT[u] for u in target}

    bpy.ops.import_scene.fbx(filepath=args.body)
    arms = [o for o in bpy.data.objects if o.type == 'ARMATURE']
    if len(arms) != 1:
        raise CannotRun(f"expected one armature, found {len(arms)}")
    arm = arms[0]
    meshes = [o for o in bpy.data.objects if o.type == 'MESH']
    missing = sorted(p for p in names.values() if p not in arm.data.bones)
    if missing:
        raise CannotRun(f"armature lacks {missing}")
    for o in meshes:
        mods = [md for md in o.modifiers if md.type == 'ARMATURE']
        if len(mods) != 1 or mods[0].object != arm or mods[0].use_deform_preserve_volume:
            raise CannotRun(f"{o.name}: expected one plain armature modifier on {arm.name}")

    world = arm.matrix_world
    bones = arm.data.bones
    report["rest_before_worst_mm"] = round(max(
        ((world @ bones[p].head_local) - target[u]).length for u, p in names.items()) * 1000, 2)

    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='POSE')
    for pb in arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'

    # 1) The hips onto the joints' hips, through the top bone.
    root_u = [j["name"] for j in doc["joints"] if j["parent"] is None][0]
    hips = bones[names[root_u]]
    top = hips
    while top.parent is not None:
        top = top.parent
    if top.name in names.values() and top is not hips:
        raise CannotRun("the top bone is a mapped bone")
    delta = target[root_u] - world @ hips.head_local
    arm.pose.bones[top.name].location = top.matrix_local.to_3x3().inverted() @ (world.to_3x3().inverted() @ delta)
    bpy.context.view_layer.update()

    # 2) Each limb bone pointed at its child's centre, the shortest turn.
    children = {}
    for j in doc["joints"]:
        if j["parent"] is not None:
            children.setdefault(j["parent"], []).append(j["name"])
    turns = {}
    for u in LIMB_CHAINS:
        kids = children.get(u, [])
        if len(kids) != 1:
            raise CannotRun(f"{u} must have one child in the joints file, has {kids}")
        pb = arm.pose.bones[names[u]]
        child = arm.pose.bones[names[kids[0]]]
        head = world @ pb.head
        now = (world @ child.head) - head
        want = target[kids[0]] - target[u]
        q = now.rotation_difference(want)
        turns[u] = round(q.angle * 57.29577951308232, 3)
        rot = world.inverted().to_3x3() @ q.to_matrix() @ world.to_3x3()
        mat = pb.matrix.copy()
        loc = mat.to_translation()
        new = Matrix.Translation(loc) @ rot.to_4x4() @ Matrix.Translation(-loc) @ mat
        pb.matrix = new
        bpy.context.view_layer.update()
    report["turn_deg"] = turns

    # 3) The feet keep their rest orientation (moved, not turned).
    feet_rest = {u: bones[names[u]].matrix_local.to_quaternion() for u in KEEP_ORIENTATION}
    for u in ([] if args.sabotage_skip_feet else KEEP_ORIENTATION):
        pb = arm.pose.bones[names[u]]
        loc = pb.matrix.to_translation()
        pb.matrix = Matrix.Translation(loc) @ bones[names[u]].matrix_local.to_3x3().to_4x4()
        bpy.context.view_layer.update()

    report["posed_worst_mm"] = round(max(
        ((world @ arm.pose.bones[p].head) - target[u]).length for u, p in names.items()) * 1000, 3)

    # 4) The posed mesh, by our blend, checked against Blender's evaluated mesh,
    #    for the basis and a sample of shape keys.
    posed, lbs_worst, blender_posed = {}, 0.0, {}
    for o in meshes:
        skin = _skin(np, arm, o)
        scale = np.array(o.matrix_world.to_scale())
        base = np.array([v.co for v in o.data.vertices])
        mine = _lbs(np, arm, o, base, skin)
        lbs_worst = max(lbs_worst, float(np.abs((mine - _evaluated(bpy, np, o)) * scale).max() * 1000))
        per_key = {}
        keys = o.data.shape_keys.key_blocks if o.data.shape_keys else []
        for k in keys:
            co = np.array([p.co for p in k.data])
            per_key[k.name] = co if args.sabotage_skip_keys else _lbs(np, arm, o, co, skin)
        posed[o.name] = (mine, per_key)
        blender_posed[o.name] = {k: _evaluated(bpy, np, o, k) for k in _sample_keys(o)}
    report["lbs_vs_blender_mm"] = round(lbs_worst, 5)

    # 5) The pose becomes the rest; the mesh data becomes the posed mesh.
    bpy.ops.pose.armature_apply(selected=False)
    bpy.ops.object.mode_set(mode='OBJECT')
    for o in meshes:
        mine, per_key = posed[o.name]
        for v, c in zip(o.data.vertices, mine):
            v.co = c
        if o.data.shape_keys:
            for k in o.data.shape_keys.key_blocks:
                for p, c in zip(k.data, per_key[k.name]):
                    p.co = c
        o.data.update()
    bpy.context.view_layer.update()

    # 6) The result: heads at the joints; the new rest mesh, with no key and with each
    #    sampled key at 1, equals what Blender's armature made of the old one in the pose.
    rest_worst, worst_bone = 0.0, ""
    for u, p in names.items():
        d = ((world @ bones[p].head_local) - target[u]).length * 1000
        if d > rest_worst:
            rest_worst, worst_bone = d, p
    report["rest_after_worst_mm"] = round(rest_worst, 3)
    report["rest_after_worst_bone"] = worst_bone
    feet_deg = max(feet_rest[u].rotation_difference(bones[names[u]].matrix_local.to_quaternion()).angle
                   for u in KEEP_ORIENTATION) * 57.29577951308232
    report["feet_turned_deg"] = round(feet_deg, 4)
    applied_worst, key_worst, keys_checked = 0.0, 0.0, 0
    for o in meshes:
        scale = np.array(o.matrix_world.to_scale())
        applied_worst = max(applied_worst, float(np.abs((_evaluated(bpy, np, o) - posed[o.name][0]) * scale).max() * 1000))
        for k, want in blender_posed[o.name].items():
            key_worst = max(key_worst, float(np.abs((_evaluated(bpy, np, o, k) - want) * scale).max() * 1000))
            keys_checked += 1
    report["applied_vs_posed_mm"] = round(applied_worst, 5)
    report["keys_vs_posed_mm"] = round(key_worst, 5)
    report["keys_checked"] = keys_checked

    bpy.ops.object.select_all(action='DESELECT')
    for o in meshes + [arm]:
        o.select_set(True)
    bpy.context.view_layer.objects.active = arm
    result = bpy.ops.pipe_sculpt.export_unity_fbx(filepath=args.out, only_selected=True)
    if result != {'FINISHED'}:
        raise CannotRun(f"export_unity_fbx returned {sorted(result)}")
    report["out"] = args.out
    report["bytes"] = os.path.getsize(args.out)

    ok = (rest_worst <= args.tol_mm and lbs_worst <= 0.01 and applied_worst <= 0.01
          and key_worst <= 0.01 and feet_deg <= 0.01)
    return 0 if ok else 1


def main():
    args = _args()
    report = {"body": args.body, "joints": args.joints, "tol_mm": args.tol_mm}
    try:
        code = _run(args, report)
    except Exception as e:  # noqa: BLE001 -- the report carries it
        import traceback
        report["exception"] = f"{type(e).__name__}: {e}"
        report["trace"] = traceback.format_exc()[-1500:]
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
