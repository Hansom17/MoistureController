"""Writes the footprints that KiCad 10 does not ship into lib/carrier_v2.pretty.

  ESP32-C6-MINI-1U    pads of the stock ESP32-C6-MINI-1 (same pad pattern), body 13.2 x 12.5 mm, no antenna
                      keepout (u.FL on the module). Needs the stock footprint as input: pass the KiCad
                      footprint folder, e.g. /usr/share/kicad/footprints.
  VEML7700            Vishay VEML7700-TT, "top view" pad layout from the datasheet (rev 1.5, p. 10):
                      4 x 0.7 x 1.6 mm at 1.27 mm, body 6.8 x 3.0 mm.
  USB_C_Vertical_TYPE-C-31-M-06
                      HRO TYPE-C-31-M-06 recommended layout: 2 x 12 pads 0.3 x 0.85 mm at 0.5 mm, rows at
                      +-0.835 mm; 4 shell legs drill 0.7 / pad 1.1 at (+-2.4, +-2.15); pegs: round 0.65 at
                      (-3.75, 0), slot 1.0 x 0.6 at (3.75, 0). Only the USB 2.0 pads are numbered.

    python3 gen_footprints.py /usr/share/kicad/footprints
"""
import re
import sys
import uuid
from pathlib import Path

OUT = Path(__file__).parent / "lib" / "carrier_v2.pretty"
NS = uuid.UUID("3b1c2d3e-0000-4000-8000-0000000c6c63")


def uid(*a):
    return str(uuid.uuid5(NS, "/".join(map(str, a))))


def f(v):
    return f"{v:.4f}".rstrip("0").rstrip(".")


def header(name, descr, attr="smd"):
    return [f'(footprint "{name}"', '\t(version 20241229)', '\t(generator "carrier_v2_gen")',
            '\t(layer "F.Cu")', f'\t(descr "{descr}")', f'\t(attr {attr})']


def text(kind, value, x, y, layer, hide=False):
    h = " (hide yes)" if hide else ""
    return (f'\t(property "{kind}" "{value}" (at {f(x)} {f(y)} 0) (layer "{layer}"){h} '
            f'(uuid "{uid(kind, value, x, y)}") (effects (font (size 0.8 0.8) (thickness 0.12))))')


def rect(x0, y0, x1, y1, layer, w=0.1):
    return (f'\t(fp_rect (start {f(x0)} {f(y0)}) (end {f(x1)} {f(y1)}) (stroke (width {w}) (type solid)) '
            f'(fill no) (layer "{layer}") (uuid "{uid("r", x0, y0, x1, y1, layer)}"))')


def smd(num, x, y, w, h, shape="roundrect"):
    rr = " (roundrect_rratio 0.25)" if shape == "roundrect" else ""
    return (f'\t(pad "{num}" smd {shape} (at {f(x)} {f(y)}) (size {f(w)} {f(h)}) '
            f'(layers "F.Cu" "F.Mask" "F.Paste"){rr} (uuid "{uid("p", num, x, y)}"))')


def write(name, lines):
    (OUT / f"{name}.kicad_mod").write_text("\n".join(lines + [")"]) + "\n")


def esp32_c6_mini_1u(stock_dir):
    src = (Path(stock_dir) / "RF_Module.pretty" / "ESP32-C6-MINI-1.kicad_mod").read_text()
    pads = []
    for m in re.finditer(r'\n\t\(pad ', src):
        depth, i = 0, m.start() + 2
        for j in range(i, len(src)):
            depth += src[j] == "("
            depth -= src[j] == ")"
            if depth == 0:
                pads.append("\t" + src[i:j + 1])
                break
    assert len(pads) == 61, len(pads)
    lines = header("ESP32-C6-MINI-1U", "ESP32-C6-MINI-1U(-H4), 13.2 x 12.5 mm, u.FL antenna connector; "
                   "pads as the stock ESP32-C6-MINI-1")
    lines += [text("Reference", "REF**", 0, -8, "F.SilkS"), text("Value", "ESP32-C6-MINI-1U", 0, 7, "F.Fab"),
              rect(-6.6, -6.9, 6.6, 5.6, "F.Fab"), rect(-6.75, -7.05, 6.75, 5.75, "F.SilkS", 0.12),
              rect(-6.95, -7.15, 6.95, 5.95, "F.CrtYd", 0.05)]
    lines.append(f'\t(fp_circle (center -7.3 -4) (end -7.1 -4) (stroke (width 0.12) (type solid)) (fill yes) '
                 f'(layer "F.SilkS") (uuid "{uid("pin1")}"))')
    write("ESP32-C6-MINI-1U", lines + pads)


def veml7700():
    lines = header("VEML7700", "Vishay VEML7700-TT ambient light sensor, top view (light from above)")
    lines += [text("Reference", "REF**", 0, -2, "F.SilkS"), text("Value", "VEML7700", 0, 3.6, "F.Fab"),
              rect(-3.4, -0.7, 3.4, 2.3, "F.Fab"), rect(-3.55, -1.05, 3.55, 2.45, "F.SilkS", 0.12),
              rect(-3.7, -1.2, 3.7, 2.6, "F.CrtYd", 0.05)]
    for n, x in enumerate((-1.905, -0.635, 0.635, 1.905), 1):
        lines.append(smd(n, x, 0, 0.7, 1.6))
    write("VEML7700", lines)


def usb_c_vertical():
    lines = header("USB_C_Vertical_TYPE-C-31-M-06",
                   "HRO TYPE-C-31-M-06 vertical USB-C receptacle (LCSC C129019), USB 2.0 pads numbered",
                   attr="smd")
    lines += [text("Reference", "REF**", 0, -3.2, "F.SilkS"), text("Value", "TYPE-C-31-M-06", 0, 3.4, "F.Fab"),
              rect(-4.47, -1.58, 4.47, 1.58, "F.Fab"), rect(-4.62, -2.85, 4.62, 2.85, "F.CrtYd", 0.05)]
    used = {"A1", "A4", "A5", "A6", "A7", "A8", "A9", "A12", "B1", "B4", "B5", "B6", "B7", "B8", "B9", "B12"}
    for n in range(1, 13):
        a, b = f"A{n}", f"B{n}"
        lines.append(smd(a if a in used else "", -2.75 + (n - 1) * 0.5, -0.835, 0.3, 0.85, "rect"))
        lines.append(smd(b if b in used else "", 2.75 - (n - 1) * 0.5, 0.835, 0.3, 0.85, "rect"))
    for x in (-2.4, 2.4):
        for y in (-2.15, 2.15):
            lines.append(f'\t(pad "SH" thru_hole circle (at {f(x)} {f(y)}) (size 1.1 1.1) (drill 0.7) '
                         f'(layers "*.Cu" "*.Mask") (uuid "{uid("sh", x, y)}"))')
    lines.append(f'\t(pad "" np_thru_hole circle (at -3.75 0) (size 0.65 0.65) (drill 0.65) '
                 f'(layers "*.Cu" "*.Mask") (uuid "{uid("np1")}"))')
    lines.append(f'\t(pad "" np_thru_hole oval (at 3.75 0) (size 1.0 0.6) (drill oval 1.0 0.6) '
                 f'(layers "*.Cu" "*.Mask") (uuid "{uid("np2")}"))')
    write("USB_C_Vertical_TYPE-C-31-M-06", lines)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    esp32_c6_mini_1u(sys.argv[1] if len(sys.argv) > 1 else "/usr/share/kicad/footprints")
    veml7700()
    usb_c_vertical()
    print("wrote", sorted(p.name for p in OUT.iterdir()))
