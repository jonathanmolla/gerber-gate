"""Turns the real copper of a net into a transmission-line circuit and computes how signals travel through it.

Every track is cut into short pieces. Each piece gets impedance, delay and loss from its own cross-section (field.line).
Junctions, stubs, vias, pads and small series parts are part of the circuit. Results are S-parameters.
"""
import math
import re
from functools import lru_cache

import numpy as np

from .gates.field import line
from .gates.si import Stack, distance, inside

C0, MU0, SIGMA = 0.299792458, 4e-7 * math.pi, 5.8e7        # mm/ps, H/m, S/m
ROUGH = 1.3             # extra copper loss from surface roughness at a few GHz, typical for standard foil
TAND = 0.02             # used when the stackup has no loss tangent; ordinary FR-4


@lru_cache(4096)
def _line(*k):
    w, t, h, er, gap, cop, h2, er2, mask = k
    return line(w, t, h, er, gap=gap, coplanar=cop, h2=h2, er2=er2, mask=mask)


def value(text):
    """'0R', '4k7', '100n', '2.2nH', 'u1' as (kind, SI value). kind is None for a bare number without a unit."""
    text = re.sub(r"^\s*([pnuµR])(\d+)(?=\s|F|H|$)", r"0\g<1>\2", text)               # u1 is 0.1 uF, R05 is 0.05 ohm (IEC 60062)
    text = text.replace("_", " ")                                                                 # CC0402_100NF_16V; after the line above, which would take the R0402 of R0402_4R7 for a value
    text = re.sub(r"(?<=\d)(\s?)([UNP])(?=[FfHh]\b)", lambda m: m[1] + m[2].lower(), text)          # 4.7UF, 100NF, 22PF
    text = re.sub(r"(?<=[\d\s][pnuµm])[fh]\b", lambda m: m[0].upper(), text)                      # 0.022uf, 10uh
    m = re.search(r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s*([pnuµmkKMGRr]?)(\d*)\s*(F|H|R|Ω|ohms?)?(?![A-Za-z0-9])", text.replace(",", "."))
    if not m:
        return None, None
    x = float(m[1] + ("." + m[3] if m[3] and "." not in m[1] else ""))
    x *= {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}.get(m[2], 1)
    kind = {"F": "C", "H": "L"}.get(m[4], "R" if m[4] or m[2] in ("R", "r", "k", "K", "M") else "C" if m[2] in ("p", "n", "u", "µ") else None)
    return kind, x


class Copper:
    """Shared look-ups for one board: which planes lie over and under a point."""

    def __init__(self, b):
        self.b, self.stack = b, Stack(b)
        self.tand = {}
        from .sexpr import parse
        s = parse(b.text).get("setup")
        s = s.get("stackup") if s is not None else None
        rows = s.all("layer") if s is not None else []
        t = [float(l.value("loss_tangent", 0) or 0) for l in rows if l.value("type", "") in ("core", "prepreg")]
        self.loss = max(t) if any(t) else TAND
        self.loss_known = any(t)
        self.pour_nets = sorted({f.net for f in b.fills})
        pts = [p for e in b.outline for p in e] + [p for f in b.fills for p in f.pts] + [t.a for t in b.tracks] + [p.at for p in b.pads] or [(0, 0)]
        a = np.asarray(pts, float)
        self.x0, self.y0 = a.min(0) - 0.5
        size = a.max(0) + 0.5 - (self.x0, self.y0)
        self.step = max(0.1, math.sqrt(size[0] * size[1] / 3e6))
        self.nx, self.ny = (int(v / self.step) + 2 for v in size)
        self.edges = {}
        self.map = {c: self._raster(c) for c in b.copper}            # which net's pour covers each cell, or -1

    def _raster(self, layer):
        out = np.full((self.ny, self.nx), -1, np.int16)
        for k, net in enumerate(self.pour_nets):
            flip = None
            for f in self.b.fills:
                if f.layer != layer or f.net != net:
                    continue
                flip = np.zeros((self.ny, self.nx + 1), np.int32) if flip is None else flip
                p = (np.asarray(f.pts, float) - (self.x0, self.y0)) / self.step - 0.5
                q = np.roll(p, -1, 0)
                lo, hi = np.ceil(np.minimum(p[:, 1], q[:, 1])).astype(int), np.ceil(np.maximum(p[:, 1], q[:, 1])).astype(int)
                n = hi - lo                                          # rows whose middle this edge crosses
                e = np.repeat(np.arange(len(p)), n)
                row = np.repeat(lo - np.r_[0, np.cumsum(n)[:-1]], n) + np.arange(n.sum())
                x = p[e, 0] + (row - p[e, 1]) * (q[e, 0] - p[e, 0]) / (q[e, 1] - p[e, 1])
                np.add.at(flip, (np.clip(row, 0, self.ny - 1), np.clip(np.ceil(x).astype(int), 0, self.nx)), 1)
            if flip is not None:
                out[np.cumsum(flip, 1)[:, :-1] % 2 == 1] = k
        return out

    def outline(self, layer, skip):
        """Edges of all pours on a layer except those of some nets, (n, 2, 2)."""
        if layer not in self.edges:
            fs = [(f.net, np.asarray(f.pts, float)) for f in self.b.fills if f.layer == layer]
            self.edges[layer] = [(n, np.stack([p, np.roll(p, -1, 0)], 1)) for n, p in fs]
        parts = [e for n, e in self.edges[layer] if n not in skip]
        return np.concatenate(parts) if parts else np.zeros((0, 2, 2))

    def pour(self, layer, pts):
        """Index into pour_nets of the pour at each point, or -1."""
        p = np.asarray(pts, float).reshape(-1, 2)
        i = np.clip(((p[:, 0] - self.x0) / self.step).astype(int), 0, self.nx - 1)
        j = np.clip(((p[:, 1] - self.y0) / self.step).astype(int), 0, self.ny - 1)
        return self.map[layer][j, i]

    def refs(self, layer, pts, skip=()):
        """For every point: index of the nearest copper layer below and above that has a pour there, or -1."""
        cu, i = self.b.copper, self.b.copper.index(layer)
        own = [self.pour_nets.index(n) for n in skip if n in self.pour_nets]
        out = []
        for order in (range(i + 1, len(cu)), range(i - 1, -1, -1)):
            r = np.full(len(pts), -1)
            for k in order:
                net = self.pour(cu[k], pts)
                r[(r < 0) & (net >= 0) & ~np.isin(net, own)] = k
            out.append(r)
        return out

    def section(self, layer, width, down, up, cop=None, gap=None):
        """(ohms, delay ps/mm, uncertainty) of a cross-section, or a rough guess when no plane is there."""
        b, cu = self.b, self.b.copper
        t = b.thickness.get(layer, 0.035) or 0.035
        outer = layer in (cu[0], cu[-1])
        near = down if down >= 0 else up
        if near < 0:
            er = max([r[3] for r in self.stack.rows] + [4.3])
            return 150.0, math.sqrt((er + 1) / 2) / C0, 60.0
        h, er = self.stack.between(layer, cu[near])
        h2 = er2 = None
        if down >= 0 and up >= 0:
            h2, er2 = self.stack.between(layer, cu[up])
            h2, er2 = round(h2, 4), round(er2, 3)
        if cop is not None and (cop > 3 * h or cop <= 0):
            cop = None
        near = lambda v, n: round(math.exp(round(math.log(v) * n) / n), 4) if v else None      # neighbouring cross-sections share one solution
        z, u, d = _line(round(width, 3), round(t, 4), round(h, 4), round(er, 3), near(gap, 20), near(cop, 6), h2, er2,
                        round(self.stack.mask, 3) if outer and h2 is None else 0.0)
        return z, d, u


class Net:
    """The circuit of one net, followed through small series parts to the nets behind them."""

    def __init__(self, cu, net, planes=(), follow=True, mate=()):
        """mate: nets of the other half of a differential pair. Impedances are then those of one half (odd mode)."""
        self.cu, self.b, self.mate = cu, cu.b, mate
        self.nets, self.parts, self.to_ground, self.planes = [net], [], [], set(planes)
        by_ref = {}
        for p in self.b.pads:
            by_ref.setdefault(p.ref, []).append(p)
        for n in self.nets:
            for p in [q for q in self.b.pads if q.net == n] if follow else []:
                if self.b.info.get(p.ref, {}).get("dnp"):
                    continue                                  # not fitted, so it connects nothing
                two = by_ref[p.ref]
                if len(two) == 2 and p.ref[:1] in "RLCF" and two[0].net != two[1].net:
                    o = two[1] if two[0] is p else two[0]
                    kind, v = value(self.b.parts.get(p.ref, "") or "")
                    kind = kind or p.ref[0]
                    if v is None or (o, p) in [x[:2] for x in self.parts]:
                        continue
                    if o.net in self.planes:
                        self.to_ground.append((p, kind, v))        # a termination, a filter part or a shorted stub
                        continue
                    if (kind == "R" and v <= 100) or (kind == "C" and v >= 1e-13) or (kind == "L" and v < 1e-7):
                        self.parts.append((p, o, kind, v))
                        if o.net and o.net not in self.nets and len(self.nets) < 6:
                            self.nets.append(o.net)
        self._build()

    # ---------------------------------------------------- geometry to circuit

    def node(self, x, y, layer):
        for i in self.grid.get((round(x, 1), round(y, 1), layer), []):
            if math.dist(self.at[i][:2], (x, y)) < 0.02:
                return i
        i = len(self.at)
        self.at.append((x, y, layer))
        for a in (-.1, 0, .1):
            for c in (-.1, 0, .1):
                self.grid.setdefault((round(x + a, 1), round(y + c, 1), layer), []).append(i)
        return i

    def _build(self):
        b, cu = self.b, self.cu
        self.at, self.grid, self.lines, self.shunt, self.series, self.pad_node = [], {}, [], [], [], {}
        self.coupled = self.coplanar = 0.0
        mine = [t for t in b.tracks if t.net in self.nets]
        ends = [(p, t.layer) for t in mine for p in (t.a, t.b)] + [(v.at, l) for v in b.vias if v.net in self.nets for l in (v.layers or b.copper)]
        pads = [p for p in b.pads if p.net in self.nets]
        for p in pads:
            for l in p.layers:
                if l in b.copper:
                    self.pad_node[(id(p), l)] = self.node(*p.at, l)
        self.pieces = []
        for t in mine:
            L = math.dist(t.a, t.b)
            if L < 1e-6:
                continue
            u = ((t.b[0] - t.a[0]) / L, (t.b[1] - t.a[1]) / L)
            cuts = {0.0, L}
            for p, l in ends + [(q.at, x) for q in pads for x in q.layers]:
                if l == t.layer:
                    s = (p[0] - t.a[0]) * u[0] + (p[1] - t.a[1]) * u[1]
                    if 0 < s < L and abs((p[0] - t.a[0]) * u[1] - (p[1] - t.a[1]) * u[0]) < t.width / 2:
                        cuts.add(s)
            cuts = sorted(cuts)
            for s0, s1 in zip(cuts, cuts[1:]):
                if s1 - s0 < 1e-6:
                    continue
                n = max(1, math.ceil((s1 - s0) / 1.0))
                for k in range(n):
                    a, c = s0 + (s1 - s0) * k / n, s0 + (s1 - s0) * (k + 1) / n
                    self.pieces.append((t.layer, t.width, (t.a[0] + u[0] * a, t.a[1] + u[1] * a), (t.a[0] + u[0] * c, t.a[1] + u[1] * c)))
        self._snap(pads)
        self._sections()
        self._vias()
        self._pads(pads)
        self.cut = []                                            # parts whose far side was not followed
        for p, o, kind, v in self.parts:
            i, j = (next((self.pad_node[(id(q), l)] for l in q.layers if (id(q), l) in self.pad_node), None) for q in (p, o))
            if i is None or j is None:
                self.cut.append(p.ref)
            else:
                self.series.append((i, j, kind, v))
        self.earth = [(next(self.pad_node[(id(q), l)] for l in q.layers if (id(q), l) in self.pad_node), kind, v) for q, kind, v in self.to_ground]

    def _snap(self, pads):
        """Track ends inside a pad or a via belong to it, also when they miss its centre."""
        out = []
        vias = [v for v in self.b.vias if v.net in self.nets]
        for layer, w, a, c in self.pieces:
            n = []
            for p in (a, c):
                hit = next((q for q in pads if layer in q.layers and math.dist(p, q.at) < 4 and inside([p], q.polys)[0]), None)
                on = None if hit else min((v for v in vias if layer in (v.layers or self.b.copper) and math.dist(p, v.at) < v.size / 2), key=lambda v: math.dist(p, v.at), default=None)
                n.append(self.pad_node[(id(hit), layer)] if hit else self.node(*(on.at if on else p), layer))
            if n[0] != n[1]:
                out.append((layer, w, a, c, *n))
        self.pieces = out

    def _sections(self):
        cu, b = self.cu, self.b
        for layer in {p[0] for p in self.pieces}:
            ps = [p for p in self.pieces if p[0] == layer]
            mid = [((p[2][0] + p[3][0]) / 2, (p[2][1] + p[3][1]) / 2) for p in ps]
            down, up = cu.refs(layer, mid, self.nets)
            edge, m = cu.outline(layer, self.nets), np.array(mid)
            if len(edge):                                      # copper more than 5 mm away does not count, so skip it early
                edge = edge[(edge.max(1) > m.min(0) - 6).all(1) & (edge.min(1) < m.max(0) + 6).all(1)]
            side = distance(mid, edge) if len(edge) else np.full(len(mid), np.inf)
            other = [t for t in b.tracks if t.net in self.mate and t.layer == layer]
            near = distance(mid, [(t.a, t.b) for t in other]) if other else np.full(len(mid), np.inf)
            for (_, w, a, c, i, j), d, u, s, m in zip(ps, down, up, side, near):
                cop = round(float(s) - w / 2, 1) if s < 5 else None
                gap = round((m - (w + other[0].width) / 2) / 0.02) * 0.02 if other else None
                paired = gap is not None and 0 < gap < 4 * w
                z, dl, un = cu.section(layer, w, int(d), int(u), cop if cop and cop > 0 else None, gap if paired else None)
                z = z / 2 if paired and (d >= 0 or u >= 0) else z
                self.coupled += math.dist(a, c) if paired else 0
                self.coplanar += math.dist(a, c) if cop and cop < 1.5 * w + 0.3 else 0
                self.lines.append((i, j, z, dl, math.dist(a, c), w, d >= 0 or u >= 0, (a, c), layer))

    def _vias(self):
        b, er = self.b, max([r[3] for r in self.cu.stack.rows] + [4.2])
        for v in b.vias:
            if v.net not in self.nets:
                continue
            ls = [l for l in b.copper if l in (v.layers or b.copper)]
            for p in (q for q in b.pads if q.net == v.net and math.dist(q.at, v.at) < 4 and inside([v.at], q.polys)[0]):       # a via in a pad
                self.lines += [(self.node(*v.at, l), self.pad_node[(id(p), l)], 50.0, 1 / C0, 0.01, 1.0, True, None, "via") for l in ls if (id(p), l) in self.pad_node and self.node(*v.at, l) != self.pad_node[(id(p), l)]]
            for l0, l1 in zip(ls, ls[1:]):
                h = abs(b.z[l0] - b.z[l1]) if b.z else 1.5 / max(1, len(ls) - 1)
                r, R = v.drill / 2 or .15, max(v.size / 2 + 0.25, v.drill)
                z = 60 / math.sqrt(er) * math.log(R / r)          # barrel inside its hole in the planes
                self.lines.append((self.node(*v.at, l0), self.node(*v.at, l1), max(z, 15), math.sqrt(er) / C0, h, v.drill * math.pi, True, None, "via"))

    def _pads(self, pads):
        """Wide pads add capacitance to the plane beneath them."""
        for p in pads:
            for l in p.layers:
                if (id(p), l) not in self.pad_node:
                    continue
                a = np.concatenate([np.asarray(q, float) for q in p.polys])
                size = sorted(a.max(0) - a.min(0))
                g = [(x, y) for x in np.linspace(a[:, 0].min(), a[:, 0].max(), 7)[1:-1] for y in np.linspace(a[:, 1].min(), a[:, 1].max(), 7)[1:-1]]
                down, up = self.cu.refs(l, g, self.nets)
                c = 0.0
                for d, u in zip(down, up):
                    near = d if d >= 0 else u
                    if near >= 0:
                        z, dl, _ = self.cu.section(l, round(math.exp(round(math.log(max(size[0], .05)) * 8) / 8), 3), int(near) if d >= 0 else -1, int(near) if d < 0 else -1)
                        c += dl / z * size[1] / len(g)             # pF
                covered = sum(math.dist(x[7][0], x[7][1]) * x[3] / x[2] for x in self.lines if x[7] and x[8] == l and inside([((x[7][0][0] + x[7][1][0]) / 2, (x[7][0][1] + x[7][1][1]) / 2)], p.polys)[0])
                self.shunt.append((self.pad_node[(id(p), l)], max(0.0, c - covered)))

    # ---------------------------------------------------- circuit to S-parameters

    def pad(self, name):
        p = next(p for p in self.b.pads if p.name == name and p.net in self.nets)
        return next(self.pad_node[(id(p), l)] for l in p.layers if (id(p), l) in self.pad_node)

    def _merge(self, ports):
        """Joins runs of identical line between junctions, so that long nets stay small."""
        deg, lines = {}, [list(x[:7]) for x in self.lines]
        fixed = set(ports) | {n for n, _ in self.shunt} | {e[0] for e in self.earth} | {n for s in self.series for n in s[:2]}
        at = {}
        for k, x in enumerate(lines):
            for n in x[:2]:
                at.setdefault(n, set()).add(k)
        for n in list(at):
            if n in fixed or len(at[n]) != 2:
                continue
            i, j = at[n]
            a, c = lines[i], lines[j]
            if a is None or c is None or i == j or abs(a[2] - c[2]) > 1e-6 or abs(a[3] - c[3]) > 1e-9 or a[5] != c[5]:
                continue
            ea, ec = a[0] if a[1] == n else a[1], c[0] if c[1] == n else c[1]
            if ea == ec:
                continue
            a[0], a[1], a[4] = ea, ec, a[4] + c[4]
            lines[j] = None
            at[ec].discard(j)
            at[ec].add(i)
            at[n] = set()
        return [x for x in lines if x]

    def sparams(self, ports, freqs, z0=50.0, loads=()):
        """S[f, i, j] between nodes. loads: (node, ohms) to ground."""
        lines = self._merge(list(ports) + [n for n, _ in loads])
        used = sorted({n for x in lines for n in x[:2]} | set(ports) | {n for s in self.series for n in s[:2]})
        idx = {n: k for k, n in enumerate(used)}
        f = np.asarray(freqs, float)
        w = 2 * math.pi * f
        Y = np.zeros((len(f), len(used), len(used)), complex)
        for i, j, z, d, L, width, _ in lines:
            alpha = self.loss(z, d, width, f)
            g = (alpha + 1j * w * d * 1e-12) * L
            zc = z * np.sqrt(1 - 1j * alpha / (w * d * 1e-12 + 1e-30))
            y1, y2 = 1 / (zc * np.tanh(g)), -1 / (zc * np.sinh(g))
            i, j = idx[i], idx[j]
            Y[:, i, i] += y1; Y[:, j, j] += y1; Y[:, i, j] += y2; Y[:, j, i] += y2
        for n, c in self.shunt:
            if n in idx:
                Y[:, idx[n], idx[n]] += 1j * w * c * 1e-12
        for i, j, kind, v in self.series:
            zz = self.part_z(kind, v, w)
            i, j = idx[i], idx[j]
            for a, c, s in ((i, i, 1), (j, j, 1), (i, j, -1), (j, i, -1)):
                Y[:, a, c] += s / zz
        for n, kind, v in self.earth:
            if n in idx:
                Y[:, idx[n], idx[n]] += 1 / (self.part_z(kind, v, w) + 1j * w * 0.3e-9)       # plus its ground via
        for n, r in loads:
            Y[:, idx[n], idx[n]] += 1 / r
        p = [idx[n] for n in ports]
        for k in p:
            Y[:, k, k] += 1 / z0
        for k in range(len(used)):
            Y[:, k, k] += 1e-9
        rhs = np.zeros((len(f), len(used), len(p)), complex)
        for k, n in enumerate(p):
            rhs[:, n, k] = 2 / z0
        v = np.linalg.solve(Y, rhs)[:, p, :]
        return v - np.eye(len(p))

    @staticmethod
    def part_z(kind, v, w):
        """Impedance of a small chip part with 0.4 nH of its own."""
        return {"R": max(v, 0.02) + 1j * w * 0.4e-9, "C": 0.05 + 1j * w * 0.4e-9 + 1 / (1j * w * max(v, 1e-15)), "L": 0.1 + 1j * w * v}[kind]

    def loss(self, z, d, width, f):
        """Attenuation in neper per mm: copper with skin effect and roughness, plus the dielectric."""
        rs = np.sqrt(math.pi * f * MU0 / SIGMA)
        copper = ROUGH * rs / (width * 1e-3) * 1.2 / (2 * z) * 1e-3
        return copper + math.pi * f * d * 1e-12 * self.cu.loss

    def length(self):
        return sum(x[4] for x in self.lines if x[8] != "via")


def db(x):
    return 20 * np.log10(np.maximum(np.abs(x), 1e-9))
