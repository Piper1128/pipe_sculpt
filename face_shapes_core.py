"""Apple's ARKit 52 blendshapes for the quad head (face_core), pure Python, no bpy.

Marv's frame: mm, +y up, +z forward, +x the character's right; Apple's `Left` is the
face's own left, x < 0 (Marv lab H081). Every shape is a displacement per vertex of the
head and the tongue; tools/marv_face.py adds them as shape keys on the joined mesh.

What the shapes are built from:
- the parts tools/marv_face.face_parts marks (lips, corners, nose, the eye holes' rims),
- the jaw's weights (tools/marv_face.weight_face, Marv lab H080),
- marv.face/1's joints (Jaw, LeftEye, RightEye) and landmarks (pupils, sellion).

Every size below is assumed (Marv lab H081): no ANSUR II dimension and no source read
gives a blendshape's displacement. Every Left/Right pair is one rule with the side's
sign s (Left -1, Right +1), so a pair mirrors in x by construction; mirror_error measures it.
"""
from __future__ import annotations

import math

# Apple's 52, in the order of ARFaceAnchor.BlendShapeLocation's documentation
ARKIT_52 = (
    "eyeBlinkLeft", "eyeLookDownLeft", "eyeLookInLeft", "eyeLookOutLeft", "eyeLookUpLeft",
    "eyeSquintLeft", "eyeWideLeft",
    "eyeBlinkRight", "eyeLookDownRight", "eyeLookInRight", "eyeLookOutRight", "eyeLookUpRight",
    "eyeSquintRight", "eyeWideRight",
    "jawForward", "jawLeft", "jawRight", "jawOpen", "mouthClose", "mouthFunnel", "mouthPucker",
    "mouthLeft", "mouthRight", "mouthSmileLeft", "mouthSmileRight", "mouthFrownLeft",
    "mouthFrownRight", "mouthDimpleLeft", "mouthDimpleRight", "mouthStretchLeft",
    "mouthStretchRight", "mouthRollLower", "mouthRollUpper", "mouthShrugLower",
    "mouthShrugUpper", "mouthPressLeft", "mouthPressRight", "mouthLowerDownLeft",
    "mouthLowerDownRight", "mouthUpperUpLeft", "mouthUpperUpRight",
    "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight",
    "cheekPuff", "cheekSquintLeft", "cheekSquintRight", "noseSneerLeft", "noseSneerRight",
    "tongueOut",
)
SIDES = (("Left", -1.0), ("Right", 1.0))

# the part codes of tools/marv_face.py
PART_UPPER_LIP, PART_LOWER_LIP, PART_CORNER, PART_NOSE = 1, 2, 3, 4
PART_EYE_HOLE = {-1.0: 5, 1.0: 6}
PART_EYEBALL = (7, 8)
PART_TONGUE = 9

# all assumed (H081)
JAW_OPEN_DEG = 15.0      # Marv H084 (was 25 in H081-H083): clean on both bodies at 15
JAW_GLIDE_MM = 10.0      # H084: the condyle glides this far forward at full jawOpen ...
JAW_GLIDE_DOWN = 0.4     # ... and this much down per mm forward (Ferrario 2005's abstract
                         # gives rotation 77 % of the opening, not the glide's mm or slope)
JAW_SIDE_DEG = 8.0
JAW_FORWARD_MM = 6.0
EYE_LOOK_DEG = 15.0
EYE_WIDE_MM = 3.0
EYE_SQUINT_MM = 2.0
EYE_RINGS = 3            # rings out from the rim that follow it, 3/4 .. 1/4 (as the lids, H078)
EYE_REACH_MM = 7.4       # H089: the skin follows the rim by 1 - d / EYE_REACH_MM (d: to the nearest rim
                         # vertex); on the one-pass head ring k lies 1.85 k mm out, so this is EYE_RINGS'
                         # (4 - k) / 4 there, and it stays in millimetres on a finer mesh
MOUTH_RINGS = 4          # rings out from the lip loop that follow it
TONGUE_HALF_MM = (6.0, 2.0, 8.5)   # the tongue's half axes x, y, z
TONGUE_BEHIND_LIPS_MM = 3.0        # its tip this far behind the lips' rearmost point
TONGUE_OUT_MM = 25.0
TONGUE_N = 4


def smoothstep(t):
    t = 0.0 if t < 0.0 else 1.0 if t > 1.0 else t
    return t * t * (3.0 - 2.0 * t)


def _clamp01(x):
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def neighbours(n, faces):
    nb = [set() for _ in range(n)]
    for f in faces:
        for k in range(len(f)):
            a, b = f[k], f[(k + 1) % len(f)]
            nb[a].add(b)
            nb[b].add(a)
    return [sorted(s) for s in nb]


def rotate_x(p, c, ang):
    """p turned by ang (rad) about the line through c along x; positive turns +z toward +y."""
    dy, dz = p[1] - c[1], p[2] - c[2]
    ca, sa = math.cos(ang), math.sin(ang)
    return (p[0], c[1] + dy * ca + dz * sa, c[2] - dy * sa + dz * ca)


def rotate_y(p, c, ang):
    """p turned by ang (rad) about the line through c along y; positive turns +z toward +x."""
    dx, dz = p[0] - c[0], p[2] - c[2]
    ca, sa = math.cos(ang), math.sin(ang)
    return (c[0] + dx * ca + dz * sa, p[1], c[2] - dx * sa + dz * ca)


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _scale(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def _norm(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def tongue(verts, parts, face):
    """A closed quad tongue (face_core.cube_sphere scaled to TONGUE_HALF_MM) in the mouth
    bag: its tip TONGUE_BEHIND_LIPS_MM behind the lip loop's rearmost point, at the mouth's
    middle height less the tongue's half height. Returns (verts, faces) in Marv's frame."""
    import face_core
    lips = [verts[i] for i in range(len(verts)) if parts[i] in (PART_UPPER_LIP, PART_LOWER_LIP, PART_CORNER)]
    if not lips:
        raise ValueError("no lip vertices")
    up = [verts[i] for i in range(len(verts)) if parts[i] == PART_UPPER_LIP]
    lo = [verts[i] for i in range(len(verts)) if parts[i] == PART_LOWER_LIP]
    y_mid = (min(p[1] for p in up) + max(p[1] for p in lo)) / 2.0
    hx, hy, hz = TONGUE_HALF_MM
    tip_z = min(p[2] for p in lips) - TONGUE_BEHIND_LIPS_MM
    c = (0.0, y_mid - hy, tip_z - hz)
    m, _ = face_core.cube_sphere(TONGUE_N)
    return ([(c[0] + hx * p[0], c[1] + hy * p[1], c[2] + hz * p[2]) for p in m.verts],
            [list(f) for f in m.faces])


class _Face:
    """What the rules read, from the head (+ tongue) and marv.face/1."""

    def __init__(self, verts, faces, parts, jaw_w, face):
        self.v = [tuple(p) for p in verts]
        self.n = len(verts)
        self.parts = list(parts)
        self.jaw_w = list(jaw_w)
        self.nb = neighbours(self.n, faces)
        j = {b["name"]: b for b in face["joints"]}
        self.jaw = tuple(j["Jaw"]["center"])
        self.eye = {-1.0: tuple(j["LeftEye"]["center"]), 1.0: tuple(j["RightEye"]["center"])}
        self.eye_r = {s: math.dist(self.eye[s], j[n]["tail"]) for s, n in ((-1.0, "LeftEye"), (1.0, "RightEye"))}
        lm = {l["name"]: tuple(l["at"]) for l in face["landmarks"]}
        self.pupil = {-1.0: lm["pupil_left"], 1.0: lm["pupil_right"]}
        P = self.parts
        self.upper = [i for i in range(self.n) if P[i] == PART_UPPER_LIP]
        self.lower = [i for i in range(self.n) if P[i] == PART_LOWER_LIP]
        self.corners = [i for i in range(self.n) if P[i] == PART_CORNER]
        if len(self.corners) != 2 or not self.upper or not self.lower:
            raise ValueError("the lip loop needs two corners and both lips")
        self.corner = {-1.0: min(self.corners, key=lambda i: self.v[i][0]),
                       1.0: max(self.corners, key=lambda i: self.v[i][0])}
        self.width = self.v[self.corner[1.0]][0] - self.v[self.corner[-1.0]][0]
        self.lip = set(self.upper) | set(self.lower) | set(self.corners)
        self.tongue = [i for i in range(self.n) if P[i] == PART_TONGUE]
        self.eyeball = {i for i in range(self.n) if P[i] in PART_EYEBALL}
        self.bag = self._bag()
        self.rim = {s: [i for i in range(self.n) if P[i] == PART_EYE_HOLE[s]] for s in (-1.0, 1.0)}
        self.rim_side = {i: s for s in (-1.0, 1.0) for i in self.rim[s]}
        # blobs move the skin: not the eyeballs, the tongue or the mouth bag
        self.skin = [i for i in range(self.n) if P[i] not in PART_EYEBALL and P[i] != PART_TONGUE
                     and i not in self.bag]

    def _bag(self):
        """The mouth bag: the smaller piece of the head left when the lip loop is taken out,
        among the pieces that touch the loop."""
        head = {i for i in range(self.n) if self.parts[i] not in PART_EYEBALL and self.parts[i] != PART_TONGUE}
        seen, pieces = set(self.lip), []
        for a in sorted(self.lip):
            for b in self.nb[a]:
                if b in seen or b not in head:
                    continue
                piece, stack = {b}, [b]
                seen.add(b)
                while stack:
                    x = stack.pop()
                    for y in self.nb[x]:
                        if y not in seen and y in head:
                            seen.add(y)
                            piece.add(y)
                            stack.append(y)
                pieces.append(piece)
        if len(pieces) < 2:
            raise ValueError("the lip loop does not cut the mouth bag off (%d pieces)" % len(pieces))
        return min(pieces, key=len)

    # -- falloffs ---------------------------------------------------------------------

    def rings(self, seeds, k_max, allowed):
        """{vertex: ring} out from seeds (ring 0) over allowed vertices, to k_max."""
        ring = {i: 0 for i in seeds}
        front = list(seeds)
        for k in range(1, k_max + 1):
            nxt = []
            for a in front:
                for b in self.nb[a]:
                    if b not in ring and b in allowed:
                        ring[b] = k
                        nxt.append(b)
            front = nxt
        return ring

    def propagate(self, seed_delta, k_max, allowed):
        """The seeds' displacements carried out k_max rings over allowed vertices: ring k
        the mean of its ring k-1 neighbours' times (k_max+1-k)/(k_max+2-k), so that ring k
        moves (k_max+1-k)/(k_max+1) of the seeds."""
        out = dict(seed_delta)
        ring = self.rings(list(seed_delta), k_max, allowed)
        for k in range(1, k_max + 1):
            f = (k_max + 1 - k) / (k_max + 2 - k)
            for i in sorted(v for v, r in ring.items() if r == k):
                ps = [out[j] for j in self.nb[i] if ring.get(j) == k - 1]
                m = tuple(sum(p[a] for p in ps) / len(ps) for a in range(3))
                out[i] = _scale(m, f)
        return out

    def surface(self, x, y, box=4.0):
        """The skin's foremost vertex within box mm of (x, y); the nearest in x, y if none."""
        near = [i for i in self.skin if i not in self.rim_side and abs(self.v[i][0] - x) <= box and abs(self.v[i][1] - y) <= box]
        if near:
            return self.v[max(near, key=lambda i: (self.v[i][2], -abs(self.v[i][0] - x)))]
        return self.v[min(self.skin, key=lambda i: math.hypot(self.v[i][0] - x, self.v[i][1] - y))]

    def blob(self, centres, r, delta_fn):
        """Each skin vertex moved delta_fn(vertex, s) times smoothstep(1 - d/r), d its
        distance to the centre of side s; centres [(point, s)], the nearest one counts."""
        out = {}
        for i in self.skin:
            p = self.v[i]
            best = None
            for c, s in centres:
                w = smoothstep(1.0 - math.dist(p, c) / r)
                if w > 0.0 and (best is None or w > best[0]):
                    best = (w, s)
            if best:
                d = _scale(delta_fn(p, best[1]), best[0])
                if i in self.rim_side:
                    d = self.on_eyeball(i, d)
                out[i] = d
        return out

    def on_eyeball(self, i, d):
        """A lid's rim vertex moved by d, put back at its own distance from the eye's centre
        (the lids stay on the eyeball, H078)."""
        E = self.eye[self.rim_side[i]]
        p = self.v[i]
        q = (p[0] + d[0], p[1] + d[1], p[2] + d[2])
        r0, r1 = math.dist(p, E), math.dist(q, E)
        q = tuple(E[k] + (q[k] - E[k]) * r0 / r1 for k in range(3))
        return _sub(q, p)

    # -- the mouth --------------------------------------------------------------------

    def sigma(self, s, x):
        """1 at side s's corner, 0 at the other's, linear in x."""
        return _clamp01(0.5 + s * x / self.width)

    def lip_profile(self, x):
        """1 at the mouth's middle, 0 at the corners."""
        return smoothstep(1.0 - abs(x) / (self.width / 2.0))

    def mouth(self, seed_fn):
        """seed_fn(point, part, vertex) -> displacement on the lip loop, carried MOUTH_RINGS rings
        over the skin and into the bag."""
        allowed = set(self.skin) | self.bag
        seeds = {i: seed_fn(self.v[i], self.parts[i], i) for i in sorted(self.lip)}
        return self.propagate(seeds, MOUTH_RINGS, allowed)

    def _lip_curve(self, ids):
        pts = sorted(self.v[i] for i in ids)
        cl, cr = self.v[self.corner[-1.0]], self.v[self.corner[1.0]]
        return [cl] + pts + [cr]

    def opposite_lip(self, p, part):
        """The point on the other lip's curve at p's x (linear between its vertices)."""
        curve = self._lip_curve(self.lower if part == PART_UPPER_LIP else self.upper)
        x = p[0]
        for a, b in zip(curve, curve[1:]):
            if a[0] <= x <= b[0]:
                t = 0.0 if b[0] == a[0] else (x - a[0]) / (b[0] - a[0])
                return tuple(a[k] + t * (b[k] - a[k]) for k in range(3))
        return curve[0] if x < curve[0][0] else curve[-1]

    def gap_closure(self, p, part):
        """The lip vertex to the middle between the lips at its x."""
        if part not in (PART_UPPER_LIP, PART_LOWER_LIP):
            return (0.0, 0.0, 0.0)
        q = self.opposite_lip(p, part)
        return _scale(_sub(q, p), 0.5)

    # -- the jaw ----------------------------------------------------------------------

    def jaw_moved(self, fn):
        out = {}
        for i in range(self.n):
            w = self.jaw_w[i]
            if w > 0.0 and i not in self.eyeball:
                out[i] = _scale(_sub(fn(self.v[i]), self.v[i]), w)
        return out

    def jaw_open(self):
        def opened(p):
            q = rotate_x(p, self.jaw, -math.radians(JAW_OPEN_DEG))
            return (q[0], q[1] - JAW_GLIDE_DOWN * JAW_GLIDE_MM, q[2] + JAW_GLIDE_MM)
        return self.jaw_moved(opened)

    # -- the eyes ---------------------------------------------------------------------

    def eye_profile(self, s, x):
        """1 over the eye's centre (its x), 0 at the rim's two corners; the hole need not be
        centred on the eye, so each side has its own reach."""
        xs = [self.v[i][0] for i in self.rim[s]]
        c = self.eye[s][0]
        half = (c - min(xs)) if x < c else (max(xs) - c)
        return smoothstep(1.0 - abs(x - c) / half)

    def eye_shape(self, s, turn):
        """turn(p, upper) -> the point moved, for the rim and the skin eye_skin reaches; a
        vertex moves its share of its own turn (H089: in millimetres from the rim, not
        rings); all scaled by eye_profile. upper: the vertex lies over the eye's centre."""
        E = self.eye[s]
        allowed = set(self.skin)
        ring = self.eye_skin(s, allowed | set(self.rim[s]))
        out = {}
        for i, k in ring.items():
            p = self.v[i]
            f = self.eye_profile(s, p[0]) * k
            if f <= 0.0:
                continue
            q = turn(p, p[1] > E[1], f)
            out[i] = _sub(q, p)
        return out

    def eye_skin(self, s, allowed):
        """{vertex: share} for the rim (1) and the skin within EYE_REACH_MM of it, reached
        over allowed vertices: 1 - d / EYE_REACH_MM, d to the nearest rim vertex."""
        rim = self.rim[s]
        out = {i: 1.0 for i in rim}
        front = list(rim)
        while front:
            nxt = []
            for a in front:
                for b in self.nb[a]:
                    if b in out or b not in allowed:
                        continue
                    d = min(math.dist(self.v[b], self.v[r]) for r in rim)
                    if d < EYE_REACH_MM:
                        out[b] = 1.0 - d / EYE_REACH_MM
                        nxt.append(b)
                    else:
                        out[b] = 0.0
            front = nxt
        return {i: f for i, f in out.items() if f > 0.0}

    def rim_middle(self, s, upper):
        E = self.eye[s]
        ids = [i for i in self.rim[s] if (self.v[i][1] > E[1]) == upper]
        return min(ids, key=lambda i: abs(self.v[i][0] - E[0]))

    def rim_chains(self, s):
        """The rim split at its two corners (least and greatest x) into the upper and the
        lower lid's edge, each from the inner to the outer corner by x, the corners in both."""
        rim = set(self.rim[s])
        start = min(rim, key=lambda i: self.v[i][0])
        loop, prev = [start], None
        while True:
            nxt = [j for j in self.nb[loop[-1]] if j in rim and j != prev and j not in loop[1:]]
            if not nxt:
                raise ValueError("the eye rim is not a loop")
            if start in nxt and len(loop) > 2:
                break
            nxt = [j for j in nxt if j != start]
            prev = loop[-1]
            loop.append(nxt[0])
        end = loop.index(max(loop, key=lambda i: self.v[i][0]))
        a, b = loop[:end + 1], loop[end:] + [start]
        ya = sum(self.v[i][1] for i in a) / len(a)
        yb = sum(self.v[i][1] for i in b) / len(b)
        up, lo = (a, b) if ya > yb else (b, a)
        key = lambda i: self.v[i][0]
        return sorted(up, key=key), sorted(lo, key=key)

    @staticmethod
    def _along_x(chain_x, values, x):
        """values (one per point of a chain sorted by x) interpolated at x, held at the ends."""
        if x <= chain_x[0]:
            return values[0]
        for k in range(len(chain_x) - 1):
            if x <= chain_x[k + 1]:
                d = chain_x[k + 1] - chain_x[k]
                t = 0.0 if d == 0 else (x - chain_x[k]) / d
                return values[k] + t * (values[k + 1] - values[k])
        return values[-1]

    def lid_gap_at(self, s, pos, x):
        """The distance, at x, between the upper and the lower lid's edge, with each vertex
        at pos(i), each edge linear between its vertices by their x at rest."""
        pts = []
        for ch in self.rim_chains(s):
            xs = [self.v[i][0] for i in ch]
            pts.append([self._along_x(xs, [pos(i)[k] for i in ch], x) for k in range(3)])
        return math.dist(pts[0], pts[1])

    def lid_gap_at_centre(self, s, pos):
        """lid_gap_at the eye's centre x (H087: the rim middles sit at different x, so their
        distance need not close)."""
        return self.lid_gap_at(s, pos, self.eye[s][0])

    def lid_gap_max(self, s, pos):
        """The greatest lid_gap_at over the x of every rim vertex but the two corners."""
        up, lo = self.rim_chains(s)
        xs = [self.v[i][0] for i in up[1:-1] + lo[1:-1]]
        return max(self.lid_gap_at(s, pos, x) for x in xs)

    def blink(self, s):
        """Each lid's edge turned about the eye's x axis to the angle a third of the way
        down from the upper to the lower edge (am = al + (au - al) / 3, H081, taken at the
        upper edge's vertices and linear between them), so both edges meet along their
        whole length; the corners, where the edges meet
        already, do not move. The skin out from the rim takes its eye_skin share (H089) of
        the turn at their x (H087: before, one turn from the rim middles was scaled by
        eye_profile, and the middles, off the eye's centre x, stopped 1-2.5 mm apart)."""
        E = self.eye[s]
        up, lo = self.rim_chains(s)
        ang = lambda p: math.atan2(p[1] - E[1], p[2] - E[2])
        ux, ua = [self.v[i][0] for i in up], [ang(self.v[i]) for i in up]
        lx, la = [self.v[i][0] for i in lo], [ang(self.v[i]) for i in lo]
        # the closed line, sampled at the upper edge's vertices: there the upper edge lands
        # exactly, and the lower edge's vertices land on it between them (sampled at both
        # edges' vertices it bends where only one edge has a vertex, and the other edge's
        # straight side stood 1.96 mm off it at the female's outer corner, H087)
        ma = [self._along_x(lx, la, x) + (a - self._along_x(lx, la, x)) / 3.0 for x, a in zip(ux, ua)]
        upper_rim, lower_rim = set(up) - set(lo), set(lo) - set(up)
        allowed = set(self.skin) | set(self.rim[s])
        ring = self.eye_skin(s, allowed)
        out = {}
        for i, k in ring.items():
            p = self.v[i]
            au, al = self._along_x(ux, ua, p[0]), self._along_x(lx, la, p[0])
            am = self._along_x(ux, ma, p[0])
            if i in upper_rim:
                is_up = True
            elif i in lower_rim:
                is_up = False
            else:
                is_up = ang(p) > (au + al) / 2.0
            f = k
            # rotate_x's positive angle turns +z toward +y: the angle atan2(dy, dz) grows by it
            turn = ((am - au) if is_up else (am - al)) * f
            if turn == 0.0:
                continue
            out[i] = _sub(rotate_x(p, E, turn), p)
        return out


def tongue_out(F):
    """tongueOut: the tongue's tip out, its root kept (F: _Face)."""
    tz = [F.v[i][2] for i in F.tongue]
    out = {}
    if tz:
        z0, z1 = min(tz), max(tz)
        for i in F.tongue:
            t = (F.v[i][2] - z0) / (z1 - z0)
            out[i] = (0.0, -3.0 * t, TONGUE_OUT_MM * t)
    return out


def shapes(verts, faces, parts, jaw_w, face, sabotage_mirror=None):
    """{name: {vertex: (dx, dy, dz)}} for ARKIT_52, over verts (the head and the tongue,
    parts as tools/marv_face.py marks them, PART_TONGUE on the tongue). sabotage_mirror:
    one Left shape built with the Right side's sign (the control of H081 (3))."""
    F = _Face(verts, faces, parts, jaw_w, face)
    out = {}

    def side(name, s):
        if sabotage_mirror == name:
            return -s
        return s

    # eyes
    for nm, s0 in SIDES:
        s = side("eyeBlink" + nm, s0)
        out["eyeBlink" + nm] = F.blink(s)
        E = F.eye[s0]
        look = math.radians(EYE_LOOK_DEG)
        sl = side("eyeLookUp" + nm, s0)
        out["eyeLookUp" + nm] = F.eye_shape(sl, lambda p, up, f, E=F.eye[sl]: rotate_x(p, E, look * f))
        sd = side("eyeLookDown" + nm, s0)
        out["eyeLookDown" + nm] = F.eye_shape(sd, lambda p, up, f, E=F.eye[sd]: rotate_x(p, E, -look * f))
        # In: toward the nose, x of sign -s; rotate_y's positive angle turns +z toward +x
        si = side("eyeLookIn" + nm, s0)
        out["eyeLookIn" + nm] = F.eye_shape(si, lambda p, up, f, E=F.eye[si], si=si: rotate_y(p, E, -si * look * f))
        so = side("eyeLookOut" + nm, s0)
        out["eyeLookOut" + nm] = F.eye_shape(so, lambda p, up, f, E=F.eye[so], so=so: rotate_y(p, E, so * look * f))
        sw = side("eyeWide" + nm, s0)
        wide = EYE_WIDE_MM / (F.eye_r[sw] + 0.5)
        out["eyeWide" + nm] = F.eye_shape(sw, lambda p, up, f, E=F.eye[sw]: rotate_x(p, E, wide * f) if up else p)
        sq = side("eyeSquint" + nm, s0)
        squint = EYE_SQUINT_MM / (F.eye_r[sq] + 0.5)
        out["eyeSquint" + nm] = F.eye_shape(sq, lambda p, up, f, E=F.eye[sq]: p if up else rotate_x(p, E, squint * f))
        del E

    # the jaw
    jaw_open = F.jaw_open()
    out["jawOpen"] = jaw_open
    out["jawForward"] = F.jaw_moved(lambda p: (p[0], p[1], p[2] + JAW_FORWARD_MM))
    for nm, s0 in SIDES:
        s = side("jaw" + nm, s0)
        # the chin (in front of the joint) to the side of sign s
        out["jaw" + nm] = F.jaw_moved(lambda p, s=s: rotate_y(p, F.jaw, s * math.radians(JAW_SIDE_DEG)))

    # the mouth
    zero = (0.0, 0.0, 0.0)

    # the lips to their middle, and back from wherever jawOpen took them; the corners stay
    # where jawOpen puts them (lips sealed over an open jaw stretch down at the corners)
    out["mouthClose"] = F.mouth(lambda p, part, i: zero if part == PART_CORNER else tuple(
        g - j for g, j in zip(F.gap_closure(p, part), jaw_open.get(i, zero))))
    out["mouthFunnel"] = F.mouth(lambda p, part, i: (
        -0.2 * p[0], 2.0 if part == PART_UPPER_LIP else -2.0 if part == PART_LOWER_LIP else 0.0, 4.0))
    out["mouthPucker"] = F.mouth(lambda p, part, i: (
        -0.35 * p[0] + 0.5 * F.gap_closure(p, part)[0], 0.5 * F.gap_closure(p, part)[1], 6.0))
    for nm, s0 in SIDES:
        s = side("mouth" + nm, s0)
        out["mouth" + nm] = F.mouth(lambda p, part, i, s=s: (6.0 * s, 0.0, 0.0))
    for nm, s0 in SIDES:
        s = side("mouthSmile" + nm, s0)
        out["mouthSmile" + nm] = F.mouth(lambda p, part, i, s=s: _scale((4.0 * s, 5.0, -2.0), F.sigma(s, p[0]) ** 2))
        s = side("mouthFrown" + nm, s0)
        out["mouthFrown" + nm] = F.mouth(lambda p, part, i, s=s: _scale((1.0 * s, -5.0, 0.0), F.sigma(s, p[0]) ** 2))
        s = side("mouthDimple" + nm, s0)
        out["mouthDimple" + nm] = F.mouth(lambda p, part, i, s=s: _scale((1.5 * s, 0.0, -4.0), F.sigma(s, p[0]) ** 2))
        s = side("mouthStretch" + nm, s0)
        out["mouthStretch" + nm] = F.mouth(lambda p, part, i, s=s: _scale((5.0 * s, -1.5, -1.0), F.sigma(s, p[0]) ** 2))
        s = side("mouthPress" + nm, s0)
        out["mouthPress" + nm] = F.mouth(lambda p, part, i, s=s: _scale(
            (0.0, 2.0, 0.0), F.sigma(s, p[0]) ** 2 if part == PART_LOWER_LIP else 0.0))
        s = side("mouthLowerDown" + nm, s0)
        out["mouthLowerDown" + nm] = F.mouth(lambda p, part, i, s=s: _scale(
            (0.0, -4.0, 0.0), F.sigma(s, p[0]) * F.lip_profile(p[0]) if part == PART_LOWER_LIP else 0.0))
        s = side("mouthUpperUp" + nm, s0)
        out["mouthUpperUp" + nm] = F.mouth(lambda p, part, i, s=s: _scale(
            (0.0, 4.0, 0.0), F.sigma(s, p[0]) * F.lip_profile(p[0]) if part == PART_UPPER_LIP else 0.0))

    def one_lip(which, d):
        return lambda p, part, i: _scale(d, F.lip_profile(p[0]) if part == which else 0.0)

    out["mouthRollLower"] = F.mouth(one_lip(PART_LOWER_LIP, (0.0, 1.5, -4.0)))
    out["mouthRollUpper"] = F.mouth(one_lip(PART_UPPER_LIP, (0.0, -1.5, -4.0)))
    out["mouthShrugLower"] = F.mouth(one_lip(PART_LOWER_LIP, (0.0, 2.0, 3.0)))
    out["mouthShrugUpper"] = F.mouth(one_lip(PART_UPPER_LIP, (0.0, 1.0, 3.0)))

    # brows, cheeks, nose
    def pt(s, fx, dy):
        p = F.pupil[s]
        return F.surface(p[0] * fx, p[1] + dy)

    def sides_of(name):
        return [(nm, side(name + nm, s0)) for nm, s0 in SIDES]

    for nm, s in sides_of("browDown"):
        out["browDown" + nm] = F.blob([(pt(s, 1.2, 16.0), s)], 20.0, lambda p, s: (-1.0 * s, -4.0, 0.0))
    out["browInnerUp"] = F.blob([(pt(s, 0.45, 15.0), s) for _, s in SIDES], 16.0, lambda p, s: (0.0, 5.0, 0.0))
    for nm, s in sides_of("browOuterUp"):
        out["browOuterUp" + nm] = F.blob([(pt(s, 1.45, 14.0), s)], 16.0, lambda p, s: (0.0, 5.0, 0.0))
    cy = (F.pupil[1.0][1] + F.v[F.corner[1.0]][1]) / 2.0 - 5.0
    out["cheekPuff"] = F.blob([(F.surface(F.pupil[s][0] * 1.15, cy), s) for _, s in SIDES], 25.0,
                              lambda p, s: (4.8 * s, 0.0, 3.6))
    for nm, s in sides_of("cheekSquint"):
        out["cheekSquint" + nm] = F.blob([(pt(s, 1.1, -14.0), s)], 14.0, lambda p, s: (0.0, 3.0, 0.5))
    nose = [i for i in range(F.n) if F.parts[i] == PART_NOSE]
    for nm, s in sides_of("noseSneer"):
        wing = F.v[max(nose, key=lambda i: (s * F.v[i][0], -F.v[i][1]))]
        out["noseSneer" + nm] = F.blob([(wing, s)], 10.0, lambda p, s: (0.0, 3.0, 0.5))

    out["tongueOut"] = tongue_out(F)

    missing = set(ARKIT_52) - set(out)
    if missing or len(out) != 52:
        raise AssertionError("shapes: %s missing, %d built" % (sorted(missing), len(out)))
    return {name: {i: d for i, d in out[name].items() if d != zero} for name in ARKIT_52}


def mirror_map(verts, tol=1e-3):
    """{i: j} with verts[j] the mirror of verts[i] in x within tol mm (rounded keys)."""
    key = {}
    for j, p in enumerate(verts):
        key[(round(p[0] / tol), round(p[1] / tol), round(p[2] / tol))] = j
    out = {}
    for i, p in enumerate(verts):
        j = key.get((round(-p[0] / tol), round(p[1] / tol), round(p[2] / tol)))
        if j is not None:
            out[i] = j
    return out


def mirror_error(sh, mmap):
    """{pair: largest |reflect(Left's d at i) - Right's d at mirror(i)| (mm)} for every
    Left/Right pair; a vertex without a mirror counts as infinite if it moves."""
    out = {}
    for name in ARKIT_52:
        if not name.endswith("Left"):
            continue
        base = name[:-4]
        L, R = sh[name], sh[base + "Right"]
        err = 0.0
        for i in set(L) | {mmap.get(j, -1) for j in R} - {-1}:
            dl = L.get(i, (0.0, 0.0, 0.0))
            j = mmap.get(i)
            if j is None:
                if _norm(dl) > 0.0:
                    err = math.inf
                continue
            dr = R.get(j, (0.0, 0.0, 0.0))
            err = max(err, _norm((-dl[0] - dr[0], dl[1] - dr[1], dl[2] - dr[2])))
        out[base] = err
    return out


def max_move(sh):
    return {name: max((_norm(d) for d in sh[name].values()), default=0.0) for name in ARKIT_52}
