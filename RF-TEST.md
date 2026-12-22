# RF antenna-line test

How to check that the GNSS antenna line (SMA J6 → ZED-F9P RF_IN) came out close to
50 Ω. There are two tests: a free functional check on a working board, and a
return-loss check with a VNA on a spare board.

## The line

```
J6 SMA ─┬─ D5 ESD ─┬─ L1 47 nH (bias feed) ─┬─ R19 0 Ω ─┬─ U8 pin 2 (RF_IN)
        │          │                         │           │
                                          C24 (DNP)   C25 (DNP)
                                           to GND      to GND
```

- Grounded coplanar waveguide, **0.34 mm** trace with **0.25 mm** gaps, over the In1
  ground plane. That gives about 49–50 Ω on JLCPCB's **JLC04161H-7628** stack-up
  (0.21 mm 7628 prepreg, εr 4.4).
- The length is about 17 mm: 13.7 mm from the SMA to R19 (net `GNSS_RF_ANT`), and
  3.6 mm from R19 to U8 (net `GNSS_RF`).
- At GPS L1 (1575.42 MHz), a wavelength on this line is about 105 mm, so the line is
  about 0.16 λ long. Being a few ohms off 50 Ω costs very little over this length.

**Order the boards with the JLC04161H-7628 stack-up selected** ("Specify Stackup → Yes"
on the JLCPCB quote page). The line width is only right for that stack-up.

## Test 1: signal strength (free; do this on every board)

1. Build the board normally, connect an active L1/L2 antenna to J6, and give it a clear
   view of the sky (outdoors, or at least next to a window).
2. Connect USB and open **u-center** (u-blox's free tool). Open the satellite-level view.
3. Look at **C/N0** (signal-to-noise density) for each satellite:
   - **40–50 dB-Hz** on the strongest satellites: the RF path is fine.
   - **Stuck in the low 30s or below** with a good sky view: something in the RF path
     is wrong. Check the antenna, cable, solder joints on J6 / D5 / R19, and the antenna
     power (JP1 position, ANT_OFF), then do Test 2.

This tests the whole chain (antenna, cable, connector, line, matching), which is what
actually matters.

## Test 2: return loss with a VNA (spare board, no U8)

### What you need
- A VNA that covers **1.1–1.7 GHz**. A NanoVNA **V2** or a **LiteVNA** works. The
  common NanoVNA-H4 stops around 1.5 GHz, just below L1, so it won't do.
- SOL calibration standards (short, open, load) for the VNA's SMA connector. They come
  with most VNAs.
- An SMA cable from the VNA to J6.
- One **49.9 Ω 1% 0402** resistor (BOM line `TEST-R50`, Yageo RC0402FR-0749R9L,
  LCSC C87044).
- A spare board. Use one of the extra PCBs; this one does **not** get U8.

### Build the test board
Fit only the RF-path parts. The BOM includes 2 spares of each for this:

| Ref | Part | Note |
|---|---|---|
| J6 | SMA jack | |
| D5 | ESD5311N | 0.25 pF; part of the real line, so leave it in |
| L1 | 47 nH | Antenna bias feed; part of the real line |
| C20 | 100 nF | Bypass at L1's cold end; without it L1 hangs off a floating net |
| R19 | 0 Ω | Series link |
| **C25 position** | **49.9 Ω** | **The termination.** Solder it into the empty C25 footprint |

Leave U8 off. The 50 Ω resistor at C25 stands in for the module's input. C25 sits about
2 mm from R19, so the short stretch of trace left between C25 and U8's empty pad is a
tiny open stub. At 1.5 GHz it is negligible.

### Measure
1. **The board must be unpowered.** Never connect the VNA while the board has USB
   power: the board puts DC antenna bias (~3.3 V) on this line through L1, and that can
   damage the VNA's input. Use a DC block if you ever need to measure a powered board.
2. Set the VNA to sweep **1.1–1.7 GHz** (this covers L2 at 1227.6 MHz and L1 at
   1575.42 MHz). Calibrate (SOL) at the **end of the SMA cable**, where it will plug
   into J6.
3. Connect the cable to J6 and read **S11 (return loss)** at 1227.6 MHz and 1575.42 MHz.

### Reading the result

| S11 at L1 / L2 | Meaning |
|---|---|
| Better than **−20 dB** | Excellent: the line is very close to 50 Ω |
| −15 to −20 dB | Good; normal for an SMA transition plus the ESD diode |
| −10 to −15 dB | Usable but worth a look (solder joints, SMA ground posts, trace dimensions) |
| Worse than −10 dB | Something is wrong: check the termination joint, the SMA's 4 ground posts, R19, or a stack-up mismatch |

On a Smith chart, a good result is a small cluster near the centre (50 Ω).

### Split the line (optional)
If S11 is poor, find out which half is responsible:
1. Remove R19.
2. Move the 49.9 Ω resistor to the **C24** footprint.
3. Measure again. This covers only the SMA end: J6, D5, L1 and 13.7 mm of line.
   - If it's good now, the problem is in R19 / the last 3.6 mm / the termination joint.
   - If it's still bad, the problem is at the SMA end (connector, D5, L1).

### Physical check (no VNA needed)
Under a microscope, measure the trace width (**0.34 mm**) and the gap to the ground
copper on either side (**0.25 mm**). If both match and the board was built on the
JLC04161H-7628 stack-up, the line is about 49–50 Ω.

## Tuning (only if needed)
C24 / C25 (with R19) form a pi network. If a real antenna or cable shows a poor match
that the line itself doesn't explain, small capacitors or inductors in C24 / C25 (and a
part in place of R19) can tune it. Values come from VNA measurements of the actual
antenna. Leave all three as built (C24 / C25 empty, R19 0 Ω) unless a measurement
says otherwise.
