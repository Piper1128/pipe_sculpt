"""The head as ICT-FaceKit's mesh on Marv's measures (face_ict_core, Marv lab H091).

    python3 tools/ict_head.py FACE.json OUT.obj [--report R.json] [--overlaps]
        [--no-pairs] [--no-eyes] [--no-cranium] [--no-ears]

FACE.json is marv.face/1 (mv-cli `face`). The --no-* flags are H091's controls. --overlaps
counts the faces passing through each other (overlapping_faces; slow, about a minute).
Exit 0 written, 2 could not build.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import face_ict_core  # noqa: E402
import face_ref_core  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("face")
    ap.add_argument("out")
    ap.add_argument("--report", default=None)
    ap.add_argument("--overlaps", action="store_true")
    ap.add_argument("--no-pairs", action="store_true", help="H086's seven pairs alone (H091's control)")
    ap.add_argument("--no-eyes", action="store_true", help="the eye rims where the spline puts them (H091's control)")
    ap.add_argument("--no-cranium", action="store_true", help="no scale to (46) (H091's control)")
    ap.add_argument("--no-ears", action="store_true", help="ICT's ears at their own size (H091's control)")
    ap.add_argument("--neck", action="store_true",
                    help="cut at Marv's junction and run down his neck; tags for marv_face (H092)")
    ap.add_argument("--neck-cut-only", action="store_true",
                    help="with --neck: the opening as cut, not moved onto Marv's frustum nor run down it "
                         "(a body with its own neck, MakeHuman's: Marv lab H094)")
    ap.add_argument("--neck-offset", type=float, default=0.0,
                    help="mm along the junction plane's normal (up > 0) to cut at instead (H094)")
    ap.add_argument("--clip-snap", type=float, default=None,
                    help="mm; kept vertices this close over the cut go onto it (H092; 0 is the control)")
    a = ap.parse_args(argv)
    try:
        with open(a.face, encoding="utf-8") as fh:
            face = json.load(fh)
        if face.get("schema") != "marv.face/1":
            print("not marv.face/1: %r" % face.get("schema"), file=sys.stderr)
            return 2
        verts, faces, rep = face_ict_core.build(face, pairs=not a.no_pairs, eyes=not a.no_eyes,
                                                cranium=not a.no_cranium, ears=not a.no_ears, neck=a.neck,
                                                clip_snap=a.clip_snap, neck_onto_frustum=not a.neck_cut_only,
                                                neck_offset_mm=a.neck_offset)
        if a.overlaps:
            pairs = face_ref_core.overlapping_faces(verts, faces, range(len(faces)))
            rep["self_overlap_pairs"] = [list(p) for p in pairs]
    except (OSError, ValueError, KeyError) as e:
        print("could not build: %s" % e, file=sys.stderr)
        return 2
    with open(a.out, "w", encoding="utf-8") as fh:
        fh.write("o Head\n")
        for name, ids in rep.get("tags", {}).items():
            fh.write("# tag %s %s\n" % (name, " ".join(str(v + 1) for v in ids)))
        for p in verts:
            fh.write("v %.6f %.6f %.6f\n" % tuple(p))
        for f in faces:
            fh.write("f " + " ".join(str(i + 1) for i in f) + "\n")
    if a.report:
        with open(a.report, "w", encoding="utf-8") as fh:
            json.dump(rep, fh, indent=1)
    print(json.dumps({"obj": a.out, "verts": len(verts), "faces": len(faces),
                      "head_circumference_mm": round(rep["head_circumference_mm"], 3)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
