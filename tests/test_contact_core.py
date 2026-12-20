"""contact_core: bone -> joint, dominant weight, frame, hull support check."""
from __future__ import annotations

import pytest

import contact_core as cc
import marv_import_core as mic


def test_unnamed_bones_go_to_nearest_named_ancestor():
    parents = {"root": None, "pelvis": "root", "hand.L": "pelvis", "index_01.L": "hand.L",
               "index_02.L": "index_01.L"}
    b2j = {"pelvis": "Hips", "hand.L": "LeftHand", "index_01.L": "LeftIndexProximal"}
    got = cc.joint_for_bones(parents, b2j, ["Hips", "LeftHand"])
    assert got == {"pelvis": "Hips", "hand.L": "LeftHand", "index_01.L": "LeftHand",
                   "index_02.L": "LeftHand"}  # root has no named ancestor: left out


def test_hierarchy_loop_is_refused():
    with pytest.raises(cc.ContactError):
        cc.joint_for_bones({"a": "b", "b": "a"}, {}, [])


def test_dominant_joint_adds_groups_of_one_joint():
    gj = {"hand.L": "LeftHand", "index_01.L": "LeftHand", "forearm.L": "LeftLowerArm"}
    # 0.3 + 0.3 on the hand beats 0.4 on the forearm.
    assert cc.dominant_joint([("forearm.L", 0.4), ("hand.L", 0.3), ("index_01.L", 0.3)], gj) == "LeftHand"
    assert cc.dominant_joint([("forearm.L", 0.4), ("hand.L", 0.3)], gj) == "LeftLowerArm"
    assert cc.dominant_joint([("unknown", 1.0)], gj) is None


def test_dominant_joint_tie_does_not_depend_on_order():
    gj = {"a": "B", "b": "A"}
    assert cc.dominant_joint([("a", 0.5), ("b", 0.5)], gj) == "A"
    assert cc.dominant_joint([("b", 0.5), ("a", 0.5)], gj) == "A"


def test_frame_round_trip_with_axis_matrix():
    m = mic.axis_matrix("+Y", "+Z", "+X")
    x = (-80.0, 903.5, 12.0)  # mm, Unity frame: left hip
    blender = tuple(0.001 * sum(m[r][c] * x[c] for c in range(3)) for r in range(3))
    # Blender: up +Z, forward -Y, the character's left at +X.
    assert blender[2] == pytest.approx(0.9035)
    assert blender[1] == pytest.approx(-0.012)
    assert blender[0] == pytest.approx(0.080)
    back = cc.to_joints_frame(blender, m, 0.001)
    assert back == pytest.approx(x)


def test_support_gap_is_zero_for_extremes_and_not_for_a_missing_one():
    cube = [(x, y, z) for x in (0.0, 1.0) for y in (0.0, 1.0) for z in (0.0, 1.0)]
    inside = cube + [(0.5, 0.5, 0.5), (0.2, 0.9, 0.4)]
    dirs = cc.fibonacci_directions(200)
    assert cc.support_gap(inside, cube, dirs) == pytest.approx(0.0, abs=1e-12)
    # The check must be able to fail: drop one corner.
    assert cc.support_gap(inside, cube[:-1], dirs) > 0.1


def test_directions_are_unit():
    for d in cc.fibonacci_directions(50) + cc.random_directions(50, 7):
        assert sum(c * c for c in d) == pytest.approx(1.0)


def test_document_is_sorted_and_rounded():
    doc = cc.document("abc", "mm", {"up": "+Y", "forward": "+Z", "right": "+X"},
                      {"LeftFoot": [(1.00049, 2.0, 3.0), (0.0, 0.0, 0.0)], "Hips": [(5.0, 5.0, 5.0)]},
                      {"tool": "t"})
    assert [j["joint"] for j in doc["joints"]] == ["Hips", "LeftFoot"]
    assert doc["joints"][1]["points"] == [[0.0, 0.0, 0.0], [1.0, 2.0, 3.0]]
    assert doc["schema"] == "hr.contact/1" and doc["skeleton_md5"] == "abc"
    with pytest.raises(cc.ContactError):
        cc.document("abc", "mm", {"up": "+Y", "forward": "+Z", "right": "+X"}, {}, {})
