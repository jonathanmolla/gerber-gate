"""Reads a .kicad_pcb into plain copper geometry (millimetres, KiCad axes: y is down)."""
import hashlib
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .sexpr import parse


CHAIN = 0.01              # mm between two outline ends that still count as joined: KiCad's own DEFAULT_CHAINING_EPSILON_MM


class BoardError(ValueError):
    pass


class Depths(dict):
    """mm depth of each copper layer's middle. A layer that the stackup leaves out has none, and none is made up."""
    def __missing__(self, layer):
        raise BoardError(f"the board's stackup does not list {layer}, so how deep it lies is not known. Check it in KiCad under Board Setup > Physical Stackup, and save")


@dataclass
class Track:
    net: str
    layer: str
    a: tuple
    b: tuple
    width: float
    uuid: str
    width_span: tuple = None


@dataclass
class Via:
    net: str
    at: tuple
    size: float
    drill: float
    layers: tuple
    uuid: str


@dataclass
class Pad:
    ref: str
    number: str
    net: str
    at: tuple
    layers: tuple
    polys: list
    drill: float
    uuid: str

    @property
    def name(self):
        return f"{self.ref}.{self.number}"


@dataclass
class Fill:
    net: str
    layer: str
    pts: list
    gap: float


@dataclass
class Board:
    path: Path
    sha256: str
    text: str
    version: str
    generator: str
    copper: list                       # layer names, top to bottom
    thickness: dict                    # mm by copper layer; empty if the file has no stackup
    z: dict                            # mm depth of each copper layer's middle
    tracks: list = field(default_factory=list)
    vias: list = field(default_factory=list)
    pads: list = field(default_factory=list)
    fills: list = field(default_factory=list)
    unfilled: list = field(default_factory=list)
    parts: dict = field(default_factory=dict)      # refdes -> value
    outline: list = field(default_factory=list)    # board edge pieces, joined where their ends nearly meet
    loose: list = field(default_factory=list)      # ends of the outline that meet nothing
    unread: list = field(default_factory=list)     # shapes on Edge.Cuts that could not be read
    info: dict = field(default_factory=dict)       # refdes -> {lib, props, dnp, at, side, pins: {number: (net, pin name)}, roles: {number: KiCad pin type}}
    drawn: list = field(default_factory=list)      # (net, layer, points): copper drawn as graphics, often antennas
    keepouts: list = field(default_factory=list)   # (layers, points) where copper is not allowed

    def nets(self):
        return sorted({p.net for p in self.pads if p.net})

    def find_pads(self, name):
        """'U1.3' -> pads (a pad number may repeat)."""
        return [p for p in self.pads if p.name == name]


def rot(x, y, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return x * c + y * s, -x * s + y * c


def _circle(cx, cy, r, n=32):
    # Radius chosen so the polygon has the circle's true area.
    r *= math.sqrt(2 * math.pi / n / math.sin(2 * math.pi / n))
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n))
            for i in range(n)]


def _round_rect(w, h, r, n=6):
    r = min(r, w / 2, h / 2)
    if r <= 1e-9:
        return [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    out = []
    for cx, cy, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90),
                       (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            out.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return out


def _pad_polys(node):
    shape = node[3]
    size = node.floats("size")
    w, h = size[0], size[1] if len(size) > 1 else size[0]
    if shape == "circle":
        return [_circle(0, 0, w / 2)]
    if shape == "oval":
        return [_round_rect(w, h, min(w, h) / 2, 12)]
    if shape == "roundrect":
        return [_round_rect(w, h, float(node.value("roundrect_rratio", 0.25)) * min(w, h))]
    if shape == "custom":
        anchor = (node.get("options") or node).value("anchor", "circle")
        polys = [_circle(0, 0, w / 2) if anchor == "circle" else _round_rect(w, h, 0)]
        prim = node.get("primitives")
        for g in (prim.all("gr_poly") if prim is not None else []):
            polys.append([tuple(map(float, p[1:3])) for p in g.get("pts").all("xy")])
        return polys
    return [_round_rect(w, h, 0)]              # rect, trapezoid


def _arc_points(a, m, b, max_step=math.radians(6)):
    d = 2 * (a[0] * (m[1] - b[1]) + m[0] * (b[1] - a[1]) + b[0] * (a[1] - m[1]))
    if abs(d) < 1e-12:
        return [a, b]
    sq = [p[0] ** 2 + p[1] ** 2 for p in (a, m, b)]
    cx = (sq[0] * (m[1] - b[1]) + sq[1] * (b[1] - a[1]) + sq[2] * (a[1] - m[1])) / d
    cy = (sq[0] * (b[0] - m[0]) + sq[1] * (a[0] - b[0]) + sq[2] * (m[0] - a[0])) / d
    ang = [math.atan2(p[1] - cy, p[0] - cx) for p in (a, m, b)]
    sweep = (ang[2] - ang[0]) % (2 * math.pi)
    if (ang[1] - ang[0]) % (2 * math.pi) > sweep:
        sweep -= 2 * math.pi
    n = max(2, math.ceil(abs(sweep) / max_step))
    r = math.hypot(a[0] - cx, a[1] - cy)
    pts = [(cx + r * math.cos(ang[0] + sweep * i / n), cy + r * math.sin(ang[0] + sweep * i / n))
           for i in range(n + 1)]
    pts[0], pts[-1] = a, b
    return pts


def _edge(g):
    """The points along one shape on Edge.Cuts; the last is the first again if it is closed. None if its kind is unknown."""
    kind = g.name[3:]
    a, m, e = (tuple(g.floats(k))[:2] for k in ("start", "mid", "end"))
    if kind == "line" and a and e:
        return [a, e]
    if kind == "arc" and a and m and e:
        if a != e:
            return _arc_points(a, m, e)
        pts = _circle((a[0] + m[0]) / 2, (a[1] + m[1]) / 2, math.dist(a, m) / 2, 72)
    elif kind == "rect" and a and e:
        c, r = ((a[0] + e[0]) / 2, (a[1] + e[1]) / 2), float(g.value("radius", 0))
        pts = [(c[0] + x, c[1] + y) for x, y in _round_rect(abs(e[0] - a[0]), abs(e[1] - a[1]), r, 15)]
    elif kind == "circle" and e and g.get("center") is not None:
        c = tuple(g.floats("center"))[:2]
        pts = _circle(*c, math.dist(c, e), 72)
    elif kind == "poly" and g.get("pts") is not None:
        pts = []
        for q in g.get("pts")[1:]:
            pts += [tuple(map(float, q[1:3]))] if q.name == "xy" else _arc_points(*(tuple(q.floats(k))[:2] for k in ("start", "mid", "end")))
    elif kind == "curve" and g.get("pts") is not None:
        p = [tuple(map(float, q[1:3])) for q in g.get("pts").all("xy")]
        return [tuple(sum(w * q[k] for w, q in zip(((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3), p)) for k in (0, 1)) for t in [i / 32 for i in range(33)]] if len(p) == 4 else None
    else:
        return None
    return pts + pts[:1]


def _join(pieces):
    """Chains outline pieces end to end, as KiCad does: the nearest end within CHAIN comes next. (edges, ends that meet nothing)"""
    edges, loose = [], []
    pieces = list({min(tuple(q), tuple(q[::-1])): q for q in pieces}.values())        # drawn twice on top of itself is still one edge
    ends = np.array([(q[0], q[-1]) for q in pieces], float).reshape(-1, 2)
    left = np.repeat([q[0] != q[-1] for q in pieces], 2)     # a closed piece is a chain of its own
    done = set()
    for k in range(len(pieces)):
        if k in done:
            continue
        done.add(k)
        left[2 * k:2 * k + 2] = False
        way = list(pieces[k])
        for _ in (0, 1):                                    # from its end, then from its start
            while way[0] != way[-1] or len(way) < 3:
                d = np.where(left, np.hypot(*(ends - way[-1]).T), np.inf)
                i = int(d.argmin())
                if d[i] > CHAIN:
                    break
                done.add(i // 2)
                left[i // 2 * 2:i // 2 * 2 + 2] = False
                way += pieces[i // 2][::-1 if i % 2 else 1][1:]
            if math.dist(way[0], way[-1]) <= CHAIN:
                way[-1] = way[0]
                break
            way.reverse()
        else:
            loose += [way[0], way[-1]]
        edges += zip(way, way[1:])
    return edges, loose


def _layers(node, copper):
    names = node.get("layers") or node.get("layer")
    out = []
    for n in (names[1:] if names is not None else []):
        if not isinstance(n, str):
            continue
        if n == "*.Cu":
            out += copper
        elif n == "F&B.Cu":
            out += [copper[0], copper[-1]]
        elif n in copper:
            out.append(n)
    return tuple(dict.fromkeys(out))


def _keepout(b, zn):
    k = zn.get("keepout")
    ls = zn.get("layers") or zn.get("layer")
    if k.value("copperpour") == "not_allowed" and zn.get("polygon") is not None:
        names = [l for l in b.copper if "*.Cu" in ls or "F&B.Cu" in ls and l in ("F.Cu", "B.Cu") or l in ls]
        b.keepouts.append((names, [tuple(map(float, p[1:3])) for p in zn.get("polygon").get("pts").all("xy")]))


def read_board(path):
    path = Path(path)
    raw = path.read_bytes()
    if path.suffix.lower() != ".kicad_pcb":
        raise BoardError(f"{path.name} is not a KiCad board. Convert it first: pcb.py import {path.name} -o converted.kicad_pcb")
    try:
        text = raw.decode("utf-8")
        root = parse(text)
    except ValueError as e:
        raise BoardError(f"{path.name} is damaged ({e}). Open it in KiCad, check that nothing is missing, and save it") from None
    if root.name != "kicad_pcb":
        raise BoardError(f"{path.name} is not a KiCad board")
    if int(root.value("version", 0)) < 20211014:
        raise BoardError(f"{path.name} was saved by KiCad 5 or older; open and save it in a newer KiCad")

    copper = [l[1] for l in root.get("layers")[1:]
              if len(l) > 1 and isinstance(l[1], str) and l[1].endswith(".Cu")]
    copper.sort(key=lambda n: (0 if n == "F.Cu" else 999 if n == "B.Cu" else int(n[2:-3])))
    thickness, z, depth = {}, Depths(), 0.0
    setup = root.get("setup")
    stack = setup.get("stackup") if setup is not None else None
    for l in (stack.all("layer") if stack is not None else []):
        t = sum(v for c in l.all("thickness") for v in [float(c[1])])
        if l[1] in copper:
            thickness[l[1]] = t
            z[l[1]] = depth + t / 2
        depth += t
    if not z:
        total = float(root.get("general").value("thickness", 1.6)) if root.get("general") else 1.6
        z = Depths({n: total * i / max(1, len(copper) - 1) for i, n in enumerate(copper)})

    ids = {n[1]: n[2] for n in root.all("net") if len(n) > 2}

    def net(node):
        n = node.get("net")
        if n is None or len(n) < 2:
            return ""
        return n[2] if len(n) > 2 else ids.get(n[1], n[1] if not ids else "")

    edges = []

    def edge(g, place=lambda x, y: (x, y)):
        if hasattr(g, "name") and g.name[:3] in ("gr_", "fp_") and g.value("layer") == "Edge.Cuts" and "text" not in g.name:
            pts = _edge(g)
            if pts is None:
                b.unread.append(g.name)
            else:
                edges.append([place(*p) for p in pts])

    b = Board(path, hashlib.sha256(raw).hexdigest(), text, root.value("version"),
              root.value("generator_version", "?"), copper, thickness, z)
    for kind in ("segment", "arc"):
        for t in root.all(kind):
            pts = [tuple(t.floats("start"))[:2], tuple(t.floats("end"))[:2]]
            if kind == "arc":
                pts = _arc_points(pts[0], tuple(t.floats("mid"))[:2], pts[1])
            w = t.get("width")
            for p, q in zip(pts, pts[1:]):
                b.tracks.append(Track(net(t), t.value("layer"), p, q, float(w[1]),
                                      t.value("uuid", t.value("tstamp", "")), (w.start, w.end)))
    for v in root.all("via"):
        ls = [n for n in v.get("layers")[1:] if n in copper]
        i, j = sorted((copper.index(ls[0]), copper.index(ls[-1])))
        b.vias.append(Via(net(v), tuple(v.floats("at"))[:2], float(v.value("size")),
                          float(v.value("drill")), tuple(copper[i:j + 1]), v.value("uuid", "")))
    for f in root.all("footprint"):
        for zn in f.all("zone"):
            if zn.get("keepout") is not None:
                _keepout(b, zn)
        at = f.floats("at") + [0.0]
        fx, fy, fa = at[0], at[1], at[2]
        def place(x, y):                                    # KiCad stores a footprint on the back already mirrored
            x, y = rot(x, y, fa)
            return fx + x, fy + y
        for g in f:
            edge(g, place)
        props = {p[1]: p[2] for p in f.all("property") if len(p) > 2 and isinstance(p[2], str)}
        for t in f.all("fp_text"):
            props.setdefault({"reference": "Reference", "value": "Value"}.get(t[1], t[1]), t[2])
        ref = props.get("Reference", "?")
        b.parts[ref] = props.get("Value", "")
        flags = {str(x).lower() for a in f.all("attr") for x in a[1:]}
        dnp = "dnp" in flags or any(k.strip().lower() in ("dnp", "dnf", "do not populate", "do not place") and v.strip().lower() not in ("", "0", "no", "false") for k, v in props.items())
        side = f.value("layer", "F.Cu")
        drawn = lambda *ends: [tuple(map(float, q[1:3])) for g in f if hasattr(g, "name") and g.name in ("fp_line", "fp_rect", "fp_poly") and str(g.value("layer")).endswith(ends)
                               for q in ([g.get("start"), g.get("end")] if g.get("start") is not None else g.get("pts").all("xy"))]
        body = drawn(".Fab", ".CrtYd") or drawn(".SilkS")
        body = [(fx + x, fy + y) for x, y in (rot(x, y, fa) for x, y in body)]
        b.info[ref] = {"lib": str(f[1]), "props": props, "dnp": dnp or props.get("Value", "").strip().upper() in ("DNP", "DNF", "NM") or bool(re.search(r"(?i)\((dnp|dnf|do not (populate|fit|place))\)", props.get("Value", ""))), "at": (fx, fy), "side": side, "body": body,
                       "pins": {p[1]: (net(p), re.sub(r"_\{([^{}]*)\}", r"_\1", re.sub(rf"_{re.escape(p[1])}$", "", p.value("pinfunction", "") or "")) if p[1] else "") for p in f.all("pad") if isinstance(p[1], str)},
                       "roles": {p[1]: (p.value("pintype", "") or "").split("+")[0] for p in f.all("pad") if isinstance(p[1], str)}}
        for p in f.all("pad"):
            ls = _layers(p, copper)
            if not ls or p[2] == "np_thru_hole" or not net(p):
                continue
            pa = p.floats("at") + [0.0]
            dx, dy = rot(pa[0], pa[1], fa)
            cx, cy = fx + dx, fy + dy
            angle = pa[2] if len(pa) > 3 or len(p.floats("at")) > 2 else 0.0
            drill = p.get("drill")
            off = drill.floats("offset") if drill is not None else []
            ox, oy = off if len(off) == 2 else (0.0, 0.0)
            polys = []
            for poly in _pad_polys(p):
                pts = [rot(x + ox, y + oy, angle) for x, y in poly]
                polys.append([(cx + x, cy + y) for x, y in pts])
            dr = [float(x) for x in (drill or [])[1:] if isinstance(x, str) and x != "oval"]
            b.pads.append(Pad(ref, p[1], net(p), (cx, cy), ls, polys,
                              min(dr) if dr else 0.0, p.value("uuid", "")))
    for g in root:
        edge(g)
    b.outline, b.loose = _join(edges)
    for g in root:
        if hasattr(g, "name") and g.name in ("gr_poly", "gr_rect") and g.value("layer") in copper:
            if g.name == "gr_poly":
                pts = [tuple(map(float, q[1:3])) for q in g.get("pts").all("xy")]
            else:
                (x0, y0), (x1, y1) = g.floats("start")[:2], g.floats("end")[:2]
                pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            if len(pts) > 2:
                b.drawn.append((net(g), g.value("layer"), pts))
    for zn in root.all("zone"):
        if zn.get("keepout") is not None:
            _keepout(b, zn)
            continue
        fill = zn.get("fill")
        gap = float(fill.value("thermal_gap", 0.5)) if fill is not None else 0.5
        polys = zn.all("filled_polygon")
        if not polys and net(zn):
            b.unfilled.append(net(zn))
        for fp in polys:
            pts = [tuple(map(float, p[1:3])) for p in fp.get("pts").all("xy")]
            for a in fp.get("pts").all("arc"):
                raise BoardError("a zone fill contains arcs, which this version cannot read")
            b.fills.append(Fill(net(zn), fp.value("layer", zn.value("layer")), pts, gap))
    return b
