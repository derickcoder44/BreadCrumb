"""Power sheet: USB-C input, protection, and the two 3.3 V regulators.
Run:  python3 gen/sheet_power.py   -> power.kicad_sch   then  python3 gen/check.py power"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schgen import Sheet, HERE

REF = json.load(open(os.path.join(HERE, "reference.json")))["comps"]
s = Sheet("power", title="USB-C input and power", paper="A4")


def put(ref, x, y, angle=0, **kw):
    c = REF[ref]
    s.place(c["symbol"], ref, c["value"], c["footprint"], x, y, angle=angle,
            dnp="DNP" in c["value"], **kw)
    if angle in (90, 270):
        # schgen writes field angle 0, which KiCad draws turned with the symbol;
        # give Reference and Value angle 90 so they read horizontally.
        it = s.items[-1]
        for name in ("Reference", "Value"):
            a = it.index('(property "%s"' % name)
            b = it.index(" 0) (effects", a)
            it = it[:b] + " 90) (effects" + it[b + len(" 0) (effects"):]
        s.items[-1] = it


def wlabel(name, x, y):
    """Local label sitting on a wire, without a junction dot under it."""
    s.label(name, x, y)
    s.conn_points.pop()


def cap(ref, x, rail_y, gnd_y, **kw):
    """Vertical decoupling capacitor hanging from a rail wire down to a ground wire."""
    put(ref, x, rail_y + 6.35, **kw)
    s.wire((x, rail_y), s.pin(ref, "1"))
    s.wire(s.pin(ref, "2"), (x, gnd_y))


def tp(ref, x, y):
    """Test point standing on a wire at (x, y)."""
    put(ref, x, y - 2.54, ref_at=(2.54, -3.81), val_at=(2.54, -1.27))
    s.wire((x, y - 2.54), (x, y))


ABOVE = dict(ref_at=(0, -3.81, "center"), val_at=(0, 3.81, "center"))

# =========================================================== USB-C input
s.box(15.24, 26.67, 160.02, 139.7, "USB-C input, fuse, filter and ESD protection")
put("J1", 35.56, 60.96, ref_at=(-10.16, -21.59), val_at=(-10.16, -19.05))

# ground and shield
gx, gy = s.pin("J1", "A1")
sx, sy = s.pin("J1", "S1")
s.wire((sx, sy), (sx, gy + 2.54), (gx + 10.16, gy + 2.54))
s.wire((gx, gy), (gx, gy + 2.54))
s.power("GND", gx, gy + 2.54)
s.power("PWR_FLAG", gx + 10.16, gy + 2.54)

# VBUS -> fuse -> ferrite bead -> +5V
vx, vy = s.pin("J1", "A4")                      # 50.8, 45.72
put("F1", 95.25, vy, angle=90, **ABOVE)
put("FB1", 118.11, vy, angle=90, ref_at=(0, -3.81, "center"), val_at=(-2.54, 3.81, "center"))
s.wire((vx, vy), s.pin("F1", "1"))
s.power("PWR_FLAG", 58.42, vy)
s.power("VBUS", 71.12, vy)
tp("TP1", 81.28, vy)
s.wire(s.pin("F1", "2"), s.pin("FB1", "1"))
wlabel("VBUS_FUSED", 100.33, vy)
s.wire(s.pin("FB1", "2"), (149.86, vy))
s.power("PWR_FLAG", 129.54, vy)
s.power("+5V", 139.7, vy)
tp("TP2", 149.86, vy)
cap("C2", 144.78, vy, vy + 12.7)
s.power("GND", 144.78, vy + 12.7)

# CC pull-downs
c1 = s.pin("J1", "A5")
c2 = s.pin("J1", "B5")
put("R2", 68.58, 59.69)
put("R1", 81.28, 59.69)
s.wire(c1, (81.28, c1[1]), s.pin("R1", "1"))
s.wire(c2, (68.58, c2[1]), s.pin("R2", "1"))
wlabel("CC1", 53.34, c1[1])
wlabel("CC2", 53.34, c2[1])
s.power("GND", *s.pin("R1", "2"))
s.power("GND", *s.pin("R2", "2"))

s.nc("J1", "A8")
s.nc("J1", "B8")

# data pair: join the two connector pins of each line, drop below the CC parts
Y_DN, Y_DP = 91.44, 96.52
for p in ("A7", "B7"):
    x, y = s.pin("J1", p)
    s.wire((x, y), (58.42, y))
s.wire((58.42, s.pin("J1", "A7")[1]), (58.42, Y_DN))
for p in ("A6", "B6"):
    x, y = s.pin("J1", p)
    s.wire((x, y), (55.88, y))
s.wire((55.88, s.pin("J1", "A6")[1]), (55.88, Y_DP))
wlabel("USB_CONN_DN", 60.96, Y_DN)
wlabel("USB_CONN_DP", 60.96, Y_DP)

# ESD array hangs under the pair, two channels per line
UX, UY = 99.06, 119.38
put("U5", UX, UY, ref_at=(3.81, -11.43), val_at=(3.81, 11.43))
p1, p3, p4, p6 = (s.pin("U5", n) for n in ("1", "3", "4", "6"))
s.wire((UX - 17.78, Y_DN), (UX - 17.78, p1[1]), p1)        # D- -> IO1
s.wire((UX - 20.32, Y_DP), (UX - 20.32, p3[1]), p3)        # D+ -> IO2
s.wire((UX + 17.78, Y_DP), (UX + 17.78, p4[1]), p4)        # D+ -> IO3
s.wire((UX + 20.32, Y_DN), (UX + 20.32, p6[1]), p6)        # D- -> IO4
vp = s.pin("U5", "5")
s.wire(vp, (vp[0], vp[1] - 2.54))
s.power("VBUS", vp[0], vp[1] - 2.54)
s.power("GND", *s.pin("U5", "2"))

# series resistors, then off to the MCU
put("R4", 130.81, Y_DN, angle=90, ref_at=(0, -4.45, "center"), val_at=(0, -2.54, "center"))
put("R3", 130.81, Y_DP, angle=90, ref_at=(0, 2.54, "center"), val_at=(0, 4.45, "center"))
s.wire((58.42, Y_DN), s.pin("R4", "1"))
s.wire((55.88, Y_DP), s.pin("R3", "1"))
for r, net, y in (("R4", "USB_DN", Y_DN), ("R3", "USB_DP", Y_DP)):
    x = s.pin(r, "2")[0]
    s.wire((x, y), (x + 5.08, y))
    s.glabel(net, x + 5.08, y, angle=0)

# =========================================================== regulators
s.box(162.56, 26.67, 281.94, 139.7, "3.3 V regulators")
RX = 274.32                                     # column of the R5 link

# U2: main rail
put("U2", 218.44, 50.8, ref_at=(-5.08, -8.89), val_at=(-5.08, -6.35))
y2 = s.pin("U2", "VIN")[1]
s.wire((182.88, y2), s.pin("U2", "VIN"))
s.power("+5V", 182.88, y2)
s.wire(s.pin("U2", "VOUT"), (RX, y2))
s.power("+3V3", 259.08, y2)
tp("TP3", 264.16, y2)
g2 = y2 + 12.7
cap("C3", 193.04, y2, g2)
cap("C4", 236.22, y2, g2)
s.wire((193.04, g2), (236.22, g2))
ux, uy = s.pin("U2", "GND")
s.wire((ux, uy), (ux, g2))
s.power("GND", ux, g2)

# U3: low-noise rail
put("U3", 218.44, 101.6, ref_at=(-5.08, -8.89), val_at=(-5.08, -6.35))
y3 = s.pin("U3", "IN")[1]
s.wire((182.88, y3), s.pin("U3", "IN"))
s.power("+5V", 182.88, y3)
ex, ey = s.pin("U3", "EN")
s.wire((ex, ey), (ex - 2.54, ey), (ex - 2.54, y3))
s.wire(s.pin("U3", "OUT"), (RX, y3))
s.power("+3.3VA", 248.92, y3)
tp("TP4", 259.08, y3)
g3 = y3 + 12.7
cap("C6", 193.04, y3, g3)
cap("C7", 236.22, y3, g3)
s.wire((193.04, g3), (236.22, g3))
ux, uy = s.pin("U3", "GND")
s.wire((ux, uy), (ux, g3))
s.power("GND", ux, g3)
s.text("Low-noise rail", 167.64, 87.63)

# R5: optional link between the two rails
put("R5", RX, 73.66, ref_at=(-2.54, -1.27, "right"), val_at=(-2.54, 1.27, "right"))
s.wire((RX, y2), s.pin("R5", "1"))
s.wire(s.pin("R5", "2"), (RX, y3))

# =========================================================== ground test points
tp("TP5", 182.88, 129.54)                       # the one ground test point
s.wire((182.88, 129.54), (182.88, 132.08))
s.power("GND", 182.88, 132.08)

# =========================================================== mounting holes (M3, plated, grounded)
for i, hx in enumerate((198.12, 208.28, 218.44, 228.6), 1):
    put("H%d" % i, hx, 124.46, ref_at=(2.54, -3.81), val_at=(2.54, -1.27))
    px, py = s.pin("H%d" % i, "1")
    s.power("GND", px, py)

# =========================================================== notes
s.box(15.24, 142.24, 281.94, 162.56, "Notes")
for i, line in enumerate((
        "iPhone supplies 500 mA: keep Wi-Fi off and cap BLE TX power.",
        "Power the board from USB only: do not feed +3V3 into a connector.")):
    s.text(line, 17.78, 151.13 + 3.81 * i)

# stacked pins (J1 VBUS / GND) are one connection point: no junction dot on a plain pin-to-wire end
s.conn_points = sorted(set(s.conn_points))
s.save()
