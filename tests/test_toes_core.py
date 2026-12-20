"""toes_core: the toe joint from a foot's vertices, and the weight split."""
from __future__ import annotations

import pytest

import toes_core as tc


def box_foot(heel=-60.0, tip=200.0, top=60.0, half=40.0, n=27):
    pts = []
    for i in range(n):
        z = heel + (tip - heel) * i / (n - 1)
        for x in (-half, half):
            for y in (0.0, top):
                pts.append((x - 80.0, y, z))
    return pts


def test_joint_from_heel_and_ansur_length():
    j = tc.toe_joint(box_foot(), 200.0, band=6.0)
    assert j["heel"] == -60.0 and j["tip"] == 200.0
    assert j["ball"] == pytest.approx(140.0)
    assert j["centre"] == pytest.approx((-80.0, 30.0, 140.0))
    assert j["tail"] == pytest.approx((-80.0, 30.0, 200.0))


def test_ball_beyond_tip_is_refused():
    with pytest.raises(tc.ToesError):
        tc.toe_joint(box_foot(), 300.0)


def test_empty_band_is_refused():
    with pytest.raises(tc.ToesError):
        tc.toe_joint(box_foot(n=3), 200.0, band=1.0)


def test_split_keeps_the_sum_and_is_monotone():
    last = -1.0
    for k in range(-40, 41):
        z = 140.0 + k
        f, t = tc.split_weight(0.8, z, 140.0, 15.0)
        assert f + t == pytest.approx(0.8)
        assert t >= last
        last = t
    assert tc.split_weight(1.0, 120.0, 140.0, 15.0) == (1.0, 0.0)
    assert tc.split_weight(1.0, 160.0, 140.0, 15.0) == (0.0, 1.0)
    assert tc.split_weight(1.0, 140.0, 140.0, 15.0)[1] == pytest.approx(0.5)


def test_bad_blend_is_refused():
    with pytest.raises(tc.ToesError):
        tc.toes_share(0.0, 0.0, 0.0)


def test_joint_entry_shape():
    e = tc.joint_entry("LeftToes", "LeftFoot", (-80, 30, 140), (-80, 30, 200))
    assert e["name"] == "LeftToes" and e["parent"] == "LeftFoot"
    assert e["center"] == [-80, 30, 140] and "ansur2" in e["provenance"]["source"]
