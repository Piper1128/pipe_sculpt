"""Body contact shells for Hreyfa: pure Python, no bpy.

Hreyfa's clips put the body on the floor (crouch, kneel, prone). Its skeleton
knows joints only, so its floor rule used a heel under the ankle and a toe at
the foot bone's tail; on Marv's MakeHuman body the foot reaches 207 mm ahead of
the ankle and the shell in front of the knee is 68 mm deep (Hreyfa journal #22).
This module turns a rigged body into, per joint of a marv.joints/1 file, the
points of the body that move with that joint: every vertex goes to the joint
that carries most of its skin weight (bones the joints file does not name count
for their nearest named ancestor), and the points are put in the joints file's
own frame and unit. The tool (tools/hr_contacts.py) keeps only each set's
convex hull, which holds the lowest point under any rotation of the set.

What this is NOT: linear blend skinning. A vertex near a joint moves with a mix
of two bones; here it moves rigidly with the one that weighs most. How far that
is off is measured on the posed body, not assumed small (the tool says so).
"""
from __future__ import annotations

import math
import random
from collections.abc import Iterable, Mapping, Sequence

Vec = tuple[float, float, float]


class ContactError(ValueError):
    """The input violates what the module needs; the message names the item."""


def joint_for_bones(parents: Mapping[str, str | None], bone_to_joint: Mapping[str, str],
                    joints: Iterable[str]) -> dict[str, str]:
    """Each bone's joint: its own if the joints file names it, else its nearest ancestor's.

    parents: bone -> parent bone (None at the top). bone_to_joint: bone ->
    joint name (e.g. 'foot.L' -> 'LeftFoot'). A bone with no named ancestor
    (the control bone 'root') is left out.
    """
    wanted = set(joints)
    out: dict[str, str] = {}
    for bone in parents:
        b: str | None = bone
        seen = set()
        while b is not None:
            if b in seen:
                raise ContactError(f"bone hierarchy loops at {b}")
            seen.add(b)
            j = bone_to_joint.get(b)
            if j is not None and j in wanted:
                out[bone] = j
                break
            b = parents.get(b)
    return out


def dominant_joint(weights: Iterable[tuple[str, float]], group_joint: Mapping[str, str]) -> str | None:
    """The joint that carries the most of one vertex's weight (None: no weight on a joint).

    Weights of groups that map to the same joint add up. Ties go to the joint
    name that sorts first, so the answer does not depend on group order.
    """
    acc: dict[str, float] = {}
    for g, w in weights:
        j = group_joint.get(g)
        if j is not None and w > 0.0:
            acc[j] = acc.get(j, 0.0) + w
    if not acc:
        return None
    best = max(acc.values())
    return min(j for j, w in acc.items() if w == best)


def transpose(m: Sequence[Sequence[float]]) -> tuple[Vec, Vec, Vec]:
    return tuple(tuple(m[r][c] for r in range(3)) for c in range(3))  # type: ignore[return-value]


def to_joints_frame(p: Sequence[float], m: Sequence[Sequence[float]], s: float) -> Vec:
    """A Blender world point to the joints file's frame: M^T p / s.

    m: marv_import_core.axis_matrix(up, forward, right), which takes the joints
    frame to Blender's (orthogonal, det -1 for Unity's frame); s: metres per
    joints unit (0.001 for mm). The inverse of hreyfa_clip_core's s*M*x.
    """
    if not s > 0.0:
        raise ContactError(f"scale must be > 0, is {s}")
    mt = transpose(m)
    return tuple(sum(mt[r][c] * p[c] for c in range(3)) / s for r in range(3))  # type: ignore[return-value]


def fibonacci_directions(n: int) -> list[Vec]:
    """n unit vectors spread over the sphere (deterministic)."""
    if n < 1:
        raise ContactError("need at least one direction")
    out = []
    golden = math.pi * (3.0 - math.sqrt(5.0))
    for i in range(n):
        y = 1.0 - 2.0 * (i + 0.5) / n
        r = math.sqrt(max(0.0, 1.0 - y * y))
        t = golden * i
        out.append((r * math.cos(t), y, r * math.sin(t)))
    return out


def support_gap(points: Sequence[Vec], subset: Sequence[Vec], directions: Sequence[Vec]) -> float:
    """Worst shortfall of subset's support against points' over the directions.

    For a convex hull's vertices this is 0 (up to rounding) in every direction:
    the farthest point of a set along any direction is a hull vertex. It is the
    check that the stored points still answer 'lowest point under a rotation'
    as the whole set would. Points are checked exhaustively, so it is O(n*d).
    """
    if not points or not subset:
        raise ContactError("empty point set")
    worst = 0.0
    for d in directions:
        a = max(p[0] * d[0] + p[1] * d[1] + p[2] * d[2] for p in points)
        b = max(p[0] * d[0] + p[1] * d[1] + p[2] * d[2] for p in subset)
        worst = max(worst, a - b)
    return worst


def random_directions(n: int, seed: int) -> list[Vec]:
    """n unit vectors from a seeded Gaussian, a second set unrelated to the Fibonacci one."""
    rng = random.Random(seed)
    out = []
    while len(out) < n:
        v = (rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1))
        r = math.sqrt(sum(c * c for c in v))
        if r > 1e-9:
            out.append(tuple(c / r for c in v))  # type: ignore[arg-type]
    return out


def document(joints_md5: str, unit: str, frame: Mapping[str, str], sets: Mapping[str, Sequence[Vec]],
             provenance: Mapping[str, object], digits: int = 3) -> dict:
    """The hr.contact/1 document: per joint, its body points in the joints frame.

    Joints are written in sorted order and points sorted, rounded to `digits`
    decimals, so the same input gives the same bytes.
    """
    if not sets:
        raise ContactError("no joint has points")
    out = []
    for name in sorted(sets):
        pts = sorted({tuple(round(c, digits) for c in p) for p in sets[name]})
        if not pts:
            raise ContactError(f"{name} has no points")
        out.append({"joint": name, "points": [list(p) for p in pts]})
    return {
        "schema": "hr.contact/1",
        "unit": unit,
        "up": frame["up"], "forward": frame["forward"], "right": frame["right"],
        "skeleton_md5": joints_md5,
        "meaning": ("per joint: the convex hull of the body's vertices whose skin weight is "
                    "mostly that joint's, at the skeleton's rest pose, in the skeleton's frame; "
                    "a point moves rigidly with its joint (world = joint + R (p - joint rest centre))"),
        "provenance": dict(provenance),
        "joints": out,
    }
