"""Worked example of schgen: the magnetometer with its capacitors.
Run:  python3 gen/example_sheet.py   -> gen/out/example.kicad_sch + example.png"""
import os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schgen import Sheet, HERE

s = Sheet("sensors", title="Example", paper="A4")
s.box(60, 50, 200, 130, "Magnetometer")
s.place("GPS-Clicker:MMC5983MA", "U7", "MMC5983MA", "Package_LGA:LGA-16_3x3mm_P0.5mm", 130, 90,
        ref_at=(-10.16, -12.7), val_at=(-10.16, 15.24))

# supply: both supply pins joined, fed from the rail symbol, decoupled by C17 / C18
vx, vy = s.pin("U7", "VDD")
ix, iy = s.pin("U7", "VDDIO")
s.wire((vx, vy), (vx - 5.08, vy), (vx - 5.08, iy), (ix, iy))        # join VDD and VDDIO
s.wire((vx - 5.08, vy), (vx - 5.08, vy - 7.62))
s.power("+3.3VA", vx - 5.08, vy - 7.62)
s.place("Device:C", "C17", "1uF", "Capacitor_SMD:C_0603_1608Metric", 85, 85)
s.place("Device:C", "C18", "100nF", "Capacitor_SMD:C_0603_1608Metric", 97.79, 85)
top = s.pin("C17", "1")[1]
bot = s.pin("C17", "2")[1]
s.wire(s.pin("C17", "1"), (85.09, top - 2.54), (vx - 5.08, top - 2.54))   # shared supply rail
s.wire(s.pin("C18", "1"), (s.pin("C18", "1")[0], top - 2.54))
s.wire(s.pin("C17", "2"), (85.09, bot + 2.54), (s.pin("C18", "2")[0], bot + 2.54), s.pin("C18", "2"))
s.power("GND", 85.09, bot + 2.54)

# SET/RESET capacitor straight on the CAP pin
cx, cy = s.pin("U7", "CAP")
s.place("Device:C", "C19", "10uF", "Capacitor_SMD:C_0603_1608Metric", cx - 12.7, cy + 6.35)
s.wire((cx, cy), (cx - 12.7, cy), s.pin("C19", "1"))
s.power("GND", *s.pin("C19", "2"))

# grounds
g1 = s.pin("U7", "9"); g2 = s.pin("U7", "11")
s.wire(g1, (g1[0] - 2.54, g1[1]), (g2[0] - 2.54, g2[1]), g2)
s.wire((g2[0] - 2.54, g2[1]), (g2[0] - 2.54, g2[1] + 5.08))
s.power("GND", g2[0] - 2.54, g2[1] + 5.08)

# bus and interrupt leave the sheet on global labels
for pin, net in (("SCL/SCK", "I2C_SCL"), ("SDA/SDI", "I2C_SDA"), ("INT", "MAG_INT")):
    x, y = s.pin("U7", pin)
    s.wire((x, y), (x + 7.62, y))
    s.glabel(net, x + 7.62, y, angle=0)
x, y = s.pin("U7", "SPI_CS")                       # strap for I2C mode
s.wire((x, y), (x + 5.08, y), (x + 5.08, y - 15.24))
s.power("+3.3VA", x + 5.08, y - 15.24)
s.nc("U7", "SPI_SDO")
s.text("I2C address 0x30. SPI_CS tied high selects I2C.", 62, 126)

out = os.path.join(HERE, "out"); os.makedirs(out, exist_ok=True)
path = s.save(os.path.join(out, "example.kicad_sch"))
cli = "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
subprocess.run([cli, "sch", "export", "svg", "-o", out, path], capture_output=True)
subprocess.run(["rsvg-convert", "-w", "3000", "-b", "white", "-o", os.path.join(out, "example.png"),
                os.path.join(out, "example.svg")])
r = subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadxml", "-o",
                    os.path.join(out, "example.xml"), path], capture_output=True, text=True)
print(r.stdout, r.stderr)
