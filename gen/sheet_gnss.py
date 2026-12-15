"""GNSS sheet: u-blox ZED-F9P RTK receiver, host interface and RF front end to the SMA.
Run:  python3 gen/sheet_gnss.py   -> gnss.kicad_sch   (then: python3 gen/check.py gnss)"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schgen import Sheet, HERE, _q, _fmt

REF = json.load(open(os.path.join(HERE, "reference.json")))["comps"]

s = Sheet("gnss", title="GNSS receiver (RTK) and antenna front end", paper="A3")


def part(ref, x, y, angle=0, **kw):
    c = REF[ref]
    s.place(c["symbol"], ref, c["value"], c["footprint"], x, y, angle=angle,
            dnp="DNP" in c["value"], **kw)
    # schgen writes field angle 0, which KiCad draws rotated together with the symbol.
    # Give the fields of sideways parts angle 90 so they still read horizontally.
    if angle in (90, 270):
        s.items[-1] = s.items[-1].replace(" 0) (effects", " 90) (effects")


def netname(name, x, y):
    """Local net label on a wire. Emitted raw so schgen does not treat the anchor as a
    connection point (that would draw a junction dot under every label)."""
    s.raw('(label %s (at %s %s 0) (effects (font (size 1.27 1.27)) (justify left bottom)) (uuid %s))'
          % (_q(name), _fmt(x), _fmt(y), _q(s._uuid())))


def testpoint(ref, x, y, show_value=False, **kw):
    kw.setdefault("ref_at", (1.9, -3.3))
    part(ref, x, y, show_value=show_value, **kw)


# ------------------------------------------------------------------ frames
s.box(38.1, 40.64, 101.6, 147.32, "MCU interface")
s.box(104.14, 40.64, 182.88, 147.32, "GNSS receiver")
s.box(185.42, 40.64, 350.52, 147.32, "Antenna bias and RF front end")

# ------------------------------------------------------------------ receiver
UX, UY = 139.7, 101.6
part("U8", UX, UY, ref_at=(-15.24, -27.94), val_at=(3.81, 30.48))
for p_ in ("USB_DM", "USB_DP", "TXD2", "RXD2", "SDA/~{SPI_CS}", "SCL/SPI_CLK", "D_SEL",
           "GEOFENCE_STAT", "TX_READY", "ANT_OFF"):
    s.nc("U8", p_)
s.power("GND", *s.pin("U8", "1"))

# supply and decoupling; V_BCKP tied to VCC, V_USB grounded (u-blox: do this when unused)
RAIL, CAPY = 55.88, 62.23
vcc = s.pin("U8", "34")
s.wire(vcc, (vcc[0], RAIL), (vcc[0], RAIL - 2.54))
s.power("+3.3VA", vcc[0], RAIL - 2.54)
s.wire((vcc[0], RAIL), (111.76, RAIL))
bk = s.pin("U8", "V_BCKP")
s.wire(bk, (bk[0], 71.12), (vcc[0], 71.12))
vusb = s.pin("U8", "V_USB")
s.wire(vusb, (vusb[0], 60.96), (149.86, 60.96))
s.power("GND", 149.86, 60.96)
part("C22", 111.76, CAPY)
part("C21", 121.92, CAPY)
for c in ("C22", "C21"):
    p1, p2 = s.pin(c, "1"), s.pin(c, "2")
    s.wire(p1, (p1[0], RAIL))
    s.wire(p2, (p2[0], p2[1] + 2.54))
gy = s.pin("C22", "2")[1] + 2.54
s.wire((111.76, gy), (121.92, gy))
s.power("GND", 111.76, gy)

# ------------------------------------------------------------------ host interface
LBL, TPX = 63.5, 73.66


def row(pin, y, xturn, net=None, tp=None, shape="input"):
    """Wire from a left-hand pin out to the label column on row y."""
    p = s.pin("U8", pin)
    s.wire(p, (xturn, p[1]), (xturn, y), (LBL if net else TPX, y))
    if net:
        s.glabel(net, LBL, y, angle=180, shape=shape)
    if tp:
        testpoint(tp, TPX, y)


row("TXD/SPI_MISO", 76.2, 116.84, "GNSS_TX", "TP8", "output")
row("RXD/SPI_MOSI", 83.82, 111.76, "GNSS_RX", "TP9", "input")
row("EXTINT", 119.38, 106.68, "GNSS_EXTINT", "TP13", "input")
row("~{SAFEBOOT}", 127.0, 111.76)
testpoint("TP12", TPX, 127.0)
netname("GNSS_SAFEBOOT", 83.82, 127.0)
row("~{RESET}", 134.62, 116.84, "GNSS_RST", "TP11", "input")

# time pulse leaves the module on its right-hand side
tp = s.pin("U8", "TIMEPULSE")
s.wire(tp, (167.64, tp[1]))
s.glabel("GNSS_PPS", 167.64, tp[1], angle=0, shape="output")
testpoint("TP10", 165.1, tp[1])

# RTK status pin: test pad only (the MCU reads fix status from the receiver's messages)
rk = s.pin("U8", "RTK_STAT")
s.wire(rk, (165.1, rk[1]), (165.1, rk[1] + 10.16))
part("TP7", 165.1, rk[1] + 10.16, angle=180, ref_at=(2.54, 1.27, "right"), val_at=(2.54, 3.18, "right"))

# ------------------------------------------------------------------ RF chain (left to right)
rf = s.pin("U8", "RF_IN")
RFY = rf[1]
X_C25, X_R19, X_C24, X_L1, X_D5, X_J6 = 193.04, 205.74, 218.44, 269.24, 281.94, 309.88
SHY = RFY + 6.35                       # centre of the shunt parts

part("J6", X_J6, RFY, ref_at=(0, -6.6, "center"), val_at=(0, -4.45, "center"))
part("R19", X_R19, RFY, angle=270, ref_at=(0, -4.7, "center"), val_at=(0, -2.67, "center"))
s.wire(rf, s.pin("R19", "2"))
s.wire(s.pin("R19", "1"), s.pin("J6", "1"))
s.power("GND", *s.pin("J6", "2"))
part("C25", X_C25, SHY, ref_at=(4.45, -1.27), val_at=(4.45, 1.27))
part("C24", X_C24, SHY, ref_at=(4.45, -1.27), val_at=(4.45, 1.27))
part("D5", X_D5, SHY, angle=270, ref_at=(4.5, -1.27, "center"), val_at=(8.9, 1.27, "center"))
for r, top, bot in (("C25", "1", "2"), ("C24", "1", "2"), ("D5", "1", "2")):
    p = s.pin(r, top)
    s.wire(p, (p[0], RFY))
    s.power("GND", *s.pin(r, bot))
netname("GNSS_RF", 170.18, RFY)
netname("GNSS_RF_ANT", 289.56, RFY)

# antenna feed with the u-blox antenna supervisor (integration manual fig. 46;
# part values as on the SparkFun MicroMod ZED-F9P board)
BY, BR = 68.58, 55.88                  # VCC_RF leaves the receiver on BY and runs along BR
vrf = s.pin("U8", "VCC_RF")
part("Q2", 203.2, BR - 2.54, angle=270, ref_at=(0, 8.6, "center"), val_at=(0, 10.5, "center"))
qg, qs, qd = s.pin("Q2", "1"), s.pin("Q2", "2"), s.pin("Q2", "3")
assert qs[0] < qd[0] and qs[1] == qd[1] == BR
s.wire(vrf, (vrf[0], BY), (187.96, BY), (187.96, BR), qs)
s.wire(qg, (208.28, qg[1]))
# antenna power jumper: shunt 1-2 = always on, 2-3 = switched by the ESP32 (ANT_OFF high = off)
JX, JY = 314.96, 66.04
part("JP1", JX, JY, ref_at=(0, -5.08, "center"), val_at=(0, -3.05, "center"))
j1, j2, j3 = s.pin("JP1", "1"), s.pin("JP1", "2"), s.pin("JP1", "3")
part("R27", JX - 12.7, JY + 3.81, ref_at=(-2.54, -1.27, "right"), val_at=(-2.54, 1.27, "right"))
part("R24", JX + 10.16, JY - 3.81)
s.wire(j1, s.pin("R27", "1"))
s.power("GND", *s.pin("R27", "2"))
s.wire(j3, s.pin("R24", "2"))
r24t = s.pin("R24", "1")
s.wire(r24t, (r24t[0], r24t[1] - 2.54), (r24t[0] - 15.24, r24t[1] - 2.54))
netname("GNSS_VCC_RF", r24t[0] - 15.24, r24t[1] - 2.54)
s.wire(j2, (j2[0], j2[1] + 5.08))
s.glabel("ANT_GATE", j2[0], j2[1] + 5.08, angle=270, shape="output")
s.wire(s.pin("R24", "2"), (r24t[0] + 2.54, j3[1]))
s.glabel("ANT_OFF", r24t[0] + 2.54, j3[1], angle=0, shape="input")
s.glabel("ANT_GATE", 208.28, qg[1], angle=0, shape="input")
part("R18", 226.06, BR, angle=90, ref_at=(0, -4.7, "center"), val_at=(0, -2.67, "center"))
s.wire(qd, s.pin("R18", "1"))
part("L1", X_L1, 76.2, angle=180, ref_at=(2.54, -1.27, "right"), val_at=(2.54, 1.27, "right"))
s.wire(s.pin("R18", "2"), (X_L1, BR), s.pin("L1", "2"))
s.wire(s.pin("L1", "1"), (X_L1, RFY))
part("C20", 276.86, BR + 6.35)
s.wire((X_L1, BR), (276.86, BR), (284.48, BR))
s.wire(s.pin("C20", "1"), (276.86, BR))
s.power("GND", *s.pin("C20", "2"))
s.glabel("ANT_SHORT", 284.48, BR, angle=0, shape="output")
netname("GNSS_VCC_RF", 149.86, BY)

# open-antenna comparator: its + input sits 1 % below the feed, its - input after R18
part("U10", 238.76, 78.74, ref_at=(1.27, -5.08), val_at=(1.27, 6.35))
up, um, uo = s.pin("U10", "+"), s.pin("U10", "-"), s.pin("U10", "1")
vp, vn = s.pin("U10", "V+"), s.pin("U10", "V-")
DX_ = 213.36
part("R25", DX_, 63.5)
part("R26", DX_, up[1] + 5.08, ref_at=(-2.54, -1.27, "right"), val_at=(-2.54, 1.27, "right"))
s.wire((DX_, BR), s.pin("R25", "1"))
s.wire(s.pin("R25", "2"), s.pin("R26", "1"))
s.wire((DX_, up[1]), up)
s.power("GND", *s.pin("R26", "2"))
s.glabel("ANT_SHORT", um[0], um[1], angle=180, shape="input")
s.wire(uo, (uo[0] + 2.54, uo[1]))
s.glabel("ANT_DET", uo[0] + 2.54, uo[1], angle=0, shape="output")
s.wire(vp, (vp[0], 63.5), (254, 63.5))
s.power("+3.3VA", vp[0], 63.5)
part("C28", 254, 67.31)
s.power("GND", *s.pin("C28", "2"))
s.power("GND", *vn)
# supervisor pins at the receiver
for pin_, net_, shape_ in (("ANT_DETECT", "ANT_DET", "input"),
                          ("~{ANT_SHORT}", "ANT_SHORT", "input")):
    px_, py_ = s.pin("U8", pin_)
    s.wire((px_, py_), (px_ + 5.08, py_))
    s.glabel(net_, px_ + 5.08, py_, angle=0, shape=shape_)

# ------------------------------------------------------------------ notes
NX = 187.96
for i_, line in enumerate([
        "RF line: 50 ohm, as short as possible, no stubs.",
        "R19 / C24 / C25: matching pads.",
        "JP1 shunt: 1-2 antenna always on, 2-3 switched by the MCU (ANT_OFF high = off).",
        "Antenna: active L1/L2 with a 3 V feed (not on the BOM)."]):
    s.text(line, NX, 124.46 + 5.08 * i_)
s.box(38.1, 149.86, 350.52, 173.99, "Notes")
for i_, line in enumerate([
        "TP8 / TP9 / TP11 / TP12: direct access to the receiver for firmware updates (hold the ESP32 in reset)."]):
    s.text(line, 40.64, 160.02 + 5.08 * i_)

if __name__ == "__main__":
    print("wrote", s.save())
