"""Measures the copper of one net with KiCad's own shapes, for planting faults and proving them.

    python copper.py job.json answer.json

One process answers one question and only reads the board. Only this file of bench/ imports pcbnew.
Units in and out are mm; layer names are the standard ones ("F.Cu").
"""
import json
import math
import os
import re
import sys

import wx

_APP = wx.App(False)    # without it LoadBoard can hang
import numpy as np
import pcbnew

ERR = 1000              # nm: how closely circles are drawn as polygons
JOIN = 0.05             # mm: track ends this close meet
STEP = 0.01             # mm: how finely the centre line of a strip is followed
SCRAP = 0.05            # of the free area: smaller pieces are ignored
NECK_MAX = 12.0
NECK_STEP = 0.01
SIDES = 16              # points looked at on the edge of a pad or via
TOUCH = 0.001           # mm: copper this close to a strip touches it
ARC_STEP = 0.2          # mm: corners of the recorded line along an arc; no chord is then 0.1 mm off it
NEAR = 12.0             # mm around a ring: nothing further off can be in a strip's way
FINE = 16               # parts of a grid cell that are sampled for the copper in it
STARTS = 0.5            # mm between the places a strip may start along the inner edge of a ring
OVERLAP = 0.45          # mm, at least: how far a strip reaches past the edges of a ring; more than the 0.3 mm a ring may keep from a pad
INSIDE = 0.05           # mm, at least: between the end of a strip's centre line and the edge of the copper it joins
SIDE_GAP = 0.1          # mm, at least: between a strip that follows a ring and both edges of the ring
BEND = 0.02             # mm: a corner of a strip that changes less than this is left out
EIGHT = [(math.cos(k * math.pi / 4), math.sin(k * math.pi / 4)) for k in range(8)]
TRIES = 6               # strips offered for one ring
# the letters of the reference of parts that can pass a current from one net to another
GROUNDS = ("GND", "PGND", "GNDPWR")
PASSIVE = ("C", "R", "L", "FB")     # small parts that may lie inside a ring around a ground pad
# a reference starting like this is a part that could carry the load's current back to the supply
CARRIERS = ("J", "P", "CN", "X", "BT", "U", "IC", "Q", "D", "T", "K")
PASSES = ("R", "L", "FB", "F", "D", "Q", "U", "IC", "JP", "SW", "K", "NT")
PASSES_GROUND = ("R", "L", "FB", "JP", "NT")


def nm(mm):
    return int(round(mm * 1e6))


def point(x, y):
    return pcbnew.VECTOR2I(int(x), int(y))


def xy(p):
    return (p.x, p.y)


def outline_of(item, layer):
    s = pcbnew.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(s, layer, 0, ERR, pcbnew.ERROR_INSIDE)
    return s


def polygon(points):
    s = pcbnew.SHAPE_POLY_SET()
    s.NewOutline()
    for x, y in points:
        s.Append(int(x), int(y))
    return s


def box(b):
    x0, y0, x1, y1 = b.GetLeft(), b.GetTop(), b.GetRight(), b.GetBottom()
    return polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def union(shapes):
    s = pcbnew.SHAPE_POLY_SET()
    for shape in shapes:
        s.BooleanAdd(shape)
    s.Simplify()
    return s


def ring(chain):
    return [(chain.CPoint(i).x, chain.CPoint(i).y) for i in range(chain.PointCount())]


class Drawn(ValueError):
    """Copper drawn on the net that cannot be measured."""
    code = "drawn_copper"


def written(text, uuid):
    """What the file says of the drawn shape with this id, up to the id."""
    at = text.find(f'(uuid "{uuid}")')
    return text[max(text.rfind("(gr_", 0, at), text.rfind("(fp_", 0, at), 0):at] if at >= 0 else ""


def whole_line(text, uuid):
    """Whether the file says the outline of the shape with this id is drawn unbroken.

    Read from the file, because KiCad's Python cannot tell, and gives a dashed line's shape as if it were whole.
    """
    said = re.search(r"\(stroke\b.*?\(type (\w+)\)", written(text, uuid), re.S)
    return bool(said) and said[1] in ("solid", "default")


class Piece:
    def __init__(self, polys, i):
        self.polys, self.i = polys, i
        pts = ring(polys.Outline(i))
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.box = (min(xs), min(ys), max(xs), max(ys))

    def has(self, p):
        x0, y0, x1, y1 = self.box
        return x0 <= p[0] <= x1 and y0 <= p[1] <= y1 and self.polys.Contains(point(*p), self.i)

    def holes(self):
        return self.polys.HoleCount(self.i)

    def area(self):
        """mm²."""
        nm2 = self.polys.Outline(self.i).Area()
        nm2 -= sum(self.polys.Hole(self.i, h).Area() for h in range(self.holes()))
        return nm2 / 1e12


def pieces(polys):
    return [Piece(polys, i) for i in range(polys.OutlineCount())]


class Item:
    def __init__(self, obj, kind, layers, pad=None, part=None):
        self.obj, self.kind, self.layers, self.pad, self.part = obj, kind, layers, pad, part
        self.id = obj.m_Uuid.AsString()
        self.shapes = {}

    def shape(self, layer):
        if layer not in self.shapes:
            self.shapes[layer] = outline_of(self.obj, layer)
        return self.shapes[layer]

    def points(self, layer):
        """The centre and points just inside the edge."""
        if self.kind == "via":
            c = xy(self.obj.GetPosition())
            r = 0.475 * self.obj.GetWidth(layer)
            return [c] + [(c[0] + r * math.cos(2 * math.pi * i / SIDES), c[1] + r * math.sin(2 * math.pi * i / SIDES))
                          for i in range(SIDES)]
        shape = self.shape(layer)
        if not shape.OutlineCount():
            return []
        pts = ring(shape.Outline(0))
        c = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
        lengths = [math.dist(a, b) for a, b in zip(pts, pts[1:] + pts[:1])]
        out, total, k, before = [c], sum(lengths), 0, 0.0
        for i in range(SIDES):
            at = total * i / SIDES
            while before + lengths[k] < at:
                before += lengths[k]
                k += 1
            a, b = pts[k], pts[(k + 1) % len(pts)]
            f = (at - before) / lengths[k] if lengths[k] else 0
            p = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
            out.append((c[0] + 0.95 * (p[0] - c[0]), c[1] + 0.95 * (p[1] - c[1])))
        return out


def ground(net):
    """Whether the net's name says it is a ground."""
    return net.split("/")[-1] in GROUNDS


def letters(ref):
    return re.match(r"[A-Za-z]*", ref)[0].upper()


class Net:
    def __init__(self, board, name):
        self.board, self.name = board, name
        copper = [l for l in board.GetEnabledLayers().Seq() if pcbnew.IsCopperLayer(l)]
        self.names = {l: pcbnew.BOARD.GetStandardLayerName(l) for l in copper}
        self.items = []
        for t in board.GetTracks():
            if t.GetNetname() != name:
                continue
            via = isinstance(t, pcbnew.PCB_VIA)
            on = [l for l in copper if t.IsOnLayer(l)] if via else [t.GetLayer()]
            self.items.append(Item(t, "via" if via else "track", on))
        for f in board.GetFootprints():
            for p in f.Pads():
                if p.GetNetname() == name:
                    on = [l for l in copper if p.IsOnLayer(l)]
                    self.items.append(Item(p, "pad", on, pad=f"{f.GetReference()}.{p.GetNumber()}",
                                           part=f.m_Uuid.AsString()))
                    item = self.items[-1]
                    item.ref, item.links = f.GetReference(), {q.GetNetname() for q in f.Pads()} - {name, ""}
        drawings = [*board.GetDrawings(), *(g for f in board.GetFootprints() for g in [*f.GraphicalItems(), *f.GetFields()])]
        drawings = [d for d in drawings if d.GetLayer() in copper]
        shapes = [d for d in drawings if type(d) is pcbnew.PCB_SHAPE]
        # text, text boxes, dimensions, tables and fields: copper that is only checked for touching the net
        others = [d for d in drawings if type(d) is not pcbnew.PCB_SHAPE and (not hasattr(d, "IsVisible") or d.IsVisible())]
        if shapes:
            with open(board.GetFileName(), encoding="utf-8") as f:
                text = f.read()
        # KiCad gives a drawing without a net the net of copper it touches, so only the file can tell
        unnamed = [d for d in shapes if "(net" not in written(text, d.m_Uuid.AsString())]
        ids = {d.m_Uuid.AsString() for d in unnamed}
        for d in shapes:
            if d.GetNetname() != name:
                continue
            item = Item(d, "drawing", [d.GetLayer()])
            if item.id in ids:
                raise Drawn(f"copper drawn without a net on {self.names[d.GetLayer()]} touches the net")
            if d.IsHatchedFill() or (d.GetWidth() > 0 and not whole_line(text, item.id)) or not item.shape(d.GetLayer()).OutlineCount():
                raise Drawn(f"the net has a drawn shape on {self.names[d.GetLayer()]} that cannot be measured")
            self.items.append(item)
        self.fills = {l: [] for l in copper}
        self.zones = []
        for z in board.Zones():
            if z.GetIsRuleArea() or z.GetNetname() != name:
                continue
            for l in copper:
                if z.IsOnLayer(l):
                    filled = z.GetFilledPolysList(l)
                    self.zones.append(filled)       # the polygons live as long as this does
                    self.fills[l].append(filled)
        for f in board.GetFootprints():
            if any(not z.GetIsRuleArea() and z.GetNetname() == name for z in f.Zones()):
                raise Drawn(f"{f.GetReference()} has a pour of the net of its own, which is not measured")
        self.cache = {}
        here = {}       # copper drawn without a net may be a way round, if it touches this one
        def touches(shape, l):
            if l not in here:
                here[l] = self.copper(l)
            both = pcbnew.SHAPE_POLY_SET(shape)
            both.Inflate(nm(TOUCH), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, ERR)
            both.BooleanIntersection(here[l])
            return both.OutlineCount()

        for d in unnamed:
            if d.GetNetname():
                continue        # another net's
            if touches(outline_of(d, d.GetLayer()), d.GetLayer()):
                raise Drawn(f"copper drawn without a net on {self.names[d.GetLayer()]} touches the net")
        for d in others:
            if touches(box(d.GetBoundingBox()), d.GetLayer()):     # more than its copper, so never too little
                raise Drawn(f"copper text or a dimension on {self.names[d.GetLayer()]} touches the net")

    def joins(self, item):
        return item.kind == "via" or item.kind == "pad" and item.obj.GetAttribute() == pcbnew.PAD_ATTRIB_PTH

    def copper(self, layer, without=frozenset()):
        return union([i.shape(layer) for i in self.items if layer in i.layers and i.id not in without] + self.fills[layer])

    def pieces(self, layer, shrink, without):
        here = frozenset(i.id for i in self.items if i.id in without and layer in i.layers)
        key = (layer, shrink, here)
        if key not in self.cache:
            s = self.copper(layer, here)
            if shrink:
                s.Deflate(nm(shrink / 2), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, ERR)
            self.cache[key] = (s, pieces(s))
        return self.cache[key][1]

    def pads(self, names):
        found = [i for i in self.items if i.kind == "pad" and i.pad in names]
        for name in names:
            if not any(i.pad == name for i in found):
                raise ValueError(f"pad {name} is not on this net")
        return found

    def linked(self, shrink=0.0, without=frozenset()):
        """Which pieces the vias and plated holes join: `touched(item)` gives the (layer, piece) an item is in,
        and `find` of that is the same for all copper that is joined."""
        def touched(item):
            out = []
            for l in item.layers:
                pts = item.points(l)
                out += [(l, n) for n, piece in enumerate(self.pieces(l, shrink, without))
                        if any(piece.has(p) for p in pts)]
            return out

        parent = {}

        def find(x):
            while parent.setdefault(x, x) != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        for item in self.items:
            if self.joins(item) and item.id not in without:
                nodes = touched(item)
                for n in nodes[1:]:
                    parent[find(n)] = find(nodes[0])
        return find, touched

    def joined(self, a, b, shrink=0.0, without=()):
        """Whether one of the pads `a` reaches one of the pads `b` through this net's copper."""
        without = frozenset(without)
        find, touched = self.linked(shrink, without)
        ends = [{find(n) for p in self.pads(names) if p.id not in without for n in touched(p)} for names in (a, b)]
        return bool(ends[0] & ends[1])

    def neck(self, a, b):
        """The widest shrink with a way still open: the width of the widest single way through."""
        low, high = 0, round(NECK_MAX / NECK_STEP)
        if not self.joined(a, b):
            return 0.0
        while low < high:
            mid = (low + high + 1) // 2
            if self.joined(a, b, shrink=mid * NECK_STEP):
                low = mid
            else:
                high = mid - 1
        return round(low * NECK_STEP, 2)


def arc_points(a, m, b, step):
    """Points along the arc from a through m to b, no further apart than `step`."""
    (ax, ay), (bx, by), (cx, cy) = a, m, b
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1:
        return line_points(a, b, step)
    sq = [x * x + y * y for x, y in (a, m, b)]
    o = ((sq[0] * (by - cy) + sq[1] * (cy - ay) + sq[2] * (ay - by)) / d,
         (sq[0] * (cx - bx) + sq[1] * (ax - cx) + sq[2] * (bx - ax)) / d)
    r = math.dist(o, a)
    t0, tm, t1 = (math.atan2(p[1] - o[1], p[0] - o[0]) for p in (a, m, b))
    sweep = (t1 - t0) % (2 * math.pi)
    if (tm - t0) % (2 * math.pi) > sweep:
        sweep -= 2 * math.pi
    n = max(1, math.ceil(abs(sweep) * r / step))
    return [(o[0] + r * math.cos(t0 + sweep * i / n), o[1] + r * math.sin(t0 + sweep * i / n)) for i in range(n + 1)]


def line_points(a, b, step):
    n = max(1, math.ceil(math.dist(a, b) / step))
    return [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]


def centre(item, step):
    t = item.obj
    if isinstance(t, pcbnew.PCB_ARC):
        return arc_points(xy(t.GetStart()), xy(t.GetMid()), xy(t.GetEnd()), step)
    return line_points(xy(t.GetStart()), xy(t.GetEnd()), step)


def ends(item):
    return xy(item.obj.GetStart()), xy(item.obj.GetEnd())


def near(p, q):
    return math.dist(p, q) <= nm(JOIN)


def walk(tracks, step):
    """The centre line of a chain in order from one free end: each track with its run of points."""
    left = sorted(tracks, key=lambda t: t.id)
    degree = lambda p: sum(near(p, q) for t in left for q in ends(t))
    first = next(((t, k) for t in left for k in (0, 1) if degree(ends(t)[k]) == 1), (left[0], 0))
    runs, at = [], ends(first[0])[first[1]]
    while left:
        t, k = next(((t, k) for t in left for k in (0, 1) if near(at, ends(t)[k])), (left[0], 0))
        left.remove(t)
        pts = centre(t, step)
        runs.append((t, pts if k == 0 else pts[::-1]))
        at = runs[-1][1][-1]
    return runs


def along(line, cum, points):
    """How far along the line the nearest place to each point is."""
    out = []
    for i in range(0, len(points), 500):    # a few at a time, to spare memory
        d = np.asarray(points[i:i + 500], float)[:, None, :] - line[None, :, :]
        out += cum[(d * d).sum(axis=2).argmin(axis=1)].tolist()
    return out


def contacts(net, strip, ids, line, cum):
    """From where to where, along the strip, each joined part of the rest of the net touches it."""
    find, touched = net.linked(without=ids)
    layer = strip[0]
    near = pcbnew.SHAPE_POLY_SET(strip[1])
    near.Inflate(nm(TOUCH), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, ERR)
    found = {}
    for n, piece in enumerate(net.pieces(layer, 0.0, ids)):
        both = pcbnew.SHAPE_POLY_SET()
        both.AddOutline(piece.polys.Outline(piece.i))
        for h in range(piece.holes()):
            both.AddHole(piece.polys.Hole(piece.i, h))
        both.BooleanIntersection(near)
        points = []
        for i in range(both.OutlineCount()):
            r = ring(both.Outline(i))
            points += [q for a, b in zip(r, r[1:] + r[:1]) for q in line_points(a, b, nm(0.05))]
        if points:
            at = along(line, cum, points)
            root = find((layer, n))
            low, high = found.get(root, (math.inf, -math.inf))
            found[root] = (min(low, *at), max(high, *at))
    return found, find, touched


def only_way(found, find, touched, a, b, end):
    """The longest stretch of the strip that nothing else touches and that separates the pads `a` from the pads `b`.

    Current has a way past whatever lies between two places where one joined part of the net touches the strip.
    Between those, cutting across parts the pads when all of `a` hang on one side and all of `b` on the other.
    """
    def hang(pads):
        return {find(n) for p in pads for n in touched(p)} & found.keys()

    ends = hang(a), hang(b)
    best, at = None, 0.0
    for low, high in sorted(found.values()) + [(end, end)]:
        if low > at + nm(STEP):
            sides = [{found[r][0] >= low for r in roots} for roots in ends]
            if len(sides[0]) == 1 and len(sides[1]) == 1 and sides[0] != sides[1] and (not best or low - at > best[1] - best[0]):
                best = (at, low)
        at = max(at, high)
    return best


def bridged(net, found, find, touched, span):
    """Parts with a pad of the net on both sides of the stretch: what joins them inside is not known."""
    sides = {}
    for p in net.items:
        if p.kind == "pad":
            for n in touched(p):
                if find(n) in found:
                    sides.setdefault(p.part, (p.pad.split(".")[0], set()))[1].add(found[find(n)][0] >= span[1])
    return sorted(name for name, side in sides.values() if len(side) == 2)


def cut_out(free, line, cum, span, half):
    """The area in mm² of the strip between the two ends of the stretch, cut straight across."""
    rest = pcbnew.SHAPE_POLY_SET(free)
    for at in span:
        if 0 < at < cum[-1]:
            i = max(1, int(np.searchsorted(cum, at)))
            p, q = line[i - 1], line[i]
            dx, dy = (q - p) / math.dist(p, q)
            here = p + (q - p) * ((at - cum[i - 1]) / (cum[i] - cum[i - 1]))
            slot = pcbnew.SHAPE_POLY_SET()
            slot.NewOutline()
            for along_, across in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                slot.Append(int(here[0] + along_ * nm(TOUCH) * dx - across * half * dy),
                            int(here[1] + along_ * nm(TOUCH) * dy + across * half * dx))
            rest.BooleanSubtract(slot)
    rest.Simplify()
    mid = line[int(np.searchsorted(cum, sum(span) / 2))]
    return next(p for p in pieces(rest) if p.has(mid)).area()


def free_strip(net, ids, a, b):
    """The strip `ids` without everything else of the net on its layer, and the stretch of it that carries everything.

    `length` is 0 when no stretch of the strip must be passed by all the current from the pads `a` to the pads `b`.
    """
    strip = [i for i in net.items if i.id in ids]
    if len(strip) != len(set(ids)) or len({i.layers[0] for i in strip}) != 1:
        raise ValueError("the strip's tracks are not all on one layer of this net")
    ids, layer = frozenset(ids), strip[0].layers[0]
    shape = union([i.shape(layer) for i in strip])
    # a loop is a hole in the strip's own shape; a pad or via inside a wide strip only leaves a hole in the free part
    loops = sum(p.holes() for p in pieces(shape))
    free = pcbnew.SHAPE_POLY_SET(shape)
    free.BooleanSubtract(net.copper(layer, ids))
    free.Simplify()
    all_pieces = pieces(free)
    total = sum(p.area() for p in all_pieces)
    out = {"layer": net.names[layer], "outer": layer in (pcbnew.F_Cu, pcbnew.B_Cu),
           "pieces": sum(p.area() >= SCRAP * total for p in all_pieces), "loops": loops,
           "area": 0.0, "length": 0.0, "span": None, "bridged": [], "mid": None,
           "widths": sorted({i.obj.GetWidth() / 1e6 for i in strip}),
           "line": [[round(x / 1e6, 4), round(y / 1e6, 4)] for run in strip_line(strip) for x, y in run]}
    pts = [p for _, run in walk(strip, nm(STEP)) for p in run]
    line = np.array(pts[:1] + [q for p, q in zip(pts, pts[1:]) if q != p], float)     # tracks share their ends
    cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
    found, find, touched = contacts(net, (layer, shape), ids, line, cum)
    span = only_way(found, find, touched, net.pads(a), net.pads(b), cum[-1])
    if span:
        mid = line[int(np.searchsorted(cum, sum(span) / 2))]
        out.update(area=cut_out(shape, line, cum, span, nm(max(out["widths"]) / 2 + 0.05)),
                   length=(span[1] - span[0]) / 1e6, span=[span[0] / 1e6, span[1] / 1e6],
                   bridged=bridged(net, found, find, touched, span),
                   mid=[round(mid[0] / 1e6, 4), round(mid[1] / 1e6, 4)])
    return out


def strip_line(strip):
    """The points of the strip for the record: the ends of straight tracks, and points along arcs."""
    for t, run in walk(strip, nm(ARC_STEP)):
        yield run if isinstance(t.obj, pcbnew.PCB_ARC) else [run[0], run[-1]]


def chains(net, a, b):
    """Tracks on the only path, joined end to end on one layer; longest first, then by smallest id."""
    path = [i for i in net.items if i.kind == "track" and not net.joined(a, b, without=[i.id])]
    groups = []
    for t in sorted(path, key=lambda t: t.id):
        touching = [g for g in groups if any(u.layers == t.layers and near(p, q) for u in g for p in ends(u) for q in ends(t))]
        groups = [g for g in groups if g not in touching] + [sum(touching, [t])]

    def length(g):
        return sum(t.obj.GetLength() for t in g) / 1e6

    groups.sort(key=lambda g: (-round(length(g), 4), min(t.id for t in g)))
    return [sorted(t.id for t in g) for g in groups]


def halfway(net, ids):
    """The point halfway along a chain of tracks, in mm."""
    pts = [p for _, run in walk([i for i in net.items if i.id in ids], nm(STEP)) for p in run]
    cum = np.concatenate([[0.0], np.cumsum([math.dist(p, q) for p, q in zip(pts, pts[1:])])])
    x, y = pts[int(np.searchsorted(cum, cum[-1] / 2))]
    return [round(x / 1e6, 4), round(y / 1e6, 4)]


# ---- the whole way from source to load -----------------------------------------------------------

def spans(polys, y0, pitch, rows):
    """Where the lines y = y0 + pitch * (row + 0.5) are inside the polygons: one (row, from, to) for each stretch."""
    edges = []
    for i in range(polys.OutlineCount()):
        rings = [ring(polys.Outline(i))] + [ring(polys.Hole(i, h)) for h in range(polys.HoleCount(i))]
        for r in rings:
            edges += [(*p, *q) for p, q in zip(r, r[1:] + r[:1])]
    x1, y1, x2, y2 = np.array(edges or np.empty((0, 4)), float).T
    first = np.clip(np.ceil((np.minimum(y1, y2) - y0) / pitch - 0.5), 0, rows).astype(int)
    count = np.clip(np.ceil((np.maximum(y1, y2) - y0) / pitch - 0.5), 0, rows).astype(int) - first
    e = np.repeat(np.arange(count.size), count)     # one for each place an edge crosses a line
    row = first[e] + np.arange(e.size) - np.repeat(np.cumsum(count) - count, count)
    x = x1[e] + (y0 + pitch * (row + 0.5) - y1[e]) * (x2[e] - x1[e]) / (y2[e] - y1[e])
    order = np.lexsort((x, row))
    return row[order][::2], x[order][::2], x[order][1::2]


def each(first, last):
    """For every i, the numbers first[i] to last[i] - 1: which i, and the number."""
    count = np.maximum(last - first, 0)
    i = np.repeat(np.arange(count.size), count)
    return i, first[i] + np.arange(i.size) - np.repeat(np.cumsum(count) - count, count)


def groups(n, a, b):
    """One number for each of n nodes, the same for all that the pairs (a, b) join: the smallest of them."""
    group = np.arange(n)
    while True:
        low = np.minimum(group[a], group[b])
        if (group[a] == low).all() and (group[b] == low).all():
            return group
        np.minimum.at(group, group[a], low)
        np.minimum.at(group, group[b], low)
        while (group != group[group]).any():
            group = group[group]


class Grid:
    """One layer's copper on FINE sample lines through each row of cells, cut at the borders of the cells.

    Every separate patch of copper in a cell is a node of its own, so a gap narrower than a cell stays a gap.
    The copper is first made thinner by half a sample on every edge: a whole number of samples then never adds
    up to more than the true width, and no two neighbouring lines see copper straight across a gap.
    """

    def __init__(self, polys, x0, y0, step, shape):
        self.x0, self.y0, self.step, self.shape = x0, y0, step, shape
        self.wide = (shape[1] + 1) * step      # to put all lines end to end, for searching
        thin = pcbnew.SHAPE_POLY_SET(polys)
        thin.Deflate(int(step / FINE / 2) + 1, pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, ERR)
        line, left, right = spans(thin, y0, step / FINE, shape[0] * FINE)
        i, col = each(np.clip(np.floor((left - x0) / step), 0, shape[1]).astype(int),
                      np.clip(np.ceil((right - x0) / step), 0, shape[1]).astype(int))
        line, left, right = line[i], np.maximum(left[i], x0 + step * col), np.minimum(right[i], x0 + step * (col + 1))
        self.left, self.right = line * self.wide + (left - x0), line * self.wide + (right - x0)
        cell = line * shape[1] + col
        # the pieces on the next line in the same column
        under = cell + shape[1]
        up, down = each(np.searchsorted(cell, under, "left"), np.searchsorted(cell, under, "right"))
        over = np.minimum(right[up], right[down]) - np.maximum(left[up], left[down])
        up, down, over = up[over > 0], down[over > 0], over[over > 0]
        same = line[up] // FINE == line[down] // FINE      # both in one cell
        _, self.patch = np.unique(groups(line.size, up[same], down[same]), return_inverse=True)
        self.count = int(self.patch.max()) + 1 if line.size else 0
        # links: along a line across a border, and from the last line of a cell to the first of the next
        along = np.flatnonzero(i[:-1] == i[1:])
        self.i = self.patch[np.concatenate([along, up[~same]])]
        self.j = self.patch[np.concatenate([along + 1, down[~same]])]
        self.share = np.concatenate([np.full(along.size, 1 / FINE), over[~same] / step])

    def under(self, polys):
        """The patches that share copper with the polygons."""
        line, left, right = spans(polys, self.y0, self.step / FINE, self.shape[0] * FINE)
        end = self.shape[1] * self.step
        left, right = (line * self.wide + np.clip(x - self.x0, 0, end) for x in (left, right))
        _, found = each(np.searchsorted(self.right, left, "right"), np.searchsorted(self.left, right, "left"))
        return np.unique(self.patch[found])


def solve(n, i, j, g, one, zero):
    """Potentials of a resistor network with node `one` at 1 and `zero` at 0, by conjugate gradients."""
    diag = np.bincount(i, g, n) + np.bincount(j, g, n)
    free = diag > 0
    free[[one, zero]] = False
    v = np.zeros(n)
    v[one] = 1.0

    def times(x):
        d = g * (x[i] - x[j])
        return np.where(free, np.bincount(i, d, n) - np.bincount(j, d, n), 0.0)

    r = -times(v)
    inv = np.where(free, 1.0 / np.where(diag > 0, diag, 1), 0.0)
    z = inv * r
    p, rz = z.copy(), r @ z
    limit = 1e-9 * np.linalg.norm(r)
    for _ in range(20 * int(math.sqrt(n)) + 2000):
        if np.linalg.norm(r) <= limit:
            break
        ap = times(p)
        a = rz / (p @ ap)
        v += a * p
        r -= a * ap
        z = inv * r
        rz, old = r @ z, rz
        p = z + (rz / old) * p
    else:
        raise ValueError("the resistance did not converge")
    current = g * (v[i] - v[j])
    return v, (np.bincount(i, current, n) - np.bincount(j, current, n))[one]


def hole_of(pad):
    s = pcbnew.SHAPE_POLY_SET()
    pad.TransformHoleToPolygon(s, 0, ERR, pcbnew.ERROR_INSIDE)
    return s


def path_ohms(net, a, b, thick, grid):
    """Resistance from the pads `a` to the pads `b` on a square grid.

    Those pads and the vias are perfect joins. Any other pad is ordinary copper; a plated one also joins the
    layers at its hole.

    Two patches conduct as much as the copper they share on the border of their cells, so a narrow track is
    never read as wider.
    """
    rho = 1.724e-05     # Ω·mm
    layers = list(net.names)
    copper = [net.copper(l) for l in layers]
    boxes = [p.box for c in copper for p in pieces(c)]
    x0, y0 = min(b_[0] for b_ in boxes), min(b_[1] for b_ in boxes)
    x1, y1 = max(b_[2] for b_ in boxes), max(b_[3] for b_ in boxes)
    step = nm(grid)
    shape = (int((y1 - y0) // step) + 1, int((x1 - x0) // step) + 1)
    if shape[0] * shape[1] * len(layers) > 20_000_000:
        raise ValueError("the net is too large for the grid")
    grids = [Grid(c, x0, y0, step, shape) for c in copper]
    first = np.cumsum([0] + [g.count for g in grids])     # the number of each layer's first patch
    if first[-1] > 2_000_000:
        raise ValueError("the net is too large for the grid")

    source, load = first[-1], first[-1] + 1
    a_ids, b_ids = {p.id for p in net.pads(a)}, {p.id for p in net.pads(b)}
    one_of, other = [], []      # the patches joined into one node
    for item in net.items:
        if item.kind not in ("pad", "via"):
            continue
        end = [source] if item.id in a_ids else [load] if item.id in b_ids else []
        if end or item.kind == "via":
            shape_of = item.shape
        elif net.joins(item):
            hole = hole_of(item.obj)
            shape_of = lambda l: hole
        else:
            continue
        found = [first[k] + grids[k].under(shape_of(l)) for k, l in enumerate(layers) if l in item.layers]
        group = np.concatenate(found + [end]).astype(int)
        one_of.append(group[1:])
        other.append(np.repeat(group[:1], max(group.size - 1, 0)))
    roots = groups(first[-1] + 2, np.concatenate(one_of), np.concatenate(other))

    i = roots[np.concatenate([first[k] + g.i for k, g in enumerate(grids)])]
    j = roots[np.concatenate([first[k] + g.j for k, g in enumerate(grids)])]
    g = np.concatenate([thick.get(net.names[l], 0) / rho * grid_.share for l, grid_ in zip(layers, grids)])
    one, zero = roots[source], roots[load]
    keep = (i != j) & (g > 0)
    pairs, at = np.unique(np.minimum(i, j)[keep] * roots.size + np.maximum(i, j)[keep], return_inverse=True)
    i, j, g = pairs // roots.size, pairs % roots.size, np.bincount(at, g[keep], pairs.size)
    # only the copper the source can reach has a potential
    part = groups(roots.size, i, j)
    if one == zero or not g.size or part[zero] != part[one]:
        raise ValueError("the grid does not show a way from source to load")
    on = part[i] == part[one]
    i, j, g = i[on], j[on], g[on]
    used, at = np.unique(np.concatenate([i, j, [one, zero]]), return_inverse=True)     # copper only, not the whole box
    _, amps = solve(used.size, at[:i.size], at[i.size:-2], g, at[-2], at[-1])
    return 1.0 / amps


# ---- a ring without this net's copper around one end, and the strip that crosses it --------------

def overlaps(a, b):
    both = pcbnew.SHAPE_POLY_SET(a)
    both.BooleanIntersection(b)
    return both.OutlineCount() > 0


def grown(shape, by):
    s = pcbnew.SHAPE_POLY_SET(shape)
    s.Inflate(nm(by), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, ERR)
    return s


def hull(points):
    """The convex outline around the points."""
    def turn(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    points = sorted(set(points))
    out = []
    for run in (points, points[::-1]):
        half = []
        for p in run:
            while len(half) > 1 and turn(half[-2], half[-1], p) <= 0:
                half.pop()
            half.append(p)
        out += half[:-1]
    return out


def area_around(pads, r):
    """One area around the pads, each grown by r."""
    return polygon(hull([q for p in pads for l in p.layers for o in pieces(grown(p.shape(l), r))
                         for q in ring(o.polys.Outline(o.i))]))


class Refused(ValueError):
    def __init__(self, code, reason):
        super().__init__(reason)
        self.code = code


def leading_round(sides, on_ground=False):
    """The other nets that parts join on both sides of a gap: together they may lead the current round it.

    `sides` says of each pad which side of the gap it is on.
    """
    passes, found = PASSES_GROUND if on_ground else PASSES, {}
    for p, side in sides:
        if letters(p.ref) in passes:
            for other_net in p.links:
                if on_ground or not ground(other_net):
                    found.setdefault(other_net, set()).add(side)
    return sorted(n for n, both in found.items() if len(both) == 2)


def via_groups(net, a, b):
    """Groups of vias that join the same two pieces of copper and that the current cannot do without.

    Each group keeps the via nearest its middle. `bridged` names what may be another way once the rest are gone too.
    """
    vias = sorted((i for i in net.items if i.kind == "via"), key=lambda i: i.id)
    every = frozenset(v.id for v in vias)
    if not vias or net.joined(a, b, without=every):
        return {"needs": False, "groups": []}
    find, touched = net.linked(without=every)
    by = {}
    for v in vias:
        pair = frozenset(find(n) for n in touched(v))
        if len(pair) == 2:
            by.setdefault(pair, []).append(v)
    out = []
    for group in sorted((g for g in by.values() if len(g) > 1), key=lambda g: g[0].id):
        ids = {v.id for v in group}
        if net.joined(a, b, without=ids):
            continue
        at = {v.id: xy(v.obj.GetPosition()) for v in group}
        middle = [sum(p[k] for p in at.values()) / len(at) for k in (0, 1)]
        keep = min(group, key=lambda v: (round(math.dist(at[v.id], middle)), v.id))
        find, touched = net.linked(without=ids)
        ends = [{find(n) for p in net.pads(names) for n in touched(p)} for names in (a, b)]
        sides = [(p, k) for p in net.items if p.kind == "pad" for k in (0, 1) if ends[k] & {find(n) for n in touched(p)}]
        parts = {}
        for p, side in sides:
            parts.setdefault(p.part, (p.ref, set()))[1].add(side)
        bridged_ = sorted(ref for ref, both in parts.values() if len(both) == 2) or leading_round(sides)
        rest = [at[i] for i in ids - {keep.id}]
        out.append({"ids": sorted(ids), "keep": keep.id, "bridged": bridged_, "drill": keep.obj.GetDrillValue() / 1e6,
                    "at": [round(c / 1e6, 4) for c in at[keep.id]],
                    "xy": [round(sum(p[k] for p in rest) / len(rest) / 1e6, 4) for k in (0, 1)]})
    return {"needs": True, "groups": out, "depth": net.board.GetDesignSettings().GetBoardThickness() / 1e6}


def grounds(board, source, load):
    """For each ground the load's parts have pads on: those pads, the pads that could take the current back, and
    the ground pads of the source's parts."""
    refs = [{p.split(".")[0] for p in names} for names in (source, load)]
    pads = [(f.GetReference(), p.GetNumber(), p.GetNetname()) for f in board.GetFootprints() for p in f.Pads()
            if ground(p.GetNetname())]

    def named(net, wanted):
        return sorted({f"{ref}.{number}" for ref, number, n in pads if n == net and wanted(ref)})

    return {"nets": {net: {"inner": named(net, lambda ref: ref in refs[1]),
                           "other": named(net, lambda ref: ref not in refs[1] and ref.upper().startswith(CARRIERS)),
                           "source": named(net, lambda ref: ref in refs[0] - refs[1])}
                     for net in sorted({n for ref, _, n in pads if ref in refs[1]})}}


def cut(net, inner, other, r, band, on_ground=False):
    """A band without the net's copper around the pads `inner`: what to change, and which pads it took inside."""
    pads = [i for i in net.items if i.kind == "pad"]
    near_end, far_end = net.pads(inner), {p.id for p in net.pads(other)}
    taken = {p.id for p in near_end}
    while True:
        inside = area_around([p for p in pads if p.id in taken], r)
        outside = grown(inside, band)
        met = {p.part for p in pads if p.id not in taken and any(overlaps(p.shape(l), outside) for l in p.layers)}
        met |= {p.part for p in pads if p.id in taken}
        more = {p.id for p in pads if p.part in met} - taken
        if not more:
            break
        taken |= more
        if more & far_end:
            raise Refused("ring_meets_other_end", "the ring reaches the other end of the supply")
    if taken & far_end:
        raise Refused("ring_meets_other_end", "the ring reaches the other end of the supply")
    if on_ground:
        allowed = {p.part for p in near_end}
        for p in pads:
            if p.id in taken and p.part not in allowed and (letters(p.ref) not in PASSIVE
                                                              or sum(q.part == p.part for q in pads) > 2):
                raise Refused("ring_meets_other_end", f"{p.ref} would be inside the ring, and current could return through it")
    round_ = leading_round([(p, p.id in taken) for p in pads], on_ground)
    if round_:
        raise Refused("parallel_path", f"parts on both sides of the ring join {', '.join(round_)}, which may be a parallel way")

    band_area = pcbnew.SHAPE_POLY_SET(outside)
    band_area.BooleanSubtract(inside)
    if not any(overlaps(f, band_area) for fills in net.fills.values() for f in fills):
        raise Refused("no_pour", "no pour of the net meets the ring")
    zones = {}
    for z in net.board.Zones():
        if z.GetIsRuleArea() or z.GetNetname() != net.name or not overlaps(z.Outline(), band_area):
            continue
        left = pcbnew.SHAPE_POLY_SET(z.Outline())
        left.BooleanSubtract(band_area)
        left.Simplify()
        zones[z.m_Uuid.AsString()] = [[[[x / 1e6, y / 1e6] for x, y in ring(c)] for c in
                                      [left.Outline(i)] + [left.Hole(i, h) for h in range(left.HoleCount(i))]]
                                     for i in range(left.OutlineCount())]
    for l, fills in net.fills.items():
        for k, f in enumerate(fills):
            fills[k] = pcbnew.SHAPE_POLY_SET(f)
            fills[k].BooleanSubtract(band_area)
    net.cache.clear()
    there = [i for i in net.items if i.kind in ("track", "via") and any(overlaps(i.shape(l), band_area) for l in i.layers)]
    remove = {i.id for i in there}
    if net.joined(inner, other, without=remove):
        raise Refused("parallel_path", "there is a parallel way past the ring")

    def width(i):
        return i.obj.GetWidth(i.layers[0]) if i.kind == "via" else i.obj.GetWidth()

    for i in sorted(there, key=lambda i: (-width(i), i.id)):
        if not net.joined(inner, other, without=remove - {i.id}):
            remove.discard(i.id)
    return {"zones": zones, "remove": sorted(remove), "taken": sorted(taken)}


class Line:
    """A closed outline, followed by the distance along it."""

    def __init__(self, points):
        self.points = points + points[:1]
        self.cum = [0.0]
        for a, b in zip(self.points, self.points[1:]):
            self.cum.append(self.cum[-1] + math.dist(a, b))
        self.length = self.cum[-1]

    def segment(self, at):
        at %= self.length
        i = min(max(int(np.searchsorted(self.cum, at, "right")), 1), len(self.points) - 1)
        a, b = self.points[i - 1], self.points[i]
        f = (at - self.cum[i - 1]) / (self.cum[i] - self.cum[i - 1] or 1)
        return a, b, (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)

    def nearest(self, p):
        """(distance to p, distance along, point) of the place on the line nearest to p."""
        best = None
        for i, (a, b) in enumerate(zip(self.points, self.points[1:])):
            dx, dy = b[0] - a[0], b[1] - a[1]
            n = dx * dx + dy * dy
            f = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n)) if n else 0.0
            q = (a[0] + dx * f, a[1] + dy * f)
            found = math.dist(p, q), self.cum[i] + f * (self.cum[i + 1] - self.cum[i]), q
            best = min(best or found, found)
        return best

    def between(self, start, end):
        """The corners passed going from `start` to `end`."""
        turns = range(int(start // self.length), int(end // self.length) + 1)
        return [p for t in turns for p, c in zip(self.points[:-1], self.cum) if start < c + t * self.length < end]


def unit(dx, dy):
    n = math.hypot(dx, dy) or 1.0
    return dx / n, dy / n


def fewer(points, tolerance):
    """The same line with the corners that hardly matter left out (Douglas-Peucker)."""
    if len(points) < 3:
        return points
    a, b = points[0], points[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)
    off = [abs(dx * (p[1] - a[1]) - dy * (p[0] - a[0])) / n if n else math.dist(a, p) for p in points[1:-1]]
    far = max(range(len(off)), key=off.__getitem__)
    if off[far] <= tolerance:
        return [a, b]
    return fewer(points[:far + 2], tolerance)[:-1] + fewer(points[far + 1:], tolerance)


def paths(inside, band, length, width):
    """The strips of this free length and width that could cross the ring, one for each place they may start.

    Straight out when the ring is as wide as the length, else out to the middle of the ring, along it and out.
    """
    band, length = nm(band), nm(length)
    edge = Line(ring(inside.Outline(0)))
    wider = grown(inside, band / 2e6)       # kept: an outline dies with its polygon
    middle = Line(ring(wider.Outline(0)))
    reach = max(nm(OVERLAP), nm(width) / 2)
    follow = max(length - band, 0)
    if follow and (nm(width) > band - 2 * nm(SIDE_GAP) or follow > middle.length - nm(width) - nm(1.0)):
        return
    centre = [sum(p[k] for p in edge.points[:-1]) / (len(edge.points) - 1) for k in (0, 1)]
    for n in range(int(edge.length // nm(STARTS))):
        a, b, s = edge.segment(n * nm(STARTS))
        out = unit(b[1] - a[1], a[0] - b[0])
        if (s[0] - centre[0]) * out[0] + (s[1] - centre[1]) * out[1] < 0:
            out = -out[0], -out[1]

        def beyond(p, normal, by):
            return p[0] + normal[0] * by, p[1] + normal[1] * by

        first = beyond(s, out, -reach)
        if not follow:
            yield [first, beyond(s, out, band + reach)]
            continue
        mid = beyond(s, out, band / 2)
        at = middle.nearest(mid)[1]
        q = middle.segment(at + follow)[2]
        h = edge.nearest(q)[2]
        away = unit(q[0] - h[0], q[1] - h[1])
        yield [first] + fewer([mid] + middle.between(at, at + follow) + [q], nm(BEND)) + [beyond(q, away, band / 2 + reach)]


def strip_shape(board, layer, points, width):
    shapes = []
    for a, b in zip(points, points[1:]):
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(point(*a))
        t.SetEnd(point(*b))
        t.SetWidth(nm(width))
        t.SetLayer(layer)
        s = pcbnew.SHAPE_POLY_SET()
        t.TransformShapeToPolygon(s, layer, 0, ERR, pcbnew.ERROR_OUTSIDE)
        shapes.append(s)
    return union(shapes)


def obstacles(net, layer, band_area, clear):
    """Everything on the layer near the ring that a new strip must stay away from, each grown by the clearance it
    asks for."""
    board, out = net.board, []
    window = band_area.BBox()
    window.Inflate(nm(NEAR))      # further than any strip and its clearance reach from the ring

    def near_ring(item):
        return window.Intersects(item.GetBoundingBox())

    def add(shape, item=None):
        own = item.GetOwnClearance(layer) if item is not None else 0
        out.append(grown(shape, max(nm(clear), own) / 1e6))

    mine = {i.id: i for i in net.items}
    for t in board.GetTracks():
        item = mine.get(t.m_Uuid.AsString())
        if t.IsOnLayer(layer) and near_ring(t) and (item is None or overlaps(item.shape(layer), band_area)):
            add(outline_of(t, layer), t)
    for f in board.GetFootprints():
        for p in f.Pads():
            if p.GetNetname() == net.name or not near_ring(p):
                continue
            if p.IsOnLayer(layer):
                add(outline_of(p, layer), p)
            if p.GetDrillSizeX():
                add(hole_of(p), p)
    for d in [*board.GetDrawings(), *(g for f in board.GetFootprints() for g in [*f.GraphicalItems(), *f.GetFields()])]:
        if d.GetLayer() == layer and near_ring(d):
            add(outline_of(d, layer) if type(d) is pcbnew.PCB_SHAPE else box(d.GetBoundingBox()))
    for z in [*board.Zones(), *(z for f in board.GetFootprints() for z in f.Zones())]:
        if z.GetIsRuleArea() and z.GetDoNotAllowTracks() and z.IsOnLayer(layer):
            out.append(pcbnew.SHAPE_POLY_SET(z.Outline()))
    return union(out)


def route(net, inner, other, taken, r, band, tries, clear, edge):
    """The first few strips that fit, on the board whose ring is cut.

    Each try is (layer, free length, width). A strip starts in copper joined to `inner` and ends in copper joined
    to `other`, keeps the clearance to everything else and stays on the board.
    """
    board = net.board
    pads = [i for i in net.items if i.id in set(taken)]
    inside = area_around(pads, r)
    band_area = grown(inside, band)
    band_area.BooleanSubtract(inside)
    # what the net's own copper asks for: its net class, or more
    clear = max([clear] + [i.obj.GetOwnClearance(l) / 1e6 for i in net.items if i.kind != "drawing" for l in i.layers])
    outline = pcbnew.SHAPE_POLY_SET()
    if not board.GetBoardPolygonOutlines(outline, False) or not outline.OutlineCount():
        raise Refused("no_route", "the board has no outline")
    outline.Deflate(nm(max(edge, clear)), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, ERR)
    find, touched = net.linked()
    ends = [{find(n) for p in net.pads(names) for n in touched(p)} for names in (inner, other)]
    layers = {name: l for l, name in net.names.items()}
    around, found = {}, []
    for name, length, width in tries:
        layer = layers[name]
        if layer not in around:
            around[layer] = obstacles(net, layer, band_area, clear)
        here = net.pieces(layer, 0.0, frozenset())

        def on(p, roots):
            around_p = [(p[0] + x * nm(INSIDE), p[1] + y * nm(INSIDE)) for x, y in EIGHT]
            return any(piece.has(p) and find((layer, n)) in roots and all(map(piece.has, around_p)) for n, piece in enumerate(here))

        fit = []
        for points in paths(inside, band, length, width):
            points = [(round(x), round(y)) for x, y in points]
            points = points[:1] + [q for p, q in zip(points, points[1:]) if q != p]
            if not (on(points[0], ends[0]) and on(points[-1], ends[1])):
                continue
            shape = strip_shape(board, layer, points, width)
            if overlaps(shape, around[layer]):
                continue
            off_board = pcbnew.SHAPE_POLY_SET(shape)
            off_board.BooleanSubtract(outline)
            if off_board.OutlineCount():
                continue
            fit.append(points)
        if fit:
            order = dict.fromkeys([len(fit) // 2, 0, *range(len(fit))])      # the middle one, the first, then the rest
            found += [{"layer": name, "width": width, "points": [[x / 1e6, y / 1e6] for x, y in fit[k]]} for k in order]
        if len(found) >= TRIES:
            break
    if not found:
        raise Refused("no_route", "no strip fits across the ring")
    return {"strips": found[:TRIES]}


# ---- jobs ------------------------------------------------------------------------------------------

def run(job):
    board = pcbnew.LoadBoard(job["pcb"])
    if job["job"] == "grounds":
        return grounds(board, job["source"], job["load"])
    net = Net(board, job["net"])
    a, b = job["source"], job["load"]
    what = job["job"]
    if what == "drawn":
        return {}       # reading the net was the check
    if what == "joined":
        return {"joined": net.joined(a, b)}
    if what == "chains":
        if not net.joined(a, b):
            return {"joined": False}
        found = chains(net, a, b)
        return {"joined": True, "tracks": sum(i.kind == "track" for i in net.items), "chains": found,
                "middles": [halfway(net, c) for c in found]}
    if what == "measure":
        out = {"joined": net.joined(a, b), "neck": net.neck(a, b)}
        if job.get("ids"):
            out["free"] = free_strip(net, job["ids"], a, b)
        return out
    if what == "vias":
        return via_groups(net, a, b)
    if what == "ring":
        return cut(net, job["inner"], job["other"], job["r"], job["band"], job.get("on_ground", False))
    if what == "route":
        return route(net, job["inner"], job["other"], job["taken"], job["r"], job["band"], job["tries"], job["clear"],
                     job["edge"])
    if what == "path":
        vias = [i for i in net.items if i.kind == "via"]
        needs = bool(vias) and not net.joined(a, b, without=[v.id for v in vias])
        return {"ohms": path_ohms(net, a, b, job["thick"], job["grid"]), "needs_vias": needs,
                "drill": min(v.obj.GetDrillValue() for v in vias) / 1e6 if vias else None,
                "depth": board.GetDesignSettings().GetBoardThickness() / 1e6}
    raise ValueError(f"no such job: {what}")


if __name__ == "__main__":
    code = 0
    try:
        with open(sys.argv[1], encoding="utf-8") as f:
            job = json.load(f)
        try:
            answer = run(job)
        except ValueError as e:
            answer = {"error": str(e), **({"code": e.code} if hasattr(e, "code") else {})}
        with open(sys.argv[2], "w", encoding="utf-8") as f:
            json.dump(answer, f)
    except BaseException:
        import traceback
        traceback.print_exc()
        code = 1
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)     # a normal exit can hang
