#!/bin/sh
# Full PCB run for carrier v2: schematic, footprints, placement, board, autorouting, import, DRC.
# Needs docker (image kicad/kicad:10.0), java 17+ and freerouting 1.9.0 (FREEROUTING_JAR), xvfb-run on Linux.
set -e
cd "$(dirname "$0")"
FR=${FREEROUTING_JAR:-/opt/fr/freerouting-1.9.0.jar}
KICAD="docker run --rm -u 0 -v $PWD:/w -w /w kicad/kicad:10.0"
python3 gen_sch.py
$KICAD python3 gen_footprints.py
$KICAD python3 fp_geometry.py
[ "$1" = "--keep-placement" ] || python3 place.py
$KICAD python3 gen_pcb.py build
rm -f build/carrier.ses
XVFB=""; command -v xvfb-run >/dev/null && XVFB="xvfb-run -a"
(cd build && $XVFB java -jar "$FR" -de carrier.dsn -do carrier.ses -mp 30 -mt 1 -dct 0 > freerouting.log 2>&1)
$KICAD python3 gen_pcb.py import
$KICAD kicad-cli pcb drc --schematic-parity -o build/drc.rpt carrier.kicad_pcb || true
grep -o '^\[[a-z_]*\]' build/drc.rpt | sort | uniq -c
