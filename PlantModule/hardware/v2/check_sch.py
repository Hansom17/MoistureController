#!/usr/bin/env python3
"""Compare the netlist KiCad reads from the generated schematic with design.py.

    kicad-cli sch export netlist --format kicadxml -o build/sch.xml carrier.kicad_sch
    python3 check_sch.py build/sch.xml

Nets are compared as sets of (ref, pin); names only need to match for named nets.
"""
import sys
import xml.etree.ElementTree as ET

from netlist import all_nets


def kicad_nets(path):
    nets = {}
    for net in ET.parse(path).getroot().iter("net"):
        name = net.get("name").lstrip("/").split("/")[-1]
        nodes = frozenset((n.get("ref"), n.get("pin")) for n in net.iter("node")
                          if not n.get("ref").startswith("#"))
        if nodes:
            nets[name] = nodes
    return nets


def main(path):
    want = {n: frozenset(v) for n, v in all_nets().items() if not n.startswith("unconnected")}
    have = kicad_nets(path)
    by_nodes = {v: k for k, v in have.items()}
    bad = 0
    for name, nodes in sorted(want.items()):
        if len(nodes) < 2 and name not in have:
            continue
        got = by_nodes.get(nodes)
        if got is None:
            bad += 1
            near = max(have.items(), key=lambda kv: len(kv[1] & nodes))
            print(f"MISMATCH {name}: missing {sorted(nodes - near[1])} extra {sorted(near[1] - nodes)} "
                  f"(closest schematic net {near[0]})")
        elif got != name:
            bad += 1
            print(f"NAME {name} is called {got}")
    wanted_nodes = set().union(*want.values())
    for name, nodes in have.items():
        stray = nodes - wanted_nodes
        multi = [n for n in nodes if n in wanted_nodes]
        if stray and len(nodes) > 1:
            bad += 1
            print(f"EXTRA net {name}: {sorted(nodes)}")
    print(f"{len(want)} design nets, {len(have)} schematic nets, {bad} problems")
    return bad


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1] if len(sys.argv) > 1 else "build/sch.xml") else 0)
