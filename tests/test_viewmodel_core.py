"""viewmodel_core: which renderer a face of a skinned body goes to."""
import viewmodel_core as vc


def test_arm_bones_go_to_arms_and_the_clavicle_stays():
    for b in ("upper_arm.L", "forearm.R", "hand.L"):
        assert vc.part_of_bone(b) == vc.ARMS
    assert vc.part_of_bone("clavicle.L") == vc.BODY
    assert vc.part_of_bone("head") == vc.HEAD
    assert vc.part_of_bone("neck") == vc.BODY


def test_the_heaviest_bone_over_the_face_names_the_part():
    # Two vertices lean to the chest, one hard to the upper arm: the sum decides.
    w = [{"chest": 0.6, "upper_arm.L": 0.4}, {"chest": 0.6, "upper_arm.L": 0.4},
         {"upper_arm.L": 1.0}]
    assert vc.face_part(w) == vc.ARMS  # 1.8 against 1.2
    w[2] = {"chest": 1.0}
    assert vc.face_part(w) == vc.BODY  # 2.2 against 0.8


def test_ties_and_unweighted_faces_go_to_the_body():
    assert vc.face_part([{"hand.L": 0.5, "chest": 0.5}]) == vc.BODY
    assert vc.face_part([{}, {"head": 0.0}]) == vc.BODY
    # A tie between two arm bones is still the arms.
    assert vc.face_part([{"hand.L": 0.5, "forearm.L": 0.5}]) == vc.ARMS


def test_split_faces_keeps_every_face_once():
    weights = [{"head": 1.0}, {"hand.R": 1.0}, {"spine": 1.0}, {"head": 1.0}]
    faces = [(0, 3, 2), (1, 1, 2), (2, 2, 2), (0, 1, 2)]
    s = vc.split_faces(faces, weights)
    assert sorted(s[vc.ARMS] + s[vc.HEAD] + s[vc.BODY]) == [0, 1, 2, 3]
    assert s[vc.HEAD] == [0]
    assert s[vc.ARMS] == [1]
    assert s[vc.BODY] == [2, 3]


def test_finger_bones_go_to_arms():
    # Marv's bodies with fingers (Marv H069, marv_to_unity --hand-groups) carry the
    # rig's thirty finger bones; a finger left on the body layer is hidden in the
    # viewmodel preset and drawn behind the weapon in the others.
    for f in ("thumb", "index", "middle", "ring", "pinky"):
        for i in (1, 2, 3):
            for s in ("L", "R"):
                assert vc.part_of_bone("%s_%02d.%s" % (f, i, s)) == vc.ARMS
    # A face of fingertip vertices weighted to a finger alone is an arms face.
    assert vc.face_part([{"index_03.L": 1.0}] * 3) == vc.ARMS
    # Names that only look like fingers stay where they were.
    assert vc.part_of_bone("thumb.L") == vc.BODY
    assert vc.part_of_bone("index_04.L") == vc.BODY


def test_split_faces_puts_every_face_a_shape_moves_in_the_head():
    """Marv lab H082: a face with a vertex some shape key moves goes to the head, whatever
    its heaviest bone; without head_vertices the split is the bones' alone (the control)."""
    faces = [(0, 1, 2), (2, 3, 4), (4, 5, 6)]
    body = {"spine": 1.0}
    weights = [body] * 7
    assert vc.split_faces(faces, weights)[vc.HEAD] == []
    s = vc.split_faces(faces, weights, head_vertices={3})
    assert s[vc.HEAD] == [1] and s[vc.BODY] == [0, 2]
    # no vertex a shape moves lies on the seam: vertex 3's faces are all in the head
    seam = {v for i in s[vc.HEAD] for v in faces[i]} & {v for i in s[vc.BODY] for v in faces[i]}
    assert 3 not in seam
