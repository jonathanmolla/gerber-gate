"""DC resistance of one net's copper.

Tracks are exact 1-D resistors between the points where copper joins. Poured zones are a
finite-volume grid whose cell faces use the exact copper length crossing them, so a pour of
any width conducts correctly. Vias are barrels between layers. Pads are equipotential.
"""
import math
from dataclasses import dataclass, field

import numpy as np

try:
    from scipy.sparse import coo_matrix, csc_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.sparse.linalg import splu
except ImportError:            # optional: without it the same networks are solved step by step, which takes several times longer
    splu = None

RHO_20C = 1.724e-5        # ohm mm, annealed copper (IACS)
TCR = 0.00393
MAX_CELLS = 700_000


class SolveError(RuntimeError):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status = status


@dataclass
class Element:
    kind: str             # "track", "via", "pour"
    label: str
    layer: str
    a: int
    b: int
    ohms: float
    uuid: str = ""
    width: float = 0.0
    p: tuple = None
    q: tuple = None


@dataclass
class Result:
    drop: dict                               # load name -> worst pin drop, V
    per_pin: dict
    shares: dict = field(default_factory=dict)    # load -> [(group, volts)]
    elements: list = field(default_factory=list)
    current: np.ndarray = None
    nodes: int = 0
    volts: dict = field(default_factory=dict)      # id(pad) -> V
    watts: float = 0.0
    broken: dict = field(default_factory=dict)     # load -> why it gets no current


class _Union:
    def __init__(self):
        self.p, self.xyz = [], []

    def new(self, x, y, layer):
        self.p.append(len(self.p))
        self.xyz.append((x, y, layer))
        return len(self.p) - 1

    def new_block(self, x, y, layer):
        i = len(self.p)
        self.p.extend(range(i, i + len(x)))
        self.xyz.extend(zip(x.tolist(), y.tolist(), [layer] * len(x)))
        return i

    def find(self, a):
        p = self.p
        while p[a] != a:
            p[a] = p[p[a]]
            a = p[a]
        return a

    def join(self, a, b):
        a, b = self.find(a), self.find(b)
        if a != b:
            self.p[max(a, b)] = min(a, b)


def inside(poly, x, y):
    r, n = False, len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            r = not r
    return r


def _project(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    return t, math.hypot(a[0] + t * dx - p[0], a[1] + t * dy - p[1])


def _beside(a, b, poly):
    """(t, distance) of the point of a-b nearest to a polygon that a-b does not enter."""
    near = [_project(p, a, b) for p in poly]
    near += [(t, _project(e, p, q)[1]) for t, e in ((0.0, a), (1.0, b)) for p, q in zip(poly, poly[1:] + poly[:1])]
    return min(near, key=lambda x: x[1])


def _near(pts, at, r, kept):
    """The edges of a pour that could be its nearest to a point, if any is within r. kept: a dict that remembers the edges as arrays.

    It only leaves edges out, with room to spare; the caller measures the rest exactly."""
    if id(pts) not in kept:
        a = np.array(pts, float)
        d = np.roll(a, -1, axis=0) - a
        kept[id(pts)] = a, d, np.maximum((d * d).sum(1), 1e-300)
    a, d, l2 = kept[id(pts)]
    v = np.subtract(at, a)
    t = np.clip((v * d).sum(1) / l2, 0, 1)
    v -= t[:, None] * d
    dist = np.hypot(v[:, 0], v[:, 1])
    least = float(dist.min())
    return [(pts[i], pts[(i + 1) % len(pts)]) for i in np.flatnonzero(dist <= least + 1e-6)] if least <= r + 1e-6 else []


def _cross(a, b, c, d):
    """Parameter on ab where it crosses cd, or None."""
    rx, ry, sx, sy = b[0] - a[0], b[1] - a[1], d[0] - c[0], d[1] - c[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-12:
        return None
    t = ((c[0] - a[0]) * sy - (c[1] - a[1]) * sx) / den
    u = ((c[0] - a[0]) * ry - (c[1] - a[1]) * rx) / den
    return (t, u) if 0 <= t <= 1 and 0 <= u <= 1 else None


def _apertures(polys, x0, y0, nx, ny, h, axis):
    """Copper fraction of each cell face normal to `axis` (0: x). Shape (lines, cells)."""
    lines, cells = (nx + 1, ny) if axis == 0 else (ny + 1, nx)
    o, c0 = (x0, y0) if axis == 0 else (y0, x0)
    L, G, Y = [], [], []
    for g, poly in enumerate(polys):
        p = np.asarray(poly, float)
        if axis:
            p = p[:, ::-1]
        q = np.roll(p, -1, axis=0)
        lo, hi = np.minimum(p[:, 0], q[:, 0]), np.maximum(p[:, 0], q[:, 0])
        i0 = np.ceil((lo - o) / h).astype(int)
        i1 = np.ceil((hi - o) / h).astype(int)            # half open, so vertices count once
        n = np.maximum(i1 - i0, 0)
        e = np.repeat(np.arange(len(p)), n)
        if not len(e):
            continue
        k = i0[e] + (np.arange(len(e)) - np.repeat(np.cumsum(n) - n, n))
        t = (o + k * h - p[e, 0]) / (q[e, 0] - p[e, 0])
        L.append(k)
        G.append(np.full(len(k), g))
        Y.append((p[e, 1] + t * (q[e, 1] - p[e, 1]) - c0) / h)
    out = np.zeros((lines, cells + 1))
    if not L:
        return out[:, :cells]
    L, G, Y = map(np.concatenate, (L, G, Y))
    s = np.lexsort((Y, G, L))
    L, Y = L[s], Y[s]
    k, a, b = L[::2], np.clip(Y[::2], 0, cells), np.clip(Y[1::2], 0, cells)
    ok = (k >= 0) & (k < lines) & (b > a)
    k, a, b = k[ok], a[ok], b[ok]
    ia, ib = np.floor(a).astype(int), np.floor(b).astype(int)
    same = ia == ib
    np.add.at(out, (k[same], ia[same]), (b - a)[same])
    d = ~same
    np.add.at(out, (k[d], ia[d]), (ia + 1 - a)[d])
    np.add.at(out, (k[d], ib[d]), (b - ib)[d])
    full = np.zeros((lines, cells + 2))
    np.add.at(full, (k[d], ia[d] + 1), 1.0)
    np.add.at(full, (k[d], ib[d]), -1.0)
    out += np.cumsum(full, axis=1)[:, :cells + 1]
    return np.clip(out[:, :cells], 0, 1)


class _Grid:
    def __init__(self, fills, pads, h):
        polys = [f.pts for f in fills]
        xs = [p[0] for q in polys for p in q]
        ys = [p[1] for q in polys for p in q]
        self.h = h
        # An offset origin keeps faces off the round coordinates that board edges use.
        self.x0, self.y0 = min(xs) - 1.37 * h, min(ys) - 1.41 * h
        self.nx = int((max(xs) - self.x0) / h) + 2
        self.ny = int((max(ys) - self.y0) / h) + 2
        if self.nx * self.ny > MAX_CELLS:
            raise SolveError("out_of_domain", f"the pour needs {self.nx * self.ny:,} cells at {h:.3f} mm")
        near = [q for p in pads for q in p.polys
                if any(self.x0 < x < self.x0 + self.nx * h and self.y0 < y < self.y0 + self.ny * h
                       for x, y in q)]
        fx = _apertures(polys, self.x0, self.y0, self.nx, self.ny, h, 0)
        fy = _apertures(polys, self.x0, self.y0, self.nx, self.ny, h, 1)
        self.fill = (fx[:-1] + fx[1:] + fy[:-1].T + fy[1:].T) / 4        # (nx, ny)
        if near:
            fx = np.maximum(fx, _apertures(near, self.x0, self.y0, self.nx, self.ny, h, 0))
            fy = np.maximum(fy, _apertures(near, self.x0, self.y0, self.nx, self.ny, h, 1))
        self.fx, self.fy = fx, fy
        self.used = (fx[:-1] + fx[1:] + fy[:-1].T + fy[1:].T) > 1e-9

    def cell(self, x, y):
        i, j = int((x - self.x0) / self.h), int((y - self.y0) / self.h)
        return (i, j) if 0 <= i < self.nx and 0 <= j < self.ny else None

    def in_fill(self, x, y):
        c = self.cell(x, y)
        return c is not None and self.fill[c] >= 0.5

    def covered(self, polys):
        """Cells whose centre is in any polygon."""
        out = []
        for poly in polys:
            xs, ys = [p[0] for p in poly], [p[1] for p in poly]
            # Clamp to the grid: a pad often reaches past the edge of its pour.
            i0, i1 = (int((v - self.x0) / self.h) for v in (min(xs), max(xs)))
            j0, j1 = (int((v - self.y0) / self.h) for v in (min(ys), max(ys)))
            for i in range(max(0, i0), min(self.nx - 1, i1) + 1):
                for j in range(max(0, j0), min(self.ny - 1, j1) + 1):
                    if self.used[i, j] and inside(poly, self.x0 + (i + .5) * self.h,
                                                  self.y0 + (j + .5) * self.h):
                        out.append((i, j))
        return out


class NetModel:
    """The resistor network of one net. h: pour grid size, mm."""

    def __init__(self, board, net, temp_c, thickness, plating_mm, h_scale=1.0, budget=None):
        self.rho = RHO_20C * (1 + TCR * (temp_c - 20))
        self.u = u = _Union()
        self.el = []
        tracks = [t for t in board.tracks if t.net == net and t.layer in board.copper]
        vias = [v for v in board.vias if v.net == net]
        self.pads = [p for p in board.pads if p.net == net]
        num = {l: i for i, l in enumerate(board.copper)}
        self.pad_node = {id(p): u.new(*p.at, num[p.layers[0]]) for p in self.pads}
        if net in board.unfilled:
            raise SolveError("out_of_domain", f"{net} has a zone that is not filled; press B in KiCad and save")
        t_of = lambda l: thickness[l]

        # Pours
        grids, base = {}, {}
        self.pour_edges, self.h = [], 0.3
        self.grids = grids
        # With a budget, large pours get a coarser grid: gaps narrower than a cell are then smoothed over.
        area = sum(abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(f.pts, f.pts[1:] + f.pts[:1]))) / 2 for f in board.fills if f.net == net)
        least = math.sqrt(area / budget) if budget else 0.0
        for layer in board.copper:
            fills = [f for f in board.fills if f.net == net and f.layer == layer]
            if not fills:
                continue
            h = h_scale * max(least, min(0.3, max(0.06, min(f.gap for f in fills) / 1.5)))
            g = _Grid(fills, [p for p in self.pads if layer in p.layers], h)
            idx = np.full(g.used.shape, -1)
            n = int(g.used.sum())
            ci, cj = np.nonzero(g.used)
            start = u.new_block(g.x0 + (ci + .5) * g.h, g.y0 + (cj + .5) * g.h, num[layer])
            idx[g.used] = np.arange(start, start + n)
            grids[layer], base[layer] = g, idx
            self.h = min(self.h, h)
            s = t_of(layer) / self.rho
            for face, i, j in ((g.fx[1:-1], idx[:-1], idx[1:]),
                               (g.fy[1:-1].T, idx[:, :-1], idx[:, 1:])):
                m = face > 1e-9
                self.pour_edges.append((layer, i[m], j[m], face[m] * s))
            for p in self.pads:
                if layer in p.layers:
                    for c in g.covered(p.polys) or [c for c in [g.cell(*p.at)] if c and g.used[c]]:
                        u.join(self.pad_node[id(p)], int(idx[c]))

        def to_pour(node, layer, x, y, r=0.0):
            g = grids.get(layer)
            if g is None or not g.in_fill(x, y):
                return False
            u.join(node, int(base[layer][g.cell(x, y)]))
            if r > 0:
                ring = [(x + r * math.cos(k * math.pi / 8), y + r * math.sin(k * math.pi / 8)) for k in range(16)]
                for c in g.covered([ring]):
                    u.join(node, int(base[layer][c]))
            return True

        edges = {}

        def beside_pour(node, layer, at, r):
            """Joins a round end whose centre is outside the pour but whose rim lies on it."""
            for f in board.fills:
                if layer not in grids or f.net != net or f.layer != layer:
                    continue
                close = _near(f.pts, at, r, edges)
                if not close:
                    continue
                d, x, y = min((math.dist(at, q), *q) for a, b in close
                              for k in [_project(at, a, b)[0]] for q in [(a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1]))])
                if d <= r and (c := grids[layer].cell(x, y)):
                    g = grids[layer]
                    near = [(i, j) for i in range(max(0, c[0] - 1), min(g.nx, c[0] + 2)) for j in range(max(0, c[1] - 1), min(g.ny, c[1] + 2)) if g.used[i, j]]
                    if near:
                        u.join(node, int(base[layer][max(near, key=lambda n: g.fill[n])]))

        # Vias
        via_nodes = []
        for v in vias:
            nodes = {l: u.new(*v.at, num[l]) for l in v.layers}
            via_nodes.append(nodes)
            for a, b in zip(v.layers, v.layers[1:]):
                area = math.pi * plating_mm * (v.drill - plating_mm)
                if area <= 0:
                    raise SolveError("out_of_domain", f"the board file gives a via a {v.drill:g} mm hole, too small to be plated")
                self.el.append(Element("via", f"via at ({v.at[0]:.2f}, {v.at[1]:.2f})", f"{a}-{b}",
                                       nodes[a], nodes[b], self.rho * abs(board.z[b] - board.z[a]) / area,
                                       v.uuid, p=v.at, q=v.at))
            for l in v.layers:
                if not to_pour(nodes[l], l, *v.at, r=v.drill / 2):
                    beside_pour(nodes[l], l, v.at, v.size / 2)
                for p in self.pads:
                    if l in p.layers and any(inside(q, *v.at) for q in p.polys):
                        u.join(nodes[l], self.pad_node[id(p)])

        # Tracks
        for layer in board.copper:
            segs = [t for t in tracks if t.layer == layer and t.a != t.b]
            pads = [p for p in self.pads if layer in p.layers]
            reach = {id(p): max((math.dist(p.at, q) for poly in p.polys for q in poly), default=0.0) for p in pads}      # nothing farther from a pad's middle can touch it
            cuts = [{0.0: u.new(*s.a, num[layer]), 1.0: u.new(*s.b, num[layer])} for s in segs]

            def node_at(k, t):
                for s, n in cuts[k].items():
                    if abs(s - t) * math.dist(segs[k].a, segs[k].b) < 1e-6:
                        return n
                a, b = segs[k].a, segs[k].b
                n = cuts[k][t] = u.new(a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), num[layer])
                return n

            # Centre lines that meet are one point. Copper that only overlaps is joined later, and
            # only where nothing else connects it: the pieces of a wide curve all overlap, and
            # joining each of them would let current skip along the curve for free.
            overlaps = []
            for i, s in enumerate(segs):
                for j, o in enumerate(segs):
                    if i == j:
                        continue
                    if max(s.a[0], s.b[0]) + s.width < min(o.a[0], o.b[0]) or \
                       max(o.a[0], o.b[0]) + s.width < min(s.a[0], s.b[0]) or \
                       max(s.a[1], s.b[1]) + s.width < min(o.a[1], o.b[1]) or \
                       max(o.a[1], o.b[1]) + s.width < min(s.a[1], s.b[1]):
                        continue
                    hit = False
                    for end, e in ((0.0, o.a), (1.0, o.b)):
                        t, d = _project(e, s.a, s.b)
                        if d <= 1e-4:
                            u.join(node_at(i, t), cuts[j][end])
                            hit = True
                        elif d <= s.width / 2 + 1e-6:
                            overlaps.append((d, i, t, j, end))
                    if not hit and i < j and (c := _cross(s.a, s.b, o.a, o.b)):
                        u.join(node_at(i, c[0]), node_at(j, c[1]))
            for v, nodes in zip(vias, via_nodes):
                if layer not in nodes:
                    continue
                near = []
                for i, s in enumerate(segs):
                    t, d = _project(v.at, s.a, s.b)
                    if d <= max(s.width, v.size) / 2:
                        near.append((d, i, t))
                for d, i, t in near:
                    if d <= max(1e-4, min(x[0] for x in near)):
                        u.join(node_at(i, t), nodes[layer])
                    else:
                        overlaps.append((d, i, t, None, nodes[layer]))
                for p in pads:                      # a via that touches a pad with its rim
                    for poly in p.polys if math.dist(v.at, p.at) <= reach[id(p)] + v.size / 2 + 1e-3 else ():
                        if not inside(poly, *v.at) and (d := _beside(v.at, v.at, poly)[1]) <= v.size / 2:
                            overlaps.append((d, None, nodes[layer], None, self.pad_node[id(p)]))

            for i, s in enumerate(segs):
                length = math.dist(s.a, s.b)
                at = lambda t: (s.a[0] + t * (s.b[0] - s.a[0]), s.a[1] + t * (s.b[1] - s.a[1]))
                for p in pads:
                    if _project(p.at, s.a, s.b)[1] > reach[id(p)] + s.width / 2 + 1e-3:
                        continue
                    for poly in p.polys:
                        hit = False
                        ts = [0.0, 1.0]
                        for a, b in zip(poly, poly[1:] + poly[:1]):
                            c = _cross(s.a, s.b, a, b)
                            if c:
                                ts.append(c[0])
                        ts.sort()
                        for a, b in zip(ts, ts[1:]):
                            if b - a > 1e-9 and inside(poly, *at((a + b) / 2)):
                                hit = True
                                for t in [a, b] + [t for t in cuts[i] if a < t < b]:
                                    u.join(node_at(i, t), self.pad_node[id(p)])
                        if not hit:                 # the track may still touch the pad with its width
                            t, d = _beside(s.a, s.b, poly)
                            if d <= s.width / 2 + 1e-6:
                                overlaps.append((d, i, t, None, self.pad_node[id(p)]))

            linked = _Union()                   # what is already connected, through copper of any length
            linked.p = list(u.p)
            for c in cuts:
                for k in c.values():
                    linked.join(c[0.0], k)
            for d, i, t, j, end in sorted(overlaps, key=lambda o: o[0]):
                one, other = t if i is None else cuts[i][0.0], end if j is None else cuts[j][end]
                if linked.find(one) != linked.find(other):
                    linked.join(one, other)
                    u.join(t if i is None else node_at(i, t), other)

            for i, s in enumerate(segs):
                length = math.dist(s.a, s.b)
                at = lambda t: (s.a[0] + t * (s.b[0] - s.a[0]), s.a[1] + t * (s.b[1] - s.a[1]))
                poured, n = set(), 0
                if layer in grids:
                    n = max(1, math.ceil(length / grids[layer].h))
                    for t in [k / n for k in range(n + 1)] + list(cuts[i]):
                        if grids[layer].in_fill(*at(t)):
                            nd = node_at(i, t)
                            to_pour(nd, layer, *at(t))
                            poured.add(nd)
                    if not poured:
                        for t in (0.0, 1.0):
                            beside_pour(cuts[i][t], layer, at(t), s.width / 2)
                order = sorted(cuts[i].items())
                for (ta, a), (tb, b) in zip(order, order[1:]):
                    if tb - ta < 1e-12:
                        continue
                    if a in poured and b in poured and tb - ta < 1.001 / n:
                        continue            # the pour carries this step; a longer one left it on the way
                    self.el.append(Element("track", "", layer, a, b,
                                           self.rho * (tb - ta) * length / (s.width * t_of(layer)),
                                           s.uuid, s.width, at(ta), at(tb)))

    def solve(self, source, loads, returns=()):
        """source: pads held at 0 V. loads: {name: (pads, amps)}. Returns drops in volts.

        returns: other places current leaves the net, as [(pads, amps)] (a shared ground)."""
        u = self.u
        root = np.array([u.find(i) for i in range(len(u.p))])
        A = [np.array([root[e.a] for e in self.el], int)]
        B = [np.array([root[e.b] for e in self.el], int)]
        G = [np.array([1 / e.ohms for e in self.el], float)]
        for _, i, j, g in self.pour_edges:
            A.append(root[i]); B.append(root[j]); G.append(g)
        A, B, G = np.concatenate(A), np.concatenate(B), np.concatenate(G)
        src = {int(root[self.pad_node[id(p)]]) for p in source}
        n = len(root)
        # Reachable copper. Without SciPy, by repeatedly passing the smallest label along conductors.
        lab = connected_components(coo_matrix((np.ones(len(A), bool), (A, B)), (n, n)), directed=False)[1] if splu else np.arange(n)
        while not splu:
            m = np.minimum(lab[A], lab[B])
            new = lab.copy()
            np.minimum.at(new, A, m)
            np.minimum.at(new, B, m)
            new = new[new]
            if np.array_equal(new, lab):
                break
            lab = new
        live_labels = {int(lab[s]) for s in src}
        live = np.isin(lab, list(live_labels))
        inj, pins, broken = np.zeros(n), {}, {}
        for name, (pads, amps) in loads.items():
            nodes = [int(root[self.pad_node[id(p)]]) for p in pads]
            off = [p.name for p, k in zip(pads, nodes) if not live[k]]
            if off:
                broken[name] = f"{off[0]} is not connected to the source by copper"
                continue
            for k in nodes:
                inj[k] += amps / len(pads)
            pins[name] = nodes
        for pads, amps in returns:
            for p in pads:
                k = int(root[self.pad_node[id(p)]])
                if not live[k]:
                    raise SolveError("open", f"{p.name} is not connected to the rest of its net")
                inj[k] -= amps / len(pads)
        fixed = np.zeros(n, bool)
        fixed[list(src)] = True
        # Several source pins share one terminal.
        self._blocks = _keys(np.array(u.xyz, float), live, self.h)
        self._ready = {}
        x = _cg(A, B, G, inj, live & ~fixed, n, self._blocks, ready=self._ready)
        self._net = (A, B, G, live & ~fixed, n, pins, loads)
        self._x = x
        r = Result({k: float(max(x[v])) for k, v in pins.items()},
                   {k: [float(x[i]) for i in v] for k, v in pins.items()},
                   elements=self.el, nodes=int(live.sum()))
        r.volts = {id(p): float(x[root[k]]) for p in self.pads if live[root[k := self.pad_node[id(p)]]]}
        r.broken = broken
        r.watts = float(((x[A] - x[B]) ** 2 * G).sum())
        r.current = (x[A] - x[B])[:len(self.el)] * G[:len(self.el)]
        return r

    def losses(self, name):
        """How many volts of this load's drop each edge of the network causes (exact, by reciprocity), and the resistance from the source to it."""
        A, B, G, free, n, pins, _ = self._net
        inj = np.zeros(n)
        inj[max(pins[name], key=lambda i: self._x[i])] = 1.0
        y = _cg(A, B, G, inj, free, n, self._blocks, ready=self._ready)
        return (self._x[A] - self._x[B]) * (y[A] - y[B]) * G, float(y.max())

    def shares(self, name, v=None):
        """The same volts by element, and by pour layer."""
        v = self.losses(name)[0] if v is None else v
        k = len(self.el)
        out = {i: float(v[i]) for i in range(k)}
        pours, at = {}, k
        for layer, i, _, _ in self.pour_edges:
            pours[layer] = pours.get(layer, 0.0) + float(v[at:at + len(i)].sum())
            at += len(i)
        return out, pours


def _keys(xyz, live, h):
    """Integer grid position of every node; halving it gives the coarser multigrid levels."""
    k = np.floor((xyz - xyz[live].min(0)) / [h, h, 1]).astype(np.int64)
    k[:, :2] = np.maximum(k[:, :2], 0)
    return k


class _Multigrid:
    """Symmetric V-cycle on 2x2 blocks of nodes, used only to precondition _cg."""

    def __init__(self, a, c, g, m, keys):
        self.levels, keys = [], keys.copy()
        while True:
            diag = np.bincount(a, g, m + 1) + np.bincount(c, g, m + 1)
            diag[diag <= 0] = 1.0
            if m <= 800 or len(self.levels) > 12:
                break
            keys[:, :2] //= 2
            key = keys[:, 0] + 1_000_003 * (keys[:, 1] + 1_000_003 * keys[:, 2])
            _, first, w = np.unique(key, return_index=True, return_inverse=True)
            k = len(first)
            w = np.append(w, k)
            self.levels.append((a, c, g, diag, m, w, k))
            a2, c2 = w[a], w[c]
            lo, hi = np.minimum(a2, c2), np.maximum(a2, c2)
            keep = lo != hi
            pair, inv = np.unique(lo[keep] * (k + 1) + hi[keep], return_inverse=True)
            a, c, g = pair // (k + 1), pair % (k + 1), np.bincount(inv, g[keep], len(pair))
            m, keys = k, keys[first]
        M = np.zeros((m + 1, m + 1))
        np.add.at(M, (a, c), -g)
        np.add.at(M, (c, a), -g)
        M[np.arange(m + 1), np.arange(m + 1)] += diag * (1 + 1e-12)
        self.inv = np.linalg.inv(M[:m, :m])

    def __call__(self, r, lev=0):
        if lev == len(self.levels):
            return np.append(self.inv @ r[:-1], 0.0)
        a, c, g, diag, m, w, k = self.levels[lev]

        def residual(x):
            f = g * (x[a] - x[c])
            return r - np.bincount(a, f, m + 1) + np.bincount(c, f, m + 1)

        x = 0.67 * r / diag
        x[m] = 0.0
        d = 0.67 * residual(x) / diag
        d[m] = 0.0
        x += d
        rc = np.bincount(w, residual(x), k + 1)
        rc[k] = 0.0
        x += 1.6 * self(rc, lev + 1)[w]        # blocks underestimate smooth corrections
        for _ in range(2):
            d = 0.67 * residual(x) / diag
            d[m] = 0.0
            x += d
        return x


def _factors(a, c, g, m):
    """A function that solves the network of m free nodes for any currents, or None if it cannot. Slot m is the 0 V node.

    It splits the matrix into two triangles once; every further load then costs almost nothing."""
    diag = np.bincount(a, g, m + 1)[:m] + np.bincount(c, g, m + 1)[:m]
    diag[diag <= 0] = 1.0
    both, i = (a < m) & (c < m), np.arange(m)
    a, c, g = a[both], c[both], g[both]
    M = csc_matrix((np.concatenate([diag, -g, -g]), (np.concatenate([i, a, c]), np.concatenate([i, c, a]))), (m, m))
    try:
        lu = splu(M, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True})
    except (RuntimeError, MemoryError):
        return None

    def solve(b, tol):
        """The answer, or None if it does not meet the tolerance."""
        x = lu.solve(b)
        for _ in range(3):
            left = b - M @ x
            if np.linalg.norm(left) <= tol * np.linalg.norm(b):
                return x
            x += lu.solve(left)
        return None
    return solve


def _cg(A, B, G, b, free, n, keys=None, tol=1e-9, max_iter=20000, ready=None):
    """Conjugate gradients on the free nodes; the rest stay at 0 V.

    The preconditioner changes the speed only: the answer is always held to `tol`.
    With SciPy the network is solved directly instead, to the same tolerance.
    ready: a dict that keeps the direct solver of a network, for the next currents in the same one."""
    keep = (free[A] | free[B]) & (A != B)
    ids = np.full(n, -1)
    m = int(free.sum())
    ids[free] = np.arange(m)
    x = np.zeros(n)
    rhs = np.append(b[free], 0.0)
    norm = np.linalg.norm(rhs)
    if not m or norm == 0:
        return x
    a, c, g = ids[A[keep]], ids[B[keep]], G[keep]
    a, c = np.where(a < 0, m, a), np.where(c < 0, m, c)       # slot m is the 0 V node
    if splu and keys is not None:
        ready = {} if ready is None else ready
        if "direct" not in ready:
            ready["direct"] = _factors(a, c, g, m)
        if ready["direct"] and (y := ready["direct"](rhs[:m], tol)) is not None:
            x[free] = y
            return x
    diag = np.bincount(a, g, m + 1) + np.bincount(c, g, m + 1)
    diag[diag <= 0] = 1.0
    diag[m] = 1.0
    pre = _Multigrid(a, c, g, m, keys[free]) if keys is not None else (lambda r: r / diag)
    r, v = rhs.copy(), np.zeros(m + 1)
    z = pre(r)
    p, rz = z.copy(), r @ z
    for it in range(max_iter):
        f = g * (p[a] - p[c])
        Ap = np.bincount(a, f, m + 1) - np.bincount(c, f, m + 1)
        Ap[m] = 0.0
        al = rz / (p @ Ap)
        v += al * p
        r -= al * Ap
        if np.linalg.norm(r) <= tol * norm:
            _cg.iterations = it + 1
            x[free] = v[:m]
            return x
        z = pre(r)
        old, rz = rz, r @ z
        p = z + rz / old * p
    raise SolveError("not_converged", "the copper solve did not converge")
