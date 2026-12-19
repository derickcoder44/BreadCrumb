# BreadCrumb RTK

A small handheld board that pairs a **u-blox ZED-F9P RTK GNSS receiver** with an
**ESP32-S3** and a set of motion / environment sensors. Its main job: when the user
presses **CLICK** (on the board, or a button mounted on the case), record a precise,
time-stamped position. It is powered over USB-C, typically from a phone.

> Intended-use details marked *(assumed)* are inferred from the design and should be
> confirmed / corrected by the project owner.

## Intended use

- **Point marking / survey clicks.** Pressing CLICK marks the current position. The
  ESP32 can also pulse the receiver's EXTINT input, so the F9P time-stamps the event in
  GNSS time *(assumed)*.
- **RTK accuracy.** The ZED-F9P is a dual-band (L1/L2) RTK receiver. To reach cm-level
  positions it needs RTCM corrections, expected to come from a phone (NTRIP) over USB or
  BLE through the ESP32 *(assumed)*.
- **Orientation and altitude context.** IMU (LSM6DSV16X), magnetometer (MMC5983MA) and
  barometer (BMP581) on a shared I2C bus give heading, tilt and pressure altitude for each
  click.
- **Timing and synchronisation.** The receiver's PPS goes to the ESP32. The SYNC header
  (J4) brings out SYNC_IN / SYNC_OUT plus two spare GPIOs, so the board can be
  synchronised with other instruments.
- **Phone-powered.** USB-C (sink only, 5.1 kΩ CC pull-downs) for power, data and
  flashing. When powered from an iPhone the budget is about 500 mA (see Power).

## Block overview

| Block | Parts | Notes |
|---|---|---|
| MCU | U1 ESP32-S3-MINI-1-N8 | Native USB on the USB-C port; PCB antenna at the left edge (keep-out, no copper) |
| GNSS | U8 ZED-F9P-04B | UART to the ESP32, plus PPS, EXTINT, RESET, SAFEBOOT and RTK_STAT |
| Antenna | J6 right-angle SMA | External active L1/L2 antenna, 3 V bias feed (antenna not on the BOM) |
| Antenna power | Q2, R18 (10 Ω 1 W), L1, U10 OPA344, JP1 | Bias feed with short / open detection to the F9P (ANT_DET, ANT_SHORT) |
| Sensors | U6 LSM6DSV16X (0x6A), U7 MMC5983MA (0x30), U9 BMP581 (0x46) | I2C on IO37 / IO36, 4.7 kΩ pull-ups |
| Power | F1 750 mA, FB1, U5 SRV05-4, U2 TPS7A9401, FB2 + C7, BT1 CR1220 | See Power |
| User I/O | SW1 RESET, SW2 BOOT, SW3 CLICK, J7 case button, BZ1 magnetic buzzer + Q1 / D8, D2 NeoPixel, D6 PPS lock LED + Q3 | |
| Expansion | J2 SERIAL, J5 JTAG, J4 SYNC, J3 Qwiic | |

### ESP32 pin map (main signals)

| Signal | GPIO | | Signal | GPIO |
|---|---|---|---|---|
| CLICK (SW3 / J7) | IO14 | | I2C SDA / SCL | IO37 / IO36 |
| BOOT | IO0 | | IMU INT1 / IMU SYNC | IO34 / IO33 |
| GNSS TX → ESP / ESP → GNSS RX | IO16 / IO17 | | MAG INT | IO35 |
| GNSS RESET | IO15 | | BARO INT | IO48 |
| GNSS EXTINT | IO18 | | Buzzer | IO26 |
| GNSS PPS | IO21 | | NeoPixel data | IO38 |
| Antenna off (ANT_OFF) | IO47 | | SYNC IN / OUT / IO12 / IO13 | IO10 / IO11 / IO12 / IO13 |
| JTAG MTCK / MTDO / MTDI / MTMS | IO39 / IO40 / IO41 / IO42 | | USB D− / D+ | IO19 / IO20 |
| JTAG source strap (JTAG_SEL) | IO3 | | | |

## Using the board

- **Flashing:** over USB-C. Hold **BOOT**, tap **RESET**.
- **GNSS firmware update:** TP8 / TP9 / TP11 / TP12 give direct access to the receiver
  UART and reset. Hold the ESP32 in reset while doing it.
- **Antenna power jumper (JP1, "ANT PWR"):**
  - shunt on **ON** (pins 1–2): antenna bias always on.
  - shunt on **MCU** (pins 2–3): the ESP32 switches it with ANT_OFF. High means off, and
    a pull-up holds it off until firmware drives the pin low.
- **Status LED:** one WS2812B (5 × 5 mm) on IO38.
- **Lock LED (D6, silk "LOCK"):** green, driven by the receiver's PPS output through Q3. It
  blinks once a second when the receiver has a time fix, with no firmware involved.
- **Buzzer (BZ1, FUET-5030):** 5 × 5 mm magnetic buzzer, driven by Q1 from IO26 with a
  flyback diode (D8), as in the datasheet drive circuit. It is passive: firmware must drive
  IO26 with a **4 kHz square wave** (LEDC PWM). A steady high only draws coil current
  (~110 mA) and makes no sound. Keep IO26 low when idle.
- **Coin cell (BT1, CR1220, on the back):** backup supply for the receiver (V_BCKP), so it
  keeps its almanac / ephemeris and does a hot start after power-off. The holder is the only
  through-hole part on the back; hand-solder it after reflow. Fit a CR1220 cell (not on the
  BOM). Without a cell the receiver still works, it just cold-starts every time.
  The holder's three Ø0.95 mm plastic locating pegs go into **1.15 mm** non-plated holes.
  The datasheet's layout leaves these holes out, so the size is ours: the peg plus ~0.1 mm
  per side. JLCPCB's non-plated hole tolerance is ±0.2 mm; at the small end a peg is a
  light press fit (push it in or shave it).
- **JTAG source (R34 / R35 on IO3):** R34 (fitted) pulls IO3 high, R35 (DNP) is the
  pull-down option. IO3 only selects the JTAG source if the `STRAP_JTAG_SEL` eFuse is
  burned; on a stock chip JTAG stays on the USB port and J5 needs the `DIS_USB_JTAG` eFuse.
- **Antenna control in firmware:** with JP1 on MCU, drive ANT_OFF (IO47) low to power the
  antenna. Until firmware does, the antenna is unpowered and the receiver gets no fix.
- **RTK status:** RTK_STAT goes to test loop TP7 only. Read the fix state over UART (UBX-NAV-PVT).
- **Headers (JST-XH, 2.5 mm):** serial J2, debug/JTAG J5 and sync J4 are mounted
  latch-out at the board edge. Because of that, **pin 6 = GND and pin 5 = +3V3**; pin 1
  is the far end. The silk names every pin. **All header I/O is 3.3 V only**: 5 V will
  damage the ESP32.
- **Qwiic (J3):** side-entry SH on the bottom edge next to the USB-C, on the main I2C
  bus, 3.3 V.
- **Case button (J7):** top-entry JST-XH on the right edge, wired in parallel with SW3.

## Power

- USB-C VBUS → 750 mA fuse → ferrite → **+5V**.
- One regulator feeds the whole board: **U2 TPS7A9401** (1 A, 0.46 µVrms ultra-low noise),
  set to 3.3 V by R31 / R32. R29 / R30 hold it off until the 5 V input is up. C6 (through
  R33) sets the noise filter and soft start.
- **+3V3:** ESP32, NeoPixel, buzzer, headers and the Qwiic port.
- **+3.3VA:** +3V3 through ferrite FB2 and C7. It feeds the GNSS receiver, antenna bias and all
  sensors, and has its own pocket on the inner power plane, kept away from the ESP32's
  switching noise.
- **NeoPixel at 3.3 V:** the WS2812B-B-V6 is rated from 3.3 V, so its data line needs no
  level shifter; blue / white are a little dimmer than at 5 V.
- **iPhone budget:** about 500 mA. Keep Wi-Fi off and cap BLE TX power.
- Power the board from USB only. Do not back-feed +3V3 through a connector.

## Design considerations

### RF / GNSS
- The antenna line (SMA → ESD diode D5 → matching network → F9P) is a 50 Ω grounded
  coplanar line: **0.34 mm** wide with 0.25 mm gaps over the In1 ground (0.21 mm 7628
  prepreg, εr 4.4). It is as short as possible with no stubs, with a GND via fence along
  both sides. The bias-feed bypass C20 sits right at L1's cold end.
- **C24 / C25 are DNP matching pads** (each labelled with its reference and "MATCH" underneath), and R19 is 0 Ω. They exist so the
  match can be tuned later if the antenna or cable needs it. They are DNP on purpose and
  so do not show in the 3D view.
- The ESP32's PCB antenna needs the left-edge keep-out: no copper or parts there. The
  keep-out runs 18.8 mm either side of the module's centre line, so the two left mounting
  holes can sit in the corners, about 11 mm clear of the antenna.
- Antenna current is sensed (U10) so the F9P can report a shorted or open antenna.
- **Testing the antenna line:** see [RF-TEST.md](RF-TEST.md). It covers the u-center signal
  check and a VNA return-loss test that uses the C25 footprint as the 50 Ω termination.

### Sensors
- No traces or vias under the IMU (U6) or barometer (U9). Keep the barometer away from
  heat sources.
- Keep the magnetometer (U7) away from steel, magnets and high-current traces. This also
  matters for the enclosure and for mounting hardware. The magnetic buzzer sits in the far
  top-right corner, about 33 mm from U7; calibrate the magnetometer with the buzzer off.
- MAG_INT (IO35) has no pull resistor, as in the MEMSIC reference; the magnetometer drives
  it push-pull, so set IO35 as an input with the internal pull-down until U7 is configured.

### Board and assembly
- 76 × 54 mm, 4 layers: top signal / **GND** / **power** (+3V3 with a +3.3VA pocket) /
  bottom signal. Four M3 mounting holes on a **65 × 45 mm** grid (centre to centre). 70 mm
  doesn't fit: the 6.4 mm grounded pads would overhang the 76 mm board.
- **Single-sided assembly:** every SMD part is on the top, so the board reflows in one
  pass. The only part on the back is the through-hole coin-cell holder (BT1), hand-soldered
  afterwards. The through-hole hook-loop test points' leads come through on the back; BT1
  sits in a strip clear of them.
- **Stack-up:** JLCPCB JLC04161H-7628 (1.6 mm, 4 layers), entered in the board setup.
- **Three fiducials** (top side, asymmetric) for the pick-and-place camera.
- **Ground stitching:** a via fence along the ESP32 antenna keep-out plus a ~4 mm grid tie
  the top and bottom ground pours to the In1 plane.
- **Connectors sit at the board edges**, housings flush with the edge so cables and the
  enclosure line up. The one exception is the Qwiic: its metal mounting tabs stick out
  past the plastic and need 0.5 mm clearance to the edge, so its housing ends about
  0.7 mm in.
- The case-button connector is top-entry, placed away from the SMA, so the antenna cable
  and the button cable can be plugged in together.
- Buttons are labelled directly above themselves (RESET, BOOT, CLICK). Test loops are
  grouped and labelled separately, so the two can't be confused.

### Routing and checks
- Routed by hand, net by net (no autorouter). No 90° corners or 90° tees.
- **USB D+ / D−** (full speed, 12 Mbit/s; the ESP32-S3 has no high-speed PHY) follow
  Espressif's layout guidance:
  - routed as a differential pair: 0.25 mm tracks with a 0.15 mm gap, about 90 Ω on a
    standard JLCPCB 1.6 mm 4-layer stack-up
  - the pair passes straight through the ESD array (U5)
  - it drops to the bottom layer once, with ground return vias beside each layer change
  - the bottom-layer run stays over the solid +3V3 plane, clear of the +3.3VA split
  - the 22 Ω series resistors (R3 / R4) sit beside the ESP32's USB pins
- Circuits follow the datasheet or reference designs (Espressif ESP32-S3 dev board, u-blox
  ZED-F9P integration guidance). Nothing speculative was added.
- Checks: ERC 0 errors / 0 warnings; DRC 0 violations, 0 unconnected,
  0 schematic-parity issues.
- The **"footprint doesn't match library" DRC check is set to ignore** in
  `GPS-Clicker.kicad_pro`. Each footprint's silkscreen was trimmed where it would print
  over pads or the board edge, so the board copies intentionally differ from the library.
  **Don't run "Update Footprints from Library"**: it would undo the trimming.
- Silkscreen text is 0.8 mm or larger with at least a 0.15 mm stroke (the DRC minimum text
  height is 0.8 mm).
