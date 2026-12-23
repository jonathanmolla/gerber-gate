"""RF review: radios, feed lines and matching parts, antennas, copper that could act as an antenna, and clock harmonics in receive bands."""
import math
import re

import numpy as np

from . import parts
from .checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check
from .gates.common import Refused
from .gates.si import distance, inside
from .highspeed import bare, find
from .network import C0, Copper, Net, db

BANDS = [("NFC 13.56 MHz", 13.553e6, 13.567e6), ("ISM 433 MHz", 433.05e6, 434.79e6), ("ISM 868 MHz", 863e6, 870e6), ("ISM 915 MHz", 902e6, 928e6), ("GPS L1", 1573.4e6, 1577.5e6),
         ("GPS L5", 1166e6, 1187e6), ("Wi-Fi and Bluetooth 2.4 GHz", 2400e6, 2483.5e6), ("Cellular low band", 699e6, 960e6), ("Wi-Fi 5 GHz", 5150e6, 5850e6)]
FEED = r"(^|[/_\-.(])(rf|ant|antenna|lna|pa|gnss|gps|lora|ble|wifi)(_?(in|out|io|p|n|feed|sw|tx|rx)?\d*)($|[/_\-.)])"
ANTENNA = r"^(AE|ANT|E)\d|antenna|(^|[_:\-])(ifa|mifa|pifa)"
SOCKET = r"(?<![a-z])(u\.?fl|ipex|mhf\d?|(rp-?)?sma|mmcx|coax\w*|bnc|rf_con\w*)(?![a-z])"
NOT_ONE = r"^(R|C|L|D|LED|Q|U|IC|F|FB|Y|SW|TP)\d"         # a diode or a resistor is no antenna, whatever its name holds


def ghz(h):
    return f"{h / 1e9:.4g} GHz" if h >= 1e9 else f"{h / 1e6:.4g} MHz"


def feeds(f):
    """RF nets, the radio they belong to and the antenna or socket at the other end."""
    b, out, done = f.b, [], set()
    ant = {r for r in b.info if f.fitted(r) and re.search(ANTENNA, r + " " + b.info[r]["lib"] + " " + b.parts.get(r, ""), re.I) and not re.match(NOT_ONE, r)}
    sock = {r for r in b.info if f.fitted(r) and re.search(SOCKET, b.info[r]["lib"] + " " + b.parts.get(r, ""), re.I) and not re.match(NOT_ONE, r)
            and len({n for n, _ in f.pins(r).values()} - f.ground - {""}) < 2}                                       # a coaxial socket carries one signal
    fast = {n for l in find(f) if l["kind"] not in ("Unidentified pair",) for n in l["nets"]}
    for n in f.by_net:
        ps = f.by_net[n]
        if not n or n in f.ground or n in f.rails or n in done or n in fast:
            continue
        pins = [f.pins(p.ref).get(p.number, ("", ""))[1] for p in ps]
        if any(p.ref in ant | sock for p in ps) or re.search(FEED, n.rsplit("/", 1)[-1], re.I) or any(re.search(r"^(ant\w*|rf(io|_?in|_?out|_?p|_?n)?\d*|lna_in|rfi_\w+|rfo_\w+|pa_\w+)$", x, re.I) for x in pins):
            net = Net(Copper_(f), n, f.ground | set(f.rails))
            done |= set(net.nets)
            refs = [p for p in b.pads if p.net in net.nets and f.fitted(p.ref)]
            radio = next((p for p in refs if p.ref in f.radios), None) or next((p for p in refs if re.match(r"^(U|IC)\d", p.ref)), None)
            end = next((p for p in refs if p.ref in ant), None) or next((p for p in refs if p.ref in sock), None)
            out.append({"net": n, "circuit": net, "radio": radio, "end": end, "antenna": bool(end and end.ref in ant)})
    return out


def Copper_(f):
    if not hasattr(f, "copper"):
        f.copper = Copper(f.b)
    return f.copper


def feed_checks(f, d):
    b, net, out = f.b, d["circuit"], []
    hz = f.radios.get(d["radio"].ref, {}).get("hz") if d["radio"] else None
    known = hz is not None
    hz = hz or (max((x["hz"] for x in f.radios.values()), default=None)) or 2442e6
    name = d["net"].rsplit("/", 1)[-1]
    add = lambda what, v, **k: out.append(Check("rf", f"{name}: {what}", v, **k))
    L = net.length()
    waves = L * math.sqrt(3.2) / (C0 * 1e12 / hz)
    data = {"name": name, "nets": net.nets, "hz": hz, "mm": round(L, 1), "from": d["radio"].name if d["radio"] else None, "to": d["end"].name if d["end"] else None,
            "parts": [f"{p[0].ref} {b.parts.get(p[0].ref, '')}" for p in net.parts] + [f"{p.ref} {b.parts.get(p.ref, '')} to ground" for p, _, _ in net.to_ground]}
    zs = [(x[2], x[4], x[6], x[7]) for x in net.lines if x[8] != "via"]
    if not zs:
        add("feed line", NOT_CHECKED, note="It has no tracks.")
        return out, {**data, "checks": out}
    w = np.array([z[1] for z in zs])
    z = np.array([z[0] for z in zs])
    mean = float((z * w).sum() / w.sum())
    data["zmean"] = round(mean, 1)
    data["profile"] = [[round(float(a), 1), round(float(l), 2)] for a, l in zip(z, w)][:400]
    band = f" at {ghz(hz)}" + ("" if known else " (assumed band)")
    if waves < 0.05:
        add("line impedance", PASS, value=mean, unit="ohm", note=f"{L:.1f} mm is only {100 * waves:.0f}% of a wavelength{band}, so its impedance hardly matters.")
    else:
        dev = abs(mean / 50 - 1)
        add("line impedance", PASS if dev < 0.1 else INCONCLUSIVE, value=mean, limit=50, u=0.05 * mean, unit="ohm",
            note=f"{L:.1f} mm, {100 * waves:.0f}% of a wavelength{band}.", fix="" if dev < 0.1 else "Set the track width for 50 ohm on this stackup" + (", or bring ground closer beside it." if mean > 50 else "."))
    if d["radio"] and d["end"]:
        try:
            ports = [net.pad_node[next((id(p), l) for l in p.layers if (id(p), l) in net.pad_node)] for p in (d["radio"], d["end"])]
            fr = np.linspace(0.2, 1.8, 161) * hz
            s = net.sparams(ports, fr)
            il, rl = -db(s[80, 1, 0]), -db(s[80, 1, 1])
            if il > 60:
                add("loss from radio to antenna", NOT_CHECKED, note="No continuous copper path was found between its two ends.")
                raise StopIteration
            data.update(f=np.round(fr / 1e9, 4).tolist(), s21=np.round(db(s[:, 1, 0]), 2).tolist(), s11=np.round(db(s[:, 1, 1]), 2).tolist(), loss=round(float(il), 2), back=round(float(rl), 1))
            guess = any(p[3] is None for p in net.parts)
            add("loss from radio to antenna", PASS if il < 1 else INCONCLUSIVE, value=float(il), limit=1, unit="dB", xy=d["radio"].at,
                note=f"Copper, laminate and matching parts together, between 50 ohm ends. 1 dB is a fifth of the power, a common design goal. Reflection {rl:.0f} dB." + (" A matching network is meant to transform a chip that is not 50 ohm, so judge this against the chip's datasheet." if net.parts or net.to_ground else ""))
            st = bare(net, ports)
            if st and st[0] * math.sqrt(3.2) / (C0 * 1e12 / hz) > 0.03:
                at = net.at[st[1]][:2]
                add("branch on the feed line", INCONCLUSIVE, value=st[0], unit="mm", xy=at, note="Copper off the main path detunes the match.", fix="Put matching parts directly on the line.")
        except (StopIteration, np.linalg.LinAlgError):
            pass
    if d["radio"] and d["radio"].ref in f.radios and not net.parts and not net.to_ground and d["antenna"]:
        add("matching network", INCONCLUSIVE, note="The radio goes straight to the antenna with no place for matching parts.", fix="Add footprints for a pi network next to the antenna. Fit 0 ohm if it turns out not to be needed.")
    if L > 3 and len(b.copper) > 1 and net.coplanar > 0.3 * L:
        mid = [((s[3][0][0] + s[3][1][0]) / 2, (s[3][0][1] + s[3][1][1]) / 2) for s in zs]
        gv = np.array([v.at for v in b.vias if v.net in f.ground] or [(1e6, 1e6)])
        dist = np.array([np.sqrt(((gv - m) ** 2).sum(1)).min() for m in mid])
        lim = C0 * 1e12 / hz / math.sqrt(4.3) / 20
        k = int(dist.argmax())
        add("ground vias along the line", PASS if dist.max() < lim else INCONCLUSIVE, value=float(dist.max()), limit=lim, unit="mm", xy=mid[k], note="This line has ground beside it, which must be tied to the plane. Shown is its farthest point from a ground via; the limit is a twentieth of a wavelength in the board, a rule of thumb.", fix="" if dist.max() < lim else "Add ground vias on both sides of the line.")
    if len(b.copper) > 1:
        bad = sum(s[1] for s in zs if not s[2])
        if bad > 0.5:
            at = next(s[3][0] for s in zs if not s[2])
            add("line without ground under it", INCONCLUSIVE, value=bad, unit="mm", xy=at, fix="Fill the ground plane under the whole feed line up to the antenna.")
    data["path"] = [[round(q, 2) for p in x[7] for q in p] + [b.copper.index(x[8])] for x in net.lines if x[7]]
    return out, {**data, "checks": out}


def free_end(info, pads):
    """The part of a module's outline without pads: where its own antenna sits. Returns a polygon or None."""
    if not pads:
        return None
    p = np.array([q.at for q in pads])
    a = np.array(info["body"]) if len(info["body"]) > 3 else p
    if max(np.ptp(a, 0) - np.ptp(p, 0)) < 3:               # no outline in the file: the antenna is on the side without pads
        lo, hi = p.min(0), p.max(0)
        n = {"left": (p[:, 0] < lo[0] + .6).sum(), "right": (p[:, 0] > hi[0] - .6).sum(), "top": (p[:, 1] < lo[1] + .6).sum(), "bottom": (p[:, 1] > hi[1] - .6).sum()}
        k = min(n, key=n.get)
        if n[k] > 2 or sorted(n.values())[1] < 4:
            return None
        d = {"left": (-6, 0), "right": (6, 0), "top": (0, -6), "bottom": (0, 6)}[k]
        a = np.vstack([p, p + d])
    lo, hi, pl, ph = a.min(0), a.max(0), p.min(0), p.max(0)
    room = {"left": pl[0] - lo[0], "right": hi[0] - ph[0], "top": pl[1] - lo[1], "bottom": hi[1] - ph[1]}
    side = max(room, key=room.get)
    if room[side] < 3:
        return None
    x0, x1, y0, y1 = lo[0], hi[0], lo[1], hi[1]
    if side == "left": x1 = pl[0] - 0.8
    if side == "right": x0 = ph[0] + 0.8
    if side == "top": y1 = pl[1] - 0.8
    if side == "bottom": y0 = ph[1] + 0.8
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def copper_in(f, cu, poly, skip=()):
    """Share of a region covered by pours or tracks, by layer."""
    x0, y0 = min(p[0] for p in poly), min(p[1] for p in poly)
    x1, y1 = max(p[0] for p in poly), max(p[1] for p in poly)
    g = np.array([(x, y) for x in np.linspace(x0, x1, 40) for y in np.linspace(y0, y1, 40)])
    g = g[inside(g, [poly])]
    out = {}
    for l in f.b.copper:
        hit = cu.pour(l, g)
        own = [cu.pour_nets.index(n) for n in skip if n in cu.pour_nets]
        c = (hit >= 0) & ~np.isin(hit, own)
        seg = [(t.a, t.b) for t in f.b.tracks if t.layer == l and t.net not in skip and (x0 - 1 < t.a[0] < x1 + 1 or x0 - 1 < t.b[0] < x1 + 1)]
        if seg and len(g):
            c |= distance(g, seg) < 0.15
        if c.any():
            out[l] = float(c.mean())
    return out


def antennas(f, cu, lines):
    """Antennas on the board: modules' own, chip and printed ones."""
    b, out, data = f.b, [], []
    for r, x in f.radios.items():
        pads = [p for p in b.pads if p.ref == r]
        info = b.info[r]
        data.append({"ref": r, "what": f"{f.name[r] or b.parts.get(r)}", "kind": "module with its own antenna" if x["own_antenna"] else "radio", "hz": x["hz"], "at": list(info["at"])})
        if not x["own_antenna"]:
            continue
        end = free_end(info, pads)
        if end is None:
            out.append(Check("rf", f"{r}: antenna clearance", INCONCLUSIVE, xy=info["at"], note="Its antenna end could not be found from the footprint. Compare the copper around it with the module's datasheet."))
            continue
        cop = copper_in(f, cu, end)
        c = np.mean(end, 0)
        on_edge = not b.outline or min(math.dist(c, p) for e in b.outline for p in _along(e)) < max(12, max(math.dist(p, c) for p in end) + 3)
        worst = max(cop.values(), default=0)
        out.append(Check("rf", f"{r}: copper under the module's antenna", PASS if worst < 0.01 else INCONCLUSIVE if worst < 0.1 or not (parts.library(f.name[r])[1] or {}).get("keepout") else FAIL, value=100 * worst, limit=0, unit="% covered", xy=tuple(c),
                         where=", ".join(f"{l} {100 * v:.0f}%" for l, v in cop.items()), note="Copper there detunes the antenna and shortens the range.", fix="" if worst < 0.01 else "Clear all layers under and beside the antenna end of the module, or let it hang over the board edge."))
        out.append(Check("rf", f"{r}: antenna at the board edge", PASS if on_edge else INCONCLUSIVE, xy=tuple(c), note="" if on_edge else "The antenna end points into the board.", fix="" if on_edge else "Turn the module so that its antenna end is at the edge."))
    for d in lines:
        if not d["antenna"]:
            continue
        p = d["end"]
        info = b.info[p.ref]
        hz = f.radios.get(d["radio"].ref, {}).get("hz", 2442e6) if d["radio"] else 2442e6
        data.append({"ref": p.ref, "what": b.parts.get(p.ref, ""), "kind": "antenna on the board", "hz": hz, "at": list(p.at)})
        if len(info["body"]) >= 4:
            a = np.array(info["body"])
            box = [(a[:, 0].min(), a[:, 1].min()), (a[:, 0].max(), a[:, 1].min()), (a[:, 0].max(), a[:, 1].max()), (a[:, 0].min(), a[:, 1].max())]
            cop = copper_in(f, cu, box, set(d["circuit"].nets))
            worst = max(cop.values(), default=0)
            out.append(Check("rf", f"{p.ref}: copper under the antenna", PASS if worst < 0.02 else INCONCLUSIVE, value=100 * worst, unit="% covered", xy=p.at, where=", ".join(f"{l} {100 * v:.0f}%" for l, v in cop.items()),
                             note="Most chip and printed antennas need all layers clear. Some are made to sit over ground, so compare this with its datasheet." if worst >= 0.02 else ""))
    # copper areas with one feed are printed antennas too, whether poured or drawn
    areas = {}
    for q in b.fills:
        if q.layer in b.copper and q.net and q.net not in f.ground and q.net not in f.rails:
            areas.setdefault((q.net, q.layer), []).extend(q.pts)
    big = [d for d in b.drawn if d[0] not in f.ground and d[0] not in f.rails or not d[0]]
    for k, (n, l, pts) in enumerate(big):
        if np.ptp(np.array(pts), 0).max() > 8:
            key = next((a for a in areas if a[1] == l and _touch(areas[a], pts)), (n or f"drawn shape {k + 1}", l))
            areas.setdefault(key, []).extend(pts)
    for (n, l), pts in areas.items():
        if len({p.ref for p in b.pads if p.net == n and n}) > 1:
            continue
        a = np.array(pts)
        solid = max((np.ptp(np.array(p), 0) for m, x, p in [(q.net, q.layer, q.pts) for q in b.fills] + b.drawn if x == l and (m == n or n.startswith("drawn")) and _touch(pts, p)), key=lambda v: v[0] * v[1])
        ext = solid if solid.min() > 0.3 * np.ptp(a, 0).min() else np.ptp(a, 0)
        ext = body_size([p for m, x, p in [(q.net, q.layer, q.pts) for q in b.fills] + b.drawn if x == l and _touch(pts, p) and (m == n or n.startswith("drawn"))], ext)
        if max(ext) < 8:
            continue
        mid = a.mean(0)
        down, above = cu.refs(l, [mid], (n,))
        ref = int(down[0]) if down[0] >= 0 else int(above[0])
        title = n.rsplit("/", 1)[-1]
        if ref >= 0:
            try:
                h, er = cu.stack.between(l, b.copper[ref])
                assumed = ""
            except Refused:
                h, er, assumed = abs(b.z[l] - b.z[b.copper[ref]]), 4.4, " The board has no stackup, so FR-4 with a permittivity of 4.4 was assumed."
            fr = patch(float(ext[0]), float(ext[1]), h, er)
            text = f"A patch {ext[0]:.1f} x {ext[1]:.1f} mm over {b.copper[ref]}: about {ghz(fr[0])} along its longer side and {ghz(fr[1])} along its shorter one. The feed point decides which is used.{assumed}"
        else:
            fr = [C0 * 1e12 / 4 / max(ext) / math.sqrt(1.8)]
            text = f"No ground under it. As a quarter-wave radiator it would work near {ghz(fr[0])}."
        data.append({"ref": title, "what": f"{ext[0]:.1f} x {ext[1]:.1f} mm of copper on {l}", "kind": "printed antenna", "hz": fr[0], "at": [round(float(v), 2) for v in mid]})
        out.append(Check("rf", f"{title}: printed antenna", INCONCLUSIVE, value=fr[0] / 1e6, unit="MHz", u=0.04 * fr[0] / 1e6, xy=(float(mid[0]), float(mid[1])), note=text + " Confirm with a measurement or a 3-D simulation."))
    c, d = coils(f, cu)
    return out + c, data + d


def body_size(polys, fallback, n=60):
    """Sides of the largest rectangle that fits in the copper, so that a feed line does not count as part of a patch."""
    a = np.vstack([np.array(p) for p in polys])
    lo, hi = a.min(0), a.max(0)
    step = float(max(hi - lo)) / n
    xs, ys = np.arange(lo[0] + step / 2, hi[0], step), np.arange(lo[1] + step / 2, hi[1], step)
    X, Y = np.meshgrid(xs, ys)
    m = np.zeros(X.size, bool)
    for p in polys:
        m |= inside(np.c_[X.ravel(), Y.ravel()], [p])
    m, r = m.reshape(X.shape), 2
    pad = np.pad(m, 2 * r)                                     # close narrow slits, such as those beside an inset feed
    grow = np.lib.stride_tricks.sliding_window_view(pad, (2 * r + 1, 2 * r + 1)).any((2, 3))
    m = np.lib.stride_tricks.sliding_window_view(grow, (2 * r + 1, 2 * r + 1)).all((2, 3))
    best, high = (0, None), np.zeros(len(xs), int)
    for j in range(len(ys)):
        high = np.where(m[j], high + 1, 0)
        for i in range(len(xs)):
            h = high[i]
            for k in range(i, len(xs)):
                h = min(h, high[k])
                if not h:
                    break
                if h * (k - i + 1) > best[0]:
                    best = (h * (k - i + 1), (k - i + 1, h, i, j))
    if not best[1] or best[0] < 0.3 * m.sum():
        return fallback
    # to the true edges of the copper around that rectangle, which the grid only finds to one cell
    w, h, i, j = best[1]
    snap = lambda v, side: min(np.unique(a[:, side]), key=lambda e: abs(e - v))
    x0, x1, y0, y1 = lo[0] + i * step, lo[0] + (i + w) * step, lo[1] + (j + 1 - h) * step, lo[1] + (j + 1) * step
    s = [snap(x0, 0), snap(x1, 0), snap(y0, 1), snap(y1, 1)]
    x0, x1, y0, y1 = (e if abs(e - v) < 1.5 * step else v for e, v in zip(s, (x0, x1, y0, y1)))
    return np.array([x1 - x0, y1 - y0])


def _touch(a, p):
    a, p = np.array(a), np.array(p)
    return bool((a.min(0) <= p.max(0) + .05).all() and (p.min(0) <= a.max(0) + .05).all())


def coils(f, cu):
    """Spiral tracks: NFC and wireless-power coils. Inductance from the current-sheet formula (Mohan and others, 1999)."""
    b, out, data = f.b, [], []
    by = {}
    for t in b.tracks:
        by.setdefault((t.net, t.layer), []).append(t)
    for (net, layer), ts in by.items():
        if len(ts) < 12 or net in f.ground:
            continue
        p = np.array([(t.a, t.b) for t in ts])
        lo, hi = p.reshape(-1, 2).min(0), p.reshape(-1, 2).max(0)
        c = (lo + hi) / 2
        a = np.arctan2(p[:, 1, 1] - c[1], p[:, 1, 0] - c[0]) - np.arctan2(p[:, 0, 1] - c[1], p[:, 0, 0] - c[0])
        a = (a + math.pi) % (2 * math.pi) - math.pi
        turns = np.abs(a).sum() / 2 / math.pi
        L = np.sqrt(((p[:, 1] - p[:, 0]) ** 2).sum(1))
        rad = (np.sqrt(((p.mean(1) - c) ** 2).sum(1)) * L).sum() / L.sum()
        outer = float((hi - lo).mean())
        if turns < 1.8 or outer < 5 or L.sum() < 0.6 * turns * 2 * math.pi * rad:
            continue
        inner = max(0.1, 4 * rad / 1.12 - outer)
        avg, fill = (outer + inner) / 2e3, (outer - inner) / (outer + inner)
        ind = 4e-7 * math.pi * turns ** 2 * avg * 1.27 / 2 * (math.log(2.07 / fill) + 0.18 * fill + 0.13 * fill ** 2)
        w = ts[len(ts) // 2].width
        r = 1.72e-8 * L.sum() / 1000 / (w / 1000 * (b.thickness.get(layer, .035) or .035) / 1000)
        cap = 1 / ((2 * math.pi * 13.56e6) ** 2 * ind)
        name = net.rsplit("/", 1)[-1] or "Coil"
        data.append({"ref": name, "what": f"{turns:.1f} turns, {outer:.0f} mm", "kind": "coil", "hz": 13.56e6, "at": [round(float(v), 2) for v in c]})
        out.append(Check("rf", f"{name}: coil on {layer}", INCONCLUSIVE, value=ind * 1e6, u=0.1 * ind * 1e6, unit="µH", xy=tuple(map(float, c)), note=f"{turns:.1f} turns, {r:.2g} ohm. For NFC at 13.56 MHz it needs about {cap * 1e12:.0f} pF in total, including the chip's own."))
        under = {l: float((cu.map[l][int((c[1] - cu.y0) / cu.step), int((c[0] - cu.x0) / cu.step)] >= 0)) for l in b.copper}
        if any(under.values()):
            out.append(Check("rf", f"{name}: copper inside the coil", INCONCLUSIVE, xy=tuple(map(float, c)), where=", ".join(l for l, v in under.items() if v), note="Current induced in that copper works against the coil's own field.", fix="Clear all layers inside and under the coil."))
    return out, data


def patch(L, W, h, er):
    """Resonances of a rectangular patch along both sides (Hammerstad's edge extension), Hz."""
    out = []
    for l, w in ((max(L, W), min(L, W)), (min(L, W), max(L, W))):
        e = (er + 1) / 2 + (er - 1) / 2 / math.sqrt(1 + 12 * h / w)
        d = 0.412 * h * (e + .3) * (w / h + .264) / (e - .258) / (w / h + .8)
        out.append(C0 * 1e12 / 2 / (l + 2 * d) / math.sqrt(e))
    return out


def _along(e, n=12):
    return [(e[0][0] + (e[1][0] - e[0][0]) * k / n, e[0][1] + (e[1][1] - e[0][1]) * k / n) for k in range(n + 1)]


def unintended(f, cu):
    """Copper that can radiate without being meant to."""
    b, out = f.b, []
    top = 1e9                                                  # emission tests of a digital board reach at least this far
    for l in find(f):
        if l["gbps"]:
            top = max(top, l["gbps"] * 1e9)
    top = max([top] + [x["hz"] for x in f.radios.values()])
    lam = C0 * 1e12 / top / math.sqrt(3.2)
    # copper with no net or a net without pads
    floating = [(max(np.ptp(np.array(q.pts), 0)), q) for q in b.fills if q.layer in b.copper and q.net == "" or (q.layer in b.copper and q.net not in f.by_net)]
    for ext, q in sorted(floating, key=lambda x: -x[0])[:3]:
        if ext > lam / 10:
            c = np.mean(q.pts, 0)
            out.append(Check("rf", "Floating copper", INCONCLUSIVE, value=float(ext), limit=lam / 10, unit="mm", xy=tuple(map(float, c)), note=f"This area on {q.layer} is connected to nothing and can re-radiate near {ghz(C0 * 1e12 / 2 / ext / 1.8)}.", fix="Connect it to ground with vias, or remove it."))
    # track ends that go nowhere
    ends = {}
    for t in b.tracks:
        for p in (t.a, t.b):
            ends.setdefault((t.net, t.layer, round(p[0], 2), round(p[1], 2)), []).append(t)
    stops = {(v.net, l, round(v.at[0], 2), round(v.at[1], 2)) for v in b.vias for l in v.layers}
    pads = {}
    for p in b.pads:
        pads.setdefault(p.net, []).append(p)
    loose = []
    for (net, layer, x, y), ts in ends.items():
        if len(ts) == 1 and (net, layer, x, y) not in stops and net not in f.ground:
            k = int(cu.pour(layer, [(x, y)])[0])
            if k >= 0 and cu.pour_nets[k] == net:
                continue                                       # it ends in its own pour
            if any(layer in p.layers and math.dist(p.at, (x, y)) < 6 and inside([(x, y)], p.polys)[0] for p in pads.get(net, [])) or any(v.net == net and math.dist(v.at, (x, y)) < v.size / 2 for v in b.vias):
                continue
            if any(o is not ts[0] and o.net == net and o.layer == layer and distance([(x, y)], [(o.a, o.b)])[0] < (o.width + ts[0].width) / 2 for o in b.tracks):
                continue
            L = math.dist(ts[0].a, ts[0].b)
            if L > lam / 20:
                loose.append((L, net, layer, (x, y)))
    for L, net, layer, at in sorted(loose, key=lambda x: -x[0])[:4]:
        out.append(Check("rf", f"{net.rsplit('/', 1)[-1] or 'Track'}: open track end", INCONCLUSIVE, value=L, limit=lam / 20, unit="mm", xy=at, where=layer, note=f"It radiates best near {ghz(C0 * 1e12 / 4 / L / 1.8)}.", fix="Remove the unused end."))
    # ground pours far from a stitching via
    if len(b.copper) > 1:
        gv = np.array([v.at for v in b.vias if v.net in f.ground] + [p.at for p in b.pads if p.net in f.ground and len(p.layers) > 1] or [(1e6, 1e6)])
        ids = [cu.pour_nets.index(n) for n in f.ground if n in cu.pour_nets]
        worst = (0.0, None, None)
        for l in b.copper:
            j, i = np.nonzero(np.isin(cu.map[l][::12, ::12], ids))
            if not len(i):
                continue
            p = np.c_[cu.x0 + (i * 12 + .5) * cu.step, cu.y0 + (j * 12 + .5) * cu.step]
            best = np.full(len(p), np.inf)
            for k in range(0, len(gv), 200):
                best = np.minimum(best, np.sqrt(((p[:, None] - gv[None, k:k + 200]) ** 2).sum(2)).min(1))
            k = int(best.argmax())
            if best[k] > worst[0]:
                worst = (float(best[k]), l, tuple(map(float, p[k])))
        if worst[1] and worst[0] < 1e5:
            q = C0 * 1e12 / (4 * worst[0] * math.sqrt(4.3))
            out.append(Check("rf", "Ground pour far from any ground via", PASS if q > 1.5 * top else INCONCLUSIVE, value=worst[0], limit=C0 * 1e12 / (4 * 1.5 * top * math.sqrt(4.3)), unit="mm", xy=worst[2], where=worst[1],
                             note=f"Its edge can resonate near {ghz(q)}; judged up to {ghz(top)}.", fix="" if q > 1.5 * top else "Add ground vias near there."))
    return out


def harmonics(f):
    """Clock harmonics that fall inside a band this board receives."""
    out, rows = [], []
    mine = [(n, lo, hi) for n, lo, hi in BANDS if any(lo * 0.99 <= x["hz"] <= hi * 1.01 for x in f.radios.values())]
    for r, hz in f.clocks.items():
        for n, lo, hi in mine:
            k = [m for m in range(max(2, math.ceil(lo / hz)), math.floor(hi / hz) + 1)]
            if k:
                rows.append({"clock": r, "hz": hz, "band": n, "n": k[:6], "at": [ghz(m * hz) for m in k[:6]]})
                if hz >= 1e6:
                    out.append(Check("rf", f"{r} ({ghz(hz)}): harmonics in {n}", NOT_CHECKED, xy=f.b.info[r]["at"], note=f"Harmonic {', '.join(map(str, k[:5]))} lands at {', '.join(ghz(m * hz) for m in k[:3])}. How strong they are cannot be told from the layout.",
                                     fix="Keep the clock's tracks short and over solid ground, away from the antenna and its feed line."))
    if f.clocks and mine and not out:
        out.append(Check("rf", "Clock harmonics in receive bands", PASS, note="No harmonic of its clocks falls in a band this board uses."))
    return out, rows


def review(f):
    """(checks, plot data)."""
    try:
        cu = Copper_(f)
        lines = feeds(f) if cu.stack.rows else []
    except Refused as e:
        return [Check("rf", "RF analysis", INCONCLUSIVE, note=str(e))], {}
    out, plots = [], []
    for d in lines[:12]:
        c, p = feed_checks(f, d)
        out += c
        plots.append(p)
    c, ants = antennas(f, cu, lines)
    out += c + unintended(f, cu)
    c, rows = harmonics(f)
    out += c
    if not f.radios and not lines and not ants:
        out.insert(0, Check("rf", "No radio found", NOT_CHECKED, note="No radio chip, antenna or RF net was recognised. Copper that could radiate by accident was still checked."))
    return out, {"lines": plots, "antennas": ants, "clocks": rows, "bands": [b[0] for b in BANDS]}
