"""tools/marv_face.py's pure part: where the body is cut under the head's neck (Marv H075)."""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import marv_face  # noqa: E402

NECK = {"bottom": {"y": 0.0, "r": 50.0}, "top": {"y": 100.0, "r": 50.0}}


def test_cut_skips_a_bulge_under_the_end():
    # the frustum, and a 7 mm bulge from 80 to 94 (as the retopo's rounding under the jaw)
    pts = [(50.0, float(y), 0.0) for y in range(100)] + [(57.0, float(y), 0.0) for y in range(80, 95)]
    assert marv_face.find_cut(pts, NECK, 97.0, 8.0) == 76.0


def test_cut_without_a_bulge_is_the_band():
    pts = [(50.0, float(y), 0.0) for y in range(100)]
    assert marv_face.find_cut(pts, NECK, 97.0, 8.0) == 89.0


def test_cut_refuses_when_the_body_is_never_the_neck():
    pts = [(57.0, float(y), 0.0) for y in range(100)]
    with pytest.raises(RuntimeError):
        marv_face.find_cut(pts, NECK, 97.0, 8.0)
