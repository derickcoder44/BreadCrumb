"""Sheet "mcu": ESP32-S3-MINI-1, reset / boot / click buttons, status LED, headers.
Run:  python3 gen/sheet_mcu.py   -> mcu.kicad_sch   then  python3 gen/check.py mcu"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schgen import Sheet, HERE

REF = json.load(open(os.path.join(HERE, "reference.json")))["comps"]
s = Sheet("mcu", title="MCU: ESP32-S3, buttons, status LED, headers", paper="A3")


def part(ref, x, y, angle=0, **kw):
    c = REF[ref]
    s.place(c["symbol"], ref, c["value"], c["footprint"], x, y, angle=angle,
            dnp="DNP" in c["value"], **kw)
    if angle in (90, 270):
        # schgen writes field angle 0, which KiCad draws rotated with the symbol;
        # angle 90 on a 90/270 symbol reads horizontally.
        s.items[-1] = re.sub(r'(\(property "(?:Reference|Value)" "[^"]*" \(at \S+ \S+) 0\)',
                             r'\1 90)', s.items[-1])


# schgen puts a junction dot wherever a label sits on the middle of a wire; drop those.
_label_pts = set()
_orig_junctions = s._junctions
s._junctions = lambda wires: [p for p in _orig_junctions(wires) if p not in _label_pts]


def wlabel(net, x, y, angle=0):
    """Local label sitting on the middle of a wire (no junction dot)."""
    s.label(net, x, y, angle=angle)
    _label_pts.add((x, y))


G = 2.54

# =================================================================== MCU
UX, UY = 200.66, 139.7
s.box(139.7, 54.61, 254, 189.23, "ESP32-S3 module")
part("U1", UX, UY, ref_at=(-12.7, -30.48), val_at=(2.54, 31.75))

# supply and decoupling
px, py = s.pin("U1", "3V3")
RAIL, GNDW = 88.9, 101.6
s.wire((px, py), (px, RAIL))
s.wire((px, RAIL), (px, RAIL - G))
s.power("+3V3", px, RAIL - G)
part("C10", 213.36, 95.25)
part("C9", 228.6, 95.25)
s.wire((px, RAIL), (228.6, RAIL), s.pin("C9", "1"))
s.wire(s.pin("C10", "1"), (213.36, RAIL))
s.wire(s.pin("C10", "2"), (213.36, GNDW), (228.6, GNDW), s.pin("C9", "2"))
s.power("GND", 213.36, GNDW)

gx, gy = s.pin("U1", "1")
s.wire((gx, gy), (gx, gy + G))
s.power("GND", gx, gy + G)
_label_pts.add((gx, gy))      # stacked GND pins: no junction dot on the pin end

# left-hand pins: tidy column of labels
LX = 175.26      # global labels; local labels sit on a shorter stub
LL = 177.8
left_global = {"IO18": ("GNSS_EXTINT", "output"),
               "IO15": ("GNSS_RST", "output"), "IO17": ("GNSS_RX", "output"),
               "IO16": ("GNSS_TX", "input")}
for pin, (net, shape) in left_global.items():
    x, y = s.pin("U1", pin)
    s.wire((x, y), (LX, y))
    s.glabel(net, LX, y, angle=180, shape=shape)
for pin, net in (("IO10", "SYNC_IN"), ("IO11", "SYNC_OUT"), ("IO12", "IO12"), ("IO13", "IO13")):
    x, y = s.pin("U1", pin)
    s.wire((x, y), (LX, y))
    s.glabel(net, LX, y, angle=180)
for pin in ("IO1", "IO2", "IO3", "IO4", "IO5", "IO6", "IO7", "IO8", "IO9"):
    s.nc("U1", pin)

# right-hand pins
RX = 223.52
right_global = {"USB_D-": ("USB_DN", "bidirectional"), "USB_D+": ("USB_DP", "bidirectional"),
                "IO21": ("GNSS_PPS", "input"), "IO47": ("ANT_OFF", "output"),
                # sensor signals on the pins at the module corner nearest the sensors (N8: no PSRAM on IO33-37)
                "IO37": ("I2C_SDA", "bidirectional"), "IO36": ("I2C_SCL", "bidirectional"),
                "IO35": ("MAG_INT", "input"), "IO48": ("BARO_INT", "input"),
                "IO34": ("IMU_INT1", "input"), "IO33": ("IMU_SYNC", "bidirectional"),
                # N8 has no PSRAM, so IO26 (PSRAM CS on R2 variants) is free
                "IO26": ("BUZZER", "output")}
for pin, (net, shape) in right_global.items():
    x, y = s.pin("U1", pin)
    s.wire((x, y), (RX, y))
    s.glabel(net, RX, y, angle=0, shape=shape)
for pin, net in (("IO39", "MTCK"), ("IO40", "MTDO"), ("IO41", "MTDI"), ("IO42", "MTMS")):
    x, y = s.pin("U1", pin)
    s.wire((x, y), (RX, y))
    s.glabel(net, RX, y, angle=0)
for pin in ("IO45", "IO46"):
    s.nc("U1", pin)

# UART0: TXD0 through R9 (series), RXD0 direct
tx = s.pin("U1", "TXD0")
rx = s.pin("U1", "RXD0")
part("R9", 231.14, tx[1], angle=90, ref_at=(0, -4.45, "center"), val_at=(0, -2.54, "center"))
s.wire(tx, s.pin("R9", "1"))
UL = 238.76
s.wire(s.pin("R9", "2"), (UL, tx[1]))
s.glabel("UART_TX", UL, tx[1], angle=0, shape="output")
s.wire(rx, (UL, rx[1]))
s.glabel("UART_RX", UL, rx[1], angle=0, shape="input")

# =================================================================== buttons
BX1, BX2 = 33.02, 137.16
X_SW, X_C, X_R, X_TP, X_LBL = 45.72, 73.66, 93.98, 114.3, 121.92


def button(yn, title, sw, r, tp, net, cap=None, note=None):
    """Pull-up + push-button to ground (+ optional capacitor) on a node wire at y = yn."""
    s.box(BX1, yn - 19.05, BX2, yn + 24.13, title)
    part(sw, X_SW, yn + 7.62, angle=270, ref_at=(5.08, -1.27), val_at=(5.08, 1.27))
    s.wire(s.pin(sw, "1"), (X_SW, yn))
    gnd_y = yn + 15.24
    s.wire(s.pin(sw, "2"), (X_SW, gnd_y))
    s.power("GND", X_SW, gnd_y)
    if cap:
        part(cap, X_C, yn + 7.62)
        s.wire(s.pin(cap, "1"), (X_C, yn))
        s.wire(s.pin(cap, "2"), (X_C, gnd_y), (X_SW, gnd_y))
    part(r, X_R, yn - 7.62)
    s.wire(s.pin(r, "2"), (X_R, yn))
    s.wire(s.pin(r, "1"), (X_R, yn - 12.7))
    s.power("+3V3", X_R, yn - 12.7)
    part(tp, X_TP, yn - G, ref_at=(2.54, -3.18), val_at=(2.54, -1.27))
    s.wire((X_TP, yn - G), (X_TP, yn))
    if net in ("EN", "BOOT"):                 # also on the serial connector: global label standing on the wire
        s.glabel(net, X_LBL + 7.62, yn, angle=90)
        _label_pts.add((X_LBL + 7.62, yn))
    else:
        wlabel(net, X_LBL, yn)
    if note:
        s.text(note, BX1 + 30.48, yn + 22.5)


Y_RST, Y_BOOT, Y_CLK = 73.66, 119.38, 165.1
button(Y_RST, "Reset", "SW1", "R7", "TP23", "EN", cap="C11",
       note=None)
button(Y_BOOT, "Boot select", "SW2", "R8", "TP24", "BOOT",
       note="Flash over USB-C: hold BOOT, tap RESET.")
button(Y_CLK, "Click button", "SW3", "R10", "TP25", "CLICK", cap="C12",
       note="J7: case-mounted button, in parallel with SW3.")
# J7: JST-XH socket for a panel button in the case, wired across SW3
XJ, YJ = 88.9, Y_CLK + 2.54
part("J7", XJ, YJ, ref_at=(3.81, 0, "left"), val_at=(3.81, 2.54, "left"))
j1, j2 = s.pin("J7", "1"), s.pin("J7", "2")
s.wire(j1, (j1[0] - G, j1[1]), (j1[0] - G, Y_CLK))
s.wire(j2, (j2[0] - 2 * G, j2[1]), (j2[0] - 2 * G, Y_CLK + 15.24), (X_C, Y_CLK + 15.24))

en = s.pin("U1", "EN")
bt = s.pin("U1", "IO0")
ck = s.pin("U1", "IO14")
X_EN, X_CK = 147.32, 142.24
s.wire((X_SW, Y_RST), (X_EN, Y_RST), (X_EN, en[1]), en)
s.wire((X_SW, Y_BOOT), bt)
s.wire((X_SW, Y_CLK), (X_CK, Y_CLK), (X_CK, ck[1]), ck)
wlabel("CLICK", 165.1, ck[1])

# =================================================================== status LED
led = s.pin("U1", "IO38")
DX = 274.32
s.box(256.54, 114.3, 345.44, 189.23, "Status LED")
part("D2", DX, led[1], ref_at=(1.9, -6.6), val_at=(1.9, 7.0))
s.wire(led, s.pin("D2", "DIN"))
wlabel("LED_DATA", RX, led[1])
LR, LG = led[1] - 12.7, led[1] + 12.7
s.wire(s.pin("D2", "VDD"), (DX, LR))
s.wire((DX, LR), (DX, LR - G))
s.power("+3V3", DX, LR - G)
s.wire(s.pin("D2", "VSS"), (DX, LG))
s.power("GND", DX, LG)
CX = 297.18
part("C23", CX, led[1])
s.wire((DX, LR), (CX, LR), s.pin("C23", "1"))
s.wire((DX, LG), (CX, LG), s.pin("C23", "2"))
s.nc("D2", "DOUT")

# =================================================================== connectors
HW, HH, HY = 60.96, 43.18, 191.77


def header(ref, x0, title, pinmap, notes, foot=None):
    """All connectors drawn the same way: pins on the left, pin 1 at the top,
    pin 1 GND and pin 2 +3V3 as sideways power symbols, the rest as global labels."""
    s.box(x0, HY, x0 + HW, HY + HH, title)
    cx, cy = x0 + 27.94, 215.9
    part(ref, cx, cy, ref_at=(-1.27, -11.43), val_at=(-1.27, -8.89))
    p = s.pins(ref)
    for n, net in pinmap:
        x, y = p[n][:2]
        if net == "GND":
            s.wire((x, y), (x - G, y))
            s.power("GND", x - G, y, angle=270)
        elif net == "+3V3":      # longer stub so its name clears the ground symbol
            s.wire((x, y), (x - G - 5.08, y))
            s.power("+3V3", x - G - 5.08, y, angle=90)
        else:
            s.wire((x, y), (x - G, y))
            s.glabel(net, x - G, y, angle=180)
    for i, t_ in enumerate(notes):
        s.text(t_, cx + 6.35, cy - 1.9 + 3.3 * i, size=1.27)
    if foot:
        s.text(foot, x0 + 2.54, HY + HH - 2.2, size=1.27)


header("J2", 157.48, "Serial connector (JST XH)",
       (("1", "BOOT"), ("2", "EN"), ("3", "UART_RX"), ("4", "UART_TX"), ("5", "+3V3"), ("6", "GND")),
       [])
header("J5", 220.98, "Debug connector (JST XH)",
       (("1", "MTMS"), ("2", "MTDI"), ("3", "MTDO"), ("4", "MTCK"), ("5", "+3V3"), ("6", "GND")),
       [])
header("J4", 284.48, "Sync connector (JST XH)",
       (("1", "IO13"), ("2", "IO12"), ("3", "SYNC_OUT"), ("4", "SYNC_IN"), ("5", "+3V3"), ("6", "GND")),
       [],
       None)

# =================================================================== buzzer
s.box(256.54, 54.61, 345.44, 111.76, "Buzzer (piezo)")
BY, QX = 83.82, 302.26
part("Q1", QX, BY, ref_at=(5.08, -1.27), val_at=(5.08, 1.27))
qb, qc, qe = s.pin("Q1", "1"), s.pin("Q1", "3"), s.pin("Q1", "2")
part("R20", QX - 17.78, BY, angle=90, ref_at=(0, -4.45, "center"), val_at=(0, -2.54, "center"))
ra, rb = sorted((s.pin("R20", "1"), s.pin("R20", "2")))
assert s.pin("R20", "1") == ra                    # pin 1 on the MCU side
s.wire((QX - 30.48, BY), ra)
s.glabel("BUZZER", QX - 30.48, BY, angle=180, shape="input")
s.wire(rb, qb)
part("R22", QX - 10.16, BY + 6.35)                # base pull-down: silent while the MCU pin floats
s.wire(s.pin("R22", "1"), (QX - 10.16, BY))
GY = BY + 12.7
s.wire(s.pin("R22", "2"), (QX - 10.16, GY), (qe[0], GY))
s.wire(qe, (qe[0], GY))
s.power("GND", qe[0], GY)
part("R21", qc[0], BY - 13.97, ref_at=(-2.54, -1.27, "right"), val_at=(-2.54, 1.27, "right"))
r1, r2 = s.pin("R21", "1"), s.pin("R21", "2")
s.wire(qc, r2)
part("BZ1", QX + 17.78, BY - 13.97, ref_at=(6.35, -1.27), val_at=(6.35, 1.27))
b1, b2 = s.pin("BZ1", "1"), s.pin("BZ1", "2")
TOP, NODE, BXW = BY - 19.05, BY - 7.62, QX + 11.43
s.wire(r1, (qc[0], TOP))
s.wire(b1, (BXW, b1[1]), (BXW, TOP), (qc[0], TOP))
s.wire(b2, (BXW, b2[1]), (BXW, NODE), (qc[0], NODE))
s.wire((qc[0], TOP), (qc[0], TOP - G))
s.power("+3V3", qc[0], TOP - G)

# =================================================================== notes
s.box(33.02, HY, 154.94, HY + HH, "Notes")
notes = [
    "J2, J4, J5: pin 6 GND, pin 5 +3V3 (headers turned latch-out). 3.3 V logic only: 5 V will damage the MCU.",
]
for i, t_ in enumerate(notes):
    s.text(t_, 35.56, HY + 10.5 + i * 5.08)

if __name__ == "__main__":
    print(s.save())
