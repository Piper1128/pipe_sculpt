"""A rigged body -> Hreyfa's hr.contact/1: per joint, the body points that move with it.

    python tools/hr_contacts.py RIG.fbx JOINTS.json OUT.json [--report R.json]

RIG.fbx: a body whose armature's rest heads sit at the joints file's centres
(e.g. tools/straighten_rest.py's output for Marv's MakeHuman body). Every mesh
vertex at the rest pose goes to the joint that carries most of its skin weight
(contact_core.dominant_joint; bones the joints file does not name count for
their nearest named ancestor), is put in the joints file's frame and unit, and
each joint keeps the convex hull of its vertices (scipy.spatial.ConvexHull).

Checks, each reported:
  rest     every mapped bone head within --rest-tol-mm of the joints' centre
           (the frame and scale are the clip baker's, so this is the known case),
  assigned every vertex has a joint,
  hull     the hull's support equals the full set's in 2000 Fibonacci and 500
           random directions (worst shortfall <= 1e-6 mm): the stored points
           answer 'lowest point under any rotation' as all vertices would,
  feet     the foot's extremes relative to the ankle, printed beside Hreyfa
           journal #22's numbers (heel 61.4 behind, toe 206.7 ahead, sole -1.9).

--sabotage frame: drops the transpose (M instead of M^T); the rest check must fail.
--sabotage hull:  drops each hull's lowest point; the hull check must fail.

Exit 0 = all checks hold; 1 = one failed; 2 = could not run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys

_ADDON_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ADDON_PARENT = os.path.dirname(_ADDON_ROOT)
_ADDON_NAME = os.path.basename(_ADDON_ROOT)

HULL_TOL_MM = 1e-6


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser(prog="hr_contacts")
    p.add_argument("rig")
    p.add_argument("joints")
    p.add_argument("out")
    p.add_argument("--rest-tol-mm", type=float, default=1.0)
    p.add_argument("--report", default="")
    p.add_argument("--sabotage", choices=("frame", "hull"), default="")
    return p.parse_args(argv)


class CannotRun(RuntimeError):
    pass


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_head():
    try:
        return subprocess.run(["git", "-C", _ADDON_ROOT, "rev-parse", "--short=12", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _run(args, report):
    import bpy
    import numpy as np
    from scipy.spatial import ConvexHull

    sys.path.insert(0, _ADDON_PARENT)
    import importlib
    cc = importlib.import_module(f"{_ADDON_NAME}.contact_core")
    mic = importlib.import_module(f"{_ADDON_NAME}.marv_import_core")

    with open(args.joints, "rb") as fh:
        raw = fh.read()
    jdoc = json.loads(raw)
    joints = {j["name"]: tuple(j["center"]) for j in jdoc["joints"]}
    frame = {k: jdoc[k] for k in ("up", "forward", "right")}
    m = mic.axis_matrix(frame["up"], frame["forward"], frame["right"])
    s = 0.001 if jdoc.get("unit") == "mm" else 1.0
    md5 = hashlib.md5(raw).hexdigest()
    report["joints_md5"] = md5

    def to_j(p):
        if args.sabotage == "frame":
            return tuple(sum(m[r][c] * p[c] for c in range(3)) / s for r in range(3))
        return cc.to_joints_frame(p, m, s)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=args.rig)
    arms = [o for o in bpy.data.objects if o.type == 'ARMATURE']
    if len(arms) != 1:
        raise CannotRun(f"expected one armature, found {len(arms)}")
    arm = arms[0]
    bones = arm.data.bones
    b2j = {p: u for u, p in mic.UNITY_TO_PIPESCULPT.items()}
    missing = sorted(u for u in joints if mic.UNITY_TO_PIPESCULPT.get(u) not in bones)
    if missing:
        raise CannotRun(f"rig lacks bones for joints {missing}")

    # rest: the known case, in the frame and scale the points will get.
    worst, where = 0.0, ""
    for u, c in joints.items():
        got = to_j(tuple(arm.matrix_world @ bones[mic.UNITY_TO_PIPESCULPT[u]].head_local))
        d = max(abs(a - b) for a, b in zip(got, c))
        if d > worst:
            worst, where = d, u
    report["rest_worst_mm"], report["rest_worst_joint"] = round(worst, 4), where
    rest_ok = worst <= args.rest_tol_mm

    parents = {b.name: (b.parent.name if b.parent else None) for b in bones}
    bone_joint = cc.joint_for_bones(parents, b2j, joints)

    pts = {u: [] for u in joints}
    unassigned = 0
    meshes = sorted((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: o.name)
    if not meshes:
        raise CannotRun("rig has no mesh")
    scene = bpy.context.scene
    scene.frame_set(scene.frame_start)
    for o in meshes:
        for pb in arm.pose.bones:  # the rest pose, whatever the file carried
            pb.location = (0, 0, 0)
            pb.rotation_quaternion = (1, 0, 0, 0)
            pb.rotation_euler = (0, 0, 0)
            pb.scale = (1, 1, 1)
        dg = bpy.context.evaluated_depsgraph_get()
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        if len(me.vertices) != len(o.data.vertices):
            raise CannotRun(f"{o.name}: evaluated mesh has another vertex count")
        gname = {g.index: g.name for g in o.vertex_groups}
        group_joint = {g: bone_joint[g] for g in gname.values() if g in bone_joint}
        mw = o.matrix_world
        for v, ve in zip(o.data.vertices, me.vertices):
            j = cc.dominant_joint(((gname[g.group], g.weight) for g in v.groups), group_joint)
            if j is None:
                unassigned += 1
                continue
            pts[j].append(to_j(tuple(mw @ ve.co)))
        ev.to_mesh_clear()
        report.setdefault("meshes", []).append({"name": o.name, "vertices": len(o.data.vertices)})
    report["unassigned_vertices"] = unassigned

    dirs = cc.fibonacci_directions(2000) + cc.random_directions(500, 1755)
    D = np.array(dirs)
    sets, per = {}, []
    hull_worst = 0.0
    for u in sorted(joints):
        P = np.array(pts[u])
        if len(P) < 4:
            raise CannotRun(f"{u} has {len(P)} vertices, too few for a hull")
        hv = ConvexHull(P).vertices
        H = P[hv]
        if args.sabotage == "hull":
            H = np.delete(H, H[:, 1].argmin(), axis=0)
        # The support check (contact_core.support_gap's rule, vectorised over all vertices).
        gap = float(((P @ D.T).max(axis=0) - (H @ D.T).max(axis=0)).max())
        hull_worst = max(hull_worst, gap)
        sets[u] = [tuple(map(float, h)) for h in H]
        per.append({"joint": u, "vertices": int(len(P)), "hull_points": int(len(H)),
                    "support_gap_mm": gap, "lowest_y_mm": round(float(P[:, 1].min()), 3)})
    report["joints"] = per
    report["hull_worst_gap_mm"] = hull_worst
    hull_ok = hull_worst <= HULL_TOL_MM

    # feet: the known numbers of journal #22 (relative to the ankle, frame +Y up +Z forward).
    feet = {}
    for side in ("Left", "Right"):
        P = np.array(pts[side + "Foot"])
        a = np.array(joints[side + "Foot"])
        feet[side] = {"toe_ahead_mm": round(float(P[:, 2].max() - a[2]), 1),
                      "heel_behind_mm": round(float(a[2] - P[:, 2].min()), 1),
                      "sole_y_mm": round(float(P[:, 1].min()), 1)}
    report["feet"] = feet
    report["feet_journal22"] = {"toe_ahead_mm": 206.7, "heel_behind_mm": 61.4, "sole_y_mm": -1.9}

    prov = {"tool": "PipeSculpt tools/hr_contacts.py", "commit": _git_head(),
            "rig": os.path.basename(args.rig), "rig_sha256": _sha256(args.rig),
            "joints": os.path.basename(args.joints),
            "rule": "dominant skin weight; unnamed bones count for their nearest named ancestor; convex hull"}
    doc = cc.document(md5, jdoc.get("unit", "m"), frame, sets, prov)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=None, separators=(",", ":"))
        fh.write("\n")
    report["out"] = args.out
    report["out_bytes"] = os.path.getsize(args.out)
    report["checks"] = {"rest": rest_ok, "assigned": unassigned == 0, "hull": hull_ok}
    return 0 if (rest_ok and unassigned == 0 and hull_ok) else 1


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
