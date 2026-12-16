"""Symbols and pad -> net mapping for carrier v2, shared by gen_sch.py and gen_pcb.py.

Stock symbols are vendored in lib/stock/ (one file per symbol, from the KiCad 10 library). The few that
KiCad does not have are drawn as boxes from design.CUSTOM_SYMBOLS. design.py may name a pin by number
or by name; a name that several pins share (GND, BAT, OUT, ...) means all of them.
"""
import re
from pathlib import Path

import design

HERE = Path(__file__).parent
PITCH = 2.54


def fmt(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


def extract_block(text, start_pat):
    start = text.index(start_pat)
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    raise ValueError(start_pat)


def box_symbol(lib_id, pins, value=None, width=7.62):
    """pins: [(number, name)]; first half on the left, rest on the right."""
    name = lib_id.split(":")[1]
    half = (len(pins) + 1) // 2
    top = (max(half, 1) - 1) * PITCH / 2
    h = top + PITCH
    lines = []
    for i, (num, pname) in enumerate(pins):
        left = i < half
        y = top - (i if left else i - half) * PITCH
        x = -(width + 2.54) if left else (width + 2.54)
        lines.append(f'\t\t\t(pin passive line (at {fmt(x)} {fmt(y)} {0 if left else 180}) (length 2.54) '
                     f'(name "{pname}" (effects (font (size 1.27 1.27)))) '
                     f'(number "{num}" (effects (font (size 1.27 1.27)))))')

    def prop(k, v, y, hide=""):
        return f'\t\t(property "{k}" "{v}" (at 0 {fmt(y)} 0) (effects (font (size 1.27 1.27)){hide}))'
    ref = "BT" if "Keystone" in name else "Q" if "FS8205" in name else "U"
    return "\n".join([
        f'\t(symbol "{lib_id}"',
        '\t\t(exclude_from_sim no) (in_bom yes) (on_board yes)',
        prop("Reference", ref, h + 1.27),
        prop("Value", value or name, -h - 1.27),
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


_cache = {}


def symbol_block(lib_id):
    """The symbol's lib_symbols block, named by its lib_id."""
    if lib_id not in _cache:
        if lib_id in design.CUSTOM_SYMBOLS:
            _cache[lib_id] = box_symbol(lib_id, design.CUSTOM_SYMBOLS[lib_id])
        else:
            lib, name = lib_id.split(":")
            fname = f"power_{name}" if lib == "power" else name
            text = (HERE / "lib" / "stock" / f"{fname}.kicad_sym").read_text()
            block = extract_block(text, f'(symbol "{name}"')
            _cache[lib_id] = block.replace(f'(symbol "{name}"', f'(symbol "{lib_id}"', 1)
    return _cache[lib_id]


def symbol_pins(block):
    """[(number, name, x, y, angle)] in library coordinates, one entry per number."""
    pins, seen = [], set()
    for m in re.finditer(r"\(pin\s+\w+\s+\w+\s*\(at\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\)", block):
        rest = block[m.end():m.end() + 800]
        name = re.search(r'\(name\s+"([^"]*)"', rest).group(1)
        num = re.search(r'\(number\s+"([^"]*)"', rest).group(1)
        if num in seen:
            continue
        seen.add(num)
        pins.append((num, name, float(m.group(1)), float(m.group(2)), float(m.group(3))))
    return pins


def clean(name):
    return name.replace("~{", "").replace("}", "")


def pad_nets(p):
    """{pin number: net or None} for every pin of the part's symbol."""
    spec = p["pins"]
    if "module" in spec:
        spec = dict(spec["module"], GND="GND", NC=None)
    out, used = {}, set()
    for num, name, *_ in symbol_pins(symbol_block(p["sym"])):
        if num in spec:
            out[num] = spec[num]
            used.add(num)
        elif clean(name) in spec:
            out[num] = spec[clean(name)]
            used.add(clean(name))
        else:
            raise SystemExit(f"{p['ref']}: pin {num} ({name}) of {p['sym']} has no net in design.py")
    unused = set(spec) - used
    if unused:
        raise SystemExit(f"{p['ref']}: design.py names pins that {p['sym']} does not have: {sorted(unused)}")
    return out


def pin_names(p):
    """{pin number: pin name} of the part's symbol."""
    return {num: name for num, name, *_ in symbol_pins(symbol_block(p["sym"]))}


def unconnected_net(p, num):
    """The net name KiCad gives an unconnected pin, so that PCB and schematic agree."""
    return f"unconnected-({p['ref']}-{pin_names(p)[num]}-Pad{num})"


def all_nets():
    """{net: [(ref, pin)]}"""
    nets = {}
    for p in design.PARTS:
        for num, net in pad_nets(p).items():
            if net:
                nets.setdefault(net, []).append((p["ref"], num))
    return nets


if __name__ == "__main__":
    nets = all_nets()
    single = {n: v for n, v in nets.items() if len(v) < 2}
    print(f"{len(design.PARTS)} parts, {len(nets)} nets; single-pin nets: {single or 'none'}")
