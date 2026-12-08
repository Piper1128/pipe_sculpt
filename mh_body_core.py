"""Marv's body as MakeHuman's mesh carried onto his joints and measures (Marv lab H093).

Pure Python and numpy, no bpy (CLAUDE.md: *_core.py; numpy ships with Blender). The owner,
2026-12-08 19:04:31 UTC, on the card »Skal Marvs krop bygges på MakeHumans net, tilpasset Marvs
mål?«: »Ja, MakeHuman-krop + ICT-hoved«. So the body is MakeHuman's base mesh (CC0,
data/makehuman, cut by tools/mh_reference.py), in three steps:

  1. posed into Marv's rest pose (tools/mh_body.py, in Blender: MakeHuman's own joints as
     bones, bone heat, arms and legs turned into the frontal plane at Marv's angles);
  2. bone_map: each bone's vertices turned onto Marv's bone and stretched along it to his
     length (the girth kept), blended by the heat weights; head and feet scaled whole;
  3. fit_sections: one thin-plate spline, iterated, moving points of sections across the
     limbs and the trunk onto ANSUR's girths (Marv's exterior quantities), the crotch onto
     ANSUR's crotch height, with his joints, the head, the hands and the feet held.

Frame: Marv's (mm, +y up, +z forward, the subject's left at -x); MakeHuman's left is +x, so
x is mirrored and the faces turned.
"""
from __future__ import annotations

import json
import math
import os

import numpy as np

DM_TO_MM = 100.0
REF_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "makehuman")

# step 1 (tools/mh_body.py): MakeHuman's bones, (name, head joint, tail joint, parent)
FINGERS = ("Thumb", "Index", "Middle", "Ring", "Little")   # MakeHuman's finger-1 .. finger-5
PHALANGES = ("Proximal", "Intermediate", "Distal")          # MakeHuman's joints k-1, k-2, k-3


def bones(fingers=True):
    """MakeHuman's bones. fingers (H095): each finger's three phalanges as bones, MakeHuman's
    finger-k-i to finger-k-(i+1) (k-4 is the tip), and the hand to the middle finger's
    knuckle; without them (H093, H094) the hand runs to the middle finger's k-2 and carries
    the fingers whole."""
    B = [("spine", "pelvis", "neck", None), ("head", "neck", "head-2", "spine")]
    for s in "lr":
        B += [(f"clav.{s}", f"{s}-clavicle", f"{s}-shoulder", "spine"),
              (f"uarm.{s}", f"{s}-shoulder", f"{s}-elbow", f"clav.{s}"),
              (f"farm.{s}", f"{s}-elbow", f"{s}-hand", f"uarm.{s}"),
              (f"hand.{s}", f"{s}-hand", f"{s}-finger-3-{1 if fingers else 2}", f"farm.{s}"),
              (f"thigh.{s}", f"{s}-upper-leg", f"{s}-knee", "spine"),
              (f"shin.{s}", f"{s}-knee", f"{s}-ankle", f"thigh.{s}"),
              (f"foot.{s}", f"{s}-ankle", f"{s}-foot-2", f"shin.{s}")]
        if fingers:
            for k in range(1, 6):
                for i in range(1, 4):
                    B.append((f"f{k}{i}.{s}", f"{s}-finger-{k}-{i}", f"{s}-finger-{k}-{i + 1}",
                              f"f{k}{i - 1}.{s}" if i > 1 else f"hand.{s}"))
    return B


BONES = bones()
CLAV_SHARE = 1.0 / 3.0     # assumed: the clavicle takes a third of the arm's lowering
                           # (scapulohumeral rhythm 2:1); MakeHuman's arms hang 40 deg out
SIDE = {"l": "Left", "r": "Right"}   # MakeHuman's l is the subject's left, as Marv's Left

# step 3
STEP_MM = 30.0             # assumed: dense sections this far apart between measured stations
PER_SECTION = 12           # points taken on each limb section (twice that on the trunk)
CROTCH_GAP_MM = 30.0       # assumed: the trunk's lowest section this far over the crotch
CROTCH_R_MM = 40.0         # assumed: the region moved with the crotch's lowest point
THIGH_UNDER_CROTCH_MM = 20.0   # ANSUR (100) thigh circumference: horizontal, at the gluteal furrow
HELD_EVERY = 40            # every 40th vertex of the head, the feet and the hands held
HAND_HELD_MM = 120.0
HEAD_OVER_NECK_MM = 30.0
ITERATIONS = 5
NECK_PER_SECTION = 48     # assumed: points of the neck's section moved onto the head's opening (H094)
NECK_OFFSETS_MM = (0.0,)  # assumed (H094): planes parallel to the junction where the
                          # neck takes the head's own neck's section, so the seam has its slope too
# limb stations: (bone head, bone tail, t along the bone, ANSUR quantity, horizontal cut)
LIMB = [("UpperLeg", "LowerLeg", None, "thigh_circumference", True),
        ("UpperLeg", "LowerLeg", 0.85, "lower_thigh_circumference", False),
        ("LowerLeg", "Foot", 0.30, "calf_circumference", False),
        ("LowerLeg", "Foot", 0.85, "ankle_circumference", False),
        ("UpperArm", "LowerArm", 0.50, "biceps_circumference_flexed", False),
        ("LowerArm", "Hand", 0.25, "forearm_circumference_flexed", False),
        ("LowerArm", "Hand", 0.95, "wrist_circumference", False)]
# assumed: the t of each limb station (ANSUR names landmarks, not fractions of a bone)
TRUNK = [("buttock", "buttock_height", "buttock_circumference", "hip_breadth", "buttock_depth"),
         ("waist", "waist_height", "waist_circumference", "waist_breadth", "waist_depth"),
         ("chest", "chest_height", "chest_circumference", "chest_breadth", "chest_depth")]
# the trunk's section holds C and ANSUR's breadth:depth ratio (assumed: MakeHuman's section
# cannot hold C, B and D at once; B and D are read, not fitted)
DROPPED = ("crotch_height", "buttock_height", "waist_height", "chest_height")


# ---------------------------------------------------------------- reference

def read_obj(path):
    verts, faces = [], []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("v "):
                verts.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("f "):
                faces.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
    return verts, faces


def load_reference(ref_dir=REF_DIR):
    """MakeHuman's body (mm, MakeHuman's frame), its faces and its joints by name."""
    v, f = read_obj(os.path.join(ref_dir, "body.obj"))
    j = json.load(open(os.path.join(ref_dir, "joints.json")))["joints"]
    s = DM_TO_MM
    return [[x * s for x in p] for p in v], f, {k: [x * s for x in p] for k, p in j.items()}


def to_marv(verts, faces, joints, z0):
    """MakeHuman's frame into Marv's: x mirrored, faces turned, z moved by -z0."""
    m = lambda p: [-p[0], p[1], p[2] - z0]
    return [m(p) for p in verts], [g[::-1] for g in faces], {k: m(p) for k, p in joints.items()}


# ---------------------------------------------------------------- small vector helpers

def _sub(a, b): return [a[i] - b[i] for i in range(3)]
def _add(a, b): return [a[i] + b[i] for i in range(3)]
def _mul(a, s): return [x * s for x in a]
def _dot(a, b): return sum(a[i] * b[i] for i in range(3))
def _norm(a): return math.sqrt(_dot(a, a))
def _cross(a, b): return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _rot(u, v):
    """The shortest turn taking unit u to unit v, as a 3x3."""
    c = _dot(u, v)
    k = _cross(u, v)
    s = _norm(k)
    if s < 1e-12:
        return [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    k = _mul(k, 1 / s)
    K = [[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]]
    KK = [[sum(K[i][j] * K[j][l] for j in range(3)) for l in range(3)] for i in range(3)]
    return [[(i == l) + s * K[i][l] + (1 - c) * KK[i][l] for l in range(3)] for i in range(3)]


def _app(M, p): return [sum(M[i][j] * p[j] for j in range(3)) for i in range(3)]


# ---------------------------------------------------------------- step 2: bone by bone

def _piecewise(x, knots):
    """Linear through sorted (src, dst) knots, extended by the end pieces' slopes."""
    for (a, fa), (b, fb) in zip(knots, knots[1:]):
        if x <= b or (a, fa) == knots[-2]:
            if x >= a or (a, fa) == knots[0]:
                return fa + (x - a) * (fb - fa) / (b - a)
    return x


def segment(h, t, h2, t2, knot=None):
    """Points of the bone h->t carried onto h2->t2: turned, stretched along it, girth kept.
    knot (along_src, along_dst): a level along the bone (from h) that lands at along_dst,
    the stretch piecewise linear through it."""
    a = _sub(t, h)
    L = _norm(a)
    u = _mul(a, 1 / L)
    b = _sub(t2, h2)
    L2 = _norm(b)
    R = _rot(u, _mul(b, 1 / L2))
    knots = sorted([(0.0, 0.0), (L, L2)] + ([tuple(knot)] if knot else []))

    def T(p):
        d = _sub(p, h)
        along = _dot(d, u)
        return _add(h2, _app(R, _add(_mul(u, _piecewise(along, knots)), _sub(d, _mul(u, along)))))
    return T


def uniform(h, h2, s):
    return lambda p: _add(h2, _mul(_sub(p, h), s))


def mh_crotch(verts, JP):
    """MakeHuman's crotch: the lowest midline vertex between the hips and the knees."""
    lo, hi = JP["l-knee"][1], JP["l-upper-leg"][1]
    return min((p for p in verts if abs(p[0]) < 3 and lo < p[1] < hi), key=lambda p: p[1])


def _along(p, h, t):
    a = _sub(t, h)
    return _dot(_sub(p, h), _mul(a, 1 / _norm(a)))


def marv_tip(MJ, S, F, JP, s, k):
    """Marv's fingertip, which mv-cli does not give: past his distal joint along the
    intermediate-to-distal direction, by MakeHuman's distal length scaled as the two
    middle phalanges (assumed, H095)."""
    a, b = MJ[f"{S}{F}Intermediate"], MJ[f"{S}{F}Distal"]
    d = _sub(b, a)
    mh_mid = _norm(_sub(JP[f"{s}-finger-{k}-3"], JP[f"{s}-finger-{k}-2"]))
    mh_dist = _norm(_sub(JP[f"{s}-finger-{k}-4"], JP[f"{s}-finger-{k}-3"]))
    return _add(b, _mul(d, mh_dist / mh_mid))


def bone_map(verts, weights, JP, MJ, foot_length, crotch_y=None, head_shift=None):
    """MakeHuman's posed body (Marv's frame) onto Marv's joints MJ: one carrier per bone,
    blended by the vertex's weights. crotch_y: Marv's crotch height; the spine's and the
    thighs' stretch then carry MakeHuman's crotch level there (MakeHuman's crotch lies 91 mm
    under its hip joints, Marv's 58 mm under his: H093). Returns the new vertices and the
    feet's MakeHuman heel-to-toe lengths."""
    mid = lambda a, b: _mul(_add(a, b), 0.5)
    hips = mid(JP["l-upper-leg"], JP["r-upper-leg"])
    c_mh = mh_crotch(verts, JP) if crotch_y is not None else None
    c_mv = [0.0, crotch_y, 0.0] if crotch_y is not None else None
    knot = lambda h, t, h2, t2: (_along(c_mh, h, t), _along(c_mv, h2, t2)) if c_mh else None
    T = {"spine": segment(hips, JP["neck"], MJ["Hips"], MJ["Neck"],
                          knot(hips, JP["neck"], MJ["Hips"], MJ["Neck"]))}
    s_body = (MJ["Neck"][1] - MJ["Hips"][1]) / (JP["neck"][1] - hips[1])
    # head_shift (H094): the head's carrier moved so MakeHuman's neck meets the head's opening;
    # the neck between, weighted to head and spine, leans by its share
    hs = head_shift if head_shift is not None else [0.0, 0.0, 0.0]
    T["head"] = uniform(JP["neck"], _add(MJ["Neck"], list(hs)), s_body)
    heel = {}
    for s, S in SIDE.items():
        cl = JP[f"{s}-clavicle"]
        # the clavicle from where the spine carries its head (so the two agree at the sternum;
        # Marv's Shoulder joint lies on the midline) to his upper arm
        T[f"clav.{s}"] = segment(cl, JP[f"{s}-shoulder"], T["spine"](cl), MJ[f"{S}UpperArm"])
        T[f"uarm.{s}"] = segment(JP[f"{s}-shoulder"], JP[f"{s}-elbow"], MJ[f"{S}UpperArm"], MJ[f"{S}LowerArm"])
        T[f"farm.{s}"] = segment(JP[f"{s}-elbow"], JP[f"{s}-hand"], MJ[f"{S}LowerArm"], MJ[f"{S}Hand"])
        if any(f"f11.{s}" in w for w in weights):
            # H095: the palm to the middle knuckle, each phalanx onto Marv's
            T[f"hand.{s}"] = segment(JP[f"{s}-hand"], JP[f"{s}-finger-3-1"], MJ[f"{S}Hand"],
                                     MJ[f"{S}MiddleProximal"])
            for k, F in enumerate(FINGERS, start=1):
                ends = [MJ[f"{S}{F}{p}"] for p in PHALANGES] + [marv_tip(MJ, S, F, JP, s, k)]
                for i in range(1, 4):
                    T[f"f{k}{i}.{s}"] = segment(JP[f"{s}-finger-{k}-{i}"], JP[f"{s}-finger-{k}-{i + 1}"],
                                                ends[i - 1], ends[i])
        else:
            T[f"hand.{s}"] = segment(JP[f"{s}-hand"], JP[f"{s}-finger-3-2"], MJ[f"{S}Hand"],
                                     MJ[f"{S}MiddleIntermediate"])
        th = (JP[f"{s}-upper-leg"], JP[f"{s}-knee"], MJ[f"{S}UpperLeg"], MJ[f"{S}LowerLeg"])
        T[f"thigh.{s}"] = segment(*th, knot(*th))
        T[f"shin.{s}"] = segment(JP[f"{s}-knee"], JP[f"{s}-ankle"], MJ[f"{S}LowerLeg"], MJ[f"{S}Foot"])
        fv = [p for p, w in zip(verts, weights) if w.get(f"foot.{s}", 0) > 0.5]
        L = max(p[2] for p in fv) - min(p[2] for p in fv)
        T[f"foot.{s}"] = uniform(JP[f"{s}-ankle"], MJ[f"{S}Foot"], foot_length / L)
        heel[S] = L
    out = []
    for p, w in zip(verts, weights):
        tot = sum(w.values())
        q = [0.0, 0.0, 0.0]
        for b, x in w.items():
            q = _add(q, _mul(T[b](p), x / tot))
        out.append(q)
    return out, heel


# ---------------------------------------------------------------- sections

def _cut(V, F, p0, n):
    d = (V - p0) @ n
    segs = []
    for f in F:
        pts = []
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]
            if (d[a] > 0) != (d[b] > 0):
                t = d[a] / (d[a] - d[b])
                pts.append(V[a] + t * (V[b] - V[a]))
        if len(pts) == 2:
            segs.append(pts)
    return segs


def _components(segs):
    key = lambda p: tuple(round(float(x), 4) for x in p)
    adj = {}
    for a, b in segs:
        adj.setdefault(key(a), []).append(key(b))
        adj.setdefault(key(b), []).append(key(a))
    seen, comps = set(), []
    for s in adj:
        if s in seen:
            continue
        st, c = [s], []
        while st:
            v = st.pop()
            if v in seen:
                continue
            seen.add(v)
            c.append(v)
            st += adj[v]
        comps.append(c)
    return comps


def frame(n):
    n = np.asarray(n, float) / np.linalg.norm(n)
    a = np.array([1.0, 0, 0]) if abs(n[0]) < 0.9 else np.array([0, 1.0, 0])
    u = np.cross(a, n)
    u /= np.linalg.norm(u)
    return u, np.cross(n, u)


def _hull(P):
    P = sorted(set(P))
    if len(P) < 3:
        return P
    cr = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in P:
        while len(lo) >= 2 and cr(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(P):
        while len(up) >= 2 and cr(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]


def section(V, F, p0, n):
    """The plane's cut nearest p0, as a tape reads it: the convex hull's perimeter, its
    extent in x and z (for a horizontal cut: breadth, depth) and its points; None if the
    plane misses the mesh."""
    p0 = np.asarray(p0, float)
    n = np.asarray(n, float)
    comps = _components(_cut(V, F, p0, n))
    if not comps:
        return None
    c = np.array(min(comps, key=lambda c: min(math.dist(q, p0) for q in c)))
    u, v = frame(n)
    H = _hull([(float(q @ u), float(q @ v)) for q in c])
    per = sum(math.dist(H[i], H[(i + 1) % len(H)]) for i in range(len(H)))
    return {"perimeter": per, "breadth": float(np.ptp(c[:, 0])), "depth": float(np.ptp(c[:, 2])), "points": c}


def _sample(P, n, u, v):
    """n points of a cut, evenly by angle about its centre."""
    C = P.mean(0)
    ang = np.arctan2((P - C) @ v, (P - C) @ u)
    out = []
    for k in range(n):
        a = -math.pi + 2 * math.pi * k / n
        out.append(P[np.argmin(np.abs(np.angle(np.exp(1j * (ang - a)))))])
    return np.array(out), C


# ---------------------------------------------------------------- step 3: the girths

def targets(quantities, pose_drop):
    """Marv's exterior quantities by name, the trunk's heights lowered by pose_drop (the
    posed body stands that much lower than ANSUR's standing subject)."""
    Q = {q["name"]: q["value"] for q in quantities}
    for k in DROPPED:
        Q[k] -= pose_drop
    return Q


def limb_stations(MJ, Q):
    """(head joint, tail joint, t, quantity, horizontal) for both sides."""
    out = []
    for S in ("Left", "Right"):
        for a, b, t, q, horiz in LIMB:
            a_, b_ = MJ[S + a], MJ[S + b]
            if t is None:  # the thigh: under the crotch, on Marv's thigh bone
                t = (a_[1] - (Q["crotch_height"] - THIGH_UNDER_CROTCH_MM)) / (a_[1] - b_[1])
            out.append((S + a, S + b, t, q, horiz))
    return out


def crotch_point(V, Q):
    """The lowest midline point between the legs, near ANSUR's crotch height."""
    h = Q["crotch_height"]
    m = (np.abs(V[:, 0]) < 3) & (V[:, 1] > h - 200) & (V[:, 1] < h + 150)
    idx = np.where(m)[0]
    return V[idx[np.argmin(V[idx, 1])]]


def measure(V, F, MJ, Q):
    """Every station's section against its target: limbs {(joint, quantity): (mesh, ANSUR)},
    trunk {name: {C, B, D: (mesh, ANSUR)}}, crotch (mesh, ANSUR)."""
    V = np.asarray(V, float)
    J = {k: np.asarray(p, float) for k, p in MJ.items()}
    limbs = {}
    for a, b, t, q, horiz in limb_stations(MJ, Q):
        p = J[a] + t * (J[b] - J[a])
        s = section(V, F, p, [0, 1.0, 0] if horiz else J[b] - J[a])
        limbs[(a, q)] = (s["perimeter"], Q[q])
    trunk = {}
    for nm, hk, ck, bk, dk in TRUNK:
        s = section(V, F, [0, Q[hk], 0], [0, 1.0, 0])
        trunk[nm] = {"C": (s["perimeter"], Q[ck]), "B": (s["breadth"], Q[bk]), "D": (s["depth"], Q[dk])}
    return {"limbs": limbs, "trunk": trunk, "crotch": (float(crotch_point(V, Q)[1]), Q["crotch_height"])}


def worst_girth(m):
    """The largest |mesh/ANSUR - 1| over the limbs' girths and the trunk's C."""
    r = [abs(x / y - 1) for x, y in m["limbs"].values()]
    r += [abs(d["C"][0] / d["C"][1] - 1) for d in m["trunk"].values()]
    return max(r)


def _pairs(V, F, MJ, Q, per, dense, crotch_r):
    J = {k: np.asarray(p, float) for k, p in MJ.items()}
    pairs = []
    by_bone = {}
    for a, b, t, q, horiz in limb_stations(MJ, Q):
        p = J[a] + t * (J[b] - J[a])
        s = section(V, F, p, [0, 1.0, 0] if horiz else J[b] - J[a])
        by_bone.setdefault((a, b), []).append((t, Q[q] / s["perimeter"], horiz))
    for (a, b), st in by_bone.items():
        st.sort()
        L = np.linalg.norm(J[b] - J[a])
        t0, t1 = st[0][0], st[-1][0]
        if len(st) == 1:  # one station on the bone: a band around it
            t0, t1 = max(0.25, t0 - 0.2), min(0.75, t0 + 0.2)
        ts = list(np.arange(t0, t1 + 1e-9, STEP_MM / L)) if dense and t1 > t0 else [x for x, _, _ in st]
        for t in ts:
            if len(st) == 1:
                k = st[0][1]
            else:
                j = max([i for i in range(len(st)) if st[i][0] <= t + 1e-9] or [0])
                j = min(j, len(st) - 2)
                (ta, ka, _), (tb, kb, _) = st[j], st[j + 1]
                k = ka + (kb - ka) * (t - ta) / (tb - ta)
            horiz = abs(t - st[0][0]) < 1e-9 and st[0][2]
            n = np.array([0, 1.0, 0]) if horiz else J[b] - J[a]
            s = section(V, F, J[a] + t * (J[b] - J[a]), n)
            if s is None:
                continue
            u, v = frame(n)
            P, C = _sample(s["points"], per, u, v)
            pairs += [(x, C + (x - C) * k) for x in P]
    fac = []
    for nm, hk, ck, bk, dk in TRUNK:
        h = Q[hk]
        s = section(V, F, [0, h, 0], [0, 1.0, 0])
        k = Q[ck] / s["perimeter"]
        r = math.sqrt((Q[bk] / Q[dk]) / (s["breadth"] / s["depth"]))
        fac.append((h, k * r, k / r))
    if dense:  # under the buttock its factors are held down to just over the crotch
        lo = Q["crotch_height"] + CROTCH_GAP_MM
        hs = list(np.arange(fac[0][0] - STEP_MM, lo - 1e-9, -STEP_MM))[::-1] + \
            list(np.arange(fac[0][0], fac[-1][0] + 1e-9, STEP_MM))
    else:
        hs = [h for h, _, _ in fac]
    for h in hs:
        hw = max(h, fac[0][0])
        j = min(max([i for i in range(len(fac)) if fac[i][0] <= hw + 1e-9] or [0]), len(fac) - 2)
        (ha, xa, za), (hb, xb, zb) = fac[j], fac[j + 1]
        w = (hw - ha) / (hb - ha)
        sc = np.array([xa + w * (xb - xa), 1.0, za + w * (zb - za)])
        s = section(V, F, [0, h, 0], [0, 1.0, 0])
        P0 = s["points"]
        C = np.array([0.0, h, (P0[:, 2].max() + P0[:, 2].min()) / 2])
        P, _ = _sample(P0, 2 * per, np.array([1.0, 0, 0]), np.array([0, 0, 1.0]))
        pairs += [(x, C + (x - C) * sc) for x in P]
    lo = crotch_point(V, Q)
    dy = Q["crotch_height"] - lo[1]
    if crotch_r > 0:  # the crotch region moves with its lowest point (one point alone spikes)
        near = np.linalg.norm((V - lo) * [1, 1, 0.5], axis=1) < crotch_r
        pairs += [(p, p + [0, dy, 0]) for p in V[near][::4]]
    else:
        pairs.append((lo, lo + [0, dy, 0]))
    return pairs


def junction_plane(neck):
    """marv.face/1's junction plane: through the throat and the nape, holding the x axis
    (as face_ict_core.neck_opening); the normal points up."""
    T, B = neck["throat"], neck["nape"]
    n = np.array([0.0, -(B[2] - T[2]), B[1] - T[1]])
    if n[1] < 0:
        n = -n
    return np.asarray(T, float), n / np.linalg.norm(n)


def neck_ring(verts, faces, p0, n):
    """The head's neck where the junction plane (p0, n) cuts it, ordered by angle about its
    centre in the plane. The head must reach under the plane (tools/ict_head.py --neck
    --neck-cut-only --neck-offset < 0)."""
    s = section(np.asarray(verts, float), faces, p0, n)
    R = s["points"]
    u, v = frame(n)
    C = R.mean(0)
    return R[np.argsort(np.arctan2((R - C) @ v, (R - C) @ u))]


def _on_polygon(R, C, u, v, a):
    """Where the ray from C at angle a (in the plane u, v) meets the closed polygon R."""
    d = math.cos(a) * u + math.sin(a) * v
    best = None
    for i in range(len(R)):
        p, q = R[i] - C, R[(i + 1) % len(R)] - C
        # solve t*d = p + s*(q - p) in the plane's coordinates
        M = np.array([[d @ u, -(q - p) @ u], [d @ v, -(q - p) @ v]])
        if abs(np.linalg.det(M)) < 1e-12:
            continue
        t, s_ = np.linalg.solve(M, np.array([p @ u, p @ v]))
        if t > 0 and -1e-9 <= s_ <= 1 + 1e-9 and (best is None or t < best):
            best = t
    return C + best * d


def _neck_pairs(V, F, ring, p0, n, per, front_only=False):
    """H094: MakeHuman's neck, cut by the junction plane, onto the head's opening: each
    point of the section to where the ray from the opening's centre at the point's angle
    (about the section's own centre) meets the opening."""
    n = np.asarray(n, float) / np.linalg.norm(n)
    s = section(V, F, p0, n)
    u, v = frame(n)
    P, C = _sample(s["points"], NECK_PER_SECTION, u, v)
    Cr = ring.mean(0)
    if front_only:  # under the plane the back is MakeHuman's trapezius, not its neck
        P = [x for x in P if x[2] > C[2]]
    return [(x, _on_polygon(ring, Cr, u, v, math.atan2((x - C) @ v, (x - C) @ u))) for x in P]


def neck_offset(V, F, ring, p0, n):
    """The head's opening's centre less the centre of the body's section in the junction
    plane (mm): how far MakeHuman's neck stands off the head's (H094)."""
    n = np.asarray(n, float) / np.linalg.norm(n)
    P = section(np.asarray(V, float), F, p0, n)["points"]
    return (ring.mean(0) - P.mean(0)).tolist()


def neck_gap(V, F, ring, p0, n):
    """The largest and median distance from the body's section in the junction plane to the
    head's opening (mm): the seam's width before it is bridged."""
    n = np.asarray(n, float) / np.linalg.norm(n)
    P = section(np.asarray(V, float), F, p0, n)["points"]
    A, B = ring, np.roll(ring, -1, axis=0)       # the opening's edges
    D = B - A
    t = np.clip(((P[:, None] - A[None]) * D[None]).sum(2) / np.maximum((D * D).sum(1), 1e-12)[None], 0, 1)
    d = np.linalg.norm(P[:, None] - (A[None] + t[..., None] * D[None]), axis=2).min(1)
    return float(d.max()), float(np.median(d))


def _held(V, MJ, head=True):
    """Marv's joints, and every HELD_EVERY-th vertex of the head (over the neck; head=False:
    neither the head nor the joints above the neck), the feet (under the ankle) and the hands
    (within HAND_HELD_MM of the wrist, under it)."""
    top = MJ["Neck"][1] + HEAD_OVER_NECK_MM
    H = [np.asarray(p, float) for p in MJ.values() if head or p[1] <= MJ["Neck"][1]]
    ys = V[:, 1]
    sel = np.where(((ys > top) if head else np.zeros(len(V), bool)) | (ys < MJ["LeftFoot"][1] - 10))[0][::HELD_EVERY]
    for S in ("Left", "Right"):
        hd = np.asarray(MJ[f"{S}Hand"], float)
        d = np.linalg.norm(V - hd, axis=1)
        sel = np.concatenate([sel, np.where((d < HAND_HELD_MM) & (ys < hd[1]))[0][::HELD_EVERY]])
    return H + [V[i] for i in sel]


def thin_plate(src, dst):
    """A 3D thin-plate spline (kernel |r|, as face_core.thin_plate) taking src onto dst
    exactly; numpy's solver, as the trunk's sections give a thousand points."""
    S = np.asarray(src, float)
    n = len(S)
    A = np.zeros((n + 4, n + 4))
    A[:n, :n] = np.linalg.norm(S[:, None, :] - S[None, :, :], axis=2)
    A[:n, n:] = np.hstack([np.ones((n, 1)), S])
    A[n:, :n] = A[:n, n:].T
    B = np.zeros((n + 4, 3))
    B[:n] = np.asarray(dst, float)
    c = np.linalg.solve(A, B)

    def f(X):
        X = np.asarray(X, float)
        out = np.empty_like(X)
        for i in range(0, len(X), 2000):
            x = X[i:i + 2000]
            out[i:i + 2000] = np.linalg.norm(x[:, None, :] - S[None, :, :], axis=2) @ c[:n] + \
                np.hstack([np.ones((len(x), 1)), x]) @ c[n:]
        return out
    return f


def fit_sections(verts, faces, MJ, Q, iterations=ITERATIONS, per=PER_SECTION, dense=True, crotch_r=CROTCH_R_MM,
                 log=None, neck=None):
    """Step 3. Returns the vertices and, per round, the worst girth's |mesh/ANSUR - 1|.
    neck (H094): (head verts, head faces, p0, n), the head reaching under the junction plane
    (p0, n): the neck's sections at NECK_OFFSETS_MM from the plane go onto the head's own there,
    and MakeHuman's head is not held (it is cut away)."""
    V = np.asarray(verts, float)
    rounds = []
    for it in range(iterations):
        rounds.append(worst_girth(measure(V, faces, MJ, Q)))
        pairs = _pairs(V, faces, MJ, Q, per, dense, crotch_r)
        if neck is not None:
            head_v, head_f, p0, n = neck
            for off in NECK_OFFSETS_MM:
                q = p0 + off * n
                pairs += _neck_pairs(V, faces, neck_ring(head_v, head_f, q, n), q, n, per, front_only=off < 0)
        H = _held(V, MJ, head=neck is None)
        keep = {}
        for p, q in [(p, q) for p, q in pairs] + [(h, h) for h in H]:
            keep.setdefault(tuple(np.round(p, 3)), (p, q))  # a point twice makes the system singular
        f = thin_plate([a for a, _ in keep.values()], [b for _, b in keep.values()])
        W = f(V)
        if log:
            log("round %d: worst girth %.2f %%, %d points, largest move %.1f mm"
                % (it, 100 * rounds[-1], len(keep), np.linalg.norm(W - V, axis=1).max()))
        V = W
    rounds.append(worst_girth(measure(V, faces, MJ, Q)))
    return V.tolist(), rounds


# ---------------------------------------------------------------- the mesh

def marv_groups(verts, faces, joints):
    """Each face's Marv bone, for the OBJ's `g` groups (marv_import_core reads a vertex's bone
    from its faces' groups; with HEAT weights only GTR Tags use it): the bone whose segment
    is nearest the face's centre. A bone's segment runs from its joint to its tail, else to
    its children's mean, else it is the joint alone. joints: mv-cli's joints list."""
    J = {j["name"]: j for j in joints}
    kids = {}
    for j in joints:
        if j.get("parent"):
            kids.setdefault(j["parent"], []).append(j["center"])
    names, A, B = [], [], []
    for n, j in J.items():
        t = j.get("tail") or ([sum(c[k] for c in kids[n]) / len(kids[n]) for k in range(3)] if n in kids else j["center"])
        names.append(n)
        A.append(j["center"])
        B.append(t)
    A, B = np.asarray(A, float), np.asarray(B, float)
    D = B - A
    L2 = np.maximum((D * D).sum(1), 1e-12)
    V = np.asarray(verts, float)
    C = np.array([V[f].mean(0) for f in faces])
    out = []
    for i in range(0, len(C), 2000):
        c = C[i:i + 2000, None, :]
        t = np.clip(((c - A) * D).sum(2) / L2, 0.0, 1.0)
        d = np.linalg.norm(c - (A + t[..., None] * D), axis=2)
        out += [names[k] for k in d.argmin(1)]
    return out



def edge_use(faces):
    """{edge: faces using it} and the edges used in the same direction twice (turned faces)."""
    use, dirs = {}, {}
    for f in faces:
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]
            use[tuple(sorted((a, b)))] = use.get(tuple(sorted((a, b))), 0) + 1
            dirs[(a, b)] = dirs.get((a, b), 0) + 1
    return use, sum(1 for c in dirs.values() if c > 1)


def topology(faces):
    use, inconsistent = edge_use(faces)
    return {"faces": len(faces), "borders": sum(1 for c in use.values() if c == 1),
            "non_manifold": sum(1 for c in use.values() if c > 2), "inconsistent_edges": inconsistent}
