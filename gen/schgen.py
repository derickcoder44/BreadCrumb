"""Tiny KiCad 9 schematic generator for the GPS-Clicker project.

Usage (see gen/example_sheet.py):
    from schgen import Sheet
    s = Sheet("power", title="USB-C input and power", paper="A4")
    s.place("Device:R", "R1", "5.1k", "Resistor_SMD:R_0603_1608Metric", 100, 80)
    x, y = s.pin("R1", "1")
    s.wire((x, y), (x, y - 5.08))
    s.power("GND", x, y + 7.62)
    s.glabel("USB_DP", 120, 80, angle=0, shape="bidirectional")
    s.save()

Coordinates are schematic millimetres (y grows downward). Keep everything on the
1.27 mm grid; snap() helps. Symbol rotation is counter-clockwise on screen.
"""
import math
import os
import re
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(HERE)
PROJECT = "GPS-Clicker"
ROOT_UUID = "359c6d75-b662-44a3-b04a-a177747c159f"
FLAT_REF = os.path.join(HERE, "flat_reference.kicad_sch")
KICAD_SYMS = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols"
NS = uuid.UUID("6f0e3c1a-0000-4000-8000-000000000001")

# sheet name -> (file name, page number, #PWR numbering base)
SHEETS = {
    "power": ("power.kicad_sch", 2, 100),
    "mcu": ("mcu.kicad_sch", 3, 200),
    "gnss": ("gnss.kicad_sch", 4, 300),
    "sensors": ("sensors.kicad_sch", 5, 400),
}


def sheet_uuid(name):
    return str(uuid.uuid5(NS, "sheet-symbol-" + name))


def file_uuid(name):
    return str(uuid.uuid5(NS, "sheet-file-" + name))


def snap(v, grid=1.27):
    return round(round(v / grid) * grid, 4)


def _fmt(v):
    s = ("%.4f" % v).rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


# ---------------------------------------------------------------- s-expr helpers
def _match_paren(text, start):
    """Index just past the paren that closes the one at text[start]."""
    depth = 0
    i = start
    in_str = False
    while i < len(text):
        c = text[i]
        if in_str:
            if c == "\\":
                i += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ValueError("unbalanced parens")


def _parse(text):
    """Parse an s-expression into nested lists; quoted strings lose their quotes."""
    tokens = re.findall(r'\(|\)|"(?:\\.|[^"\\])*"|[^\s()]+', text)
    pos = 0

    def rec():
        nonlocal pos
        out = []
        while pos < len(tokens):
            t = tokens[pos]
            pos += 1
            if t == "(":
                out.append(rec())
            elif t == ")":
                return out
            elif t.startswith('"'):
                out.append(t[1:-1].replace('\\"', '"').replace("\\\\", "\\"))
            else:
                out.append(t)
        return out

    return rec()[0]


def _find_symbol_text(text, name, indent_hint=None):
    m = re.search(r'\(symbol\s+' + re.escape(_q(name)) + r'[\s)]', text)
    if not m:
        return None
    return text[m.start():_match_paren(text, m.start())]


_lib_cache = {}


def lib_symbol_text(lib_id):
    """Return the embedded-library text '(symbol "Lib:Name" ...)' for lib_id."""
    if lib_id in _lib_cache:
        return _lib_cache[lib_id]
    txt = None
    if os.path.exists(FLAT_REF):
        flat = open(FLAT_REF).read()
        a = flat.index("(lib_symbols")
        libs = flat[a:_match_paren(flat, a)]
        txt = _find_symbol_text(libs, lib_id)
    if txt is None:
        lib, name = lib_id.split(":", 1)
        path = os.path.join(KICAD_SYMS, lib + ".kicad_sym")
        if not os.path.exists(path):
            path = os.path.join(PROJECT_DIR, lib + ".kicad_sym")
        src = open(path).read()
        raw = _find_symbol_text(src, name)
        if raw is None:
            raise KeyError("symbol not found: " + lib_id)
        if "(extends" in raw:
            raise ValueError(lib_id + " is a derived symbol; not supported")
        txt = raw.replace("(symbol " + _q(name), "(symbol " + _q(lib_id), 1)
    _lib_cache[lib_id] = txt
    return txt


def lib_pins(lib_id):
    """{pin number: (x, y, angle, name, etype)} in library coordinates (y up)."""
    tree = _parse(lib_symbol_text(lib_id))
    pins = {}

    def walk(node):
        for it in node:
            if isinstance(it, list) and it:
                if it[0] == "pin" and len(it) > 3 and isinstance(it[1], str):
                    at = next(x for x in it if isinstance(x, list) and x[0] == "at")
                    nm = next(x for x in it if isinstance(x, list) and x[0] == "name")
                    nu = next(x for x in it if isinstance(x, list) and x[0] == "number")
                    ang = float(at[3]) if len(at) > 3 else 0.0
                    pins[nu[1]] = (float(at[1]), float(at[2]), ang, nm[1], it[1])
                else:
                    walk(it)

    walk(tree)
    return pins


def _rot(px, py, angle):
    """Library offset (y up) -> schematic offset (y down) for a CCW screen rotation."""
    x, y = px, -py
    a = math.radians(angle)
    c, s = round(math.cos(a)), round(math.sin(a))
    return (x * c + y * s, -x * s + y * c)


# ---------------------------------------------------------------- sheet builder
SIDE_DX, SIDE_JUST = -3.81, "right"


class Sheet:
    def __init__(self, name, title="", paper="A4"):
        if name not in SHEETS and name != "root":
            raise KeyError("unknown sheet " + name)
        self.name = name
        self.title = title
        self.paper = paper
        self.items = []
        self.symbols = {}      # ref -> (lib_id, x, y, angle)
        self.used_libs = []
        self.wires = []        # ((x1,y1),(x2,y2))
        self.conn_points = []  # pin / label anchor points, for junction detection
        self._n = 0
        self._pwr = SHEETS[name][2] if name in SHEETS else 900
        self.fuuid = ROOT_UUID if name == "root" else file_uuid(name)

    # -- internals
    def _uuid(self):
        self._n += 1
        return str(uuid.uuid5(NS, "%s-%d" % (self.name, self._n)))

    def _use(self, lib_id):
        if lib_id not in self.used_libs:
            lib_symbol_text(lib_id)
            self.used_libs.append(lib_id)

    def _paths(self, ref, unit=1):
        out = '(path "/%s" (reference %s) (unit %d))' % (self.fuuid, _q(ref), unit)
        if self.name in SHEETS:
            out += ' (path "/%s/%s" (reference %s) (unit %d))' % (
                ROOT_UUID, sheet_uuid(self.name), _q(ref), unit)
        return out

    # -- placing parts
    def place(self, lib_id, ref, value, footprint, x, y, angle=0, dnp=False,
              ref_at=None, val_at=None, show_value=True, in_bom=True):
        """Place a symbol. ref_at / val_at are (dx, dy) or (dx, dy, justify)
        offsets from the symbol origin for the Reference and Value text
        (justify: 'left' | 'right' | 'center')."""
        if ref in self.symbols:
            raise ValueError("duplicate reference " + ref)
        x, y = snap(x), snap(y)
        self._use(lib_id)
        pins = lib_pins(lib_id)
        self.symbols[ref] = (lib_id, x, y, angle)
        for num, (px, py, _a, _n, _t) in pins.items():
            dx, dy = _rot(px, py, angle)
            self.conn_points.append((round(x + dx, 4), round(y + dy, 4)))

        def prop(name, val, off, hide=False):
            off = off or (0, 0)
            just = off[2] if len(off) > 2 else "left"
            jtxt = "" if just == "center" else " (justify %s)" % just
            h = " (hide yes)" if hide else ""
            return ('(property %s %s (at %s %s 0) (effects (font (size 1.27 1.27))%s%s))'
                    % (_q(name), _q(val), _fmt(x + off[0]), _fmt(y + off[1]), jtxt, h))

        ref_at = ref_at or (2.54, -1.27)
        val_at = val_at or (2.54, 1.27)
        pin_txt = " ".join('(pin %s (uuid %s))' % (_q(n), _q(self._uuid())) for n in pins)
        self.items.append(
            '(symbol (lib_id %s) (at %s %s %d) (unit 1) (exclude_from_sim no) '
            '(in_bom %s) (on_board yes) (dnp %s) (uuid %s)\n    %s\n    %s\n    %s\n    %s\n    %s\n'
            '    (instances (project %s %s)))'
            % (_q(lib_id), _fmt(x), _fmt(y), angle, "yes" if in_bom else "no",
               "yes" if dnp else "no", _q(self._uuid()),
               prop("Reference", ref, ref_at),
               prop("Value", value, val_at, hide=not show_value),
               prop("Footprint", footprint or "", (0, 0), hide=True),
               prop("Datasheet", "~", (0, 0), hide=True),
               pin_txt, _q(PROJECT), self._paths(ref)))
        return self

    def pin(self, ref, pin):
        """Schematic (x, y) of a pin's connection point. pin = number or name."""
        lib_id, x, y, angle = self.symbols[ref]
        pins = lib_pins(lib_id)
        key = str(pin)
        if key not in pins:
            matches = [n for n, p in pins.items() if p[3] == key]
            if len(matches) != 1:
                raise KeyError("%s: pin %s not found or ambiguous (%s)" % (ref, pin, matches))
            key = matches[0]
        dx, dy = _rot(pins[key][0], pins[key][1], angle)
        return (round(x + dx, 4), round(y + dy, 4))

    def pins(self, ref):
        """{number: (x, y, name)} for every pin of a placed part."""
        lib_id = self.symbols[ref][0]
        return {n: self.pin(ref, n) + (p[3],) for n, p in lib_pins(lib_id).items()}

    def power(self, net, x, y, angle=0):
        """Power symbol (power:GND, power:+3V3, power:+5V, power:VBUS,
        power:+3.3VA, power:PWR_FLAG ...) with its pin at (x, y)."""
        lib_id = "power:" + net
        self._pwr += 1
        ref = ("#FLG%04d" if net == "PWR_FLAG" else "#PWR%04d") % self._pwr
        x, y = snap(x), snap(y)
        self._use(lib_id)
        self.conn_points.append((x, y))
        down = net.startswith("GND")
        voff = (0, 3.81 if down else -3.81)
        dx, dy = _rot(voff[0], -voff[1], angle)
        vang, vjust = 0, ""
        if angle in (90, 270):
            # sideways symbol: keep the name horizontal, beside the tip
            # (left-pointing symbols only; KiCad turns fields with the symbol)
            dx, dy, vang, vjust = SIDE_DX, 0, 90, " (justify %s)" % ("left" if angle == 90 else "right")
        pins = lib_pins(lib_id)
        pin_txt = " ".join('(pin %s (uuid %s))' % (_q(n), _q(self._uuid())) for n in pins)
        self.items.append(
            '(symbol (lib_id %s) (at %s %s %d) (unit 1) (exclude_from_sim no) (in_bom yes) '
            '(on_board yes) (dnp no) (uuid %s)\n'
            '    (property "Reference" %s (at %s %s 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            '    (property "Value" %s (at %s %s %d) (effects (font (size 1.27 1.27))%s))\n'
            '    (property "Footprint" "" (at %s %s 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            '    (property "Datasheet" "" (at %s %s 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            '    %s\n    (instances (project %s %s)))'
            % (_q(lib_id), _fmt(x), _fmt(y), angle, _q(self._uuid()), _q(ref), _fmt(x), _fmt(y),
               _q(net), _fmt(x + dx), _fmt(y + dy), vang, vjust, _fmt(x), _fmt(y), _fmt(x), _fmt(y),
               pin_txt, _q(PROJECT), self._paths(ref)))
        return self

    # -- wiring
    def wire(self, *pts):
        """Polyline of wire segments through the given (x, y) points. Segments must be
        horizontal or vertical. Wires are split automatically wherever another wire end,
        a pin or a label touches them, and junction dots are added where needed."""
        pts = [(snap(p[0]), snap(p[1])) for p in pts]
        for a, b in zip(pts, pts[1:]):
            if a == b:
                continue
            if a[0] != b[0] and a[1] != b[1]:
                raise ValueError("diagonal wire %s -> %s; use horizontal/vertical segments" % (a, b))
            self.wires.append((a, b))
        return self

    def label(self, name, x, y, angle=0):
        """Sheet-local net label anchored at (x, y); the anchor must touch a wire or pin."""
        x, y = snap(x), snap(y)
        self.conn_points.append((x, y))
        just = "left bottom" if angle in (0, 90) else "right bottom"
        self.items.append('(label %s (at %s %s %d) (effects (font (size 1.27 1.27)) (justify %s)) (uuid %s))'
                          % (_q(name), _fmt(x), _fmt(y), angle, just, _q(self._uuid())))
        return self

    def glabel(self, name, x, y, angle=0, shape="bidirectional"):
        """Global label (connects across sheets by name). angle 0: text extends to
        the right of the anchor; 180: to the left; 90: up; 270: down."""
        x, y = snap(x), snap(y)
        self.conn_points.append((x, y))
        just = "left" if angle in (0, 90) else "right"
        self.items.append(
            '(global_label %s (shape %s) (at %s %s %d) (effects (font (size 1.27 1.27)) (justify %s)) (uuid %s)\n'
            '    (property "Intersheetrefs" "${INTERSHEET_REFS}" (at %s %s 0) '
            '(effects (font (size 1.27 1.27)) (hide yes))))'
            % (_q(name), shape, _fmt(x), _fmt(y), angle, just, _q(self._uuid()), _fmt(x), _fmt(y)))
        return self

    def nc(self, ref, pin):
        """No-connect flag on a pin."""
        lib_id, _x, _y, angle = self.symbols[ref]
        pins = lib_pins(lib_id)
        key = str(pin)
        if key not in pins:
            key = [n for n, p in pins.items() if p[3] == key][0]
        x, y = self.pin(ref, pin)
        a = math.radians(pins[key][2])
        dx, dy = _rot(-2.54 * round(math.cos(a)), -2.54 * round(math.sin(a)), angle)
        ex, ey = round(x + dx, 4), round(y + dy, 4)
        self.wire((x, y), (ex, ey))
        self.items.append('(no_connect (at %s %s) (uuid %s))' % (_fmt(ex), _fmt(ey), _q(self._uuid())))
        return self

    # -- annotation graphics
    def text(self, txt, x, y, size=1.5, bold=False):
        b = " (bold yes)" if bold else ""
        self.items.append('(text %s (exclude_from_sim no) (at %s %s 0) (effects (font (size %s %s)%s) '
                          '(justify left bottom)) (uuid %s))'
                          % (_q(txt), _fmt(x), _fmt(y), _fmt(size), _fmt(size), b, _q(self._uuid())))
        return self

    def box(self, x1, y1, x2, y2, title=None):
        """Dashed outline around a functional block, with an optional heading."""
        self.items.append('(rectangle (start %s %s) (end %s %s) (stroke (width 0) (type dash)) '
                          '(fill (type none)) (uuid %s))'
                          % (_fmt(x1), _fmt(y1), _fmt(x2), _fmt(y2), _q(self._uuid())))
        if title:
            self.text(title, x1 + 1.27, y1 + 4.0, size=2.0, bold=True)
        return self

    def raw(self, sexpr):
        self.items.append(sexpr)
        return self

    # -- output
    def _split_wires(self):
        """Split every wire at points (wire ends, pins, labels) lying in its interior."""
        pts = set(self.conn_points)
        for a, b in self.wires:
            pts.add(a); pts.add(b)
        out = []
        for a, b in self.wires:
            if a[0] == b[0]:
                mid = sorted(p for p in pts if p[0] == a[0] and min(a[1], b[1]) < p[1] < max(a[1], b[1]))
            else:
                mid = sorted(p for p in pts if p[1] == a[1] and min(a[0], b[0]) < p[0] < max(a[0], b[0]))
            chain = sorted([a, b] + mid)
            out.extend(zip(chain, chain[1:]))
        return sorted(set(out))

    def _junctions(self, wires):
        count = {}
        for a, b in wires:
            count[a] = count.get(a, 0) + 1
            count[b] = count.get(b, 0) + 1
        for p in self.conn_points:
            if p in count:
                count[p] += 1
        return sorted(p for p, n in count.items() if n >= 3)

    def save(self, path=None):
        if path is None:
            if self.name in SHEETS:
                os.makedirs(os.path.join(HERE, "out", "parts"), exist_ok=True)
                path = os.path.join(HERE, "out", "parts", SHEETS[self.name][0])
            else:
                path = os.path.join(PROJECT_DIR, PROJECT + ".kicad_sch")
        libs = "\n".join("    " + lib_symbol_text(l) for l in self.used_libs)
        wires = self._split_wires()
        wtxt = ['(wire (pts (xy %s %s) (xy %s %s)) (stroke (width 0) (type default)) (uuid %s))'
                % (_fmt(a[0]), _fmt(a[1]), _fmt(b[0]), _fmt(b[1]), _q(self._uuid())) for a, b in wires]
        juncs = ['(junction (at %s %s) (diameter 0) (color 0 0 0 0) (uuid %s))'
                 % (_fmt(p[0]), _fmt(p[1]), _q(self._uuid())) for p in self._junctions(wires)]
        body = "\n  ".join(self.items + wtxt + juncs)
        page = SHEETS[self.name][1] if self.name in SHEETS else 1
        out = ('(kicad_sch (version 20250114) (generator "eeschema") (generator_version "9.0")\n'
               '  (uuid %s)\n  (paper %s)\n  (title_block (title %s) (rev "A") (comment 1 "GPS-Clicker"))\n'
               '  (lib_symbols\n%s\n  )\n  %s\n'
               '  (sheet_instances (path "/" (page "%d")))\n  (embedded_fonts no)\n)\n'
               % (_q(self.fuuid), _q(self.paper), _q(self.title), libs, body, page))
        with open(path, "w") as f:
            f.write(out)
        return path
