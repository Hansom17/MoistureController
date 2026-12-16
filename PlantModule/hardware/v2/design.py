"""Single source of truth for carrier v2: parts, nets and the ESP32-C6-MINI-1U pin map.

Same data shape as the v1 design.py (part(ref, sym, value, fp, pins, group, desc)), so the v1
generators (gen_sch.py, gen_pcb.py, jlc_export.py) can be pointed at it. They are not adapted yet:
v2 needs symbols for the ICs that the stock KiCad libraries may not have (see SYMBOLS_TODO).

Decisions behind this file: the planning doc "Carrier v2: Anforderungen und Plan" (15.12.2026).
  - ESP32-C6-MINI-1U-H4 module (u.FL antenna), all parts assembled by JLCPCB
  - 18650 without protection, on the board; charging from USB-C or a 5.5 V solar panel (BQ24074)
  - protection on the board (DW01A + FS8205A), reverse-polarity P-FET, NTC at the cell
  - everything that leaves the board hangs on 3V3_EXT (TPS22917, off in sleep)
  - 4 universal sensor ports, 2x I2C (through a TCA9517 that isolates the bus when 3V3_EXT is off)
  - 4 logic outputs OUT1..OUT4 for an external pump/valve driver, on a 2x4 2.54 mm pin header
    (Raspberry-Pi style, a driver board can be stacked on the two free mounting holes)
  - BME280 and VEML7700 on the board (VEML7700 in the strip not covered by the solar panel)
  - board 56 x 66 mm, mounting holes 38 x 48 mm centred (Sonoff IP66 box, 60 x 70 x 28 mm inside)
"""

# ESP32-C6-MINI-1U pads (datasheet table 3-1). GND pads 1, 2, 11, 14, 36-53; NC 4, 7, 21, 32-35.
MODULE_PADS = {
    3: "3V3", 5: "IO2", 6: "IO3", 8: "EN", 9: "IO4", 10: "IO5", 12: "IO0", 13: "IO1",
    15: "IO6", 16: "IO7", 17: "IO12", 18: "IO13", 19: "IO14", 20: "IO15", 22: "IO8", 23: "IO9",
    24: "IO18", 25: "IO19", 26: "IO20", 27: "IO21", 28: "IO22", 29: "IO23", 30: "RXD0", 31: "TXD0",
}

# Module pad name -> net. Strapping pins (4, 5, 8, 9, 15) all get a defined level.
MODULE_NETS = {
    "3V3": "+3V3", "EN": "EN",
    "IO0": "VBAT_SENSE",   # ADC1_CH0, switched divider
    "IO1": "P1_SIG",       # ADC1_CH1
    "IO2": "P2_SIG",       # ADC1_CH2
    "IO3": "P3_SIG",       # ADC1_CH3
    "IO4": "CHG_N",        # strapping (MTMS): pulled up, BQ24074 CHG is open drain
    "IO5": "IO5_PU",       # strapping (MTDI): spare, pulled up so it is never floating
    "IO6": "P4_SIG",       # ADC1_CH6
    "IO7": "BTN",          # LP pin: wakes the chip from deep sleep
    "IO8": "LED_K",        # strapping: LED low-active to 3V3, so the pin reads high at boot
    "IO9": "BOOT",         # strapping: weak internal pull-up, BOOT button to GND
    "IO12": "USB_DN", "IO13": "USB_DP",
    "IO14": "EXT_EN",      # 3V3_EXT on (TPS22917 ON), pull-down
    "IO15": "VDIV_EN",     # strapping (JTAG source, must never float): pull-down, battery divider on
    "TXD0": "TXD", "RXD0": "RXD",
    "IO18": "SDA", "IO19": "SCL",
    "IO20": "OUT1", "IO21": "OUT2", "IO22": "OUT3", "IO23": "OUT4",
}

# Footprints (KiCad stock names where they exist)
FP_R = "Resistor_SMD:R_0402_1005Metric"
FP_C = "Capacitor_SMD:C_0402_1005Metric"
FP_C10U = "Capacitor_SMD:C_0805_2012Metric"
FP_XH2 = "Connector_JST:JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical"
FP_XH3 = "Connector_JST:JST_XH_B3B-XH-A_1x03_P2.50mm_Vertical"
FP_XH4 = "Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical"
FP_PH2 = "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical"
FP_HDR3 = "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical"
FP_HDR2x4 = "Connector_PinHeader_2.54mm:PinHeader_2x04_P2.54mm_Vertical"
FP_SOT23 = "Package_TO_SOT_SMD:SOT-23"
FP_SOT23_5 = "Package_TO_SOT_SMD:SOT-23-5"
FP_SOT23_6 = "Package_TO_SOT_SMD:SOT-23-6"
FP_SOD123 = "Diode_SMD:D_SOD-123"
FP_SOD923 = "Diode_SMD:D_SOD-923"
FP_SW = "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A"

# LCSC numbers for jlc_export.py (checked in the JLCPCB catalogue on 15.12.2026)
LCSC = {
    "ESP32-C6-MINI-1U-H4": "C20627095", "BQ24074RGTR": "C54313", "DW01A": "C351410",
    "FS8205A": "C2830320", "DMG3415U": "C96616", "RT9080-33GJ5": "C841192",
    "TPS22917DBVR": "C2681320", "TCA9517ADGKR": "C201698", "BME280": "C92489",
    "VEML7700-TT": "C1850416", "USBLC6-2SC6": "C2687116", "ESD9L5.0ST5G": "C82326",
    "B5819W": "C8598", "TYPE-C-31-M-12": "C165948", "TYPE-C-31-M-06": "C129019",
    "XH3": "C51940188", "XH4": "C144395", "XH2": "C158012", "PH2": "C5251182",
    "HDR2x4": "", "HDR1x3": "C2937625", "TS-1187A": "C318884", "Keystone 54": "C2685232",
    "2N7002": "",  # TODO: basic part number
    "NTC 10k": "",  # TODO: 103AT-2 type, near the cell
}

# Symbols that the stock KiCad 10 library does not have: (pad number, pin name), from the datasheets.
# gen_sch.py draws them as boxes into lib/carrier_v2.kicad_sym. Everything else is a stock symbol, and
# design.py may name stock IC pins by name (e.g. "BAT"); a name on several pads means all of them.
CUSTOM_SYMBOLS = {
    # TECH PUBLIC FS8205A SOT-23-6 (LCSC C2830320): 1 S1, 2 D, 3 S2, 4 G2, 5 D, 6 G1
    # drawn with S1/S2 left, G1/G2 right and the two drain pads at the bottom
    "carrier_v2:FS8205A": [("1", "S1"), ("3", "S2"), ("2", "D"), ("6", "G1"), ("4", "G2"), ("5", "D")],
    # Richtek RT9080 TSOT-23-5: 1 VIN, 2 GND, 3 EN, 4 NC, 5 VOUT
    "carrier_v2:RT9080-33": [("1", "VIN"), ("2", "GND"), ("3", "EN"), ("4", "NC"), ("5", "VOUT")],
    # Vishay VEML7700-TT: 1 SCL, 2 VDD, 3 GND, 4 SDA
    "carrier_v2:VEML7700": [("2", "VDD"), ("3", "GND"), ("4", "SDA"), ("1", "SCL")],
    # Keystone 54 cell clip: three pads, all "1", no electrical function
    "carrier_v2:Keystone_54": [("1", "CLIP")],
}


def part(ref, sym, value, fp, pins, group, desc="", dnp=False):
    return {"ref": ref, "sym": sym, "value": value, "fp": fp, "pins": pins, "group": group,
            "desc": desc, "dnp": dnp}


def R(ref, value, a, b, group, desc=""):
    return part(ref, "Device:R", value, FP_R, {"1": a, "2": b}, group, desc)


def C(ref, value, a, b, group, desc="", fp=FP_C):
    return part(ref, "Device:C", value, fp, {"1": a, "2": b}, group, desc)


PARTS = []

# --- Radio module -------------------------------------------------------------------------------
PARTS += [
    part("U1", "RF_Module:ESP32-C6-MINI-1", "ESP32-C6-MINI-1U-H4",
         "carrier_v2:ESP32-C6-MINI-1U", {"module": MODULE_NETS}, "module",
         "u.FL on the module: pigtail to an SMA bulkhead in the box wall"),
    C("C1", "10uF", "+3V3", "GND", "module", "module supply bulk", FP_C10U),
    C("C2", "100nF", "+3V3", "GND", "module", "module supply"),
    R("R1", "10k", "+3V3", "EN", "module", "EN pull-up"),
    C("C3", "1uF", "EN", "GND", "module", "EN delay (power-up after 3V3 is stable)"),
    R("R2", "10k", "+3V3", "IO5_PU", "module", "keeps strapping pin IO5 defined"),
]

# --- Buttons, LED, UART -------------------------------------------------------------------------
PARTS += [
    part("SW1", "Switch:SW_Push", "RESET", FP_SW, {"1": "EN", "2": "GND"}, "ui"),
    part("SW2", "Switch:SW_Push", "BOOT", FP_SW, {"1": "BOOT", "2": "GND"}, "ui",
         "hold while pressing RESET for download mode"),
    part("SW3", "Switch:SW_Push", "USER", FP_SW, {"1": "BTN", "2": "GND"}, "ui",
         "user button on LP pin IO7 (wakes from deep sleep)"),
    R("R3", "100k", "+3V3", "BTN", "ui", "button pull-up (internal LP pull-up also possible)"),
    C("C4", "100nF", "BTN", "GND", "ui", "debounce"),
    part("D1", "Device:LED", "STATUS", "LED_SMD:LED_0603_1608Metric", {"1": "LED_K", "2": "LED_A"},
         "ui", "status LED, low-active"),
    R("R4", "1k", "+3V3", "LED_A", "ui", "LED resistor"),
    part("J1", "Connector:Conn_01x03_Pin", "UART", FP_HDR3, {"1": "GND", "2": "TXD", "3": "RXD"},
         "ui", "logs in light sleep (USB console does not survive it)", dnp=True),
]

# --- USB-C (two footprints in parallel, fit one) ----------------------------------------------
USB_PINS = {"VBUS": "VBUS", "D+": "USB_DP_C", "D-": "USB_DN_C", "CC1": "CC1", "CC2": "CC2",
            "GND": "GND", "SHIELD": "GND", "SBU1": None, "SBU2": None}
PARTS += [
    part("J2", "Connector:USB_C_Receptacle_USB2.0_16P", "TYPE-C-31-M-12",
         "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12", USB_PINS, "usb",
         "horizontal, at the edge facing the PG7 gland (option)"),
    part("J3", "Connector:USB_C_Receptacle_USB2.0_16P", "TYPE-C-31-M-06",
         "carrier_v2:USB_C_Vertical_TYPE-C-31-M-06", USB_PINS, "usb",
         "vertical, plug in with the lid open (option)", dnp=True),
    R("R5", "5.1k", "CC1", "GND", "usb", "UFP CC1"),
    R("R6", "5.1k", "CC2", "GND", "usb", "UFP CC2"),
    part("U2", "Power_Protection:USBLC6-2P6", "USBLC6-2SC6", FP_SOT23_6,
         {"1": "USB_DP_C", "6": "USB_DP", "3": "USB_DN_C", "4": "USB_DN", "5": "VBUS", "2": "GND"},
         "usb", "ESD on D+/D-; pads 1/6 and 3/4 are pass-through pairs"),
]

# --- Charging: USB or solar -> BQ24074 -> VSYS ---------------------------------------------------
PARTS += [
    part("J4", "Connector:Conn_01x02_Pin", "SOLAR", FP_XH2, {"1": "SOLAR", "2": "GND"}, "charge",
         "5.5 V / 80 mA panel under the lid"),
    part("D2", "Device:D_Schottky", "B5819W", FP_SOD123, {"1": "VIN_CHG", "2": "VBUS"}, "charge",
         "USB into the charger (OR with solar)"),
    part("D3", "Device:D_Schottky", "B5819W", FP_SOD123, {"1": "VIN_CHG", "2": "SOLAR"}, "charge",
         "solar into the charger, blocks back-feed into the panel at night"),
    C("C5", "4.7uF", "VIN_CHG", "GND", "charge", "charger input", FP_C10U),
    part("U3", "Battery_Management:BQ24074RGT", "BQ24074RGTR", "Package_DFN_QFN:VQFN-16-1EP_3x3mm_P0.5mm_EP1.6x1.6mm",
         {"IN": "VIN_CHG", "OUT": "VSYS", "BAT": "BAT", "VSS": "GND",
          "CHG": "CHG_N", "PGOOD": None, "CE": "GND", "EN1": "VSYS", "EN2": "GND",
          "ISET": "ISET", "ILIM": "ILIM", "TMR": "GND", "TS": "TS", "ITERM": None},
         "charge",
         "EN2=0 EN1=1 (EN1 on OUT, max 5.5 V): USB500 mode, input limit 500 mA with VIN-DPM 4.5 V (protects the panel); "
         "CE low = charge; TMR to GND disables the safety timers (a solar charge takes > 5 h)"),
    R("R7", "1.8k", "ISET", "GND", "charge", "charge current 890/1.8k = 0.49 A"),
    R("R8", "1.5k", "ILIM", "GND", "charge", "input limit in ILIM mode (not used in USB500, fitted for options)"),
    part("RT1", "Device:Thermistor_NTC", "10k NTC 103AT", "Resistor_SMD:R_0603_1608Metric",
         {"1": "TS", "2": "GND"}, "charge", "at the cell: no charging below 0 C or above 50 C"),
    R("R10", "100k", "+3V3", "CHG_N", "charge", "CHG open-drain pull-up (also keeps strapping IO4 high)"),
    C("C6", "4.7uF", "VSYS", "GND", "charge", "system output", FP_C10U),
    C("C7", "4.7uF", "BAT", "GND", "charge", "battery pin", FP_C10U),
]

# --- Cell: connector, protection, reverse polarity ----------------------------------------------
PARTS += [
    part("J5", "Connector:Conn_01x02_Pin", "CELL", FP_PH2, {"1": "CELL_P", "2": "CELL_N"}, "cell",
         "18650 with wire leads; removable so the screws under the cell can be reached"),
    part("BT1", "carrier_v2:Keystone_54", "Keystone 54", "Battery:BatteryClip_Keystone_54_D16-19mm", {"CLIP": None}, "cell",
         "body clip for the cell (2x); holds, no contact"),
    part("BT2", "carrier_v2:Keystone_54", "Keystone 54", "Battery:BatteryClip_Keystone_54_D16-19mm", {"CLIP": None}, "cell"),
    part("Q1", "Transistor_FET:Q_PMOS_GSD", "DMG3415U", FP_SOT23, {"G": "GND", "S": "BAT_Q", "D": "CELL_P"},
         "cell", "reverse polarity: conducts only with the cell the right way round"),
    part("U4", "Battery_Management:DW01A", "DW01A", FP_SOT23_6,
         {"VCC": "DW_VCC", "GND": "CELL_N", "OD": "DW_OD", "OC": "DW_OC", "CS": "DW_CS", "TD": None},
         "cell", "over-charge, over-discharge (2.4 V), over-current, short"),
    R("R11", "100", "CELL_P", "DW_VCC", "cell"),
    C("C8", "100nF", "DW_VCC", "CELL_N", "cell"),
    R("R12", "1k", "DW_CS", "GND", "cell", "current sense to pack minus"),
    part("Q2", "carrier_v2:FS8205A", "FS8205A", FP_SOT23_6,
         {"S1": "CELL_N", "G1": "DW_OD", "S2": "GND", "G2": "DW_OC", "D": "FET_D"},
         "cell", "dual N-FET in the low side; GND = pack minus"),
    part("JP1", "Jumper:SolderJumper_2_Bridged", "I_MEAS", "Jumper:SolderJumper-2_P1.3mm_Bridged_RoundedPad1.0x1.5mm",
         {"1": "BAT_Q", "2": "BAT"}, "cell",
         "all cell current passes here: cut and bridge with a meter to measure (specs 18.9)"),
]
# --- 3V3 and the switched rail -------------------------------------------------------------------
PARTS += [
    part("U5", "carrier_v2:RT9080-33", "RT9080-33GJ5", FP_SOT23_5,
         {"VIN": "VSYS", "EN": "VSYS", "GND": "GND", "VOUT": "+3V3", "NC": None}, "power",
         "Iq 2 uA; dropout means the cell is usable down to about 3.4 V (batt_critical_mv 3400)"),
    C("C9", "1uF", "VSYS", "GND", "power"),
    C("C10", "10uF", "+3V3", "GND", "power", "", FP_C10U),
    part("U6", "Power_Management:TPS22917DBV", "TPS22917DBVR", FP_SOT23_6,
         {"VIN": "+3V3", "ON": "EXT_EN", "GND": "GND", "CT": "EXT_CT", "QOD": "3V3_EXT", "VOUT": "3V3_EXT"},
         "power", "3V3_EXT: everything that leaves the board, off in sleep"),
    R("R13", "100k", "EXT_EN", "GND", "power", "rail off unless the firmware drives IO14"),
    C("C11", "1nF", "EXT_CT", "GND", "power", "soft start"),
    C("C12", "1uF", "3V3_EXT", "GND", "power"),
]

# --- Battery measurement (switched divider) ------------------------------------------------------
PARTS += [
    part("Q3", "Transistor_FET:Q_PMOS_GSD", "DMG3415U", FP_SOT23, {"G": "VDIV_G", "S": "BAT", "D": "VDIV_TOP"},
         "vbat", "high-side switch for the divider"),
    R("R14", "100k", "BAT", "VDIV_G", "vbat", "keeps Q3 off"),
    part("Q4", "Transistor_FET:Q_NMOS_GSD", "2N7002", FP_SOT23, {"G": "VDIV_EN", "S": "GND", "D": "VDIV_G"},
         "vbat", "IO15 high -> divider on"),
    R("R15", "100k", "VDIV_EN", "GND", "vbat", "strapping IO15 must never float; divider off by default"),
    R("R16", "100k", "VDIV_TOP", "VBAT_SENSE", "vbat", "divider top (firmware divider = 200 %)"),
    R("R17", "100k", "VBAT_SENSE", "GND", "vbat", "divider bottom"),
    C("C13", "100nF", "VBAT_SENSE", "GND", "vbat", "ADC sample-and-hold buffer"),
]

# --- Sensor ports P1..P4: 3V3_EXT | SIG | GND ---------------------------------------------------
for n in range(1, 5):
    PARTS += [
        part(f"J{5 + n}", "Connector:Conn_01x03_Pin", f"P{n}", FP_XH3,
             {"1": "3V3_EXT", "2": f"P{n}_EXT", "3": "GND"}, "ports",
             "moisture (analog), DS18B20 or pulse input (digital)"),
        R(f"R{17 + n}", "10k", f"P{n}_EXT", f"P{n}_SIG", "ports",
          "limits back-feed into an unpowered sensor to 0.3 mA"),
        C(f"C{13 + n}", "100nF", f"P{n}_SIG", "GND", "ports", "ADC filter (1 ms with the 10k)"),
        part(f"D{3 + n}", "Device:D_TVS", "ESD9L5.0ST5G", FP_SOD923, {"1": f"P{n}_EXT", "2": "GND"},
             "ports", "ESD on the long sensor cable"),
    ]

# --- I2C: ESP side (A) -> TCA9517 -> sensor side (B, on 3V3_EXT) --------------------------------
PARTS += [
    part("U7", "Logic_LevelTranslator:TCA9517ADGK", "TCA9517ADGKR", "Package_SO:VSSOP-8_3x3mm_P0.65mm",
         {"VCCA": "+3V3", "VCCB": "3V3_EXT", "SDAA": "SDA", "SCLA": "SCL",
          "SDAB": "SDA_EXT", "SCLB": "SCL_EXT", "EN": "3V3_EXT", "GND": "GND"},
         "i2c", "isolates the sensor bus when 3V3_EXT is off (check powered-off behaviour of the B side)"),
    R("R22", "10k", "+3V3", "SDA", "i2c", "A side pull-up"),
    R("R23", "10k", "+3V3", "SCL", "i2c", "A side pull-up"),
    R("R24", "4.7k", "3V3_EXT", "SDA_EXT", "i2c", "B side pull-up, unpowered in sleep"),
    R("R25", "4.7k", "3V3_EXT", "SCL_EXT", "i2c", "B side pull-up, unpowered in sleep"),
    C("C18", "100nF", "3V3_EXT", "GND", "i2c"),
]
for n in (1, 2):
    PARTS.append(part(f"J{9 + n}", "Connector:Conn_01x04_Pin", f"I2C{n}", FP_XH4,
                      {"1": "3V3_EXT", "2": "GND", "3": "SDA_EXT", "4": "SCL_EXT"}, "i2c",
                      "external SHT41 / reserve"))
PARTS += [
    part("D8", "Device:D_TVS", "ESD9L5.0ST5G", FP_SOD923, {"1": "SDA_EXT", "2": "GND"}, "i2c"),
    part("D9", "Device:D_TVS", "ESD9L5.0ST5G", FP_SOD923, {"1": "SCL_EXT", "2": "GND"}, "i2c"),
    part("U8", "Sensor:BME280", "BME280", "Package_LGA:Bosch_LGA-8_2.5x2.5mm_P0.65mm_ClockwisePinNumbering",
         {"VDD": "3V3_EXT", "VDDIO": "3V3_EXT", "GND": "GND", "SDI": "SDA_EXT", "SCK": "SCL_EXT",
          "SDO": "GND", "CSB": "3V3_EXT"}, "i2c", "address 0x76; pressure and box humidity"),
    C("C19", "100nF", "3V3_EXT", "GND", "i2c", "BME280"),
    part("U9", "carrier_v2:VEML7700", "VEML7700-TT", "carrier_v2:VEML7700",
         {"VDD": "3V3_EXT", "GND": "GND", "SDA": "SDA_EXT", "SCL": "SCL_EXT"}, "i2c",
         "address 0x10; place in the 10 mm strip not covered by the solar panel"),
    C("C20", "100nF", "3V3_EXT", "GND", "i2c", "VEML7700"),
]

# --- Outputs OUT1..OUT4 to an external driver board: 2x4 pin header -----------------------------
# Header pin order (odd row / even row): 1 GND, 2 3V3_EXT, 3 OUT1, 4 OUT2, 5 OUT3, 6 OUT4, 7 SDA_EXT, 8 SCL_EXT
PARTS.append(part("J12", "Connector_Generic:Conn_02x04_Odd_Even", "OUT", FP_HDR2x4,
                  {"1": "GND", "2": "3V3_EXT", "3": "OUT1_EXT", "4": "OUT2_EXT", "5": "OUT3_EXT",
                   "6": "OUT4_EXT", "7": "SDA_EXT", "8": "SCL_EXT"}, "out",
                  "centred between the two mounting holes that are not under the cell; "
                  "a driver board stacks on it like a Raspberry Pi HAT"))
for n in range(1, 5):
    PARTS += [
        R(f"R{25 + n}", "100", f"OUT{n}", f"OUT{n}_EXT", "out", "series resistor, PWM capable"),
        R(f"R{29 + n}", "100k", f"OUT{n}_EXT", "GND", "out", "output low in reset and deep sleep"),
        part(f"D{9 + n}", "Device:D_TVS", "ESD9L5.0ST5G", FP_SOD923, {"1": f"OUT{n}_EXT", "2": "GND"}, "out"),
    ]

# --- Mechanics ------------------------------------------------------------------------------------
BOARD_W, BOARD_H = 56.0, 66.0
HOLES = [(9.0, 9.0), (47.0, 9.0), (9.0, 57.0), (47.0, 57.0)]  # 38 x 48 mm, centred; check against the box
for n, (x, y) in enumerate(HOLES, 1):
    PARTS.append(part(f"H{n}", "Mechanical:MountingHole", "M3", "MountingHole:MountingHole_3.2mm_M3",
                      {}, "mech", f"at ({x}, {y}) mm"))
