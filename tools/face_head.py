"""Build the quad head from Marv's face landmarks (marv.face/1) and write it as OBJ.

    python3 tools/face_head.py FACE.json OUT.obj [--report R.json]
        [--no-fit] [--no-anchors] [--no-widen] [--no-neck] [--no-neck-down] [--no-cranium] [--no-lids] [--no-reference] [--swap A B]

Pure Python (face_core.py), no Blender. The report holds the topology, the loops around
the eyes and the mouth, the flips per deformation step, every landmark's error and the
two ANSUR II arcs it reads (head circumference (46), bitragion chin arc (13)). Given
marv.face/1's `neck`, the head's neck opening is put on Marv's neck where the plane through
throat and nape cuts it, and the report adds the submandibular arc (14) (H072); the
head's own neck then runs down the frustum to a level ring where the body is the frustum
alone (H073). The
switches turn steps off for the controls in Marv's lab (H071, H072). Exit 0 when written,
2 when the input cannot be read or the head cannot be built.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import face_core  # noqa: E402
import face_ref_core  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("face")
    ap.add_argument("obj")
    ap.add_argument("--report")
    ap.add_argument("--no-fit", action="store_true")
    ap.add_argument("--no-anchors", action="store_true")
    ap.add_argument("--no-widen", action="store_true")
    ap.add_argument("--no-neck", action="store_true")
    ap.add_argument("--no-neck-down", action="store_true")
    ap.add_argument("--no-lids", action="store_true",
                    help="leave the eye holes off the eyeballs (Marv lab H078's control)")
    ap.add_argument("--no-cranium", action="store_true",
                    help="ignore marv.face/1's cranium (H076's control): the exterior's ellipsoid")
    ap.add_argument("--no-reference", action="store_true",
                    help="leave the face between the landmarks as the spline left it (Marv lab H086's control)")
    ap.add_argument("--levels", type=int, default=None,
                    help="Catmull-Clark passes over the cage (default face_core.FACE_LEVELS; 1 is Marv lab H088's control)")
    ap.add_argument("--arcs-whole-lower-face", action="store_true",
                    help="the arcs' back-off over the whole lower face, as H088 (Marv lab H089's control)")
    ap.add_argument("--lip-at-border", action="store_true",
                    help="lip line onto the reference's inner lip border, as H089 (Marv lab H090's control)")
    ap.add_argument("--swap", nargs=2, metavar=("A", "B"))
    a = ap.parse_args(argv)
    if a.arcs_whole_lower_face:
        face_core.ARC_BAND = False
    if a.lip_at_border:
        face_ref_core.LIP_FROM_CONTACT = False
    try:
        with open(a.face, encoding="utf-8") as fh:
            face = json.load(fh)
        if face.get("schema") != "marv.face/1":
            print("not marv.face/1: %r" % face.get("schema"), file=sys.stderr)
            return 2
        m, report = face_core.build_head(face, fit=not a.no_fit, anchors=not a.no_anchors,
                                         widen=not a.no_widen, neck=not a.no_neck,
                                         neck_down=not a.no_neck_down, cranium=not a.no_cranium, lids=not a.no_lids, reference=not a.no_reference,
                                         levels=a.levels, swap_targets=tuple(a.swap) if a.swap else None)
    except (OSError, ValueError, KeyError) as e:
        print("could not build: %s" % e, file=sys.stderr)
        return 2
    face_core.write_obj(m, a.obj)
    report["input"] = {"face": os.path.basename(a.face), "sex": face.get("sex"),
                       "height_mm": face.get("height_mm")}
    if a.report:
        with open(a.report, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(report, fh, indent=1, sort_keys=True)
            fh.write("\n")
    print(json.dumps({"obj": a.obj, "faces": len(m.faces),
                      "head_circumference_mm": round(report["head_circumference_mm"], 3),
                      "chin_arc_mm": round(report["chin_arc_mm"], 3)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
