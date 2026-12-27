# PipeSculpt

![License](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)
![Blender](https://img.shields.io/badge/Blender-5.0%2B-orange?logo=blender&logoColor=white)
![Tests](https://img.shields.io/badge/tests-353%20passing-brightgreen)
![Status](https://img.shields.io/badge/version-0.23.0-informational)

**A Blender 5.x addon for the whole sculpt → retopo → UV → paint → rig →
animate → bake → Unity pipeline, driven from one N-panel.**

PipeSculpt collapses the slow, multi-window parts of character work into
preset-driven one-click operators: voxel-sculpt starters, auto + manual
retopology, preset UV unwrap, one-click PBR paint setup, brush-and-spawn
hair, a tag-based auto-rigger for six creature types, a full pose/keying/
loop/clip/layer/onion animation toolkit, and a Unity 6-aware FBX exporter
with a Humanoid validator.

> **New to Blender?** [`MANUAL.md`](MANUAL.md) is a step-by-step tutorial
> from install to Unity export. This README is the reference + overview.

---

## Contents

- [Highlights](#highlights)
- [Requirements](#requirements)
- [Install](#install)
- [The pipeline](#the-pipeline)
- [Features](#features)
  - [Sculpting](#sculpting)
  - [Retopology](#retopology)
  - [UV & texturing](#uv--texturing)
  - [Hair & fur](#hair--fur)
  - [Genesis-Tracked Rigging](#genesis-tracked-rigging-gtr)
  - [Animation](#animation)
  - [Bake & Unity export](#bake--unity-export)
  - [Helpers](#helpers)
- [Development & tests](#development--tests)
- [Project layout](#project-layout)
- [Status](#status)
- [Known limitations](#known-limitations)
- [License & legal](#license--legal)

---

## Highlights

- **Sculpt starters that voxel-fuse into one mesh** — Sphere, Head, Bust,
  Humanoid, Quadruped, Bird, Mech.
- **Genesis-Tracked Rigging (GTR)** — per-vertex bone tags survive voxel
  remesh and retopo, so *Generate Rig* skins six creature types in one click.
- **Auto + manual retopology** — Quadriflow / Decimate, or a guided manual
  retopo helper with Face-Project snap and bone-tag transfer.
- **One-click UV + PBR paint** — preset unwrap, checker/stretch diagnostics,
  texel-density control, and a 4-channel PBR paint setup with correct color
  spaces.
- **Hair & fur** — real-world density presets, native operator spawn, brush
  sculpting, and hair-card conversion for real-time export.
- **A complete animation toolkit** — pose tools (incl. a modal breakdown
  slider), keying helpers, loop authoring (validate/cyclic/bake-in-place),
  an auto-built bone picker, a clip manager, additive NLA layers, and onion
  skinning.
- **Unity 6 export** — axis-mode-aware FBX, a Humanoid bone validator, and an
  axis-calibration round-trip helper.
- **Born-clean engineering** — pure logic split into `*_core.py` modules with
  353 headless `pytest` tests, plus a Blender API-audit harness.

---

## Requirements

- **Blender 5.0+** (developed and verified against 5.1).
- **Unity 6** on the receiving end if you use the FBX export path (optional).
- Python 3.11+ only to run `pack.py` / the test suite outside Blender
  (Blender's bundled Python works too).

---

## Install

1. Build the zip: `python pack.py` → `pipe_sculpt.zip`.
2. Blender → **Edit → Preferences → Get Extensions → Install from Disk** →
   pick the zip.
3. Enable **PipeSculpt**. A "PipeSculpt" tab appears in the 3D viewport
   N-panel.

For development, drop the folder into
`<blender_user_dir>/extensions/user_default/` and restart Blender.

> Upgrading from the old **SculptKit** name? Disable and uninstall it first —
> the extension IDs differ and won't auto-upgrade.

---

## The pipeline

```
 Reference  ─┐
             ▼
 Starter ─► Start Sculpt ─► Add Detail ─► Retopo ─► UV ─► Paint ─► Generate Rig
   mesh        (voxel)       (multires)   (auto/    (smart  (albedo/    (GTR)
                                          manual)   unwrap)  PBR)         │
                                                                          ▼
                            Export FBX ◄─ Bake Maps ◄─ Animate ◄──────────┘
                            (Unity 6)     (normal/AO)  (pose/loop/
                                                        clips/layers)
```

Each step is one button in the N-panel. Steps are independent — skip or
reorder them; GTR bone tags carry through sculpt, remesh, and retopo so you
can rig at any point.

---

## Features

### Sculpting

- **Brush pies** — `Q` (Draw, Clay Strips, Grab, Smooth, Crease Sharp,
  Inflate/Deflate, Flatten/Contrast, Mask) and `Shift+Q` (Clay, Blob, Snake
  Hook, Pinch/Magnify, Scrape/Fill, Fill/Deepen, Elastic Grab, Draw Sharp).
  Slot names are editable in Preferences and survive updates.
- **Starter meshes** — Sphere / Head use pole-free quad-sphere topology; Bust,
  Humanoid, Quadruped, Bird and Mech are clusters of tagged primitives that
  voxel-fuse into one sculptable mesh on Start Sculpt.
- **Workflow pipeline** — pick a preset (Character / Bust+Face / Prop), then
  **Start Sculpt** (voxel base + symmetry, with a finger-safe voxel cap) and
  **Add Detail** (multires steps toward the preset target).
- **Reference images** — drop front/side/top refs in as positioned, render-
  hidden image empties grouped in a References collection; toggle visibility.

### Retopology

- **Auto** — Quadriflow (organic) or Decimate Collapse (props), preset target
  face count, with GTR bone-tag transfer to the new low-poly and cleanup on
  failure. After Quadriflow, **Untangle** (on by default, `untangle_core.py`)
  relaxes the corners where the new mesh crumples (crossing triangles, triangles
  folded past 120°, corners that land inside the body when pushed 0.05 cm out)
  and projects them back onto the source; the rest of the mesh is not moved.
- **Manual helper** — spawns a retopo mesh with Mirror + Shrinkwrap, locks the
  high-poly, enables the Retopology overlay, sets Face-Project snap (the
  "snap chaos" fix), and on Finish applies + transfers tags + restores state.
  **Relax Geometry** equalises bunched topology without changing silhouette.

### UV & texturing

- **Smart Unwrap** — preset-driven seam marking + Angle-Based unwrap (or Smart
  UV Project for props), average-islands-scale, resolution-aware pack margin.
- **Auto-Seam by Angle**, **Mirror X** (KDTree vertex pairing so L/R share UV
  space), **UV Checker** and **Stretch Heatmap** toggles, and **Texel Density**
  compute/apply (px per metre).
- **Paint setup** — one click for single-channel **albedo** or a full **PBR**
  set (albedo + normal + roughness + metallic) with correct color spaces and
  BSDF wiring (normals through a Normal Map node). **Save Painted Textures**
  writes dirty maps to `<blend_dir>/textures/`. **Stencil from File** and a
  per-project **Quick Color Palette** round it out.

### Hair & fur

- **Presets** with real-world densities — scalp, beard, eyebrow, short/long
  fur, feathers.
- **Setup Hair** binds a Hair Curves object to the mesh surface; **Spawn
  (Preset)** populates strands area-weighted over the surface (pure-Python
  sampling, seeded + capped); **Sculpt/Comb** enters the native Hair Sculpt
  brushes; **→ Hair Cards** converts to a UV'd card mesh for real-time export.

### Genesis-Tracked Rigging (GTR)

Each tagged primitive carries a per-vertex bone-id attribute that survives
voxel remesh and retopo via KDTree transfer. **Generate Rig** reads the tags
and builds the right armature for the starter:

| Starter   | Bones | IK |
|-----------|-------|----|
| Humanoid  | 50+ (root, spine→chest, head, jaw, ears, clavicles, arms, legs, 30 finger phalanges, 4 IK targets + 4 poles) | arms + legs |
| Bust      | 7 (root, spine, neck, head, jaw, ear.L/R) | — |
| Head      | 2 (root, head) | — |
| Quadruped | 17 (spine, neck, head, tail, 4 legs × 3 segments) | — |
| Bird      | 16 (spine, neck, head, beak, tail, 2 wings × 3, 2 legs × 2) | — |
| Mech      | 17 deform + 8 IK control (humanoid topology, no fingers/jaw/ears) | arms + legs |

Generate Rig assigns initial weights from the tags, smooths them, and adds IK
constraints (Humanoid/Mech) with a rest-pose-derived pole angle. Re-running it
rebuilds cleanly — no orphan armatures. The spine is split into **spine + chest**
(Unity Hips→Spine→Chest→Neck→Head) for better torso deformation and mocap
retarget.

**Weights** has two modes. *GTR Tags* (default) puts weight 1.0 on each vertex's
tagged bone and smooths (factor 0.5, 3 passes). *Heat* uses Blender's bone-heat
weights (Automatic Weights), capped at 4 bones per vertex and normalised for
Unity; the tags still build the skeleton but do not set the weights. Heat
refuses (CANCELLED, rig removed) if any vertex is left without a deform weight.

Measured 2026-11-01 on Marv's trunk bodies (marv dcbcc6b, Quadriflow 22k,
`tests/verify_stretch.py`: triangles stretched >2.5x with upper_arm.R raised
150° / upper_leg.L bent 90°): GTR Tags male 164 / 176, female 178 / 281 (max
12–26x); Heat male 24 / 10, female 75 / 37 (max 3.0–3.6x). Uncapped heat gave
4 / 0 and 22 / 0, so the 4-bone cap costs part of the gain. Limiting heat to
the tagged bone and its skeleton neighbours tears a seam at every tag border
(82–117 stretched), so that mix is not offered. In Unity (Grenade Throw clip)
the GTR FBXs had 0.7–1.4 % of triangles stretched against 0.09 % for a
reference character; the Heat FBXs have not been run in Unity yet.

#### Import Marv Body (GTR tags from a file)

*Starter Meshes → From file* reads a body written by Marv (or any tool) as
two files and turns it into a tagged mesh that Retopo and Generate Rig treat
like a starter:

- **`body.obj`** — one `g <bone>` group per bone. A vertex gets the group
  held by most of its faces (tie: the group first in the file). That group is
  the GTR tag.
- **`joints.json`** (`"schema": "marv.joints/1"`) — `unit` (`mm`/`m`), `up`,
  `forward` and `right` axes, all three required (converted to Blender's +Z up,
  facing −Y, right −X; a left-handed frame such as Unity's +Y/+Z/+X is a
  handedness change, and face winding is reversed with it), `rest_pose`, and per
  joint `name` (Unity HumanBodyBones name), `parent`, `center` (= bone head),
  optional `tail` (required when a joint has zero or several children) and an
  opaque `provenance` that is stored on the mesh. The armature comes from these
  centres, not from the starter's fixed proportions.

Supported names: the 19 in `validator_core.PIPESCULPT_TO_UNITY` plus
`LeftToes`/`RightToes`. Format errors stop the import with the offending item
named. Headless, end to end:

```bash
python tools/marv_to_unity.py joints.json out.fbx --target-faces 22000 --report report.json
python tools/marv_to_unity.py x out.fbx --fixture /tmp/fx                          # synthetic body
python tools/marv_to_unity.py x out.fbx --fixture /tmp/fx --fixture-drop LeftUpperArm  # must exit 1
python tools/marv_to_unity.py joints.json out.fbx --box-mesh 40   # joints only: one box per bone
python tools/marv_to_unity.py joints.json out.fbx --weights GTR    # tag weights instead of Heat (default)
python tests/verify_stretch.py out.fbx --max 100                   # exit 1 if a pose tears >100 tris
python tests/verify_folds.py out.fbx                               # crumpled skin at rest and when bent
python tools/marv_to_unity.py joints.json out.fbx --no-untangle    # Quadriflow's mesh as it comes
python tools/marv_to_unity.py joints.json out.fbx --obj body.obj --hand hand-L.obj --hand hand-R.obj --hand-cut 821.02  # hands meshed apart, welded at the wrist
# ... --hand-groups groups-L.obj --hand-groups groups-R.obj   # hand weights from Marv's bone groups
# ... --split-viewmodel                                         # _Arms, _Head, _Body for IronCore's player
```

Crumpled seams (2026-12-03, bpy 5.1.2, Marv's eksempel-trunk bodies, Quadriflow 22k,
Heat; `tests/verify_folds.py`: crossing triangle pairs / edges folded past 120° /
corners inside the body when pushed 0.05 cm out); since 2026-12-08 a corner is inside when the majority of three
rays say so -- one ray miscounted grazed and missed hits, Marv lab errata 0015, so the
trunk-heat male's rest inside below is 18 now, not 19):

| body | `--no-untangle` | default (Untangle) |
|---|---|---|
| male | 25 / 23 / 19 (right armpit, trunk/leg seam, right hip) | 0 / 0 / 0 |
| female | 60 / 64 / 38 (feet, trunk/leg seam) | 0 / 1 / 2 (crotch) |

`--no-untangle` gives the November `marv-*-trunk-heat.fbx` bit for bit (corners,
triangles and weights). The source OBJ has no crossing triangles; Quadriflow made
them, and a higher target made it worse (male 63 / 188 crossing pairs at 33k / 44k
faces). Untangle moves 925 of 16 738 corners on the male in its first round and
stops after 13 rounds; the female keeps its best round (3 crumpled corners) after 20.

Hands meshed apart (2026-12-04, Marv lab H068, bpy 5.1.2): Marv's `joints ... fingers`
gives Unity's 30 finger bones, which the import maps onto `thumb_01.L` ... `pinky_03.R`.
Each hand OBJ (Marv: `exterior ... fingers` intersected with a box, 2 mm cells, closed by a
flat cap at the cut) gets its own Quadriflow retopo (`--hand-faces`, 6000), loses the cap,
and replaces the body's hand cut away `--hand-band` (8 mm) above the plane; the two rings are
bridged (`tools/marv_hands.py`). Quadriflow refuses the open hand mesh, hence the cap.
Measured on Marv's male: one mesh, 0 boundary edges, 49 deform bones, validator passes,
finger edges 3.2 mm median, 53 138 tris. Open: Heat lets 1062 vertices carry over 0.1
from a neighbouring finger (worst 0.479), and `verify_folds` finds 2 folded edges and
3 corners inside at rest.
`--hand-groups OBJ` (one per hand; Marv lab H069) gives the hands' vertices the bone of
the nearest vertex in Marv's `exterior ... fingers` meshed with its bone groups, instead of
Heat; the body keeps Heat. A finger-tagged vertex never takes another finger's weight;
three smoothing passes inside the hand. Measured on the male: leak 1062 -> 0, and curling
one finger 70/80/55 degrees moves the other fingers at most 0.001 mm (Heat: 14.8 mm).
Each hand is wound outwards and untangled against Marv's hand after its Quadriflow
(2026-12-08, Marv lab errata 0015): its thumb root kept 2 folded edges at rest before. With
it H069's male and female give rest 0/0/0 in `verify_folds`.

`--split-viewmodel` exports the rigged body as three skinned meshes on one armature,
`<name>_Arms`, `<name>_Head` and `<name>_Body`: each face goes to the part of the bone with
the largest summed weight over its vertices, a tie to the body (`viewmodel_core.py`). IronCore's
player builder puts each renderer on a camera layer by that name, so the arms are drawn on the
viewmodel overlay and the head is hidden from the own camera; a one-mesh body lands whole on
the body layer. The thirty finger bones belong to the arms. Measured 2026-12-06 on H069's male
(bpy 5.1.2, Marv 6ad38a6): Arms 26 752, Body 25 298, Head 1 088 faces, together the 53 138
of the one-mesh run; 50 bones with heads where the one-mesh FBX has them (0 apart); 0
unweighted vertices; the 4 175 vertices whose heaviest bone is a finger all in `_Arms`. With
only the arm, forearm and hand in the arms (the first version, 55825ab) the fingers' vertices
go to `_Body`.

**Face (work in progress, Marv lab H071).** `tools/face_head.py FACE.json OUT.obj
[--report R.json]` builds a quad head from Marv's `marv.face/1` landmarks, in pure Python
(`face_core.py`, no Blender): a cube-sphere on Marv's head ellipsoid, three inset loops
round each eye and the mouth, a closed mouth bag, nose and simplified ears, a neck opening,
one Catmull-Clark pass, a thin-plate fit to the landmarks with anchors that hold the skull
on the ellipsoid, the ears swung out onto Marv's ear rim, and the cranium above the brow
squared until its girth is head circumference (46). Measured on Marv's male and female
(3616 quads each): all 16 landmarks within 0.13 mm, no face flips, the bitragion chin arc
(13) within 0.5 % without being fitted; the squaring needs a superellipse exponent of
3.34 / 3.97. Given marv.face/1's `neck` (Marv lab H072), the head's neck opening is put on
Marv's neck frustum where the plane through throat and nape cuts it; the submandibular arc
(14) then comes out at +3.7 % (male) / +2.5 % (female) unfitted, and 6 faces at the back
of each of the male's ears turn over in the ears' swing (open).
`tools/marv_to_unity.py ... --face FACE.json --face-obj HEAD.obj` sews the head onto the
body (`tools/marv_face.py`, Marv lab H073-H075): the head's neck is extended down Marv's
frustum, the body is cut at the highest level where it lies within 0.5 mm of the frustum
(`find_cut`), the old head is deleted and the two are joined by a bridge of edge loops.
Measured on Marv's male (IronCore chain) and female: cut 17 / 8 mm under the neck end,
bridge tilt at most 12.8 / 3.5 degrees (40.9 degrees for the male with a fixed 8 mm cut),
validator passes, 0 unweighted vertices, 24 open edges (eyes and mouth). Not run in Unity.
Given marv.face/1's `cranium` (Marv lab H076: the head's widest section, head breadth by
head length, on (46)'s plane), the cage is put on that cranium instead of the ellipsoid and
(46) is measured on its plane; the squaring then needs n 2.34 (male) / 2.74 (female) and
moves the skull at most 4.6 / 8.3 mm, against n 3.47 / 4.10 and 13.3 / 15.6 mm with
`--no-cranium`. The ears' tops, on that plane, end 0.8 / 1.2 mm off Marv's landmarks.
Given marv.face/1's `joints` (Marv lab H077), `--face` also adds `jaw`, `eye.L` and `eye.R`
(appended last to the deform list), an eyeball per eye, and jaw weights under the plane
through the jaw joints and the mouth's corners (Heat alone gives the whole head to the
jaw). Measured: the jaw opens the lower lip 30-33 mm at 20 degrees and leaves the upper lip
still; the eyeballs stop 7 mm short of the eye holes' rims and 24 / 34 faces turn over
outside the mouth (open). `--face-jaw-check DEG` measures the posed mesh.
Marv lab H078: the eye holes' rims are laid onto the eyeballs (0.5 mm gap, `--no-lids`
skips it) and the jaw's weights smoothed 30 passes (`--face-jaw-smooth N`): the rims sit
0.5 mm off the eyeballs with no head vertex inside, the turned faces fall to 10 / 6, the
chin's jaw weight drops to 0.76 / 0.83 and the pupils move 1.6-1.8 mm (open).
Marv lab H080 (the default now): the jaw's weights are fixed at 0 over the mouth and 1
under it and solved between (`--face-jaw-free MM`, 15): chin and lower lip 1, upper lip,
nose and the head above the eyes 0 on both bodies. ⚠ Marv errata 0013:
`--face-jaw-check 20` turns the jaw *shut* (Marv's frame is left-handed); its report now
carries `menton_move_marv`, and the opening is `--face-jaw-check -20`: 70 faces turn under
the jaw's sides (female), not the 8 / 10 read before.
Marv lab H081: Apple's ARKit 52 as shape keys, plus a tongue in the mouth bag (all the jaw's),
from `face_shapes_core.py` (pure Python); `--face-no-shapes` leaves both out. All 52 reach
the FBX's `_Head` in Apple's order and move at least 1.8 mm, every Left/Right pair mirrors,
eyeBlink closes the lids to 0.4-0.9 mm, jawOpen (25 degrees, baked) drops the menton
50-55 mm, jawOpen + mouthClose seal the lips, tongueOut puts the tip 20 mm past the lower
lip. Refuted on two points: the viewmodel split left faces moved by the jaw shapes and
cheekPuff in `_Body`, and jawOpen folds 74 / 78 faces under the jaw. Marv lab H082
(supported): the split now puts every face a shape key moves in `_Head`
(`--split-by-bone-only` keeps the old rule), so `_Arms` and `_Body` move under no key. The Unity export now
triangulates through the FBX exporter when a mesh has shape keys: its Triangulate
modifier dropped them.
Marv lab H083: marv.face/1's neck can recede at the front (`face ... throat`, each end's
`cz`, `a`, `b`): `face_core.neck_section`, `neck_angle`, `neck_point` and `neck_offset` read
it, and the head's opening, its neck run and `marv_face.find_cut` follow it (a round neck
gives the old geometry to the OBJ's last digit). Refuted for the jaw: jawOpen turns 100 / 98
faces (from 74 / 78), while the old round neck made the male head pass through itself at
rest (220 triangle pairs at the throat) and the new one does not.
Marv lab H084/H085: `jaw_weights(..., chin_z)` fixes the jaw's 1 under the plane only on the
chin (z >= the menton's, less `CHIN_TOL_MM` 0.01: a `>=` on the fitted, float32 menton lost
it in H084); `--face-jaw-chin-off` is H080's rule. jawOpen turns 15 degrees with the joint
gliding 10 mm forward and 4 mm down (`JAW_OPEN_DEG`, `JAW_GLIDE_MM`, `JAW_GLIDE_DOWN`,
assumed). The shapes' report counts head faces outside the mouth that pass through each
other (`self_overlap_rest`, `self_overlap_jaw_open`, bpy BVHTree) and the menton's weight.
Both Marv bodies: jawOpen turns 2 faces by the mouth, 0 overlapping pairs.
Marv lab H086: `face_ref_core.apply_reference` (called by `build_head`, `reference=True`;
`tools/face_head.py --no-reference` gives H085's head byte for byte) lays the face between
Marv's landmarks on ICT-FaceKit's neutral head (MIT; `data/ict_facekit/`, cut by
`tools/ict_reference.py`, LICENSE beside it) carried by a spline onto Marv's vertex, menton,
sellion, pupils and zygia: the eye holes and the lip line onto ICT's borders (rays from each
loop's centre), the skin along its normals with six relax rounds, the two sides set to their
mirror mean; the lower face backs off if (13) or (14) would miss (2.5 / 4.5 %). Both bodies:
cheeks and nose within 0.7 mm of ICT, (46) +0.25 %, (13) +1.5 / +2.5 %, (14) +3.5 / +3.3 %.
Refuted on the male's lips (6 overlapping pairs at rest: the mouth bag does not follow the
lay) and on blink (the rims stop 2.1 / 1.0 mm apart on ICT's taller lid opening).
`apply_lids` now takes a ring's move only from earlier rings. (The 6 pairs lay at the nose
base, not the lips: Marv errata 0014.)
Marv lab H087: the eye holes stay Marv's (`EYE_LOOPS_FROM_REFERENCE`: ICT's eyeballs are
30 mm across, Marv's 24 mm, and its lid opening on Marv's eyeball folded the female's outer
canthus); the reference fades in over `EYE_FADE_RINGS` from them, and skin the spline puts
inside an eyeball goes onto it as spline pairs. Every vertex of the lip loop is paired with
ICT's; 24 relax rounds; laid faces that pass through each other have their lay halved
(`overlapping_faces`, `BACK_OFF_ROUNDS`). Blink puts both lid edges on one closed line
sampled at the upper edge's vertices (no `eye_profile`); `lid_gap_at_centre` /
`lid_gap_max` measure it and marv_face reports them with `self_overlap_blink`. Both bodies:
0 overlapping pairs at rest and under jawOpen, lids 0.02 / 0.06 mm apart at the eye's centre
and at most 0.86 mm along the opening, pupils within 0.8 mm, lips 5.8 / 4.7 mm apart at rest.
Refuted on the eyes shut: the lid edges' faces pass through each other, 14 pairs a body.
Marv lab H088: `FACE_LEVELS` 2, two Catmull-Clark passes over the cage (`--levels 1` is H087's
head); `edge_point_levels` carries the loops through both; step 2's spline takes every
max(7, ceil(n/400))-th held vertex. About 190 s a head. Male: face median to ICT 1.19 mm
(1.51 at one pass). Refuted on the female: (14) lengthens, the lower face stops at 0.445 of
the way, 28 overlaps under jawOpen; the eye shapes turn 1-4 faces (EYE_RINGS is in rings).
Marv lab H089: `apply_reference(arc_planes=...)` backs off only within `ARC_BAND_MM` 15 of
(13)'s and (14)'s planes (`--arcs-whole-lower-face` is H088's whole lower face); the eye shapes
and the blink follow the rim by 1 - d / `EYE_REACH_MM` 7.4 (`eye_skin`). Both bodies: form and
measures hold, 0 overlaps at rest and under jawOpen, female cheeks -0.77 mm from ICT. Refuted:
eyeBlink / eyeLook turn 1-3 faces at the lower lid's edge.
Marv lab H090 (could not run, a control green): `LIP_FROM_CONTACT` pairs the lip line, corner
to corner by length (`chain_pairs_by_length`), with the ring where ICT's lips meet
(`lip_contact_ring`, ring 6-7, about 1 mm) and leaves ICT's rolled-in lip faces out of the
surface. The lips close at rest (1.07 / 0.96 mm, H089 5.80 / 5.35) but fold 40 / 64 faces
within 3 rings of the line (`folded_near_lips`; on the border 20), the female's nose moves
+2.5 mm. Off by default. A stale `__pycache__` from a sabotage restored in the same second
with the same size ran the sabotaged code once: clear it after a sabotage.
Marv lab H091 (supported): the owner, 2026-12-08, »ICTs net, tilpasset Marvs mål«.
`face_ict_core.build` / `tools/ict_head.py` carry ICT-FaceKit's head onto marv.face/1 by one
thin-plate spline: H086's seven landmarks, the cranium's rear, widest points and 15 dome
directions, the nape, the chin-neck corner, each ear (scaled whole to Marv's ear length, then
moved by one offset) and the eye rims onto Marv's eyeballs + 0.5 mm; then the cranium behind
the face scaled to (46). Both bodies: (46) 0 %, (13) -1.95 / -2.87 %, (14) -4.14 / -3.93 %, no
skin inside the eyeballs, only ICT's own 64 overlapping pairs at its mouth corners. The old
quad head (face_core, H070-H090) stays until the expressions (H093) hold on ICT's mesh.
Marv lab H092 (supported): `ict_head.py --neck` cuts the head at Marv's junction plane
(`clip_below`: a vertex on it, or up to `CLIP_SNAP_MM` 1.0 over it, is the cut itself, no
doubles or slivers), moves the opening onto his junction ring and runs it down his neck;
`marv_to_unity --face-open-lips` weights ICT's open mouth without the mouth box,
`--face-jaw-glide 10` turns the jaw as jawOpen does. Bone heat now solves at
`rigging.HEAT_SCALE` 1000: Blender's cotangent weight is 0 under FLT_EPSILON in world units,
and in metres ICT's 226 smallest triangles made heat fail for every vertex (`--heat-scale 1`
is the control; H085's quad body differs by at most 0.0054). Both bodies: 0 unweighted, lower
lip 1, upper 0, jawOpen without new overlaps. A ledge shows along the junction plane (images
in Marv's lab, not yet predicted).
Marv lab H093 (supported): the body on MakeHuman's base mesh (CC0, `data/makehuman`, cut by
`tools/mh_reference.py`). `tools/mh_body.py` poses it as Marv in Blender (MakeHuman's joints as
bones, bone heat in mm, the clavicle a third of the arms' lowering), `mh_body_core.bone_map`
carries each bone onto Marv's joints (a knot takes MakeHuman's crotch level, 91 mm under its
hips, to Marv's 58 mm; the clavicle starts where the spine carries it), and `fit_sections`
fits sections to ANSUR's 14 limb girths, the trunk's 3 circumferences (C and the B:D ratio)
and the crotch height with one thin-plate spline in 5 rounds. Both bodies: 0 unweighted,
girths within 0.16 %, crotch 0.0 %, 13 378 quads closed, 0 self-overlaps (`--iterations 0`
and `--no-crotch-knot` are the controls). Seen from the side: a kink under the buttocks. The
head, weights and FBX on this body come next; `marv_to_unity` still exports Quadriflow's.
H094 (development, no hypothesis yet): `ict_head.py --neck --neck-cut-only [--neck-offset]`
cuts ICT's head at the junction plane without Marv's frustum, `mh_body.py --neck-head --face`
fits MakeHuman's neck section in that plane onto ICT's (52.6 -> 0.4 mm), and
`marv_to_unity --face-at-junction [--face-head-offset] [--face-match-ring]` sews them; the
report's `bridge_max_bend_deg` measures the seam (H092's: 10.5 deg). Marv lab H094 refuted
on the female's seam: `--face-seam-rings 4` relaxes the corner to 21.4 deg against ICT's own
13.5 at the throat (male 20.1 / 21.5); errata 0016: that measure missed folds in the relaxed
rings, now reported as `seam_region_max_bend_deg` / `seam_region_folds_30`.
`--face-seam-falloff` fades the relaxation with depth (18.8 / 17.1 deg); the seam is open
(the owner: »Gå videre, sømmen senere«).
H095 (supported): `mh_body_core.bones()` gives each finger three phalanges, carried onto
Marv's finger joints (the tip past his Distal by MakeHuman's ratio, assumed);
`mh_body.py` reports `finger_joint_error_mm` (`--no-finger-bones` is the control, 25.6 mm).
`marv_to_unity --hand-groups BODY.obj --hand-groups-by-tags` weights the hand from the body
OBJ's own bone groups: 0 vertices over 0.1 on another finger, a curled finger moves the
others at most 0.002 mm. Seen in a fist: the palm's skin at the knuckles stands out.
H096 (supported): `--hand-joint-band 18` blends the hand's weights across each joint by
position (`marv_hands.joint_band_weights`, a smoothstep along the bone; a palm vertex with
its nearest knuckle only): a fist has 1 self-overlapping pair against 167 / 164 with the
3 diffusion passes. H097 (supported): `--hand-islands` keeps, per side, the largest
connected piece of the tagged region (`marv_hands.hand_islands`); without it the female's
thigh faces nearest the hanging thumb went to thumb_03 (Marv errata 0017, 30 vertices).
H098 (supported): `ict_head.py --expressions DIR --shapes OUT.json` carries ICT-FaceKit's 53
expressions through the same ear map, spline, cranium squeeze and neck cut as the head
(`face_ict_core.build(carry=...)`, `clip_below(carry=...)`) and names them as ARKit's
(`arkit_from_ict`: X_L -> XLeft, browInnerUp and cheekPuff summed from their halves);
`marv_to_unity.py --face-shapes-from OUT.json` puts them on the FBX, tongueOut still made.
Per shape no more overlap than ICT's own, eyes covered at blink. Open: the expressions move
the neck opening (jawOpen 17.6 mm), so the seam to the body tears. H099 (refuted):
`--expr-neck-fade 12` (the default with `--neck`; 0 is the old way) holds the opening still
and the seam no longer tears, but jawOpen then folds the throat 6-8 rings up (12/6 faces).
H100 (supported): `marv_to_unity.py --face-shapes-neck-carry 60` (the default with
`--face-shapes-from`; `marv_face.neck_carry`) gives every vertex off the head within 60 mm
of the opening the move of its 3 nearest opening vertices, fading to 0 at 60 mm: no face
turned on the body's side in any shape (without it, jawOpen turns 63), and `ict_head.py`
no longer fades (`--expr-neck-fade` defaults to 0).
H101 (refuted on the female's seam): `mh_reference.py --targets DIR --gender G [--muscle M
--weight W]` adds MakeHuman 1.1's macro targets (macrodetails, CC0; weighted as apps/human.py,
young, each race 1/3) to base.obj before the cut and records them with their sha256 in
`joints.json`'s `macro`; each hand keeps its bare shape and rides its wrist (`keep_hands`,
`--no-keep-hands` is the control: the fingers cross). `mh_body.py --untangle N
--untangle-refit R` relaxes faces passing through each other below the seam band
(`untangle_core`) and fits the sections again, in up to N cycles; the report's
`overlaps_kept_final` counts what is left. Both bodies, muscle and weight 0.5: girths within
0.054 %, crotch 0.0 %, 0 crossings below the band (without untangle 10 / 13), median 10 / 12
mm from the bare body; but the female's FBX has 14 body-head pairs at the seam against the
bare body's 6. Muscle 0.75 makes the male's section fit diverge (5.7 %).
H102 (supported): `mh_body.py --subdivide N` applies Blender's subdivision surface N levels
after the bone map and before the fit, so the fit takes out the shrinking: 53 512 quads at
1, girths within 0.046 %, seam folds over 30 deg 0. `marv_to_unity` needs `--target-faces
60000` or it retopologises the fine body back to 22 000 faces.
Nose, mouth and eye depth and every blendshape's size have no ANSUR II dimension; they are assumed.

Marv's example files (`joints-male.json`, `joints-female.json`, marv 703fd3f; up +Y,
forward +Z, right +X, no Toes) pass with `--box-mesh 40`: 19 deform bones, the
validator passes, and the FBX re-imports all of them.

Marv's bodies (marv 73cb490: male 335 672 tris, female 319 404) measured with bpy 5.2.2:
`--retopo QUADRIFLOW` exits 1, because Quadriflow refuses the mesh (6 452 edges in the
male are shorter than 0.1 mm on every axis). `--retopo DECIMATE` exits 0 in about 7 s:
22 000 tris, 19 deform bones, the FBX re-imports all of them, and 70 (male) and
66 (female) vertices have more than 4 weights (validator warning).

After Marv's `collapse` with a 0.2 mm edge floor (marv 4eccde1: male 322 314 tris,
female 306 512, shortest edge 0.2 mm) the default `--retopo QUADRIFLOW` exits 0 for
both in 35–40 s: 19 308 / 21 197 quads, 19 deform bones, no validator issues, and the
FBX re-imports all of them. Genus is kept for the male (6) and drops from 2 to 1 for the
female.

Measured with bpy 5.2.2 (no Unity): the Humanoid starter, voxel-remeshed at
2 cm and written through these files, reproduces the native bone positions
exactly; per-face groups change 2.5 % of the per-vertex tags (316 of 12 534),
so weights near bone boundaries differ by up to 0.64
(`tests/verify_marv_roundtrip.py`; `--oracle-tags` shows the import itself is
exact when the tags are).

### Animation

A set of pose-mode panels for animating GTR rigs toward Unity. Pure logic
lives in `anim_core.py` / `picker_core.py` / `clip_core.py` / `layer_core.py` /
`onion_core.py` (all headless-tested); the operators are thin bpy shells.

- **Pose** — Copy / Paste / Paste-Flipped / **Mirror** (one-click L↔R) /
  **Breakdown Slider** (modal tween machine; also a scriptable `blend` value) /
  Reset to rest.
- **Key** — Key Rig / Key Selected / **Toggle Stepped↔Spline** / Fit Preview
  Range.
- **Loop** — **Validate Loop** (reports the bones that "pop" so loop errors are
  visible in Blender, not Unity), **Make Cyclic** (closes the loop + Cycles
  modifier), **Bake In-Place** (strips root XY for Unity Bake-Into-Pose).
- **Bone Picker** — a clickable, body-shaped grid built automatically from the
  armature's bone names (L/center/R silhouette + Controls + Fingers). Works for
  every rig type; Shift-click extends; All/L/R/None quick-select.
- **Clip Manager** — New / Activate / Duplicate / Rename / Push-to-NLA / Delete
  on the Action+NLA model. Manager clips get a fake user so they survive saves.
- **Additive Layers** — stack recoil / breathing / flinch on a base cycle via
  NLA **COMBINE** tracks, with per-layer blend mode, mute, and a 0–100%
  influence dial.
- **Onion Skin** — translucent ghost copies of the deformed mesh at surrounding
  frames (past=blue, future=warm, fading with distance) in a render-hidden
  collection; auto-switches to Material Preview so the tint shows.

> The animation module is built on a documented spike of Blender 5.1's slotted-
> action API ([`SPIKE_SLOTTED_ACTIONS.md`](SPIKE_SLOTTED_ACTIONS.md)):
> `action.fcurves` was removed in 5.x (F-curves now live in channelbags), and
> layered actions cap at one layer — so clips and additive layers use the
> stable Action + NLA path.

### Bake & Unity export

- **Bake Maps** — Normal + AO (+ optional Position) from high-poly to low-poly
  with a bmesh-built cage, MikkTSpace tangents, 1K–8K preset resolution, PNG
  output to `<blend_dir>/textures/`.
- **Export FBX (Unity)** — two axis modes: **Baked** (default; no Unity tweak,
  best for static/bind-pose) and **Declared** (needs *Bake Axis Conversion = ON*
  in Unity; keeps animation curves aligned). MikkTSpace tangents, deform-only
  bones, optional sticky Triangulate. With *Bake Animation* every frame is kept
  (`bake_anim_simplify_factor` 0; the exporter's default 1.0 moved Hreyfa's
  prone_crawl hands up to 3.6 mm, measured 2026-12-16).
- **Hreyfa clips → animated FBX** (`tools/hr_clip_to_fbx.py`, core
  `hreyfa_clip_core.py`) — reads Hreyfa's hr.clip/1 (its HR-000 D-000.4: the road
  to Unity is a baked FBX through PipeSculpt), keys it on a rig whose rest is the
  clip's skeleton, exports with *Export FBX (Unity)* and checks the file by
  re-import against the clip's forward kinematics:

  ```bash
  python tools/marv_to_unity.py male_1755.json rig.fbx --box-mesh 40
  python tools/hr_clip_to_fbx.py rig.fbx male_1755.json prone_crawl.json [...] --out-dir out/
  ```

  Exit 0 = every bone head, every frame, within 1 mm after re-import; 1 = off;
  2 = could not run. Measured 2026-12-16 (bpy 5.1.2, Hreyfa's 13 clips):
  keyed ≤ 0.001 mm, re-imported ≤ 0.011 mm. Refused: a rig with another rest
  pose (Marv's MH FBX: foot.L 284 mm off, exit 2) and a joints file whose md5
  is not the clip's. Seen red: the clip-to-Blender frame change left out
  (849 mm), the closing loop key left out, simplify back at 1.0 (3.6 mm).
  The root's translation goes on the unmapped `root` bone, since `pelvis` is
  connected to it and Blender ignores a connected bone's location (keying
  `pelvis.location` left the hips 437 mm off). The check here re-imports with
  Blender's own FBX reader; Unity was measured separately (Unity queue,
  2026-12-16): foot minus hips on the raw rig within 0.007 mm of the clip with
  the importer's animation compression Off. Unity's default Keyframe Reduction
  moves the feet up to 3.2 mm. Armature only by default; `--keep-mesh` exports
  the rig's meshes with each clip.
- **Straighten a turned-out body** (`tools/straighten_rest.py`) — Marv's MH body
  is rigged in Marv's `turned_out` rest (legs 20°, arms 12° out, body lowered);
  Hreyfa's clips are relative to the straight rest of the joints file. The tool
  poses the armature onto the joints (the top bone lifts the hips, each limb bone
  takes the shortest turn to its child, the feet keep their orientation), writes
  the posed mesh and every shape key by the armature modifier's linear blend, and
  applies the pose as rest:

  ```bash
  python tools/straighten_rest.py marv-male-mh.fbx male_1755.json rig_mh.fbx
  python tools/hr_clip_to_fbx.py rig_mh.fbx male_1755.json clip.json --keep-mesh --out-dir out/
  ```

  Measured 2026-12-16/17 (marv-male-mh.fbx 09276479…, bpy 5.1.2): turns 20.000° and
  12.000° (Marv's own numbers, not given to the tool), heads within 0.57 mm of
  male_1755 (the MH bones are up to 0.3 mm longer), blend vs Blender's evaluated
  mesh 0.0002 mm, the new rest vs the posed mesh 0.0004 mm, 12 sampled shape keys
  0.0005 mm. Seen red: keys left unposed (295 mm), feet turned with the legs
  (20°), `--tol-mm 0.5`. 13 clips on the result re-import within 0.71 mm of
  Hreyfa's FK (the bone lengths); with the body each clip is ~18 MB.
  In Unity (queue, 2026-12-17) the armature-only clips play on that rig when
  imported with **Preserve Hierarchy**, **Animation Compression Off** and
  **Copy From Other Avatar** = the rig's: Generic 0.571 mm, Humanoid 0.572 mm.
  Without Preserve Hierarchy Unity folds the clip's single root node into the
  file's root, and 10 of 540 curves bind.
- **Body variants with the vertex order kept** (`tools/body_variant.py`,
  `tools/same_order.py`) — a thin or heavy version of a finished Marv MH body FBX.
  The chain cannot make one: run with other MakeHuman macros it changes the vertex
  order (Blender's subdivision returns the faces in another order, and
  `marv_to_unity` splits Arms/Body/Head by geometry: 18 024/18 578/13 495 vertices
  against 16 950/19 250/13 547), and `mh_body`'s girth fit diverged on both
  variants tried (worst girth 2.5 % in round 3, then 90 % and 918 %). So
  `body_variant` moves the finished file's vertices by MakeHuman's own displacement:
  the variant reference minus the average one, both carried by `mh_body
  --iterations 0` without `--untangle` (no fit), matched to the fitted body by
  position and faded to 0 towards the head (60 mm, assumed). Every shape key gets
  the same move; weights, bones and the order are not touched; normals smooth.
  `same_order` reads two FBXs and requires, per mesh, the same counts, identical
  polygon vertex indices, vertex groups and shape keys.

  ```bash
  python tools/body_variant.py marv-male-mh.fbx thin.fbx --fit body.obj --base raw_avg.obj \
      --variant raw_thin.obj --joints joints-male.json --quantities quantities.json
  python tools/same_order.py marv-male-mh.fbx thin.fbx
  ```

  Measured 2026-12-26 on marv-male-mh.fbx 09276479… (bpy 5.1.2): the chain at
  b1b1396 gives that file back within 0.00 mm in all three meshes; a zero
  displacement gives it back within 0.00 mm with the trunk's girths at ANSUR's
  (chest 1058.7, waist 940.6, buttock 1019.5 mm). Weight 0.0 / 0.8 (muscle 0.5):
  chest 1054.3 / 1074.8, waist 892.7 / 1005.6, buttock 962.0 / 1050.1 mm; largest
  move 23.9 / 16.4 mm; `same_order` holds for both. Seen red: the reference with
  the Body's vertices reversed by Blender's `sort_elements` (exit 1). Weight 1.0
  cannot run: `mh_body` finds no crotch point.
- **Variants as shape keys on a rig** (`tools/add_shape_keys.py RIG.fbx OUT.fbx --key
  NAME=SRC.fbx ...`) — adds one shape key per SRC (value 0) holding its rest positions; a SRC
  whose polygon vertex indices differ from the rig's is refused (exit 1). Used for Hreyfa's
  rig with `tynd`/`kraftig` from `body_variant` straightened by `straighten_rest`
  (2026-12-27): keys within 0.0007 mm of the source on re-import, basis and the 52
  expressions unchanged within 0.001 mm; a source with the Body reversed is refused.
  Before export it applies the meshes' rotation and scale and reads each mesh node's
  `Lcl Scaling` back from the written file (`fbx_node_scale`, must be 1): without that, every
  pass through Blender multiplied the node scale by 0.01 (1e-4 → 1e-12 over four passes of
  Hreyfa's rig; at 1e-14 Head points moved 0.8 mm). `--no-bake-scale` is the sabotage (exit 1).
  `tools/smooth_normals.py` does the same (check `scale`, `--sabotage scale` exit 1); both use
  `tools/fbx_scale.py`. At node scale 1e-12 Blender also lost the smooth normals: worst corner
  127° in Body and 96° in Head on re-import, 0° at scale 1.
  `add_shape_keys` therefore also compares every corner normal of OUT with RIG's (world
  frame, ≤ 1°; Hreyfa's rigs at scale 1 differ by at most 0.55°, in the Head). `--judge OUT`
  runs the checks that need no source on an existing file: the c4db872 rig (sha e077e036)
  against 3498e86 fails, 27 % of the Arms' corners off by up to 90°.
- **Face shapes from ICT-FaceKit's identity modes** (`tools/face_identity.py`, then
  `tools/body_variant.py --head-base --head-variant`) — ICT's model is its neutral plus a
  weighted sum of 100 PCA identity modes, weights from the normal distribution (ICT's own
  `randomize_identity`). `face_identity` draws them with a fixed seed, carries each through
  `face_ict_core.build` as `ict_head` carries an expression, fades the move to 0 at the neck
  opening (8 rings) and writes one head OBJ per face; it first requires `build()` to give the
  head back (8.6e-7 mm; with another head, exit 2). `body_variant` moves only the FBX's Head
  mesh, faded to 0 within 30 mm of the Body mesh (without the fade the neck seam opened
  2.2–11.6 mm, measured on 8 faces; with it 0.0 mm). The 52 ARKit shapes are kept as they
  are, and on a new face they do not always work: of 40 faces drawn (seed 1805, sigma 1),
  8 kept the reference head's behaviour (rest 0 crossings, each eye ≤ 10 % visible at blink,
  jawOpen 0 turned / 0 crossing, mouthClose ≤ 34 turned / ≤ 65 crossing; criteria written
  before faces 13–40 were drawn). Of the 40, 18 cross at rest, 15 leave an eye more than
  10 % open at blink and 23 fail on jawOpen (a face can fail on several).
  `--crown-y MM --crown-band MM` fades the identity move out above the brow (full below
  crown-y − band, 0 from crown-y, smoothstep) so the skull stays the base head's; with
  `--crown-y 1611 --crown-band 20` (Spant's hat foot, 161.1 cm) Head vertices above 1611 mm
  moved 0.0002 mm in 8 FBXs, against 6.5–15.4 mm without (Spant lab 1347). The fade changes
  the face: 3 of 8 faces that passed the expression criteria before it failed after it.
  `--only face_NN,...` writes only those faces from the same draw.
- **Validate Unity** — checks the mesh + rig against Unity Humanoid
  requirements (bone names/hierarchy, scale, applied transforms, skin weights,
  UVs) and reports everything to fix *before* you export.
- **Verify Axis Mode** — exports a reference mesh in both axis modes plus a
  Unity 6 round-trip checklist, so you can confirm which mode your importer
  wants.

### Helpers

- **Project Setup Wizard** — scaffolds a `sculpt/ low/ textures/ exports/
  references/` folder layout with a starter `.blend`.
- **Visualisation overlays** — live polycount and mesh-stat readouts.
- **Save reminder** — nudges you to save painted textures before closing.

---

## Development & tests

PipeSculpt follows a "born clean" split adapted from the author's IronCore
conventions:

- **`*_core.py`** — pure Python, **no `bpy`**: all the testable logic (rig
  tables, UV/texel math, hair surface sampling, animation mirror/loop/breakdown
  math, ghost-frame selection, clip naming). Runs headlessly.
- **`*_ops.py`** — thin Blender operator/panel shells over the core.
- **`tests/`** — **360 `pytest` tests** that run without Blender
  (`python -m pytest tests/`); `conftest.py` loads the core modules directly so
  discovery never imports `bpy`.
- **`tests/api_audit.py`** + **`tests/verify_rig_axes.py`** — Blender-headless
  harnesses (`blender --background --python …`) that register the addon, exercise
  every operator, and assert no deprecated/removed API is used. Re-run on each
  Blender update to catch API drift.

```bash
python -m pytest tests/                                   # pure-logic tests
"<blender>" --background --python tests/api_audit.py      # API + operator smoke
"<blender>" --background --python tests/verify_rig_axes.py # rig/skeleton checks
python tests/verify_marv_roundtrip.py                     # Marv import vs native GTR (pip bpy)
python tests/verify_stretch.py character.fbx              # skin stretch at shoulder/hip (pip bpy)
python tests/verify_webbing.py character.fbx              # torso dragged by raised arms (pip bpy)
python tests/verify_folds.py character.fbx                # crumpled skin, rest and bent (pip bpy)
```

The headless harnesses also run with the `bpy` module from PyPI
(`pip install bpy==5.2.2`), which needs no Blender install.

---

## Project layout

| File | Role |
|------|------|
| `starters.py` · `workflow_ops.py` | sculpt starters + Start Sculpt / Add Detail / Retopo |
| `untangle_core.py` | relax + reproject where Quadriflow's mesh crumples |
| `manual_retopo_ops.py` | manual retopology helper |
| `uv_ops.py` · `paint_ops.py` · `palette_ops.py` | UV, texture paint, colour palette |
| `hair_core.py` · `hair_ops.py` | hair/fur presets, spawn, cards |
| `rigging.py` | GTR bone tables + Generate Rig |
| `marv_import_core.py` · `marv_import_ops.py` | Import Marv Body (OBJ groups + joints.json → GTR) |
| `tools/marv_to_unity.py` | headless import → retopo → UV → rig → validate → FBX, with a JSON report |
| `viewmodel_core.py` | which of `_Arms`, `_Head`, `_Body` each face goes to (`--split-viewmodel`) |
| `anim_core/ops` · `picker_*` · `clip_*` · `layer_*` · `onion_*` | animation toolkit |
| `bake_ops.py` · `export_ops.py` · `validator_*` | bake, Unity FBX, Humanoid validator |
| `ref_ops.py` · `project_*` · `viz_ops.py` · `handlers.py` | references, project wizard, overlays, save reminder |
| `pack.py` | build `pipe_sculpt.zip` |
| `MANUAL.md` · `SPIKE_SLOTTED_ACTIONS.md` · `ONION_SKIN_TEST.md` | tutorial + design/spike notes |

---

## Status

**v0.23.0** — the full sculpt-to-Unity pipeline plus the complete animation
module (pose/keying/loop, bone picker, clip manager, additive layers, onion
skin) are implemented. Measured 2026-10-19 with bpy 5.2.2: 353 headless tests
pass; `tests/api_audit.py` reports one problem (hair re-spawn: missing Surface
Deform modifier), the same on 3b0945e before the Marv import. 2026-11-01: Marv
FBXs with GTR Tags weights imported into Unity 6000.3.7f1 as valid Humanoid
avatars, and a Grenade Throw clip drove all of them in Play mode (seen by the
owner); the Heat-weighted FBXs have not been run in Unity yet.

Onion skinning's FK deform-capture is headless-verified; its **IK-driven**
deform-capture is verified only interactively (in Blender's background mode IK
constraints don't propagate to the mesh — a Blender limitation, not a feature
bug). See [`ONION_SKIN_TEST.md`](ONION_SKIN_TEST.md).

---

## Known limitations

- `Q` / `Shift+Q` only override Quick Favorites in **Sculpt** mode; brush slots
  map to Blender 5.x essentials brush names (with an `ALL`-library fallback).
- Initial voxel remesh is skipped in `--background` mode (no sculpt undo stack);
  Subsurf is preserved there so headless tests don't get raw geometry.
- Bake writes only to faces using the per-mesh bake material; multi-slot meshes
  get a warning. Curvature isn't baked (Substance derives a better one from the
  normal map).
- `tests/verify_webbing.py` counts torso vertices moved >2 cm by raised arms. It was
  calibrated on GTR Tags weights; with Heat weights, torso vertices near the armpit
  carry some upper-arm weight and move with it (Marv trunk: 279 / 463 vertices,
  max 6.8 cm, against 252–500 and 34–42 cm for the fused-arm case). Its 2 cm
  threshold does not separate the two; not recalibrated.
- IK pole-angle math is derived for the default rest pose; editing bones before
  Generate Rig can twist it. Import Marv Body adds no IK chains.
- The Humanoid starter's **A-Pose** and **Idle** presets do not move the mesh
  (measured: same vertex extents as T-Pose). `_apply_humanoid_pose` matches
  parts by object name, and the primitives keep Blender's default names.
- On the Humanoid starter voxel-remeshed at 2 cm, no vertex carries the
  `neck`, `clavicle.L` or `clavicle.R` tag: those bones deform nothing.
- `tests/verify_folds.py` with the default poses is red on every Marv body because of
  the elbow bent 100° (male 41 corners, female 31): the skin of the forearm meets the
  upper arm's. That is contact, not a rig fault; pass `--max-bend forearm.L:x:-100=N`
  to bound it.
- Quadriflow refuses meshes with any edge under 1e-4 on every axis (Blender's
  `mesh_is_manifold_consistent`). It used to do so with only a warning, and Retopo
  then reported success on the unchanged mesh. Retopo now fails with the reason.
- OBJ groups are per face, so a per-vertex tag cannot always survive the file
  (2.5 % changed in the round-trip check above).
- The validator requires `LeftShoulder`/`RightShoulder` and `Chest`, which Unity
  Humanoid itself treats as optional.
- **DECLARED** FBX axis mode ships with the *Verify Axis Mode* round-trip helper
  rather than a baked-in guarantee — confirm it against your importer once.
- Non-humanoid rigs beyond the six built-in types are a single-table edit in
  `rigging.py` (`_RIG_TABLES`).

---

## License & legal

Licensed under **GPL-3.0-or-later** (see [`LICENSE`](LICENSE)) to match
Blender's own license — use, modify, and redistribute under those terms.

The name "PipeSculpt" is also used by an unrelated Unity Asset Store product;
this addon is not affiliated with it. References to *Blender*, *Unity 6*, and
*FBX* are nominative use indicating compatibility only. The "Blender Secrets"
mention in `manual_retopo_ops.py` is editorial attribution for an inspirational
tutorial; no code is copied.
