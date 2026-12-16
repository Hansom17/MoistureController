"""Places the carrier v2 parts and writes placement.json (ref -> [x, y, rotation], board mm, y down).

Plain python3 + numpy, no KiCad: reads build/fp_geometry.json (fp_geometry.py). Connectors, holes, the
cell clips, the module and a few parts with a fixed job are placed by hand (FIXED). Everything else is
placed greedily, one part at a time, where its pads are closest to the pads it connects to, without
overlapping courtyards. Edit FIXED (or placement.json afterwards in KiCad) to change the layout.

Zones:
  - the 18650 lies on the board along the left edge (x 0..20.2, axis at x = 10.1). Under it only low
    parts (<= 1.2 mm: 0402/0603/0805, SOT-23, SOD, QFN/SON) and only where the cell's curve leaves room:
    |x - 10.1| >= 6.2 mm.
  - the strip y < 9 is outside the solar panel's shadow: the light sensor goes there.
"""
import json
import math
from pathlib import Path

import numpy as np

import design
from netlist import pad_nets

HERE = Path(__file__).parent
W, H = design.BOARD_W, design.BOARD_H
G = 0.25                      # grid, mm
GAP = 0.2                     # courtyard to courtyard
EDGE = 0.3                    # courtyard to board edge
CELL_X0, CELL_X1, CELL_AXIS, CELL_FREE = 0.0, 20.2, 10.1, 6.2

# ref: (x, y, rotation) of the footprint origin, or ("tl", x, y, rotation) to put the courtyard's top-left
# corner at (x, y). Rotation in degrees, counter-clockwise as in KiCad.
FIXED = {
    # cell clips: centred on the cell axis, clear of the holes under the cell
    "BT1": (CELL_AXIS, 22.6, 90), "BT2": (CELL_AXIS, 43.4, 270),
    "RT1": (CELL_AXIS, 33.0, 90),                 # NTC under the middle of the cell
    # top strip (outside the panel's shadow)
    "U9": ("tl", 23.0, 0.4, 0),
    # module, antenna connector at the top
    "U1": ("tl", 20.6, 5.0, 0),
    # pin header between the two holes that are not under the cell; a driver board stacks on H2/H4
    "J12": (45.73, 29.19, 0),
    # sensor ports, I2C and solar: top entry, in three columns
    "J6": ("tl", 20.6, 19.6, 270), "J7": ("tl", 20.6, 30.8, 270), "J8": ("tl", 20.6, 42.0, 270),
    "J9": ("tl", 27.6, 19.6, 270), "J10": ("tl", 27.6, 30.8, 270), "J4": ("tl", 27.6, 44.5, 270),
    "J11": ("tl", 34.6, 19.6, 270),
    # bottom edge: cell leads, USB-C (mouth on the edge)
    "J5": ("tl", 20.6, 59.8, 0),
    "J2": (37.0, 62.0, 0),
    # optional vertical USB-C in the right column
    "J3": ("tl", 50.15, 41.5, 90),
}
EDGE_OK = {"J2"}              # may touch the board edge
LOW = ("R_0402", "C_0402", "R_0603", "C_0603", "LED_0603", "C_0805", "SOT-23", "SOD-923", "SOD-123",
       "VQFN", "VSSOP", "LGA", "SolderJumper")


def load_geometry():
    return json.loads((HERE / "build" / "fp_geometry.json").read_text())


class Board:
    def __init__(self):
        self.nx, self.ny = int(W / G), int(H / G)
        self.occ = np.zeros((self.ny, self.nx), bool)
        xs = (np.arange(self.nx) + 0.5) * G
        ys = (np.arange(self.ny) + 0.5) * G
        self.X, self.Y = np.meshgrid(xs, ys)
        # tall parts: not under the cell; low parts: only where the cell's curve leaves room
        under_cell = (self.X < CELL_X1)
        self.forbid_tall = under_cell.copy()
        self.forbid_low = under_cell & (np.abs(self.X - CELL_AXIS) < CELL_FREE)

    def cells(self, box, pad=0.0):
        x0, y0, x1, y1 = box
        return (max(0, int(math.floor((x0 - pad) / G))), max(0, int(math.floor((y0 - pad) / G))),
                min(self.nx, int(math.ceil((x1 + pad) / G))), min(self.ny, int(math.ceil((y1 + pad) / G))))

    def mark(self, box):
        i0, j0, i1, j1 = self.cells(box, GAP / 2)
        self.occ[j0:j1, i0:i1] = True

    def mark_circle(self, x, y, r):
        self.occ |= (self.X - x) ** 2 + (self.Y - y) ** 2 < r * r


def check_fixed(placed, geo, parts):
    """Hand-placed parts must not overlap each other, the holes or the board edge."""
    boxes = {}
    for ref, (x, y, rot) in placed.items():
        if ref.startswith("H"):
            continue
        x0, y0, x1, y1 = geo[parts[ref]["fp"]][str(rot)]["box"]
        boxes[ref] = (x + x0, y + y0, x + x1, y + y1)
    refs = sorted(boxes)
    problems = []
    for i, a in enumerate(refs):
        ax0, ay0, ax1, ay1 = boxes[a]
        if a not in EDGE_OK and (ax0 < -0.01 or ay0 < -0.01 or ax1 > W + 0.01 or ay1 > H + 0.01):
            problems.append(f"{a} leaves the board {boxes[a]}")
        for hx, hy in design.HOLES:
            cx, cy = min(max(hx, ax0), ax1), min(max(hy, ay0), ay1)
            if (cx - hx) ** 2 + (cy - hy) ** 2 < 3.5 ** 2 and not a.startswith("BT"):
                problems.append(f"{a} overlaps the hole at ({hx}, {hy})")
        for b in refs[i + 1:]:
            bx0, by0, bx1, by1 = boxes[b]
            if ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1:
                problems.append(f"{a} overlaps {b}")
    if problems:
        raise SystemExit("\n".join(problems))


def low(fp):
    return any(k in fp for k in LOW)


def place():
    geo = load_geometry()
    parts = {p["ref"]: p for p in design.PARTS}
    nets = {p["ref"]: pad_nets(p) for p in design.PARTS}
    board = Board()
    placed = {}
    pad_xy = {}  # net -> list of (x, y)

    def commit(ref, x, y, rot):
        g = geo[parts[ref]["fp"]][str(rot)]
        x0, y0, x1, y1 = g["box"]
        board.mark((x + x0, y + y0, x + x1, y + y1))
        placed[ref] = [round(x, 3), round(y, 3), rot]
        for num, px, py in g["pads"]:
            net = nets[ref].get(num)
            if net and net != "GND":
                pad_xy.setdefault(net, []).append((x + px, y + py))

    for n, (x, y) in enumerate(design.HOLES, 1):
        board.mark_circle(x, y, 3.5 + GAP)
        placed[f"H{n}"] = [x, y, 0]
    for ref, spec in FIXED.items():
        if spec[0] == "tl":
            _, x, y, rot = spec
            x0, y0, _, _ = geo[parts[ref]["fp"]][str(rot)]["box"]
            x, y = x - x0, y - y0
        else:
            x, y, rot = spec
        commit(ref, x, y, rot)
    check_fixed(placed, geo, parts)

    # order: ICs and transistors, then the rest in design order
    todo = [r for r in parts if r not in placed]
    todo.sort(key=lambda r: (0 if r[0] in "UQ" else 1 if r[0] in "JSD" else 2))
    net_size = {}
    for r in nets:
        for net in nets[r].values():
            if net:
                net_size[net] = net_size.get(net, 0) + 1

    for ref in todo:
        fp = parts[ref]["fp"]
        forbid = board.occ | (board.forbid_low if low(fp) else board.forbid_tall)
        integral = np.pad(forbid.astype(np.int32).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        best = None
        for rot in (0, 90, 180, 270):
            g = geo[fp][str(rot)]
            x0, y0, x1, y1 = g["box"]
            wcl = int(math.ceil((x1 - x0 + GAP) / G))
            hcl = int(math.ceil((y1 - y0 + GAP) / G))
            e = int(math.ceil(EDGE / G))
            ny, nx = board.ny - hcl - 2 * e + 1, board.nx - wcl - 2 * e + 1
            if ny <= 0 or nx <= 0:
                continue
            jj, ii = np.mgrid[e:e + ny, e:e + nx]
            s = (integral[jj + hcl, ii + wcl] - integral[jj, ii + wcl] - integral[jj + hcl, ii] + integral[jj, ii])
            free = s == 0
            if not free.any():
                continue
            # footprint origin for a box whose top-left cell is (ii, jj)
            ox = ii * G + GAP / 2 - x0
            oy = jj * G + GAP / 2 - y0
            cost = np.zeros_like(ox)
            for num, px, py in g["pads"]:
                net = nets[ref].get(num)
                if not net or net == "GND" or net not in pad_xy:
                    continue
                pts = np.array(pad_xy[net])
                tx, ty = pts[:, 0].mean(), pts[:, 1].mean()
                wgt = 1.0 / (1 + net_size[net] / 8)
                cost += wgt * (np.abs(ox + px - tx) + np.abs(oy + py - ty))
            cost = np.where(free, cost, np.inf)
            k = np.unravel_index(np.argmin(cost), cost.shape)
            if best is None or cost[k] < best[0]:
                best = (cost[k], float(ox[k]), float(oy[k]), rot)
        if best is None or not np.isfinite(best[0]):
            raise SystemExit(f"no room for {ref} ({fp})")
        commit(ref, best[1], best[2], best[3])

    (HERE / "placement.json").write_text(json.dumps(placed, indent=1, sort_keys=True))
    return placed, geo, parts


def draw(placed, geo, parts, path):
    from PIL import Image, ImageDraw
    s = 14
    im = Image.new("RGB", (int(W * s) + 1, int(H * s) + 1), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W * s, H * s], outline="black")
    d.rectangle([CELL_X0 * s, 0, CELL_X1 * s, H * s], fill=(235, 235, 255))
    d.rectangle([CELL_X0 * s, 0, (CELL_AXIS - CELL_FREE) * s, H * s], fill=(220, 240, 220))
    d.rectangle([(CELL_AXIS + CELL_FREE) * s, 0, CELL_X1 * s, H * s], fill=(220, 240, 220))
    for x, y in design.HOLES:
        d.ellipse([(x - 3.5) * s, (y - 3.5) * s, (x + 3.5) * s, (y + 3.5) * s], outline="gray")
        d.ellipse([(x - 1.6) * s, (y - 1.6) * s, (x + 1.6) * s, (y + 1.6) * s], fill="gray")
    for ref, (x, y, rot) in placed.items():
        if ref.startswith("H"):
            continue
        x0, y0, x1, y1 = geo[parts[ref]["fp"]][str(rot)]["box"]
        col = "red" if ref in FIXED else "blue"
        d.rectangle([(x + x0) * s, (y + y0) * s, (x + x1) * s, (y + y1) * s], outline=col)
        for _, px, py in geo[parts[ref]["fp"]][str(rot)]["pads"]:
            d.rectangle([(x + px) * s - 2, (y + py) * s - 2, (x + px) * s + 2, (y + py) * s + 2], fill="orange")
        d.text(((x + (x0 + x1) / 2) * s - 8, (y + (y0 + y1) / 2) * s - 5), ref, fill=col)
    im.save(path)


if __name__ == "__main__":
    placed, geo, parts = place()
    (HERE / "build").mkdir(exist_ok=True)
    draw(placed, geo, parts, HERE / "build" / "placement.png")
    print(f"placed {len(placed)} parts -> placement.json, build/placement.png")
