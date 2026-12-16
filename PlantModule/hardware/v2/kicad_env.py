"""Finds KiCad 10's python module and stock footprints (macOS app, Linux package or the kicad/kicad docker image)."""
import os
import sys
from pathlib import Path

HERE = Path(__file__).parent
CANDIDATES = [
    Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"),
    Path("/usr/share/kicad/footprints"),
]
FP_DIR = Path(os.environ.get("KICAD10_FOOTPRINT_DIR") or next((p for p in CANDIDATES if p.exists()), CANDIDATES[-1]))

for sp in ("/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/lib/python3.9/"
           "site-packages",):
    if Path(sp).exists():
        sys.path.insert(0, sp)

import pcbnew  # noqa: E402


def load_fp(spec):
    lib, name = spec.split(":")
    libdir = HERE / "lib" / "carrier_v2.pretty" if lib == "carrier_v2" else FP_DIR / f"{lib}.pretty"
    fp = pcbnew.FootprintLoad(str(libdir), name)
    if fp is None:
        raise SystemExit(f"footprint not found: {spec} (looked in {libdir})")
    return fp


def mm(v):
    return pcbnew.FromMM(v)


def vec(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))
