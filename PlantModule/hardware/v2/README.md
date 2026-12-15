# Carrier v2 (in planning)

Status: **first complete PCB draft (4 layers, autorouted, DRC clean), not reviewed, not ordered.** The requirements and every decision behind this
folder are in the planning doc "Carrier v2: Anforderungen und Plan" (15.12.2026).

| File | What |
| --- | --- |
| `design.py` | Parts, nets and the ESP32-C6-MINI-1U pin map, in the same shape as the v1 `design.py` |
| `carrier.kicad_pro` / `.kicad_sch` / `.kicad_pcb` | KiCad 10 project, generated (see below) |
| `placement.json` | Part positions on the board (written by `place.py`, can be edited) |
| `docs/render_top.png`, `docs/placement.png` | 3D render of the top side, placement map |
| `carrier-v2.json` | Draft board description. Not in `firmware/boards/` yet, because `gen_boards.py` does not know the `valve` role, more than 6 ports (`MC_MAX_PORTS`) or the `battery.enable_gpio` and `charger` keys |

## In short

- Board 56 × 66 mm, M3 holes 38 × 48 mm centred (Sonoff IP66 box, inside 60 × 70 × 28 mm). The 18650 lies
  on top along one long edge; the solar panel sits under the clear lid above it.
- ESP32-C6-MINI-1U-H4 (u.FL), USB-C horizontal or vertical (two footprints, fit one).
- BQ24074 charger from USB or a 5.5 V solar panel (USB500 mode with VIN-DPM, timers off, NTC at the cell),
  DW01A + FS8205A protection, reverse-polarity P-FET, RT9080 LDO (2 µA).
- 3V3_EXT (TPS22917, IO14) powers everything that leaves the board and is off in sleep; the I2C bus to it
  goes through a TCA9517 that isolates it.
- 4 sensor ports (XH 3-pin, 10 kΩ series, ESD), 2 × I2C (XH 4-pin), BME280 and VEML7700 on the board.
- OUT1–OUT4: logic outputs (PWM) on a 2 × 4 pin header for an external pump/valve driver board.

## How the files are made

Everything comes from `design.py`; nothing in the KiCad files is edited by hand yet.

| Step | Script | Needs |
| --- | --- | --- |
| Schematic (review sheet: global label per pin, parts grouped by function) | `gen_sch.py` | python3 |
| Footprints KiCad does not ship (module -1U, VEML7700, vertical USB-C) | `gen_footprints.py` | KiCad python |
| Footprint sizes for the placer | `fp_geometry.py` | KiCad python |
| Placement (hand-placed connectors/holes/clips/module, the rest greedy) | `place.py` | python3 + numpy |
| Board, GND fan-out vias, Specctra export; route import, GND stitching, zone fill | `gen_pcb.py build` / `import` | KiCad python |
| Autorouting | Freerouting 1.9.0 | java 17+ |

`./route.sh` runs it all with the `kicad/kicad:10.0` docker image (`--keep-placement` keeps
`placement.json`). Symbols: stock KiCad 10, vendored in `lib/stock/`; the four the library lacks
(FS8205A, RT9080, VEML7700, Keystone 54) are drawn from `design.CUSTOM_SYMBOLS` with the datasheet pad
numbers (`netlist.py`).

## PCB draft

- 56 × 66 mm, 4 layers (F signals + GND, In1 solid GND, In2 signals + GND, B signals + GND), all parts on
  top. Rules: 0.15 mm track/space, vias 0.6/0.3 mm (power 0.8/0.4), power nets 0.4 mm. Fits JLCPCB's
  standard 4-layer process.
- The cell lies along the left edge (x 0..20 mm) on two Keystone 54 clips; under it only the NTC and, at
  the sides where the cell curves away, low SMD parts. The two holes under the cell are covered by it.
- Connectors are top entry (JST XH vertical) in three columns; USB-C horizontal at the bottom edge, the
  optional vertical USB-C (DNP) at the right edge. Pin header OUT between the two free holes.
- VEML7700 at the top edge (outside the panel's shadow), module below it with the u.FL at the top.
- KiCad DRC: no errors, 0 unconnected. Left: silkscreen warnings and 6 parity warnings for the clip pads
  (they have no net on purpose).

## Before ordering

1. Review placement and routing in KiCad (power paths, USB D+/D-, the charger's thermal pad).
2. Check against the datasheets: VEML7700 pin 1 position (top-view layout), the vertical USB-C footprint,
   TCA9517 B side when VCCB is off, the Keystone 54 clip position for the 18650's length.
3. Fit check in the box: cell height on the clips, antenna pigtail exit, cable entry to the connectors.
4. JLCPCB BOM/CPL export for v2 (`jlc_export.py` is still v1 only), LCSC numbers for 2N7002, NTC, header.

## Found on the way

`firmware/boards/carrier-v1.json` names the ADC channels one too low (GPIO1 is ADC1_CH1 on the C6, not
CH0). The firmware maps by GPIO (`hal_adc.c: channel_of` uses `adc_oneshot_io_to_channel`), so it has no
effect today, but the file should be corrected.
