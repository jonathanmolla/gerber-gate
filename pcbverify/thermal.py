"""Heating of tracks, vias, the board and parts. These are engineering estimates.

Tracks and vias use the IPC-2221 current-capacity fit. The board is a thin plate that
conducts heat sideways through its copper and laminate and loses it to air on both faces.
`settle` keeps the copper layers apart, joined by vias, and works out the cooling from the temperature.
"""
import math

import numpy as np

from .copper import _apertures, _cg

K_CU, K_FR4 = 0.385, 0.0008          # W/(mm K); FR-4 in plane
MM2_PER_MIL2 = 0.0254 ** 2


def ipc_rise(amps, area_mm2, outer):
    """Temperature rise in K of a long conductor (IPC-2221: I = k dT^0.44 A^0.725)."""
    k = 0.048 if outer else 0.024
    return (abs(amps) / (k * (area_mm2 / MM2_PER_MIL2) ** 0.725)) ** (1 / 0.44)


def ipc_area(amps, rise, outer):
    k = 0.048 if outer else 0.024
    return (abs(amps) / (k * rise ** 0.44)) ** (1 / 0.725) * MM2_PER_MIL2


def film_h(rise, ambient, size, up):
    """Heat given off by a horizontal face in still air, W/(m2 K): natural convection plus radiation.

    Textbook correlations for flat plates (Nu = 0.54 Ra^1/4 facing up, 0.27 Ra^1/4 facing down, 0.96 Ra^1/6 when small),
    with size = area / perimeter in mm, and an emissivity of 0.9 for solder mask."""
    d = np.maximum(rise, 1.0)
    tf, l = 273.15 + ambient + d / 2, size / 1000
    k, nu = 0.026 * (tf / 300) ** 0.8, 1.58e-5 * (tf / 300) ** 1.7
    ra = 9.81 / tf * d * l ** 3 / nu ** 2 * 0.71
    n = np.where(ra > 1e4, 0.54 * ra ** 0.25, 0.96 * np.maximum(ra, 1) ** (1 / 6))
    t, a = 273.15 + ambient + d, 273.15 + ambient
    return n * (1 if up else 0.5) * k / l + 0.9 * 5.67e-8 * (t * t + a * a) * (t + a)


class Plate:
    """Temperature rise map of the board on a grid of `h` mm cells."""

    def __init__(self, board, thickness, h=None, cells=20000):
        e = np.array(board.outline, float)              # (n, 2, 2) edges
        x0, y0 = e.reshape(-1, 2).min(0)
        x1, y1 = e.reshape(-1, 2).max(0)
        self.h = h = h or max(0.5, math.sqrt((x1 - x0) * (y1 - y0) / cells))
        self.nx, self.ny = max(2, round((x1 - x0) / h)), max(2, round((y1 - y0) / h))
        self.x0, self.y0 = x0, y0
        self.mask = self._inside(e)
        self.on = np.argwhere(self.mask)
        self.area = float(self.mask.sum()) * h * h
        self.thick = max(board.z.values())
        self.own = {}                                       # copper sheet conductance of every layer
        sheet = np.full((self.nx, self.ny), K_FR4 * self.thick)
        for layer in board.copper:
            cov = np.zeros((self.nx, self.ny))
            polys = [f.pts for f in board.fills if f.layer == layer]
            if polys:
                fx = _apertures(polys, x0, y0, self.nx, self.ny, h, 0)
                fy = _apertures(polys, x0, y0, self.nx, self.ny, h, 1)
                cov = (fx[:-1] + fx[1:] + fy[:-1].T + fy[1:].T) / 4
            for t in board.tracks:
                if t.layer == layer:
                    L = math.dist(t.a, t.b)
                    n = max(1, math.ceil(L / h))
                    for k in range(n):
                        c = self.at(t.a[0] + (k + .5) / n * (t.b[0] - t.a[0]),
                                    t.a[1] + (k + .5) / n * (t.b[1] - t.a[1]))
                        if c and cov[c] < 0.5:           # tracks inside pours are already counted
                            cov[c] += L / n * t.width / h ** 2
            self.own[layer] = np.minimum(cov, 1) * K_CU * thickness[layer]
            sheet += self.own[layer]
        self.sheet = sheet

    def _inside(self, e):
        m = np.zeros((self.nx, self.ny), bool)
        cx = self.x0 + (np.arange(self.nx) + .5) * self.h
        for j in range(self.ny):
            y = self.y0 + (j + .5) * self.h
            a, b = e[:, 0], e[:, 1]
            k = (a[:, 1] > y) != (b[:, 1] > y)
            xs = a[k, 0] + (y - a[k, 1]) / (b[k, 1] - a[k, 1]) * (b[k, 0] - a[k, 0])
            m[:, j] = (xs[None, :] < cx[:, None]).sum(1) % 2 == 1
        return m

    def at(self, x, y):
        """The board cell that holds a point, or None if that is not on the board."""
        c = math.floor((x - self.x0) / self.h), math.floor((y - self.y0) / self.h)
        return c if 0 <= c[0] < self.nx and 0 <= c[1] < self.ny and self.mask[c] else None

    def place(self, x, y):
        """The board cell for heat at a point, or None if the point is off the board.

        Heat positions are rounded to 1 mm, and a cell counts as board only if its middle is, so copper along the edge can miss by that much."""
        if (c := self.at(x, y)) or not len(self.on):
            return c
        d = np.hypot(self.x0 + (self.on[:, 0] + .5) * self.h - x, self.y0 + (self.on[:, 1] + .5) * self.h - y)
        k = int(d.argmin())
        return tuple(self.on[k].tolist()) if d[k] <= math.sqrt(0.5) + 1.5 * self.h else None

    def cell(self, x, y):
        return (min(self.nx - 1, max(0, int((x - self.x0) / self.h))),
                min(self.ny - 1, max(0, int((y - self.y0) / self.h))))

    def solve(self, sources, film):
        """sources: [(cells, watts)]. film: W/(m2 K) on each face. Returns the rise map, K."""
        n = self.nx * self.ny
        idx = np.arange(n).reshape(self.nx, self.ny)
        A, B, G = [], [], []
        for s in ((slice(None, -1), slice(None)), (slice(None), slice(None, -1))):
            d = (slice(1, None), slice(None)) if s[0] != slice(None) else (slice(None), slice(1, None))
            ok = self.mask[s] & self.mask[d]
            A.append(idx[s][ok]); B.append(idx[d][ok])
            G.append((2 * self.sheet[s] * self.sheet[d] / (self.sheet[s] + self.sheet[d]))[ok])
        air = idx[self.mask]
        A.append(air); B.append(np.full(len(air), n))
        G.append(np.full(len(air), 2 * film * 1e-6 * self.h ** 2))
        q = np.zeros(n + 1)
        for cells, w in sources:
            cells = [c for c in cells if self.mask[c]] or cells[:1]
            for c in cells:
                q[idx[c]] += w / len(cells)
        free = np.append(self.mask.ravel(), False)
        x = _cg(*map(np.concatenate, (A, B, G)), q, free, n + 1)
        return x[:n].reshape(self.nx, self.ny)

    def settle(self, board, parts, joule, ambient, scale=1.0, alpha=lambda t: 1.0, film=None):
        """Temperature rise with every copper layer as its own sheet, joined by laminate and vias.

        parts: [(pads, watts)]; joule: [(cells, watts, copper layer)]. Returns the rise maps 'top', 'bottom' and 'layers' (all, top to bottom), 'level' (copper layer -> its map in 'layers'),
        'parts', the rise of each package, 'lost', the watts that have no place on the board, and 'settled'.
        The film and the copper's resistance depend on the temperature where they are, so this repeats until it stops changing."""
        cu = [l for l in board.copper if l in self.own] or board.copper[:1]
        some = any(not set(cu) <= set(v.layers) for v in board.vias)       # a blind or buried via needs every layer apart
        groups = [[l] for l in cu] if len(cu) <= 4 or some else [[cu[0]], cu[1:len(cu) // 2], cu[len(cu) // 2:-1], [cu[-1]]]
        z = [float(np.mean([board.z[l] for l in g])) for g in groups]
        if len(groups) == 1:
            groups, z = [groups[0], []], [z[0], z[0] + self.thick if z[0] < self.thick / 2 else z[0] - self.thick]
        m, n = len(groups), self.nx * self.ny
        idx = np.arange(n).reshape(self.nx, self.ny)
        A, B, G = [], [], []
        for k, g in enumerate(groups):
            sheet = np.full((self.nx, self.ny), K_FR4 * self.thick / m) + sum(self.own[l] for l in g if l in self.own)
            for s, d in (((slice(None, -1), slice(None)), (slice(1, None), slice(None))), ((slice(None), slice(None, -1)), (slice(None), slice(1, None)))):
                ok = self.mask[s] & self.mask[d]
                A.append(idx[s][ok] + k * n); B.append(idx[d][ok] + k * n)
                G.append((2 * sheet[s] * sheet[d] / (sheet[s] + sheet[d]))[ok])
        area = self.h ** 2
        barrel = np.zeros((m - 1, self.nx, self.ny))        # copper area of via walls in each cell between two layers, mm2 (20 um plating)
        for v in board.vias:
            if c := self.at(*v.at):
                for k in range(m - 1):
                    if set(v.layers) & set(groups[k]) and set(v.layers) & set(groups[k + 1]):
                        barrel[k][c] += math.pi * v.drill * 0.02
        for p in board.pads:
            if p.drill and len(p.layers) > 1 and (c := self.at(*p.at)):     # a plated hole for a pin goes through the whole board
                barrel[(slice(None), *c)] += math.pi * p.drill * 0.02
        cells = idx[self.mask]
        for k in range(m - 1):
            gap = max(0.05, abs(z[k + 1] - z[k]))
            A.append(cells + k * n); B.append(cells + (k + 1) * n)
            G.append((0.0003 * area + K_CU * barrel[k][self.mask]) / gap)
        edge = np.zeros((self.nx, self.ny))                 # open side faces of the board
        pad = np.pad(self.mask, 1)
        for s in ((slice(2, None), slice(1, -1)), (slice(None, -2), slice(1, -1)), (slice(1, -1), slice(2, None)), (slice(1, -1), slice(None, -2))):
            edge += ~pad[s] & self.mask
        length = max(2.0, self.area / max(1e-9, float(edge.sum()) * self.h * 0.85))      # stair steps overstate a slanted edge
        last = m * n + len(parts)                           # one node for each package, then the air
        fixed, warm, lost = np.zeros(last + 1), np.zeros(last + 1), 0.0
        where = np.zeros((len(parts), 3), int)
        for p, (pads, w) in enumerate(parts):
            links = [x for x in self._package(pads) if x[0]]
            if not links:
                lost += w
                continue
            fixed[m * n + p] = w
            for cs, g, top in links:
                where[p, :2] = cs[0]
                A.append(np.array([idx[c] + (0 if top else m - 1) * n for c in cs])); B.append(np.full(len(cs), m * n + p)); G.append(np.full(len(cs), g / len(cs)))
        level = {l: k for k, g in enumerate(groups) for l in g}
        for cs, w, l in joule:
            cs = [c for c in cs if self.mask[c]]
            for c in cs:
                warm[idx[c] + level[l] * n] += w / len(cs)
            lost += 0 if cs else w
        free = np.concatenate([np.tile(self.mask.ravel(), m), np.ones(len(parts), bool), [False]])
        ij = np.indices((self.nx, self.ny)).reshape(2, -1).T
        keys = np.vstack([np.tile(np.c_[ij, np.zeros(n, int)], (m, 1)), where, [[0, 0, 0]]])
        rise, peak, done = np.full((m, self.nx, self.ny), 20.0), 20.0, False
        for _ in range(40):
            air = []
            for k, up in ((0, True), (m - 1, False)):
                h = film_h(rise[k], ambient, length, up) if film is None else np.full((self.nx, self.ny), float(film))
                air.append((h * area + (h + 8) * edge * self.h * self.thick / 2)[self.mask] * 1e-6 * scale)
            x = _cg(np.concatenate(A + [cells, cells + (m - 1) * n]), np.concatenate(B + [np.full(2 * len(cells), last)]), np.concatenate(G + air),
                    fixed + warm * alpha(ambient + np.append(rise, np.zeros(len(parts) + 1))), free, last + 1, keys, tol=1e-5)
            new = x[:m * n].reshape(m, self.nx, self.ny)
            done = float(abs(new - rise).max()) < 0.005 * max(peak, 1)
            rise, peak = new, float(new.max())
            if done or ambient + peak > 1000:                # far past any limit: the copper heats itself faster than it cools
                done = True
                break
        return {"top": rise[0], "bottom": rise[-1], "layers": rise, "level": level, "parts": x[m * n:last], "lost": lost, "settled": done}

    def _package(self, pads):
        """How a package touches the board: [(cells, W/K, on top?)].

        A thermal pad is soldered metal (0.15 mm of solder). A lead is a thin strip a few millimetres long. Under the body is a 0.1 mm air gap."""
        size = [sum(_poly(q) for q in p.polys) for p in pads]
        mid = sorted(size)[len(size) // 2]
        top = "F.Cu" in pads[0].layers
        body = self.part_cells(pads)
        return [(self.part_cells([p]), a * (0.33 if a > 3 * mid and a > 2 else 0.01), top) for p, a in zip(pads, size) if a > 0] + [(body, 2.6e-4 * len(body) * self.h ** 2, top)]

    def part_cells(self, pads):
        xs = [p[0] for q in pads for poly in q.polys for p in poly]
        ys = [p[1] for q in pads for poly in q.polys for p in poly]
        a, b = self.cell(min(xs), min(ys)), self.cell(max(xs), max(ys))
        over = max(xs) >= self.x0 and max(ys) >= self.y0 and min(xs) <= self.x0 + self.nx * self.h and min(ys) <= self.y0 + self.ny * self.h
        on = [(i, j) for i in range(a[0], b[0] + 1) for j in range(a[1], b[1] + 1) if over and self.mask[i, j]]
        return on or [c for c in [self.place((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)] if c]


def _poly(p):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1]))) / 2
