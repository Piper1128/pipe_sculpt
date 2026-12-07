"""face_core's neck sections (Marv H083): a round neck on the axis as before, and a neck whose
front recedes linearly to R at the top while its back stays (each end's cz, a, b)."""
from __future__ import annotations

import math
import os
import sys

import pytest

import face_core as fc

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import marv_face  # noqa: E402

R = 60.0   # the recess at the top (H083's male)


def neck(recess=0.0, sections=True):
    bot = {"y": 1388.0, "r": 69.0}
    top = {"y": 1575.0, "r": 63.0}
    if sections:
        bot.update(cz=0.0, a=69.0, b=69.0)
        top.update(cz=-0.5 * recess, a=63.0, b=63.0 - 0.5 * recess)
    return {"bottom": bot, "top": top, "throat": [0.0, 1460.0, 63.0 + (69.0 - 63.0) * (115 / 187) - recess * 72 / 187],
            "nape": [0.0, 1555.0, -(69.0 + (63.0 - 69.0) * 167 / 187)]}


def r_at(y):
    return 69.0 + (y - 1388.0) / 187.0 * (63.0 - 69.0)


def old_junction_point(nk, theta):
    # face_core.junction_point before H083 (the round neck on the axis)
    T, B = nk["throat"], nk["nape"]
    k = (B[1] - T[1]) / (B[2] - T[2])
    b = nk["bottom"]
    g = (nk["top"]["r"] - b["r"]) / (nk["top"]["y"] - b["y"])
    c = math.cos(theta)
    y = (T[1] + k * (c * (b["r"] - g * b["y"]) - T[2])) / (1.0 - k * g * c)
    r = r_at(y)
    return [r * math.sin(theta), y, r * c]


@pytest.mark.parametrize("sections", [True, False])
def test_round_neck_is_the_old_one(sections):
    nk = neck(0.0, sections)
    for th in (0.0, 0.7, math.pi / 2, 2.5, math.pi, -1.1):
        p = old_junction_point(nk, th)
        q = fc.junction_point(nk, th)
        assert max(abs(u - v) for u, v in zip(p, q)) < 1e-9
        assert abs(fc.neck_angle(nk, p) - math.atan2(p[0], p[2])) < 1e-12
    for p in ((10.0, 1400.0, 30.0), (80.0, 1500.0, -5.0)):
        assert abs(fc.neck_offset(nk, p) - (math.hypot(p[0], p[2]) - r_at(p[1]))) < 1e-9


def test_recessed_front_back_and_points_on_it():
    nk = neck(R)
    for y in (1388.0, 1460.0, 1575.0):
        t = (y - 1388.0) / 187.0
        front = fc.neck_point(nk, y, 0.0)
        back = fc.neck_point(nk, y, math.pi)
        side = fc.neck_point(nk, y, math.pi / 2)
        assert abs(front[2] - (r_at(y) - R * t)) < 1e-9      # the front recedes by R t
        assert abs(back[2] + r_at(y)) < 1e-9                  # the back stays
        assert abs(side[0] - r_at(y)) < 1e-9                  # the width stays
        for th in (0.0, 1.0, 2.0, 3.0, -2.0):
            p = fc.neck_point(nk, y, th)
            assert abs(fc.neck_offset(nk, p)) < 1e-9
            assert abs(fc.neck_angle(nk, p) - th) < 1e-9
    # out along the ray from the centre: the offset is the distance
    cz, a, b = fc.neck_section(nk, 1460.0)
    p = fc.neck_point(nk, 1460.0, 0.0)
    assert abs(fc.neck_offset(nk, (0.0, 1460.0, p[2] + 5.0)) - 5.0) < 1e-9


def test_recessed_junction_on_the_plane_and_the_neck():
    nk = neck(R)
    T, B = nk["throat"], nk["nape"]
    k = (B[1] - T[1]) / (B[2] - T[2])
    for th in (0.0, 0.5, 1.5, 2.8, math.pi):
        p = fc.junction_point(nk, th)
        assert abs(p[1] - (T[1] + k * (p[2] - T[2]))) < 1e-9
        assert abs(fc.neck_offset(nk, p)) < 1e-9
    # the old, round junction lies off the recessed front (the control)
    assert fc.neck_offset(nk, old_junction_point(nk, 0.0)) > 10.0


def test_cut_finds_the_recessed_neck_and_not_the_round_one():
    nk = neck(R)
    on = [fc.neck_point(nk, float(y), th) for y in range(1390, 1470) for th in (0.0, 1.5, 3.0)]
    assert marv_face.find_cut(on, nk, 1468.0, 8.0) == 1460.0
    rnd = [[r_at(y) * math.sin(th), float(y), r_at(y) * math.cos(th)]
           for y in range(1390, 1470) for th in (0.0, 1.5, 3.0)]
    with pytest.raises(RuntimeError):
        marv_face.find_cut(rnd, nk, 1468.0, 8.0)
