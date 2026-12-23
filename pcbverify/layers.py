"""What every layer does: its copper, what lies between the layers, and which plane carries the return current of the signals above it."""
import math

import numpy as np

from .auto import _area
from .checks import INCONCLUSIVE, NOT_CHECKED, PASS, Check
from .gates.common import Refused
from .highspeed import find
from .network import Copper

STEP = 0.3                # mm between the points looked at along a track
HOLE = 1.3                # mm: shorter breaks are the clearance around a single via, not a gap
CLEAR = 0.5                # mm: usual clearance of a plane around a hole, with a margin
SAME = 0.10               # thicknesses closer than the usual tolerance of a finished board count as equal


def title(b, k):
    return "Top" if k == 0 else "Bottom" if k == len(b.copper) - 1 else f"Inner {k}"


def board_area(b):
    """mm² inside the outline, by counting crossings on a grid, so loose and unordered edges work."""
    if not b.outline:
        pts = np.array([p for q in b.fills for p in q.pts] + [p.at for p in b.pads] or [(0, 0)])
        return float(np.prod(np.ptp(pts, 0))) or 1.0
    e = np.array(b.outline, float)
    lo, hi = e.min((0, 1)), e.max((0, 1))
    h = max(hi - lo) / 400
    ys = np.arange(lo[1] + h * 0.51, hi[1], h)
    total = 0.0
    for y in ys:
        a = e[(e[:, 0, 1] > y) != (e[:, 1, 1] > y)]
        x = np.sort(a[:, 0, 0] + (y - a[:, 0, 1]) * (a[:, 1, 0] - a[:, 0, 0]) / (a[:, 1, 1] - a[:, 0, 1]))
        total += float((x[1::2] - x[::2][:len(x) // 2]).sum()) * h
    return total or float(np.prod(hi - lo))


def _copper(f):
    if not hasattr(f, "copper"):
        f.copper = Copper(f.b)
    return f.copper


def _under(f, cu, t):
    """Points along a track, and for each the index of the plane that carries its return current (-1: none) and that plane's net.
    The clearance around the signal's own vias and pins, and around a single foreign via, is no gap: it takes the plane beside it."""
    b, n = f.b, max(2, math.ceil(math.dist(t.a, t.b) / STEP) + 1)
    pts = [(t.a[0] + (t.b[0] - t.a[0]) * k / (n - 1), t.a[1] + (t.b[1] - t.a[1]) * k / (n - 1)) for k in range(n)]
    down, up = cu.refs(t.layer, pts, (t.net,))
    z = lambda i: np.array([abs(b.z[b.copper[k]] - b.z[t.layer]) if k >= 0 else np.inf for k in i])
    zd, zu = z(down), z(up)
    ref = np.where(zd <= zu, down, up)
    nets = []
    for p, k, o, a, c in zip(pts, ref, np.where(zd <= zu, up, down), np.minimum(zd, zu), np.maximum(zd, zu)):
        net = cu.pour_nets[cu.pour(b.copper[k], [p])[0]] if k >= 0 else ""
        if k >= 0 and o >= 0 and net not in f.ground and c <= a * 1.05:          # as close to the other plane, which may be ground
            other = cu.pour_nets[cu.pour(b.copper[o], [p])[0]]
            net = other if other in f.ground else net
        nets.append(net)
    if (ref < 0).any() and (ref >= 0).any() or any(math.dist(p, c) < r for p in (t.a, t.b) for c, r in f.holes.get(t.net, ())):
        own = [any(math.dist(p, c) < r for c, r in f.holes.get(t.net, ())) for p in pts]
        d, k = math.dist(t.a, t.b) / (n - 1), 0
        while k < n:
            e = k
            while e < n and ref[e] < 0:
                e += 1
            if e > k and (all(own[k:e]) or k > 0 and e < n and (e - k) * d < HOLE):
                side = k - 1 if k > 0 else e if e < n else None
                for q in range(k, e):
                    ref[q], nets[q] = (ref[side], nets[side]) if side is not None else (-2, None)
            k = max(e, k + 1)
    return pts, ref, nets


def review(f):
    """(checks, data for the page)."""
    b, out = f.b, []
    cu = _copper(f)
    n, area = len(b.copper), board_area(b)
    f.holes = {}
    for v in b.vias:
        f.holes.setdefault(v.net, []).append((v.at, v.size / 2 + CLEAR))
    for p in b.pads:
        if len(p.layers) > 1:
            f.holes.setdefault(p.net, []).append((p.at, max(math.dist(p.at, q) for poly in p.polys for q in poly) + CLEAR))
    add = lambda name, v, **k: out.append(Check("layers", name, v, **k))
    stack = {r[0]: r for r in cu.stack.rows}
    fast = {net: l for l in find(f) if (l["gbps"] or 0) >= 0.1 for net in l["nets"]}
    quiet = f.ground | set(f.rails) | {""}

    # what is on each layer
    rows, drawn, far, bad, power = [], [], {}, {}, {}
    gaps = []
    for k, l in enumerate(b.copper):
        ids, cells = np.unique(cu.map[l][cu.map[l] >= 0], return_counts=True)
        pours = sorted(((cu.pour_nets[i], float(c) * cu.step ** 2) for i, c in zip(ids, cells)), key=lambda x: -x[1])
        ts = [t for t in b.tracks if t.layer == l]
        loose = [t for t in ts if cu.pour(l, [((t.a[0] + t.b[0]) / 2, (t.a[1] + t.b[1]) / 2)])[0] < 0]
        pads = [p for p in b.pads if l in p.layers and cu.pour(l, [p.at])[0] < 0]
        copper = sum(a for _, a in pours) + sum(math.dist(t.a, t.b) * t.width for t in loose) + sum(_area(q) for p in pads for q in p.polys)
        mm = {"ground": 0.0, "power": 0.0, "none": 0.0}
        for t in ts:
            if t.net in quiet:
                continue
            L = math.dist(t.a, t.b)
            if n < 2 or L == 0:
                continue
            pts, ref, nets = _under(f, cu, t)
            kind = ["hole" if r == -2 else "none" if r < 0 else "ground" if net in f.ground else "power" for r, net in zip(ref, nets)]
            share = {q: kind.count(q) / len(kind) for q in mm}
            for q in mm:
                mm[q] += share[q] * L
            most = max(share, key=share.get) if any(share.values()) else "ground"
            drawn.append([*(round(v, 2) for v in (*t.a, *t.b)), t.width, k, most, t.net, t.net in fast])
            if t.net in fast:
                piece = L / len(kind)
                for q, store in (("power", power), ("none", bad)):
                    if share[q]:
                        x = store.setdefault(l, [0.0, 0.0, None, None])
                        x[0] += share[q] * L
                        if share[q] * L > x[1]:
                            x[1:] = [share[q] * L, pts[kind.index(q)], t.net]
                away = sum(1 for r in ref if r >= 0 and abs(r - k) > 1) * piece
                if away:
                    x = far.setdefault(l, [0.0, 0.0, None, None])
                    x[0] += away
                    if away > x[1]:
                        x[1:] = [away, pts[len(pts) // 2], t.net]
                gaps += _crossings(pts, ref, nets, kind, piece, t)
        big = pours[0] if pours else ("", 0.0)
        signal = sum(mm.values())
        plane = big[1] > 0.5 * area
        role = ("ground plane" if big[0] in f.ground else "power plane" if big[0] in f.rails else "plane") if plane and signal < 0.02 * area else \
            ("signals and ground" if big[0] in f.ground else "signals and power") if big[1] > 0.15 * area and signal else "signals" if signal else "power" if pours or ts else "empty"
        rows.append({"id": l, "name": title(b, k), "um": round(1000 * b.thickness[l], 1) if b.thickness.get(l) else None, "role": role, "copper": round(100 * min(1, copper / area)), "pours": [[p, round(100 * a / area)] for p, a in pours[:4] if a > 0.005 * area],
                     "signal": round(signal), **{q: round(v) for q, v in mm.items()}, "main": big[0] if plane else ""})
    for k in range(n - 1):
        try:
            h, er = cu.stack.between(b.copper[k], b.copper[k + 1])
            rows[k].update(gap=round(h, 4), er=round(er, 2))
        except Refused:
            pass

    # stackup
    if not cu.stack.rows:
        add("The board has no stackup", INCONCLUSIVE, note="Impedance, delay and heat all depend on the thickness and material between the layers, and the file does not say.", fix="Fill in the physical stackup in KiCad's board setup, using your manufacturer's figures.")
    else:
        miss = [f"{r[0]} {w}" for r in cu.stack.rows if r[1] in ("core", "prepreg") for w, v in (("thickness", r[2]), ("permittivity", r[3])) if not v] + [f"{l} thickness" for l in b.copper if not b.thickness.get(l)]
        add("Stackup is complete", INCONCLUSIVE if miss else PASS, where=", ".join(miss[:6]), note="These are missing, so results that depend on them are not reliable." if miss else "Every layer has a thickness, and every insulator a permittivity.", fix="Fill them in from your manufacturer's stackup." if miss else "")
        total, said = sum(r[2] for r in cu.stack.rows), _general(b)
        if said and not miss:
            ok = abs(total / said - 1) <= SAME
            add("Layers add up to the board's thickness", PASS if ok else INCONCLUSIVE, value=total, limit=said, unit="mm", note="Added up from the stackup, against the thickness written in the board." + ("" if ok else " One of them is wrong."), fix="" if ok else "Correct the stackup.")
        if n >= 4 and not miss and all("gap" in r for r in rows[:-1]):
            g, t = [r["gap"] for r in rows[:-1]], [r["um"] for r in rows]
            odd = [f"{rows[i]['name']} to {rows[i + 1]['name']} is {g[i]:.3g} mm, {rows[n - 2 - i]['name']} to {rows[n - 1 - i]['name']} is {g[n - 2 - i]:.3g} mm" for i in range((n - 1) // 2) if abs(g[i] - g[n - 2 - i]) > SAME * max(g[i], g[n - 2 - i])]
            odd += [f"{rows[i]['name']} is {t[i]:g} µm thick, {rows[n - 1 - i]['name']} {t[n - 1 - i]:g} µm" for i in range(n // 2) if abs(t[i] - t[n - 1 - i]) > SAME * max(t[i], t[n - 1 - i])]
            add("Stackup is the same from both sides", INCONCLUSIVE if odd else PASS, where="; ".join(odd[:3]), note="A board that is built unevenly bends when it is pressed and soldered." if odd else "", fix="Use a symmetrical stackup from your manufacturer." if odd else "")
    if n >= 2:
        i = max(range(n // 2), key=lambda i: abs(rows[i]["copper"] - rows[n - 1 - i]["copper"]))
        a, c = rows[i], rows[n - 1 - i]
        add("Copper balance", NOT_CHECKED, value=abs(a["copper"] - c["copper"]), unit="points apart", note=f"{a['name']} is {a['copper']}% copper and {c['name']} {c['copper']}%. The more alike two facing layers are, the flatter the board stays. Manufacturers give no fixed limit.")

    # return paths of the fast signals
    if n < 2:
        add("Return path", NOT_CHECKED, note="A board with one copper layer has no plane under its signals.")
    elif not fast:
        add("Return path of fast signals", NOT_CHECKED, note="No fast signals were recognised by name. The drawing still shows which plane lies under each track.")
    else:
        worst = False
        for store, name, note, fix in ((bad, "fast signals or clocks without any plane", "Their return current has no plane to follow, so it spreads out and radiates.", "Fill ground under them on the next layer, or move them."),
                                       (power, "fast signals or clocks over a power plane", "Return current then has to cross to ground through capacitors. Layout guides advise against it where it can be avoided.", "Route them next to a ground plane. If that is impossible, put a ground via and a capacitor between that supply and ground where they change planes."),
                                       (far, "nearest plane is not on the next layer", "Another layer lies between these signals and their plane, which widens the loop and couples them to that layer.", "Give every layer with fast signals a plane directly above or below it.")):
            for l, (mm, _, at, net) in store.items():
                if mm > 1:
                    worst = True
                    add(f"{title(b, b.copper.index(l))}: {name}", INCONCLUSIVE, value=mm, unit="mm", xy=at, where=f"{l}, longest on {net.rsplit('/', 1)[-1]}", note=note, fix=fix)
        near = []
        for at, l, net, a, c in gaps:
            if not any(q[1] == l and math.dist(q[0], at) < 1.5 for q in near):
                near.append((at, l, net, a, c))
        for at, l, net, a, c in near[:6]:
            say = lambda q: q.rsplit("/", 1)[-1] if q else "no plane"
            add(f"{net.rsplit('/', 1)[-1]} crosses a gap in its plane", INCONCLUSIVE, xy=at, where=f"{l} at ({at[0]:.2f}, {at[1]:.2f})", note=f"Under it, {say(a)} changes to {say(c)}. The return current has to go around the gap.", fix="Close the gap, or route the signal where the plane is whole.")
        if len(near) > 6:
            add(f"{len(near) - 6} more crossings", INCONCLUSIVE, note="They are drawn on the board.")
        if not worst and not near:
            add("Fast signals run beside a whole ground plane", PASS, note=f"{len(fast)} nets looked at along their full length.")
        gaps = near

    # power planes
    for k, r in enumerate(rows):
        if r["main"] and r["main"] in f.rails and n > 2:
            side = [j for j in (k - 1, k + 1) if 0 <= j < n and rows[j]["main"] in f.ground]
            j = min(side, key=lambda j: abs(b.z[b.copper[j]] - b.z[b.copper[k]]), default=None)
            i = min(j, k) if j is not None else None
            cap = f" The pair is {rows[i]['gap']:.3g} mm apart, which makes {8.854 * rows[i]['er'] / rows[i]['gap'] / 10:.0f} pF per cm² of built-in capacitance." if i is not None and "gap" in rows[i] else ""
            add(f"{r['name']}: {r['main'].rsplit('/', 1)[-1]} plane beside ground", PASS if side else INCONCLUSIVE, where=r["id"], note=("A ground plane on the next layer gives this supply a short path." + cap) if side else "No ground plane lies directly above or below it, so current has a longer loop and the supply is noisier.", fix="" if side else "Swap layers so that power and ground planes face each other.")
    drawn.sort(key=lambda t: (not t[8], {"none": 0, "power": 1, "ground": 2}[t[6]]))
    data = {"layers": rows, "tracks": drawn[:8000], "gaps": [[round(g[0][0], 2), round(g[0][1], 2), b.copper.index(g[1]), g[2]] for g in gaps], "area": round(area), "fast": len(fast), "total": round(sum(r[2] for r in cu.stack.rows), 3) if stack else None}
    return out, data


def _crossings(pts, ref, nets, kind, piece, t):
    """Places along one track where the plane under it ends or becomes another net."""
    out, last, empty = [], None, 0
    for p, r, net, k in zip(pts, ref, nets, kind):
        if k == "hole":
            continue
        if k == "none":
            empty += 1
            if last is not None and empty * piece > HOLE and empty * piece <= HOLE + piece:
                out.append((p, t.layer, t.net, last[1], ""))
            continue
        if last is not None and last[0] == r and last[1] != net:
            out.append((p, t.layer, t.net, last[1], net))
        last, empty = (r, net), 0
    return out


def _general(b):
    import re
    m = re.search(r"\(general\s*\(thickness ([\d.]+)\)", b.text)
    return float(m[1]) if m else None
