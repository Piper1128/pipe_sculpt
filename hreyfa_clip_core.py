"""Hreyfa clip reader -- pure Python, no bpy (Born Clean).

Hreyfa writes its animation as hr.clip/1 (Hreyfa docs/hr-clip-1.md); its
HR-000 D-000.4 says the road to Unity is a baked FBX through PipeSculpt, over a
file boundary: Hreyfa writes the file and PipeSculpt reads it. This module is
the reading half and the arithmetic; tools/hr_clip_to_fbx.py does the bpy part.

hr.clip/1, as far as it is read here:

    {"schema": "hr.clip/1", "unit": "mm", "up": "+Y", "forward": "+Z",
     "right": "+X", "name": ..., "fps": 30, "loop": true,
     "skeleton": {"schema": "marv.joints/1", "md5": ...},
     "bones": ["Hips", ...],            # Unity HumanBodyBones names
     "root": [[x, y, z], ...],          # the Hips joint per frame, in the frame above
     "rotations": [[[w, x, y, z], ...], ...]}   # per frame, per bone

A rotation is local: relative to the rest pose and to the parent bone, in the
clip's frame (Hreyfa's rest bones carry no orientation of their own, so a
local rotation is the bone's turn about its joint, written in the parent's
rest axes, which are the frame's axes).

Into Blender: M (marv_import_core.axis_matrix) takes the clip's frame to the
armature's, s its unit to metres. With R the bone's rest rotation in armature
space (bone.matrix_local's 3x3), the pose bone's rotation is

    basis = R^T (M Q M^T) R           Q = the clip's rotation as a matrix

which holds whatever the parent does: a bone's turn from rest, seen in the
armature, is D_b = D_parent (M Q_b M^T), and Blender composes
pose_b = pose_parent R_parent^T R_b basis_b. Matrices, not quaternion
algebra, because M can change handedness (Unity's frame, det -1).

The hips' position: basis location = R^T (s M (root - hips_rest)), with R the
rest of the bone that carries it: the hips bone itself, or -- when the hips are
connected to a parent, whose location Blender then ignores -- that unposed
top bone (marv_to_unity's 'root'). Either way the bone's own parent is unposed.

Public API:
  parse_clip(doc)                 -> dict (refuses what it cannot read)
  quat_to_matrix(q) / matrix_to_quat(m)
  pose_basis(q, m, rest)          -> (w, x, y, z), Blender's rotation_quaternion
  hips_location(root, hips_rest, m, s, rest) -> (x, y, z)
  forward_positions(joints, clip, frame) -> {unity name: (x, y, z)} in the clip's frame
"""
from __future__ import annotations

import math


class ClipError(ValueError):
    """The clip violates hr.clip/1 as read here. The message names the item."""


def _quat(value, where):
    if (not isinstance(value, (list, tuple)) or len(value) != 4
            or not all(isinstance(c, (int, float)) and not isinstance(c, bool) for c in value)):
        raise ClipError(f"{where} must be [w, x, y, z] numbers, got {value!r}")
    n = math.sqrt(sum(c * c for c in value))
    if abs(n - 1.0) > 1e-6:
        raise ClipError(f"{where} is not a unit quaternion (|q| = {n})")
    return tuple(float(c) for c in value)


def _vec(value, where):
    if (not isinstance(value, (list, tuple)) or len(value) != 3
            or not all(isinstance(c, (int, float)) and not isinstance(c, bool) for c in value)):
        raise ClipError(f"{where} must be [x, y, z] numbers, got {value!r}")
    return tuple(float(c) for c in value)


def parse_clip(doc: dict) -> dict:
    if not isinstance(doc, dict) or doc.get("schema") != "hr.clip/1":
        raise ClipError("not an hr.clip/1 document ('schema')")
    for key in ("unit", "up", "forward", "right", "name", "fps", "loop", "skeleton", "bones",
                "root", "rotations"):
        if key not in doc:
            raise ClipError(f"missing '{key}'")
    if doc["unit"] not in ("mm", "m"):
        raise ClipError(f"'unit' must be mm or m, got {doc['unit']!r}")
    fps = doc["fps"]
    if not isinstance(fps, (int, float)) or isinstance(fps, bool) or not fps > 0:
        raise ClipError(f"'fps' must be a number > 0, got {fps!r}")
    bones = doc["bones"]
    if not isinstance(bones, list) or not bones or not all(isinstance(b, str) for b in bones):
        raise ClipError("'bones' must be a non-empty list of names")
    if len(set(bones)) != len(bones):
        raise ClipError("'bones' names a bone twice")
    root, rot = doc["root"], doc["rotations"]
    if not isinstance(root, list) or not isinstance(rot, list) or not root or len(root) != len(rot):
        raise ClipError("'root' and 'rotations' must be non-empty lists of one length (frames)")
    frames = []
    for f, row in enumerate(rot):
        if not isinstance(row, list) or len(row) != len(bones):
            raise ClipError(f"'rotations' frame {f} has not one rotation per bone")
        frames.append([_quat(q, f"rotations[{f}][{b}]") for b, q in enumerate(row)])
    skel = doc["skeleton"]
    if not isinstance(skel, dict) or skel.get("schema") != "marv.joints/1" or "md5" not in skel:
        raise ClipError("'skeleton' must name a marv.joints/1 file and its md5")
    props = []
    if "props" in doc:  # optional (Hreyfa 7098436): hand-held objects as top-level bones
        if not isinstance(doc["props"], list):
            raise ClipError("'props' must be a list")
        seen = set(bones)
        for k, pr in enumerate(doc["props"]):
            if not isinstance(pr, dict) or not isinstance(pr.get("name"), str) or not isinstance(pr.get("frames"), list):
                raise ClipError(f"'props'[{k}] must have a name and frames")
            name = pr["name"]
            if name in seen:
                raise ClipError(f"'props' name {name!r} is a bone's or another prop's")
            seen.add(name)
            if len(pr["frames"]) != len(root):
                raise ClipError(f"'props' {name!r} has {len(pr['frames'])} frames, the clip {len(root)}")
            pos, rq = [], []
            for f, fr in enumerate(pr["frames"]):
                if not isinstance(fr, list) or len(fr) != 2:
                    raise ClipError(f"'props' {name!r} frame {f} must be [[x, y, z], [w, x, y, z]]")
                pos.append(_vec(fr[0], f"props {name} frame {f} position"))
                rq.append(_quat(fr[1], f"props {name} frame {f} rotation"))
            props.append({"name": name, "position": pos, "rotation": rq})
    return {
        "name": str(doc["name"]), "fps": float(fps), "loop": bool(doc["loop"]),
        "unit": doc["unit"], "up": doc["up"], "forward": doc["forward"], "right": doc["right"],
        "skeleton_md5": str(skel["md5"]), "bones": list(bones),
        "root": [_vec(p, f"root[{f}]") for f, p in enumerate(root)], "rotations": frames,
        "props": props,
    }


# --- 3x3 matrices as row tuples ----------------------------------------------

def _mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def _t(a):
    return tuple(tuple(a[j][i] for j in range(3)) for i in range(3))


def _apply(a, v):
    return tuple(a[i][0] * v[0] + a[i][1] * v[1] + a[i][2] * v[2] for i in range(3))


def quat_to_matrix(q):
    w, x, y, z = q
    return ((1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)),
            (2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)),
            (2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)))


def matrix_to_quat(m):
    """A proper rotation matrix to a unit quaternion with w >= 0."""
    tr = m[0][0] + m[1][1] + m[2][2]
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        q = (0.25 * s, (m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s)
    elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        s = math.sqrt(1.0 + m[0][0] - m[1][1] - m[2][2]) * 2
        q = ((m[2][1] - m[1][2]) / s, 0.25 * s, (m[0][1] + m[1][0]) / s, (m[0][2] + m[2][0]) / s)
    elif m[1][1] > m[2][2]:
        s = math.sqrt(1.0 + m[1][1] - m[0][0] - m[2][2]) * 2
        q = ((m[0][2] - m[2][0]) / s, (m[0][1] + m[1][0]) / s, 0.25 * s, (m[1][2] + m[2][1]) / s)
    else:
        s = math.sqrt(1.0 + m[2][2] - m[0][0] - m[1][1]) * 2
        q = ((m[1][0] - m[0][1]) / s, (m[0][2] + m[2][0]) / s, (m[1][2] + m[2][1]) / s, 0.25 * s)
    n = math.sqrt(sum(c * c for c in q))
    q = tuple(c / n for c in q)
    return q if q[0] >= 0 else tuple(-c for c in q)


def pose_basis(q, m, rest):
    """Blender's rotation_quaternion for a bone with rest rotation `rest` (3x3,
    armature space) from the clip's local rotation q in the frame M maps."""
    d = _mul(_mul(m, quat_to_matrix(q)), _t(m))
    return matrix_to_quat(_mul(_mul(_t(rest), d), rest))


def prop_pose(p, q, m, s):
    """Location and rotation_quaternion for a prop bone with rest = identity
    (head at the armature origin, no parent): the prop's origin p (clip
    frame, clip unit) and world rotation q land at s*M*p with rotation
    M R(q) M^T, so a point x in the prop's own axes lands at s*M*(p + R(q) x)."""
    return tuple(s * c for c in _apply(m, p)), pose_basis(q, m, ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))


def prop_point(prop, frame, x):
    """A point x in the prop's own axes (clip unit), in the clip's frame at a frame."""
    r = _qrot(prop["rotation"][frame], x)
    return tuple(prop["position"][frame][i] + r[i] for i in range(3))


def hips_location(root, hips_rest, m, s, rest):
    delta = tuple(s * c for c in _apply(m, tuple(root[i] - hips_rest[i] for i in range(3))))
    return _apply(_t(rest), delta)


# --- forward kinematics in the clip's own frame (the check's truth) ----------

def _qmul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (aw * bw - ax * bx - ay * by - az * bz, aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw)


def _qrot(q, v):
    return _apply(quat_to_matrix(q), v)


def forward_positions(joints: dict, clip: dict, frame: int) -> dict:
    """World joint positions at a frame, in the clip's frame and unit, as Hreyfa's
    forward_all computes them. joints: {name: {"parent": name|None, "center": (x,y,z)}};
    bones the clip does not name keep their rest rotation (identity)."""
    local = dict(zip(clip["bones"], clip["rotations"][frame]))
    pos, rot = {}, {}

    def solve(name):
        if name in pos:
            return
        j = joints[name]
        q = local.get(name, (1.0, 0.0, 0.0, 0.0))
        if j["parent"] is None:
            pos[name] = clip["root"][frame]
            rot[name] = q
            return
        p = j["parent"]
        solve(p)
        off = tuple(j["center"][i] - joints[p]["center"][i] for i in range(3))
        r = _qrot(rot[p], off)
        pos[name] = tuple(pos[p][i] + r[i] for i in range(3))
        rot[name] = _qmul(rot[p], q)

    for name in joints:
        solve(name)
    return pos
