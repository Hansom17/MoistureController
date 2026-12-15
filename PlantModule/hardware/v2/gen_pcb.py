"""Builds carrier.kicad_pcb for carrier v2 from design.py and placement.json. Run with KiCad 10's python.

    python3 gen_pcb.py build       # parts, nets, outline, 4 layers, GND planes -> carrier.kicad_pcb + build/carrier.dsn
    java -jar freerouting.jar -de build/carrier.dsn -do build/carrier.ses -mp 30
    python3 gen_pcb.py import      # routes from build/carrier.ses into carrier.kicad_pcb, fill zones

(route.sh runs all of it in the kicad/kicad:10.0 docker image.)

Stack-up (JLCPCB 4 layers, 1.6 mm): F.Cu signals + GND fill, In1.Cu solid GND, In2.Cu signals + GND fill,
B.Cu signals + GND fill. All parts on the top side.
"""
import json
import math
import re
import sys

import design
from kicad_env import HERE, load_fp, mm, pcbnew, vec
from gen_sch import lcsc as lcsc_of, uid as sch_uid
from netlist import pad_nets, unconnected_net


def symbol_uuid(ref):
    return sch_uid("sym", ref)

OX, OY = 100.0, 60.0          # board origin on the KiCad page
W, H = design.BOARD_W, design.BOARD_H
PCB = HERE / "carrier.kicad_pcb"
DSN = HERE / "build" / "carrier.dsn"
SES = HERE / "build" / "carrier.ses"

POWER_NETS = ["VIN_CHG", "SOLAR", "VSYS", "BAT", "BAT_Q", "CELL_P", "CELL_N", "FET_D", "+3V3", "3V3_EXT",
              "VDIV_TOP"]
NETCLASSES = {  # name: (track, clearance, via pad, via drill)
    "Default": (0.2, 0.15, 0.6, 0.3),
    "Power": (0.4, 0.15, 0.8, 0.4),   # 0.4 mm still enters the 0.5 mm pitch pads of the BQ24074
}


def at(x, y):
    return vec(OX + x, OY + y)


def add_outline(board, r=1.5):
    def seg(x0, y0, x1, y1):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(at(x0, y0))
        s.SetEnd(at(x1, y1))
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetWidth(mm(0.1))
        board.Add(s)

    def arc(cx, cy, sx, sy, ex, ey):
        a = pcbnew.PCB_SHAPE(board)
        a.SetShape(pcbnew.SHAPE_T_ARC)
        a.SetCenter(at(cx, cy))
        a.SetStart(at(sx, sy))
        a.SetEnd(at(ex, ey))
        a.SetLayer(pcbnew.Edge_Cuts)
        a.SetWidth(mm(0.1))
        board.Add(a)

    seg(r, 0, W - r, 0)
    seg(W, r, W, H - r)
    seg(W - r, H, r, H)
    seg(0, H - r, 0, r)
    arc(r, r, 0, r, r, 0)
    arc(W - r, r, W - r, 0, W, r)
    arc(W - r, H - r, W, H - r, W - r, H)
    arc(r, H - r, r, H, 0, H - r)


def add_zone(board, net, layer, priority=0):
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    z.SetNet(net)
    z.SetAssignedPriority(priority)
    z.SetLocalClearance(mm(0.25))
    z.SetMinThickness(mm(0.2))
    z.SetThermalReliefGap(mm(0.3))
    z.SetThermalReliefSpokeWidth(mm(0.35))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THT_THERMAL)  # SMD pads solid, THT with spokes
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    o = z.Outline()
    o.NewOutline()
    for x, y in ((0, 0), (W, 0), (W, H), (0, H)):
        o.Append(at(x, y))
    board.Add(z)
    return z


RULES = {  # board setup (also written into carrier.kicad_pro, which is where KiCad keeps them)
    "min_clearance": 0.15, "min_track_width": 0.15, "min_via_annular_width": 0.13, "min_via_diameter": 0.5,
    "min_through_hole_diameter": 0.3, "min_copper_edge_clearance": 0.2, "min_hole_clearance": 0.25,
    "min_hole_to_hole": 0.25, "min_text_height": 0.8, "min_text_thickness": 0.15, "min_resolved_spokes": 1,
}


def write_project():
    """Design rules and net classes into carrier.kicad_pro (KiCad reads them from there, not the board)."""
    pro_path = HERE / "carrier.kicad_pro"
    pro = json.loads(pro_path.read_text())
    pro["board"]["design_settings"]["rules"].update(RULES)
    classes = []
    template = pro["net_settings"]["classes"][0]
    for name, (track, clr, vpad, vdrill) in NETCLASSES.items():
        c = dict(template, name=name, track_width=track, clearance=clr, via_diameter=vpad, via_drill=vdrill)
        if name != "Default":
            c["priority"] = 0
        classes.append(c)
    pro["net_settings"]["classes"] = classes
    pro["net_settings"]["netclass_patterns"] = [{"netclass": "Power", "pattern": n} for n in POWER_NETS]
    pro["net_settings"]["netclass_assignments"] = None
    pro_path.write_text(json.dumps(pro, indent=2) + "\n")


def setup_rules(board):
    ds = board.GetDesignSettings()
    ds.SetCopperLayerCount(4)
    board.SetCopperLayerCount(4)
    ds.m_MinClearance = mm(RULES["min_clearance"])
    ds.m_TrackMinWidth = mm(RULES["min_track_width"])
    ds.m_ViasMinSize = mm(RULES["min_via_diameter"])
    ds.m_ViasMinAnnularWidth = mm(RULES["min_via_annular_width"])
    ds.m_MinThroughDrill = mm(RULES["min_through_hole_diameter"])
    ds.m_CopperEdgeClearance = mm(RULES["min_copper_edge_clearance"])
    ds.m_HoleToHoleMin = mm(RULES["min_hole_to_hole"])
    ns = ds.m_NetSettings
    for name, (track, clr, vpad, vdrill) in NETCLASSES.items():
        nc = ns.GetDefaultNetclass() if name == "Default" else pcbnew.NETCLASS(name)
        nc.SetTrackWidth(mm(track))
        nc.SetClearance(mm(clr))
        nc.SetViaDiameter(mm(vpad))
        nc.SetViaDrill(mm(vdrill))
        if name != "Default":
            ns.SetNetclass(name, nc)
    for n in POWER_NETS:
        ns.SetNetclassPatternAssignment(n, "Power")


def style_silk(fp, p):
    """Silkscreen: connectors and buttons show their function (P1, SOLAR, RESET, ...), the cell clips their
    reference, everything else nothing (references stay on F.Fab and in the assembly files)."""
    ref, val = fp.Reference(), fp.Value()
    for f in (ref, val):
        f.SetTextSize(vec(0.8, 0.8))
        f.SetTextThickness(mm(0.15))
    if p["ref"][0] == "J" or p["ref"][:2] == "SW":
        ref.SetVisible(False)
        val.SetLayer(pcbnew.F_SilkS)
        val.SetVisible(True)
    elif not p["ref"].startswith("BT"):
        ref.SetVisible(False)  # stays on F.Fab (${REFERENCE}) and in the assembly files


def build():
    write_project()
    placement = json.loads((HERE / "placement.json").read_text())
    board = pcbnew.BOARD()
    setup_rules(board)
    nets = {}

    def net(name):
        if name not in nets:
            n = pcbnew.NETINFO_ITEM(board, name)
            board.Add(n)
            nets[name] = n
        return nets[name]

    lcsc = design.LCSC
    for p in design.PARTS:
        fp = load_fp(p["fp"])
        lib, name = p["fp"].split(":")
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(p["ref"])
        fp.SetValue(p["value"])
        fp.SetPath(pcbnew.KIID_PATH("/" + symbol_uuid(p["ref"])))
        fp.SetField("Description", p["desc"].replace('"', "'"))
        style_silk(fp, p)
        x, y, rot = placement[p["ref"]]
        fp.SetPosition(at(x, y))
        fp.SetOrientationDegrees(rot)
        if p.get("dnp"):
            fp.SetDNP(True)
            fp.SetExcludedFromPosFiles(True)
        fp.SetField("LCSC", lcsc_of(p))
        for name in ("LCSC", "Description"):
            f = fp.GetField(name)
            f.SetVisible(False)
            f.SetLayer(pcbnew.F_Fab)
        pn = pad_nets(p)
        for pad in fp.Pads():
            num = pad.GetNumber()
            if num not in pn or (pn[num] is None and p["ref"].startswith("BT")):
                continue  # the clip's three pads hold the cell, they are not a net
            pad.SetNet(net(pn[num] or unconnected_net(p, num)))
        board.Add(fp)

    add_outline(board)
    gnd = net("GND")
    add_zone(board, gnd, pcbnew.In1_Cu)
    # fan-out first: every GND SMD pad gets its via to the In1 plane before the router runs
    stitch_gnd(board)

    board.BuildConnectivity()
    DSN.parent.mkdir(exist_ok=True)
    # The router sees only the In1 plane and connects every GND pad to it with its own via. The GND fills
    # on the other layers are added afterwards (they would make the router think pads are connected
    # through fill that later breaks up between tracks).
    if not pcbnew.ExportSpecctraDSN(board, str(DSN)):
        raise SystemExit("DSN export failed")
    for layer in (pcbnew.F_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
        add_zone(board, gnd, layer)
    pcbnew.SaveBoard(str(PCB), board)
    # In1.Cu is the GND plane: no signal tracks there
    dsn = DSN.read_text()
    dsn = re.sub(r"\(layer In1\.Cu\s*\(type signal\)", "(layer In1.Cu (type power)", dsn)
    DSN.write_text(dsn)
    print(f"wrote {PCB.name} and {DSN.relative_to(HERE)}: {len(design.PARTS)} parts, {len(nets)} nets")


VIA_D, VIA_DRILL, STUB_W, CLR, HOLE_CLR = 0.6, 0.3, 0.3, 0.2, 0.26


def copper_items(board):
    """[(bbox, item)] of every track, via and pad."""
    items = [(t.GetBoundingBox(), t) for t in board.GetTracks()]
    for fp in board.GetFootprints():
        items += [(pad.GetBoundingBox(), pad) for pad in fp.Pads()]
    return items


def via_fits(items, gnd_code, p, stub_from=None):
    """True if a GND via at p (and an F.Cu stub from stub_from) keeps clear of other nets and of holes."""
    via_shape = pcbnew.SHAPE_CIRCLE(p, mm(VIA_D) // 2)
    hole_shape = pcbnew.SHAPE_CIRCLE(p, mm(VIA_DRILL) // 2)
    stub = pcbnew.SHAPE_SEGMENT(stub_from, p, mm(STUB_W)) if stub_from is not None else None
    for bb, it in items:
        if bb.GetLeft() > p.x + mm(3) or bb.GetRight() < p.x - mm(3) or \
           bb.GetTop() > p.y + mm(3) or bb.GetBottom() < p.y - mm(3):
            continue
        if it.HasHole():
            hole = it.GetEffectiveHoleShape()
            if hole is not None and (hole.Collide(via_shape, mm(HOLE_CLR)) or hole.Collide(hole_shape, mm(HOLE_CLR))):
                return False
        if it.GetNetCode() == gnd_code:
            continue
        for layer in (pcbnew.F_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
            if not it.IsOnLayer(layer):
                continue
            sh = it.GetEffectiveShape(layer)
            if sh.Collide(via_shape, mm(CLR)) or (stub is not None and layer == pcbnew.F_Cu
                                                  and sh.Collide(stub, mm(CLR))):
                return False
    return True


def add_via(board, items, gnd, p, stub_from=None):
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(p)
    v.SetWidth(mm(VIA_D))
    v.SetDrill(mm(VIA_DRILL))
    v.SetNet(gnd)
    board.Add(v)
    items.append((v.GetBoundingBox(), v))
    if stub_from is not None:
        tr = pcbnew.PCB_TRACK(board)
        tr.SetStart(stub_from)
        tr.SetEnd(p)
        tr.SetWidth(mm(STUB_W))
        tr.SetLayer(pcbnew.F_Cu)
        tr.SetNet(gnd)
        board.Add(tr)
        items.append((tr.GetBoundingBox(), tr))


def stitch_gnd(board):
    """A via to the In1 GND plane next to every GND SMD pad that has none within 1.2 mm."""
    gnd = board.FindNet("GND")
    code = gnd.GetNetCode()
    items = copper_items(board)
    vias = [t.GetPosition() for t in board.GetTracks() if t.GetClass() == "PCB_VIA" and t.GetNetCode() == code]
    edge = board.GetBoardEdgesBoundingBox()
    edge.Inflate(-mm(0.6))
    added = 0
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetCode() != code or pad.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
                continue
            c = pad.GetPosition()
            if any((v - c).EuclideanNorm() < mm(1.2) for v in vias):
                continue
            spot = None
            for r in (0.8, 1.0, 1.3, 1.6, 2.0):
                for k in range(16):
                    a = 2 * math.pi * k / 16
                    p = c + pcbnew.VECTOR2I(mm(r * math.cos(a)), mm(r * math.sin(a)))
                    if edge.Contains(p) and via_fits(items, code, p, c):
                        spot = p
                        break
                if spot is not None:
                    break
            if spot is not None:
                add_via(board, items, gnd, spot, c)
                vias.append(spot)
                added += 1
    print(f"added {added} GND vias next to GND pads")


def stitch_islands(board):
    """A via in every piece of GND fill on F/In2/B that has no via or GND through-hole pad yet."""
    gnd = board.FindNet("GND")
    code = gnd.GetNetCode()
    items = copper_items(board)
    anchors = [t.GetPosition() for t in board.GetTracks() if t.GetClass() == "PCB_VIA" and t.GetNetCode() == code]
    for fp in board.GetFootprints():
        anchors += [pad.GetPosition() for pad in fp.Pads()
                    if pad.GetNetCode() == code and pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
    added, stuck = 0, 0
    for zone in board.Zones():
        layer = zone.GetLayer()
        if layer == pcbnew.In1_Cu:
            continue
        polys = zone.GetFilledPolysList(layer)
        for i in range(polys.OutlineCount()):
            outline = polys.Outline(i)
            if any(outline.PointInside(a) for a in anchors):
                continue
            bb = outline.BBox()
            spot = None
            r = mm(VIA_D / 2 + 0.05)
            ring = [pcbnew.VECTOR2I(int(r * math.cos(2 * math.pi * k / 8)), int(r * math.sin(2 * math.pi * k / 8)))
                    for k in range(8)]
            y = bb.GetTop() + r
            while y < bb.GetBottom() - r and spot is None:
                x = bb.GetLeft() + r
                while x < bb.GetRight() - r:
                    p = pcbnew.VECTOR2I(int(x), int(y))
                    if outline.PointInside(p) and all(outline.PointInside(p + d) for d in ring) \
                            and via_fits(items, code, p):
                        spot = p
                        break
                    x += mm(0.2)
                y += mm(0.2)
            if spot is None:
                stuck += 1
                continue
            add_via(board, items, gnd, spot)
            anchors.append(spot)
            added += 1
    print(f"added {added} GND vias in isolated fill pieces ({stuck} pieces without room)")
    return added


def import_routes():
    board = pcbnew.LoadBoard(str(PCB))
    if not pcbnew.ImportSpecctraSES(board, str(SES)):
        raise SystemExit("SES import failed")
    stitch_gnd(board)
    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())
    for _ in range(3):
        if not stitch_islands(board):
            break
        filler.Fill(board.Zones())
    pcbnew.SaveBoard(str(PCB), board)
    tracks = [t for t in board.GetTracks()]
    vias = sum(1 for t in tracks if t.GetClass() == "PCB_VIA")
    print(f"imported {len(tracks) - vias} track segments and {vias} vias")


if __name__ == "__main__":
    {"build": build, "import": import_routes}[sys.argv[1] if len(sys.argv) > 1 else "build"]()
