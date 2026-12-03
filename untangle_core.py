"""Untangle a retopo mesh where it crumples, keeping it on the source surface.

Pure Python, no bpy (CLAUDE.md: *_core.py). workflow_ops.py supplies the two
things that need Blender: `find_bad` (which corners sit on a crumple) and
`project` (the nearest point on the high-poly source).

Why: Quadriflow folds the skin where the source has a crease sharper than its
quads can follow. On the Marv male body (eksempel-trunk, 22k target) it left 25
intersecting triangle pairs in the right armpit and 23 edges whose triangles face
each other at the trunk/leg seam and the right hip, with corners up to 2 cm off
the source (tests/verify_folds.py; Spant lab/data/0314 met them as a mail layer
crossing the body). A higher target made it worse (63 / 188 pairs at 33k / 44k).

Method: the corners on a crumple and RINGS rings around them are relaxed toward
their neighbours' mean (uniform Laplacian, weight W) and projected back onto the
source, STEPS times; then the crumples are found again, up to ROUNDS times or
until none are left. A round that does not lower the count widens the region by
RINGS (up to MAX_RINGS); the round with the fewest crumples is the one kept.
Only those regions move; every other corner keeps Quadriflow's position.
"""
from __future__ import annotations

RINGS = 6
STEPS = 20
ROUNDS = 20
MAX_RINGS = 24     # widest region the loop grows to when a round makes no progress
WEIGHT = 0.5
FOLD_COS = -0.5     # two triangles across an edge facing each other past 120 deg


def neighbours(n_verts, edges):
    nb = [[] for _ in range(n_verts)]
    for a, b in edges:
        nb[a].append(b)
        nb[b].append(a)
    return nb


def grow(seeds, nb, rings):
    region = set(seeds)
    front = set(seeds)
    for _ in range(rings):
        front = {n for v in front for n in nb[v]} - region
        region |= front
    return region


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a):
    ln = (a[0] * a[0] + a[1] * a[1] + a[2] * a[2]) ** 0.5
    return (a[0] / ln, a[1] / ln, a[2] / ln) if ln > 0 else (0.0, 0.0, 0.0)


def folded_corners(coords, tris, cos_limit=FOLD_COS):
    """Corners of every edge whose two triangles face each other (cos < cos_limit)."""
    normal = [_unit(_cross(_sub(coords[b], coords[a]), _sub(coords[c], coords[a]))) for a, b, c in tris]
    owner = {}
    out = set()
    for fi, (a, b, c) in enumerate(tris):
        for u, v in ((a, b), (b, c), (c, a)):
            key = (u, v) if u < v else (v, u)
            other = owner.setdefault(key, fi)
            if other != fi:
                n, m = normal[fi], normal[other]
                if n[0] * m[0] + n[1] * m[1] + n[2] * m[2] < cos_limit:
                    out.update(key)
    return out


def relax(coords, region, nb, weight=WEIGHT):
    out = list(coords)
    for v in region:
        ns = nb[v]
        if not ns:
            continue
        mx = sum(coords[n][0] for n in ns) / len(ns)
        my = sum(coords[n][1] for n in ns) / len(ns)
        mz = sum(coords[n][2] for n in ns) / len(ns)
        c = coords[v]
        out[v] = (c[0] + weight * (mx - c[0]), c[1] + weight * (my - c[1]), c[2] + weight * (mz - c[2]))
    return out


def untangle(coords, edges, find_bad, project,
             rings=RINGS, steps=STEPS, rounds=ROUNDS, weight=WEIGHT):
    """Return (coords, log). find_bad(coords) -> set of corner indices on a
    crumple; project(point) -> nearest point on the source. log has one entry
    per round: the number of bad corners found and the region moved."""
    coords = [tuple(c) for c in coords]
    nb = neighbours(len(coords), edges)
    log = []
    r = rings
    best = None
    for _ in range(rounds + 1):
        bad = find_bad(coords)
        if best is None or len(bad) < best[0]:
            best = (len(bad), list(coords))
        if not bad or len(log) == rounds:
            log.append({"bad": len(bad), "moved": 0})
            break
        if log and len(bad) >= log[-1]["bad"]:
            r = min(r + rings, MAX_RINGS)   # no progress: relax a wider region
        region = grow(bad, nb, r)
        for _ in range(steps):
            coords = relax(coords, region, nb, weight)
            for v in region:
                coords[v] = tuple(project(coords[v]))
        log.append({"bad": len(bad), "moved": len(region)})
    if best[0] < log[-1]["bad"]:
        # A wider region can make it worse; keep the round with the fewest.
        log.append({"bad": best[0], "moved": 0, "kept_best": True})
        coords = best[1]
    return coords, log
