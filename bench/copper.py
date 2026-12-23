"""Measures the copper of one net with KiCad's own shapes, for planting faults and proving them.

    python copper.py job.json answer.json

One process answers one question and only reads the board. Only this file of bench/ imports pcbnew.
Units in and out are mm; layer names are the standard ones ("F.Cu").
"""
import json
import math
import os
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


def union(shapes):
    s = pcbnew.SHAPE_POLY_SET()
    for shape in shapes:
        s.BooleanAdd(shape)
    s.Simplify()
    return s


def ring(chain):
    return [(chain.CPoint(i).x, chain.CPoint(i).y) for i in range(chain.PointCount())]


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
    def __init__(self, obj, kind, layers, pad=None):
        self.obj, self.kind, self.layers, self.pad = obj, kind, layers, pad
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


class Net:
    def __init__(self, board, name):
        self.board = board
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
                    self.items.append(Item(p, "pad", on, pad=f"{f.GetReference()}.{p.GetNumber()}"))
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
        self.cache = {}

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

    def joined(self, a, b, shrink=0.0, without=()):
        """Whether one of the pads `a` reaches one of the pads `b` through this net's copper."""
        without = frozenset(without)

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
    """The centre line of a chain as one run of points per track, in order from one free end."""
    left = sorted(tracks, key=lambda t: t.id)
    degree = lambda p: sum(near(p, q) for t in left for q in ends(t))
    first = next(((t, k) for t in left for k in (0, 1) if degree(ends(t)[k]) == 1), (left[0], 0))
    runs, at = [], ends(first[0])[first[1]]
    while left:
        t, k = next(((t, k) for t in left for k in (0, 1) if near(at, ends(t)[k])), (left[0], 0))
        left.remove(t)
        pts = centre(t, step)
        runs.append(pts if k == 0 else pts[::-1])
        at = runs[-1][-1]
    return runs


def free_strip(net, ids):
    """The strip `ids` without everything else of the net on its layer."""
    strip = [i for i in net.items if i.id in ids]
    if len(strip) != len(set(ids)) or len({i.layers[0] for i in strip}) != 1:
        raise ValueError("the strip's tracks are not all on one layer of this net")
    layer = strip[0].layers[0]
    free = union([i.shape(layer) for i in strip])
    # a loop is a hole in the strip's own shape; a pad or via inside a wide strip only leaves a hole in the free part
    loops = sum(p.holes() for p in pieces(free))
    free.BooleanSubtract(net.copper(layer, frozenset(ids)))
    free.Simplify()
    all_pieces = pieces(free)
    total = sum(p.area() for p in all_pieces)
    real = [p for p in all_pieces if p.area() >= SCRAP * total]
    step = nm(STEP)
    runs = walk(strip, step)
    out = {"layer": net.names[layer], "outer": layer in (pcbnew.F_Cu, pcbnew.B_Cu), "pieces": len(real),
           "loops": loops, "area": 0.0, "length": 0.0, "mid": None,
           "widths": sorted({i.obj.GetWidth() / 1e6 for i in strip}),
           "line": [[round(x / 1e6, 4), round(y / 1e6, 4)] for t in strip_line(strip, step) for x, y in t]}
    if real:
        big = max(real, key=Piece.area)
        inside = []
        for run in runs:
            for p, q in zip(run, run[1:]):
                m = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
                if big.has(m):
                    inside.append((m, math.dist(p, q)))
        length = sum(d for _, d in inside)
        out.update(area=big.area(), length=length / 1e6)
        gone = 0.0
        for m, d in inside:
            gone += d
            if gone >= length / 2:
                out["mid"] = [round(m[0] / 1e6, 4), round(m[1] / 1e6, 4)]
                break
    return out


def strip_line(strip, step):
    """The points of the strip for the record: corners, and arcs every millimetre."""
    for run in walk(strip, nm(1.0)):
        arc = any(isinstance(i.obj, pcbnew.PCB_ARC) and {run[0], run[-1]} == {*map(tuple, ends(i))} for i in strip)
        yield run if arc else [run[0], run[-1]]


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


# ---- the whole way from source to load -----------------------------------------------------------

def fill(polys, x0, y0, step, shape):
    """The cells whose centres are inside the polygons."""
    out = np.zeros(shape, bool)
    edges = []
    for i in range(polys.OutlineCount()):
        rings = [ring(polys.Outline(i))] + [ring(polys.Hole(i, h)) for h in range(polys.HoleCount(i))]
        for r in rings:
            edges += [(*p, *q) for p, q in zip(r, r[1:] + r[:1])]
    if not edges:
        return out
    e = np.array(edges, float)
    ys = y0 + step * (np.arange(shape[0]) + 0.5)
    rows = np.flatnonzero((ys >= e[:, [1, 3]].min()) & (ys <= e[:, [1, 3]].max()))
    for row in rows:
        y = ys[row]
        hit = e[(e[:, 1] <= y) != (e[:, 3] <= y)]
        xs = np.sort(hit[:, 0] + (y - hit[:, 1]) * (hit[:, 2] - hit[:, 0]) / (hit[:, 3] - hit[:, 1]))
        for left, right in zip(xs[::2], xs[1::2]):
            c0 = max(0, math.ceil((left - x0) / step - 0.5))
            c1 = min(shape[1], math.floor((right - x0) / step - 0.5) + 1)
            out[row, c0:c1] = True
    return out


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


def path_ohms(net, a, b, thick, grid):
    """Resistance from the pads `a` to the pads `b` on a square grid; vias and pads are perfect joins."""
    rho = 1.724e-05     # Ω·mm
    layers = list(net.names)
    copper = [net.copper(l) for l in layers]
    boxes = [p.box for c in copper for p in pieces(c)]
    x0, y0 = min(b_[0] for b_ in boxes), min(b_[1] for b_ in boxes)
    x1, y1 = max(b_[2] for b_ in boxes), max(b_[3] for b_ in boxes)
    step = nm(grid)
    shape = (int((y1 - y0) // step) + 1, int((x1 - x0) // step) + 1)
    cells = np.array([fill(c, x0, y0, step, shape) for c in copper])
    if cells.sum() > 2_000_000:
        raise ValueError("the net is too large for the grid")
    index = np.arange(cells.size).reshape(cells.shape)
    node = np.arange(cells.size + 2)        # two more: the source and the load

    def find(x):
        while node[x] != x:
            node[x] = node[node[x]]
            x = node[x]
        return x

    def cells_of(item):
        found = []
        for k, l in enumerate(layers):
            if l not in item.layers:
                continue
            shape_ = item.shape(l)
            inside = index[k][fill(shape_, x0, y0, step, shape) & cells[k]]
            if not inside.size:     # smaller than a cell: the copper cell nearest to it
                at = item.obj.GetPosition()
                rows, cols = np.nonzero(cells[k])
                if rows.size:
                    d = (x0 + step * (cols + 0.5) - at.x) ** 2 + (y0 + step * (rows + 0.5) - at.y) ** 2
                    if d.min() <= step ** 2:
                        inside = index[k][rows[d.argmin()], cols[d.argmin()]][None]
            found += inside.tolist()
        return found

    source, load = cells.size, cells.size + 1
    a_ids, b_ids = {p.id for p in net.pads(a)}, {p.id for p in net.pads(b)}
    for item in net.items:
        if item.kind == "track":
            continue
        found = cells_of(item)
        if item.id in a_ids:
            found.append(source)
        elif item.id in b_ids:
            found.append(load)
        plated = net.joins(item)
        groups = [found] if plated or item.id in a_ids | b_ids else [[c for c in found if c // (shape[0] * shape[1]) == k]
                                                                     for k in range(len(layers))]
        for group in groups:
            for c in group[1:]:
                node[find(c)] = find(group[0])
    roots = np.array([find(x) for x in range(node.size)])
    i, j, g = [], [], []
    for k, l in enumerate(layers):
        conductance = thick.get(net.names[l], 0) / rho
        for first, second, on in ((index[k][:, :-1], index[k][:, 1:], cells[k][:, :-1] & cells[k][:, 1:]),
                                  (index[k][:-1], index[k][1:], cells[k][:-1] & cells[k][1:])):
            if on.any():
                i.append(roots[first[on]])
                j.append(roots[second[on]])
                g.append(np.full(int(on.sum()), conductance))
    one, zero = roots[source], roots[load]
    if not i or one == zero:
        raise ValueError("the grid does not show a way from source to load")
    i, j, g = np.concatenate(i), np.concatenate(j), np.concatenate(g)
    keep = i != j
    i, j, g = i[keep], j[keep], g[keep]
    # only the copper the source can reach has a potential
    for x, y in zip(i.tolist(), j.tolist()):
        x, y = find(x), find(y)
        if x != y:
            node[x] = y
    part = np.array([find(x) for x in range(node.size)])
    if part[zero] != part[one]:
        raise ValueError("the grid does not show a way from source to load")
    on = part[i] == part[one]
    i, j, g = i[on], j[on], g[on]
    used, at = np.unique(np.concatenate([i, j, [one, zero]]), return_inverse=True)     # copper only, not the whole box
    _, amps = solve(used.size, at[:i.size], at[i.size:-2], g, at[-2], at[-1])
    return 1.0 / amps


# ---- jobs ------------------------------------------------------------------------------------------

def run(job):
    board = pcbnew.LoadBoard(job["pcb"])
    net = Net(board, job["net"])
    a, b = job["source"], job["load"]
    what = job["job"]
    if what == "joined":
        return {"joined": net.joined(a, b)}
    if what == "chains":
        if not net.joined(a, b):
            return {"joined": False}
        return {"joined": True, "tracks": sum(i.kind == "track" for i in net.items), "chains": chains(net, a, b)}
    if what == "measure":
        out = {"joined": net.joined(a, b), "neck": net.neck(a, b)}
        if job.get("ids"):
            out["free"] = free_strip(net, job["ids"])
        return out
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
            answer = {"error": str(e)}
        with open(sys.argv[2], "w", encoding="utf-8") as f:
            json.dump(answer, f)
    except BaseException:
        import traceback
        traceback.print_exc()
        code = 1
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)     # a normal exit can hang
