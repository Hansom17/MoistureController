"""Dumps courtyard and pad geometry of every part, at 0/90/180/270 degrees, to build/fp_geometry.json.
Input for place.py (which runs without KiCad). Run with KiCad's python."""
import json

import design
from kicad_env import HERE, load_fp, pcbnew, vec

out = {}
for p in design.PARTS:
    if p["fp"] in out:
        continue
    fp = load_fp(p["fp"])
    rots = {}
    for rot in (0, 90, 180, 270):
        fp.SetPosition(vec(0, 0))
        fp.SetOrientationDegrees(rot)
        cy = fp.GetCourtyard(pcbnew.F_CrtYd)
        bb = cy.BBox() if cy.OutlineCount() else fp.GetBoundingBox(False)
        pads = [(pd.GetNumber(), pcbnew.ToMM(pd.GetPosition().x), pcbnew.ToMM(pd.GetPosition().y))
                for pd in fp.Pads()]
        rots[rot] = {"box": [pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()),
                             pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom())], "pads": pads}
    out[p["fp"]] = rots
(HERE / "build").mkdir(exist_ok=True)
(HERE / "build" / "fp_geometry.json").write_text(json.dumps(out, indent=0))
print(f"{len(out)} footprints")
