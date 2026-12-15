# Carrier v2 (in planning)

Status: **netlist draft, no schematic or PCB yet.** The requirements and every decision behind this
folder are in the planning doc "Carrier v2: Anforderungen und Plan" (15.12.2026).

| File | What |
| --- | --- |
| `design.py` | Parts, nets and the ESP32-C6-MINI-1U pin map, in the same shape as the v1 `design.py` |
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

## Review schematic

`python3 gen_sch.py` writes `carrier.kicad_sch` and `lib/carrier_v2.kicad_sym` from `design.py` (no KiCad
needed). Open `carrier.kicad_pro` in KiCad 10. Like v1, every pin has a global net label, so the sheet
shows exactly the netlist in `design.py`; parts are grouped by function, not drawn as a schematic.
Stock symbols are vendored in `lib/stock/`. Generated IC symbols (everything in `SYMBOLS_TODO` except
the module) still use the pin name as pin number. The module symbol uses the real pad numbers.

## Still to do before a PCB

1. Real pin numbers for the generated IC symbols, and footprints for the parts in `SYMBOLS_TODO`.
2. `gen_pcb.py` / `jlc_export.py` for this folder (handle the `dnp` flag).
3. Check the TCA9517 B side when VCCB is off, the USBLC6 pinout and the Keystone 54 clip spacing for 66 mm.
4. Placement: cell strip, antenna pigtail exit, VEML7700 outside the panel's shadow, pin header between
   the two free holes.

## Found on the way

`firmware/boards/carrier-v1.json` names the ADC channels one too low (GPIO1 is ADC1_CH1 on the C6, not
CH0). The firmware maps by GPIO (`hal_adc.c: channel_of` uses `adc_oneshot_io_to_channel`), so it has no
effect today, but the file should be corrected.
