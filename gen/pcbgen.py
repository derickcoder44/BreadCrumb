"""Build GPS-Clicker.kicad_pcb from the schematic netlist: 4-layer board, placement and hand routing.

Run with KiCad's Python:
  /Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3 gen/pcbgen.py

Everything is deterministic: the board is rebuilt from gen/pcb_template.kicad_pcb each run.
Coordinates are in mm; the board spans x 100..190, y 100..160 (90 x 60 mm).

Stackup (JLCPCB JLC04161H-7628, 1.6 mm):
  F.Cu   parts, short signals, 50-ohm RF line (coplanar over In1), ground fill
  In1.Cu solid ground, never cut
  In2.Cu power: +3V3 pour (left), +3.3VA pour (right), +5V trace
  B.Cu   remaining signals, bare test pads, ground fill
"""
import math
import os, re, subprocess, sys
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
PCB = os.path.join(PROJ, "GPS-Clicker.kicad_pcb")
SCH = os.path.join(PROJ, "GPS-Clicker.kicad_sch")
CLI = "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
STD = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"
OUT = os.path.join(HERE, "out")

X0, Y0, X1, Y1 = 100.0, 100.0, 176.0, 154.0
mm = pcbnew.FromMM


def V(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


# ------------------------------------------------------------------ netlist from the schematic
def read_netlist():
    path = os.path.join(OUT, "pcb_netlist.net")
    subprocess.run([CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", path, SCH],
                   check=True, capture_output=True)
    t = open(path).read()
    comps = {}
    for m in re.finditer(r'\(comp \(ref "([^"]+)"\)(.*?)\(tstamps "([^"]+)"\)\)', t, re.S):
        ref, body, uuid = m.groups()
        comps[ref] = {
            "value": re.search(r'\(value "([^"]*)"\)', body).group(1),
            "footprint": re.search(r'\(footprint "([^"]*)"\)', body).group(1),
            "uuid": uuid,
            "dnp": '(property (name "dnp"))' in body,
            "exclude_bom": '(property (name "exclude_from_bom"))' in body,
        }
    nets = {}
    for chunk in t[t.index("(nets"):].split("(net (code ")[1:]:
        name = re.match(r'"\d+"\) \(name "([^"]+)"\)', chunk).group(1)
        nets[name] = re.findall(r'\(node \(ref "([^"]+)"\) \(pin "([^"]+)"\)', chunk)
    assert sum(len(v) for v in nets.values()) > 300, "netlist parse failed"
    return comps, nets


# ------------------------------------------------------------------ placement
# ref: (x, y, rotation_deg, side)
# The GNSS block (receiver, RF chain, antenna supervisor, its regulator and test row) keeps the
# coordinates it was laid out in and is moved as one piece by GNSS_SHIFT; route_gnss() works in the
# same frame (Router.off), so its hand routing moves with it.
GNSS_SHIFT = (X1 - 190.0, 0.0)
GNSS_PLACE = {
    # receiver, antenna pins facing the SMA on the right edge
    "U8": (160.0, 125.0, 180, "F"),
    "C22": (149.6, 124.0, 90, "F"), "C21": (149.6, 127.2, 90, "F"),
    # RF line y = 131.05: C25 (pad), R19, C24 (pad), L1 bias feed, D5 ESD, J6
    "C25": (169.4, 131.53, 270, "F"), "R19": (171.6, 131.05, 180, "F"), "C24": (173.8, 131.53, 270, "F"),
    "L1": (180.0, 130.56, 90, "F"), "D5": (181.25, 131.4, 270, "F"),
    "J6": (185.8, 131.05, 0, "F"),
    # antenna supervisor above the RF line
    "Q2": (171.5, 124.0, 0, "F"), "R24": (170.4, 120.2, 90, "F"),
    "R18": (178.0, 120.0, 0, "F"), "R25": (173.6, 123.73, 270, "F"), "R26": (172.4, 126.0, 180, "F"),
    "U10": (176.0, 126.6, 270, "F"), "C28": (179.2, 127.2, 0, "F"), "C20": (182.4, 124.8, 90, "F"),
    # receiver UART / control test loops, one row under the receiver in pad order
    "TP8": (148.0, 138.6, 0, "F"), "TP9": (151.4, 138.6, 0, "F"), "TP11": (154.8, 138.6, 0, "F"),
    "TP12": (158.2, 138.6, 0, "F"), "TP13": (161.6, 138.6, 0, "F"), "TP10": (165.0, 138.6, 0, "F"),
}
PLACE = {r: (x + GNSS_SHIFT[0], y + GNSS_SHIFT[1], rot, s) for r, (x, y, rot, s) in GNSS_PLACE.items()}
PLACE.update({
    # M3 holes (plated, grounded); the left pair sits just right of the ESP32 antenna keep-out
    # strip (x 100-105, 15 mm either side of the antenna, from the module footprint)
    "H1": (108.6, 103.7, 0, "F"), "H2": (172.3, 103.7, 0, "F"),
    "H3": (108.6, 150.3, 0, "F"), "H4": (172.3, 150.3, 0, "F"),
    # top edge: serial J2, debug J5, the vertical Qwiic J3 standing on end where the I2C lanes end,
    # then the buzzer up against the corner hole
    "J2": (115.5, 102.4, 0, "F"), "J5": (134.5, 102.4, 0, "F"),
    "TP5": (153.0, 103.2, 0, "F"),
    "BZ1": (162.29, 106.7, 0, "F"),
    # buzzer driver in the strip under the corner hole, beside the buzzer's - pad
    "Q1": (171.17, 110.6, 180, "F"), "R20": (172.11, 113.9, 90, "F"), "R22": (173.9, 113.9, 270, "F"),
    "R21": (169.4, 113.85, 0, "F"),
    # status NeoPixel on the right edge between the buzzer driver and the SMA, C23 under it
    "D2": (173.2, 119.6, 90, "F"), "C23": (172.325, 123.95, 0, "F"),
    # antenna-power jumper lying beside Q2 / R24: pin 3 (MCU) nearest R24, pin 1 (ON) with R27 at the right
    "JP1": (163.6, 115.6, 270, "F"), "R27": (166.6, 115.6, 270, "F"),
    # ESP32-S3: antenna flush with the left edge (Espressif: antenna at the board edge)
    "U1": (110.25, 127.0, 90, "F"),
    "C10": (108.2, 136.8, 270, "F"), "C9": (106.4, 137.6, 270, "F"),        # 3V3 pin decoupling, +3V3 pad up
    "TP23": (107.0, 142.6, 0, "F"), "R7": (106.2, 116.6, 270, "F"), "C11": (109.6, 117.0, 90, "F"),
    "TP24": (107.0, 111.2, 0, "F"),
     "R9": (111.95, 113.5, 90, "F"),
    # 3V3 LDO between the module and the USB side, clear of the module's bottom-row fan-out
    "U2": (126.5, 140.6, 180, "F"), "C4": (121.0, 141.0, 90, "F"), "TP3": (130.55, 146.05, 0, "F"),
    "C3": (132.4, 142.6, 270, "F"),
    # receiver LDO (TPS7A20) below the test-loop row, fed from the +5V lane; its output reaches the
    # +3.3VA plane through the TP4 loop, which sits inside the +3.3VA area of In2
    "U3": (137.6, 142.8, 0, "F"), "C6": (134.6, 142.8, 270, "F"), "C7": (140.6, 142.8, 270, "F"),
    "TP4": (134.8, 135.2, 0, "F"),
    # 0R DNP link +3V3 -> +3.3VA, straddling the In2 split at x 127
    "R5": (127.0, 133.2, 0, "F"),
    # bottom edge, left to right: SYNC header straight under the module's sync pins, RESET, CLICK, USB-C;
    # BOOT stands upright beside its pull-up, between the module and the SYNC header
    "J4": (128.1, 151.6, 180, "F"),
    "SW1": (135.2, 150.6, 0, "F"), "SW3": (143.3, 150.6, 0, "F"),
    # CLICK debounce cap and pull-up in the gap between the CLICK button and the USB-C (the strip above
    # the buttons stays clear for their labels); CLICK test loop beside the case-button socket
    "C12": (148.4, 147.95, 90, "F"), "R10": (148.4, 151.1, 90, "F"), "TP25": (162.9, 145.5, 0, "F"),
    "SW2": (115.7, 143.2, 90, "F"), "R8": (111.3, 143.6, 180, "F"),
    "J1": (155.0, 150.3, 0, "F"),
    "U5": (155.0, 142.4, 0, "F"), "R1": (148.0, 145.6, 180, "F"), "R2": (159.4, 143.4, 0, "F"),
    # USB series resistors beside the ESD array, so D+/D- leave it as the ESP32-side pair
    "R3": (149.6, 143.35, 180, "F"), "R4": (150.4, 141.45, 180, "F"),
    "F1": (158.6, 135.2, 0, "F"), "FB1": (162.2, 135.2, 0, "F"), "C2": (165.5, 134.4, 0, "F"),
    # RTK_STAT loop in the pocket left of the receiver (its old spot above the receiver is the SCL loop's)
    "TP7": (135.5, 118.3, 0, "F"),
    "TP1": (158.0, 139.0, 0, "F"), "TP2": (161.4, 139.0, 0, "F"),
    # Qwiic: side-entry SH on the bottom edge beside the USB-C, plug from the edge
    "J3": (164.5, 150.72, 0, "F"),
    # J7: top-entry JST-XH for a case-mounted click button, housing flush with the right edge right above
    # the M3 hole (plug from above, clear of the SMA cable)
    "J7": (173.6, 141.3, 270, "F"),
    # sensors in one row under the I2C / MAG_INT lanes (B.Cu, y 107.6 / 108.2 / 108.85), each with its
    # bus pins facing the lanes and its interrupt pin facing the module: barometer, IMU, magnetometer
    "U9": (124.3, 110.8, 270, "F"), "C27": (124.1, 113.2, 180, "F"), "C26": (120.9, 112.8, 90, "F"),
    "U6": (128.9, 111.2, 0, "F"), "C15": (127.9, 113.75, 0, "F"), "C16": (130.25, 114.9, 270, "F"),
    "R23": (131.5, 111.85, 270, "F"),
    "U7": (136.0, 111.0, 0, "F"), "C17": (133.2, 111.6, 270, "F"), "C18": (133.2, 114.7, 270, "F"),
    "C19": (138.9, 111.6, 90, "F"),
    "TP22": (141.9, 110.6, 0, "F"), "R13": (144.5, 111.0, 90, "F"), "R14": (146.1, 111.0, 90, "F"),
    # I2C test loops at the east end of the lanes, just before the Qwiic connector; interrupt loops on their tracks
    "TP18": (152.4, 109.6, 0, "F"), "TP19": (148.6, 111.0, 0, "F"),
    "TP20": (126.3, 118.0, 0, "F"), "TP21": (129.7, 118.4, 0, "F"),
})


def lib_path(fid):
    lib, name = fid.split(":")
    return (os.path.join(PROJ, "GPS-Clicker.pretty") if lib == "GPS-Clicker"
            else os.path.join(STD, lib + ".pretty")), name


def build():
    comps, nets = read_netlist()
    b = pcbnew.LoadBoard(os.path.join(HERE, "pcb_template.kicad_pcb"))
    b.SetCopperLayerCount(4)
    setup_rules(b)

    # nets
    netinfo = {}
    for name in nets:
        ni = pcbnew.NETINFO_ITEM(b, name)
        b.Add(ni)
        netinfo[name] = ni
    b.SynchronizeNetsAndNetClasses(False)
    pad_net = {(r, p): n for n, nodes in nets.items() for r, p in nodes}

    # footprints
    fps = {}
    spare_x = 200.0
    for ref in sorted(comps, key=lambda r: (re.sub(r"\d", "", r), int(re.sub(r"\D", "", r) or 0))):
        c = comps[ref]
        path, name = lib_path(c["footprint"])
        fp = pcbnew.FootprintLoad(path, name)
        assert fp is not None, (ref, c["footprint"])
        fp.SetFPID(pcbnew.LIB_ID(c["footprint"].split(":")[0], name))
        fp.SetReference(ref)
        fp.SetValue(c["value"])
        fp.SetPath(pcbnew.KIID_PATH("/" + c["uuid"]))
        fp.SetSheetname("/")
        fp.SetSheetfile("GPS-Clicker.kicad_sch")
        fp.SetExcludedFromBOM(False)        # match the schematic: every symbol is in the BOM
        if c["dnp"]:
            fp.SetDNP(True)                 # DNP parts stay in the BOM marked DNP, but out of the placement file
            fp.SetAttributes(fp.GetAttributes() | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
        b.Add(fp)
        x, y, rot, side = PLACE.get(ref, (spare_x, 170.0, 0, "F"))
        if ref not in PLACE:
            spare_x += 5
        fp.SetPosition(V(x, y))
        if side == "B":
            fp.Flip(V(x, y), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
        fp.SetOrientationDegrees(rot)
        for pad in fp.Pads():
            n = pad_net.get((ref, pad.GetNumber()))
            if n:
                pad.SetNet(netinfo[n])
        fps[ref] = fp

    # pads already joined by a track to a neighbour that takes the thermal: no zone spokes of their own
    for ref, num in (("U6", "7"),):
        for pad in fps[ref].Pads():
            if pad.GetNumber() == num:
                pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_NONE)

    # outline with 2 mm corner radius
    r = 2.0
    def seg(a, c):
        s = pcbnew.PCB_SHAPE(b, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(V(*a)); s.SetEnd(V(*c)); s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.05))
        b.Add(s)
    def arc(cx, cy, sx, sy, ang):
        s = pcbnew.PCB_SHAPE(b, pcbnew.SHAPE_T_ARC)
        s.SetCenter(V(cx, cy)); s.SetStart(V(sx, sy)); s.SetArcAngleAndEnd(pcbnew.EDA_ANGLE(ang, pcbnew.DEGREES_T))
        s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.05))
        b.Add(s)
    seg((X0 + r, Y0), (X1 - r, Y0)); seg((X1, Y0 + r), (X1, Y1 - r))
    seg((X1 - r, Y1), (X0 + r, Y1)); seg((X0, Y1 - r), (X0, Y0 + r))
    arc(X1 - r, Y0 + r, X1 - r, Y0, 90); arc(X1 - r, Y1 - r, X1, Y1 - r, 90)
    arc(X0 + r, Y1 - r, X0 + r, Y1, 90); arc(X0 + r, Y0 + r, X0, Y0 + r, 90)
    add_zones(b, netinfo)
    r = Router(b, fps, netinfo)
    for fn in ROUTES:
        fn(r)
    r.finish()
    try:
        import silk                     # silkscreen clean-up lives in gen/silk.py
    except ImportError:
        silk = None
    if silk is not None:
        silk.apply(b, fps)
    return b, fps, netinfo, comps, nets


# ------------------------------------------------------------------ rules, zones, routing helpers
NETCLASSES = {
    # name: (track, clearance, via_dia, via_drill, nets)
    "Default": (0.2, 0.15, 0.6, 0.3, []),
    "Power": (0.5, 0.15, 0.8, 0.4, ["VBUS", "/VBUS_FUSED", "+5V", "+3V3", "+3.3VA"]),
    "AntFeed": (0.4, 0.2, 0.8, 0.4, ["/GNSS_VCC_RF", "Net-(Q2-D)", "ANT_SHORT"]),
    # 50 ohm coplanar line over In1: 0.36 mm, 0.25 mm gap to the ground fill
    "RF": (0.36, 0.25, 0.6, 0.3, ["/GNSS_RF", "/GNSS_RF_ANT"]),
    # USB full speed: 0.25 / 0.15 gives about 90 ohm differential
    "USB": (0.25, 0.15, 0.6, 0.3, ["USB_DP", "USB_DN", "/USB_CONN_DP", "/USB_CONN_DN"]),
}


def setup_rules(b):
    ds = b.GetDesignSettings()
    ds.m_MinClearance = mm(0.127)
    ds.m_TrackMinWidth = mm(0.127)
    ds.m_ViasMinSize = mm(0.5)
    ds.m_MinThroughDrill = mm(0.25)
    ds.m_ViasMinAnnularWidth = mm(0.1)
    ds.m_HoleToHoleMin = mm(0.25)
    ds.m_CopperEdgeClearance = mm(0.3)
    ns = ds.m_NetSettings
    for name, (tw, cl, vd, vdr, nets) in NETCLASSES.items():
        nc = ns.GetDefaultNetclass() if name == "Default" else pcbnew.NETCLASS(name)
        nc.SetTrackWidth(mm(tw)); nc.SetClearance(mm(cl))
        nc.SetViaDiameter(mm(vd)); nc.SetViaDrill(mm(vdr))
        if name == "USB":
            nc.SetDiffPairWidth(mm(0.25)); nc.SetDiffPairGap(mm(0.15))
        if name != "Default":
            ns.SetNetclass(name, nc)
            for n in nets:
                ns.SetNetclassPatternAssignment(n, name)
    ns.RecomputeEffectiveNetclasses()


L = {"F": pcbnew.F_Cu, "B": pcbnew.B_Cu, "1": pcbnew.In1_Cu, "2": pcbnew.In2_Cu}


class Router:
    """Explicit hand routing: every track and via is written out in route_*() below."""

    def __init__(self, b, fps, netinfo):
        self.b, self.fps, self.netinfo = b, fps, netinfo
        self.polys, self.vias = [], []
        self.off = (0.0, 0.0)          # added to raw (x, y) points; pad references are absolute

    def S(self, p):
        return self.P(*p) if isinstance(p[0], str) else (p[0] + self.off[0], p[1] + self.off[1])

    def P(self, ref, num, i=0):
        pads = [p for p in self.fps[ref].Pads() if p.GetNumber() == num]
        q = pads[i].GetPosition()
        return (pcbnew.ToMM(q.x), pcbnew.ToMM(q.y))

    def track(self, net, layer, w, *pts):
        """Record a polyline; tracks are written in finish() so corners can be mitred."""
        pts = [self.S(p) for p in pts]
        self.polys.append((net, layer, w, pts))
        return pts[-1]

    def finish(self):
        """Write all tracks. Any bend of 90 degrees or sharper is cut into two 45-degree
        bends (mitre up to 0.6 mm), unless another track or a via joins at that corner."""
        key = lambda p: (round(p[0], 3), round(p[1], 3))
        used = {}
        for _, _, _, pts in self.polys:
            for p in pts:
                used[key(p)] = used.get(key(p), 0) + 1
        for v in self.vias:
            used[key(v)] = used.get(key(v), 0) + 2
        for net, layer, w, pts in self.polys:
            out = [pts[0]]
            for a, c, d in zip(pts, pts[1:], pts[2:]):
                u = (c[0] - a[0], c[1] - a[1]); v = (d[0] - c[0], d[1] - c[1])
                lu, lv = math.hypot(*u), math.hypot(*v)
                if lu == 0 or lv == 0:
                    continue
                cos = (u[0] * v[0] + u[1] * v[1]) / (lu * lv)
                if cos <= 0.01 and used[key(c)] == 1:
                    k = min(0.6, 0.45 * lu, 0.45 * lv)
                    out.append((c[0] - u[0] / lu * k, c[1] - u[1] / lu * k))
                    out.append((c[0] + v[0] / lv * k, c[1] + v[1] / lv * k))
                else:
                    out.append(c)
            out.append(pts[-1])
            for a, c in zip(out, out[1:]):
                if a == c:
                    continue
                t = pcbnew.PCB_TRACK(self.b)
                t.SetStart(V(*a)); t.SetEnd(V(*c)); t.SetWidth(mm(w))
                t.SetLayer(L[layer]); t.SetNet(self.netinfo[net])
                self.b.Add(t)

    def via(self, net, x, y=None, dia=0.6, drill=0.3):
        x, y = self.S(x) if y is None else self.S((x, y))
        v = pcbnew.PCB_VIA(self.b)
        v.SetPosition(V(x, y)); v.SetWidth(mm(dia)); v.SetDrill(mm(drill))
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(self.netinfo[net])
        self.b.Add(v)
        self.vias.append((x, y))
        return (x, y)

    def path(self, net, w, *legs):
        """legs alternate layer letters and point lists: path(net, w, "F", [p...], "B", [p...]);
        a via is dropped where one leg ends and the next begins (shared point)."""
        last, off = None, self.off
        thru = [isinstance(l, list) and isinstance(l[-1][0], str) for l in legs]   # leg ends on a pad
        legs = [[self.S(p) for p in l] if isinstance(l, list) else l for l in legs]
        self.off = (0.0, 0.0)                   # points are absolute from here on
        for i, (layer, pts) in enumerate(zip(legs[0::2], legs[1::2])):
            if last is not None:
                if pts[0] != last:
                    pts = [last] + pts
                if not thru[2 * i - 1]:         # a through-hole pad already joins the layers
                    self.via(net, *last)
            self.track(net, layer, w, *pts)
            last = pts[-1]
        self.off = off


def zone(b, net, layer, poly, priority=0, clearance=0.2, netinfo=None, min_w=0.2):
    z = pcbnew.ZONE(b)
    z.SetLayer(L[layer]); z.SetNet(netinfo[net]); z.SetAssignedPriority(priority)
    z.SetLocalClearance(mm(clearance)); z.SetMinThickness(mm(min_w))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    z.SetThermalReliefGap(mm(0.25)); z.SetThermalReliefSpokeWidth(mm(0.35))
    o = z.Outline(); o.NewOutline()
    for x, y in poly:
        o.Append(mm(x), mm(y))
    b.Add(z)
    return z


def keepout(b, layers, poly, tracks=True, vias=True, pour=True, name=""):
    z = pcbnew.ZONE(b)
    z.SetIsRuleArea(True)
    ls = pcbnew.LSET()
    for l in layers:
        ls.AddLayer(L[l])
    z.SetLayerSet(ls)
    z.SetDoNotAllowTracks(tracks); z.SetDoNotAllowVias(vias); z.SetDoNotAllowCopperPour(pour)
    z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
    z.SetZoneName(name)
    o = z.Outline(); o.NewOutline()
    for x, y in poly:
        o.Append(mm(x), mm(y))
    b.Add(z)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def add_zones(b, netinfo):
    inset = 0.4
    board = rect(X0 + inset, Y0 + inset, X1 - inset, Y1 - inset)
    zone(b, "GND", "1", board, netinfo=netinfo)                     # In1: solid ground
    zone(b, "GND", "F", board, clearance=0.25, netinfo=netinfo)      # top ground fill (0.25 = RF line gap)
    zone(b, "GND", "B", board, clearance=0.2, netinfo=netinfo)       # bottom ground fill
    # In2: +3.3VA under the sensors, receiver and antenna supervisor; +3V3 everywhere else
    zone(b, "+3.3VA", "2", [(119.6, 107.0), (147.4, 107.0), (147.4, 113.2), (155.2, 113.2), (155.2, 117.8),
                            (169.4, 117.8), (169.4, 125.6), (X1 - 0.4, 125.6), (X1 - 0.4, 136.6), (127.0, 136.6), (127.0, 123.0), (121.0, 123.0), (121.0, 115.6), (119.6, 115.6)],
         priority=2, netinfo=netinfo)
    zone(b, "+3V3", "2", board, priority=1, netinfo=netinfo)
    # no copper on the component side under the IMU and barometer (ST TN0018, Bosch BMP581 DS 8.2);
    # no tracks on any layer under the magnetometer (MEMSIC: keep current paths away)
    def around(ref, hx, hy):
        x, y = PLACE[ref][:2]
        return rect(x - hx, y - hy, x + hx, y + hy)
    # ESP32 antenna: the module's keep-out strip (5 mm deep at the left edge) runs the full board height
    keepout(b, "F12B", rect(X0 - 1.0, Y0 - 1.0, 105.0, Y1 + 1.0), name="Antenna edge keep-out")
    keepout(b, "F", around("U6", 0.75, 0.55), name="U6 keep-out")          # inside the pad ring
    keepout(b, "F", around("U9", 0.55, 0.55), name="U9 keep-out")
    keepout(b, "F", around("U7", 0.95, 0.95), pour=False, name="U7 keep-out")
    keepout(b, "B", around("U7", 1.5, 1.5), pour=False, name="U7 keep-out B")

# ------------------------------------------------------------------ hand routes
def gnd(r, pad, dx, dy, i=0, w=0.4):
    """Ground pad: short stub to a via into the In1 plane."""
    x, y = r.P(*pad, i)
    off, r.off = r.off, (0.0, 0.0)          # pad position is absolute; the stub is relative to it
    r.track("GND", "F", w, (x, y), (x + dx, y + dy))
    r.via("GND", x + dx, y + dy)
    r.off = off


def pwr(r, net, pad, dx, dy, i=0, w=0.4):
    """+3V3 / +3.3VA pad: short stub to a via into the In2 plane."""
    x, y = r.P(*pad, i)
    off, r.off = r.off, (0.0, 0.0)          # pad position is absolute; the stub is relative to it
    r.track(net, "F", w, (x, y), (x + dx, y + dy))
    r.via(net, x + dx, y + dy)
    r.off = off


def route_esp32_power(r):
    """ESP32-S3: thermal pad array tied together with vias to In1; 3V3 pin to C10 / C9 and the plane."""
    for y in (125.35, 127.0, 128.65):
        r.track("GND", "F", 0.6, (111.15, y), (114.45, y))
        r.track("GND", "F", 0.5, (111.15, y), (109.6, y))
        r.via("GND", 109.6, y)
    r.track("GND", "F", 0.6, (112.8, 125.35), (112.8, 128.65))
    r.track("+3V3", "F", 0.4, ("U1", "3"), (108.55, 135.2), (108.2, 135.55), ("C10", "1"))
    r.track("+3V3", "F", 0.5, ("C10", "1"), (107.6, 136.65), ("C9", "1"))
    r.track("+3V3", "F", 0.4, ("C10", "1"), (107.9, 135.55))
    r.via("+3V3", 107.9, 135.55, dia=0.8, drill=0.4)
    gnd(r, ("C10", "2"), 0, 0.95)
    gnd(r, ("C9", "2"), 0, 0.95)


def route_ldo(r):
    """AP2114 (SOT-223): tab = VOUT into the +3V3 plane, +5V in from the lane on B.Cu."""
    for y in (139.3, 140.3):
        r.via("+3V3", 123.0, y, dia=0.8, drill=0.4)
    r.track("+3V3", "F", 0.6, ("U2", "2", 1), ("U2", "2", 0))          # pin 2 to the tab under the body
    r.track("+3V3", "F", 0.6, ("C4", "1"), (122.6, 141.78))
    gnd(r, ("C4", "2"), 0, -0.92)
    gnd(r, ("U2", "1"), 0, 1.3)
    r.via("+5V", 131.4, 139.2, dia=0.8, drill=0.4)
    r.track("+5V", "F", 0.5, (131.4, 139.2), (130.65, 138.45), ("U2", "3"))
    r.track("+5V", "F", 0.5, (131.4, 139.2), (131.4, 140.65), ("C3", "1"))
    gnd(r, ("C3", "2"), 0, 0.95)


def route_usb(r):
    """USB-C receptacle, ESD array, CC resistors, fuse / ferrite to +5V, the +5V lane west on B.Cu
    to both regulators, and D+/D- to the ESP32."""
    W = 0.5
    # VBUS: right pad pair up to the ESD rail, TP1 and the fuse; left pair joins through In2
    r.track("VBUS", "F", W, ("J1", "A9"), (157.45, 143.0), (157.1, 142.4), ("U5", "5"))     # Y: 120 deg each way
    r.track("VBUS", "F", W, (157.1, 142.4), (157.45, 141.8), (157.45, 140.5), (158.0, 139.95), ("TP1", "1"))
    r.track("VBUS", "F", W, ("TP1", "1"), (157.66, 138.0), ("F1", "1"))
    # (the receptacle's locating pegs are NPTH at x 152.11 / 157.89, y 147.75: stubs keep to the far side of each pad)
    # (0.25 mm is what fits between a peg and the neighbouring CC / SBU pad; the pair is a backup feed)
    r.track("VBUS", "F", 0.25, (152.82, 146.6), (152.82, 149.3))
    r.via("VBUS", 152.82, 149.3)
    r.track("VBUS", "2", W, (152.82, 149.3), (157.18, 149.3))
    r.via("VBUS", 157.18, 149.3)
    r.track("VBUS", "F", 0.25, (157.18, 149.3), (157.18, 146.6))
    # fuse -> ferrite -> +5V: C2, TP2, then the lane on B.Cu (y 140.6) under the test-loop row
    r.track("/VBUS_FUSED", "F", W, ("F1", "2"), ("FB1", "1"))
    r.track("+5V", "F", W, ("FB1", "2"), (163.8, 135.2), (164.6, 134.4), ("C2", "1"))
    r.track("+5V", "F", W, ("FB1", "2"), (162.99, 136.6), (161.4, 138.19), ("TP2", "1"))
    gnd(r, ("C2", "2"), 0.95, 0)
    r.track("+5V", "B", W, ("TP2", "1"), (161.4, 140.0), (160.8, 140.6), (131.8, 140.6), (131.4, 140.2), (131.4, 139.2))
    # receiver LDO U3: IN and EN from a spine left of the pins, output to C7 and the TP4 loop
    r.via("+5V", 134.6, 140.9, dia=0.8, drill=0.4)
    r.track("+5V", "F", W, (134.6, 140.9), ("C6", "1"))
    # IN straight across from C6; EN slants down between C6 and the GND pin, no tees or square corners
    r.track("+5V", "F", 0.4, ("C6", "1"), ("U3", "1"))
    r.track("+5V", "F", 0.3, ("C6", "1"), (135.45, 142.88), (135.45, 143.4), (135.8, 143.75), ("U3", "3"))
    gnd(r, ("C6", "2"), 0, 0.92)
    r.track("GND", "F", 0.4, ("U3", "2"), (137.6, 142.8))
    r.via("GND", 137.6, 142.8)
    r.track("+3.3VA", "F", W, ("U3", "5"), ("C7", "1"))
    gnd(r, ("C7", "2"), 0, 0.92)
    r.track("+3.3VA", "F", W, ("U3", "5"), (138.74, 141.0), (136.6, 141.0), (135.7, 140.1), (135.7, 137.2), ("TP4", "1"))
    # CC1 / CC2 to the 5.1k pull-downs (CC2 hops under VBUS on B.Cu)
    r.track("/CC1", "F", 0.2, ("J1", "A5"), (153.75, 145.2), (153.3, 144.75), (149.6, 144.75), ("R1", "1"))
    gnd(r, ("R1", "2"), -0.98, 0)
    r.path("/CC2", 0.2, "F", [("J1", "B5"), (156.55, 147.85)], "B", [(156.55, 147.85), (157.1, 147.3), (158.3, 146.1), (158.3, 144.4)],
           "F", [(158.3, 144.4), (158.57, 144.03), ("R2", "1")])
    gnd(r, ("R2", "2"), 0.95, 0)
    WD = 0.25
    # D+: A6 / B6 join just above the row, up to the ESD array (both channels), west to R3, then B.Cu
    r.track("/USB_CONN_DP", "F", WD, ("J1", "A6"), (154.75, 145.2), (155.8, 144.15), (155.8, 143.35))
    r.track("/USB_CONN_DP", "F", WD, ("J1", "B6"), (155.75, 145.3), (156.4, 144.65), (156.4, 143.35))
    r.track("/USB_CONN_DP", "F", WD, ("U5", "4"), ("U5", "3"), ("R3", "1"))
    # D-: A7 / B7 join on B.Cu behind the row, up the left side to the ESD array, then R4
    r.path("/USB_CONN_DN", WD, "F", [("J1", "A7"), (155.25, 147.75)], "B", [(155.25, 147.75), (154.25, 148.45)],
           "F", [(154.25, 148.45), ("J1", "B7")])
    r.path("/USB_CONN_DN", WD, "B", [(154.25, 148.45), (154.25, 144.8), (153.65, 144.2), (152.3, 144.2), (151.7, 143.6),
           (151.7, 142.35), (152.6, 141.45)], "F", [(152.6, 141.45), ("U5", "1")])
    r.track("/USB_CONN_DN", "F", WD, ("U5", "1"), ("U5", "6"))
    r.track("/USB_CONN_DN", "F", WD, (152.6, 141.45), ("R4", "1"))
    gnd(r, ("U5", "2"), -1.26, 0)
    # ESP32 side: D+ north lane y 141.6, D- south lane y 142.2 on B.Cu, north at x 128.1 / 127.5,
    # up to vias level with pins 24 / 23
    r.path("USB_DP", WD, "F", [("R3", "2"), (147.8, 143.35)],
           "B", [(147.8, 143.35), (147.8, 142.2), (147.2, 141.6), (128.1, 141.6), (128.1, 126.15)],
           "F", [(128.1, 126.15), ("U1", "24")])
    r.path("USB_DN", WD, "F", [("R4", "2"), (147.35, 141.45), (146.6, 142.2)],
           "B", [(146.6, 142.2), (127.5, 142.2), (127.5, 127.0)],
           "F", [(127.5, 127.0), ("U1", "23")])


def route_mcu_ctrl(r):
    """ESP32 top row and strapping pins: EN / BOOT (header, test loops, buttons), UART0 to J2,
    JTAG to J5 on B.Cu lanes, status LED."""
    w = 0.2
    # EN: pull-up R7 / delay cap C11 beside pin 45, north to J2 pin 5; down a B.Cu lane at x 107 to TP23 and RESET
    r.track("EN", "F", w, ("U1", "45"), (106.85, 118.07), ("R7", "2"))
    r.track("EN", "F", w, (106.85, 118.5), (108.9, 118.5), ("C11", "1"))
    r.track("EN", "F", w, ("C11", "1"), (108.35, 117.78), (108.35, 110.2), (109.15, 109.4), (117.3, 109.4), (118.0, 108.7), ("J2", "2"))
    r.path("EN", w, "F", [(106.85, 118.5)], "B", [(106.85, 118.5), (107.0, 118.65), ("TP23", "1"), (107.0, 145.4), (107.6, 146.0), (110.6, 146.0), (112.2, 147.6)],
           "F", [(112.2, 147.6), (131.08, 147.6), ("SW1", "1")])
    pwr(r, "+3V3", ("R7", "1"), 0, -0.98)
    gnd(r, ("C11", "2"), 0, -0.95)
    gnd(r, ("SW1", "2"), 1.0, 0)
    # BOOT: pin 4 south past R8 (pull-up) to the BOOT button; B.Cu lane at x 108 north to TP24, then J2 pin 6
    r.track("BOOT", "F", w, ("U1", "4"), (109.4, 142.9), (110.1, 143.6), ("R8", "2"))
    r.track("BOOT", "F", w, ("R8", "2"), (110.48, 144.9), (111.78, 146.2), ("SW2", "1", 0))
    pwr(r, "+3V3", ("R8", "1"), 0, -0.98)
    gnd(r, ("SW2", "2"), -1.1, 0)
    r.path("BOOT", w, "F", [(109.4, 135.3)], "B", [(109.4, 135.3), (108.0, 133.9), (108.0, 112.2), ("TP24", "1")],
           "F", [("TP24", "1"), (107.0, 108.9), (107.7, 108.2), (114.9, 108.2), (115.5, 107.6), ("J2", "1")])
    # UART0: RX straight to J2 pin 4; TX through the 499R series resistor to J2 pin 3
    r.track("UART_RX", "F", w, ("U1", "40"), (111.1, 110.2), (120.5, 110.2), ("J2", "3"))
    r.track("Net-(U1-TXD0)", "F", w, ("U1", "39"), ("R9", "1"))
    r.track("UART_TX", "F", w, ("R9", "2"), (111.95, 110.8), (121.75, 110.8), (121.75, 105.6), (123.0, 104.35), ("J2", "4"))
    # JTAG: short F stubs to vias, then nested B.Cu lanes east under the sensors to J5
    for pin, x, lane, jp in (("38", 112.8, 105.4, "1"), ("37", 113.65, 105.9, "2"), ("36", 114.5, 106.4, "3"), ("35", 115.35, 106.9, "4")):
        net = r.fps["U1"].FindPadByNumber(pin).GetNetname()
        jx = r.P("J5", jp)[0]
        r.path(net, w, "F", [("U1", pin), (x, 118.6)], "B", [(x, 118.6), (x, lane), (jx, lane), ("J5", jp)])
    # status LED: data from pin 34, supply / ground to C23 with one via each
    # NeoPixel on the right edge (5050: 1 VDD, 2 DOUT unused, 3 VSS, 4 DIN): pin 34 to a via, B.Cu back
    # under the module and east (hopping the buzzer lane's start on F.Cu), up beside the buzzer lane and
    # along under it to the edge; VDD straight down to C23 (in the +3V3 pocket of In2)
    r.path("/LED_DATA", w, "F", [("U1", "34"), (116.2, 118.6)],
           "B", [(116.2, 118.6), (116.2, 121.0), (116.8, 121.6), (129.2, 121.6)],
           "F", [(129.2, 121.6), (130.8, 121.6)],
           "B", [(130.8, 121.6), (140.25, 121.6), (140.85, 121.0), (140.85, 114.6), (141.45, 114.0),
                 (169.4, 114.0), (170.4, 115.0), (170.4, 117.15)],
           "F", [(170.4, 117.15), ("D2", "4")])
    r.track("+3V3", "F", 0.4, ("D2", "1"), ("C23", "1"))
    pwr(r, "+3V3", ("C23", "1"), 0, 0.95)
    gnd(r, ("C23", "2"), 0.95, 0)
    gnd(r, ("D2", "3"), 0, 1.3)


def route_sensors(r):
    """I2C and MAG_INT: three B.Cu lanes along the top (SDA 107.6, SCL 108.2, MAG_INT 108.85) fed from the
    module's top-right pins; every sensor taps them with short F.Cu stubs from its top pads. The
    interrupt lines leave the module's right column on F.Cu and turn north to the sensors."""
    w = 0.2
    SDA, SCL, MAG = 107.6, 108.2, 108.85
    # module pins 33 / 32 / 31 -> vias -> B.Cu columns north -> lanes east (nested, no crossings)
    # (SDA / SCL lanes end stepping into their test loops: SCL first, straight down; SDA past it, at 45 deg)
    for pin, x, net, lane, end, tail in (("33", 117.05, "I2C_SDA", SDA, 150.4, [("TP18", "1")]),
                                         ("32", 117.9, "I2C_SCL", SCL, 148.6, [("TP19", "1")]),
                                         ("31", 118.75, "MAG_INT", MAG, 141.4, [])):
        r.path(net, w, "F", [("U1", pin), (x, 118.6)], "B", [(x, 118.6), (x, lane), (end, lane)] + tail)
    r.track("MAG_INT", "B", w, (141.4, MAG), (141.9, MAG + 0.5), ("TP22", "1"))
    # barometer U9 (rot 270): SDA up, SCL right then up, ground pads to vias, VDD pads to C27 / a via
    r.track("I2C_SDA", "F", w, ("U9", "4"), (124.3, SDA)); r.via("I2C_SDA", 124.3, SDA)
    r.track("I2C_SCL", "F", w, ("U9", "2"), (125.6, 110.55), (125.6, SCL)); r.via("I2C_SCL", 125.6, SCL)
    r.track("GND", "F", w, ("U9", "5"), (123.35, 109.45)); r.via("GND", 123.35, 109.45)
    r.track("GND", "F", w, ("U9", "3"), (124.95, 109.45)); r.via("GND", 124.95, 109.45)
    r.track("+3.3VA", "F", w, ("U9", "6"), (123.05, 110.55), (122.75, 110.25)); r.via("+3.3VA", 122.75, 110.25)
    r.track("+3.3VA", "F", w, ("U9", "1"), (125.06, 111.3), ("U9", "10"), (124.8, 112.9))
    r.track("GND", "F", w, ("U9", "8"), (123.8, 112.3), (123.5, 112.6), (123.5, 112.9))
    r.track("GND", "F", w, ("U9", "9"), (124.3, 112.05), (123.85, 112.5))
    pwr(r, "+3.3VA", ("C27", "1"), 0, 0.95); gnd(r, ("C27", "2"), 0, 0.95)
    pwr(r, "+3.3VA", ("C26", "1"), -0.85, 0); gnd(r, ("C26", "2"), -0.85, 0)
    # IMU U6: SDA / SCL / VDD up, ground pads to a via, VDD pads to C15 / C16, INT2 to R23
    r.track("I2C_SDA", "F", w, ("U6", "14"), (128.4, 109.4), (127.9, 108.9), (127.9, SDA)); r.via("I2C_SDA", 127.9, SDA)
    r.track("I2C_SCL", "F", w, ("U6", "13"), (128.9, SCL)); r.via("I2C_SCL", 128.9, SCL)
    r.track("+3.3VA", "F", w, ("U6", "12"), (129.4, 109.95), (129.85, 109.5), (130.1, 109.5)); r.via("+3.3VA", 130.1, 109.5)
    r.track("GND", "F", w, ("U6", "1"), ("U6", "3"))
    r.track("GND", "F", w, ("U6", "2"), (127.25, 110.95), (127.0, 110.7)); r.via("GND", 127.0, 110.7)
    r.track("+3.3VA", "F", w, ("U6", "5"), (128.4, 112.6), (127.4, 113.6))
    r.track("GND", "F", w, ("U6", "7"), ("U6", "6"), (128.9, 113.5))
    r.track("+3.3VA", "F", w, ("U6", "8"), (130.06, 113.8))
    r.track("Net-(U6-INT2)", "F", w, ("U6", "9"), (130.85, 111.45), (131.25, 111.05))
    pwr(r, "+3.3VA", ("C15", "1"), 0, 0.95); gnd(r, ("C15", "2"), 0, 0.95)
    gnd(r, ("C16", "2"), 0, 0.95)
    # INT2 test loop: via above R23, B.Cu down to TP21
    r.path("Net-(U6-INT2)", w, "F", [("R23", "1"), (131.5, 110.2)], "B", [(131.5, 110.2), (132.3, 111.0), (132.3, 117.0), (130.9, 118.4), ("TP21", "1")])
    pwr(r, "+3.3VA", ("C16", "1"), 0.85, 0)
    # magnetometer U7: SCL left then up, SDA / MAG_INT up, VDD pads to C17 and a via, CAP to C19
    r.track("I2C_SCL", "F", w, ("U7", "1"), (134.0, 110.25), (134.0, SCL)); r.via("I2C_SCL", 134.0, SCL)
    r.track("I2C_SDA", "F", w, ("U7", "16"), (135.25, SDA)); r.via("I2C_SDA", 135.25, SDA)
    r.track("MAG_INT", "F", w, ("U7", "15"), (135.9, MAG)); r.via("MAG_INT", 135.9, MAG)
    r.track("+3.3VA", "F", w, ("U7", "13"), (137.4, 109.72), (137.9, 109.55)); r.via("+3.3VA", 137.9, 109.55)
    r.track("+3.3VA", "F", w, ("U7", "2"), (133.5, 110.75))
    r.track("+3.3VA", "F", w, ("U7", "4"), (134.1, 111.75), (133.45, 111.1))
    pwr(r, "+3.3VA", ("C17", "1"), 0, -1.02); gnd(r, ("C17", "2"), 0.85, 0)
    pwr(r, "+3.3VA", ("C18", "1"), 0.9, 0); gnd(r, ("C18", "2"), 0, 0.9)
    r.track("GND", "F", w, ("U7", "9"), (137.28, 112.9)); r.via("GND", 137.28, 112.9)
    r.track("Net-(U7-CAP)", "F", w, ("U7", "10"), (137.75, 111.25), (138.55, 112.05))
    r.track("GND", "F", w, ("U7", "11"), (138.4, 110.75))
    gnd(r, ("C19", "2"), 0.95, 0)
    # pull-ups on the lanes
    r.track("I2C_SDA", "F", w, ("R13", "2"), (144.5, SDA)); r.via("I2C_SDA", 144.5, SDA)
    r.track("I2C_SCL", "F", w, ("R14", "2"), (146.1, SCL)); r.via("I2C_SCL", 146.1, SCL)
    pwr(r, "+3.3VA", ("R13", "1"), 0, 0.95); pwr(r, "+3.3VA", ("R14", "1"), 0, 0.95)
    # test loops hand over to F.Cu: SCL round the left of the Qwiic into pin 4, SDA up the gap between
    # its pins and the mounting pad into pin 3; GND / +3V3 pins to vias on the left
    # Qwiic J3 on the bottom edge: from the end test loops on F.Cu down past the GNSS module's top-right corner
    # (hopping the buzzer / LED lanes), B.Cu east under JP1, then down the right side between the RF via
    # fence and the SMA, and back up to F.Cu at the connector
    r.path("I2C_SCL", w, "F", [("TP19", "1"), (148.6, 109.4), (150.0, 108.0), (154.2, 108.0), (155.8, 109.6), (155.8, 116.3)],
           "B", [(155.8, 116.3), (156.65, 117.15), (166.6, 117.15), (166.6, 135.4), (165.1, 136.9), (165.1, 145.0),
                 (166.0, 145.9), (166.0, 146.9)],
           "F", [(166.0, 146.9), ("J3", "4")])
    r.path("I2C_SDA", w, "F", [("TP18", "1"), (152.4, 110.9), (155.2, 113.7), (155.2, 116.9)],
           "B", [(155.2, 116.9), (156.05, 117.75), (166.0, 117.75), (166.0, 135.4), (164.5, 136.9), (164.5, 145.6),
                 (165.0, 146.1), (165.0, 146.9)],
           "F", [(165.0, 146.9), ("J3", "3")])
    pwr(r, "+3V3", ("J3", "2"), 0, -1.4, w=0.3)
    gnd(r, ("J3", "1"), 0, -1.4, w=0.3)
    # interrupts from the module's right column: BARO_INT to U9, IMU_INT1 (via TP20) to U6, IMU_SYNC to R23
    r.track("BARO_INT", "F", w, ("U1", "30"), (122.0, 121.05), (122.0, 111.6), (122.55, 111.05), ("U9", "7"))
    r.track("IMU_INT1", "F", w, ("U1", "29"), (126.3, 121.9), ("TP20", "1"), (126.3, 112.6), (126.95, 111.95), ("U6", "4"))
    r.track("IMU_SYNC", "F", w, ("U1", "28"), (131.9, 122.75), (131.9, 113.6), ("R23", "2"))


def route_gnss(r):
    """ZED-F9P supply pins, ground, and the 50 ohm feed to the SMA with the antenna supervisor.
    Raw coordinates are in the GNSS frame (GNSS_PLACE); JP1 / R27 sit outside it."""
    r.off = GNSS_SHIFT
    W = 0.5
    # +3.3VA: pads 33/34/36 on the left edge to a spine at x 151.2 that also takes C22 / C21
    r.track("+3.3VA", "F", W, ("U8", "33"), ("U8", "34"))
    r.track("+3.3VA", "F", W, ("U8", "34"), (151.2, 124.45), (151.2, 127.97), ("C21", "1"))
    r.track("+3.3VA", "F", W, ("U8", "36"), (151.2, 126.65))
    r.track("+3.3VA", "F", W, ("C22", "1"), (151.2, 124.78))
    r.via("+3.3VA", 151.2, 126.65, dia=0.8, drill=0.4)
    gnd(r, ("C22", "2"), 0, -0.85)
    gnd(r, ("C21", "2"), -0.9, 0)
    # receiver ground: edge pads to vias, centre pads stitched to In1
    gnd(r, ("U8", "32"), -1.1, 0)
    r.track("GND", "F", W, ("U8", "37"), ("U8", "38"))
    gnd(r, ("U8", "38"), -1.3, 0.15)
    gnd(r, ("U8", "41"), -1.1, 0)
    gnd(r, ("U8", "12"), 1.1, 0)
    gnd(r, ("U8", "14"), 1.1, 0)
    for x in (155.8, 160.0, 164.2):
        for y in (118.7, 122.9, 127.1, 131.3):
            r.via("GND", x, y)

    # RF: one straight 0.36 mm line along y 131.05, U8 pad 2 -> pi network (C25 / R19 / C24, shunt
    # pads sit on the line) -> bias-tee inductor L1 -> TVS D5 -> SMA centre pin
    RF = 0.36
    r.track("/GNSS_RF", "F", RF, ("U8", "2"), ("C25", "1"), ("R19", "2"))
    r.track("/GNSS_RF_ANT", "F", RF, ("R19", "1"), ("C24", "1"), ("L1", "1"), ("D5", "1"), ("J6", "1"))
    gnd(r, ("C25", "2"), 0, 0.85)
    gnd(r, ("C24", "2"), 0, 0.85)
    gnd(r, ("D5", "2"), 0, 0.85)
    # ground stitching both sides of the line (via edge >= 0.25 mm from the trace, like the fill)
    for x in (169.4, 172.9, 174.9, 176.4, 178.6):
        r.via("GND", x, 129.9)
    for x in (168.4, 170.4, 172.9, 175.0, 176.9, 178.6):
        r.via("GND", x, 132.2)

    # antenna supervisor (u-blox fig. 46): VCC_RF -> Q2 -> R18 (sense) -> L1
    A = 0.4
    r.track("/GNSS_VCC_RF", "F", A, ("U8", "7"), (169.8, 125.55), ("Q2", "2"))
    r.track("/GNSS_VCC_RF", "F", A, ("Q2", "2"), (170.2, 124.5), (169.55, 123.85), (169.55, 121.5), (170.02, 121.03), ("R24", "1"))
    # Q2 drain feeds R25 (sense divider) and R18 (current sense)
    r.track("Net-(Q2-D)", "F", A, ("Q2", "3"), (172.7, 123.45), (173.15, 122.91), ("R25", "1"))
    r.track("Net-(Q2-D)", "F", A, ("R25", "1"), (174.2, 122.3), (175.04, 121.46), ("R18", "1"))
    # sense divider R25 / R26 into the op-amp + input
    r.track("Net-(U10-+)", "F", 0.2, ("R25", "2"), (175.05, 124.56), ("U10", "3"))
    r.track("Net-(U10-+)", "F", 0.2, ("R25", "2"), ("R26", "1"))
    gnd(r, ("R26", "2"), -0.8, 0)
    # ANT_SHORT node: U8 pad 6 -> op-amp - input -> under U10 -> spine at x 181.2 (R18, C20, L1)
    r.track("ANT_SHORT", "F", A, ("U8", "6"), (169.2, 126.65), (169.7, 127.15), (173.6, 127.15), (174.19, 127.74), ("U10", "4"))
    r.track("ANT_SHORT", "F", A, ("U10", "4"), (175.05, 128.85), (178.78, 128.85), ("L1", "2"))
    r.track("ANT_SHORT", "F", A, ("L1", "2"), (181.2, 128.87), (181.2, 126.78), ("C20", "1"),
            (181.2, 124.38), (181.2, 121.6), ("R18", "2"))
    gnd(r, ("C20", "2"), 0.9, 0)
    # op-amp supply and ground
    r.track("+3.3VA", "F", 0.3, ("U10", "5"), (177.6, 127.74), ("C28", "1"))
    pwr(r, "+3.3VA", ("C28", "1"), 0, -1.1, w=0.3)
    # (C28 ground to the RF fence via below it, keeping B.Cu at x 165-166 free for the Qwiic lanes)
    r.track("GND", "F", 0.3, ("C28", "2"), (179.4, 126.6), (179.4, 125.6)); r.via("GND", 179.4, 125.6)   # (cluster coords: +14 mm)
    gnd(r, ("U10", "2"), 0, -1.06, w=0.3)
    # ANT_DET: op-amp output back to U8 pad 4 on B.Cu (the F side is full of the supervisor)
    r.path("ANT_DET", 0.2, "F", [("U10", "1"), (176.95, 124.6), (177.9, 124.6)],
           "B", [(177.9, 124.6), (176.8, 123.5), (170.0, 123.5), (168.6, 124.9), (168.6, 128.85)], "F", [(168.6, 128.85), ("U8", "4")])
    r.off = (0.0, 0.0)
    # JP1 lies just above R24 / Q2 (absolute coordinates from here): pin 1 R27 pull-down, 2 Q2 gate, 3 ANT_OFF
    # Q2 gate: up beside R24 and 45 deg into the JP1 centre pin, all on F.Cu (B.Cu below JP1 carries the Qwiic I2C)
    r.track("ANT_GATE", "F", 0.2, ("Q2", "1"), (157.6, 122.75), (157.6, 120.0), (161.06, 116.54), ("JP1", "2"))
    # R24 (gate pull-up when the MCU drives it) 45 deg up into JP1 pin 3
    r.track("ANT_OFF", "F", 0.2, ("R24", "2"), (156.4, 118.4), (158.52, 116.28), ("JP1", "3"))
    # R27 pull-down beside the jumper, to pin 1
    r.track("Net-(JP1-A)", "F", 0.2, ("R27", "1"), (165.77, 115.6), ("JP1", "1"))
    gnd(r, ("R27", "2"), 0.9, 0)

def render(b_path, name, layers):
    svg = os.path.join(OUT, name + ".svg")
    png = os.path.join(OUT, name + ".png")
    subprocess.run([CLI, "pcb", "export", "svg", "--mode-single", "--exclude-drawing-sheet", "--fit-page-to-board",
                    "--layers", layers, "-o", svg, b_path], check=True, capture_output=True)
    subprocess.run(["rsvg-convert", "-w", "3600", "-b", "white", "-o", png, svg], check=True)
    return png


def route_io(r):
    """Module signals to the receiver, buzzer driver, sync header and click button.
    Right-column pins leave on F.Cu and drop to B.Cu east of the USB pair; under U8 the B.Cu lanes
    run between the ground-via rows and turn down into the test-loop row, while U8's bottom pads
    reach the same loops with short F.Cu stubs."""
    w = 0.2
    # GNSS_TX: F.Cu to TP8, TP8 to U8 pad 42 on B.Cu
    r.track("GNSS_TX", "F", w, ("U1", "20"), (131.6, 129.55), (132.6, 130.55), (132.6, 137.3), ("TP8", "1"))
    r.track("GNSS_TX", "F", w, ("U8", "42"), (139.4, 136.35)); r.via("GNSS_TX", 139.4, 136.35)
    r.track("GNSS_TX", "B", w, ("TP8", "1"), (134.9, 137.0), (138.75, 137.0), (139.4, 136.35))
    # GNSS_RX: F.Cu round TP4 to TP9; pad 43 down to TP9
    r.track("GNSS_RX", "F", w, ("U1", "21"), (136.0, 128.7), (136.4, 129.1), (136.4, 137.0), ("TP9", "1"))
    r.track("GNSS_RX", "F", w, ("U8", "43"), (140.5, 137.0), ("TP9", "1"))
    # GNSS_RST: B.Cu lane under the receiver's lower via row, down into TP11; pad 49 along the row
    r.path("GNSS_RST", w, "F", [("U1", "19"), (130.6, 130.4)],
           "B", [(130.6, 130.4), (139.8, 130.4), (140.3, 130.9), (140.3, 137.0), ("TP11", "1")])
    r.track("GNSS_RST", "F", w, ("U8", "49"), (147.1, 136.2), (141.8, 136.2), (141.3, 136.7), ("TP11", "1"))
    r.track("/GNSS_SAFEBOOT", "F", w, ("U8", "50"), (148.2, 136.9), (144.9, 136.9), ("TP12", "1"))
    # GNSS_EXTINT: via short of C21, B.Cu lane between via rows, down into TP13
    r.path("GNSS_EXTINT", w, "F", [("U1", "22"), (133.9, 127.85)],
           "B", [(133.9, 127.85), (147.6, 127.85), (148.1, 128.35), (148.1, 137.0), ("TP13", "1")])
    r.track("GNSS_EXTINT", "F", w, ("U8", "51"), (149.3, 137.4), ("TP13", "1"))
    # GNSS_PPS: via short of C22, B.Cu lane across, down into TP10; pad 53 straight down to it
    r.path("GNSS_PPS", w, "F", [("U1", "25"), (133.9, 125.3)],
           "B", [(133.9, 125.3), (134.6, 124.6), (150.5, 124.6), (151.0, 125.1), ("TP10", "1")])
    r.track("GNSS_PPS", "F", w, ("U8", "53"), (151.5, 137.0), ("TP10", "1"))
    # pad 48 to the ground via between the centre pads
    r.track("GND", "F", 0.3, ("U8", "48"), (146.0, 131.3))
    # ANT_OFF: B.Cu lane across, up the receiver's right side to R24
    r.path("ANT_OFF", w, "F", [("U1", "27"), (133.0, 123.6)],
           "B", [(133.0, 123.6), (153.0, 123.6), (153.0, 119.55), (153.6, 118.95), (155.85, 118.95), (156.4, 118.4)])
    r.via("ANT_OFF", 156.4, 118.4)        # on the R24 -> JP1 track
    # RTK_STAT up to its loop above the receiver
    r.track("Net-(U8-RTK_STAT)", "F", w, ("U8", "20"), (147.1, 114.0), (146.6, 113.5), (138.3, 113.5), (135.5, 116.3), ("TP7", "1"))

    # buzzer: BUZZER on B.Cu over the top lane, east under the buzzer and 45 deg down into R20;
    # base R20 -> Q1 -> R22 (pull-down); collector straight down to R21 and 45 deg up into the buzzer - pad
    r.path("BUZZER", w, "F", [("U1", "26"), (130.0, 124.45)],
           "B", [(130.0, 124.45), (130.0, 120.8), (130.6, 120.2), (139.4, 120.2), (140.0, 119.6), (140.0, 114.0),
                 (140.6, 113.4), (169.81, 113.4), (172.11, 115.7)],
           "F", [(172.11, 115.7), ("R20", "1")])
    r.track("Net-(Q1-B)", "F", w, ("Q1", "1"), ("R20", "2"))
    r.track("Net-(Q1-B)", "F", w, ("Q1", "1"), (172.4, 111.55), (173.9, 113.05), ("R22", "1"))
    gnd(r, ("R22", "2"), 0, 0.95)
    gnd(r, ("Q1", "2"), 0, -0.95)
    r.track("Net-(BZ1--)", "F", 0.3, ("Q1", "3"), ("R21", "2"))
    r.track("Net-(BZ1--)", "F", 0.3, ("Q1", "3"), (169.3, 110.6), (167.89, 109.19), ("BZ1", "2"))
    pwr(r, "+3V3", ("R21", "1"), 0, 0.95)
    pwr(r, "+3V3", ("BZ1", "1"), 0, 2.7)

    # sync header J4 sits right under the module's sync pins: four B.Cu lanes straight down, each
    # stepping right at 45 deg onto its pin (right-hand lane steps first so none cross)
    r.path("SYNC_IN", w, "F", [("U1", "14"), (117.9, 135.2)], "B", [(117.9, 135.2), (117.9, 146.6), (120.6, 149.3), ("J4", "4")])
    r.path("SYNC_OUT", w, "F", [("U1", "15"), (118.75, 136.0)], "B", [(118.75, 136.0), (118.75, 140.0), (123.1, 144.35), ("J4", "3")])
    r.path("IO12", w, "F", [("U1", "16"), (121.95, 132.95)], "B", [(121.95, 132.95), (121.95, 142.2), (125.6, 145.85), ("J4", "2")])
    r.path("IO13", w, "F", [("U1", "17"), (124.0, 132.1)], "B", [(124.0, 132.1), (124.0, 143.4), (128.1, 147.5), ("J4", "1")])

    # CLICK: B.Cu down beside the sync lanes, east under the USB pair, 45 deg to a via beside the button,
    # F.Cu into the button; across it to C12 / R10 in the gap before the USB-C
    r.path("/CLICK", w, "F", [("U1", "18"), (125.5, 131.25)],
           "B", [(125.5, 131.25), (125.5, 143.2), (136.1, 143.2), (139.6, 146.7)],
           "F", [(139.6, 146.7), (139.6, 148.02), ("SW3", "1", 0)])
    r.track("/CLICK", "F", w, ("SW3", "1", 0), ("SW3", "1", 1))
    r.track("/CLICK", "F", w, (147.6, 148.72), ("C12", "1"), ("R10", "2"))
    r.track("GND", "F", 0.3, ("C12", "2"), (147.2, 145.975))          # into R1's ground pad
    pwr(r, "+3V3", ("R10", "1"), -0.95, 0)
    # test loop: F.Cu up into the case-button socket's CLICK pin
    r.track("/CLICK", "F", w, ("TP25", "1"), (162.9, 144.7), (166.3, 141.3), ("J7", "1"))
    gnd(r, ("SW3", "2"), 1.0, 0)
    # on to the case-button socket: via beside the button, B.Cu along the bottom edge under the USB-C
    r.path("/CLICK", w, "F", [("SW3", "1", 1), (147.6, 148.72)],
           "B", [(147.6, 148.72), (148.8, 149.92), (148.8, 152.65), (149.4, 153.25), (165.4, 153.25),
                 (166.8, 151.85), (166.8, 143.0), (168.5, 141.3), ("J7", "1")])

    # second contacts of the reset / boot switches
    r.track("BOOT", "F", w, ("SW2", "1", 0), ("SW2", "1", 1))
    r.track("EN", "F", w, ("SW1", "1", 0), ("SW1", "1", 1))
    # R5 (DNP 0R) to the two In2 planes either side of the split
    pwr(r, "+3V3", ("R5", "1"), 0.23, 1.2)
    pwr(r, "+3.3VA", ("R5", "2"), 1.27, 0)


ROUTES = [route_esp32_power, route_ldo, route_usb, route_mcu_ctrl, route_sensors, route_gnss, route_io]


def fill_and_save(b):
    pcbnew.SaveBoard(os.path.join(OUT, "view.kicad_pcb"), b)      # unfilled copy for track review
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    pcbnew.SaveBoard(PCB, b)
    # SaveBoard rewrites the .kicad_pro: re-apply the one DRC check we deliberately ignore. silk.py trims
    # footprint silk at pads / the edge, so board footprints intentionally differ from their library copies.
    import json
    pro = os.path.splitext(PCB)[0] + ".kicad_pro"
    d = json.load(open(pro))
    d["board"]["design_settings"]["rule_severities"]["lib_footprint_mismatch"] = "ignore"
    d["board"]["design_settings"]["rules"]["min_text_height"] = 0.6      # small DNP labels (silk.TINY)
    open(pro, "w").write(json.dumps(d, indent=2) + "\n")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    b, fps, netinfo, comps, nets = build()
    fill_and_save(b)
    print("saved", PCB, len(fps), "footprints")
    print(render(PCB, "pcb_place", "Edge.Cuts,F.Courtyard,F.Fab,F.Cu,User.Drawings"))
