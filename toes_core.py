"""A toe joint for a body whose foot is one bone: pure Python, no bpy.

Marv's skeleton has no toes (Marv lab H047: "No landmark here gives the toe
joint without the heel's position"). A rigged body gives the heel: the
rearmost point of the foot's own vertices. ANSUR's ball-of-foot length is
heel to ball, so the ball (the metatarsophalangeal line) stands that far ahead
of the measured heel. Hreyfa's floor rule needs the toes to bend there: with a
rigid foot the toe tip, 207 mm ahead of Marv's MakeHuman ankle, lifts the
body in push-off and in kneeling (Hreyfa journal, 2026-12-20).

What is measured and what is not (the tool reports both):
  heel        the foot vertices' least forward coordinate      measured on the body
  ball        heel + ball_of_foot_length                        ANSUR mean, the joints file's own
  joint       the middle of the foot's section at the ball      measured on the body
              (x and height: half way between its extremes)     (the joint centre's depth in the
                                                                 section is ASSUMED half way)
  tail        the toe tip's forward coordinate, the joint's     measured on the body
              x and height
  weights     the foot's weight handed to the toes by a         ASSUMED: blend half-width
              smoothstep over ball +- blend                      (default 15 mm), no source
"""
from __future__ import annotations

from collections.abc import Sequence

Vec = tuple[float, float, float]


class ToesError(ValueError):
    """The input violates what the module needs; the message names the item."""


def smoothstep(e0: float, e1: float, x: float) -> float:
    if not e1 > e0:
        raise ToesError(f"smoothstep needs e1 > e0, has {e0}, {e1}")
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def toes_share(forward: float, ball: float, blend: float) -> float:
    """The part of a foot vertex's weight that goes to the toes: 0 behind
    ball - blend, 1 ahead of ball + blend, smooth between."""
    if not blend > 0.0:
        raise ToesError(f"blend must be > 0, is {blend}")
    return smoothstep(ball - blend, ball + blend, forward)


def split_weight(foot_w: float, forward: float, ball: float, blend: float) -> tuple[float, float]:
    """(foot, toes): the foot's weight split at the ball; the sum is foot_w."""
    t = toes_share(forward, ball, blend)
    toes = foot_w * t
    return foot_w - toes, toes


def toe_joint(foot: Sequence[Vec], ball_of_foot_length: float, band: float = 5.0) -> dict:
    """The toe joint from one foot's vertices in the joints frame (+Y up, +Z forward).

    Returns heel, ball (forward coordinates), centre and tail (points) and the
    number of vertices in the section band.
    """
    if len(foot) < 4:
        raise ToesError("too few foot vertices")
    if not ball_of_foot_length > 0.0:
        raise ToesError("ball_of_foot_length must be > 0")
    heel = min(p[2] for p in foot)
    tip = max(p[2] for p in foot)
    ball = heel + ball_of_foot_length
    if not ball < tip:
        raise ToesError(f"the ball ({ball:.1f}) is not behind the toe tip ({tip:.1f})")
    sec = [p for p in foot if abs(p[2] - ball) <= band]
    if len(sec) < 3:
        raise ToesError(f"only {len(sec)} vertices within {band} mm of the ball")
    x = 0.5 * (min(p[0] for p in sec) + max(p[0] for p in sec))
    y = 0.5 * (min(p[1] for p in sec) + max(p[1] for p in sec))
    return {"heel": heel, "ball": ball, "tip": tip, "centre": (x, y, ball), "tail": (x, y, tip),
            "section_vertices": len(sec)}


def joint_entry(name: str, parent: str, centre: Vec, tail: Vec, digits: int = 6) -> dict:
    """A marv.joints/1 joint entry for a toe joint, with its provenance."""
    return {
        "name": name, "parent": parent,
        "center": [round(c, digits) for c in centre],
        "tail": [round(c, digits) for c in tail],
        "provenance": {
            "landmark": "ball of foot: the body's heel + ANSUR ball_of_foot_length, at the middle "
                        "of the foot's section there; tail at the body's toe tip",
            "source": "PipeSculpt tools/hr_toes.py on the rigged body + ansur2",
        },
    }
