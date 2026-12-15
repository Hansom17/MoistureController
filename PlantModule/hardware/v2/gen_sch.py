"""Writes carrier.kicad_sch and lib/carrier_v2.kicad_sym for carrier v2 from design.py.

Plain python3, no KiCad needed. Like the v1 generator, every pin gets a short wire and a global net
label, so the connectivity is exactly the tables in design.py; the layout is a review layout (parts in
blocks by function), not a drawn schematic.

Stock symbols are vendored in lib/stock/ (KiCad 10 library) so the file opens anywhere. The parts in
design.CUSTOM_SYMBOLS are drawn as boxes with the datasheet pad numbers (netlist.py).

    python3 gen_sch.py
"""
import math
import re
import uuid
from pathlib import Path

import design
from netlist import fmt, pad_nets, symbol_block, symbol_pins

HERE = Path(__file__).parent
NS = uuid.UUID("3b1c2d3e-0000-4000-8000-0000000c6c62")
ROOT_UUID = str(uuid.uuid5(NS, "root"))



def uid(*parts):
    return str(uuid.uuid5(NS, "/".join(str(p) for p in parts)))


def snap(v):
    return round(v / 1.27) * 1.27


# --- layout ---------------------------------------------------------------------------------------

GROUPS = [  # (group, title), placed top to bottom, parts left to right
    ("module", "ESP32-C6-MINI-1U-H4"),
    ("ui", "Buttons, LED, UART"),
    ("usb", "USB-C (two footprints, fit one)"),
    ("charge", "Charging: USB or solar -> BQ24074"),
    ("cell", "18650: protection, reverse polarity, current jumper"),
    ("power", "3V3 (RT9080) and the switched rail 3V3_EXT (TPS22917)"),
    ("vbat", "Battery measurement (switched divider)"),
    ("ports", "Sensor ports P1..P4: 3V3_EXT | SIG | GND"),
    ("i2c", "I2C: TCA9517 isolates the sensor bus; BME280, VEML7700"),
    ("out", "OUT1..OUT4: 2x4 header for an external pump/valve driver"),
    ("mech", "Mounting holes 38 x 48 mm"),
]
SHEET_W, SHEET_H = 841.0, 594.0  # A1
COL_W = 270.0
MARGIN = 15.0
WIRE = 5.08


def direction(ang):
    """Unit vector (schematic coordinates, y down) from the pin's connection point away from the body."""
    dx = -round(math.cos(math.radians(ang)))
    dy = round(math.sin(math.radians(ang)))
    return dx, dy


def label_len(net):
    return 1.0 * len(net) * 1.27 + 3.0


def extent(pins, nets):
    """Bounding box (x0, y0, x1, y1) of a part with its wires and labels, relative to the symbol origin."""
    xs, ys = [0.0], [0.0]
    for num, px, py, ang in pins:
        sx, sy = px, -py
        dx, dy = direction(ang)
        reach = WIRE + (label_len(nets[num]) if nets.get(num) else 1.0)
        xs += [sx, sx + dx * reach]
        ys += [sy, sy + dy * reach]
        if dy:  # vertical label text is about 2 mm wide
            xs += [sx - 2, sx + 2]
        else:
            ys += [sy - 2, sy + 2]
    return min(xs) - 3, min(ys) - 6, max(xs) + 3, max(ys) + 3


def build():
    lib_syms, gen_syms, body = {}, {}, []
    by_group = {g: [] for g, _ in GROUPS}
    for p in design.PARTS:
        by_group[p["group"]].append(p)

    y_band, x_base = MARGIN + 10, MARGIN
    for g, title in GROUPS:
        if y_band > SHEET_H - 90:
            y_band, x_base = MARGIN + 10, x_base + COL_W
        body.append(f'\t(text "{title}" (at {fmt(x_base)} {fmt(y_band)} 0) '
                    f'(effects (font (size 2.5 2.5) bold) (justify left)) (uuid "{uid("t", g)}"))')
        x, row_top, row_h = x_base, y_band + 6, 0.0
        for p in by_group[g]:
            nets = pad_nets(p)
            block = symbol_block(p["sym"])
            (gen_syms if p["sym"].startswith("carrier_v2:") else lib_syms)[p["sym"]] = block
            pins = [(num, px, py, a) for num, _, px, py, a in symbol_pins(block)]
            x0, y0, x1, y1 = extent(pins, nets)
            if x + (x1 - x0) > x_base + COL_W - 10:
                x, row_top, row_h = x_base, row_top + row_h + 4, 0.0
            cx, cy = snap(x - x0), snap(row_top - y0)
            x += (x1 - x0) + 4
            row_h = max(row_h, y1 - y0)
            ys = [py for _, _, py, _ in pins] or [0]

            bom = "no" if p["sym"] in ("Mechanical:MountingHole", "Jumper:SolderJumper_2_Bridged") else "yes"
            dnp = "yes" if p.get("dnp") else "no"
            inst_pins = "".join(f'\n\t\t(pin "{num}" (uuid "{uid("pin", p["ref"], num)}"))'
                                for num, *_ in pins)
            desc = p["desc"].replace('"', "'")
            body.append(
                f'\t(symbol (lib_id "{p["sym"]}") (at {fmt(cx)} {fmt(cy)} 0) (unit 1)\n'
                f'\t\t(exclude_from_sim no) (in_bom {bom}) (on_board yes) (dnp {dnp})\n'
                f'\t\t(uuid "{uid("sym", p["ref"])}")\n'
                f'\t\t(property "Reference" "{p["ref"]}" (at {fmt(cx + 2.54)} {fmt(cy - max(ys) - 3.2)} 0) '
                f'(effects (font (size 1.27 1.27)) (justify left)))\n'
                f'\t\t(property "Value" "{p["value"]}" (at {fmt(cx + 2.54)} {fmt(cy - max(ys) - 1.6)} 0) '
                f'(effects (font (size 1.27 1.27)) (justify left)))\n'
                f'\t\t(property "Footprint" "{p["fp"]}" (at {fmt(cx)} {fmt(cy)} 0) '
                f'(effects (font (size 1.27 1.27)) (hide yes)))\n'
                f'\t\t(property "Datasheet" "" (at {fmt(cx)} {fmt(cy)} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
                f'\t\t(property "Description" "{desc}" (at {fmt(cx)} {fmt(cy)} 0) '
                f'(effects (font (size 1.27 1.27)) (hide yes)))\n'
                f'\t\t(property "LCSC" "{lcsc(p)}" (at {fmt(cx)} {fmt(cy)} 0) '
                f'(effects (font (size 1.27 1.27)) (hide yes)))'
                f'{inst_pins}\n'
                f'\t\t(instances (project "carrier" (path "/{ROOT_UUID}" '
                f'(reference "{p["ref"]}") (unit 1))))\n\t)')

            for num, px, py, ang in pins:
                net = nets.get(num)
                sx, sy = cx + px, cy - py
                dx, dy = direction(ang)
                ex, ey = sx + dx * WIRE, sy + dy * WIRE
                if net is None:
                    body.append(f'\t(no_connect (at {fmt(sx)} {fmt(sy)}) (uuid "{uid("nc", p["ref"], num)}"))')
                    continue
                angle = {(1, 0): 0, (0, -1): 90, (-1, 0): 180, (0, 1): 270}[(dx, dy)]
                body.append(f'\t(wire (pts (xy {fmt(sx)} {fmt(sy)}) (xy {fmt(ex)} {fmt(ey)})) '
                            f'(stroke (width 0) (type default)) (uuid "{uid("w", p["ref"], num)}"))')
                body.append(
                    f'\t(global_label "{net}" (shape passive) (at {fmt(ex)} {fmt(ey)} {angle}) '
                    f'(effects (font (size 1.27 1.27)) (justify left)) (uuid "{uid("l", p["ref"], num)}")\n'
                    f'\t\t(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {fmt(ex)} {fmt(ey)} 0) '
                    f'(effects (font (size 1.27 1.27)) (hide yes))))')

        y_band = row_top + row_h + 14

    head = [
        "(kicad_sch",
        "\t(version 20251024)",
        '\t(generator "carrier_v2_gen")',
        '\t(generator_version "1")',
        f'\t(uuid "{ROOT_UUID}")',
        '\t(paper "A1")',
        '\t(title_block (title "Moisture controller carrier v2") (rev "draft") '
        '(comment 1 "Generated by PlantModule/hardware/v2/gen_sch.py from design.py - do not edit connectivity here") '
        '(comment 2 "Stock KiCad 10 symbols, custom boxes for FS8205A, RT9080, VEML7700, Keystone 54"))',
        "\t(lib_symbols",
        *lib_syms.values(),
        *gen_syms.values(),
        "\t)",
    ]
    tail = ['\t(sheet_instances (path "/" (page "1")))', ")"]
    (HERE / "carrier.kicad_sch").write_text("\n".join(head + body + tail) + "\n")

    lib = ["(kicad_symbol_lib", "\t(version 20251024)", '\t(generator "carrier_v2_gen")',
           *gen_syms.values(), ")"]
    (HERE / "lib" / "carrier_v2.kicad_sym").write_text("\n".join(lib) + "\n")
    return len(design.PARTS)


LCSC_BY_FP = {design.FP_XH2: "XH2", design.FP_XH3: "XH3", design.FP_XH4: "XH4", design.FP_PH2: "PH2",
              design.FP_HDR3: "HDR1x3", design.FP_HDR2x4: "HDR2x4", design.FP_SW: "TS-1187A"}


def lcsc(p):
    """LCSC number from design.LCSC, by value or (connectors, buttons) by footprint."""
    return design.LCSC.get(p["value"]) or design.LCSC.get(LCSC_BY_FP.get(p["fp"], ""), "")


if __name__ == "__main__":
    n = build()
    print(f"wrote carrier.kicad_sch ({n} parts) and lib/carrier_v2.kicad_sym")
