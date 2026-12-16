"""Writes the carrier v2 schematic from design.py: a root sheet with two sub-sheets.

    carrier.kicad_sch          root: the two sheet symbols
    carrier_mcu.kicad_sch      ESP32-C6 module, reset/boot, button, LED, UART, USB-C, sensor ports, I2C, outputs
    carrier_power.kicad_sch    solar and USB input, charger, cell and protection, 3V3, 3V3_EXT, battery measurement

Plain python3, no KiCad needed. design.py stays the single source of truth for parts and nets; this file
only says where things go. Inside a block the parts are wired; between blocks and sheets the nets meet
through power symbols (GND, +3V3, 3V3_EXT, VSYS, BAT, VBUS) and global labels. check_sch.py compares
KiCad's netlist of these sheets with design.py, so a drawing mistake cannot change the circuit unnoticed.

Coordinates are in grid units of 2.54 mm (u), y down, as KiCad draws.

    python3 gen_sch.py
"""
import math
import uuid
from pathlib import Path

import design
from netlist import fmt, pad_nets, pin_names, symbol_block, symbol_pins

HERE = Path(__file__).parent
NS = uuid.UUID("3b1c2d3e-0000-4000-8000-0000000c6c62")
U = 2.54
PARTS = {p["ref"]: p for p in design.PARTS}
POWER_NETS = {"GND", "+3V3", "3V3_EXT", "VSYS", "BAT", "VBUS"}  # drawn as power symbols
DIRS = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}


def uid(*parts):
    return str(uuid.uuid5(NS, "/".join(str(p) for p in parts)))


ROOT_UUID = uid("root")
SHEETS = {  # file stem: (title, sheet uuid, paper)
    "carrier_mcu": ("ESP32 und IO", uid("sheet", "mcu"), "A1"),
    "carrier_power": ("Stromversorgung", uid("sheet", "power"), "A3"),
}
SHEET_OF = {}  # ref -> file stem, filled while drawing

LCSC_BY_FP = {design.FP_XH2: "XH2", design.FP_XH3: "XH3", design.FP_XH4: "XH4", design.FP_PH2: "PH2",
              design.FP_HDR3: "HDR1x3", design.FP_HDR2x4: "HDR2x4", design.FP_SW: "TS-1187A"}


def lcsc(p):
    """LCSC number from design.LCSC, by value or (connectors, buttons) by footprint."""
    return design.LCSC.get(p["value"]) or design.LCSC.get(LCSC_BY_FP.get(p["fp"], ""), "")


def symbol_path(ref):
    """Path of a part's symbol as the PCB stores it: /sheet uuid/symbol uuid."""
    if not SHEET_OF:
        build(write=False)
    return f"/{SHEETS[SHEET_OF[ref]][1]}/{uid('sym', ref)}"


def mm(v):
    return fmt(v * U)


def rot(x, y, r):
    """Library offset (x right, y up) -> sheet offset (y down) for a symbol rotated r degrees CCW."""
    y = -y
    a = math.radians(r)
    c, s = round(math.cos(a)), round(math.sin(a))
    return x * c + y * s, -x * s + y * c


class Sheet:
    def __init__(self, stem):
        self.stem = stem
        self.title, self.uuid, self.paper = SHEETS[stem]
        self.items, self.libs, self.pins = [], {}, {}
        self.n = 0

    def _id(self, *a):
        self.n += 1
        return uid(self.stem, self.n, *a)

    # --- symbols ---------------------------------------------------------------------------------
    def _symbol(self, lib_id, ref, value, x, y, r, fields=None, in_bom=True, on_board=True, dnp=False):
        block = symbol_block(lib_id)
        self.libs[lib_id] = block
        pins = symbol_pins(block)
        sx, sy = x * U, y * U
        power = ref.startswith("#")
        if power:
            # value text away from the pin: above an upward symbol, below GND
            vx, vy = rot(0, 2.2 if lib_id != "power:GND" else -3.2, r)
            props = [("Reference", ref, sx, sy, True), ("Value", value, sx + vx, sy + vy, lib_id == "power:PWR_FLAG")]
        else:
            props = [("Reference", ref, sx + 2.6, sy - 2.2, False), ("Value", value, sx + 2.6, sy + 2.2, False)]
        for k, v in (fields or {}).items():
            props.append((k, v, sx, sy, True))
        dnp_s = "yes" if dnp else "no"
        lines = [f'\t(symbol (lib_id "{lib_id}") (at {fmt(sx)} {fmt(sy)} {r}) (unit 1)',
                 f'\t\t(exclude_from_sim no) (in_bom {"yes" if in_bom else "no"}) '
                 f'(on_board {"yes" if on_board else "no"}) (dnp {dnp_s})',
                 f'\t\t(uuid "{uid("sym", ref)}")']
        for k, v, px, py, hide in props:
            h = " (hide yes)" if hide else ""
            v = str(v).replace('"', "'")
            just = "" if power else " (justify left)"
            lines.append(f'\t\t(property "{k}" "{v}" (at {fmt(px)} {fmt(py)} 0) '
                         f'(effects (font (size 1.27 1.27)){just}{h}))')
        for num, *_ in pins:
            lines.append(f'\t\t(pin "{num}" (uuid "{uid("pin", self.stem, ref, num)}"))')
        lines.append(f'\t\t(instances (project "carrier" (path "/{ROOT_UUID}/{self.uuid}" '
                     f'(reference "{ref}") (unit 1))))')
        lines.append('\t)')
        self.items.append("\n".join(lines))
        out = {}
        for num, _, px, py, _ in pins:
            dx, dy = rot(px / U, py / U, r)
            out[num] = (round(x + dx, 3), round(y + dy, 3))
        return out

    def part(self, ref, x, y, r=0):
        """Place a design.py part. Returns {pin number: (x, y)}."""
        p = PARTS[ref]
        assert ref not in SHEET_OF, f"{ref} placed twice"
        SHEET_OF[ref] = self.stem
        bom = not p["sym"].startswith(("Mechanical:", "Jumper:"))
        pins = self._symbol(p["sym"], ref, p["value"], x, y, r,
                            {"Footprint": p["fp"], "Datasheet": "", "Description": p["desc"], "LCSC": lcsc(p)},
                            in_bom=bom, dnp=p.get("dnp", False))
        self.pins[ref] = pins
        return pins

    def pin(self, ref, name):
        """Position of a pin, by number or (first) name."""
        pins = self.pins[ref]
        if name in pins:
            return pins[name]
        hits = [n for n, nm in pin_names(PARTS[ref]).items() if nm.replace("~{", "").replace("}", "") == name]
        assert hits, (ref, name)
        return pins[hits[0]]

    def power(self, net, at, direction=None):
        """Power symbol at a point, pointing `direction` (default: GND down, the others up)."""
        self.n += 1
        lib = "power:GND" if net == "GND" else "power:VCC"
        direction = direction or ("down" if net == "GND" else "up")
        r = ({"down": 0, "right": 90, "up": 180, "left": 270} if net == "GND" else
             {"up": 0, "left": 90, "down": 180, "right": 270})[direction]
        self._symbol(lib, f"#PWR{self.stem[-3:]}{self.n:03d}", net, at[0], at[1], r, in_bom=False, on_board=False)

    def flag(self, at):
        self.n += 1
        self._symbol("power:PWR_FLAG", f"#FLG{self.stem[-3:]}{self.n:03d}", "PWR_FLAG", at[0], at[1], 0,
                     in_bom=False, on_board=False)

    # --- wires and labels ------------------------------------------------------------------------
    def wire(self, *pts):
        for a, b in zip(pts, pts[1:]):
            if a != b:
                self.items.append(f'\t(wire (pts (xy {mm(a[0])} {mm(a[1])}) (xy {mm(b[0])} {mm(b[1])})) '
                                  f'(stroke (width 0) (type default)) (uuid "{self._id("w")}"))')

    def junction(self, at):
        self.items.append(f'\t(junction (at {mm(at[0])} {mm(at[1])}) (diameter 0) (color 0 0 0 0) '
                          f'(uuid "{self._id("j")}"))')

    def label(self, net, at, direction="left"):
        """Global label whose connection point is `at`; its text runs towards `direction`."""
        ang = {"right": 0, "up": 90, "left": 180, "down": 270}[direction]
        just = "left" if direction in ("right", "up") else "right"
        self.items.append(
            f'\t(global_label "{net}" (shape passive) (at {mm(at[0])} {mm(at[1])} {ang}) (fields_autoplaced yes) '
            f'(effects (font (size 1.27 1.27)) (justify {just})) (uuid "{self._id("l")}")\n'
            f'\t\t(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {mm(at[0])} {mm(at[1])} 0) '
            f'(effects (font (size 1.27 1.27)) (hide yes))))')

    def local(self, net, at):
        """Name the net of the wire through `at` (a small global label, so the PCB net keeps the plain name)."""
        self.items.append(
            f'\t(global_label "{net}" (shape passive) (at {mm(at[0])} {mm(at[1])} 0) (fields_autoplaced yes) '
            f'(effects (font (size 1 1)) (justify left)) (uuid "{self._id("ll")}")\n'
            f'\t\t(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {mm(at[0])} {mm(at[1])} 0) '
            f'(effects (font (size 1 1)) (hide yes))))')

    def nc(self, at):
        self.items.append(f'\t(no_connect (at {mm(at[0])} {mm(at[1])}) (uuid "{self._id("nc")}"))')

    def text(self, s, at, size=1.5, bold=False):
        b = " bold" if bold else ""
        self.items.append(f'\t(text "{s}" (exclude_from_sim no) (at {mm(at[0])} {mm(at[1])} 0) '
                          f'(effects (font (size {size} {size}){b}) (justify left)) (uuid "{self._id("t")}"))')

    def frame(self, x0, y0, x1, y1, title, note=None):
        self.items.append(f'\t(rectangle (start {mm(x0)} {mm(y0)}) (end {mm(x1)} {mm(y1)}) '
                          f'(stroke (width 0.3) (type dash) (color 72 72 160 1)) (fill (type none)) '
                          f'(uuid "{self._id("f")}"))')
        self.text(title, (x0 + 1, y0 + 1.5), 2.2, True)
        if note:
            self.text(note, (x0 + 1, y1 - 1), 1.3)

    # --- common patterns -------------------------------------------------------------------------
    def end(self, at, net, direction):
        """Terminate a wire end with a power symbol or a global label for `net`."""
        if net in POWER_NETS:
            self.power(net, at, direction if net != "GND" or direction != "up" else "down")
        else:
            self.label(net, at, direction)

    def stub(self, at, direction, net, length=2):
        """Wire from a pin `length` u towards `direction`, ending in a label or power symbol."""
        d = DIRS[direction]
        e = (at[0] + d[0] * length, at[1] + d[1] * length)
        self.wire(at, e)
        self.end(e, net, direction)
        return e

    def hang(self, ref, node, down=True, other=None):
        """Two-pin part hanging vertically from `node`; `other` is the net of the far pin.

        The part is turned so that the pin design.py gives `other` is the far one."""
        flip = bool(other) and pad_nets(PARTS[ref]).get("1") == other
        rot = (0 if down else 180) + (180 if flip else 0)
        pins = self.part(ref, node[0], node[1] + (1.5 if down else -1.5), rot % 360)
        if other:
            self.end(pins["1" if flip else "2"], other, "down" if down else "up")
        return pins

    def decoupling(self, refs, x, y, top="+3V3"):
        """Capacitors with `top` above and GND below, 3 u apart; (x, y) is the first one's centre."""
        for i, ref in enumerate(refs):
            pins = self.part(ref, x + 3 * i, y)
            self.power(top, pins["1"])
            self.power("GND", pins["2"])

    def write(self):
        head = ["(kicad_sch", "\t(version 20251024)", '\t(generator "carrier_v2_gen")', '\t(generator_version "2")',
                f'\t(uuid "{self.uuid}")', f'\t(paper "{self.paper}")',
                f'\t(title_block (title "Moisture controller carrier v2: {self.title}") (rev "draft") '
                '(comment 1 "Generated by PlantModule/hardware/v2/gen_sch.py from design.py"))',
                "\t(lib_symbols", *self.libs.values(), "\t)"]
        (HERE / f"{self.stem}.kicad_sch").write_text("\n".join(head + self.items + [")"]) + "\n")


# ==================================================================================================
# Sheet 1: ESP32 and IO
# ==================================================================================================

def mcu_sheet():
    s = Sheet("carrier_mcu")

    # --- module --------------------------------------------------------------------------------------
    s.frame(4, 4, 62, 66, "ESP32-C6-MINI-1U-H4", "u.FL am Modul: Pigtail zur SMA-Buchse in der Gehäusewand")
    pins = s.part("U1", 30, 36)
    nets, names = pad_nets(PARTS["U1"]), pin_names(PARTS["U1"])
    gnd_drawn = False
    for num, (x, y) in pins.items():
        if names[num] == "3V3":
            s.power("+3V3", (x, y))
        elif names[num] == "GND":
            if not gnd_drawn:
                s.power("GND", (x, y))
                gnd_drawn = True
        elif nets[num] is None:
            s.nc((x, y))
        else:
            s.stub((x, y), "left" if x < 30 else "right", nets[num], 2)
    s.decoupling(["C1", "C2"], 40, 11.5)
    s.text("10uF + 100nF nah am 3V3-Pin", (37, 16), 1.2)

    # --- reset, boot, strapping ------------------------------------------------------------------------
    s.frame(66, 4, 110, 46, "Reset, Boot, Strapping", "EN: RC-Verzögerung beim Einschalten. IO5 fest auf high.")
    s.label("EN", (70, 16), "left")
    s.wire((70, 16), (78, 16), (84, 16), (92, 16))
    s.hang("R1", (78, 16), down=False, other="+3V3")
    s.junction((78, 16))
    s.hang("C3", (84, 16), down=True, other="GND")
    s.junction((84, 16))
    p = s.part("SW1", 92, 18, 270)
    s.power("GND", p["2"])
    s.text("RESET", (94, 18.5), 1.5, True)

    s.label("BOOT", (70, 28), "left")
    s.wire((70, 28), (92, 28))
    p = s.part("SW2", 92, 30, 270)
    s.power("GND", p["2"])
    s.text("BOOT (IO9)", (94, 30.5), 1.5, True)

    s.label("IO5_PU", (70, 40), "left")
    s.wire((70, 40), (78, 40))
    s.hang("R2", (78, 40), down=False, other="+3V3")

    # --- user button, LED, UART -----------------------------------------------------------------------
    s.frame(66, 50, 110, 96, "Taster, LED, UART")
    s.label("BTN", (70, 60), "left")
    s.wire((70, 60), (78, 60), (84, 60), (92, 60))
    s.hang("R3", (78, 60), down=False, other="+3V3")
    s.junction((78, 60))
    s.hang("C4", (84, 60), down=True, other="GND")
    s.junction((84, 60))
    p = s.part("SW3", 92, 62, 270)
    s.power("GND", p["2"])
    s.text("USER (IO7, weckt aus Deep Sleep)", (94, 62.5), 1.3, True)

    s.label("LED_K", (70, 74), "left")
    d = s.part("D1", 74.5, 74, 0)
    s.wire((70, 74), d["1"])
    r = s.part("R4", 80.5, 74, 270)
    s.wire(d["2"], r["2"])
    s.local("LED_A", (d["2"][0] + 0.3, 74))
    s.wire(r["1"], (84, 74))
    s.power("+3V3", (84, 74))
    s.text("Status-LED, low-aktiv", (70, 77.5), 1.3)

    j = s.part("J1", 74, 87)
    s.stub(j["1"], "right", "GND", 3)
    s.stub(j["2"], "right", "TXD", 6)
    s.stub(j["3"], "right", "RXD", 6)
    s.text("UART (nicht bestückt)", (68, 83), 1.3, True)

    # --- USB-C -------------------------------------------------------------------------------------------
    s.frame(114, 4, 190, 80, "USB-C (zwei Footprints, einer bestückt)",
            "J2 liegend an der Kante (bestückt), J3 stehend (nicht bestückt). CC 5.1k nach GND = Gerät.")
    for ref, x0, y0 in (("J2", 122, 28), ("J3", 122, 62)):
        p = s.part(ref, x0, y0)
        n = pad_nets(PARTS[ref])
        seen = set()
        for num, (x, y) in p.items():
            if (x, y) in seen:
                continue
            seen.add((x, y))
            if n[num] is None:
                s.nc((x, y))
            elif num in ("A1", "SH"):
                s.power("GND", (x, y))
            elif n[num] != "GND":
                s.stub((x, y), "right", n[num], 3)
    u = s.part("U2", 162, 22)
    s.stub(s.pin("U2", "1"), "left", "USB_DP_C", 3)
    s.stub(s.pin("U2", "3"), "left", "USB_DN_C", 3)
    s.stub(s.pin("U2", "6"), "right", "USB_DP", 3)
    s.stub(s.pin("U2", "4"), "right", "USB_DN", 3)
    s.power("VBUS", u["5"])
    s.power("GND", u["2"])
    s.text("ESD an D+/D-", (156, 13), 1.3, True)
    for i, (ref, net) in enumerate((("R5", "CC1"), ("R6", "CC2"))):
        x = 158 + 8 * i
        s.label(net, (x, 42), "up")
        s.hang(ref, (x, 42), down=True, other="GND")

    # --- sensor ports --------------------------------------------------------------------------------------
    s.frame(114, 84, 190, 162, "Sensor-Ports P1..P4 (XH 3-pol: 3V3_EXT, SIG, GND)",
            "10k: wenig Rückspeisung in einen stromlosen Sensor. 100nF: ADC-Filter. ESD9L am Kabel.")
    for n in range(1, 5):
        y = 93 + (n - 1) * 17
        jr, rr, cr, dr = f"J{5 + n}", f"R{17 + n}", f"C{13 + n}", f"D{3 + n}"
        j = s.part(jr, 122, y + 1)
        s.stub(j["1"], "up", "3V3_EXT", 1)
        sig = j["2"]
        n1 = (sig[0] + 8, sig[1])
        s.wire(sig, n1)
        tvs = s.part(dr, n1[0], n1[1] + 1.5, 270)
        s.power("GND", tvs["2"])
        r = s.part(rr, n1[0] + 5.5, n1[1], 90)
        s.wire(n1, r["1"])
        s.junction(n1)
        n2 = (r["2"][0] + 4, r["2"][1])
        s.wire(r["2"], n2, (n2[0] + 6, n2[1]))
        s.hang(cr, n2, down=True, other="GND")
        s.junction(n2)
        s.label(f"P{n}_SIG", (n2[0] + 6, n2[1]), "right")
        g = j["3"]
        s.wire(g, (g[0] + 2, g[1]), (g[0] + 2, g[1] + 2))
        s.power("GND", (g[0] + 2, g[1] + 2))
        s.text(f"P{n}", (116, y + 1.5), 2.0, True)
        s.local(f"P{n}_EXT", (sig[0] + 3, sig[1]))

    # --- I2C ----------------------------------------------------------------------------------------------------
    s.frame(194, 4, 282, 112, "I2C: TCA9517 trennt den Sensor-Bus (3V3_EXT ist im Deep Sleep aus)",
            "BME280 0x76 (Druck, Feuchte in der Box), VEML7700 0x10 (im Streifen ohne Panel-Schatten).")
    s.part("U7", 216, 26)
    a, b = s.pin("U7", "VCCA"), s.pin("U7", "VCCB")
    s.wire(a, (a[0], a[1] - 2), (a[0] - 4, a[1] - 2))
    s.power("+3V3", (a[0] - 4, a[1] - 2))
    s.wire(b, (b[0], b[1] - 2), (b[0] + 4, b[1] - 2))
    s.power("3V3_EXT", (b[0] + 4, b[1] - 2))
    s.power("GND", s.pin("U7", "GND"))
    s.stub(s.pin("U7", "SCLA"), "left", "SCL", 4)
    s.stub(s.pin("U7", "SDAA"), "left", "SDA", 4)
    s.stub(s.pin("U7", "SCLB"), "right", "SCL_EXT", 4)
    s.stub(s.pin("U7", "SDAB"), "right", "SDA_EXT", 4)
    en = s.pin("U7", "EN")
    s.wire(en, (en[0] + 3, en[1]))
    s.power("3V3_EXT", (en[0] + 3, en[1]))
    s.decoupling(["C18"], 236, 13.5, "3V3_EXT")
    s.text("A-Seite (ESP)", (200, 21), 1.3)
    s.text("B-Seite (Sensoren)", (228, 21), 1.3)

    for i, (ref, top, net) in enumerate((("R22", "+3V3", "SDA"), ("R23", "+3V3", "SCL"),
                                         ("R24", "3V3_EXT", "SDA_EXT"), ("R25", "3V3_EXT", "SCL_EXT"))):
        p = s.part(ref, 202 + 7 * i, 48)
        s.power(top, p["1"])
        s.stub(p["2"], "down", net, 1)
    s.text("Pull-ups", (198, 43), 1.5, True)

    for i, ref in enumerate(("J10", "J11")):
        x, y = 202 + 18 * i, 68
        j = s.part(ref, x, y)
        p1 = j["1"]
        s.wire(p1, (p1[0] + 2, p1[1]))
        s.power("3V3_EXT", (p1[0] + 2, p1[1]))
        s.wire(j["2"], (j["2"][0] + 1, j["2"][1]))
        s.power("GND", (j["2"][0] + 1, j["2"][1]), "right")
        s.stub(j["3"], "right", "SDA_EXT", 4)
        s.stub(j["4"], "right", "SCL_EXT", 4)
        s.text(f"I2C{i + 1}", (x - 5, y - 4), 2.0, True)
    for i, (ref, net) in enumerate((("D8", "SDA_EXT"), ("D9", "SCL_EXT"))):
        x = 262 + 8 * i
        s.label(net, (x, 64), "up")
        t = s.part(ref, x, 65.5, 270)
        s.power("GND", t["2"])
    s.text("ESD", (262, 59), 1.5, True)

    u = s.part("U8", 214, 92)
    a, b = s.pin("U8", "VDDIO"), s.pin("U8", "VDD")
    s.wire(a, (a[0], a[1] - 1), (b[0], b[1] - 1), b)
    s.power("3V3_EXT", (b[0], b[1] - 1))
    for num, pos in u.items():
        if pin_names(PARTS["U8"])[num] == "GND":
            s.power("GND", pos)
    s.stub(s.pin("U8", "SDO"), "right", "GND", 2)
    csb = s.pin("U8", "CSB")
    s.wire(csb, (csb[0] + 2, csb[1]))
    s.power("3V3_EXT", (csb[0] + 2, csb[1]), "right")
    s.stub(s.pin("U8", "SDI"), "right", "SDA_EXT", 7)
    s.stub(s.pin("U8", "SCK"), "right", "SCL_EXT", 7)
    s.decoupling(["C19"], 202, 88.5, "3V3_EXT")
    s.text("SDO=GND: 0x76, CSB=high: I2C", (205, 103), 1.2)

    s.part("U9", 258, 92)
    vdd, gnd = s.pin("U9", "VDD"), s.pin("U9", "GND")
    s.wire(vdd, (vdd[0] - 2, vdd[1]), (vdd[0] - 2, vdd[1] - 1.5))
    s.power("3V3_EXT", (vdd[0] - 2, vdd[1] - 1.5))
    s.wire(gnd, (gnd[0] - 2, gnd[1]), (gnd[0] - 2, gnd[1] + 1.5))
    s.power("GND", (gnd[0] - 2, gnd[1] + 1.5))
    s.stub(s.pin("U9", "SDA"), "right", "SDA_EXT", 3)
    s.stub(s.pin("U9", "SCL"), "right", "SCL_EXT", 3)
    s.decoupling(["C20"], 274, 88.5, "3V3_EXT")

    # --- outputs ---------------------------------------------------------------------------------------------
    s.frame(194, 116, 282, 162, "Ausgänge OUT1..OUT4 an den Treiber-Header (wie Raspberry-Pi-HAT)",
            "100 Ohm in Serie (PWM ok), 100k nach GND: Ausgang low in Reset und Deep Sleep.")
    j = s.part("J12", 204, 130)
    n12 = pad_nets(PARTS["J12"])
    for num, pos in j.items():
        net = n12[num]
        left = int(num) % 2 == 1
        if net == "GND":
            s.wire(pos, (pos[0] - 2, pos[1]))
            s.power("GND", (pos[0] - 2, pos[1]), "left")
        elif net == "3V3_EXT":
            s.wire(pos, (pos[0] + 2, pos[1]))
            s.power("3V3_EXT", (pos[0] + 2, pos[1]))
        else:
            s.stub(pos, "left" if left else "right", net, 6 if left else 3)
    s.text("OUT (2x4, 2.54 mm)", (198, 122), 1.5, True)
    for n in range(1, 5):
        y = 123 + (n - 1) * 9
        rs, rp, d = f"R{25 + n}", f"R{29 + n}", f"D{9 + n}"
        s.label(f"OUT{n}", (226, y), "left")
        r = s.part(rs, 229.5, y, 90)
        s.wire((226, y), r["1"])
        node = (r["2"][0] + 4, y)
        tv = (node[0] + 5, y)
        s.wire(r["2"], node, tv, (tv[0] + 5, y))
        s.hang(rp, node, down=True, other="GND")
        s.junction(node)
        t = s.part(d, tv[0], y + 1.5, 270)
        s.power("GND", t["2"])
        s.junction(tv)
        s.label(f"OUT{n}_EXT", (tv[0] + 5, y), "right")

    # --- mechanics ---------------------------------------------------------------------------------------------
    s.frame(4, 70, 62, 86, "Befestigung (M3, 38 x 48 mm)")
    for i in range(4):
        s.part(f"H{i + 1}", 12 + 12 * i, 79)
    return s


# ==================================================================================================
# Sheet 2: power
# ==================================================================================================

def power_sheet():
    s = Sheet("carrier_power")

    # --- inputs and charger ------------------------------------------------------------------------------
    s.frame(4, 4, 100, 52, "Laden: USB oder Solar -> BQ24074",
            "USB500 (EN2=0, EN1=1): VIN-DPM 4.5 V schont das Panel. TMR=GND: Timer aus (Solar lädt > 5 h).")
    s.power("VBUS", (9, 12))
    d2 = s.part("D2", 15.5, 14, 180)
    s.wire((9, 12), (9, 14), d2["2"])
    j4 = s.part("J4", 5, 22)
    d3 = s.part("D3", 15.5, 22, 180)
    s.wire(j4["1"], d3["2"])
    g = j4["2"]
    s.wire(g, (g[0] + 1, g[1]), (g[0] + 1, g[1] + 1))
    s.power("GND", (g[0] + 1, g[1] + 1))
    s.text("SOLAR 5.5 V", (5, 19.3), 1.3, True)
    s.local("SOLAR", (j4["1"][0] + 1.5, j4["1"][1]))
    vin = (22, 22)
    s.wire(d2["1"], (vin[0], 14), vin)
    s.wire(d3["1"], vin)
    s.junction(vin)
    s.part("U3", 52, 32)
    c5n = (28, 22)
    s.wire(vin, c5n, (28, 12), (52, 12), s.pin("U3", "IN"))
    s.hang("C5", c5n, down=True, other="GND")
    s.junction(c5n)
    s.local("VIN_CHG", (34, 12))
    s.power("GND", s.pin("U3", "VSS"))
    ce, tmr, en1, en2 = (s.pin("U3", k) for k in ("CE", "TMR", "EN1", "EN2"))
    s.wire(ce, (ce[0] - 2, ce[1]))
    s.wire(tmr, (tmr[0] - 2, tmr[1]), (tmr[0] - 2, ce[1]))
    s.power("GND", (ce[0] - 2, ce[1]), "left")
    s.wire(en2, (en2[0] - 2, en2[1]))
    s.power("GND", (en2[0] - 2, en2[1]), "left")
    s.wire(en1, (en1[0] - 5, en1[1]))
    s.power("VSYS", (en1[0] - 5, en1[1]), "left")
    s.nc(s.pin("U3", "ITERM"))
    ilim, iset = s.pin("U3", "ILIM"), s.pin("U3", "ISET")
    s.wire(ilim, (ilim[0] - 10, ilim[1]))
    s.hang("R8", (ilim[0] - 10, ilim[1]), down=True, other="GND")
    s.local("ILIM", (ilim[0] - 5, ilim[1]))
    s.wire(iset, (iset[0] - 6, iset[1]))
    s.hang("R7", (iset[0] - 6, iset[1]), down=True, other="GND")
    s.local("ISET", (iset[0] - 4, iset[1]))
    s.text("ISET 1.8k = 0.49 A", (iset[0] - 13, iset[1] + 5.5), 1.2)
    out, bat, ts, chg = (s.pin("U3", k) for k in ("OUT", "BAT", "TS", "CHG"))
    s.wire(out, (out[0] + 4, out[1]))
    s.power("VSYS", (out[0] + 4, out[1]))
    s.wire(bat, (bat[0] + 4, bat[1]))
    s.power("BAT", (bat[0] + 4, bat[1]))
    s.nc(s.pin("U3", "PGOOD"))
    s.wire(ts, (ts[0] + 8, ts[1]))
    s.local("TS", (ts[0] + 3, ts[1]))
    nt = s.part("RT1", ts[0] + 9.5, ts[1], 90)
    s.power("GND", nt["2"], "right")
    s.text("NTC an der Zelle", (ts[0] + 6, ts[1] + 2.5), 1.2)
    s.wire(chg, (chg[0] + 24, chg[1]))
    s.hang("R10", (chg[0] + 19, chg[1]), down=False, other="+3V3")
    s.junction((chg[0] + 19, chg[1]))
    s.label("CHG_N", (chg[0] + 24, chg[1]), "right")
    s.decoupling(["C6"], 86, 14, "VSYS")
    s.decoupling(["C7"], 93, 14, "BAT")

    # --- cell and protection ----------------------------------------------------------------------------------
    s.frame(4, 56, 100, 114, "18650: Verpolschutz, Schutz-IC, Strom-Messbrücke",
            "DW01A + FS8205A im Minuspfad: GND = Pack-Minus. JP1 auftrennen und Messgerät dazwischen.")
    j5 = s.part("J5", 92, 66, 180)
    s.text("CELL", (89, 61.5), 2.0, True)
    cp, cn = j5["1"], j5["2"]
    q1 = s.part("Q1", 50, 67, 270)  # S left (towards BAT), D right (towards the cell), G up
    rail_y = q1["3"][1]
    s.wire(cp, (cp[0] - 3, cp[1]), (cp[0] - 3, rail_y), q1["3"])
    s.wire(q1["1"], (q1["1"][0], q1["1"][1] - 1))
    s.power("GND", (q1["1"][0], q1["1"][1] - 1), "up")
    s.text("Verpolschutz", (46.5, rail_y + 2.5), 1.2)
    jp = s.part("JP1", 38, rail_y, 180)
    s.wire(jp["1"], q1["2"])
    s.wire(jp["2"], (jp["2"][0] - 4, rail_y))
    s.power("BAT", (jp["2"][0] - 4, rail_y))
    s.text("I_MEAS", (35, rail_y - 2.5), 1.2)
    s.local("BAT_Q", (jp["1"][0] + 1, rail_y))
    s.local("CELL_P", (q1["3"][0] + 2, rail_y))
    s.stub(cn, "left", "CELL_N", 3)
    nr = (82, rail_y)
    s.junction(nr)
    r11 = s.hang("R11", nr, down=True)
    s.part("U4", 66, 86)
    vcc, gpin = s.pin("U4", "VCC"), s.pin("U4", "GND")
    top = 81
    s.wire(r11["2"], (r11["2"][0], top), (vcc[0] - 2, top), (vcc[0] - 2, vcc[1]), vcc)
    c8n = (vcc[0] - 2, top)
    s.junction(c8n)
    s.wire(c8n, (c8n[0] - 5, top))
    c8 = s.hang("C8", (c8n[0] - 5, top), down=True)
    s.local("DW_VCC", (c8n[0] + 1, top))
    rail_n = 106
    s.wire(c8["2"], (c8["2"][0], rail_n))
    s.wire(gpin, (gpin[0] - 3, gpin[1]), (gpin[0] - 3, rail_n))
    s.nc(s.pin("U4", "TD"))
    cs = s.pin("U4", "CS")
    r12 = s.part("R12", cs[0] + 3.5, cs[1], 90)
    s.wire(cs, r12["1"])
    s.local("DW_CS", (cs[0] + 0.3, cs[1]))
    s.power("GND", r12["2"], "right")
    s.part("Q2", 66, 100)
    s1, s2, g1, g2 = (s.pin("Q2", k) for k in ("S1", "S2", "G1", "G2"))
    dl, dr = s.pins["Q2"]["2"], s.pins["Q2"]["5"]
    od, oc = s.pin("U4", "OD"), s.pin("U4", "OC")
    s.wire(od, (od[0], od[1] + 4), (g1[0] + 4, od[1] + 4), (g1[0] + 4, g1[1]), g1)
    s.wire(oc, (oc[0], oc[1] + 3), (g2[0] + 6, oc[1] + 3), (g2[0] + 6, g2[1]), g2)
    s.local("DW_OD", (od[0] + 0.5, od[1] + 4))
    s.local("DW_OC", (oc[0] + 0.5, oc[1] + 3))
    s.wire(dl, (dl[0] - 1, dl[1]), (dl[0] - 1, dl[1] + 2), (dr[0] + 1, dr[1] + 2), (dr[0] + 1, dr[1]), dr)
    s.local("FET_D", (dl[0] + 1, dl[1] + 2))
    s.wire(s1, (s1[0] - 5, s1[1]), (s1[0] - 5, rail_n))
    s.wire(s2, (s2[0] - 2, s2[1]), (s2[0] - 2, s2[1] + 1))
    s.power("GND", (s2[0] - 2, s2[1] + 1))
    s.text("GND = Pack-Minus", (s2[0] - 9, s2[1] + 3.5), 1.1)
    xs = sorted({c8["2"][0], gpin[0] - 3, s1[0] - 5})
    s.wire(*[(x, rail_n) for x in xs], (xs[-1] + 4, rail_n))
    for x in xs[1:]:
        s.junction((x, rail_n))
    s.label("CELL_N", (xs[-1] + 4, rail_n), "right")
    s.part("BT1", 26, 106)
    s.part("BT2", 26, 110)
    s.nc(s.pins["BT1"]["1"])
    s.nc(s.pins["BT2"]["1"])
    s.text("Zell-Clips (nur mechanisch)", (8, 102), 1.2)

    # --- 3V3 ---------------------------------------------------------------------------------------------------
    s.frame(104, 4, 162, 30, "3V3: RT9080 (Iq 2 uA)", "Dropout: die Zelle ist bis etwa 3.4 V nutzbar.")
    s.part("U5", 130, 18)
    vin, en, g, vout = (s.pin("U5", k) for k in ("VIN", "EN", "GND", "VOUT"))
    s.wire(en, (en[0] - 3, en[1]), (en[0] - 3, vin[1]), vin)
    s.power("VSYS", (en[0] - 3, vin[1]))
    s.power("GND", g, "left")
    s.nc(s.pin("U5", "NC"))
    s.wire(vout, (vout[0] + 4, vout[1]))
    s.power("+3V3", (vout[0] + 4, vout[1]))
    s.decoupling(["C9"], 110, 26, "VSYS")
    s.decoupling(["C10"], 150, 26, "+3V3")

    # --- 3V3_EXT ---------------------------------------------------------------------------------------------
    s.frame(104, 32, 162, 58, "3V3_EXT: TPS22917 (IO14)",
            "Alles, was die Platine verlässt, hängt hier dran und ist im Deep Sleep aus.")
    s.part("U6", 134, 44)
    vin, on, ct, qod, vout = (s.pin("U6", k) for k in ("VIN", "ON", "CT", "QOD", "VOUT"))
    s.power("+3V3", vin, "left")
    s.power("GND", s.pin("U6", "GND"))
    c11 = s.part("C11", ct[0] - 3.5, ct[1], 270)
    s.wire(ct, c11["1"])
    s.power("GND", c11["2"], "left")
    s.local("EXT_CT", ((ct[0] + c11["1"][0]) / 2, ct[1]))
    s.wire(on, (on[0] - 10, on[1]))
    s.label("EXT_EN", (on[0] - 10, on[1]), "left")
    s.hang("R13", (on[0] - 6, on[1]), down=True, other="GND")
    s.junction((on[0] - 6, on[1]))
    s.wire(qod, (qod[0] + 3, qod[1]), (qod[0] + 3, vout[1]))
    s.wire(vout, (vout[0] + 3, vout[1]), (vout[0] + 6, vout[1]))
    s.junction((vout[0] + 3, vout[1]))
    s.power("3V3_EXT", (vout[0] + 6, vout[1]))
    s.decoupling(["C12"], 155, 50, "3V3_EXT")

    # --- battery measurement ------------------------------------------------------------------------------------
    s.frame(104, 60, 162, 96, "Batteriemessung (geschalteter Teiler, IO15)",
            "IO15 high: Q4 zieht Q3 an, Teiler 100k/100k an IO0. Sonst fliesst kein Strom.")
    q3 = s.part("Q3", 124, 68, 180)  # S up (BAT), D down, G right
    s.power("BAT", q3["2"])
    gnode = (q3["1"][0] + 4, q3["1"][1])
    s.wire(q3["1"], gnode)
    s.hang("R14", gnode, down=False, other="BAT")
    q4 = s.part("Q4", gnode[0] - 1, gnode[1] + 8, 0)  # D up, S down, G left
    s.wire(gnode, (gnode[0], q4["3"][1]), q4["3"]) if gnode[0] != q4["3"][0] else s.wire(gnode, q4["3"])
    s.junction(gnode)
    s.local("VDIV_G", (q3["1"][0] + 0.5, gnode[1]))
    s.power("GND", q4["2"])
    g4 = q4["1"]
    s.wire(g4, (g4[0] - 2, g4[1]), (g4[0] - 2, g4[1] + 4), (g4[0] + 6, g4[1] + 4))
    s.label("VDIV_EN", (g4[0] + 6, g4[1] + 4), "right")
    s.hang("R15", (g4[0] - 2, g4[1] + 4), down=True, other="GND")
    s.junction((g4[0] - 2, g4[1] + 4))
    d = q3["3"]
    top = (d[0] - 6, d[1])
    s.wire(d, top)
    r16 = s.hang("R16", top, down=True)
    sense = r16["2"]
    s.local("VDIV_TOP", (top[0] + 0.5, top[1]))
    s.wire(sense, (sense[0] - 4, sense[1]), (sense[0] - 8, sense[1]))
    s.hang("R17", sense, down=True, other="GND")
    s.junction(sense)
    s.hang("C13", (sense[0] - 4, sense[1]), down=True, other="GND")
    s.junction((sense[0] - 4, sense[1]))
    s.label("VBAT_SENSE", (sense[0] - 8, sense[1]), "left")

    # power flags (ERC only): nets fed through connectors or passive pins
    for i, net in enumerate(("GND", "VBUS", "+3V3")):
        at = (8 + 7 * i, 66)
        s.flag(at)
        s.power(net, at, "down" if net == "GND" else "up")
    for i, net in enumerate(("VIN_CHG", "DW_VCC", "CELL_N")):
        at = (8 + 10 * i, 76)
        s.flag(at)
        s.wire(at, (at[0] + 3, at[1]))
        if net == "CELL_N":
            s.label(net, (at[0] + 3, at[1]), "right")
        else:
            s.local(net, (at[0] + 3, at[1]))
    s.text("PWR_FLAG (nur für den ERC)", (7, 61), 1.2, True)
    return s


def root_sheet(sheets):
    lines = ["(kicad_sch", "\t(version 20251024)", '\t(generator "carrier_v2_gen")', '\t(generator_version "2")',
             f'\t(uuid "{ROOT_UUID}")', '\t(paper "A4")',
             '\t(title_block (title "Moisture controller carrier v2") (rev "draft") '
             '(comment 1 "Generated by PlantModule/hardware/v2/gen_sch.py from design.py"))',
             "\t(lib_symbols)"]
    for i, s in enumerate(sheets):
        x, y, w, h = 40 + 110 * i, 70, 90, 50
        lines.append(
            f'\t(sheet (at {x} {y}) (size {w} {h}) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) '
            f'(fields_autoplaced yes) (stroke (width 0.1524) (type solid)) (fill (color 0 0 0 0.0000)) '
            f'(uuid "{s.uuid}")\n'
            f'\t\t(property "Sheetname" "{s.title}" (at {x} {y - 0.7} 0) '
            f'(effects (font (size 2.5 2.5)) (justify left bottom)))\n'
            f'\t\t(property "Sheetfile" "{s.stem}.kicad_sch" (at {x} {y + h + 0.6} 0) '
            f'(effects (font (size 1.27 1.27)) (justify left top)))\n'
            f'\t\t(instances (project "carrier" (path "/{ROOT_UUID}" (page "{i + 2}"))))\n\t)')
    lines.append('\t(text "Generiert aus design.py. Blatt 2: ESP32 und alle Anschlüsse. Blatt 3: Laden, Zelle, '
                 '3V3, 3V3_EXT, Batteriemessung." (exclude_from_sim no) (at 40 135 0) '
                 f'(effects (font (size 2 2)) (justify left)) (uuid "{uid("root", "text")}"))')
    lines += ['\t(sheet_instances (path "/" (page "1")))', ")"]
    (HERE / "carrier.kicad_sch").write_text("\n".join(lines) + "\n")


def build(write=True):
    SHEET_OF.clear()
    sheets = [mcu_sheet(), power_sheet()]
    missing = [r for r in PARTS if r not in SHEET_OF]
    if missing:
        raise SystemExit(f"parts not on any sheet: {missing}")
    if write:
        for s in sheets:
            s.write()
        root_sheet(sheets)
        custom = [symbol_block(k) for k in design.CUSTOM_SYMBOLS]
        (HERE / "lib" / "carrier_v2.kicad_sym").write_text(
            "\n".join(["(kicad_symbol_lib", "\t(version 20251024)", '\t(generator "carrier_v2_gen")', *custom, ")"])
            + "\n")
    return sheets


if __name__ == "__main__":
    sheets = build()
    print("wrote carrier.kicad_sch,", ", ".join(f"{s.stem}.kicad_sch" for s in sheets))
