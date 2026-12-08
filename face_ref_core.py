"""The face's form between Marv's landmarks, taken from a reference head (Marv lab H086).

Pure Python, no bpy (CLAUDE.md: *_core.py). Marv's landmarks and ANSUR II's arcs fix where
the head passes; between them the template's thin-plate spline left the face flat: cheeks
about 9 mm too deep, no lip volume, a wedge for a nose (comparison with ICT-FaceKit and
MakeHuman 2026-12-08, /mnt/project-files/marv-ansigt/sammenligning/). Here the reference
-- ICT-FaceKit's neutral head (MIT, data/ict_facekit, cut by tools/ict_reference.py) -- is
carried onto Marv's landmarks by a thin-plate spline, and the head's own mesh (the owner's
»egen basemesh«) is laid onto it:

  1. the reference's seven landmarks (vertex, menton, sellion, pupils, zygia) onto Marv's;
  2. Marv's lip line onto the reference's: each vertex of Marv's loop onto the point of
     the reference's loop on the same ray from the centre (chain_pairs, H087); a second
     spline takes Marv's points onto the reference's, with points on the skull, the ears
     and the neck opening held where they are, and skin it puts inside one of Marv's
     eyeballs added onto the eyeball as further pairs (EYE_SPLINE_ROUNDS). The eye holes
     stay Marv's (EYE_LOOPS_FROM_REFERENCE, H087: the reference's eyeballs are 30 mm
     across, Marv's 24, and its lid opening laid on Marv's folded the outer canthus);
  3. every skin vertex moved toward its point on the reference along its normal by a
     weight: 1 deep in the reference's face part, falling to 0 over FACE_FADE_RINGS rings
     from its border with the skull, 0 on the ears, faded over NECK_FADE_RINGS rings from
     the neck opening (Marv's neck, H072-H075) and over EYE_FADE_RINGS from the eye holes;
     relaxed, the sides set to their mirror mean, the lower face held to the arcs, and,
     where faces then pass through each other, those vertices' lay halved round by round
     (BACK_OFF_ROUNDS, H087). The mouth bag follows step 2 only.

Frame: Marv's (mm, +y up, +z forward, the subject's left at -x); the reference is mirrored
into it (its left is at +x) and its faces reversed so they still face outward.
"""
from __future__ import annotations

import json
import math
import os

REF_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "ict_facekit")
REF_NAMES = ("vertex", "menton", "sellion", "pupil_left", "pupil_right", "zygion_left", "zygion_right")
FACE_FADE_RINGS = 20     # assumed: the reference's rings (about 2-3 mm each) over which the weight rises
NECK_FADE_RINGS = 4      # assumed: Marv's rings from the neck opening over which the weight rises
BROW_FADE_MM = 15.0      # assumed: below brow_y the weight rises to 1 over this height
JAW_RAMP_MM = 30.0       # assumed: the lower face's alpha fades in over this height under the zygia
ARC_BAND_MM = 15.0       # assumed: how far from an arc's plane the back-off reaches (H089)
ALPHA_STEPS = 8          # bisection steps for the lower face's alpha
RELAX_ROUNDS = 24        # assumed: rounds of relax-and-lay on the fully laid vertices (6 left 6 pairs through each other at the male's nose base, H087)
RELAX_KEEP_RINGS = 1     # assumed: rings next to the eye holes and the lip line that are not relaxed
RELAX = 0.5              # assumed: each round moves a vertex half way to its neighbours' mean
EYE_LOOPS_FROM_REFERENCE = False   # H087: the reference's eyeballs are 30 mm across, Marv's 24 mm;
                                   # its lid opening does not sit on Marv's eyeball
EYE_FADE_RINGS = 3       # assumed: Marv's rings from the eye holes over which the weight rises
EYE_CLEAR_MM = 0.5       # = face_core.LID_GAP_MM: the skin keeps this far off the eyeball
EYE_SPLINE_ROUNDS = 4    # rounds of adding skin that the spline puts inside an eyeball
BACK_OFF_ROUNDS = 6      # rounds of halving the lay where the skin passes through itself
LIP_FROM_CONTACT = False  # H090: True puts Marv's lip line on the ring where the reference's lips
                          # meet, not on its inner border behind the rolled-in lips; the lips then
                          # close (1.07 / 0.96 mm) but fold 40 / 64 faces at the line (20 on the
                          # border), so it stays off until a later hypothesis holds
LIP_CONTACT_MAX_RINGS = 12  # assumed: rings out from the reference's lip border searched for the contact
LIP_GAP_BAND_MM = 1.2    # assumed: half-width of the midline band the lips' gap is read in
HOLD_STRIDE = 7          # every 7th held vertex goes into step 2's spline (its size is cubic)
HOLD_PICKS = 400         # at most about this many before mirroring (the one-level head takes every 7th of < 2800)
GRID_MM = 6.0
RAY_REACH_MM = 20.0      # assumed: how far along its normal a vertex looks for the reference
NORMAL_COS = 0.5         # assumed: a vertex lands only on reference triangles within 60 degrees of its normal


def load_reference(path=REF_DIR, obj="face_head.obj"):
    """{'verts', 'faces', 'face_polygons', 'landmarks'} in Marv's frame (mm, mirrored).
    obj "face_head_mouth.obj" adds ICT's mouth socket after the head (face_ict_core, H092)."""
    verts, faces = [], []
    with open(os.path.join(path, obj), encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("v "):
                x, y, z = (float(t) for t in line.split()[1:4])
                verts.append([-10.0 * x, 10.0 * y, 10.0 * z])
            elif line.startswith("f "):
                faces.append([int(t) - 1 for t in reversed(line.split()[1:])])
    with open(os.path.join(path, "landmarks.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    lm = {}
    for k, (x, y, z) in meta["landmarks"].items():
        lm[k] = [-10.0 * x, 10.0 * y, 10.0 * z]
    # mirrored: what the source calls the subject's left now lies at -x, as Marv's left does
    return {"verts": verts, "faces": faces, "face_polygons": meta["face_polygons"], "landmarks": lm}


# ---------------------------------------------------------------- mesh helpers

def _adjacency(n, faces):
    nb = [set() for _ in range(n)]
    for f in faces:
        for k in range(len(f)):
            a, b = f[k], f[(k + 1) % len(f)]
            nb[a].add(b)
            nb[b].add(a)
    return nb


def boundary_loops(faces):
    """Closed boundary loops (vertex ids in order) of a manifold polygon list."""
    count = {}
    for f in faces:
        for k in range(len(f)):
            e = (f[k], f[(k + 1) % len(f)])
            key = (min(e), max(e))
            count[key] = count.get(key, 0) + 1
    nxt = {}
    for f in faces:
        for k in range(len(f)):
            a, b = f[k], f[(k + 1) % len(f)]
            if count[(min(a, b), max(a, b))] == 1:
                nxt[a] = b
    loops, seen = [], set()
    for s in nxt:
        if s in seen:
            continue
        loop, v = [], s
        while v not in seen:
            seen.add(v)
            loop.append(v)
            v = nxt[v]
        loops.append(loop)
    return loops


def ring_distance(nb, sources, limit):
    """Graph rings from sources, capped at limit."""
    d = {v: 0 for v in sources}
    front = list(sources)
    for k in range(1, limit + 1):
        nf = []
        for v in front:
            for w in nb[v]:
                if w not in d:
                    d[w] = k
                    nf.append(w)
        front = nf
    return d


def _closest_on_triangle(p, a, b, c):
    # Ericson, Real-Time Collision Detection 5.1.5
    ab = [b[i] - a[i] for i in range(3)]
    ac = [c[i] - a[i] for i in range(3)]
    ap = [p[i] - a[i] for i in range(3)]
    dot = lambda u, v: u[0] * v[0] + u[1] * v[1] + u[2] * v[2]
    d1, d2 = dot(ab, ap), dot(ac, ap)
    if d1 <= 0 and d2 <= 0:
        return list(a)
    bp = [p[i] - b[i] for i in range(3)]
    d3, d4 = dot(ab, bp), dot(ac, bp)
    if d3 >= 0 and d4 <= d3:
        return list(b)
    vc = d1 * d4 - d3 * d2
    if vc <= 0 and d1 >= 0 and d3 <= 0:
        t = d1 / (d1 - d3)
        return [a[i] + t * ab[i] for i in range(3)]
    cp = [p[i] - c[i] for i in range(3)]
    d5, d6 = dot(ab, cp), dot(ac, cp)
    if d6 >= 0 and d5 <= d6:
        return list(c)
    vb = d5 * d2 - d1 * d6
    if vb <= 0 and d2 >= 0 and d6 <= 0:
        t = d2 / (d2 - d6)
        return [a[i] + t * ac[i] for i in range(3)]
    va = d3 * d6 - d5 * d4
    if va <= 0 and (d4 - d3) >= 0 and (d5 - d6) >= 0:
        t = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        return [b[i] + t * (c[i] - b[i]) for i in range(3)]
    den = 1.0 / (va + vb + vc)
    v, w = vb * den, vc * den
    return [a[i] + ab[i] * v + ac[i] * w for i in range(3)]


class Surface:
    """Nearest point on a polygon soup, with a uniform grid over the triangles' boxes."""

    def __init__(self, verts, faces, cell=GRID_MM):
        self.v, self.cell, self.grid, self.tris, self.n = verts, cell, {}, [], []
        for fi, f in enumerate(faces):
            nf = _poly_normal(verts, f)
            for k in range(1, len(f) - 1):
                t = (f[0], f[k], f[k + 1], fi)
                ti = len(self.tris)
                self.tris.append(t)
                self.n.append(nf)
                pts = [verts[t[0]], verts[t[1]], verts[t[2]]]
                lo = [int(math.floor(min(p[i] for p in pts) / cell)) for i in range(3)]
                hi = [int(math.floor(max(p[i] for p in pts) / cell)) for i in range(3)]
                for x in range(lo[0], hi[0] + 1):
                    for y in range(lo[1], hi[1] + 1):
                        for z in range(lo[2], hi[2] + 1):
                            self.grid.setdefault((x, y, z), []).append(ti)

    def nearest(self, p, normal=None, max_shells=12):
        """(point, polygon index, distance); searches shells of cells until the best hit
        lies inside the searched box. Given a normal, only triangles facing within
        NORMAL_COS of it count: a point inside a ridge does not land on the ridge's flank."""
        c = [int(math.floor(p[i] / self.cell)) for i in range(3)]
        best, best_d, best_f, seen = None, float("inf"), -1, set()
        for r in range(max_shells + 1):
            for x in range(c[0] - r, c[0] + r + 1):
                for y in range(c[1] - r, c[1] + r + 1):
                    for z in range(c[2] - r, c[2] + r + 1):
                        if max(abs(x - c[0]), abs(y - c[1]), abs(z - c[2])) != r:
                            continue
                        for ti in self.grid.get((x, y, z), ()):
                            if ti in seen:
                                continue
                            seen.add(ti)
                            if normal is not None and sum(normal[k] * self.n[ti][k] for k in range(3)) < NORMAL_COS:
                                continue
                            a, b, cc, fi = self.tris[ti]
                            q = _closest_on_triangle(p, self.v[a], self.v[b], self.v[cc])
                            d = math.dist(p, q)
                            if d < best_d:
                                best, best_d, best_f = q, d, fi
            if best is not None and best_d <= r * self.cell:
                break
        return best, best_f, best_d

    def along(self, p, n, reach=RAY_REACH_MM):
        """(point, polygon index, |t|): the nearest crossing of the line p + t*n with the
        surface within reach, on triangles facing within NORMAL_COS of n; None if none."""
        c = [int(math.floor(p[i] / self.cell)) for i in range(3)]
        r = int(math.ceil(reach / self.cell))
        best, best_t, best_f, seen = None, reach, -1, set()
        steps = int(math.ceil(reach / (0.5 * self.cell)))
        for s in range(-steps, steps + 1):
            q = [p[i] + n[i] * s * 0.5 * self.cell for i in range(3)]
            cq = tuple(int(math.floor(q[i] / self.cell)) for i in range(3))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        for ti in self.grid.get((cq[0] + dx, cq[1] + dy, cq[2] + dz), ()):
                            if ti in seen:
                                continue
                            seen.add(ti)
                            if sum(n[k] * self.n[ti][k] for k in range(3)) < NORMAL_COS:
                                continue
                            a, b, cc, fi = self.tris[ti]
                            t = _ray_triangle(p, n, self.v[a], self.v[b], self.v[cc])
                            if t is not None and abs(t) < best_t:
                                best_t, best_f = abs(t), fi
                                best = [p[i] + t * n[i] for i in range(3)]
        del c, r
        return (best, best_f, best_t) if best is not None else None


def _ray_triangle(o, d, a, b, c):
    """Signed t of the line o + t*d through triangle abc (Moller-Trumbore), or None."""
    e1 = [b[i] - a[i] for i in range(3)]
    e2 = [c[i] - a[i] for i in range(3)]
    h = [d[1] * e2[2] - d[2] * e2[1], d[2] * e2[0] - d[0] * e2[2], d[0] * e2[1] - d[1] * e2[0]]
    det = sum(e1[i] * h[i] for i in range(3))
    if abs(det) < 1e-12:
        return None
    inv = 1.0 / det
    s = [o[i] - a[i] for i in range(3)]
    u = inv * sum(s[i] * h[i] for i in range(3))
    if u < -1e-9 or u > 1 + 1e-9:
        return None
    q = [s[1] * e1[2] - s[2] * e1[1], s[2] * e1[0] - s[0] * e1[2], s[0] * e1[1] - s[1] * e1[0]]
    v = inv * sum(d[i] * q[i] for i in range(3))
    if v < -1e-9 or u + v > 1 + 1e-9:
        return None
    return inv * sum(e2[i] * q[i] for i in range(3))


def _seg_hits_tri(p, q, a, b, c):
    d = [q[i] - p[i] for i in range(3)]
    t = _ray_triangle(p, d, a, b, c)
    return t is not None and 1e-9 < t < 1 - 1e-9


def _tris(f):
    return [(f[0], f[k], f[k + 1]) for k in range(1, len(f) - 1)]


def overlapping_faces(verts, faces, which, cell=GRID_MM):
    """Pairs (i, j) of faces among `which` that pass through each other (an edge of one
    crosses a triangle of the other); faces sharing a vertex are left out."""
    grid = {}
    box = {}
    for fi in which:
        pts = [verts[v] for v in faces[fi]]
        lo = [int(math.floor(min(p[k] for p in pts) / cell)) for k in range(3)]
        hi = [int(math.floor(max(p[k] for p in pts) / cell)) for k in range(3)]
        box[fi] = (lo, hi)
        for x in range(lo[0], hi[0] + 1):
            for y in range(lo[1], hi[1] + 1):
                for z in range(lo[2], hi[2] + 1):
                    grid.setdefault((x, y, z), []).append(fi)
    seen, out = set(), []
    for cellv in grid.values():
        for ai in range(len(cellv)):
            for bi in range(ai + 1, len(cellv)):
                i, j = sorted((cellv[ai], cellv[bi]))
                if (i, j) in seen:
                    continue
                seen.add((i, j))
                if set(faces[i]) & set(faces[j]):
                    continue
                hit = False
                for A, B in ((faces[i], faces[j]), (faces[j], faces[i])):
                    for k in range(len(A)):
                        p, q = verts[A[k]], verts[A[(k + 1) % len(A)]]
                        for t in _tris(B):
                            if _seg_hits_tri(p, q, verts[t[0]], verts[t[1]], verts[t[2]]):
                                hit = True
                                break
                        if hit:
                            break
                    if hit:
                        break
                if hit:
                    out.append((i, j))
    return out


def _poly_normal(verts, f):
    a = [0.0, 0.0, 0.0]
    for k in range(len(f)):
        p, q = verts[f[k]], verts[f[(k + 1) % len(f)]]
        a[0] += (p[1] - q[1]) * (p[2] + q[2])
        a[1] += (p[2] - q[2]) * (p[0] + q[0])
        a[2] += (p[0] - q[0]) * (p[1] + q[1])
    n = math.sqrt(sum(x * x for x in a)) or 1.0
    return [x / n for x in a]


def vertex_normals(verts, faces):
    acc = [[0.0, 0.0, 0.0] for _ in verts]
    for f in faces:
        n = _poly_normal(verts, f)
        for v in f:
            for k in range(3):
                acc[v][k] += n[k]
    out = []
    for a in acc:
        n = math.sqrt(sum(x * x for x in a)) or 1.0
        out.append([x / n for x in a])
    return out


def symmetrize(m, mir):
    """Each mirror pair onto the mean of the one and the other's mirror image (the midline
    onto x = 0): the reference is laid through triangles split corner to corner, which a
    mirror splits the other way, so the two sides differ by a fraction of a millimetre.
    Returns the largest correction."""
    worst = 0.0
    out = [list(p) for p in m.verts]
    for i, j in mir.items():
        a, b = m.verts[i], m.verts[j]
        q = [(a[0] - b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2]
        worst = max(worst, math.dist(a, q))
        out[i] = q
    m.verts = out
    return worst


def mirror_map(verts, tol=1e-3):
    """{vertex: its mirror across x = 0} for a symmetric mesh (unmatched vertices left out)."""
    key = lambda p: (round(p[0] / tol), round(p[1] / tol), round(p[2] / tol))
    at = {key(p): i for i, p in enumerate(verts)}
    out = {}
    for i, p in enumerate(verts):
        j = at.get(key([-p[0], p[1], p[2]]))
        if j is not None:
            out[i] = j
    return out


# ---------------------------------------------------------------- loops and chains

LOOP_RAYS = 16           # assumed: points per loop, at even angles about its centre (front view)


def loop_rays(pts, k=LOOP_RAYS):
    """k points on a closed loop where rays from its centre, at angles 2*pi*j/k in the front
    (x, y) plane scaled to the loop's width and height, cross it. The angle set maps onto
    itself under x -> -x, so mirrored loops give mirrored points: no corner pick, whose ties
    on a loop's straight sides would lean one way."""
    n = len(pts)
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n
    sx = (max(p[0] for p in pts) - min(p[0] for p in pts)) / 2 or 1.0
    sy = (max(p[1] for p in pts) - min(p[1] for p in pts)) / 2 or 1.0
    q = [((p[0] - cx) / sx, (p[1] - cy) / sy) for p in pts]
    out = []
    for j in range(k):
        a = 2 * math.pi * j / k
        dx, dy = math.cos(a), math.sin(a)
        best, best_t = None, None
        for i in range(n):
            (x0, y0), (x1, y1) = q[i], q[(i + 1) % n]
            ex, ey = x1 - x0, y1 - y0
            den = dx * ey - dy * ex
            if abs(den) < 1e-12:
                continue
            t = (x0 * ey - y0 * ex) / den       # along the ray
            u = (x0 * dy - y0 * dx) / den       # along the edge
            if t > 0 and -1e-9 <= u <= 1 + 1e-9 and (best_t is None or t < best_t):
                best_t = t
                a3, b3 = pts[i], pts[(i + 1) % n]
                best = [a3[c] + u * (b3[c] - a3[c]) for c in range(3)]
        if best is None:
            raise ValueError("a ray from the loop's centre misses the loop")
        out.append(best)
    return out


def _ray_hit(pts, cx, cy, sx, sy, dx, dy):
    """The point where the ray from (cx, cy) along (dx, dy), in the loop's frame scaled by
    (sx, sy), crosses the closed loop pts (nearest crossing)."""
    n = len(pts)
    q = [((p[0] - cx) / sx, (p[1] - cy) / sy) for p in pts]
    best, best_t = None, None
    for i in range(n):
        (x0, y0), (x1, y1) = q[i], q[(i + 1) % n]
        ex, ey = x1 - x0, y1 - y0
        den = dx * ey - dy * ex
        if abs(den) < 1e-12:
            continue
        t = (x0 * ey - y0 * ex) / den
        u = (x0 * dy - y0 * dx) / den
        if t > 0 and -1e-9 <= u <= 1 + 1e-9 and (best_t is None or t < best_t):
            best_t = t
            a3, b3 = pts[i], pts[(i + 1) % n]
            best = [a3[c] + u * (b3[c] - a3[c]) for c in range(3)]
    if best is None:
        raise ValueError("a ray from the loop's centre misses the loop")
    return best


def _frame(pts):
    n = len(pts)
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n
    sx = (max(p[0] for p in pts) - min(p[0] for p in pts)) / 2 or 1.0
    sy = (max(p[1] for p in pts) - min(p[1] for p in pts)) / 2 or 1.0
    return cx, cy, sx, sy


def chain_pairs(src_pts, dst_pts, k=LOOP_RAYS):
    """Corresponding points of two closed loops: every point of src (a vertex of Marv's
    loop, so the spline carries it exactly) and the point of dst on the same ray from the
    centre, both loops scaled to their width and height (H087: with sampled rays the eye
    rim's upper and lower middles, which blink closes onto each other, landed 1.9 mm apart
    in x). The rays of a mirrored loop are mirrored, so the two sides stay alike."""
    fs_, fd = _frame(src_pts), _frame(dst_pts)
    out_s, out_d = [], []
    for p in src_pts:
        dx, dy = (p[0] - fs_[0]) / fs_[2], (p[1] - fs_[1]) / fs_[3]
        r = math.hypot(dx, dy)
        if r < 1e-12:
            continue
        out_s.append(list(p))
        out_d.append(_ray_hit(dst_pts, *fd, dx / r, dy / r))
    return out_s, out_d


def _halves(pts):
    """A closed lip loop cut at its corners (its least and greatest x) into its upper and
    lower half, each running from the corner at least x to the other: [(points, cumulative
    length normalised to 1)] upper first."""
    n = len(pts)
    i0 = min(range(n), key=lambda i: (pts[i][0], pts[i][1]))
    i1 = max(range(n), key=lambda i: (pts[i][0], -pts[i][1]))
    a = [pts[(i0 + k) % n] for k in range((i1 - i0) % n + 1)]
    b = [pts[(i0 - k) % n] for k in range((i0 - i1) % n + 1)]
    out = []
    for h in (a, b):
        c = [0.0]
        for p, q in zip(h, h[1:]):
            c.append(c[-1] + math.dist(p, q))
        out.append((h, [x / c[-1] for x in c]))
    my = lambda h: sum(p[1] for p in h[0][1:-1]) / max(1, len(h[0]) - 2)
    return sorted(out, key=my, reverse=True)


def _at(h, t):
    pts, c = h
    for k in range(1, len(c)):
        if t <= c[k] or k == len(c) - 1:
            u = (t - c[k - 1]) / ((c[k] - c[k - 1]) or 1.0)
            u = min(1.0, max(0.0, u))
            return [pts[k - 1][j] + u * (pts[k][j] - pts[k - 1][j]) for j in range(3)]
    return list(pts[-1])


def chain_pairs_by_length(src_pts, dst_pts):
    """Corresponding points of two lip loops by length from corner to corner (H090): each
    vertex of src (Marv's lip line) onto the point of dst's same half at the same fraction
    of that half's length. The reference's contact ring, seen from the front, is not star
    shaped about its centre (its upper and lower half cross where the lips meet), so
    chain_pairs' rays miss it. A mirrored loop gives mirrored fractions."""
    hs, hd = _halves(src_pts), _halves(dst_pts)
    out_s, out_d = [], []
    for (pts, c), d in zip(hs, hd):
        for p, t in zip(pts, c):
            out_s.append(list(p))
            out_d.append(_at(d, t))
    # the corners are in both halves: keep their first pair only
    seen, S, D = set(), [], []
    for p, q in zip(out_s, out_d):
        if tuple(p) in seen:
            continue
        seen.add(tuple(p))
        S.append(p)
        D.append(q)
    return S, D


def reference_loops(ref):
    """{'lip_line', 'eye_hole_left', 'eye_hole_right'}: the face part's inner borders,
    named by the landmark nearest their centre."""
    loops = boundary_loops(ref["faces"][:ref["face_polygons"]])
    v, lm = ref["verts"], ref["landmarks"]
    cen = lambda lp: [sum(v[i][k] for i in lp) / len(lp) for k in range(3)]
    outer = max(loops, key=len)
    inner = [lp for lp in loops if lp is not outer]
    mouth_at = [0.0, lm["menton"][1] + 0.38 * (lm["sellion"][1] - lm["menton"][1]), lm["sellion"][2]]
    out = {}
    for name, at in (("lip_line", mouth_at), ("eye_hole_left", lm["pupil_left"]),
                     ("eye_hole_right", lm["pupil_right"])):
        out[name] = min(inner, key=lambda lp: math.dist(cen(lp), at))
    out["outer"] = outer
    return out


def lip_contact_ring(verts, faces, border, max_rings=LIP_CONTACT_MAX_RINGS, band=LIP_GAP_BAND_MM):
    """The ring around the reference's lip border where its lips meet (H090).

    The reference's mouth border lies inside the mouth: its lips roll in, and their faces
    run from the border forward and up (or down) to where the upper and lower lip touch,
    then out over the lips' fronts (midline gap 11.4 mm at the border, about 1 mm three
    to four millimetres further out, 2026-12-08 sections in /mnt/project-files/marv-ansigt/naer/).
    Laid onto that roll, Marv's rings next to the lip line fold. Returns (k, ring, cut,
    gaps): k the ring whose gap between its top and bottom point within band of the
    border's mid x is smallest, ring its vertex ids in order (a closed loop), cut the
    indices of the faces between the border and that ring, gaps the gap per ring."""
    nb = _adjacency(len(verts), faces)
    d = ring_distance(nb, border, max_rings)
    cx = sum(verts[v][0] for v in border) / len(border)
    best, gaps = None, []
    for k in range(1, max_rings + 1):
        cut = [fi for fi, f in enumerate(faces) if all(v in d and d[v] <= k for v in f)]
        loops = [lp for lp in boundary_loops([faces[fi] for fi in cut])
                 if all(d.get(v) == k for v in lp)]
        if len(loops) != 1:
            gaps.append(None)
            continue
        ring = loops[0]
        mid = [verts[v] for v in ring if abs(verts[v][0] - cx) < band]
        if len(mid) < 2:
            gaps.append(None)
            continue
        top = max(mid, key=lambda p: p[1])
        bot = min(mid, key=lambda p: p[1])
        g = math.dist(top, bot)
        gaps.append(g)
        if best is None or g < best[3]:
            best = (k, ring, cut, g)
    if best is None:
        raise ValueError("no ring around the lip border closes")
    return best[0], best[1], best[2], gaps


def folded_faces(verts, faces, which=None):
    """Faces whose normal points more than 90 degrees from an edge neighbour's (a fold:
    H090; overlapping_faces misses it when the folded faces do not cross)."""
    nrm = [_poly_normal(verts, f) for f in faces]
    edge = {}
    for fi, f in enumerate(faces):
        for k in range(len(f)):
            a, b = f[k], f[(k + 1) % len(f)]
            edge.setdefault((min(a, b), max(a, b)), []).append(fi)
    out = set()
    for fs in edge.values():
        if len(fs) == 2 and sum(x * y for x, y in zip(nrm[fs[0]], nrm[fs[1]])) < 0.0:
            out.update(fs)
    if which is not None:
        out &= set(which)
    return sorted(out)


# ---------------------------------------------------------------- the step

def warp_reference(ref, targets, thin_plate):
    """The reference's vertices carried by a spline from its landmarks onto targets."""
    f = thin_plate([ref["landmarks"][k] for k in REF_NAMES], [targets[k] for k in REF_NAMES])
    return [f(p) for p in ref["verts"]]


def apply_reference(m, face, targets, *, thin_plate, loop_now, side_of, ref=None,
                    held_landmarks=(), brow_y=None, accept=None, arc_planes=None):
    """Steps 1-3 of the module docstring on a built head m (before the lids and the neck's
    run down). thin_plate, loop_now and side_of are face_core's (passed in: face_core
    imports this module). held_landmarks: vertex ids the step must not move (Marv's
    landmarks but the pupils, which are the eye holes' centres; the reference passes
    through the seven it was carried by, so they already lie on it); brow_y: no vertex above it is laid on
    the reference, and the weight rises over BROW_FADE_MM below it (head circumference (46)
    is measured and squared above it); accept(m) -> bool: Marv's measures on the laid
    head (build_head: the arcs (13) and (14)). When the full lay fails it, the lower face
    (under the zygia, reached JAW_RAMP_MM under them) follows the reference only by the
    largest fraction alpha that accept takes (bisection): the measures win over the
    reference. arc_planes: the arcs' section planes, each three points (H089); given, the
    back-off reaches only the skin within ARC_BAND_MM of a plane, in front of the tragia
    and under the zygia, and the cheeks and the chin between the planes keep the
    reference. Returns the report."""
    ref = ref or load_reference()
    R = warp_reference(ref, targets, thin_plate)
    rl = reference_loops(ref)
    surf_faces = ref["faces"]
    contact = None
    if LIP_FROM_CONTACT:
        k, ring, cut, gaps = lip_contact_ring(R, ref["faces"][:ref["face_polygons"]], rl["lip_line"])
        contact = {"ring": k, "gap_mm": gaps[k - 1], "gaps_mm": gaps, "cut_faces": len(cut)}
        rl["lip_line"] = ring
        cut = set(cut)
        surf_faces = [f for fi, f in enumerate(ref["faces"]) if fi not in cut]
    # step 2: Marv's loops onto the reference's
    src, dst = [], []
    loop_ids = set()
    # Marv's eyeballs (marv.face/1 'joints'): the reference's lids belong to its own
    # eyeballs; carried onto Marv's, the reference's eye rim lies 1-3 mm inside them
    # (15 vertices a side on the female, H087), and the lids step then pushes that skin
    # out along the radius and folds the outer canthus. So the rim's targets go onto the
    # eyeball, as the lids step would put them, before the spline takes the skin along.
    joints = {j["name"]: j for j in face.get("joints", [])}
    eye_of = {"eye_hole_left": "LeftEye", "eye_hole_right": "RightEye"}
    ball_of = {h: (joints[n]["center"], math.dist(joints[n]["center"], joints[n]["tail"]) + EYE_CLEAR_MM)
               for h, n in eye_of.items() if n in joints}
    balls = list(ball_of.values())
    for name in ("lip_line",) + (("eye_hole_left", "eye_hole_right") if EYE_LOOPS_FROM_REFERENCE else ()):
        loop_ids.update(loop_now(m, m.tags[name]))
        mine = [m.verts[v] for v in loop_now(m, m.tags[name])]
        theirs = [R[v] for v in rl[name]]
        a, b = (chain_pairs_by_length(mine, theirs) if name == "lip_line" and contact is not None
                else chain_pairs(mine, theirs))
        if name in ball_of:
            c, r = ball_of[name]
            b = [[c[k] + (q[k] - c[k]) * r / math.dist(q, c) for k in range(3)] for q in b]
        src += a
        dst += b
    lip = loop_now(m, m.tags["lip_line"])
    bag = side_of(m, loop_now(m, m.tags["mouth_bag"]), lip) - set(lip)
    nb = _adjacency(len(m.verts), m.faces)
    ears = set(m.tags.get("ear_left_cc", [])) | set(m.tags.get("ear_right_cc", []))
    neck_loop = loop_now(m, m.tags["neck_opening"]) if "neck_opening" in m.tags else []
    neck_d = ring_distance(nb, neck_loop, NECK_FADE_RINGS) if neck_loop else {}
    eye_loops = [v for h in ("eye_hole_left", "eye_hole_right") for v in loop_now(m, m.tags[h])]
    eye_d = {} if EYE_LOOPS_FROM_REFERENCE else ring_distance(nb, eye_loops, EYE_FADE_RINGS)
    S = Surface(R, surf_faces)
    # reference weights: 0 on the skull part, rising over FACE_FADE_RINGS from the outer border
    rnb = _adjacency(len(R), ref["faces"][:ref["face_polygons"]])
    rd = ring_distance(rnb, rl["outer"], FACE_FADE_RINGS)
    face_verts = {v for f in ref["faces"][:ref["face_polygons"]] for v in f}
    rw = [0.0] * len(R)
    for v in face_verts:
        rw[v] = min(1.0, rd.get(v, FACE_FADE_RINGS) / FACE_FADE_RINGS)

    def weight_at(p, normal=None):
        hit = S.along(p, normal) if normal is not None else None
        q, fi, d = hit if hit is not None else S.nearest(p, normal)
        if q is None:
            return p, 0.0, 0.0
        poly = surf_faces[fi]
        w = sum(rw[v] for v in poly) / len(poly)
        return q, w, d

    held = []
    for i, p in enumerate(m.verts):
        if i in bag:
            continue
        if i in ears or i in neck_d or (brow_y is not None and p[1] >= brow_y):
            held.append(i)
            continue
        _, w, _ = weight_at(p)
        if w == 0.0:
            held.append(i)
    # a symmetric subset, so the spline does not lean to one side
    mir = mirror_map(m.verts)
    pick = set()
    # the spline's size is cubic: on a finer mesh (H088) the stride grows so that about
    # HOLD_PICKS vertices are taken, as on the one-level head
    stride = max(HOLD_STRIDE, math.ceil(len(held) / HOLD_PICKS))
    report_held_all = len(held)
    for i in held[::stride]:
        pick.add(i)
        if i in mir:
            pick.add(mir[i])
    for i in held_landmarks:
        pick.add(i)
        if i in mir:
            pick.add(mir[i])
    held = sorted(pick - loop_ids)   # a loop vertex is already a source of the spline
    fixed = set(held_landmarks)
    before = [list(p) for p in m.verts]
    # skin the spline puts inside an eyeball goes onto it as a further pair, and the
    # spline is solved again, so the lid region comes out on the eyeball in one smooth
    # move instead of being pushed out radially by the lids step (H087)
    extra_s, extra_d, eye_rounds = [], [], []
    for _ in range(EYE_SPLINE_ROUNDS):
        f2 = thin_plate(src + extra_s + [before[i] for i in held],
                        dst + extra_d + [list(before[i]) for i in held])
        moved_to = [f2(p) for p in before]
        taken = {tuple(p) for p in extra_s}
        add = []
        for i, q in enumerate(moved_to):
            if i in bag or i in loop_ids or tuple(before[i]) in taken:
                continue
            for c, r in balls:
                d = math.dist(q, c)
                if 0.0 < d < r:
                    add.append((i, [c[k] + (q[k] - c[k]) * r / d for k in range(3)]))
                    break
        eye_rounds.append(len(add))
        if not add:
            break
        held_set = set(held)
        for i, t in add:
            if i in held_set:
                held.remove(i)
                held_set.discard(i)
            extra_s.append(list(before[i]))
            extra_d.append(t)
    m.verts = moved_to
    step2 = max(math.dist(a, b) for a, b in zip(before, m.verts))
    # step 3: lay the skin on the reference
    nrm = vertex_normals(m.verts, m.faces)
    laid = {}
    for i, p in enumerate(m.verts):
        if i in bag or i in ears or i in fixed:
            continue
        q, w, d = weight_at(p, nrm[i])
        if brow_y is not None:
            w *= min(1.0, max(0.0, (brow_y - p[1]) / BROW_FADE_MM))
        if i in neck_d:
            w *= neck_d[i] / NECK_FADE_RINGS
        if i in eye_d:
            w *= eye_d[i] / EYE_FADE_RINGS
        if w > 0.0:
            laid[i] = (q, w, d)
    base = [list(p) for p in m.verts]
    # relax the laid targets along the surface: the template's nose wedge, laid ray by ray,
    # folds under the reference's nose tip (8 / 10 faces turned against the reference, H086
    # development); a few rounds of neighbour averaging, each put back on the reference,
    # untangle it. Loops and held vertices stay.
    pinned = set(loop_now(m, m.tags["lip_line"])) | set(loop_now(m, m.tags["eye_hole_left"])) \
        | set(loop_now(m, m.tags["eye_hole_right"])) | fixed
    T = [list(p) for p in base]
    for i, (q, w, d) in laid.items():
        T[i] = list(q)
    loops = set(loop_now(m, m.tags["lip_line"])) | set(loop_now(m, m.tags["eye_hole_left"])) \
        | set(loop_now(m, m.tags["eye_hole_right"]))
    near_loops = ring_distance(nb, loops, RELAX_KEEP_RINGS)
    # next to a hole the nearest reference point is often the hole's own border, where
    # relaxed vertices would pile up: those rings keep their first lay
    free = [i for i, (q, w, d) in laid.items() if w >= 1.0 and i not in pinned and i not in near_loops]
    for _ in range(RELAX_ROUNDS):
        avg = {i: [sum(T[j][k] for j in nb[i]) / len(nb[i]) for k in range(3)] for i in free}
        tn = vertex_normals(T, m.faces)
        for i in free:
            p = [T[i][k] + RELAX * (avg[i][k] - T[i][k]) for k in range(3)]
            q, fi, d = S.nearest(p, tn[i])
            T[i] = q if q is not None else p
    for i in free:
        q, w, d = laid[i]
        laid[i] = (T[i], w, math.dist(base[i], T[i]))
    yz = (targets["zygion_left"][1] + targets["zygion_right"][1]) / 2

    sym_first = []
    damp = {}

    planes = []
    for a, b, c in (arc_planes or ()):
        u = [b[k] - a[k] for k in range(3)]
        v = [c[k] - a[k] for k in range(3)]
        nrm_ = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
        ln = math.sqrt(sum(x * x for x in nrm_))
        planes.append((a, [x / ln for x in nrm_]))
    zt = (targets["tragion_left"][2] + targets["tragion_right"][2]) / 2

    def back_off_share(p):
        below = min(1.0, max(0.0, (yz - p[1]) / JAW_RAMP_MM))
        if not planes:
            return below
        if p[2] <= zt:
            return 0.0
        near = max(max(0.0, 1.0 - abs(sum((p[k] - a[k]) * n[k] for k in range(3))) / ARC_BAND_MM)
                   for a, n in planes)
        return below * near

    def lay(alpha):
        new = [list(p) for p in base]
        for i, (q, w, d) in laid.items():
            p = base[i]
            lf = back_off_share(p)
            wa = w * (1.0 - (1.0 - alpha) * lf) * damp.get(i, 1.0)
            new[i] = [p[k] + wa * (q[k] - p[k]) for k in range(3)]
        m.verts = new
        c = symmetrize(m, mir)
        if not sym_first:
            sym_first.append(c)

    alpha, tried = 1.0, []
    lay(alpha)
    if accept is not None and not accept(m):
        lo, hi = 0.0, 1.0
        lay(lo)
        ok_lo = accept(m)
        tried.append((0.0, ok_lo))
        if ok_lo:
            for _ in range(ALPHA_STEPS):
                mid = (lo + hi) / 2
                lay(mid)
                ok = accept(m)
                tried.append((mid, ok))
                if ok:
                    lo = mid
                else:
                    hi = mid
        alpha = lo
        lay(alpha)
    # where the laid skin passes through itself (the reference's lid crease and nose base
    # overhang the coarser mesh, H087), those faces and their neighbours follow the
    # reference by half as much, round by round
    laid_faces = [fi for fi, f in enumerate(m.faces) if any(v in laid for v in f) and not any(v in bag for v in f)]
    back_off = []
    for _ in range(BACK_OFF_ROUNDS):
        pairs = overlapping_faces(m.verts, m.faces, laid_faces)
        back_off.append(len(pairs))
        if not pairs:
            break
        hit = {v for i, j in pairs for v in m.faces[i] + m.faces[j]}
        hit |= {w for v in hit for w in nb[v]}
        for v in hit:
            if v in laid:
                damp[v] = damp.get(v, 1.0) * 0.5
        lay(alpha)
    else:
        back_off.append(len(overlapping_faces(m.verts, m.faces, laid_faces)))
    moved = [w * d for (q, w, d) in laid.values()]
    asym = sym_first[0] if sym_first else 0.0
    return {"reference": "ICT-FaceKit generic_neutral_mesh (MIT), data/ict_facekit",
            "pairs": len(src), "held": len(held), "held_candidates": report_held_all, "loop_spline_max_move_mm": step2,
            "laid_vertices": len(moved), "laid_max_move_mm": max(moved) if moved else 0.0,
            "laid_mean_move_mm": sum(moved) / len(moved) if moved else 0.0,
            "mouth_bag_vertices": len(bag), "lower_face_alpha": alpha,
            "overlap_back_off": back_off, "damped_vertices": len(damp),
            "eyeball_spline_pairs": eye_rounds, "symmetry_correction_mm": asym,
            "alpha_tried": tried, "lip_contact": contact}
