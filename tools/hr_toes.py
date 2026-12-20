"""Give a rigged body and its joints file a toe joint per foot (toes.L/R, LeftToes/RightToes).

    python tools/hr_toes.py RIG.fbx JOINTS.json OUT_RIG.fbx OUT_JOINTS.json [--blend-mm 15] [--report R.json]

RIG.fbx: a body whose armature's rest heads sit at JOINTS.json's centres
(tools/straighten_rest.py's output). Per foot, toes_core.toe_joint finds the
ball from the foot's own vertices (the heel) and the joints file's ANSUR
ball_of_foot_length; the tool adds a bone there (parent: the foot), hands the
foot's weight ahead of the ball to it (toes_core.split_weight), exports the
body with the addon's Unity exporter, and writes JOINTS.json with the two
joints added (everything else byte for byte the same data).

Checks, on the exported file imported again:
  rest     every joint of OUT_JOINTS (the toes included) within --rest-tol-mm
           of its bone's head,
  weights  each vertex's summed weight unchanged (<= 1e-5),
  bends    the toes turned 30 deg up: no vertex behind ball - blend moves
           (<= 0.01 mm), the toe tip moves more than 20 mm,
  keys     vertex and shape key counts unchanged.

--sabotage weights: adds the bones but hands them no weight; 'bends' must fail.

Exit 0 = all hold; 1 = one failed; 2 = could not run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys

_ADDON_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ADDON_PARENT = os.path.dirname(_ADDON_ROOT)
_ADDON_NAME = os.path.basename(_ADDON_ROOT)

SIDES = (("Left", "L"), ("Right", "R"))


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser(prog="hr_toes")
    p.add_argument("rig")
    p.add_argument("joints")
    p.add_argument("out_rig")
    p.add_argument("out_joints")
    p.add_argument("--blend-mm", type=float, default=15.0)
    p.add_argument("--rest-tol-mm", type=float, default=1.0)
    p.add_argument("--report", default="")
    p.add_argument("--sabotage", choices=("weights",), default="")
    return p.parse_args(argv)


class CannotRun(RuntimeError):
    pass


def _load(bpy, path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import addon_utils
    if addon_utils.enable(_ADDON_NAME, default_set=True) is None:
        raise CannotRun(f"could not enable addon '{_ADDON_NAME}'")
    bpy.ops.import_scene.fbx(filepath=path)
    arms = [o for o in bpy.data.objects if o.type == 'ARMATURE']
    if len(arms) != 1:
        raise CannotRun(f"expected one armature, found {len(arms)}")
    meshes = sorted((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: o.name)
    if not meshes:
        raise CannotRun("rig has no mesh")
    return arms[0], meshes


def _sums(o):
    return [sum(g.weight for g in v.groups) for v in o.data.vertices]


def _run(args, report):
    import bpy
    import numpy as np
    from mathutils import Matrix, Vector

    sys.path.insert(0, _ADDON_PARENT)
    import importlib
    cc = importlib.import_module(f"{_ADDON_NAME}.contact_core")
    tc = importlib.import_module(f"{_ADDON_NAME}.toes_core")
    mic = importlib.import_module(f"{_ADDON_NAME}.marv_import_core")

    with open(args.joints, "rb") as fh:
        raw = fh.read()
    jdoc = json.loads(raw)
    report["joints_md5"] = hashlib.md5(raw).hexdigest()
    if any(j["name"].endswith("Toes") for j in jdoc["joints"]):
        raise CannotRun("the joints file already has toes")
    ball_len = next((q["value"] for q in jdoc.get("quantities", []) if q["name"] == "ball_of_foot_length"), None)
    if ball_len is None:
        raise CannotRun("the joints file has no ball_of_foot_length")
    report["ball_of_foot_length_mm"] = ball_len
    m = mic.axis_matrix(jdoc["up"], jdoc["forward"], jdoc["right"])
    s = 0.001 if jdoc.get("unit") == "mm" else 1.0

    def to_j(p):
        return cc.to_joints_frame(p, m, s)

    def to_b(p):
        return Vector(tuple(s * sum(m[r][c] * p[c] for c in range(3)) for r in range(3)))

    arm, meshes = _load(bpy, args.rig)
    if any(abs(arm.matrix_world[i][j] - (1.0 if i == j else 0.0)) > 1e-6 for i in range(4) for j in range(4)):
        raise CannotRun("the armature object is not at identity")
    b2j = {p: u for u, p in mic.UNITY_TO_PIPESCULPT.items()}
    joints = {j["name"]: j for j in jdoc["joints"]}
    parents = {b.name: (b.parent.name if b.parent else None) for b in arm.data.bones}
    bone_joint = cc.joint_for_bones(parents, b2j, joints)

    # The feet's own vertices (dominant weight), in the joints frame.
    feet = {side: [] for side, _ in SIDES}
    before = {}
    for o in meshes:
        gname = {g.index: g.name for g in o.vertex_groups}
        gj = {g: bone_joint[g] for g in gname.values() if g in bone_joint}
        for v in o.data.vertices:
            j = cc.dominant_joint(((gname[g.group], g.weight) for g in v.groups), gj)
            if j in ("LeftFoot", "RightFoot"):
                feet[j[:-4]].append(to_j(tuple(o.matrix_world @ v.co)))
        before[o.name] = (len(o.data.vertices), len(o.data.shape_keys.key_blocks) if o.data.shape_keys else 0,
                          _sums(o))

    toe = {}
    for side, _ in SIDES:
        t = tc.toe_joint(feet[side], ball_len)
        a = joints[side + "Foot"]["center"]
        t["heel_behind_ankle_mm"] = round(a[2] - t["heel"], 3)
        t["ball_ahead_of_ankle_mm"] = round(t["ball"] - a[2], 3)
        t["tip_ahead_of_ankle_mm"] = round(t["tip"] - a[2], 3)
        toe[side] = t
    report["toes"] = {k: {kk: (list(map(lambda x: round(x, 3), vv)) if isinstance(vv, tuple) else vv)
                          for kk, vv in t.items()} for k, t in toe.items()}

    # Bones.
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm.data.edit_bones
    for side, suf in SIDES:
        b = eb.new(f"toes.{suf}")
        b.head = to_b(toe[side]["centre"])
        b.tail = to_b(toe[side]["tail"])
        b.parent = eb[f"foot.{suf}"]
        b.use_connect = False
        b.roll = 0.0
    bpy.ops.object.mode_set(mode='OBJECT')

    # Weights: the foot's weight ahead of the ball goes to the toes.
    moved = 0
    for o in meshes:
        for side, suf in SIDES:
            fg = o.vertex_groups.get(f"foot.{suf}")
            if fg is None:
                continue
            tg = o.vertex_groups.new(name=f"toes.{suf}")
            if args.sabotage == "weights":
                continue
            for v in o.data.vertices:
                w = next((g.weight for g in v.groups if g.group == fg.index), 0.0)
                if w <= 0.0:
                    continue
                z = to_j(tuple(o.matrix_world @ v.co))[2]
                wf, wt = tc.split_weight(w, z, toe[side]["ball"], args.blend_mm)
                if wt > 0.0:
                    fg.add([v.index], wf, 'REPLACE')
                    tg.add([v.index], wt, 'REPLACE')
                    moved += 1
    report["vertices_split"] = moved

    bpy.ops.object.select_all(action='DESELECT')
    for o in meshes + [arm]:
        o.select_set(True)
    bpy.context.view_layer.objects.active = arm
    result = bpy.ops.pipe_sculpt.export_unity_fbx(filepath=args.out_rig, only_selected=True)
    if result != {'FINISHED'}:
        raise CannotRun(f"export_unity_fbx returned {sorted(result)}")
    report["out_rig"] = args.out_rig
    report["out_rig_bytes"] = os.path.getsize(args.out_rig)

    out = dict(jdoc)
    out["joints"] = list(jdoc["joints"]) + [
        tc.joint_entry(f"{side}Toes", f"{side}Foot", toe[side]["centre"], toe[side]["tail"]) for side, _ in SIDES]
    out["toes"] = {"tool": "PipeSculpt tools/hr_toes.py", "from_joints_md5": report["joints_md5"],
                   "rig": os.path.basename(args.rig), "ball_of_foot_length_mm": ball_len,
                   "blend_mm": args.blend_mm,
                   "assumed": ["the joint centre half way between the section's extremes",
                               "the weight blend half-width"]}
    with open(args.out_joints, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
        fh.write("\n")

    # --- checks on the exported file ---
    arm2, meshes2 = _load(bpy, args.out_rig)
    bones = arm2.data.bones
    worst, where = 0.0, ""
    for j in out["joints"]:
        p = mic.UNITY_TO_PIPESCULPT.get(j["name"])
        if p not in bones:
            raise CannotRun(f"exported rig lacks {p}")
        d = max(abs(a - b) for a, b in zip(to_j(tuple(arm2.matrix_world @ bones[p].head_local)), j["center"]))
        if d > worst:
            worst, where = d, j["name"]
    report["rest_worst_mm"], report["rest_worst_joint"] = round(worst, 4), where
    rest_ok = worst <= args.rest_tol_mm

    wworst, counts_ok = 0.0, True
    for o in meshes2:
        nv, nk, sums = before[o.name]
        k2 = len(o.data.shape_keys.key_blocks) if o.data.shape_keys else 0
        counts_ok = counts_ok and nv == len(o.data.vertices) and nk == k2
        wworst = max(wworst, max(abs(a - b) for a, b in zip(sums, _sums(o))))
    report["weight_sum_worst"] = wworst
    report["counts_same"] = counts_ok
    weights_ok = wworst <= 1e-5

    def evaluated(o):
        dg = bpy.context.evaluated_depsgraph_get()
        me = o.evaluated_get(dg).to_mesh()
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        o.evaluated_get(dg).to_mesh_clear()
        return co.reshape(-1, 3) @ np.array(o.matrix_world.to_3x3()).T + np.array(o.matrix_world.to_translation())

    rest_co = {o.name: evaluated(o) for o in meshes2}
    for _, suf in SIDES:
        pb = arm2.pose.bones[f"toes.{suf}"]
        pb.rotation_mode = 'QUATERNION'
        # Up about the joints frame's +X (the toes' flexion axis), in the bone's own frame.
        axis_b = (arm2.matrix_world.to_3x3() @ bones[f"toes.{suf}"].matrix_local.to_3x3()).inverted() @ to_b((1.0, 0.0, 0.0)).normalized()
        pb.rotation_quaternion = Matrix.Rotation(math.radians(-30.0), 3, axis_b).to_quaternion()
    bpy.context.view_layer.update()
    behind_worst, tip_move = 0.0, float("inf")
    for o in meshes2:
        now = evaluated(o)
        d = np.abs(now - rest_co[o.name]).max(axis=1) * 1000.0
        zj = np.array([to_j(tuple(p))[2] for p in rest_co[o.name]])
        xj = np.array([to_j(tuple(p))[0] for p in rest_co[o.name]])
        for side, _ in SIDES:
            mask_side = (xj < 0) if side == "Left" else (xj > 0)
            behind = mask_side & (zj < toe[side]["ball"] - args.blend_mm)
            if behind.any():
                behind_worst = max(behind_worst, float(d[behind].max()))
            ahead = mask_side & (zj > toe[side]["tip"] - 5.0)
            if ahead.any():
                tip_move = min(tip_move, float(d[ahead].max()))
    report["bend_behind_ball_worst_mm"] = round(behind_worst, 5)
    report["bend_tip_moved_mm"] = round(tip_move, 3) if math.isfinite(tip_move) else None
    bends_ok = behind_worst <= 0.01 and math.isfinite(tip_move) and tip_move > 20.0

    report["checks"] = {"rest": rest_ok, "weights": weights_ok, "bends": bends_ok, "keys": counts_ok}
    return 0 if all(report["checks"].values()) else 1


def main():
    args = _args()
    report = {"rig": args.rig, "joints": args.joints, "sabotage": args.sabotage}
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
