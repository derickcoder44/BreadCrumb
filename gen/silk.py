"""Top silkscreen for GPS-Clicker, applied by pcbgen.build() via silk.apply(b, fps).

Nothing here knows where a part is: every label is placed by searching around the part's
pads / body at run time, so placement and routing can change freely.

What it does, in order:
  1. Footprint silk clean-up (board copy only): lines are clipped where they would touch a
     mask opening or run past the board edge; rectangles become lines first; circles and
     polygons that hit a pad are dropped.
  2. Reference designators: every silk ref is hidden (the F.Fab ${REFERENCE} text carries it
     for the assembly drawing; one is added where a footprint has none).  Values stay on F.Fab.
  3. Labels, most important first, each placed by a small search (never over pads, holes,
     other silk or text, inside the board, out of the ESP32 antenna strip):
       connector pin names + pin-1 marks, connector function labels, button names,
       the antenna-power jumper legend, test-loop signal names (one aligned line per row
       of loops, with a shared row label), polarity marks, the board title, and finally the
       references of the larger parts where they fit legibly next to their part.
"""
import math
import os
import re

import pcbnew

FM, TM = pcbnew.FromMM, pcbnew.ToMM
SILK = pcbnew.F_SilkS

# text styles: (width, height, stroke) in mm
LABEL = (0.8, 0.8, 0.12)        # pin names, test-loop names, refs
NARROW = (0.7, 0.8, 0.12)      # condensed, for tight pin rows
NARROWER = (0.6, 0.8, 0.12)
TINY = (0.6, 0.6, 0.1)         # DNP labels: small but still printable (0.1 mm stroke)
FUNC = (1.0, 1.0, 0.15)         # connector / button function labels
TITLE = (1.6, 1.6, 0.25)
REV = (1.0, 1.0, 0.15)

CL_PAD = 0.15       # text / marks to mask openings
CL_SILK = 0.15      # text to other silk lines
CL_TEXT = 0.25      # text to text
CL_EDGE = 0.3       # anything new to the board edge
CL_FPSILK = 0.08    # footprint silk lines to mask openings (after clipping)
CL_FPEDGE = 0.25    # footprint silk lines to the board edge
ANT_X = 105.0       # ESP32 antenna keep-out strip: no new silk left of this
BODY_W = 3.0        # cost per mm^2 of label sitting on a part body (hidden after assembly)


# ------------------------------------------------------------------ geometry helpers (mm)
def rect_dist(a, b):
    dx = max(0.0, a[0] - b[2], b[0] - a[2])
    dy = max(0.0, a[1] - b[3], b[1] - a[3])
    return math.hypot(dx, dy)


def rect_overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def pt_seg_dist(p, a, b):
    vx, vy = b[0] - a[0], b[1] - a[1]
    L = vx * vx + vy * vy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / L))
    return math.hypot(p[0] - a[0] - t * vx, p[1] - a[1] - t * vy)


def clip_param(a, b, r):
    """Liang-Barsky: parameter interval (t0, t1) of segment a->b inside rect r, or None."""
    t0, t1 = 0.0, 1.0
    dx, dy = b[0] - a[0], b[1] - a[1]
    for p, q in ((-dx, a[0] - r[0]), (dx, r[2] - a[0]), (-dy, a[1] - r[1]), (dy, r[3] - a[1])):
        if p == 0:
            if q < 0:
                return None
        else:
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
    return (t0, t1) if t0 < t1 else None


def seg_rect_dist(a, b, r):
    if clip_param(a, b, r):
        return 0.0
    corners = ((r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3]))
    d = min(pt_seg_dist(c, a, b) for c in corners)
    for p in (a, b):
        d = min(d, rect_dist((p[0], p[1], p[0], p[1]), r))
    return d


def grow(r, d):
    return (r[0] - d, r[1] - d, r[2] + d, r[3] + d)


def union(rs):
    rs = list(rs)
    return (min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs))


def box(bb):
    return (TM(bb.GetLeft()), TM(bb.GetTop()), TM(bb.GetRight()), TM(bb.GetBottom()))


def xy(v):
    return (TM(v.x), TM(v.y))


def V(x, y):
    return pcbnew.VECTOR2I(FM(x), FM(y))


# ------------------------------------------------------------------ obstacle index
class Index:
    """Spatial hash of obstacles: ('pad', rect) ('seg', (a, b, halfwidth)) ('box', rect) ('text', rect)."""

    def __init__(self, cell=1.0):
        self.cell, self.g = cell, {}

    def _cells(self, r):
        c = self.cell
        for i in range(int(math.floor(r[0] / c)), int(math.floor(r[2] / c)) + 1):
            for j in range(int(math.floor(r[1] / c)), int(math.floor(r[3] / c)) + 1):
                yield (i, j)

    def add(self, kind, geom, bbox):
        obj = (kind, geom)
        for k in self._cells(grow(bbox, 0.5)):
            self.g.setdefault(k, []).append(obj)

    def near(self, r):
        seen = set()
        for k in self._cells(r):
            for o in self.g.get(k, ()):
                if id(o) not in seen:
                    seen.add(id(o))
                    yield o


class Board:
    def __init__(self, b, fps):
        self.b, self.fps = b, fps
        bb = b.GetBoardEdgesBoundingBox()
        self.edge = box(bb)
        self.rad = 0.0
        for d in b.GetDrawings():
            if d.GetLayer() == pcbnew.Edge_Cuts and d.GetShape() == pcbnew.SHAPE_T_ARC:
                self.rad = max(self.rad, TM(d.GetRadius()))
        self.idx = Index()
        self.bodies = {}         # ref -> body rect (fab outline, else courtyard)
        self.padbox = {}         # ref -> union of its F-side pad rects
        self.pads = []           # (rect, ref)

    # ---- board outline
    def inside(self, r, m=CL_EDGE):
        x0, y0, x1, y1 = self.edge
        if r[0] < x0 + m or r[1] < y0 + m or r[2] > x1 - m or r[3] > y1 - m:
            return False
        R = self.rad
        if R > 0:
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                cx = x0 + R if sx < 0 else x1 - R
                cy = y0 + R if sy < 0 else y1 - R
                px = r[0] if sx < 0 else r[2]
                py = r[1] if sy < 0 else r[3]
                if (px - cx) * sx > 0 and (py - cy) * sy > 0 and math.hypot(px - cx, py - cy) > R - m:
                    return False
        return True

    # ---- hard constraint check for a new item with rect r
    def free(self, r, cl_pad=CL_PAD, cl_silk=CL_SILK, cl_text=CL_TEXT, edge=CL_EDGE):
        if r[0] < ANT_X or not self.inside(r, edge):
            return False
        q = grow(r, 1.0)
        for kind, g in self.idx.near(q):
            if kind == "pad":
                if rect_dist(r, g) < cl_pad:
                    return False
            elif kind == "seg":
                if seg_rect_dist(g[0], g[1], r) < g[2] + cl_silk:
                    return False
            elif kind == "box":
                if rect_dist(r, g) < cl_silk:
                    return False
            elif kind == "text":
                if rect_dist(r, g) < cl_text:
                    return False
        return True

    def body_cost(self, r, skip=()):
        a = 0.0
        for ref, bd in self.bodies.items():
            if ref not in skip:
                a += rect_overlap(r, bd)
        return a * BODY_W

    def nearest_other(self, r, ref, peers=""):
        """Distance from r to the closest pad box of any other footprint (whose ref starts with peers)."""
        d = 1e9
        for o, pb in self.padbox.items():
            if o != ref and pb is not None and o.startswith(peers):
                d = min(d, rect_dist(r, pb))
        return d


# ------------------------------------------------------------------ step 1: footprint silk clean-up
def seg_pieces(a, b, keep, cut_rects):
    """Pieces of segment a-b that lie inside rect `keep` and outside every rect in cut_rects."""
    iv = clip_param(a, b, keep)
    if not iv:
        return []
    spans = [iv]
    for r in cut_rects:
        c = clip_param(a, b, r)
        if not c:
            continue
        nxt = []
        for s0, s1 in spans:
            if c[1] <= s0 or c[0] >= s1:
                nxt.append((s0, s1))
                continue
            if c[0] > s0:
                nxt.append((s0, c[0]))
            if c[1] < s1:
                nxt.append((c[1], s1))
        spans = nxt
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    out = []
    for s0, s1 in spans:
        if (s1 - s0) * L >= 0.15:
            out.append(((a[0] + (b[0] - a[0]) * s0, a[1] + (b[1] - a[1]) * s0),
                        (a[0] + (b[0] - a[0]) * s1, a[1] + (b[1] - a[1]) * s1)))
    return out


def new_seg(parent, a, b, w):
    s = pcbnew.PCB_SHAPE(parent, pcbnew.SHAPE_T_SEGMENT)
    s.SetLayer(SILK)
    s.SetStart(V(*a))
    s.SetEnd(V(*b))
    s.SetWidth(FM(w))
    parent.Add(s)
    return s


def clean_fp_silk(B):
    pad_rects = [r for r, _, _ in B.pads]
    for ref, fp in B.fps.items():
        for g in list(fp.GraphicalItems()):
            if g.GetLayer() == SILK and g.GetClass() == "PCB_TEXT":
                # footprint marker text (e.g. a pin "1") that lands on any mask opening goes
                if any(rect_overlap(grow(box(g.GetBoundingBox()), CL_FPSILK), r) > 0 for r in pad_rects):
                    fp.Remove(g)
                continue
            if g.GetLayer() != SILK or g.GetClass() != "PCB_SHAPE":
                continue
            w = TM(g.GetWidth())
            st = g.GetShape()
            keep = grow(B.edge, -(CL_FPEDGE + w / 2))
            if st in (pcbnew.SHAPE_T_SEGMENT, pcbnew.SHAPE_T_RECT):
                if st == pcbnew.SHAPE_T_SEGMENT:
                    segs = [(xy(g.GetStart()), xy(g.GetEnd()))]
                else:
                    c = [xy(p) for p in g.GetRectCorners()]
                    segs = [(c[i], c[(i + 1) % 4]) for i in range(4)]
                cuts = [grow(r, CL_FPSILK + w / 2) for r in pad_rects]
                pieces = []
                for a, b in segs:
                    near = [r for r in cuts if seg_rect_dist(a, b, r) == 0.0]
                    pieces += seg_pieces(a, b, keep, near)
                if len(pieces) == len(segs) and all(p == q for p, q in zip(pieces, segs)):
                    continue
                fp.Remove(g)
                for a, b in pieces:
                    new_seg(fp, a, b, w)
            else:
                r = box(g.GetBoundingBox())
                hit = not (keep[0] <= r[0] and keep[1] <= r[1] and r[2] <= keep[2] and r[3] <= keep[3])
                if not hit:
                    hit = any(rect_overlap(grow(r, 0.2), p) > 0 and shape_hits(g, p, c) for p, _, c in B.pads)
                if hit:
                    fp.Remove(g)


def ring_segments(g, n=32):
    c = xy(g.GetCenter())
    R = TM(g.GetRadius())
    pts = [(c[0] + R * math.cos(2 * math.pi * i / n), c[1] + R * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]
    return list(zip(pts, pts[1:]))


def shape_hits(g, pad, circ=None):
    w = TM(g.GetWidth()) / 2
    if g.GetShape() == pcbnew.SHAPE_T_CIRCLE and not g.IsFilled():
        if circ:
            c, R = xy(g.GetCenter()), TM(g.GetRadius())
            return abs(math.hypot(c[0] - circ[0], c[1] - circ[1]) - R) < w + CL_FPSILK + circ[2]
        return any(seg_rect_dist(a, b, pad) < w + CL_FPSILK for a, b in ring_segments(g))
    return True


def index_silk(B, g):
    """Add one silk shape (footprint or board) to the obstacle index."""
    w = TM(g.GetWidth()) / 2
    st = g.GetShape()
    if st == pcbnew.SHAPE_T_SEGMENT:
        a, b = xy(g.GetStart()), xy(g.GetEnd())
        B.idx.add("seg", (a, b, w), grow(union([(a[0], a[1], a[0], a[1]), (b[0], b[1], b[0], b[1])]), w))
    elif st == pcbnew.SHAPE_T_CIRCLE and not g.IsFilled():
        for a, b in ring_segments(g):
            B.idx.add("seg", (a, b, w), grow(union([(a[0], a[1], a[0], a[1]), (b[0], b[1], b[0], b[1])]), w))
    elif st == pcbnew.SHAPE_T_RECT:
        c = [xy(p) for p in g.GetRectCorners()]
        for i in range(4):
            a, b = c[i], c[(i + 1) % 4]
            B.idx.add("seg", (a, b, w), grow(union([(a[0], a[1], a[0], a[1]), (b[0], b[1], b[0], b[1])]), w))
    else:
        r = box(g.GetBoundingBox())
        B.idx.add("box", r, r)


# ------------------------------------------------------------------ text helpers
_dims = {}


def text_dims(s, style, angle, hj):
    """Rect of the text strokes relative to the text position."""
    key = (s, style, angle, hj)
    if key not in _dims:
        t = make_text(None, s, style, (0, 0), angle, hj)
        _dims[key] = box(t.GetEffectiveTextShape().BBox())
    return _dims[key]


HJ = {"c": pcbnew.GR_TEXT_H_ALIGN_CENTER, "l": pcbnew.GR_TEXT_H_ALIGN_LEFT, "r": pcbnew.GR_TEXT_H_ALIGN_RIGHT}


def make_text(b, s, style, pos, angle=0, hj="c"):
    t = pcbnew.PCB_TEXT(b) if b is not None else pcbnew.PCB_TEXT(pcbnew.BOARD())
    t.SetText(s)
    t.SetLayer(SILK)
    t.SetTextSize(pcbnew.VECTOR2I(FM(style[0]), FM(style[1])))
    t.SetTextThickness(FM(style[2]))
    t.SetHorizJustify(HJ[hj])
    t.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
    t.SetTextAngleDegrees(angle)
    t.SetKeepUpright(True)
    t.SetPosition(V(*pos))
    return t


def snap(v, g=0.05):
    return round(v / g) * g


class Label:
    def __init__(self, s, style=LABEL, angle=0, hj="c"):
        self.s, self.style, self.angle, self.hj = s, style, angle, hj
        self.d = text_dims(s, style, angle, hj)

    def rect(self, pos):
        d = self.d
        return (pos[0] + d[0], pos[1] + d[1], pos[0] + d[2], pos[1] + d[3])

    def pos_for(self, side, anchor, gap, slide):
        """Text position whose rect sits `gap` outside `anchor` on `side`, shifted by `slide`."""
        d = self.d
        cx, cy = (anchor[0] + anchor[2]) / 2, (anchor[1] + anchor[3]) / 2
        mx, my = cx - (d[0] + d[2]) / 2, cy - (d[1] + d[3]) / 2     # pos that centres the rect
        if side == "S":
            return (snap(mx + slide), snap(anchor[3] + gap - d[1]))
        if side == "N":
            return (snap(mx + slide), snap(anchor[1] - gap - d[3]))
        if side == "E":
            return (snap(anchor[2] + gap - d[0]), snap(my + slide))
        if side == "W":
            return (snap(anchor[0] - gap - d[2]), snap(my + slide))
        if side == "C":
            return (snap(mx + slide), snap(my + gap))
        raise ValueError(side)


def commit(B, lab, pos):
    t = make_text(B.b, lab.s, lab.style, pos, lab.angle, lab.hj)
    B.b.Add(t)
    r = lab.rect(pos)
    B.idx.add("text", r, r)
    return r


def search(B, labs, anchor, sides="SNEW", side_pen=None, max_gap=2.5, slide_k=1.0, extra=0.6,
           owner=None, unambiguous=False, body_skip=(), min_gap=0.1, cl_text=CL_TEXT, peers=""):
    """Best (cost, label, pos, rect) for any label variant in `labs` around `anchor`."""
    side_pen = side_pen or {}
    cands = []
    for vi, lab in enumerate(labs):
        w, h = lab.d[2] - lab.d[0], lab.d[3] - lab.d[1]
        aw, ah = anchor[2] - anchor[0], anchor[3] - anchor[1]
        for side in sides:
            along = (aw + w) / 2 if side in "SN" else (ah + h) / 2
            smax = max(0.0, along * slide_k - 0.3) + extra
            n = int(smax / 0.1)
            for gi in range(int(round(min_gap / 0.1)), int(max_gap / 0.1) + 1):
                gap = gi * 0.1
                for si in range(-n, n + 1):
                    sl = si * 0.1
                    base = gap + 0.5 * abs(sl) + side_pen.get(side, 0.0) + 2.0 * vi + (0.5 if lab.angle else 0)
                    cands.append((base, vi, side, gap, sl))
    cands.sort()
    best = None
    for base, vi, side, gap, sl in cands:
        if best and base >= best[0]:
            break
        lab = labs[vi]
        pos = lab.pos_for(side, anchor, gap, sl)
        r = lab.rect(pos)
        if not B.free(r, cl_text=cl_text):
            continue
        if unambiguous and owner and B.nearest_other(r, owner, peers) <= rect_dist(r, B.padbox.get(owner) or anchor) + 0.1:
            continue
        cost = base + B.body_cost(r, body_skip)
        if not best or cost < best[0]:
            best = (cost, lab, pos, r)
    return best


def place(B, labs, anchor, **kw):
    if isinstance(labs, Label):
        labs = [labs]
    best = search(B, labs, anchor, **kw)
    if best:
        return commit(B, best[1], best[2])
    return None


def place_row(B, items, axis, sides, max_gap=2.5, side_pen=None, body_skip=(), angle=0, style=LABEL,
              partial=False, min_hit=2, stagger=False):
    """Place one aligned line of labels, one per anchor.  items: [(anchor_rect, text)].
    axis 'x': anchors along x, labels above (N) or below (S); 'y': anchors along y, labels E/W.
    Returns list of label rects, or None if the whole line cannot be placed."""
    side_pen = side_pen or {}
    best = None
    for side in sides:
        if angle == 0:
            hj = "c" if axis == "x" else ("l" if side == "E" else "r")
        else:
            hj = "r" if side == "S" else "l" if side == "N" else "c"
        labs = [Label(s, style, angle, hj) for _, s in items]
        # common edge: the anchors' extreme on that side
        if side == "S":
            edge = max(a[3] for a, _ in items)
        elif side == "N":
            edge = min(a[1] for a, _ in items)
        elif side == "E":
            edge = max(a[2] for a, _ in items)
        else:
            edge = min(a[0] for a, _ in items)
        for gi in range(1, int(max_gap / 0.1) + 1):
            gap = gi * 0.1
            cost = gap + side_pen.get(side, 0.0)
            if best and cost >= best[0]:
                break
            rects, poss, miss = [], [], []
            for i, ((a, _), lab) in enumerate(zip(items, labs)):
                aa = list(a)
                if side == "S": aa[3] = edge
                if side == "N": aa[1] = edge
                if side == "E": aa[2] = edge
                if side == "W": aa[0] = edge
                g2 = gap + ((lab.d[3] - lab.d[1]) + 0.35 if stagger and i % 2 else 0.0)
                pos = lab.pos_for(side, aa, g2, 0.0)
                r = lab.rect(pos)
                if not B.free(r) or any(rect_dist(r, o) < 0.3 for o in rects if o):
                    miss.append(i)
                    rects.append(None)
                    poss.append(None)
                    continue
                rects.append(r)
                poss.append(pos)
                cost += B.body_cost(r, body_skip)
            cost += 4.0 * len(miss)
            if len(miss) > (len(items) - min_hit if partial else 0):
                continue
            if not best or cost < best[0]:
                best = (cost, labs, poss)
    if not best:
        return (None, list(range(len(items)))) if partial else None
    out = [commit(B, lab, pos) if pos else None for lab, pos in zip(best[1], best[2])]
    if partial:
        return [r for r in out if r], [i for i, r in enumerate(out) if r is None]
    return out


def add_dot(B, c, d=0.5):
    s = pcbnew.PCB_SHAPE(B.b, pcbnew.SHAPE_T_CIRCLE)
    s.SetLayer(SILK)
    s.SetCenter(V(*c))
    s.SetEnd(V(c[0] + d / 2 - 0.05, c[1]))
    s.SetWidth(FM(0.1))
    s.SetFilled(True)
    B.b.Add(s)
    r = (c[0] - d / 2, c[1] - d / 2, c[0] + d / 2, c[1] + d / 2)
    B.idx.add("box", r, r)
    return r


def place_dot(B, pad_rect, toward=None, d=0.5, max_gap=1.0):
    """Filled dot beside a pad; `toward` is the preferred side letter."""
    best = None
    cx, cy = (pad_rect[0] + pad_rect[2]) / 2, (pad_rect[1] + pad_rect[3]) / 2
    for side in "SNEW":
        pen = 0.0 if side == toward else 1.0
        for gi in range(1, int(max_gap / 0.05) + 1):
            g = gi * 0.05
            for sl in (0.0, -0.3, 0.3, -0.6, 0.6):
                if side == "S": c = (cx + sl, pad_rect[3] + g + d / 2)
                elif side == "N": c = (cx + sl, pad_rect[1] - g - d / 2)
                elif side == "E": c = (pad_rect[2] + g + d / 2, cy + sl)
                else: c = (pad_rect[0] - g - d / 2, cy + sl)
                c = (snap(c[0], 0.025), snap(c[1], 0.025))
                r = (c[0] - d / 2, c[1] - d / 2, c[0] + d / 2, c[1] + d / 2)
                cost = pen + g + abs(sl)
                if best and cost >= best[0]:
                    continue
                if B.free(r, cl_pad=0.15, cl_silk=0.12, cl_text=0.15):
                    best = (cost, c)
    if best:
        return add_dot(B, best[1], d)
    return None


# ------------------------------------------------------------------ naming
def clean_net(n):
    n = n.lstrip("/")
    m = re.match(r"Net-\((\w+)-(.+)\)$", n)
    if m:
        return None
    return {"+3.3VA": "+3V3A"}.get(n, n)


TP_ABBR = {"SAFEBOOT": "SAFE", "EXTINT": "EXTI", "RTK_STAT": "RTK", "IMU_INT1": "INT1",
           "IMU_INT2": "INT2", "MAG_INT": "MAG", "+3V3A": "3V3A"}


def tp_name(fp):
    pads = list(fp.Pads())
    n = clean_net(pads[0].GetNetname()) if pads else None
    if not n:
        n = fp.GetValue().lstrip("/")
        n = {"+3.3VA": "+3V3A"}.get(n, n)
    grp = None
    for p in ("GNSS_", "I2C_", "UART_"):
        if n.startswith(p):
            grp, n = p[:-1], n[len(p):]
    return n, grp


def pin_name(net):
    n = clean_net(net) or ""
    n = n.lstrip("+")
    for p in ("UART_", "I2C_"):
        if n.startswith(p):
            n = n[len(p):]
    m = re.match(r"MT(CK|DO|DI|MS)$", n)
    if m:
        n = "T" + m.group(1)
    return n


PIN_ABBR = {"SYNC_IN": "IN", "SYNC_OUT": "OUT", "IO12": "12", "IO13": "13"}


# ------------------------------------------------------------------ main
def side_of(vec):
    """Compass side for a direction vector (board y grows downward)."""
    x, y = vec
    if abs(x) >= abs(y):
        return "E" if x > 0 else "W"
    return "S" if y > 0 else "N"


def inward_sides(B, r):
    """Sides of rect r ordered from the board interior outward (away from the nearest edge)."""
    x0, y0, x1, y1 = B.edge
    room = {"N": r[1] - y0, "S": y1 - r[3], "W": r[0] - x0, "E": x1 - r[2]}
    return "".join(sorted(room, key=lambda s: -room[s]))


def clean_back_silk(b, fps):
    """Back-side parts keep their own B.Silkscreen: outlines are clipped at every back mask opening
    (same rule as the top), and the reference sits in the middle of the part body."""
    BS = pcbnew.B_SilkS
    holes = []
    for fp in fps.values():
        for p in fp.Pads():
            if p.IsOnLayer(pcbnew.B_Mask) or p.IsOnLayer(pcbnew.B_Cu) or p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                holes.append(box(p.GetBoundingBox()))
    for fp in fps.values():
        if not fp.IsFlipped():
            continue
        for g in list(fp.GraphicalItems()):
            if g.GetLayer() != BS or g.GetClass() != "PCB_SHAPE" or g.GetShape() not in (pcbnew.SHAPE_T_SEGMENT, pcbnew.SHAPE_T_RECT):
                continue
            w = TM(g.GetWidth())
            if g.GetShape() == pcbnew.SHAPE_T_SEGMENT:
                segs = [(xy(g.GetStart()), xy(g.GetEnd()))]
            else:
                c = [xy(q) for q in g.GetRectCorners()]
                segs = [(c[i], c[(i + 1) % 4]) for i in range(4)]
            cuts = [grow(r, CL_FPSILK + w / 2) for r in holes]
            pieces = []
            for a, e in segs:
                near = [r for r in cuts if seg_rect_dist(a, e, r) == 0.0]
                pieces += seg_pieces(a, e, (-1e9, -1e9, 1e9, 1e9), near)
            if len(pieces) == len(segs) and all(p == q for p, q in zip(pieces, segs)):
                continue
            fp.Remove(g)
            for a, e in pieces:
                new_seg(fp, a, e, w).SetLayer(BS)
        ref = fp.Reference()
        ref.SetPosition(fp.GetPosition())
        ref.SetTextAngleDegrees(0)


def apply(b, fps):
    clean_back_silk(b, fps)
    fps = {r: f for r, f in fps.items() if not f.IsFlipped()}     # top silk only; back parts keep their own
    B = Board(b, fps)

    # pads (mask openings on the top side) and bodies
    for ref, fp in fps.items():
        prs = []
        for p in fp.Pads():
            if p.IsOnLayer(pcbnew.F_Mask) or p.IsOnLayer(pcbnew.F_Cu) or p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                r = box(p.GetBoundingBox())
                circ = None
                if p.GetShape() == pcbnew.PAD_SHAPE_CIRCLE:
                    c = xy(p.GetPosition())
                    circ = (c[0], c[1], (r[2] - r[0]) / 2)
                B.pads.append((r, ref, circ))
                B.idx.add("pad", r, r)
                prs.append(r)
        B.padbox[ref] = union(prs) if prs else None
        fab = [box(g.GetBoundingBox()) for g in fp.GraphicalItems()
               if g.GetLayer() == pcbnew.F_Fab and g.GetClass() == "PCB_SHAPE"]
        if fab:
            B.bodies[ref] = union(fab)
        else:
            cy = fp.GetCourtyard(pcbnew.F_CrtYd)
            B.bodies[ref] = box(cy.BBox()) if cy.OutlineCount() else B.padbox[ref]

    # 1. footprint silk
    clean_fp_silk(B)
    for fp in fps.values():
        for g in fp.GraphicalItems():
            if g.GetLayer() == SILK and g.GetClass() == "PCB_SHAPE":
                index_silk(B, g)
    for d in b.GetDrawings():
        if d.GetLayer() == SILK and d.GetClass() == "PCB_SHAPE":
            index_silk(B, d)

    # 2. references off the silk (kept on F.Fab), values never on silk
    for ref, fp in fps.items():
        has_fab = any(g.GetClass() == "PCB_TEXT" and g.GetLayer() == pcbnew.F_Fab and "${REFERENCE}" in g.GetText()
                      for g in fp.GraphicalItems())
        if not has_fab:
            t = pcbnew.PCB_TEXT(fp)
            t.SetText("${REFERENCE}")
            t.SetLayer(pcbnew.F_Fab)
            sz = 0.5 if B.bodies[ref][2] - B.bodies[ref][0] < 3 else 1.0
            t.SetTextSize(pcbnew.VECTOR2I(FM(sz), FM(sz)))
            t.SetTextThickness(FM(sz * 0.15))
            t.SetPosition(fp.GetPosition())
            fp.Add(t)
        fp.Reference().SetVisible(False)
        if fp.Value().GetLayer() == SILK:
            fp.Value().SetLayer(pcbnew.F_Fab)

    fpad = lambda ref, num: [box(p.GetBoundingBox()) for p in fps[ref].Pads() if p.GetNumber() == num]
    placed = {}

    # 3a. connectors: pin names, pin-1 mark, function label
    CONN = [("J2", "SERIAL"), ("J5", "DEBUG (JTAG)"), ("J4", "SYNC"), ("J3", "QWIIC"), ("J1", "USB"), ("J6", "ANT"), ("J7", "BTN")]
    for ref, func in CONN:
        if ref not in fps:
            continue
        fp = fps[ref]
        numbered = sorted([p for p in fp.Pads() if p.GetNumber().isdigit()], key=lambda p: int(p.GetNumber()))
        rects = []
        if len(numbered) >= 2 and all(p.GetNumber() == str(i + 1) for i, p in enumerate(numbered)) and ref != "J6":
            pr = [box(p.GetBoundingBox()) for p in numbered]
            pitch = math.hypot(*(a - c for a, c in zip(xy(numbered[1].GetPosition()), xy(numbered[0].GetPosition()))))
            p1, p2 = xy(numbered[0].GetPosition()), xy(numbered[1].GetPosition())
            axis = "x" if abs(p2[0] - p1[0]) > abs(p2[1] - p1[1]) else "y"
            if pitch >= 2.0:
                names = [pin_name(p.GetNetname()) for p in numbered]
                order = inward_sides(B, B.bodies[ref])
                sides = [s for s in order if (s in "NS") == (axis == "x")]
                abbr = [PIN_ABBR.get(n, n) for n in names]
                if ref in ("J2", "J5", "J4"):
                    # boxed headers: names go beyond the housing on the board-interior side (under the
                    # housing they'd be hidden, toward the edge they'd be under the cable)
                    bd = B.bodies[ref]
                    pr = [(a[0], bd[1], a[2], bd[3]) if axis == "x" else (bd[0], a[1], bd[2], a[3]) for a in pr]
                    # the side facing the board centre
                    if axis == "x":
                        sides = ["S"] if (bd[1] + bd[3]) / 2 < (B.edge[1] + B.edge[3]) / 2 else ["N"]
                    else:
                        sides = ["E"] if (bd[0] + bd[2]) / 2 < (B.edge[0] + B.edge[2]) / 2 else ["W"]
                tries = [(names, 0, LABEL, False), (abbr, 0, LABEL, False), (abbr, 0, NARROW, False),
                         (abbr, 0, LABEL, True), (names, 90, LABEL, False)]
                for nm, ang, sty, stg in tries:
                    got = place_row(B, list(zip(pr, nm)), axis, sides,
                                    side_pen={sides[1]: 1.5} if len(sides) > 1 else None, angle=ang, style=sty,
                                    stagger=stg)
                    if got:
                        rects += got
                        break
            # pin-1 mark: beyond pin 1 along the row, away from pin 2
            r = place_dot(B, pr[0], toward=side_of((p1[0] - p2[0], p1[1] - p2[1])))
            if r:
                rects.append(r)
        anchor = union([B.bodies[ref]] + rects)
        got = place(B, [Label(func, FUNC), Label(func.split(" ")[0], FUNC)], anchor,
                    sides=inward_sides(B, B.bodies[ref]), max_gap=3.0, body_skip=(ref,))
        placed[ref] = got

    # 3b. buttons
    for ref in sorted(r for r in fps if r.startswith("SW")):
        name = fps[ref].GetValue().split()[0].upper()
        place(B, Label(name, FUNC), B.bodies[ref], sides=inward_sides(B, B.bodies[ref]), max_gap=3.0,
              slide_k=0.25, extra=0.3, owner=ref, unambiguous=True, peers="SW")

    # 3c. antenna-power jumper: 1-2 = gate to ground (always on), 2-3 = gate on the MCU line
    if "JP1" in fps:
        jp = fps["JP1"]
        nets = {p.GetNumber(): p.GetNetname() for p in jp.Pads()}
        g = [n for n, net in nets.items() if net.endswith("ANT_GATE")]
        p_on = [n for n, net in nets.items() if net.startswith("Net-(JP1")]
        p_mcu = [n for n, net in nets.items() if net.endswith("ANT_OFF")]
        prs, title_sides = [], "NS"
        if p_on and p_mcu:
            # ON / MCU as one row under (or over) their pins, just outside the jumper outline;
            # the ANT PWR title then goes centred on the opposite side
            bd = B.bodies["JP1"]
            pon, pmcu = fpad("JP1", p_on[0])[0], fpad("JP1", p_mcu[0])[0]
            axis = "x" if abs((pon[0] + pon[2]) - (pmcu[0] + pmcu[2])) > abs((pon[1] + pon[3]) - (pmcu[1] + pmcu[3])) else "y"
            stretch = (lambda a: (a[0], bd[1], a[2], bd[3])) if axis == "x" else (lambda a: (bd[0], a[1], bd[2], a[3]))
            for sd in (["S", "N"] if axis == "x" else ["E", "W"]):
                got = place_row(B, [(stretch(pon), "ON"), (stretch(pmcu), "MCU")], axis, [sd], max_gap=1.0,
                                body_skip=("JP1",))
                if got:
                    prs = [r for r in got if r]
                    title_sides = {"S": "N", "N": "S", "E": "W", "W": "E"}[sd]
                    break
        place(B, [Label("ANT PWR", LABEL), Label("ANT", LABEL)], B.bodies["JP1"],
              sides=title_sides, max_gap=2.0, slide_k=2.0, body_skip=("JP1",))

    # 3c2. DNP parts get their reference on silk, so whoever tunes / fits them later can find them
    #     with what they are for: the two antenna pi-match shunt caps and the analog-rail bridge
    # each reference hugs its own pads; then one purpose title per group, next to the group
    # each DNP part gets "<ref> <purpose>" right beside its own pads (falls back to the bare ref)
    purpose = {"C24": "MATCH", "C25": "MATCH", "R5": "3V3A LINK"}
    for ref in sorted(r for r, fp in fps.items() if fp.IsDNP() and B.padbox[r] is not None):
        # MATCH caps: two centred lines, "C25" with "MATCH" right under it; others on one line
        stacked = purpose.get(ref) == "MATCH"
        texts = ([f"{ref}\n{purpose[ref]}"] if stacked else []) + [ref]
        done = False
        for txt in texts:
            # unambiguous first; then allow a spot past the RF via fence (C25 is boxed in by vias and U8)
            for gap, unamb in ((0.3, True), (0.6, True), (1.0, True), (1.6, False), (2.2, False)):
                kw = {"sides": "N"} if not unamb else {}      # far fallback: straight above, not drifting sideways
                if place(B, Label(txt, TINY), B.padbox[ref], max_gap=gap, owner=ref, unambiguous=unamb,
                         body_skip=(ref,), cl_text=0.25, **kw):
                    done = True
                    break
            if done:
                break
            print(f"silk: no room for DNP label '{txt}'")
        # other purposes (R5 "3V3A LINK"): their own line directly above the part
        if ref in purpose and not stacked:
            if not place(B, Label(purpose[ref], TINY), B.padbox[ref], sides="N", max_gap=1.0, slide_k=0.2,
                         extra=0.2, body_skip=(ref,), cl_text=0.25):
                print(f"silk: no room above {ref} for '{purpose[ref]}'")

    # 3d. test loops: rows get one aligned line of names plus a shared row label
    tps = sorted([r for r in fps if r.startswith("TP")], key=lambda r: (xy(fps[r].GetPosition())[1], xy(fps[r].GetPosition())[0]))
    rows, used = [], set()
    for r in tps:
        if r in used:
            continue
        x, y = xy(fps[r].GetPosition())
        row = [r]
        used.add(r)
        while True:
            lx = xy(fps[row[-1]].GetPosition())[0]
            nxt = [o for o in tps if o not in used and abs(xy(fps[o].GetPosition())[1] - y) < 0.15
                   and 0 < xy(fps[o].GetPosition())[0] - lx < 4.5]
            if not nxt:
                break
            o = min(nxt, key=lambda o: xy(fps[o].GetPosition())[0])
            row.append(o)
            used.add(o)
        rows.append(row)
    rows.sort(key=lambda row: -len(row))
    for row in rows:
        names = [tp_name(fps[r]) for r in row]
        anchors = [B.padbox[r] for r in row]
        todo, lvl, done = list(range(len(row))), 0, None
        if len(row) > 1:
            order = inward_sides(B, union(anchors))
            sides = [s for s in order if s in "NS"]
            for lvl, part in ((0, False), (1, False), (1, True)):
                nm = [n if lvl == 0 else TP_ABBR.get(n, n) for n, _ in names]
                res = place_row(B, list(zip(anchors, nm)), "x", sides, max_gap=1.2, side_pen={sides[1]: 0.3},
                                body_skip=tuple(row), partial=part, min_hit=2 if len(row) > 2 else 99)
                if part:
                    done, todo = res
                else:
                    done, todo = res, ([] if res else todo)
                if done:
                    break
            if done:
                grps = [g for _, g in names if g]
                if len(grps) * 2 >= len(row):
                    grp = max(set(grps), key=grps.count)
                    place(B, Label(grp, LABEL), union(done), sides="WSE", side_pen={"S": 0.8, "E": 1.5},
                          min_gap=0.6, max_gap=3.0, slide_k=0.0, extra=0.0)
        for i in todo:
            r, (n, grp) = row[i], names[i]
            if True:
                full = (grp + "_" + n) if grp and len(row) == 1 else n
                if len(row) > 1:
                    full = TP_ABBR.get(n, n)       # siblings in a row use the short form
                variants = [Label(full), Label(n), Label(TP_ABBR.get(n, n)),
                            Label(full, LABEL, 90), Label(n, LABEL, 90)]
                uniq, seen = [], set()
                for v in variants:
                    if (v.s, v.angle) not in seen:
                        seen.add((v.s, v.angle))
                        uniq.append(v)
                if not place(B, uniq, B.padbox[r], max_gap=2.0, owner=r, unambiguous=True, body_skip=(r,), peers="TP"):
                    # crowded spot: allow a little more distance, still nearest to its own loop
                    place(B, uniq, B.padbox[r], max_gap=3.2, owner=r, unambiguous=True, body_skip=(r,), peers="TP")

    # 3e. polarity / pin-1 marks the footprints lack
    if "BZ1" in fps:
        plus = [p for p in fps["BZ1"].Pads() if p.GetNetname().startswith("+")]
        if plus:
            place(B, Label("+", FUNC), box(plus[0].GetBoundingBox()), max_gap=1.5, slide_k=0.3, extra=0.2,
                  owner="BZ1", body_skip=("BZ1",))
    if "D2" in fps:
        pr = fpad("D2", "1")
        if pr:
            c = xy(fps["D2"].GetPosition())
            q = ((pr[0][0] + pr[0][2]) / 2 - c[0], (pr[0][1] + pr[0][3]) / 2 - c[1])
            place_dot(B, pr[0], toward=side_of(q), d=0.4, max_gap=0.8)

    # 3f. title block in the largest free spot
    place_title(B)

    # 3g. references of the bigger parts, where they fit unambiguously next to the part
    big = [r for r in fps if re.match(r"(U|BZ|D2$)", r)]     # J, SW, JP carry function labels instead
    small = [r for r in fps if re.match(r"(Q|F|FB)\d", r)]
    for ref in sorted(big, key=lambda r: -area(B.bodies[r])) + small:
        anchor = B.bodies[ref] if ref in big else B.padbox[ref]
        if anchor is None:
            continue
        place(B, Label(ref), anchor, max_gap=1.0 if ref in big else 0.5, owner=ref, unambiguous=True,
              body_skip=(ref,), cl_text=0.9)


def area(r):
    return (r[2] - r[0]) * (r[3] - r[1])


LOGO_SVG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo_breadcrumbs.svg")


def _svg_arc(p0, rx, ry, phi, fa, fs, p1, n=12):
    """Points along an SVG elliptical arc (endpoint parameterisation), excluding p0."""
    cp, sp = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x1, y1 = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = x1 ** 2 / rx ** 2 + y1 ** 2 / ry ** 2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx ** 2 * ry ** 2 - rx ** 2 * y1 ** 2 - ry ** 2 * x1 ** 2
    co = math.sqrt(max(0.0, num / (rx ** 2 * y1 ** 2 + ry ** 2 * x1 ** 2))) * (-1 if fa == fs else 1)
    cx1, cy1 = co * rx * y1 / ry, -co * ry * x1 / rx
    cx = cp * cx1 - sp * cy1 + (p0[0] + p1[0]) / 2
    cy = sp * cx1 + cp * cy1 + (p0[1] + p1[1]) / 2
    t0 = math.atan2((y1 - cy1) / ry, (x1 - cx1) / rx)
    dt = math.atan2((-y1 - cy1) / ry, (-x1 - cx1) / rx) - t0
    if fs and dt < 0:
        dt += 2 * math.pi
    elif not fs and dt > 0:
        dt -= 2 * math.pi
    out = []
    for i in range(1, n + 1):
        t = t0 + dt * i / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((cp * x - sp * y + cx, sp * x + cp * y + cy))
    return out


def _cubic(p0, c1, c2, p1, n=10):
    return [tuple((1 - t) ** 3 * p0[k] + 3 * (1 - t) ** 2 * t * c1[k] + 3 * (1 - t) * t ** 2 * c2[k] + t ** 3 * p1[k]
                  for k in (0, 1)) for t in (i / n for i in range(1, n + 1))]


def svg_path(d):
    """Flatten an SVG path (M L H V C S A Z, absolute or relative) into a list of polylines."""
    toks = re.findall(r"[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)(?:[eE]-?\d+)?", d)
    i, cmd, cur, start, last_c2 = 0, None, (0.0, 0.0), (0.0, 0.0), None
    polys, pts = [], []

    def nums(n):
        nonlocal i
        v = [float(t) for t in toks[i:i + n]]
        i += n
        return v
    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]; i += 1
            if cmd in "Zz":
                pts.append(start); cur = start; last_c2 = None
                continue
        rel, c = cmd.islower(), cmd.lower()
        off = cur if rel else (0.0, 0.0)
        P = lambda x, y: (off[0] + x, off[1] + y)
        if c == "m":
            if len(pts) > 1:
                polys.append(pts)
            cur = start = P(*nums(2)); pts = [cur]
            cmd = "l" if rel else "L"                    # implicit lineto after the first pair
        elif c == "l":
            cur = P(*nums(2)); pts.append(cur)
        elif c == "h":
            x, = nums(1); cur = (off[0] + x, cur[1]); pts.append(cur)
        elif c == "v":
            y, = nums(1); cur = (cur[0], off[1] + y); pts.append(cur)
        elif c in "cs":
            if c == "c":
                v = nums(6); c1, c2, p1 = P(v[0], v[1]), P(v[2], v[3]), P(v[4], v[5])
            else:
                v = nums(4); c2, p1 = P(v[0], v[1]), P(v[2], v[3])
                c1 = (2 * cur[0] - last_c2[0], 2 * cur[1] - last_c2[1]) if last_c2 else cur
            pts += _cubic(cur, c1, c2, p1); cur, last_c2 = p1, c2
            continue
        elif c == "a":
            rx, ry, phi, fa, fs, x, y = nums(7)
            p1 = P(x, y); pts += _svg_arc(cur, rx, ry, phi, int(fa), int(fs), p1); cur = p1
        last_c2 = None
    if len(pts) > 1:
        polys.append(pts)
    return polys


def load_logo(path=LOGO_SVG):
    """Black line art of the logo SVG: [(polyline, stroke width)] for stroked paths/lines and
    [polygon] for the small filled shapes they outline (crumbs). Units are SVG units."""
    src = open(path, encoding="latin-1").read()
    strokes, fills = [], []
    for tag, attrs in re.findall(r"<(path|line)\b([^>]*)/>", src, re.S):
        st = re.search(r'style="([^"]*)"', attrs).group(1)
        m = re.search(r"stroke-width:([\d.]+)", st)
        if "stroke:" not in st or not m:
            continue
        w = float(m.group(1))
        if tag == "line":
            g = {k: float(re.search(k + r'="([-\d.]+)"', attrs).group(1)) for k in ("x1", "y1", "x2", "y2")}
            polys = [[(g["x1"], g["y1"]), (g["x2"], g["y2"])]]
        else:
            polys = svg_path(re.search(r'\sd="([^"]*)"', attrs, re.S).group(1))
        for pl in polys:
            closed = math.dist(pl[0], pl[-1]) < 1.0
            span = max(max(p[0] for p in pl) - min(p[0] for p in pl), max(p[1] for p in pl) - min(p[1] for p in pl))
            if closed and span < 80:                    # small closed outline: a crumb, fill it solid
                fills.append(pl)
            else:
                strokes.append((pl, w))
    return strokes, fills


class Icon:
    """Breadcrumb logo from gen/logo_breadcrumbs.svg: its black outlines become silk lines at the
    SVG stroke width (scaled), the crumbs become filled silk. `h` is the logo height in mm; pos is
    the logo's top-left corner."""
    _art = None

    def __init__(self, h):
        if Icon._art is None:
            Icon._art = load_logo()
        strokes, fills = Icon._art
        allp = [p for pl, _ in strokes for p in pl] + [p for pl in fills for p in pl]
        x0, y0 = min(p[0] for p in allp), min(p[1] for p in allp)
        y1 = max(p[1] for p in allp)
        k = h / (y1 - y0)
        T = lambda p: ((p[0] - x0) * k, (p[1] - y0) * k)
        self.strokes = [([T(p) for p in pl], max(0.12, w * k)) for pl, w in strokes]
        self.fills = [[T(p) for p in pl] for pl in fills]
        rs = [grow((p[0], p[1], p[0], p[1]), w / 2) for pl, w in self.strokes for p in pl] + \
             [(p[0], p[1], p[0], p[1]) for pl in self.fills for p in pl]
        self.d = grow(union(rs), 0.05)

    def rect(self, pos):
        d = self.d
        return (pos[0] + d[0], pos[1] + d[1], pos[0] + d[2], pos[1] + d[3])

    def commit(self, B, pos):
        for pl, w in self.strokes:
            for a, b in zip(pl, pl[1:]):
                new_seg(B.b, (pos[0] + a[0], pos[1] + a[1]), (pos[0] + b[0], pos[1] + b[1]), w)
        for pl in self.fills:
            s = pcbnew.PCB_SHAPE(B.b, pcbnew.SHAPE_T_POLY)
            s.SetLayer(SILK)
            s.SetPolyPoints([V(pos[0] + x, pos[1] + y) for x, y in pl])
            s.SetWidth(FM(0.05))
            s.SetFilled(True)
            B.b.Add(s)
        r = self.rect(pos)
        B.idx.add("box", r, r)
        return r


def place_title(B, title="BreadCrumb RTK", rev="v1.0"):
    """Title + revision + breadcrumb logo in the roomiest free spot; title on one line, biggest
    text then biggest logo that fit. Logo centred under the title, revision beside the logo."""
    layouts = []
    for h in (1.6, 1.4, 1.2, 1.0):
        st = (h, h, round(h * 0.15, 2))
        layouts.append(([Label(title, st)], None))
    v = Label(rev, REV)
    # biggest logo that fits wins; below ~4.5 mm the crumbs merge into a smudge
    layouts = [(lines, Icon(ih)) for lines, _ in layouts for ih in (7.0, 6.0, 5.0, 4.5)]
    x0, y0, x1, y1 = B.edge
    for m in (1.0, 0.6, 0.35):
        for li, (lines, ic) in enumerate(layouts):
            best = None
            y = y0
            while y < y1:
                x = x0
                while x < x1:
                    parts, top, cx = [], y, None
                    for lab in lines:
                        w = lab.d[2] - lab.d[0]
                        if cx is None:
                            cx = x + max(l.d[2] - l.d[0] for l in lines) / 2
                        p = (cx - (lab.d[0] + lab.d[2]) / 2, top - lab.d[1])
                        r = lab.rect(p)
                        parts.append((lab, p, r))
                        top = r[3] + 0.4
                    lr = union([r for _, _, r in parts])
                    # logo centred under the title, revision just right of the logo on its centre line
                    ip = (cx - (ic.d[0] + ic.d[2]) / 2, lr[3] + 0.6 - ic.d[1])
                    ir = ic.rect(ip)
                    parts.append((ic, ip, ir))
                    vp = (ir[2] + 0.6 - v.d[0], (ir[1] + ir[3]) / 2 - (v.d[1] + v.d[3]) / 2)
                    parts.append((v, vp, v.rect(vp)))
                    blk = union([r for _, _, r in parts])
                    if B.free(grow(blk, m), cl_pad=0.01, cl_silk=0.01, cl_text=0.01, edge=0.01) and \
                            all(B.free(r) for _, _, r in parts):
                        cost = B.body_cost(blk)
                        if not best or cost < best[0]:
                            best = (cost, parts)
                    x += 0.5
                y += 0.5
            if best and best[0] < 0.5:
                for lab, p, _ in best[1]:
                    q = (snap(p[0]), snap(p[1]))
                    lab.commit(B, q) if isinstance(lab, Icon) else commit(B, lab, q)
                return True
    return False
