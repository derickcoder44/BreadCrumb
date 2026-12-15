"""Sensors sheet: LSM6DSV16X IMU, MMC5983MA magnetometer, BMP581 barometer, I2C pull-ups, Qwiic connector.
Run:  python3 gen/sheet_sensors.py   -> sensors.kicad_sch
Then: python3 gen/check.py sensors
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schgen import Sheet

C0603 = "Capacitor_SMD:C_0603_1608Metric"
R0603 = "Resistor_SMD:R_0603_1608Metric"
TPAD = "GPS-Clicker:TestPoint_Keystone_5004_Miniature"

s = Sheet("sensors", title="Sensors: IMU, magnetometer, barometer, I2C bus", paper="A4")

# The two I2C bus wires run left-to-right across the top of the sheet.
SDA_Y = 55.88
SCL_Y = 58.42
BUS_X0 = 40.64                 # global labels (to the MCU sheet)


def testpoint(ref, net, x, y, up=True):
    """Test point one grid step off the wire at (x, y); above it (up) or hanging below."""
    if up:
        s.place("Connector:TestPoint", ref, net, TPAD, x, y - 2.54,
                ref_at=(2.54, -4.445), val_at=(2.54, -2.54))
        s.wire((x, y - 2.54), (x, y))
    else:
        s.place("Connector:TestPoint", ref, net, TPAD, x, y + 2.54, angle=180,
                ref_at=(2.54, 2.54, "right"), val_at=(2.54, 4.445, "right"))   # 180 deg flips justify
        s.wire((x, y + 2.54), (x, y))


# ======================================================================= I2C bus
s.box(20.32, 20.32, 287.02, 73.66, "I2C bus: pull-ups, test points, Qwiic expansion")

s.place("Connector_Generic_MountingPin:Conn_01x04_MountingPin", "J3", "Qwiic SM04B-SRSS-TB",
        "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal", 248.92, 53.34,
        ref_at=(-1.27, -8.89), val_at=(-1.27, -6.35))
j_gnd, j_3v3 = s.pin("J3", "1"), s.pin("J3", "2")
j_sda, j_scl = s.pin("J3", "3"), s.pin("J3", "4")
j_mp = s.pin("J3", "MP")
assert j_sda[1] == SDA_Y and j_scl[1] == SCL_Y

# bus wires: global labels on the left, straight into J3 on the right
s.glabel("I2C_SDA", BUS_X0, SDA_Y, angle=180)
s.glabel("I2C_SCL", BUS_X0, SCL_Y, angle=180)   # default shape: bidirectional
s.wire((BUS_X0, SDA_Y), j_sda)
s.wire((BUS_X0, SCL_Y), j_scl)

# pull-ups
s.place("Device:R", "R13", "4.7k", R0603, 55.88, 43.18, ref_at=(-2.54, -1.27, "right"),
        val_at=(-2.54, 1.27, "right"))
s.place("Device:R", "R14", "4.7k", R0603, 66.04, 43.18)
r13t, r13b = s.pin("R13", "1"), s.pin("R13", "2")
r14t, r14b = s.pin("R14", "1"), s.pin("R14", "2")
s.wire(r13t, (r13t[0], 36.83), (r14t[0], 36.83), r14t)
s.power("+3.3VA", 60.96, 36.83)
s.wire(r13b, (r13b[0], SDA_Y))
s.wire(r14b, (r14b[0], SCL_Y))            # crosses SDA without connecting

testpoint("TP18", "I2C_SDA", 81.28, SDA_Y, up=True)
testpoint("TP19", "I2C_SCL", 81.28, SCL_Y, up=False)

# Qwiic power: drawn like the other headers - equal stubs ending in sideways power symbols
s.wire(j_gnd, (j_gnd[0] - 5.08, j_gnd[1]))
s.power("GND", j_gnd[0] - 5.08, j_gnd[1], angle=270)
s.wire(j_3v3, (j_3v3[0] - 10.16, j_3v3[1]))
s.power("+3V3", j_3v3[0] - 10.16, j_3v3[1], angle=90)
s.wire(j_mp, (j_mp[0], 66.04))
s.power("GND", j_mp[0], 66.04)


# ======================================================================= IMU
s.box(20.32, 76.2, 142.24, 154.94, "IMU - LSM6DSV16X (6-axis)")
s.place("GPS-Clicker:LSM6DSV16X", "U6", "LSM6DSV16XTR",
        "Package_LGA:LGA-14_3x2.5mm_P0.5mm_LayoutBorder3x4y", 78.74, 116.84,
        ref_at=(-10.16, -15.24), val_at=(-10.16, 15.24))

VA_X, GND_X, RAIL_Y = 60.96, 55.88, 99.06
vdd, vddio, cs = s.pin("U6", "VDD"), s.pin("U6", "VDDIO"), s.pin("U6", "CS")
s.wire(vdd, (VA_X, vdd[1]))
s.wire(vddio, (VA_X, vddio[1]))
s.wire(cs, (VA_X, cs[1]), (VA_X, RAIL_Y - 2.54))       # CS high = I2C mode
s.power("+3.3VA", VA_X, RAIL_Y - 2.54)

s.place("Device:C", "C15", "100nF", C0603, 35.56, 106.68)
s.place("Device:C", "C16", "100nF", C0603, 48.26, 106.68)
sa0 = s.pin("U6", "SDO/SA0")
gnd_y = sa0[1]
for c in ("C15", "C16"):
    t, b = s.pin(c, "1"), s.pin(c, "2")
    s.wire(t, (t[0], RAIL_Y))
    s.wire(b, (b[0], gnd_y))
s.wire((35.56, RAIL_Y), (VA_X, RAIL_Y))
s.wire((35.56, gnd_y), (GND_X, gnd_y))

# straps and grounds: SA0, SDx, SCx, GND, GND to one ground wire
g_last = s.pin("U6", "7")
for p in ("1", "2", "3", "6", "7"):
    x, y = s.pin("U6", p)
    s.wire((x, y), (GND_X, y))
s.wire((GND_X, gnd_y), (GND_X, g_last[1] + 5.08))
s.power("GND", GND_X, g_last[1] + 5.08)

# I2C taps
x, y = s.pin("U6", "SCL")
s.wire((x, y), (99.06, y), (99.06, SCL_Y))
x, y = s.pin("U6", "SDA")
s.wire((x, y), (104.14, y), (104.14, SDA_Y))

# interrupts
x, y = s.pin("U6", "INT1")
s.wire((x, y), (124.46, y))
s.glabel("IMU_INT1", 124.46, y, angle=0, shape="output")
testpoint("TP20", "IMU_INT1", 109.22, y, up=True)
x, y = s.pin("U6", "INT2")
# INT2 doubles as the sync input, driven by the MCU: R23 limits the current if both drive
s.place("Device:R", "R23", "1k", R0603, 116.84, y, angle=90,
        ref_at=(0, 2.54, "center"), val_at=(0, 4.45, "center"))
s.items[-1] = re.sub(r'(\(property "(?:Reference|Value)" "[^"]*" \(at \S+ \S+) 0\)', r'\1 90)', s.items[-1])
assert s.pin("R23", "1")[0] < s.pin("R23", "2")[0]
s.wire((x, y), s.pin("R23", "1"))
s.wire(s.pin("R23", "2"), (124.46, y))
s.glabel("IMU_SYNC", 124.46, y, angle=0, shape="bidirectional")
s.place("Connector:TestPoint", "TP21", "IMU_INT2", TPAD, 109.22, y + 2.54, angle=180,     # sensor side of R23
        ref_at=(-2.54, 2.54, "left"), val_at=(-2.54, 4.445, "left"))                  # 180 deg flips justify: text runs left
s.wire((109.22, y + 2.54), (109.22, y))

s.nc("U6", "OCS_Aux")
s.nc("U6", "SDO_Aux")

s.text("I2C address 0x6A", 22.86, 145)

# ======================================================================= Magnetometer
s.box(144.78, 76.2, 287.02, 154.94, "Magnetometer - MMC5983MA (3-axis)")
s.place("GPS-Clicker:MMC5983MA", "U7", "MMC5983MA", "Package_LGA:LGA-16_3x3mm_P0.5mm",
        208.28, 114.3, ref_at=(-10.16, -12.7), val_at=(-10.16, 16.51))

MVA_X = 190.5
vdd, vddio = s.pin("U7", "VDD"), s.pin("U7", "VDDIO")
s.wire(vddio, (MVA_X, vddio[1]), (MVA_X, RAIL_Y - 2.54))
s.wire(vdd, (MVA_X, vdd[1]))
s.power("+3.3VA", MVA_X, RAIL_Y - 2.54)

s.place("Device:C", "C17", "1uF", C0603, 157.48, 106.68)
s.place("Device:C", "C18", "100nF", C0603, 170.18, 106.68)
MG_Y = 116.84
for c in ("C17", "C18"):
    t, b = s.pin(c, "1"), s.pin(c, "2")
    s.wire(t, (t[0], RAIL_Y))
    s.wire(b, (b[0], MG_Y))
s.wire((157.48, RAIL_Y), (MVA_X, RAIL_Y))
s.wire((157.48, MG_Y), (170.18, MG_Y))
s.power("GND", 157.48, MG_Y)

# SET/RESET capacitor directly on the CAP pin; shares the ground of the GND pins
cap = s.pin("U7", "CAP")
s.place("Device:C", "C19", "10uF 25V", "Capacitor_SMD:C_0805_2012Metric", 182.88, 120.65,
        ref_at=(-2.54, -1.27, "right"), val_at=(-2.54, 1.27, "right"))
c19t, c19b = s.pin("C19", "1"), s.pin("C19", "2")
s.wire(cap, (c19t[0], cap[1]), c19t)
g9, g11 = s.pin("U7", "9"), s.pin("U7", "11")
MGND_Y = 127.0
s.wire(g9, (MVA_X, g9[1]), (MVA_X, MGND_Y))
s.wire(g11, (MVA_X, g11[1]))
s.wire(c19b, (c19b[0], MGND_Y), (MVA_X, MGND_Y))
s.power("GND", MVA_X, MGND_Y)

# I2C taps
x, y = s.pin("U7", "SCL/SCK")
s.wire((x, y), (228.6, y), (228.6, SCL_Y))
x, y = s.pin("U7", "SDA/SDI")
s.wire((x, y), (233.68, y), (233.68, SDA_Y))

# SPI_CS high = I2C mode
x, y = s.pin("U7", "SPI_CS")
s.wire((x, y), (243.84, y), (243.84, y - 7.62))
s.power("+3.3VA", 243.84, y - 7.62)
s.nc("U7", "SPI_SDO")

x, y = s.pin("U7", "INT")
s.wire((x, y), (251.46, y))
s.glabel("MAG_INT", 251.46, y, angle=0, shape="output")
testpoint("TP22", "MAG_INT", 241.3, y, up=False)

s.text("I2C address 0x30", 147.32, 140)
s.text("Place C19 right at the CAP pin. Keep U7 away from steel, magnets and high-current traces.", 147.32, 145)

# ======================================================================= Barometer
s.box(20.32, 157.48, 142.24, 198.12, "Barometer - BMP581")
s.box(144.78, 157.48, 287.02, 198.12, "Notes")
s.place("GPS-Clicker:BMP581", "U9", "BMP581", "GPS-Clicker:Bosch_LGA-10_2x2mm_P0.5mm_BMP581",
        78.74, 177.8, ref_at=(-10.16, -10.16), val_at=(-10.16, 15.24))
B_RAIL = 167.64
vdd, vddio, csb = s.pin("U9", "VDD"), s.pin("U9", "VDDIO"), s.pin("U9", "CSB")
s.wire(vdd, (VA_X, vdd[1]))
s.wire(vddio, (VA_X, vddio[1]))
s.wire(csb, (VA_X, csb[1]), (VA_X, B_RAIL - 2.54))       # CSB high = I2C mode
s.power("+3.3VA", VA_X, B_RAIL - 2.54)
s.place("Device:C", "C26", "100nF", C0603, 35.56, 175.26)
s.place("Device:C", "C27", "100nF", C0603, 48.26, 175.26)
b_gnd_y = s.pin("U9", "SDO")[1]
for c in ("C26", "C27"):
    t, b = s.pin(c, "1"), s.pin(c, "2")
    s.wire(t, (t[0], B_RAIL))
    s.wire(b, (b[0], b_gnd_y))
s.wire((35.56, B_RAIL), (VA_X, B_RAIL))
s.wire((35.56, b_gnd_y), (GND_X, b_gnd_y))
b_last = s.pin("U9", "9")
for p in ("5", "3", "8", "9"):                           # SDO low = address 0x46; three VSS pins
    x, y = s.pin("U9", p)
    s.wire((x, y), (GND_X, y))
s.wire((GND_X, b_gnd_y), (GND_X, b_last[1] + 3.81))
s.power("GND", GND_X, b_last[1] + 3.81)
for pin_, net, shape in (("SCK", "I2C_SCL", "bidirectional"), ("SDI", "I2C_SDA", "bidirectional"), ("INT", "BARO_INT", "output")):
    x, y = s.pin("U9", pin_)
    s.wire((x, y), (99.06, y))
    s.glabel(net, 99.06, y, angle=0, shape=shape)
for i_, line in enumerate(["U9 I2C address 0x46.",
                           "Layout: no traces or vias under U6 or U9; keep U9 away from heat."]):
    s.text(line, 147.32, 167.64 + 5.08 * i_)

if __name__ == "__main__":
    print("wrote", s.save())
