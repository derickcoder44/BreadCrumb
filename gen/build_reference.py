"""Build gen/reference.json (the design's intended parts and connections) from the
first flat schematic's netlist plus the later design changes:
  - single GPS receiver with external antenna: ZED-F9P (RTK), which replaced the MAX-M10S
  - RF front end: ESD diode and matching pads on the antenna line
  - barometer, piezo buzzer, sync connector, and the fixes from the design review
  - one WS2812B NeoPixel instead of three discrete LEDs
  - analog rail renamed +3V3A -> +3.3VA (matches the KiCad power symbol)
"""
import json, os, re
import xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__))
root = ET.parse(os.path.join(HERE, "reference_netlist.xml")).getroot()
flat = open(os.path.join(HERE, "flat_reference.kicad_sch")).read()
sym = dict((r, l) for l, r in re.findall(r'\(lib_id "([^"]+)"\)(?:(?!\(lib_id).)*?\(property "Reference" "([^"]+)"', flat, flags=re.S))
comps = {c.get("ref"): {"value": c.findtext("value") or "", "footprint": c.findtext("footprint") or "",
                        "symbol": sym[c.get("ref")]} for c in root.find("components").findall("comp")}
nets = {}
for n in root.find("nets").findall("net"):
    name = n.get("name").lstrip("/")
    nets[name] = set("%s.%s" % (x.get("ref"), x.get("pin")) for x in n.findall("node"))

def move(node, net):
    for s in nets.values():
        s.discard(node)
    if net:
        nets.setdefault(net, set()).add(node)

# --- remove the SAM-M10Q receiver, its parts, the discrete LEDs and spare test points
for ref in "U4 C13 C14 D2 D3 D4 R15 R16 R17 TP14 TP15 TP16 TP17 TP6 R11 R12 C1 C5".split():
    del comps[ref]
    for s in nets.values():
        for node in [x for x in s if x.split(".")[0] == ref]:
            s.discard(node)
# --- the MAX-M10S takes over the primary GNSS nets
for pin, net in {"2": "GNSS_TX", "3": "GNSS_RX", "4": "GNSS_PPS", "9": "GNSS_RST", "18": "GNSS_SAFEBOOT",
                 "5": "GNSS_EXTINT", "16": None, "17": None, "14": "GNSS_VCC_RF", "11": "GNSS_RF"}.items():
    move("U8." + pin, net)
move("R18.1", "GNSS_VCC_RF")
for pin in ("18", "19", "20", "28", "27"):      # IO14, IO15, IO16, IO33, IO47 now unused
    move("U1." + pin, None)
move("U1.34", "LED_DATA")                        # IO38 drives the NeoPixel
# --- RF front end: SMA -> ESD + bias feed + pi network -> RF_IN
comps["D5"] = {"value": "BPESD0402-05ST", "footprint": "Diode_SMD:D_0402_1005Metric", "symbol": "Device:D_TVS"}
comps["R19"] = {"value": "0R", "footprint": "Resistor_SMD:R_0402_1005Metric", "symbol": "Device:R"}
comps["C24"] = {"value": "DNP", "footprint": "Capacitor_SMD:C_0402_1005Metric", "symbol": "Device:C"}
comps["C25"] = {"value": "DNP", "footprint": "Capacitor_SMD:C_0402_1005Metric", "symbol": "Device:C"}
for node, net in {"J6.1": "GNSS_RF_ANT", "L1.1": "GNSS_RF_ANT", "D5.1": "GNSS_RF_ANT", "C24.1": "GNSS_RF_ANT",
                  "R19.1": "GNSS_RF_ANT", "R19.2": "GNSS_RF", "C25.1": "GNSS_RF",
                  "D5.2": "GND", "C24.2": "GND", "C25.2": "GND"}.items():
    move(node, net)
# --- NeoPixel
# 5 x 5 mm WS2812B-B-V6 (LCSC C52941391): rated 3.3-5.3 V, so it runs from +3V3 with 3.3 V data
comps["D2"] = {"value": "WS2812B-B-V6", "footprint": "LED_SMD:LED_WS2812B_PLCC4_5.0x5.0mm_P3.2mm", "symbol": "LED:WS2812B"}
comps["C23"] = {"value": "100nF", "footprint": "Capacitor_SMD:C_0603_1608Metric", "symbol": "Device:C"}
for node, net in {"D2.1": "+3V3", "D2.3": "GND", "D2.4": "LED_DATA", "C23.1": "+3V3", "C23.2": "GND"}.items():
    move(node, net)
comps["U8"]["value"] = "MAX-M10S-00B"
comps["TP4"]["value"] = "+3.3VA"
# --- changes from the reference-circuit review
comps["F1"]["value"] = "750mA"                   # 500 mA part derates to 0.40 A at 40 C
comps["R18"] = {"value": "33R 0.5W", "footprint": "Resistor_SMD:R_1210_3225Metric", "symbol": "Device:R"}  # SparkFun value; survives a shorted antenna
comps["C19"] = {"value": "10uF 25V", "footprint": "Capacitor_SMD:C_0805_2012Metric", "symbol": "Device:C"}  # MEMSIC: minimum 10 uF on CAP
comps["R9"]["value"] = "499R"
comps["J2"]["value"] = "SERIAL"
comps["J5"]["value"] = "DEBUG"
for ref in ("J2", "J4", "J5"):                  # JST XH instead of bare pin headers
    comps[ref]["footprint"] = "Connector_JST:JST_XH_B6B-XH-A_1x06_P2.50mm_Vertical"                    # Espressif hardware design guidelines
# --- barometer (Bosch BMP581, I2C address 0x46) and piezo buzzer
C0603, R0603 = "Capacitor_SMD:C_0603_1608Metric", "Resistor_SMD:R_0603_1608Metric"
comps["U9"] = {"value": "BMP581", "footprint": "GPS-Clicker:Bosch_LGA-10_2x2mm_P0.5mm_BMP581", "symbol": "GPS-Clicker:BMP581"}
comps["C26"] = {"value": "100nF", "footprint": C0603, "symbol": "Device:C"}
comps["C27"] = {"value": "100nF", "footprint": C0603, "symbol": "Device:C"}
comps["BZ1"] = {"value": "PKLCS1212E4001", "footprint": "Buzzer_Beeper:Buzzer_Murata_PKLCS1212E", "symbol": "Device:Buzzer"}
comps["Q1"] = {"value": "MMBT3904", "footprint": "Package_TO_SOT_SMD:SOT-23", "symbol": "Transistor_BJT:Q_NPN_BEC"}
comps["R20"] = {"value": "1k", "footprint": R0603, "symbol": "Device:R"}
comps["R21"] = {"value": "1k", "footprint": R0603, "symbol": "Device:R"}
comps["R22"] = {"value": "10k", "footprint": R0603, "symbol": "Device:R"}
for node, net in {"U9.10": "+3V3A", "U9.1": "+3V3A", "U9.6": "+3V3A", "C26.1": "+3V3A", "C27.1": "+3V3A",
                  "C26.2": "GND", "C27.2": "GND", "U9.3": "GND", "U9.5": "GND", "U9.8": "GND", "U9.9": "GND",
                  "U9.2": "I2C_SCL", "U9.4": "I2C_SDA", "U9.7": "BARO_INT", "U1.19": "BARO_INT",
                  "U1.18": "BUZZER", "R20.1": "BUZZER", "R20.2": "BUZZ_B", "Q1.1": "BUZZ_B", "R22.1": "BUZZ_B",
                  "R22.2": "GND", "Q1.2": "GND", "Q1.3": "BUZZ_SW", "BZ1.2": "BUZZ_SW", "R21.2": "BUZZ_SW",
                  "BZ1.1": "+3V3", "R21.1": "+3V3"}.items():
    move(node, net)
# --- RTK: the ZED-F9P-04B replaces the MAX-M10S (same nets, wired per the u-blox integration manual)
for s in nets.values():
    for node in [x for x in s if x.startswith("U8.")]:
        s.discard(node)
comps["U8"] = {"value": "ZED-F9P-04B", "footprint": "RF_GPS:ublox_ZED", "symbol": "RF_GPS:ZED-F9P"}
for pin, net in {"33": "+3V3A", "34": "+3V3A", "36": "+3V3A",            # VCC, VCC, V_BCKP tied to VCC
                 "38": "GND",                                           # V_USB grounded: USB unused
                 "1": "GND", "3": "GND", "12": "GND", "14": "GND", "32": "GND", "37": "GND", "41": "GND",
                 "48": "GND", "55": "GND",
                 "42": "GNSS_TX", "43": "GNSS_RX", "53": "GNSS_PPS", "49": "GNSS_RST", "50": "GNSS_SAFEBOOT",
                 "51": "GNSS_EXTINT", "7": "GNSS_VCC_RF", "2": "GNSS_RF", "20": "RTK_STAT"}.items():
    move("U8." + pin, net)
move("TP7.1", "RTK_STAT")
comps["TP7"]["value"] = "RTK_STAT"
comps["L1"]["value"] = "47nH LQG15HS47NJ02D"       # u-blox: >500 ohm across 1-1.8 GHz
comps["C20"]["value"] = "100nF"                    # u-blox bias-feed filter value
# --- changes from the nine-agent review
def net_of(node):
    return next(k for k, v in nets.items() if node in v)
j5 = [net_of("J5.%d" % i) for i in range(1, 7)]          # was GND, TCK, TDO, TDI, TMS, +3V3
for i, net in enumerate([j5[0], j5[5], j5[1], j5[2], j5[3], j5[4]], 1):
    move("J5.%d" % i, net)                                # GND on 1 and +3V3 on 2, like J2
j4 = [net_of("J4.%d" % i) for i in range(1, 3)]          # was +3V3, GND
move("J4.1", j4[1]); move("J4.2", j4[0])
move("U1.22", None); move("U1.20", "GNSS_TX")            # receiver TXD to IO16: IO18 glitches high at power-up
comps["R23"] = {"value": "1k", "footprint": R0603, "symbol": "Device:R"}     # limits contention when U1 drives INT2
move("U1.9", "IMU_SYNC"); move("R23.2", "IMU_SYNC"); move("R23.1", "IMU_INT2")
comps["D5"] = {"value": "ESD5311N", "footprint": "Diode_SMD:D_SOD-882", "symbol": "Device:D_TVS"}   # clamps at 21 V
# --- antenna supervisor: u-blox integration manual fig. 46, values from the SparkFun MicroMod ZED-F9P board
R0402 = "Resistor_SMD:R_0402_1005Metric"
comps["Q2"] = {"value": "DMP21D0UT", "footprint": "Package_TO_SOT_SMD:SOT-523", "symbol": "Transistor_FET:Q_PMOS_GSD"}
comps["U10"] = {"value": "OPA344NA", "footprint": "Package_TO_SOT_SMD:SOT-23-5", "symbol": "Amplifier_Operational:MCP6L91T-EOT"}
comps["R24"] = {"value": "10k", "footprint": R0603, "symbol": "Device:R"}
# ANTSUP jumper as on the SparkFun board, on a 3-pin header so it can be moved by hand:
# shunt 1-2 = gate pulled down (antenna always on); shunt 2-3 = gate on ESP32 IO47 (ANT_OFF, high = off; R24 keeps it off in reset).
# The receiver's own ANT_OFF pin is left open, as on the SparkFun RTK EVK: it still detects short / open and reports them.
comps["R27"] = {"value": "10k", "footprint": R0603, "symbol": "Device:R"}
comps["JP1"] = {"value": "ANT PWR", "footprint": "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical", "symbol": "Jumper:Jumper_3_Bridged12"}
comps["R25"] = {"value": "1k", "footprint": R0603, "symbol": "Device:R"}
comps["R26"] = {"value": "100k", "footprint": R0603, "symbol": "Device:R"}
comps["C28"] = {"value": "100nF", "footprint": C0603, "symbol": "Device:C"}
move("U8.5", None)
for node, net in {"Q2.2": "GNSS_VCC_RF", "R24.1": "GNSS_VCC_RF", "Q2.1": "ANT_GATE", "JP1.2": "ANT_GATE", "R24.2": "ANT_OFF", "JP1.3": "ANT_OFF", "U1.27": "ANT_OFF",
                  "JP1.1": "ANT_PD", "R27.1": "ANT_PD", "R27.2": "GND",
                  "Q2.3": "ANT_FEED", "R18.1": "ANT_FEED", "R25.1": "ANT_FEED",
                  "R18.2": "ANT_SHORT", "C20.1": "ANT_SHORT", "L1.2": "ANT_SHORT", "U8.6": "ANT_SHORT", "U10.4": "ANT_SHORT",
                  "R25.2": "ANT_SENSE", "R26.1": "ANT_SENSE", "U10.3": "ANT_SENSE", "U10.1": "ANT_DET", "U8.4": "ANT_DET",
                  "U10.5": "+3V3A", "C28.1": "+3V3A", "U10.2": "GND", "C28.2": "GND", "R26.2": "GND"}.items():
    move(node, net)
comps["J6"]["value"] = "SMA RA"
comps["J6"]["footprint"] = "GPS-Clicker:SMA_BWSMA-KWE-Z001_Horizontal"   # right-angle THT SMA: 4 soldered posts, far stronger than an edge launch
comps["U1"]["footprint"] = "GPS-Clicker:ESP32-S3-MINI-1"                       # S2 pads (identical), S3 body: 0.5 mm longer at the antenna
comps["R18"] = {"value": "10R 1W", "footprint": "Resistor_SMD:R_2512_6332Metric", "symbol": "Device:R"}  # u-blox value
# --- layout-driven GPIO moves: the sensor signals go to the module pins that face the sensors
# (top-right corner). Any GPIO carries I2C and interrupts through the GPIO matrix; on the N8 module
# (no PSRAM) IO33-IO37 and IO48 are free, and none of them is a strapping pin.
for old, new in (("12", "33"),      # I2C_SDA   IO8  -> IO37
                 ("13", "32"),      # I2C_SCL   IO9  -> IO36
                 ("10", "31"),      # MAG_INT   IO6  -> IO35
                 ("19", "30"),      # BARO_INT  IO15 -> IO48
                 ("8", "29"),       # IMU_INT1  IO4  -> IO34
                 ("9", "28"),       # IMU_SYNC  IO5  -> IO33
                 ("6", "22"),       # GNSS_EXTINT IO2 -> IO18
                 ("11", "19"),      # GNSS_RST  IO7  -> IO15
                 ("18", "26"),      # BUZZER    IO14 -> IO26
                 ("5", "18")):      # CLICK     IO1  -> IO14
    net = net_of("U1." + old)
    move("U1." + old, None)
    move("U1." + new, net)
# --- rail rename, drop empty / single-pin leftovers
nets["+3.3VA"] = nets.pop("+3V3A")
nets["SYNC_IN"] = nets.pop("IO10")              # J4 is the time-sync port
nets["SYNC_OUT"] = nets.pop("IO11")
comps["J4"]["value"] = "SYNC"
# --- project copies of stock footprints carrying working 3D models
for ref, fp in {"SW1": "SW_Push_1P1T_XKB_TS-1187A", "SW2": "SW_Push_1P1T_XKB_TS-1187A",
                "SW3": "SW_Push_1P1T_XKB_TS-1187A",
                "BZ1": "Buzzer_Murata_PKLCS1212E", "J1": "USB_C_Receptacle_HRO_TYPE-C-31-M-12",
                "Q2": "SOT-523", "U8": "ublox_ZED"}.items():
    comps[ref]["footprint"] = "GPS-Clicker:" + fp
comps["SW3"]["value"] = "CLICK TS-1187A"
# Qwiic: vertical (top-entry) SH socket, so it fits between the debug header and the buzzer
comps["J3"]["value"] = "Qwiic SM04B-SRSS-TB"
comps["J3"]["footprint"] = "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal"
# --- every test point is a Keystone 5000-series through-hole hook loop
# (5000 red on the rails, 5001 black on ground, 5004 yellow on signals)
for ref in [r for r in comps if r.startswith("TP")]:
    kind = {"TP1": "5000-5004", "TP2": "5000-5004", "TP3": "5000-5004", "TP4": "5000-5004", "TP5": "5001"}.get(ref, "5004")
    comps[ref]["footprint"] = "GPS-Clicker:TestPoint_Keystone_%s_Miniature" % kind
# --- M3 mounting holes, plated and tied to ground
for i in range(1, 5):
    comps["H%d" % i] = {"value": "M3", "footprint": "MountingHole:MountingHole_3.2mm_M3_Pad_Via",
                        "symbol": "Mechanical:MountingHole_Pad"}
    nets["GND"].add("H%d.1" % i)
# --- off-board click button: top-entry JST-XH socket in parallel with SW3, for a button in the case wall
comps["J7"] = {"value": "BUTTON B2B-XH-A",
               "footprint": "Connector_JST:JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical",
               "symbol": "Connector_Generic:Conn_01x02"}
nets[net_of("SW3.1")].add("J7.1")
nets["GND"].add("J7.2")
# J2 / J4 / J5 sit rotated 180 deg (latch side out), so pin numbers run the other way: same pad, same signal
for k in nets:
    nets[k] = {(n.split(".")[0] + "." + str(7 - int(n.split(".")[1]))) if n.split(".")[0] in ("J2", "J4", "J5") else n
               for n in nets[k]}
nets = {k: v for k, v in nets.items() if v and not k.startswith("unconnected") and not k.startswith("GNSS2")
        and not k.startswith("LED_LOCK") and not k.startswith("LED_FAULT") and not k.startswith("LED_PWR")}
sheets = {
    "power": "J1 F1 FB1 C2 R1 R2 U5 R3 R4 U2 C3 C4 U3 C6 C7 R5 TP1 TP2 TP3 TP4 TP5 H1 H2 H3 H4",
    "mcu": "U1 C9 C10 R7 C11 R8 R9 SW1 SW2 SW3 R10 C12 D2 C23 J2 J4 J5 TP23 TP24 TP25 BZ1 Q1 R20 R21 R22 J7",
    "gnss": "U8 J6 L1 C20 R18 C21 C22 D5 R19 C24 C25 Q2 U10 R24 R25 R26 R27 JP1 C28 TP7 TP8 TP9 TP10 TP11 TP12 TP13",
    "sensors": "U6 C15 C16 R13 R14 U7 C17 C18 C19 J3 TP18 TP19 TP20 TP21 TP22 U9 C26 C27 R23",
}
assigned = set(" ".join(sheets.values()).split())
assert assigned == set(comps), (assigned ^ set(comps))
json.dump({"comps": comps, "nets": {k: sorted(v) for k, v in sorted(nets.items())},
           "sheets": {k: v.split() for k, v in sheets.items()}},
          open(os.path.join(HERE, "reference.json"), "w"), indent=1)
print(len(comps), "parts,", len(nets), "nets")
