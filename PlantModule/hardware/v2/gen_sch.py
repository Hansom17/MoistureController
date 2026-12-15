"""Writes carrier.kicad_sch and lib/carrier_v2.kicad_sym for carrier v2 from design.py.

Plain python3, no KiCad needed. Like the v1 generator, every pin gets a short wire and a global net
label, so the connectivity is exactly the tables in design.py; the layout is a review layout (parts in
blocks by function), not a drawn schematic.

Stock symbols are vendored in lib/stock/ (from the KiCad 10 library, kicad-symbols on GitLab) so the
file opens anywhere. The ICs that are not in the stock library get generated box symbols whose pin
NUMBERS are still their pin NAMES: they must be mapped to the real pads before a PCB is made.

    python3 gen_sch.py
"""
import math
import re
import uuid
from pathlib import Path

import design

HERE = Path(__file__).parent
NS = uuid.UUID("3b1c2d3e-0000-4000-8000-0000000c6c62")
ROOT_UUID = str(uuid.uuid5(NS, "root"))
PITCH = 2.54

STOCK_FILE = {  # lib_id -> (file in lib/stock, symbol name inside it)
    "Device:R": ("R", "R"), "Device:C": ("C", "C"), "Device:LED": ("LED", "LED"),
    "Device:D_Schottky": ("D_Schottky", "D_Schottky"), "Device:D_TVS": ("D_TVS", "D_TVS"),
    "Device:Thermistor_NTC": ("Thermistor_NTC", "Thermistor_NTC"),
    "Device:Q_PMOS": ("Q_PMOS", "Q_PMOS"), "Device:Q_NMOS": ("Q_NMOS", "Q_NMOS"),
    "Connector:Conn_01x02_Pin": ("Conn_01x02_Pin", "Conn_01x02_Pin"),
    "Connector:Conn_01x03_Pin": ("Conn_01x03_Pin", "Conn_01x03_Pin"),
    "Connector:Conn_01x04_Pin": ("Conn_01x04_Pin", "Conn_01x04_Pin"),
    "Connector_Generic:Conn_02x04_Odd_Even": ("Conn_02x04_Odd_Even", "Conn_02x04_Odd_Even"),
    "Switch:SW_Push": ("SW_Push", "SW_Push"), "Mechanical:MountingHole": ("MountingHole", "MountingHole"),
    "Jumper:SolderJumper_2_Bridged": ("SolderJumper_2_Bridged", "SolderJumper_2_Bridged"),
    "Power_Protection:USBLC6-2P6": ("USBLC6-2P6", "USBLC6-2P6"),
}


def uid(*parts):
    return str(uuid.uuid5(NS, "/".join(str(p) for p in parts)))


def fmt(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


def snap(v):
    return round(v / 1.27) * 1.27


def extract_block(text, start_pat):
    start = text.index(start_pat)
    depth, i = 0, start
    while True:
        c = text[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1


def symbol_pins(block):
    """[(number, x, y, angle)] in library coordinates."""
    pins = []
    for m in re.finditer(r"\(pin\s+\w+\s+\w+\s*\(at\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\)", block):
        num = re.search(r'\(number\s+"([^"]+)"', block[m.end():]).group(1)
        pins.append((num, float(m.group(1)), float(m.group(2)), float(m.group(3))))
    return pins


def stock_symbol(lib_id):
    fname, name = STOCK_FILE[lib_id]
    text = (HERE / "lib" / "stock" / f"{fname}.kicad_sym").read_text()
    block = extract_block(text, f'(symbol "{name}"')
    # rename the top symbol to its lib_id; sub-units keep their short names, as KiCad writes them
    return block.replace(f'(symbol "{name}"', f'(symbol "{lib_id}"', 1)


# --- generated box symbols for the ICs and the module -------------------------------------------

def box_symbol(lib_id, value, pins, width=10.16):
    """pins: [(number, name)]; first half on the left, rest on the right."""
    name = lib_id.split(":")[1]
    half = (len(pins) + 1) // 2
    rows = max(half, 1)
    top = (rows - 1) * PITCH / 2
    h = top + PITCH
    lines = []
    for i, (num, pname) in enumerate(pins):
        left = i < half
        row = i if left else i - half
        y = top - row * PITCH
        x = -(width + 2.54) if left else (width + 2.54)
        ang = 0 if left else 180
        lines.append(f'\t\t\t(pin passive line (at {fmt(x)} {fmt(y)} {ang}) (length 2.54) '
                     f'(name "{pname}" (effects (font (size 1.27 1.27)))) '
                     f'(number "{num}" (effects (font (size 1.27 1.27)))))')
    prop = lambda k, v, y, hide="": (  # noqa: E731
        f'\t\t(property "{k}" "{v}" (at 0 {fmt(y)} 0) (effects (font (size 1.27 1.27)){hide}))')
    return "\n".join([
        f'\t(symbol "{lib_id}"',
        '\t\t(exclude_from_sim no) (in_bom yes) (on_board yes)',
        prop("Reference", "U", h + 1.27),
        prop("Value", value, -h - 1.27),
        prop("Footprint", "", 0, " (hide yes)"),
        prop("Datasheet", "", 0, " (hide yes)"),
        f'\t\t(symbol "{name}_0_1"',
        f'\t\t\t(rectangle (start {fmt(-width)} {fmt(h)}) (end {fmt(width)} {fmt(-h)}) '
        '(stroke (width 0.254) (type default)) (fill (type background)))',
        '\t\t)',
        f'\t\t(symbol "{name}_1_1"',
        *lines,
        '\t\t)',
        '\t)',
    ])


def module_pins():
    """Real pad numbers of the ESP32-C6-MINI-1U; GND pads listed once each, NC pads left out."""
    signal = [(str(n), name) for n, name in sorted(design.MODULE_PADS.items())]
    gnd = [(str(n), "GND") for n in [1, 2, 11, 14] + list(range(36, 54))]
    return signal + gnd


def part_pins_and_nets(p):
    """(pins for a generated symbol or None for stock, {number: net})."""
    if "module" in p["pins"]:
        pins = module_pins()
        nets = {num: (design.MODULE_NETS.get(name) if name != "GND" else "GND") for num, name in pins}
        return pins, nets
    if p["sym"].startswith("carrier_v2:"):
        pins = [(k, k) for k in p["pins"]]
        return pins, dict(p["pins"])
    return None, dict(p["pins"])


# --- layout ---------------------------------------------------------------------------------------

GROUPS = [  # (group, title, column x, start y)
    ("module", "ESP32-C6-MINI-1U-H4", 40, 40),
    ("ui", "Buttons, LED, UART", 40, 200),
    ("usb", "USB-C (two footprints, fit one)", 130, 40),
    ("charge", "Charging: USB or solar -> BQ24074", 130, 150),
    ("cell", "18650: protection, reverse polarity, current jumper", 250, 40),
    ("power", "3V3 (RT9080) and the switched rail 3V3_EXT (TPS22917)", 250, 175),
    ("vbat", "Battery measurement (switched divider)", 250, 260),
    ("ports", "Sensor ports P1..P4: 3V3_EXT | SIG | GND", 370, 40),
    ("i2c", "I2C: TCA9517 isolates the sensor bus; BME280, VEML7700", 490, 40),
    ("out", "OUT1..OUT4: 2x4 header for an external pump/valve driver", 490, 230),
    ("mech", "Mounting holes 38 x 48 mm", 610, 40),
]


def build():
    lib_syms, gen_syms, body = {}, {}, []
    by_group = {g: [] for g, *_ in GROUPS}
    for p in design.PARTS:
        by_group[p["group"]].append(p)

    for g, title, gx, gy in GROUPS:
        body.append(f'\t(text "{title}" (at {fmt(gx - 8)} {fmt(gy - 14)} 0) '
                    f'(effects (font (size 2.2 2.2)) (justify left)) (uuid "{uid("t", g)}"))')
        x, y, col_w = gx, gy, 0.0
        per_col = 9 if g in ("ports", "out") else 99
        count = 0
        for p in by_group[g]:
            gen_pins, nets = part_pins_and_nets(p)
            if gen_pins is not None:
                if p["sym"] not in gen_syms:
                    width = 15.24 if "module" in p["pins"] else 10.16
                    gen_syms[p["sym"]] = box_symbol(p["sym"], p["value"], gen_pins, width)
                block = gen_syms[p["sym"]]
            else:
                if p["sym"] not in lib_syms:
                    lib_syms[p["sym"]] = stock_symbol(p["sym"])
                block = lib_syms[p["sym"]]
            pins = symbol_pins(block)
            ys = [py for _, _, py, _ in pins] or [0]
            xs = [px for _, px, _, _ in pins] or [0]
            h = (max(ys) - min(ys)) + 14
            w = (max(xs) - min(xs)) + 34
            if count and (count % per_col == 0 or y + h > 380):
                x, y = x + col_w + 6, gy
                col_w = 0.0
            cx, cy = snap(x + w / 2 - 17 + 12), snap(y + max(ys) + 6)
            col_w = max(col_w, w)
            count += 1
            y += h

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
                dx = -round(math.cos(math.radians(ang)))
                dy = round(math.sin(math.radians(ang)))
                ex, ey = sx + dx * 5.08, sy + dy * 5.08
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

    head = [
        "(kicad_sch",
        "\t(version 20251024)",
        '\t(generator "carrier_v2_gen")',
        '\t(generator_version "1")',
        f'\t(uuid "{ROOT_UUID}")',
        '\t(paper "A1")',
        '\t(title_block (title "Moisture controller carrier v2") (rev "draft") '
        '(comment 1 "Generated by PlantModule/hardware/v2/gen_sch.py from design.py - do not edit connectivity here") '
        '(comment 2 "Generated IC symbols: pin numbers are still pin names, map them before the PCB"))',
        "\t(lib_symbols",
        *["\t" + s.replace("\n", "\n\t") for s in lib_syms.values()],
        *[s for s in gen_syms.values()],
        "\t)",
    ]
    tail = ['\t(sheet_instances (path "/" (page "1")))', ")"]
    (HERE / "carrier.kicad_sch").write_text("\n".join(head + body + tail) + "\n")

    lib = ["(kicad_symbol_lib", "\t(version 20251024)", '\t(generator "carrier_v2_gen")',
           *gen_syms.values(), ")"]
    (HERE / "lib" / "carrier_v2.kicad_sym").write_text("\n".join(lib) + "\n")
    return len(design.PARTS)


def lcsc(p):
    v = p["value"]
    keys = {"SS14": "SS14", "ESD9L5.0ST5G": "ESD9L5.0ST5G"}
    return design.LCSC.get(v, design.LCSC.get(keys.get(v, ""), ""))


if __name__ == "__main__":
    n = build()
    print(f"wrote carrier.kicad_sch ({n} parts) and lib/carrier_v2.kicad_sym")
