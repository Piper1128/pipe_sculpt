"""untangle_core without Blender: region growth, fold detection, relax, and the
loop's stop rule, on small hand-made meshes with known answers."""
import untangle_core as uc


def test_grow_rings_on_a_path():
    nb = uc.neighbours(6, [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5)])
    assert uc.grow({0}, nb, 0) == {0}
    assert uc.grow({0}, nb, 2) == {0, 1, 2}
    assert uc.grow({2}, nb, 1) == {1, 2, 3}


def test_folded_corners_flat_pair_is_clean():
    coords = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)]
    assert uc.folded_corners(coords, [(0, 1, 2), (1, 3, 2)]) == set()


def test_folded_corners_finds_a_pair_folded_onto_itself():
    # Corner 3 swung over the shared edge 1-2 to the far side of the first
    # triangle: the two triangles now face each other (cos = -1).
    coords = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0.2, 0.2, 0.0)]
    assert uc.folded_corners(coords, [(0, 1, 2), (1, 3, 2)]) == {1, 2}


def test_relax_moves_only_the_region_toward_the_mean():
    coords = [(0, 0, 0), (2, 0, 0), (1, 4, 0)]
    nb = uc.neighbours(3, [(0, 2), (1, 2)])
    out = uc.relax(coords, {2}, nb, 0.5)
    assert out[0] == coords[0] and out[1] == coords[1]
    assert out[2] == (1.0, 2.0, 0.0)


def test_untangle_stops_when_nothing_is_bad_and_projects_the_region():
    coords = [(0, 0, 0), (2, 0, 0), (1, 4, 1)]
    edges = [(0, 2), (1, 2)]
    flat = lambda p: (p[0], p[1], 0.0)          # the "source" is the plane z = 0
    calls = []

    def find_bad(c):
        calls.append(c[2])
        return {2} if c[2][2] != 0 else set()
    out, log = uc.untangle(coords, edges, find_bad, flat, rings=0, steps=1, rounds=5)
    assert out[2][2] == 0.0 and out[0] == (0, 0, 0)
    assert log == [{"bad": 1, "moved": 1}, {"bad": 0, "moved": 0}]


def test_untangle_gives_up_after_rounds_and_says_so():
    out, log = uc.untangle([(0, 0, 0), (1, 0, 0)], [(0, 1)], lambda c: {0}, lambda p: p,
                           rings=0, steps=1, rounds=3)
    assert len(log) == 4 and log[-1] == {"bad": 1, "moved": 0}


def test_untangle_keeps_the_best_round_when_it_gets_worse():
    seq = iter([{0, 1}, {0}, {0, 1}, {0, 1}])
    state = {"n": 0}

    def find_bad(c):
        state["n"] += 1
        return next(seq)

    def project(p):
        return (p[0], p[1], p[2] + 1.0)          # every round moves the corners
    out, log = uc.untangle([(0, 0, 0), (1, 0, 0)], [(0, 1)], find_bad, project,
                           rings=0, steps=1, rounds=3)
    assert log[-1] == {"bad": 1, "moved": 0, "kept_best": True}
    assert out[0][2] == 1.0                      # the coords after round 1, not round 3
