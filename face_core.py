"""A quad head with edge loops around the eyes and the mouth, fitted to Marv's face landmarks.

Pure Python, no bpy (CLAUDE.md: *_core.py). The owner chose a face that moves and an own
base mesh (Marv lab H070/H071); Marv writes where the head must pass (`marv.face/1`), and
this module builds the mesh.

The method follows the head-modelling order of "3D Modeling a Human Head" (Second Picture,
2007): quads only, concentric loops around the mouth and the eyes, a nose pulled out of the
face, ears as a separate simple form, smoothed by subdivision. Here every step is an
operation on a quad mesh instead of a hand in a viewport:

  1. a cube-sphere (all quads, eight 3-valent poles) mapped onto Marv's head ellipsoid;
  2. the mouth, the eyes, the nose and the ears are patches of the front and side faces,
     each inset into concentric rings (the loops); the eye and mouth centres are removed,
     the mouth's border is pulled in and closed as a mouth bag; the neck is an opening;
  3. one Catmull-Clark subdivision (the tutorial's Meshsmooth);
  4. a thin-plate-spline deformation takes the template's landmarks onto Marv's;
  5. above the brow the head is widened until its girth is head circumference (46).

Frame: Marv's (+x right, +y up, +z forward, mm). Faces are counter-clockwise seen from
outside.
"""
from __future__ import annotations

import math

# The grid of each cube face, and where the features sit on the front face's grid
# (column i, row j, counted from -x and -y). Session choices, not measures: they decide
# the topology, and the fit moves the result onto Marv's landmarks.
N = 12
EYE_ROW = 6
EYE_COLS_RIGHT = (8, 9)
MOUTH_ROW = 3
MOUTH_COLS = (4, 5, 6, 7)
NOSE_ROWS = (4, 5)
NOSE_COLS = (5, 6)
EAR_ROWS = (4, 5, 6, 7)      # on the side faces, around the tragion's height
EAR_COLS = (6, 7)            # behind the side face's centre line, where the tragion sits
NECK_HALF = 4                # the neck opening: the bottom face's central 2*NECK_HALF cells

EYE_INSETS = (0.18, 0.22, 0.25)    # three loops around each eye
MOUTH_INSETS = (0.12, 0.18, 0.22)  # three loops around the mouth
NOSE_INSET = 0.25
MOUTH_BAG_DEPTH_MM = 25.0          # assumed: the mouth bag's depth behind the lips
NOSE_PROTRUSION_MM = 18.0          # assumed: no ANSUR II dimension for the nose
EAR_INSET = 0.15


class Mesh:
    """Vertices (lists of three floats) and faces (lists of vertex indices, CCW outward)."""

    def __init__(self, verts=None, faces=None):
        self.verts = verts or []
        self.faces = faces or []
        self.tags = {}  # name -> vertex index or list of indices

    def add_vert(self, p):
        self.verts.append([float(p[0]), float(p[1]), float(p[2])])
        return len(self.verts) - 1

    def edges(self):
        """{(a, b) sorted: [face ids]}."""
        e = {}
        for fi, f in enumerate(self.faces):
            for k in range(len(f)):
                a, b = f[k], f[(k + 1) % len(f)]
                e.setdefault((min(a, b), max(a, b)), []).append(fi)
        return e

    def compact(self):
        """Drop vertices no face uses; remap faces and tags."""
        used = sorted({v for f in self.faces for v in f})
        remap = {o: n for n, o in enumerate(used)}
        self.verts = [self.verts[o] for o in used]
        self.faces = [[remap[v] for v in f] for f in self.faces]
        tags = {}
        for k, v in self.tags.items():
            if isinstance(v, list):
                tags[k] = [remap[x] for x in v if x in remap]
            elif v in remap:
                tags[k] = remap[v]
        self.tags = tags
        return remap


# ---------------------------------------------------------------- the cube-sphere

def cube_sphere(n=N):
    """A cube of n x n quads per face, its vertices pushed onto the unit sphere.

    Returns (mesh, grid) where grid[face][(i, j)] is the face id of cell (i, j) on that cube
    face. Cube faces: '+x', '-x', '+y', '-y', '+z' (front), '-z'. On every face i runs with
    the face's right axis and j with its up axis as seen from outside.
    """
    # (normal, right, up) per cube face, as seen from outside
    axes = {
        "+z": ((0, 0, 1), (1, 0, 0), (0, 1, 0)),
        "-z": ((0, 0, -1), (-1, 0, 0), (0, 1, 0)),
        "+x": ((1, 0, 0), (0, 0, -1), (0, 1, 0)),
        "-x": ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
        "+y": ((0, 1, 0), (1, 0, 0), (0, 0, -1)),
        "-y": ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
    }
    m = Mesh()
    index = {}
    grid = {}

    def vid(key):
        if key not in index:
            x, y, z = (k * 2.0 / n - 1.0 for k in key)
            r = math.sqrt(x * x + y * y + z * z)
            index[key] = m.add_vert((x / r, y / r, z / r))
        return index[key]

    for name, (nrm, rt, up) in axes.items():
        grid[name] = {}
        for j in range(n):
            for i in range(n):
                corners = []
                for di, dj in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    # lattice coordinates 0..n on the cube
                    p = [nrm[a] * n / 2.0 + rt[a] * (i + di - n / 2.0) + up[a] * (j + dj - n / 2.0)
                         + n / 2.0 for a in range(3)]
                    corners.append(vid(tuple(int(round(c)) for c in p)))
                grid[name][(i, j)] = len(m.faces)
                m.faces.append(corners)
    m.tags["cube_index"] = index
    return m, grid


def lattice_vertex(m, face, i, j, n=N):
    """The vertex at grid corner (i, j) of a cube face (0..n each)."""
    axes = {
        "+z": ((0, 0, 1), (1, 0, 0), (0, 1, 0)),
        "-z": ((0, 0, -1), (-1, 0, 0), (0, 1, 0)),
        "+x": ((1, 0, 0), (0, 0, -1), (0, 1, 0)),
        "-x": ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
        "+y": ((0, 1, 0), (1, 0, 0), (0, 0, -1)),
        "-y": ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
    }
    nrm, rt, up = axes[face]
    p = tuple(int(round(nrm[a] * n / 2.0 + rt[a] * (i - n / 2.0) + up[a] * (j - n / 2.0) + n / 2.0))
              for a in range(3))
    return m.tags["cube_index"][p]


# ---------------------------------------------------------------- operations

def boundary_loop(m, face_ids):
    """The region's border as one ordered loop of vertices (region faces' orientation)."""
    region = set(face_ids)
    count = {}
    directed = {}
    for fi in region:
        f = m.faces[fi]
        for k in range(len(f)):
            a, b = f[k], f[(k + 1) % len(f)]
            key = (min(a, b), max(a, b))
            count[key] = count.get(key, 0) + 1
            directed[key] = (a, b)
    nxt = {}
    for key, c in count.items():
        if c == 1:
            a, b = directed[key]
            if a in nxt:
                raise ValueError("region border is not a simple loop")
            nxt[a] = b
    if not nxt:
        return []
    start = min(nxt)
    loop = [start]
    while True:
        v = nxt[loop[-1]]
        if v == start:
            break
        loop.append(v)
        if len(loop) > len(nxt):
            raise ValueError("region border is not a single loop")
    if len(loop) != len(nxt):
        raise ValueError("region border is more than one loop")
    return loop


def inset_region(m, face_ids, t):
    """Inset a region: its vertices are copied and pulled toward the region's centroid by t,
    and a ring of quads joins the old border to the new. Returns (ring face ids, new loop)."""
    region = list(face_ids)
    old_loop = boundary_loop(m, region)
    vs = sorted({v for fi in region for v in m.faces[fi]})
    c = [sum(m.verts[v][a] for v in vs) / len(vs) for a in range(3)]
    copy = {}
    for v in vs:
        p = m.verts[v]
        copy[v] = m.add_vert([p[a] + t * (c[a] - p[a]) for a in range(3)])
    for fi in region:
        m.faces[fi] = [copy[v] for v in m.faces[fi]]
    ring = []
    for k in range(len(old_loop)):
        a, b = old_loop[k], old_loop[(k + 1) % len(old_loop)]
        ring.append(len(m.faces))
        m.faces.append([a, b, copy[b], copy[a]])
    return ring, [copy[v] for v in old_loop]


def delete_faces(m, face_ids):
    drop = set(face_ids)
    keep = [f for i, f in enumerate(m.faces) if i not in drop]
    m.faces = keep


def extrude_loop(m, loop, offset_fn):
    """Extrude a border loop (in the order whose faces lie to its left): new vertices at
    offset_fn(old position), quads between. Returns the new loop."""
    new = [m.add_vert(offset_fn(m.verts[v])) for v in loop]
    for k in range(len(loop)):
        a, b = loop[k], loop[(k + 1) % len(loop)]
        na, nb = new[k], new[(k + 1) % len(loop)]
        m.faces.append([b, a, na, nb])
    return new


def ladder_cap(m, loop):
    """Close an even loop with quads, pairing its two halves (a slit-shaped cap)."""
    n = len(loop)
    if n % 2 or n < 4:
        raise ValueError("ladder_cap needs an even loop of 4 or more")
    for i in range(n // 2 - 1):
        a, b = loop[i], loop[i + 1]
        c, d = loop[n - 2 - i], loop[n - 1 - i]
        m.faces.append([d, c, b, a])


def catmull_clark(m):
    """One Catmull-Clark subdivision with the boundary rule (borders stay crease curves).
    Tags that name a vertex keep naming it; the new face and edge points are appended."""
    V = m.verts
    edges = m.edges()
    face_pt = []
    for f in m.faces:
        face_pt.append([sum(V[v][a] for v in f) / len(f) for a in range(3)])
    vert_faces = [[] for _ in V]
    vert_edges = [[] for _ in V]
    for fi, f in enumerate(m.faces):
        for v in f:
            vert_faces[v].append(fi)
    for (a, b), fs in edges.items():
        vert_edges[a].append((a, b))
        vert_edges[b].append((a, b))
    edge_pt = {}
    for (a, b), fs in edges.items():
        if len(fs) == 2:
            edge_pt[(a, b)] = [(V[a][k] + V[b][k] + face_pt[fs[0]][k] + face_pt[fs[1]][k]) / 4.0
                               for k in range(3)]
        else:
            edge_pt[(a, b)] = [(V[a][k] + V[b][k]) / 2.0 for k in range(3)]
    new_v = []
    for v in range(len(V)):
        es = vert_edges[v]
        if not es:
            new_v.append(list(V[v]))
            continue
        border = [e for e in es if len(edges[e]) == 1]
        if border:
            if len(border) != 2:
                new_v.append(list(V[v]))
                continue
            o = [e[0] if e[1] == v else e[1] for e in border]
            new_v.append([(6 * V[v][k] + V[o[0]][k] + V[o[1]][k]) / 8.0 for k in range(3)])
            continue
        n = len(vert_faces[v])
        F = [sum(face_pt[fi][k] for fi in vert_faces[v]) / n for k in range(3)]
        R = [sum((V[e[0]][k] + V[e[1]][k]) / 2.0 for e in es) / len(es) for k in range(3)]
        new_v.append([(F[k] + 2 * R[k] + (n - 3) * V[v][k]) / n for k in range(3)])
    out = Mesh([list(p) for p in new_v])
    out.tags = dict(m.tags)
    eid = {}
    for e, p in edge_pt.items():
        eid[e] = out.add_vert(p)
    fid = [out.add_vert(p) for p in face_pt]
    for fi, f in enumerate(m.faces):
        k = len(f)
        for i in range(k):
            a, b, c = f[i - 1], f[i], f[(i + 1) % k]
            out.faces.append([b, eid[(min(b, c), max(b, c))], fid[fi], eid[(min(a, b), max(a, b))]])
    # every level's edge points, cage level first; 'edge_point' stays the first level's
    # (the cage's edges, which 'lme:' landmarks and the loops' ids name, H088)
    out.tags["edge_point_levels"] = list(m.tags.get("edge_point_levels", [])) + [eid]
    out.tags["edge_point"] = out.tags["edge_point_levels"][0]
    return out


# ---------------------------------------------------------------- measures

def border_loops(m):
    """Every border as an ordered loop of vertices."""
    nxt = {}
    for (a, b), fs in m.edges().items():
        if len(fs) == 1:
            f = m.faces[fs[0]]
            k = f.index(a)
            if f[(k + 1) % len(f)] == b:
                nxt[b] = a  # border runs opposite to the face
            else:
                nxt[a] = b
    loops, seen = [], set()
    for s in sorted(nxt):
        if s in seen:
            continue
        loop = [s]
        seen.add(s)
        while nxt[loop[-1]] != s:
            loop.append(nxt[loop[-1]])
            seen.add(loop[-1])
        loops.append(loop)
    return loops


def topology(m):
    """Counts the predictions read: quads, non-manifold edges, borders, Euler, poles."""
    e = m.edges()
    V = len({v for f in m.faces for v in f})
    E, F = len(e), len(m.faces)
    valence = {}
    for a, b in e:
        valence[a] = valence.get(a, 0) + 1
        valence[b] = valence.get(b, 0) + 1
    border_v = {v for (a, b), fs in e.items() if len(fs) == 1 for v in (a, b)}
    poles = sum(1 for v, k in valence.items() if v not in border_v and k != 4)
    return {
        "verts": V, "edges": E, "faces": F,
        "non_quads": sum(1 for f in m.faces if len(f) != 4),
        "non_manifold_edges": sum(1 for fs in e.values() if len(fs) > 2),
        "borders": len(border_loops(m)),
        "euler": V - E + F,
        "poles": poles,
    }


def rings_around(m, hole_loop, max_rings=8, inside=()):
    """How many concentric closed edge loops of 4-valent vertices surround a loop:
    walk outward one face-ring at a time; a ring counts while it is a closed loop whose every
    vertex has valence 4 and whose length equals the loop it surrounds. `inside` holds the
    vertices on the loop's inner side (the mouth bag), which the walk must not enter."""
    e = m.edges()
    adj = {}
    for a, b in e:
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)
    current = list(hole_loop)
    seen = set(current) | set(inside)
    rings = 0
    for _ in range(max_rings):
        nxt = []
        for v in current:
            out = [w for w in adj[v] if w not in seen and w not in current]
            if len(out) != 1:
                return rings
            nxt.append(out[0])
        # the new ring must itself be a closed edge loop
        for k in range(len(nxt)):
            a, b = nxt[k], nxt[(k + 1) % len(nxt)]
            if b not in adj[a]:
                return rings
        if any(len(adj[v]) != 4 for v in nxt):
            return rings + 1
        rings += 1
        seen.update(nxt)
        current = nxt
    return rings


def plane_section_length(m, p0, p1, p2, keep):
    """Length of the mesh's section by the plane through p0, p1, p2, summed over the
    triangle-split faces' segments whose midpoint keep(mid) accepts."""
    u = [p1[k] - p0[k] for k in range(3)]
    w = [p2[k] - p0[k] for k in range(3)]
    n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]]
    d = [sum(n[k] * (q[k] - p0[k]) for k in range(3)) for q in m.verts]
    total = 0.0
    for f in m.faces:
        pts = []
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]
            if (d[a] < 0) != (d[b] < 0):
                t = d[a] / (d[a] - d[b])
                pts.append([m.verts[a][k] + t * (m.verts[b][k] - m.verts[a][k]) for k in range(3)])
        if len(pts) == 2:
            mid = [(pts[0][k] + pts[1][k]) / 2 for k in range(3)]
            if keep(mid):
                total += math.dist(pts[0], pts[1])
    return total


def horizontal_girth(m, y):
    """The length of the mesh's section by the plane at height y (outer contour only: the
    largest closed polyline is approximated by the total, the head having one there)."""
    return plane_section_length(m, [0, y, 0], [1, y, 0], [0, y, 1], lambda mid: True)


# ---------------------------------------------------------------- the fit

def _solve(A, b):
    n = len(A)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        if abs(M[c][c]) < 1e-12:
            raise ValueError("singular landmark system")
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]
                for k in range(c, n + 1):
                    M[r][k] -= f * M[c][k]
    return [M[i][n] / M[i][i] for i in range(n)]


def thin_plate(src, dst):
    """A 3D thin-plate spline (kernel |r|) taking src points onto dst exactly."""
    n = len(src)
    size = n + 4
    A = [[0.0] * size for _ in range(size)]
    for i in range(n):
        for j in range(n):
            A[i][j] = math.dist(src[i], src[j])
        A[i][n:n + 4] = [1.0, src[i][0], src[i][1], src[i][2]]
        for k in range(4):
            A[n + k][i] = A[i][n + k]
    coef = []
    for axis in range(3):
        b = [dst[i][axis] for i in range(n)] + [0.0] * 4
        coef.append(_solve(A, b))

    def f(p):
        out = []
        for axis in range(3):
            c = coef[axis]
            v = c[n] + c[n + 1] * p[0] + c[n + 2] * p[1] + c[n + 3] * p[2]
            for i in range(n):
                v += c[i] * math.dist(p, src[i])
            out.append(v)
        return out
    return f


# ---------------------------------------------------------------- the head

def _centroid(m, vs):
    return [sum(m.verts[v][k] for v in vs) / len(vs) for k in range(3)]


def _orient_ladder(m, loop):
    """Rotate an even loop so that ladder_cap's rungs (loop[i] to loop[n-1-i]) are short:
    a mouth slit is closed across its height, not along its width."""
    n = len(loop)
    best, best_len = None, None
    for s in range(n):
        r = loop[s:] + loop[:s]
        length = sum(math.dist(m.verts[r[i]], m.verts[r[n - 1 - i]]) for i in range(n // 2))
        if best_len is None or length < best_len:
            best, best_len = r, length
    return best


def cranium_scale(cranium, y):
    """Marv's cranium's horizontal section at height y as a fraction of its widest
    (marv.face/1 'cranium', lab H076: two half-ellipsoids sharing their widest section)."""
    t = (y - cranium["girth_y"]) / (cranium["up"] if y >= cranium["girth_y"] else cranium["down"])
    return math.sqrt(1.0 - t * t) if t * t < 1.0 else 0.0


def build_cage(face):
    """The template head before subdivision and fit.

    Returns the mesh, whose tags carry each template landmark as vertex ids ('lm:<name>',
    the landmark is their centroid) or as an edge ('lme:<name>', the landmark is the
    edge's Catmull-Clark edge point), plus 'eye_hole_*', 'lip_line', 'mouth_bag', 'ear_*'.

    Every inset and extrusion runs before the one delete at the end: an inset only rewrites
    a region's faces in place and appends new ones, so the region's face ids stay valid.
    """
    c = face["head_ellipsoid"]["centre"]
    r = face["head_ellipsoid"]["semi_axes"]
    m, grid = cube_sphere(N)
    cr = face.get("cranium")
    for p in m.verts:
        if cr is None:
            for k in range(3):
                p[k] = c[k] + r[k] * p[k]
            continue
        # Marv's cranium (lab H076): the vertex keeps the ellipsoid's height and its angle
        # about the head's axis, and is moved horizontally onto the cranium there
        rho = math.hypot(p[0], p[2])
        y = c[1] + r[1] * p[1]
        k = cranium_scale(cr, y)
        u, w = (p[0] / rho, p[2] / rho) if rho > 0.0 else (0.0, 0.0)
        p[0], p[1], p[2] = cr["semi_x"] * k * u, y, cr["semi_z"] * k * w

    front = grid["+z"]
    eye_r = [front[(i, EYE_ROW)] for i in EYE_COLS_RIGHT]
    eye_l = [front[(N - 1 - i, EYE_ROW)] for i in EYE_COLS_RIGHT]
    mouth = [front[(i, MOUTH_ROW)] for i in MOUTH_COLS]
    nose = [front[(i, j)] for i in NOSE_COLS for j in NOSE_ROWS]
    # +x: right axis is -z, so a column index counts backward; -x mirrors it
    ear_r = [grid["+x"][(i, j)] for i in EAR_COLS for j in EAR_ROWS]
    ear_l = [grid["-x"][(N - 1 - i, j)] for i in EAR_COLS for j in EAR_ROWS]
    neck = [grid["-y"][(i, j)] for i in range(N // 2 - NECK_HALF, N // 2 + NECK_HALF)
            for j in range(N // 2 - NECK_HALF, N // 2 + NECK_HALF)]

    h = N // 2
    lv = lambda f, i, j: lattice_vertex(m, f, i, j)
    m.tags.update({
        "lm:vertex": [lv("+y", h, h)],
        "lm:back": [lv("-z", h, h)],
        "lm:tragion_right": [lv("+x", h, h)],
        "lm:tragion_left": [lv("-x", h, h)],
        "lm:zygion_right": [lv("+z", N, h)],
        "lm:zygion_left": [lv("+z", 0, h)],
        "lm:menton": [lv("-y", h, N)],
        "lme:sellion": [lv("+z", h, EYE_ROW), lv("+z", h, EYE_ROW + 1)],
    })
    # anchors: lattice corners away from every feature, where the head is Marv's ellipsoid;
    # the fit holds them there and so undoes Catmull-Clark's shrinkage of the skull
    anchors, low = set(), set()
    for i in range(0, N + 1, 3):
        for j in range(0, N + 1, 3):
            anchors.add(lv("+y", i, j))
            anchors.add(lv("-z", i, j))
            if j < h:
                low.add(lv("-z", i, j))
            if i >= EAR_COLS[-1] + 2 or j >= EAR_ROWS[-1] + 3:
                anchors.add(lv("+x", i, j))
                anchors.add(lv("-x", N - i, j))
                if j < h:
                    low.update((lv("+x", i, j), lv("-x", N - i, j)))
            if j <= N // 2 - NECK_HALF - 1:
                anchors.add(lv("-y", i, j))
                low.add(lv("-y", i, j))
    landmark_vs = {v for k, vs in m.tags.items() if k.startswith(("lm:", "lme:")) for v in vs}
    m.tags["anchor"] = sorted(anchors - landmark_vs)
    # under the tragion's height the skull becomes the jaw's underside and the nape once
    # the opening is put on the neck (H072): those anchors are dropped then
    m.tags["anchor_low"] = sorted(low - landmark_vs)
    top, bot = EAR_ROWS[-1] + 1, EAR_ROWS[0]
    i0, i1 = EAR_COLS[0], EAR_COLS[-1] + 1
    m.tags["lm:ear_top_right"] = [lv("+x", i, top) for i in range(i0, i1 + 1)]
    m.tags["lm:ear_bottom_right"] = [lv("+x", i, bot) for i in range(i0, i1 + 1)]
    m.tags["lm:ear_top_left"] = [lv("-x", N - i, top) for i in range(i0, i1 + 1)]
    m.tags["lm:ear_bottom_left"] = [lv("-x", N - i, bot) for i in range(i0, i1 + 1)]

    # nose: one inset, the inner patch pushed forward
    inset_region(m, nose, NOSE_INSET)
    nose_vs = sorted({v for fi in nose for v in m.faces[fi]})
    for v in nose_vs:
        m.verts[v][2] += NOSE_PROTRUSION_MM
    m.tags["nose"] = nose_vs

    # eyes: three loops each; the centres go in the final delete
    for side, cells in (("right", eye_r), ("left", eye_l)):
        for t in EYE_INSETS:
            inset_region(m, cells, t)
        m.tags["eye_hole_" + side] = boundary_loop(m, cells)
        m.tags["lm:pupil_" + side] = list(m.tags["eye_hole_" + side])

    # mouth: three loops; the lip line is extruded back into a closed bag
    for t in MOUTH_INSETS:
        inset_region(m, mouth, t)
    lip = boundary_loop(m, mouth)
    mouth_c = _centroid(m, lip)
    # after the delete the surrounding faces lie to the left of the reversed loop
    bag = extrude_loop(m, list(reversed(lip)),
                       lambda p: [p[0] + 0.5 * (mouth_c[0] - p[0]), p[1] + 0.5 * (mouth_c[1] - p[1]),
                                  p[2] - MOUTH_BAG_DEPTH_MM])
    ladder_cap(m, _orient_ladder(m, bag))
    m.tags["lip_line"] = lip
    m.tags["mouth_bag"] = bag

    # ears: one inset; place_ears swings the patch out about its front edge after the
    # fit (a simplified ear, as the tutorial's own)
    for cells, side in ((ear_r, "right"), (ear_l, "left")):
        inset_region(m, cells, EAR_INSET)
        vs = sorted({v for fi in cells for v in m.faces[fi]})
        m.tags["ear_" + side] = vs

    m.tags["neck_opening"] = boundary_loop(m, neck)
    delete_faces(m, eye_r + eye_l + mouth + neck)
    del m.tags["cube_index"]  # lattice lookups are done; the ids change below
    m.compact()
    return m


def _loop_now(m, loop):
    """A loop of a cage's vertex ids as it runs on m: on a Catmull-Clark child its edge
    points sit between the original vertices."""
    out = list(loop)
    for ep in m.tags.get("edge_point_levels", []):
        nxt = []
        for k in range(len(out)):
            a, b = out[k], out[(k + 1) % len(out)]
            nxt += [a, ep[(min(a, b), max(a, b))]]
        out = nxt
    return out


def _side_of(m, seed_loop, wall_loop):
    """Every vertex reachable from seed_loop without stepping on wall_loop."""
    adj = {}
    for a, b in m.edges():
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)
    wall = set(wall_loop)
    seen = set(seed_loop)
    stack = list(seed_loop)
    while stack:
        v = stack.pop()
        for w in adj[v]:
            if w not in seen and w not in wall:
                seen.add(w)
                stack.append(w)
    return seen


def mouth_eye_rings(m):
    lip = _loop_now(m, m.tags["lip_line"])
    bag = _side_of(m, _loop_now(m, m.tags["mouth_bag"]), lip)
    return {
        "eye_hole_right": rings_around(m, _loop_now(m, m.tags["eye_hole_right"])),
        "eye_hole_left": rings_around(m, _loop_now(m, m.tags["eye_hole_left"])),
        "lip_line": rings_around(m, lip, inside=bag),
    }


def landmark_points(m):
    """{name: point} for the 'lm:'/'lme:' tags of a mesh (cage or subdivided)."""
    out = {}
    for k, v in m.tags.items():
        if k.startswith("lm:"):
            out[k[3:]] = _centroid(m, v)
        elif k.startswith("lme:") and "edge_point" in m.tags:
            a, b = v
            out[k[4:]] = list(m.verts[m.tags["edge_point"][(min(a, b), max(a, b))]])
        elif k.startswith("lme:"):
            out[k[4:]] = _centroid(m, v)
    return out


def subdivide(m):
    """catmull_clark, carrying the vertex-list tags (original vertices keep their ids).
    Each ear patch also gets its child vertices ('ear_<side>_cc'): the originals, the
    points of edges with both ends in the patch, and the points of faces wholly in it."""
    out = catmull_clark(m)
    n_orig = len(m.verts)
    eid = out.tags["edge_point_levels"][-1]
    n_edges = len(eid)
    for side in ("left", "right"):
        vs = set(m.tags.get("ear_" + side + "_cc", m.tags["ear_" + side]))
        cc = set(vs)
        for (a, b), e in eid.items():
            if a in vs and b in vs:
                cc.add(e)
        for fi, f in enumerate(m.faces):
            if all(v in vs for v in f):
                cc.add(n_orig + n_edges + fi)
        out.tags["ear_" + side + "_cc"] = sorted(cc)
    return out


def face_normals(m):
    ns = []
    for f in m.faces:
        n = [0.0, 0.0, 0.0]
        for i in range(len(f)):
            a, b = m.verts[f[i]], m.verts[f[(i + 1) % len(f)]]
            n[0] += (a[1] - b[1]) * (a[2] + b[2])
            n[1] += (a[2] - b[2]) * (a[0] + b[0])
            n[2] += (a[0] - b[0]) * (a[1] + b[1])
        ns.append(n)
    return ns


def flipped(before, after):
    """Faces whose normal turned by 90 degrees or more in one deformation step."""
    return sum(1 for a, b in zip(before, after) if sum(a[k] * b[k] for k in range(3)) <= 0)


def inconsistent_edges(m):
    """Edges two faces walk the same way: an orientation flip in the topology."""
    seen = {}
    bad = 0
    for f in m.faces:
        for i in range(len(f)):
            d = (f[i], f[(i + 1) % len(f)])
            if d in seen:
                bad += 1
            seen[d] = True
    return bad


def girth_level(face_lm, brow_above_sellion_mm):
    """The height of ANSUR (46)'s plane: above the brow and above the ears' attachment."""
    return max(face_lm["sellion"][1] + brow_above_sellion_mm,
               face_lm["ear_top_left"][1], face_lm["ear_top_right"][1])


def max_girth_above(m, y0, y1, step=1.0):
    best, at = 0.0, y0
    y = y0
    while y < y1:
        g = horizontal_girth(m, y)
        if g > best:
            best, at = g, y
        y += step
    return best, at


BROW_ABOVE_SELLION_MM = 10.0   # assumed: glabella over sellion; no ANSUR II dimension
GIRTH_RAMP_MM = 10.0           # assumed: the widening fades in over this height


def square_to_girth(m, centre, semi, y_start, target_mm, ramp_mm=GIRTH_RAMP_MM, tol=1e-6):
    """Square the cranium's horizontal sections above y_start until the girth at
    y_start + ramp_mm is target.

    Each vertex's horizontal offset from the head's axis, in the ellipsoid's normalised
    coordinates (x / a, z / c), is moved from the ellipse toward the superellipse
    |u|^n + |v|^n = 1 with the same axes: the factor is 1 on both axes, so every section
    keeps its breadth and its length, and only the diagonals grow. n = 2 is no change;
    n is 2 + (n_max - 2) w, with w 0 at y_start and 1 from y_start + ramp_mm.
    Returns (n_max, the plane's y)."""
    y_full = y_start + ramp_mm
    a, c = semi[0], semi[2]
    base = [list(p) for p in m.verts]

    def sm(t):
        t = min(1.0, max(0.0, t))
        return t * t * (3 - 2 * t)

    weights = [sm((p[1] - y_start) / ramp_mm) for p in base]

    def apply(n_max):
        for i, p in enumerate(base):
            w = weights[i]
            if w == 0.0:
                m.verts[i] = list(p)
                continue
            u, v = (p[0] - centre[0]) / a, (p[2] - centre[2]) / c
            rho = math.hypot(u, v)
            if rho == 0.0:
                m.verts[i] = list(p)
                continue
            n = 2.0 + (n_max - 2.0) * w
            cu, sv = abs(u) / rho, abs(v) / rho
            f = (cu ** n + sv ** n) ** (-1.0 / n)
            m.verts[i] = [centre[0] + f * (p[0] - centre[0]), p[1], centre[2] + f * (p[2] - centre[2])]
        return horizontal_girth(m, y_full)

    lo, hi = 2.0, 8.0
    if apply(lo) >= target_mm:
        return 2.0, y_full
    while hi - lo > tol:
        mid = (lo + hi) / 2
        if apply(mid) < target_mm:
            lo = mid
        else:
            hi = mid
    n_max = (lo + hi) / 2
    apply(n_max)
    return n_max, y_full


def extents_above(m, centre, y0):
    """The cranium's breadth (x) and length (z) above y0, as full widths (mm)."""
    xs = [p[0] for p in m.verts if p[1] >= y0]
    zs = [p[2] for p in m.verts if p[1] >= y0]
    return max(xs) - min(xs), max(zs) - min(zs)


def chin_arc(m, lm):
    """Surface length from tragion to tragion over the menton: the section by the plane
    through the two tragia and the menton, the part in front of the tragia (the ears sit
    behind them, so they do not enter)."""
    tl, tr, me = lm["tragion_left"], lm["tragion_right"], lm["menton"]
    zt = (tl[2] + tr[2]) / 2
    return plane_section_length(m, tl, tr, me, lambda p: p[2] > zt)


FIT_NAMES = ("vertex", "back", "tragion_left", "tragion_right", "sellion", "pupil_left",
             "pupil_right", "menton", "zygion_left", "zygion_right", "ear_top_left",
             "ear_top_right", "ear_bottom_left", "ear_bottom_right")
EAR_RIMS = ("ear_rim_left", "ear_rim_right")


def place_ears(m, targets, move=True):
    """Swing each ear patch out about its front edge until its outermost point is on
    Marv's ear rim.

    The rims stay out of the spline: a spline pulling one patch 20 mm off the skull drags
    the skull around it into a wedge. Here only the patch moves: each vertex by the rim's
    error times a weight h = (depth behind the patch's front edge) x (1 - (height from the
    patch's middle / half height)^2), over the largest h. The front, top and bottom edges
    stay on the skull and the vertex with the largest h lands on the rim; it becomes the
    'ear_rim' landmark. move=False only names that vertex (the controls without a fit)."""
    for side in ("left", "right"):
        vs = _patch_now(m, side)
        pts = [m.verts[v] for v in vs]
        z_front = max(p[2] for p in pts)
        y_lo, y_hi = min(p[1] for p in pts), max(p[1] for p in pts)
        yc, hh = (y_lo + y_hi) / 2, (y_hi - y_lo) / 2
        h = [(z_front - p[2]) * max(0.0, 1.0 - ((p[1] - yc) / hh) ** 2) for p in pts]
        top = max(range(len(vs)), key=lambda i: h[i])
        d = [targets["ear_rim_" + side][k] - pts[top][k] for k in range(3)] if move else [0.0] * 3
        for v, hv in zip(vs, h):
            for k in range(3):
                m.verts[v][k] += d[k] * hv / h[top]
        m.tags["lm:ear_rim_" + side] = [vs[top]]


def _patch_now(m, side):
    """An ear patch on a Catmull-Clark child: its vertices, its edges' points and its
    faces' points, i.e. every child vertex whose parents all lie in the patch."""
    return m.tags["ear_" + side + "_cc"]


def face_targets(face):
    """Marv's landmarks by name, plus 'back': the ellipsoid's rear pole (no ANSUR landmark;
    the fit keeps the skull's length where Marv put it)."""
    t = {l["name"]: list(l["at"]) for l in face["landmarks"]}
    cr = face.get("cranium")
    if cr is not None:
        t["back"] = [0.0, cr["girth_y"], -cr["semi_z"]]  # the cranium's rear at its widest
        return t
    c = face["head_ellipsoid"]["centre"]
    r = face["head_ellipsoid"]["semi_axes"]
    t["back"] = [c[0], c[1], c[2] - r[2]]
    return t


FIT_ITERATIONS = 8


def neck_section(neck, y):
    """Marv's neck at height y: (cz, a, b), the section's centre z, half-width and half-depth,
    linear between its ends. marv.face/1 since Marv's H083 gives each end's cz, a and b (the
    front recessed behind the chin); an older file only r, a round section on the axis."""
    def end(e):
        return (e.get("cz", 0.0), e.get("a", e["r"]), e.get("b", e["r"]))
    b, t = neck["bottom"], neck["top"]
    u = (y - b["y"]) / (t["y"] - b["y"])
    return tuple(x0 + u * (x1 - x0) for x0, x1 in zip(end(b), end(t)))


def neck_angle(neck, p):
    """A point's angle about its section's centre, in the section's own ellipse
    (0 = front, +pi/2 = +x): atan2(x / a, (z - cz) / b). About the axis for a round neck."""
    cz, a, b = neck_section(neck, p[1])
    return math.atan2(p[0] / a, (p[2] - cz) / b)


def neck_point(neck, y, theta):
    """The point of Marv's neck at height y and angle theta (neck_angle)."""
    cz, a, b = neck_section(neck, y)
    return [a * math.sin(theta), y, cz + b * math.cos(theta)]


def neck_offset(neck, p):
    """How far p lies outside Marv's neck along the ray from its section's centre (mm,
    negative inside): |p - c| (1 - 1 / rho), rho the ellipse's own radius; hypot(x, z) - r
    for a round neck."""
    cz, a, b = neck_section(neck, p[1])
    d = math.hypot(p[0], p[2] - cz)
    rho = math.hypot(p[0] / a, (p[2] - cz) / b)
    return d - d / rho if rho > 0.0 else -min(a, b)


def junction_point(neck, theta):
    """Where the plane through the throat and the nape (it holds the x axis) cuts Marv's
    neck frustum at angle theta (neck_angle; 0 = front, +pi/2 = +x)."""
    T, B = neck["throat"], neck["nape"]
    k = (B[1] - T[1]) / (B[2] - T[2])          # plane: y = T.y + k (z - T.z)
    y0, y1 = neck["bottom"]["y"], neck["top"]["y"]
    c = math.cos(theta)
    cz0, _, b0 = neck_section(neck, y0)
    cz1, _, b1 = neck_section(neck, y1)
    z0 = cz0 + b0 * c                          # z(y) = z0 + g (y - y0) at this angle
    g = ((cz1 + b1 * c) - z0) / (y1 - y0)
    y = (T[1] + k * (z0 - g * y0 - T[2])) / (1.0 - k * g)
    return neck_point(neck, y, theta)


def junction_targets(m, neck):
    """{vertex: target} for the head's neck opening: each vertex onto the junction ring at
    its own angle about the neck's axis."""
    loop = _loop_now(m, m.tags["neck_opening"])
    return {v: junction_point(neck, neck_angle(neck, m.verts[v])) for v in loop}


NECK_RING_MM = 8.0       # assumed: the neck extension's ring spacing, about the head's edges
NECK_CLEAR_MM = 5.0      # assumed: how far under the head ellipsoid's bulge the neck ends


def neck_end_y(face):
    """The height under which Marv's exterior is its neck frustum alone: the head
    ellipsoid's horizontal section (at depth d under its centre, semi-axes scaled by
    sqrt(1 - (d / b)^2)) no longer reaches past the frustum's radius in any direction.
    Less NECK_CLEAR_MM. The body's own surface there is the frustum, which the head's
    neck runs down (H073)."""
    c = face["head_ellipsoid"]["centre"]
    a, b, cz = face["head_ellipsoid"]["semi_axes"]
    neck = face["neck"]
    wide = max(a, cz)

    def reaches(d):
        # the section's circle of radius wide * sqrt(1 - (d / b)^2) about the axis past the
        # neck's section anywhere (H083: the neck's section is an ellipse off the axis)
        w = wide * math.sqrt(max(0.0, 1 - (d / b) ** 2))
        y = c[1] - d
        return any(neck_offset(neck, (w * math.sin(t), y, w * math.cos(t))) > 0.0
                   for t in (2 * math.pi * i / 72 for i in range(72)))

    lo, hi = 0.0, b
    for _ in range(100):
        d = (lo + hi) / 2
        if reaches(d):
            lo = d
        else:
            hi = d
    return c[1] - hi - NECK_CLEAR_MM


def extend_neck(m, face):
    """Run the head's opening down Marv's neck frustum to a level ring at neck_end_y:
    rings of quads at the opening's own angles, every vertex on the frustum, the rings
    about NECK_RING_MM apart at the back (the longest side). Returns the new bottom loop."""
    neck = face["neck"]
    y_end = neck_end_y(face)
    loop = _loop_now(m, m.tags["neck_opening"])
    angles = [neck_angle(neck, m.verts[v]) for v in loop]
    tops = [m.verts[v][1] for v in loop]
    span = max(tops) - y_end
    if span <= 0:
        raise ValueError("the head's opening reaches under the neck's end")
    k = max(1, int(math.ceil(span / NECK_RING_MM)))
    prev = list(loop)
    rings = []
    for i in range(1, k + 1):
        t = i / k
        ring = []
        for th, y0 in zip(angles, tops):
            y = y0 + (y_end - y0) * t
            ring.append(m.add_vert(neck_point(neck, y, th)))
        n = len(loop)
        for j in range(n):
            a, b = prev[j], prev[(j + 1) % n]
            c, d = ring[(j + 1) % n], ring[j]
            m.faces.append([a, b, c, d])  # the deleted bottom's winding: a -> b as the loop
        rings.append(ring)
        prev = ring
    m.tags["neck_end"] = prev
    m.tags["neck_rings"] = k
    return prev


def fit_landmarks(m, targets, iterations=FIT_ITERATIONS, anchors=True, neck=None):
    """Thin-plate fit of the 'lm:'/'lme:' landmarks and the anchors (and, given Marv's neck,
    the neck opening onto the junction ring, without the skull's lower anchors). A landmark
    that is a centroid of several vertices does not land exactly where one spline maps its
    old centroid, so the targets are corrected by the residual and the spline solved again."""
    base = [list(p) for p in m.verts]
    src_lm = landmark_points(m)
    names = list(FIT_NAMES)
    anchor_ids = m.tags["anchor"] if anchors else []
    anchor_at = m.tags["anchor_at"]
    keep = [i for i, v in enumerate(anchor_ids)
            if neck is None or v not in set(m.tags["anchor_low"])]
    ring = junction_targets(m, neck) if neck is not None else {}
    src = ([src_lm[k] for k in names] + [base[anchor_ids[i]] for i in keep]
           + [base[v] for v in ring])
    goal = {k: list(targets[k]) for k in names}
    aim = {k: list(targets[k]) for k in names}
    anchor_goal = [list(anchor_at[i]) for i in keep] + [ring[v] for v in ring]
    for _ in range(iterations):
        f = thin_plate(src, [aim[k] for k in names] + anchor_goal)
        m.verts = [f(p) for p in base]
        lm = landmark_points(m)
        for k in names:
            aim[k] = [aim[k][a] + goal[k][a] - lm[k][a] for a in range(3)]
    return m


def submandibular_arc(m, lm, throat):
    """Surface length from tragion to tragion under the jaw: the section by the plane through
    both tragia and Marv's throat, in front of the tragia (H072). The opening lies in the
    plane through throat and nape, which meets this one in the line through the throat
    along x, so the section passes the opening only at the throat."""
    tl, tr = lm["tragion_left"], lm["tragion_right"]
    zt = (tl[2] + tr[2]) / 2
    return plane_section_length(m, tl, tr, throat, lambda p: p[2] > zt)


LID_GAP_MM = 0.5     # assumed: the lid's rim stands this far off the eyeball (Marv lab H078)
FACE_LEVELS = 2      # Catmull-Clark passes over the cage (owner 2026-12-08 »Finere net i hele ansigtet først«, Marv lab H088; 1 = H087's head)
LID_RINGS = 3        # assumed: rings out from the rim that follow its move, 3/4 .. 1/4


def _neighbours(m):
    nb = [set() for _ in m.verts]
    for f in m.faces:
        for k in range(len(f)):
            a, b = f[k], f[(k + 1) % len(f)]
            nb[a].add(b)
            nb[b].add(a)
    return nb


def apply_lids(m, face):
    """Lay each eye hole onto its eyeball (marv.face/1 'joints' LeftEye / RightEye: the
    centre, the radius to the pupil): the rim moved along the line to the centre onto the
    sphere of radius + LID_GAP_MM, the next LID_RINGS rings by (LID_RINGS + 1 - k) /
    (LID_RINGS + 1) of their nearest rim vertex's move, then every vertex still inside the
    sphere out onto it. Returns {side: {...}} of what moved."""
    joints = {j["name"]: j for j in face.get("joints", [])}
    nb = _neighbours(m)
    out = {}
    for side, name in (("left", "LeftEye"), ("right", "RightEye")):
        if name not in joints or "eye_hole_" + side not in m.tags:
            continue
        c = joints[name]["center"]
        r = math.dist(c, joints[name]["tail"]) + LID_GAP_MM
        rim = _loop_now(m, m.tags["eye_hole_" + side])
        move = {}
        for v in rim:
            p = m.verts[v]
            d = math.dist(p, c)
            move[v] = [(c[k] + (p[k] - c[k]) * r / d) - p[k] for k in range(3)]
        # rings out from the rim, each vertex taking its nearest earlier-ring vertex's move
        ring, seen, step = list(rim), set(rim), {}
        for k in range(1, LID_RINGS + 1):
            nxt = []
            for v in ring:
                for w in nb[v]:
                    if w not in seen:
                        seen.add(w)
                        nxt.append(w)
                        # only the earlier rings: a vertex of this ring, met first in the
                        # set's order, would make the two eyes differ (H086)
                        src = min((u for u in nb[w] if u in move or (u in step and step[u][1] < k)),
                                  key=lambda u: math.dist(m.verts[u], m.verts[w]))
                        base = move[src] if src in move else step[src][0]
                        step[w] = (base, k)
            ring = nxt
        for v, mv in move.items():
            m.verts[v] = [m.verts[v][k] + mv[k] for k in range(3)]
        for w, (mv, k) in step.items():
            f = (LID_RINGS + 1 - k) / (LID_RINGS + 1)
            m.verts[w] = [m.verts[w][j] + f * mv[j] for j in range(3)]
        pushed = 0
        for i, p in enumerate(m.verts):
            d = math.dist(p, c)
            if 0.0 < d < r - 1e-9:
                m.verts[i] = [c[k] + (p[k] - c[k]) * r / d for k in range(3)]
                pushed += 1
        out[side] = {"rim_moved_max_mm": max(math.sqrt(sum(x * x for x in mv)) for mv in move.values()),
                     "ring_vertices": len(step), "pushed_out": pushed}
    return out


def build_head(face, *, fit=True, anchors=True, widen=True, swap_targets=None, neck=True,
               neck_down=True, cranium=True, lids=True, reference=True, levels=None):
    """The head: cage, one Catmull-Clark pass, the landmark fit, the cranium squared to
    head circumference (46).

    The keyword switches turn steps off for the controls: fit (the spline and the ears),
    anchors (the skull held on Marv's ellipsoid through the spline), widen (the squaring
    to (46)); swap_targets=(a, b) swaps two targets (crossing landmarks must fold faces);
    neck (the opening put on Marv's neck, when the file has one: marv.face/1's 'neck');
    neck_down (then the head's own neck run down the frustum to neck_end_y, H073);
    cranium (the cage on Marv's cranium and the squaring on its girth plane, when the file
    has one: marv.face/1's 'cranium', H076; off, the exterior's ellipsoid as before);
    reference (the face's form between the landmarks laid onto ICT-FaceKit's neutral head
    carried to Marv's landmarks, face_ref_core, H086; needs fit). Returns (mesh, report)."""
    if not cranium and "cranium" in face:
        face = {k: v for k, v in face.items() if k != "cranium"}
    neck_doc = face.get("neck") if neck else None
    cage = build_cage(face)
    cage_topo = topology(cage)
    cage_rings = mouth_eye_rings(cage)
    anchor_at = [list(cage.verts[v]) for v in cage.tags["anchor"]]
    m = subdivide(cage)
    for _ in range((FACE_LEVELS if levels is None else levels) - 1):
        m = subdivide(m)
    m.tags["anchor_at"] = anchor_at
    tgt = face_targets(face)
    if swap_targets:
        a, b = swap_targets
        tgt[a], tgt[b] = tgt[b], tgt[a]
    flips = {}

    def step(name, fn):
        before = face_normals(m)
        fn()
        flips[name] = flipped(before, face_normals(m))

    if fit:
        step("fit", lambda: fit_landmarks(m, tgt, anchors=anchors, neck=neck_doc))
        step("ears", lambda: place_ears(m, tgt))
    else:
        place_ears(m, tgt, move=False)
    anchor_err = max(math.dist(m.verts[v], p) for v, p in zip(cage.tags["anchor"], anchor_at))
    lm = landmark_points(m)
    target = {c["name"]: c["measured_mm"] for c in face["checks"]}
    centre = face["head_ellipsoid"]["centre"]
    if "cranium" in face:
        y_start = face["cranium"]["girth_y"] - GIRTH_RAMP_MM  # measured on Marv's plane
    else:
        y_start = girth_level(lm, BROW_ABOVE_SELLION_MM)
    ext0 = extents_above(m, centre, y_start)
    pre_square = [list(p) for p in m.verts]
    n_max, y_g = 2.0, y_start + GIRTH_RAMP_MM
    girth_before = horizontal_girth(m, y_g)
    if widen:
        out = {}
        step("squaring", lambda: out.update(r=square_to_girth(
            m, centre, face["head_ellipsoid"]["semi_axes"], y_start, target["head_circumference"])))
        n_max, y_g = out["r"]
    square_move = max(math.dist(a, b) for a, b in zip(pre_square, m.verts))
    lm_fit = landmark_points(m)
    ref_report = None
    if reference and fit:
        import face_ref_core  # noqa: PLC0415 -- a sibling pure module; tools put the root on sys.path
        out_ref = {}
        target_arcs = {c["name"]: c["measured_mm"] for c in face["checks"]}

        def accept_arcs(mm):
            lmm = landmark_points(mm)
            if abs(chin_arc(mm, lmm) / target_arcs["bitragion_chin_arc"] - 1.0) > REF_CHIN_ARC_TOL:
                return False
            if "neck" in face:
                sub = submandibular_arc(mm, lmm, face["neck"]["throat"])
                if abs(sub / target_arcs["bitragion_submandibular_arc"] - 1.0) > REF_SUB_ARC_TOL:
                    return False
            return True
        held = set()
        for k, vs in m.tags.items():
            name = k.split(":", 1)[-1]
            if k.startswith("lm:") and not name.startswith("pupil_"):
                held.update(vs)
            elif k.startswith("lme:") and not name.startswith("pupil_"):
                a, b = vs
                held.add(m.tags["edge_point"][(min(a, b), max(a, b))])
        step("reference", lambda: out_ref.update(r=face_ref_core.apply_reference(
            m, face, tgt, thin_plate=thin_plate, loop_now=_loop_now, side_of=_side_of,
            held_landmarks=sorted(held), brow_y=y_start, accept=accept_arcs,
            arc_planes=_arc_planes(tgt, face) if ARC_BAND else None)))
        ref_report = out_ref["r"]
    ext1 = extents_above(m, centre, y_start)
    lm = landmark_points(m)
    g_max, g_at = max_girth_above(m, y_g, lm["vertex"][1] - 1.0)
    del m.tags["anchor_at"]
    if "neck" in face:
        nk = face["neck"]
        loop = _loop_now(m, m.tags["neck_opening"])
        err = [math.dist(m.verts[v], junction_point(nk, neck_angle(nk, m.verts[v]))) for v in loop]
        extra = {
            "opening_to_ring_mm": max(err),
            "opening_lowest_y": min(m.verts[v][1] for v in loop),
            "submandibular_arc_mm": submandibular_arc(m, lm, nk["throat"]),
        }
    else:
        extra = {}
    report = {
        "levels": FACE_LEVELS if levels is None else levels,
        "cage": cage_topo,
        "cage_rings": cage_rings,
        "mesh": topology(m),
        "mesh_rings": mouth_eye_rings(m),
        "inconsistent_edges": inconsistent_edges(m),
        "flipped_faces": flips,
        "landmark_error_mm": {k: math.dist(lm_fit[k], tgt[k]) for k in FIT_NAMES + EAR_RIMS},
        "landmark_error_after_reference_mm": {k: math.dist(lm[k], tgt[k]) for k in FIT_NAMES + EAR_RIMS},
        "pupil_xy_error_after_reference_mm": {k: math.hypot(lm[k][0] - tgt[k][0], lm[k][1] - tgt[k][1])
                                              for k in ("pupil_left", "pupil_right")},
        "anchor_error_after_fit_mm": anchor_err,
        "girth_plane_y": y_g,
        "girth_before_squaring_mm": girth_before,
        "squaring_n": n_max,
        "squaring_max_move_mm": square_move,
        "cranium": "cranium" in face,
        "breadth_length_above_before_mm": ext0,
        "breadth_length_above_after_mm": ext1,
        "head_circumference_mm": g_max,
        "head_circumference_at_y": g_at,
        "chin_arc_mm": chin_arc(m, lm),
        "neck_fitted": neck_doc is not None,
        "targets": {"head_circumference": target["head_circumference"],
                    "bitragion_chin_arc": target["bitragion_chin_arc"],
                    "bitragion_submandibular_arc": target["bitragion_submandibular_arc"]},
    }
    report.update(extra)
    report["reference"] = ref_report
    if lids and "joints" in face:
        before = face_normals(m)
        report["lids"] = apply_lids(m, face)
        report["flipped_faces_lids"] = flipped(before, face_normals(m))
        lm2 = landmark_points(m)
        report["landmark_error_after_lids_mm"] = {k: math.dist(lm2[k], tgt[k]) for k in FIT_NAMES + EAR_RIMS}
    if neck_doc is not None and neck_down:
        before = face_normals(m)
        n_faces = len(m.faces)
        end = extend_neck(m, face)
        nk = face["neck"]
        on = max(abs(neck_offset(nk, p)) for p in (m.verts[v] for f in m.faces[n_faces:] for v in f))
        ys = [m.verts[v][1] for v in end]
        report.update({
            "neck_end_y": neck_end_y(face),
            "neck_rings": m.tags["neck_rings"],
            "neck_faces": len(m.faces) - n_faces,
            "neck_off_frustum_mm": on,
            "neck_end_spread_mm": max(ys) - min(ys),
            "mesh_with_neck": topology(m),
            "inconsistent_edges_with_neck": inconsistent_edges(m),
            "flipped_faces_head_kept": flipped(before, face_normals(m)[:len(before)]),
        })
    import face_ref_core  # noqa: PLC0415 -- see the reference step
    report["folded_near_lips"] = len(folded_near_lips(m))
    report["folded_faces"] = len(face_ref_core.folded_faces(m.verts, m.faces))
    return m, report


LIP_FOLD_RINGS = 3         # H090: rings from the lip line, outside the bag, that the lips' fold count covers


def folded_near_lips(m, rings=LIP_FOLD_RINGS):
    """Folded faces (face_ref_core.folded_faces) with a vertex within rings of the lip line,
    the mouth bag's faces left out (H090: the reference's rolled-in lips folded 62 / 86 of
    them on H089's female / male, ICT itself 20 at its lip border)."""
    import face_ref_core  # noqa: PLC0415 -- see the reference step
    lip = _loop_now(m, m.tags["lip_line"])
    bag = _side_of(m, _loop_now(m, m.tags["mouth_bag"]), lip) - set(lip)
    nb = face_ref_core._adjacency(len(m.verts), m.faces)
    d = face_ref_core.ring_distance(nb, lip, rings)
    which = [fi for fi, f in enumerate(m.faces) if any(v in d for v in f) and not any(v in bag for v in f)]
    return face_ref_core.folded_faces(m.verts, m.faces, which)


ARC_BAND = True            # H089: the arcs' back-off only near their planes (False: H088's whole lower face)


def _arc_planes(tgt, face):
    """(13)'s and (14)'s section planes, as chin_arc and submandibular_arc cut them."""
    out = [(tgt["tragion_left"], tgt["tragion_right"], tgt["menton"])]
    if "neck" in face:
        out.append((tgt["tragion_left"], tgt["tragion_right"], face["neck"]["throat"]))
    return out


REF_CHIN_ARC_TOL = 0.025   # assumed: inside H071's 3 % for (13), with a margin
REF_SUB_ARC_TOL = 0.045    # assumed: inside H072's 5 % for (14), with a margin


OBJ_TAGS = ("lip_line", "eye_hole_left", "eye_hole_right", "nose")


def write_obj(m, path, groups=None):
    """Plain OBJ, one 'o', quads as written; Marv's frame (mm, +y up, +z forward).
    The loops and regions tools/marv_face.py weights by (Marv lab H077) go in comment
    lines, '# tag <name> <1-based vertex ids>', which other readers skip."""
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("o Head\n")
        for name in OBJ_TAGS:
            if name in m.tags:
                ids = _loop_now(m, m.tags[name]) if name != "nose" else m.tags[name]
                fh.write("# tag %s %s\n" % (name, " ".join(str(v + 1) for v in ids)))
        for p in m.verts:
            fh.write("v %.6f %.6f %.6f\n" % tuple(p))
        for f in m.faces:
            fh.write("f " + " ".join(str(v + 1) for v in f) + "\n")
