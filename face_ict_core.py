"""The head as ICT-FaceKit's mesh carried onto Marv's measures (Marv lab H091).

Pure Python, no bpy (CLAUDE.md: *_core.py). The owner, 2026-12-08 17:04:13 UTC, on the card
»Hvilket net skal Marvs ansigt bygges på fremover?«: »ICTs net, tilpasset Marvs mål«. So the
head is ICT's neutral face and head (MIT, data/ict_facekit, cut by tools/ict_reference.py),
moved by one thin-plate spline from points on ICT onto Marv's landmarks (marv.face/1), with:

  1. pairs: H086's seven (vertex, menton, sellion, pupils, zygia), the cranium's rear and
     widest points, the nape, the chin-neck corner, each ear's rim, top and lobe; each ICT
     point is picked by a rule (PICK_RULES; every rule assumed, H091 development notes in
     /mnt/project-files/marv-ansigt/h091-udvikling/);
  2. the eye holes' rims onto Marv's eyeballs (ICT's are 30 mm across, Marv's 24): each rim
     vertex onto the eyeball's sphere plus EYE_CLEAR_MM, on the ray from its centre; skin the
     spline puts inside an eyeball goes onto it as a further pair (EYE_SPLINE_ROUNDS);
  3. the cranium scaled about the head's axis in x and z, above Marv's girth plane by the
     factor that brings the section there to head circumference (46), fading to 1 over
     CRANIUM_RAMP_MM below it.

Frame: Marv's (mm, +y up, +z forward, the subject's left at -x); face_ref_core.load_reference
mirrors ICT into it.
"""
from __future__ import annotations

import math

import face_core as fc
import face_ref_core as fr

EYE_CLEAR_MM = 0.5         # = face_core.LID_GAP_MM: the lids keep this far off the eyeball
EYE_SPLINE_ROUNDS = 4
CRANIUM_RAMP_MM = 30.0     # assumed: the cranium's scale fades to 1 over this height below the girth plane
CRANIUM_FRONT_MM = 20.0    # assumed: and to 1 from this far behind the pupils forward ...
CRANIUM_FRONT_RAMP_MM = 40.0   # ... over this depth: the face keeps its landmarks
SKULL_SIDE_AT_EAR = 74.1   # ICT's head side at the ear, y 0, z 15-30 (read 2026-12-08)
EAR_X_MIN = 80.0           # assumed: ICT's ear is what stands out beyond x 80 (ear.png, 2026-12-08)
MID = 0.05
EAR_INNER_MM = 27.0        # assumed: ICT's ear and its root scale whole within this of the ear's centre ...
EAR_OUTER_MM = 36.0        # ... fading to unscaled at this distance (the zygia lie 37 mm off)
DOME = [(e, a) for e in (30.0, 60.0) for a in (45.0, 90.0, 135.0, 180.0, -135.0, -90.0, -45.0)] + [(60.0, 0.0)]
# assumed: directions (elevation, azimuth from the front) where the cranium above the girth
# plane is pinned to Marv's half-ellipsoid; the forehead below 60 degrees stays ICT's


HEAD_VERTS = 11248         # ICT's face and head; the mouth socket's own vertices follow (H092)
HEAD_POLYS = 11144         # and its polygons: Marv's measures are taken on these (a section
                           # through the mouth would add the socket's inside)
REF_OBJ = "face_head_mouth.obj"


# H098: ICT-FaceKit's 53 expressions (FaceXModel/<name>.obj, MIT) named as ARKit's but with
# _L/_R; browInnerUp and cheekPuff split in two (ICT's readme). ARKit's tongueOut has none.
_PAIRED = ("browDown", "browInnerUp", "browOuterUp", "cheekPuff", "cheekSquint", "eyeBlink",
           "eyeLookDown", "eyeLookIn", "eyeLookOut", "eyeLookUp", "eyeSquint", "eyeWide",
           "mouthDimple", "mouthFrown", "mouthLowerDown", "mouthPress", "mouthSmile",
           "mouthStretch", "mouthUpperUp", "noseSneer")
_SINGLE = ("jawForward", "jawLeft", "jawRight", "jawOpen", "mouthClose", "mouthFunnel",
           "mouthLeft", "mouthRight", "mouthPucker", "mouthRollLower", "mouthRollUpper",
           "mouthShrugLower", "mouthShrugUpper")
ICT_EXPRESSIONS = tuple(f"{n}_{s}" for n in _PAIRED for s in "LR") + _SINGLE
ICT_WHOLE = ("browInnerUp", "cheekPuff")   # ARKit's one shape = ICT's _L + _R


def arkit_from_ict(deltas):
    """{ICT name: {vertex: (dx, dy, dz)}} -> {ARKit name: ...}: X_L -> XLeft (the subject's
    left, as both name it), X_R -> XRight, ICT_WHOLE's halves summed. tongueOut is not made."""
    out = {}
    for name, d in deltas.items():
        base, _, side = name.rpartition("_")
        if base in ICT_WHOLE:
            acc = out.setdefault(base, {})
            for v, x in d.items():
                y = acc.get(v, (0.0, 0.0, 0.0))
                acc[v] = tuple(y[k] + x[k] for k in range(3))
        elif side in ("L", "R") and base in _PAIRED:
            out[base + ("Left" if side == "L" else "Right")] = dict(d)
        else:
            out[name] = dict(d)
    return out


EXPR_NECK_FADE_RINGS = 12   # H099 refuted (folds the throat 6-8 rings up; not used by default). assumed (H099 development, male: 3/6 rings fold the throat at jawOpen, 20 cuts
                            # the chin's drop 7 %): an expression's move fades to 0 at the neck opening


def fade_at_opening(n, faces, opening, deltas, rings=EXPR_NECK_FADE_RINGS):
    """H099: {name: {vertex: (dx, dy, dz)}} with each move scaled by a smoothstep of its ring
    from the neck opening (0 on the opening, 1 from `rings` rings on): the ring sewn to the
    body stays where the body's side of the seam is. ICT's neck is part of its face and its
    expressions move the throat (H098: jawOpen 17.6 mm on the opening)."""
    if rings <= 0:
        return {nm: dict(d) for nm, d in deltas.items()}
    ring = fr.ring_distance(fr._adjacency(n, faces), opening, rings)
    out = {}
    for nm, d in deltas.items():
        dd = {}
        for v, x in d.items():
            t = min(1.0, ring.get(v, rings) / rings)
            w = t * t * (3.0 - 2.0 * t)
            if w > 0.0:
                dd[v] = tuple(w * c for c in x)
        out[nm] = dd
    return out


def _pick(V, pred, key):
    return max((i for i, p in enumerate(V[:HEAD_VERTS]) if pred(p)), key=lambda i: key(V[i]))


def picks(ref):
    """{name: ICT vertex id} for the pairs beyond H086's seven (rules assumed, H091)."""
    V = ref["verts"]
    mid = lambda p: abs(p[0]) < MID
    out = {
        "back": _pick(V, lambda p: mid(p) and p[1] > 0, lambda p: -p[2]),
        "nape": _pick(V, lambda p: mid(p) and p[2] < 0 and -100 < p[1] < 0, lambda p: p[2]),
    }
    # the chin-neck corner: the midline point under the chin farthest outside the chord from
    # the menton to the neck's front hollow (the hollow itself lies 67 mm under the menton,
    # Marv's throat 9 mm: paired with it, (14) came out 46 % long)
    me = ref["landmarks"]["menton"]
    hol = V[_pick(V, lambda p: mid(p) and p[2] > 0 and -170 < p[1] < -85, lambda p: -p[2])]
    dy, dz = hol[1] - me[1], hol[2] - me[2]
    n = math.hypot(dy, dz)
    out["throat"] = max((i for i, p in enumerate(V[:HEAD_VERTS]) if mid(p) and hol[1] < p[1] < me[1] and p[2] > 0),
                        key=lambda i: -((V[i][1] - me[1]) * dz - (V[i][2] - me[2]) * dy) / n)
    for side, s in (("right", 1.0), ("left", -1.0)):
        ear = lambda p, s=s: s * p[0] > EAR_X_MIN and abs(p[1] - 8.0) < 40.0 and abs(p[2]) < 25.0
        out["ear_rim_" + side] = _pick(V, lambda p, s=s: s * p[0] > 0 and -60 < p[1] < 60 and -70 < p[2] < 20,
                                       lambda p, s=s: s * p[0])
        out["ear_top_" + side] = _pick(V, ear, lambda p: p[1])
        out["ear_bottom_" + side] = _pick(V, ear, lambda p: -p[1])
        out["eurion_" + side] = _pick(V, lambda p, s=s: s * p[0] > 0 and p[1] > 40, lambda p, s=s: s * p[0])
    # the dome: ICT's vertex whose direction from its cranium's centre, in units of its own
    # half-axes (eurion x, crown height, rear depth), is nearest each DOME direction
    yc = V[out["eurion_right"]][1]
    ax, ay, az = abs(V[out["eurion_right"]][0]), max(p[1] for p in V) - yc, -V[out["back"]][2]
    for e, a in DOME:
        d = _dir(e, a)
        out["dome_%g_%g" % (e, a)] = max(
            (i for i, p in enumerate(V[:HEAD_VERTS]) if p[1] > yc),
            key=lambda i: _cos([V[i][0] / ax, (V[i][1] - yc) / ay, V[i][2] / az], d))
    return out


def _dir(e, a):
    e, a = math.radians(e), math.radians(a)
    return [math.cos(e) * math.sin(a), math.sin(e), math.cos(e) * math.cos(a)]


def _cos(u, v):
    return sum(x * y for x, y in zip(u, v)) / (math.sqrt(sum(x * x for x in u)) * math.sqrt(sum(y * y for y in v)))


def targets(face, ref, ids):
    """Marv's point for each pair."""
    t = fc.face_targets(face)
    out = {k: list(t[k]) for k in fr.REF_NAMES}
    cr = face["cranium"]
    out["back"] = list(t["back"])
    out["nape"] = list(face["neck"]["nape"])
    out["throat"] = list(face["neck"]["throat"])
    V = ref["verts"]
    for side, s in (("right", 1.0), ("left", -1.0)):
        # the ear moves whole (ICT's shape kept, scaled by scale_ears): its three points by
        # one offset, the mean of Marv's three less the mean of ICT's (pulled one by one onto
        # Marv's, whose rim stands 13 mm further back, the ear came out pointed, H091 development)
        ks = ("ear_top_" + side, "ear_bottom_" + side, "ear_rim_" + side)
        off = [sum(t[k][j] for k in ks) / 3 - sum(V[ids[k]][j] for k in ks) / 3 for j in range(3)]
        for k in ks:
            out[k] = [V[ids[k]][j] + off[j] for j in range(3)]
        out["eurion_" + side] = [s * cr["semi_x"], cr["girth_y"], 0.0]
    for e, a in DOME:
        d = _dir(e, a)
        out["dome_%g_%g" % (e, a)] = [cr["semi_x"] * d[0], cr["girth_y"] + cr["up"] * d[1], cr["semi_z"] * d[2]]
    return out


def _balls(face):
    j = {x["name"]: x for x in face.get("joints", [])}
    return {h: (j[n]["center"], math.dist(j[n]["center"], j[n]["tail"]) + EYE_CLEAR_MM)
            for h, n in (("eye_hole_left", "LeftEye"), ("eye_hole_right", "RightEye")) if n in j}


def ear_map(V, ids, face):
    """scale_ears' move as a function of a point, its factors read from V (the neutral):
    (p -> p', {side: factor}). H098 moves ICT's expressions by the same map."""
    t = fc.face_targets(face)
    fac, parts = {}, []
    for side, s in (("right", 1.0), ("left", -1.0)):
        top, bot = V[ids["ear_top_" + side]], V[ids["ear_bottom_" + side]]
        k = (t["ear_top_" + side][1] - t["ear_bottom_" + side][1]) / (top[1] - bot[1])
        fac[side] = k
        root = [s * SKULL_SIDE_AT_EAR, (top[1] + bot[1]) / 2, (top[2] + bot[2]) / 2]
        centre = [(top[0] + bot[0] + V[ids["ear_rim_" + side]][0]) / 3, root[1], root[2]]
        parts.append((s, k, root, centre))

    def move(p):
        for s, k, root, centre in parts:
            if s * p[0] <= 0:
                continue
            d = math.dist(p, centre)
            w = min(1.0, max(0.0, (EAR_OUTER_MM - d) / (EAR_OUTER_MM - EAR_INNER_MM)))
            if w > 0.0:
                kk = 1.0 + w * (k - 1.0)
                return [root[j] + kk * (p[j] - root[j]) for j in range(3)]
        return list(p)
    return move, fac


def scale_ears(V, ids, face):
    """ICT's ears scaled whole, before the spline, to Marv's ear length (top to bottom;
    ICT's is 50.6 mm, Marv's male 64.2: pulled by the top alone they came out pointed, H091
    development). About each ear's root on the skull side (x SKULL_SIDE_AT_EAR, the ear's
    mid height and depth); returns (positions, {side: factor})."""
    move, fac = ear_map(V, ids, face)
    return [move(p) for p in V], fac


NECK_FADE_RINGS = 4        # assumed: the opening's move onto Marv's junction ring fades over these rings
CLIP_SNAP_MM = 1.0          # assumed (H092): a kept vertex this close over the junction plane is moved
                            # onto it and is the cut itself, no sliver (ICT's ring 0.87 mm over it
                            # folded at jawOpen); ICT 1598, Marv's throat, lies on the plane


def clip_below(verts, faces, p0, n, which, snap=CLIP_SNAP_MM, carry=None):
    """Faces `which` cut by the plane through p0 with normal n: what lies below goes, a face
    across it keeps its part above with new vertices on its edges (one per edge, shared).
    A vertex of a face in `which` within snap over the plane (or on it) is moved onto it and
    is the cut itself: no edge from it gets a new vertex, and no sliver is left
    between it and the cut. Faces of more than four
    corners are fanned into triangles. Returns (verts, faces, the opening as loops of
    vertices on the plane, each walked opposite to the kept faces). carry (H098): lists of
    positions aligned with verts (expressions); a snapped vertex keeps its offset, a new one
    is placed at its edge's same fraction; extended in place."""
    d = [sum(n[k] * (q[k] - p0[k]) for k in range(3)) for q in verts]
    verts = [list(q) for q in verts]
    nn = math.sqrt(sum(x * x for x in n))
    which = set(which)
    for v in {v for fi in which for v in faces[fi]}:
        if 0.0 < d[v] <= snap * nn or abs(d[v]) <= 1e-9 * nn:
            sh = [- d[v] * n[k] / (nn * nn) for k in range(3)]
            verts[v] = [verts[v][k] + sh[k] for k in range(3)]
            for c in carry or ():
                c[v] = [c[v][k] + sh[k] for k in range(3)]
            d[v] = 0.0
    cut_v = {}
    out = []

    def on_edge(a, b):
        key = (min(a, b), max(a, b))
        if key not in cut_v:
            t = d[a] / (d[a] - d[b])
            verts.append([verts[a][k] + t * (verts[b][k] - verts[a][k]) for k in range(3)])
            for c in carry or ():
                c.append([c[a][k] + t * (c[b][k] - c[a][k]) for k in range(3)])
            cut_v[key] = len(verts) - 1
        return cut_v[key]

    for fi, f in enumerate(faces):
        if fi not in which or all(d[v] >= 0.0 for v in f):
            out.append(list(f))
            continue
        if all(d[v] <= 0.0 for v in f):
            continue
        poly = []
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]
            if d[a] >= 0.0:
                poly.append(a)
            if (d[a] > 0.0 and d[b] < 0.0) or (d[a] < 0.0 and d[b] > 0.0):
                poly.append(on_edge(a, b))
        if len(poly) <= 4:
            out.append(poly)
        else:
            out += [[poly[0], poly[k], poly[k + 1]] for k in range(1, len(poly) - 1)]
    # the opening: edges used by one kept face, both ends on the plane, that were not a
    # border before (ICT's eye and mouth borders stay out)
    on = {v for v in range(len(d)) if d[v] == 0.0} | set(range(len(d), len(verts)))

    def directed(fs):
        e = {}
        for f in fs:
            for i in range(len(f)):
                e[(f[i], f[(i + 1) % len(f)])] = 1
        return e
    before = directed(faces)
    after = directed(out)
    new_edges = {}
    for (a, b) in after:
        if (b, a) in after or a not in on or b not in on:
            continue
        if (a, b) in before and (b, a) not in before:
            continue
        new_edges[b] = a
    loops, seen = [], set()
    for s0 in new_edges:
        if s0 in seen:
            continue
        lp, v = [], s0
        while v not in seen and v in new_edges:
            seen.add(v)
            lp.append(v)
            v = new_edges[v]
        loops.append(lp)
    return verts, out, loops


def neck_opening(m, face, head_polys, snap=None, onto_frustum=True, offset_mm=0.0, carry=None):
    """The head's neck cut by Marv's junction plane (through throat and nape, holding the x
    axis: face_core.junction_point), its opening moved onto Marv's junction ring at each
    vertex's own angle, the move faded over NECK_FADE_RINGS rings, and the neck run down
    Marv's frustum to a level ring (face_core.extend_neck), as the quad head's (H072-H075).
    ICT's own neck runs on 67 mm under the chin; Marv's throat is the chin-neck corner."""
    neck = face["neck"]
    T, B = neck["throat"], neck["nape"]
    dy, dz = B[1] - T[1], B[2] - T[2]
    n = [0.0, -dz, dy]
    if n[1] < 0.0:
        n = [0.0, dz, -dy]
    snap = CLIP_SNAP_MM if snap is None else snap
    if offset_mm:
        # H094: the cut moved along the plane's normal (up > 0); the seam is bridged between
        # this opening and the body's neck cut at the junction plane itself
        ln = math.sqrt(sum(x * x for x in n))
        T = [T[k] + offset_mm * n[k] / ln for k in range(3)]
    if carry and onto_frustum:
        raise ValueError("expressions are carried only without the frustum's neck (H098)")
    carry = [[list(p) for p in c] for c in carry] if carry else None
    verts, faces, loops = clip_below(m.verts, m.faces, T, n, range(head_polys), snap=snap, carry=carry)
    if len(loops) != 1:
        raise ValueError("the junction plane cuts the head in %d loops" % len(loops))
    loop = loops[0]
    mm = fc.Mesh(verts, faces)
    mm.tags = {k: list(v) for k, v in m.tags.items()}
    mm.tags["neck_opening"] = loop
    remap = mm.compact()
    loop = mm.tags["neck_opening"]
    if carry is not None:
        back = sorted(remap, key=remap.get)
        mm.carried = [[c[o] for o in back] for c in carry]
    if not onto_frustum:
        # H094: the opening as the junction plane cuts ICT's neck, for a body whose own neck
        # meets it there (MakeHuman's, H093); no move onto Marv's frustum, no neck run down it
        return mm, {"opening_vertices": len(loop), "opening_max_move_mm": 0.0, "neck_faces": 0,
                    "neck_rings": 0, "neck_end_y": None, "neck_end": 0}
    moves = {v: [junction_point(neck, mm.verts[v])[k] - mm.verts[v][k] for k in range(3)] for v in loop}
    nb = fr._adjacency(len(mm.verts), mm.faces)
    rd = fr.ring_distance(nb, loop, NECK_FADE_RINGS)
    # each vertex near the opening follows its nearest opening vertex's move, faded by ring
    opening_move = max(math.sqrt(sum(x * x for x in mv)) for mv in moves.values())
    near = {}
    for v, k in rd.items():
        if k == 0:
            continue
        o = min(loop, key=lambda u: math.dist(mm.verts[u], mm.verts[v]))
        near[v] = (o, 1.0 - k / NECK_FADE_RINGS)
    for v in loop:
        mm.verts[v] = [mm.verts[v][k] + moves[v][k] for k in range(3)]
    for v, (o, w) in near.items():
        mm.verts[v] = [mm.verts[v][k] + w * moves[o][k] for k in range(3)]
    n_faces = len(mm.faces)
    end = fc.extend_neck(mm, face)
    return mm, {"opening_vertices": len(loop), "opening_max_move_mm": opening_move,
                "neck_faces": len(mm.faces) - n_faces, "neck_rings": mm.tags["neck_rings"],
                "neck_end_y": fc.neck_end_y(face), "neck_end": len(end)}


def junction_point(neck, p):
    return fc.junction_point(neck, fc.neck_angle(neck, p))


def build(face, ref=None, pairs=True, eyes=True, cranium=True, ears=True, neck=False,
          clip_snap=None, neck_onto_frustum=True, neck_offset_mm=0.0, carry=None):
    """(verts, faces, report). pairs=False keeps H086's seven alone, eyes=False leaves the
    eye rims where the spline puts them, cranium=False skips the scale (the controls).
    carry (H098): {name: positions aligned with the reference's (an expression of ICT's)},
    moved by the same ears, spline, cranium and neck cut; the report's "carried" holds
    them aligned with the returned verts."""
    ref = ref or fr.load_reference(obj=REF_OBJ)
    ids = picks(ref)
    ear_move, _ = ear_map(ref["verts"], ids, face) if ears else (None, {})
    V, ear_k = scale_ears(ref["verts"], ids, face) if ears else (ref["verts"], {})
    tg = targets(face, {**ref, "verts": V}, ids)
    src = [ref["landmarks"][k] for k in fr.REF_NAMES]
    dst = [tg[k] for k in fr.REF_NAMES]
    names = list(fr.REF_NAMES)
    if pairs:
        for k in ids:
            src.append(V[ids[k]])
            dst.append(tg[k])
            names.append(k)
    balls = _balls(face) if eyes else {}
    rl = fr.reference_loops(ref)
    f = fc.thin_plate(src, dst)
    if balls:
        for h, (c, r) in balls.items():
            for v in rl[h]:
                q = f(V[v])
                d = math.dist(q, c)
                src.append(V[v])
                dst.append([c[k] + (q[k] - c[k]) * r / d for k in range(3)])
    rounds = []
    taken = {tuple(p) for p in src}
    for _ in range(EYE_SPLINE_ROUNDS if balls else 1):
        f = fc.thin_plate(src, dst)
        R = [f(p) for p in V]
        add = []
        for i, q in enumerate(R):
            if tuple(V[i]) in taken:
                continue
            for c, r in balls.values():
                d = math.dist(q, c)
                if 0.0 < d < r:
                    add.append((i, [c[k] + (q[k] - c[k]) * r / d for k in range(3)]))
                    break
        rounds.append(len(add))
        if not add:
            break
        for i, t in add:
            src.append(V[i])
            dst.append(t)
            taken.add(tuple(V[i]))
    m = fc.Mesh([list(p) for p in R], [list(x) for x in ref["faces"]])

    def skin():
        return fc.Mesh(m.verts, m.faces[:HEAD_POLYS])
    C = {c["name"]: c["measured_mm"] for c in face["checks"]}
    cr = face["cranium"]
    yg = cr["girth_y"]
    g_before = fc.horizontal_girth(skin(), yg)
    t = fc.face_targets(face)
    z0 = t["pupil_left"][2] - CRANIUM_FRONT_MM
    base = [list(p) for p in m.verts]

    def squeeze(p, k):
        w = min(1.0, max(0.0, (p[1] - (yg - CRANIUM_RAMP_MM)) / CRANIUM_RAMP_MM))
        w *= min(1.0, max(0.0, (z0 - p[2]) / CRANIUM_FRONT_RAMP_MM))
        k = 1.0 + w * (k - 1.0)
        return [p[0] * k, p[1], p[2] * k]

    scale, tried = 1.0, []
    if cranium:
        # the section's length grows with k (monotone): bisection between 0.8 and 1.2
        lo, hi = 0.8, 1.2
        for _ in range(30):
            mid_k = (lo + hi) / 2
            m.verts = [squeeze(p, mid_k) for p in base]
            g = fc.horizontal_girth(skin(), yg)
            tried.append((mid_k, g))
            if g < C["head_circumference"]:
                lo = mid_k
            else:
                hi = mid_k
        scale = (lo + hi) / 2
    m.verts = [squeeze(p, scale) for p in base]
    names_c = sorted(carry) if carry else []
    # only where the expression moves ICT's vertex; elsewhere it is the head's own
    carried = [[squeeze(f(ear_move(p) if ear_move else p), scale) if p != ref["verts"][i] else list(m.verts[i])
                for i, p in enumerate(carry[nm])] for nm in names_c]
    lm = {k: t[k] for k in ("tragion_left", "tragion_right", "menton")}
    landmark_err = {k: math.dist(squeeze(f(V[ids[k]] if k in ids else ref["landmarks"][k]), scale), tg[k]) for k in names}
    eye_inside = {}
    for h, (c, r) in _balls(face).items():
        eye_inside[h] = sum(1 for p in m.verts if math.dist(p, c) < r - EYE_CLEAR_MM - 1e-6)
    report = {
        "reference": "ICT-FaceKit generic_neutral_mesh (MIT), data/ict_facekit",
        "pairs": names, "spline_points": len(src), "eye_rounds": rounds,
        "picks": {k: [ids[k], [round(x, 2) for x in ref["verts"][ids[k]]]] for k in ids},
        "ear_scale": ear_k,
        "head_circumference_before_mm": g_before, "cranium_scale": scale,
        "head_circumference_mm": fc.horizontal_girth(skin(), yg),
        "chin_arc_mm": fc.chin_arc(skin(), lm),
        "submandibular_arc_mm": fc.submandibular_arc(skin(), lm, face["neck"]["throat"]),
        "targets": {"head_circumference": C["head_circumference"],
                    "bitragion_chin_arc": C["bitragion_chin_arc"],
                    "bitragion_submandibular_arc": C["bitragion_submandibular_arc"]},
        "landmark_error_mm": landmark_err,
        "vertices_inside_eyeballs": eye_inside,
        "ear_length_mm": {side: m.verts[ids["ear_top_" + side]][1] - m.verts[ids["ear_bottom_" + side]][1]
                          for side in ("left", "right")},
        "ear_length_target_mm": {side: t["ear_top_" + side][1] - t["ear_bottom_" + side][1]
                                 for side in ("left", "right")},
        "verts": len(m.verts), "faces": len(m.faces),
    }
    if neck:
        rl2 = fr.reference_loops({**ref, "faces": ref["faces"][:HEAD_POLYS]})
        m.tags.update({"lip_line": list(rl2["lip_line"]), "eye_hole_left": list(rl2["eye_hole_left"]),
                       "eye_hole_right": list(rl2["eye_hole_right"])})
        m, report["neck"] = neck_opening(m, face, HEAD_POLYS, snap=clip_snap, onto_frustum=neck_onto_frustum,
                                         offset_mm=neck_offset_mm, carry=carried or None)
        if carried:
            carried = m.carried
        # face_core.write_obj's tags, which tools/marv_face.py reads (lips, eye holes)
        report["tags"] = {k: m.tags[k] for k in ("lip_line", "eye_hole_left", "eye_hole_right")}
        report["neck_opening"] = list(m.tags["neck_opening"])
        report["mesh"] = fc.topology(m)
        report["inconsistent_edges"] = fc.inconsistent_edges(m)
    if names_c:
        report["carried"] = dict(zip(names_c, carried))
    return m.verts, m.faces, report

