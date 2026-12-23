"""High-speed review: finds the fast links, simulates each one through its real copper and says how fast it can run."""
import math
import re

import numpy as np

from .auto import is_ground
from .checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check
from .gates.common import Refused
from .gates.si import distance
from .network import Copper, Net, db

# name, pattern on net names, ohms (pair or single), Gbit/s the link needs, equalised by the receiver at that rate, impedance tolerance,
# mismatch within the pair that layout guides allow in ps (None: none was found, so only the simulated eye judges it)
LINKS = [
    ("USB 3", r"(ss_?[tr]x|usb3?_?ss|superspeed|usb3\w*[tr]x|[tr]x[12]?_?ss)", 90, 5.0, True, 0.15, 1.0), ("PCI Express", r"(pcie|pex|peg)\w*", 85, 5.0, True, 0.15, 1.0), ("SATA", r"sata", 100, 6.0, True, 0.15, 1.0),
    ("HDMI", r"(hdmi|tmds)", 100, 3.4, True, 0.15, 44.0), ("DisplayPort", r"(^|[/_.])(e?dp\d?_(tx|ml|lane|l\d|d\d|\d)|displayport)", 100, 5.4, True, 0.10, 20.0),
    ("MIPI", r"(mipi|(^|[/_.])[cd]si\d*|(^|[/_.])cam\d*_(d|c))", 100, 1.5, False, 0.15, 13.0), ("LVDS", r"lvds", 100, 1.0, False, 0.10, None), ("10G Ethernet", r"(xfi|sfi|10gbase|usxgmii|xaui)", 100, 10.3, True, 0.10, None), ("SGMII", r"sgmii", 100, 1.25, False, 0.15, 2.0),
    ("Ethernet", r"(mdi|(^|[/_.])(eth|trd|phy|lan|gbe)\w*(\d|[_tr]x|[tr]d))", 100, 0.25, False, 0.10, 3.4), ("USB 2", r"(usb|(^|[/_.])d[mp+\-]?$|(^|[/_.])(ud|dd)[mp+\-]|hub_d)", 90, 0.48, False, 0.15, 8.5),
    ("DDR clock or strobe", r"(dqs|(^|[/_.])ck_?[tcpn]?\d*(_|$)|ddr\w*clk)", 100, 1.6, False, 0.10, None), ("CAN", r"can\w*[hl]?", 120, 0.005, False, None, None), ("RS-485", r"(rs-?485|rs-?422)", 120, 0.01, False, None, None)]
SINGLE = [("Quad SPI", r"(qspi|spi_?(d|io|dq)\d|flash_(d|io|sd|clk|sck))", 50, 0.1), ("DDR data", r"(ddr\w*|dram\w*|mem\w*)_?dq\d+", 50, 0.8), ("SD or eMMC", r"(sdio|sdmmc|emmc|sd_?(d|dat|cmd|clk))", 50, 0.1), ("RGMII", r"rgmii", 50, 0.25),
          ("Fast clock", r"(clk|clock|mclk|sclk|sck|refclk|osc|xtal)", 50, 0.1)]
BACKED = {"USB 3", "PCI Express", "SATA", "HDMI", "DisplayPort", "MIPI", "SGMII", "Ethernet", "USB 2"}      # their impedance tolerance is published; the others can only ask for a look
VIA_NEAR = 5.08           # farthest ground via from a signal's layer change, 200 mil
RATES = [0.01, 0.05, 0.1, 0.25, 0.48, 1.0, 1.5, 2.5, 3.4, 5.0, 6.0, 8.0, 10.0, 12.0, 16.0, 20.0, 25.0, 32.0]
OPEN_EYE = 0.5            # worst-case eye height aimed for without equalisation, as a share of the swing: a design choice
ENDS = [(r"^(.*?)([_\-.]?)(P|N)((?:_C|_R|_CONN|_AC)?\d{0,2})$", {"P": "N"}), (r"^(.*?)()(\+|-)(\d{0,2})$", {"+": "-"}), (r"^(.*?)([_\-.]?)(DP|DM)(\d{0,2})$", {"DP": "DM"}),
        (r"^(.*?[_\-.]?D)()(P|M)(\d{0,2})$", {"P": "M"}), (r"^(.*?[_\-.])()(H|L)(\d{0,2})$", {"H": "L"}), (r"^(.*?)([_\-.])(T|C)(\d{0,2})$", {"T": "C"})]


def pairs(nets):
    """Differential pairs by name: {(p, n)}."""
    nets, low, out, used = list(nets), {n.upper(): n for n in nets}, [], set()
    for pat, flip in ENDS:
        for n in nets:
            m = re.match(pat, n, re.I)
            if m and n not in used and m[3].upper() in flip:
                o = low.get(f"{m[1]}{m[2]}{flip[m[3].upper()]}{m[4]}".upper())
                if o and o not in used and o != n:
                    out.append((n, o))
                    used |= {n, o}
    return out


def find(f):
    """Fast links on the board: [{kind, nets, ohms, gbps, eq}]."""
    b = f.b
    length = {}
    for t in b.tracks:
        length[t.net] = length.get(t.net, 0) + math.dist(t.a, t.b)
    skip = f.ground | set(f.rails)
    nets = [n for n in length if n and n not in skip and not n.startswith("unconnected-")]
    out, seen = [], set()
    for p, n in pairs(nets):
        name = p + " " + n
        fn = " ".join(f.pins(q.ref).get(q.number, ("", ""))[1] for q in f.by_net.get(p, []))
        parts = " ".join(f.b.info[q.ref]["lib"] + f.b.parts.get(q.ref, "") for q in f.by_net.get(p, []))
        kind = next((k for q in (p.rsplit("/", 1)[-1], p) for k in LINKS if re.search(k[1], q, re.I)), None) or next((k for k in LINKS[:-2] if re.search(k[1], fn, re.I)), None)
        if kind is None and re.search(r"usb", parts, re.I):
            kind = next(k for k in LINKS if k[0] == "USB 2")
        seen |= {p, n}
        out.append({"kind": kind[0] if kind else "Unidentified pair", "nets": (p, n), "ohms": kind[2] if kind else 100, "gbps": kind[3] if kind else None, "eq": kind[4] if kind else False, "tol": kind[5] if kind else None, "skew": kind[6] if kind else None, "mm": length[p]})
    for n in nets:
        if n in seen:
            continue
        k = next((k for k in SINGLE if re.search(k[1], n.rsplit("/", 1)[-1], re.I)), None)
        if k and length[n] > 5:
            out.append({"kind": k[0], "nets": (n,), "ohms": k[2], "gbps": k[3], "eq": False, "tol": 0.10, "skew": None, "mm": length[n]})
    return sorted(out, key=lambda x: (-(x["gbps"] or 0), -x["mm"]))


def ends(f, net):
    """The two pads a signal travels between: the biggest parts, on different sides if possible."""
    small = {q.ref for p in net.parts for q in p[:2]} | {p[0].ref for p in net.to_ground}
    best = {}
    for p in f.b.pads:
        if p.net in net.nets and p.ref not in small and f.fitted(p.ref) and not re.match(r"^(TP|D|FID|MH?)\d", p.ref):
            best.setdefault(p.ref, p)
    c = sorted(best.values(), key=lambda p: (not re.match(r"^(U|IC|J|P|CN|X|CON|MOD|A)", p.ref, re.I), -len(f.pins(p.ref))))
    return (c[0], max(c[1:3], key=lambda p: math.dist(p.at, c[0].at))) if len(c) > 1 else None


def eye(s21, rate, f):
    """Worst-case eye height of a bit pattern (peak distortion), and the pulse as sampled over bits.

    s21 is given at f = k * rate / 32, k = 0..255, so one bit has 16 samples."""
    rise = np.exp(-(f / (0.8 * rate * 1e9)) ** 2)                 # finite edges of the driver
    h = np.fft.irfft(np.append(s21 * rise, 0), 512)
    pulse = np.convolve(np.r_[h, h], np.ones(16))[512:1024]
    k0 = int(np.argmax(np.abs(pulse)))
    best = -9.0
    for k in range(k0 - 4, k0 + 5):
        cur = pulse[np.arange(k - 16 * 8, k + 16 * 23, 16) % 512]
        best = max(best, abs(cur[8]) - (np.abs(cur).sum() - abs(cur[8])))
    return max(0.0, float(best)), pulse[np.arange(k0 - 32, k0 + 96) % 512]


def simulate(f, cu, link):
    """S-parameters, delay and shape of one link. None if its two ends cannot be found."""
    planes = f.ground | set(f.rails)
    halves = []
    first = [Net(cu, n, planes) for n in link["nets"]]
    for k, n in enumerate(first):
        net = Net(cu, link["nets"][k], planes, mate=first[1 - k].nets) if len(first) == 2 else n
        e = ends(f, net)
        if not e or not net.lines:
            return None
        halves.append((net, [net.pad_node[next((id(p), l) for l in p.layers if (id(p), l) in net.pad_node)] for p in e], e))
    z0 = link["ohms"] / len(halves)

    def s(freqs):
        both = [n.sparams(p, freqs, z0) for n, p, _ in halves]
        return both[0] if len(both) == 1 else (both[0][:, :] + both[1][:, :]) / 2      # includes the effect of skew
    fr = np.linspace(20e6, 20e9, 400)
    S = [n.sparams(p, fr, z0) for n, p, _ in halves]
    delay = [float(-np.polyfit(fr[:60], np.unwrap(np.angle(x[:60, 1, 0])), 1)[0] / 2 / math.pi * 1e12) for x in S]
    return {"halves": halves, "f": fr, "S": sum(S) / len(S), "delay": delay, "s": s, "z0": z0}


def bare(net, ports):
    """Copper that leads nowhere: length and end of the longest branch off the route between the two ports."""
    adj = {}
    for i, j, z, d, L, *_ , layer in net.lines:
        adj.setdefault(i, []).append((j, L if layer != "via" else 0))
        adj.setdefault(j, []).append((i, L if layer != "via" else 0))
    for i, j, *_ in net.series:
        adj.setdefault(i, []).append((j, 0))
        adj.setdefault(j, []).append((i, 0))
    prev, todo = {ports[0]: None}, [ports[0]]
    for n in todo:
        for m, _ in adj.get(n, []):
            if m not in prev:
                prev[m] = n
                todo.append(m)
    if ports[1] not in prev:
        return None
    route, n = set(), ports[1]
    while n is not None:
        route.add(n)
        n = prev[n]
    dist, todo, worst = {n: 0.0 for n in route}, list(route), (0.0, None)
    for n in todo:
        for m, L in adj.get(n, []):
            if m not in dist:
                dist[m] = dist[n] + L
                todo.append(m)
                worst = max(worst, (dist[m], m), key=lambda x: x[0])
    return worst


def crosstalk(f, cu, nets):
    """Strongest neighbour of a net: (share of its swing, net, mm side by side, gap). Howard Johnson's estimate, 1 / (1 + (D/H)^2)."""
    b, total = f.b, {}
    if not hasattr(cu, "by_layer"):
        quiet = f.ground | set(f.rails) | {""}
        cu.by_layer = {}
        for l in b.copper:
            ts = [t for t in b.tracks if t.layer == l and t.net not in quiet]
            cu.by_layer[l] = (ts, np.array([(t.a, t.b) for t in ts], float).reshape(-1, 2, 2))
    for t in [t for t in b.tracks if t.net in nets and math.dist(t.a, t.b) > 0.5]:
        L, (others, seg) = math.dist(t.a, t.b), cu.by_layer[t.layer]
        if not others:
            continue
        u = np.array([(t.b[0] - t.a[0]) / L, (t.b[1] - t.a[1]) / L])
        k, hs = b.copper.index(t.layer), []
        for o in (k + 1, k - 1):
            if 0 <= o < len(b.copper) and (cu.map[b.copper[o]] >= 0).any():
                try:
                    hs.append(cu.stack.between(t.layer, b.copper[o])[0])
                except Refused:
                    pass
        H = min(hs, default=1.0) + b.thickness.get(t.layer, .035) / 2
        d = seg - np.array(t.a)
        along = d @ u
        side = np.abs(d[..., 0] * u[1] - d[..., 1] * u[0])
        run = np.minimum(L, along.max(1)) - np.maximum(0, along.min(1))
        for m in np.flatnonzero((run > 0.5) & (np.abs(side[:, 0] - side[:, 1]) < 0.3 * run) & (side.min(1) < 10 * H)):
            o, D = others[m], side[m].mean()
            if o.net in nets:
                continue
            c = total.setdefault(o.net, [0.0, 0.0, 9e9])
            c[0] += run[m] / (1 + (D / H) ** 2)
            c[1] += run[m]
            c[2] = min(c[2], D - (t.width + o.width) / 2)
    return total


def analyse(f, cu, link):
    """Checks and plot data for one link."""
    name = " / ".join(n.rsplit("/", 1)[-1] for n in link["nets"])
    title, out = f"{link['kind']}: {name}", []
    add = lambda what, v, **k: out.append(Check("highspeed", f"{title}: {what}", v, **k))
    data = {"name": name, "kind": link["kind"], "nets": list(link["nets"]), "need": link["gbps"], "ohms": link["ohms"], "mm": round(link["mm"], 1)}
    try:
        r = simulate(f, cu, link)
    except (Refused, np.linalg.LinAlgError, StopIteration) as e:
        add("simulation", INCONCLUSIVE, note=str(e) or "Its copper could not be followed.")
        return out, {**data, "checks": out}
    if r is None:
        add("simulation", NOT_CHECKED, note="Only one end of this link is on the board, or it has no tracks.")
        return out, {**data, "checks": out}
    (net, ports, e) = r["halves"][0]
    data["from"], data["to"] = e[0].name, e[1].name
    s21, s11 = r["S"][:, 1, 0], r["S"][:, 0, 0]
    dc = float(abs(s21[0]))
    if dc < 0.3:
        gaps = [p[0].ref for p in net.parts]
        add("path", INCONCLUSIVE if (link["gbps"] or 0) > 0.1 else NOT_CHECKED, note=f"No continuous copper path was found between {e[0].name} and {e[1].name}" + (f" through {', '.join(gaps)}" if gaps else "") + ". The board may be unrouted here.")
        return out, {**data, "checks": out}
    lost = sorted({x for n, _, _ in r["halves"] for x in n.cut})
    if lost:                                                    # copper beyond these is missing from the simulation, so it cannot be a clean pass
        add("parts not followed", INCONCLUSIVE, note=f"It joins more nets than are followed. Left out: {', '.join(lost[:8])}. The simulation may miss their effect.")
    # fastest rate
    best, heights = 0.0, []
    for rate in RATES:
        fr = np.arange(256) * rate * 1e9 / 32
        fr[0] = rate * 1e6
        h, p = eye(r["s"](fr)[:, 1, 0], rate, fr)
        heights.append((rate, round(h, 3)))
        if h >= OPEN_EYE and best == (heights[-2][0] if len(heights) > 1 else 0.0):
            best = rate
    data["heights"], data["fastest"] = heights, best
    need = link["gbps"]
    plain = lambda g: f"{g:g} Gbit/s" if g >= 1 else f"{g * 1000:g} Mbit/s"
    if need:
        fr = np.arange(256) * need * 1e9 / 32
        fr[0] = need * 1e6
        h, p = eye(r["s"](fr)[:, 1, 0], need, fr)
        data["pulse"] = np.round(p, 4).tolist()
        v = PASS if h >= OPEN_EYE else INCONCLUSIVE if link["eq"] or h > 0.02 else FAIL      # a closed eye without equalisation means bit errors
        add(f"worst-case eye at {plain(need)}", v, value=100 * h, limit=100 * OPEN_EYE, unit="% open", xy=e[0].at,
            note=f"The layout alone carries up to {plain(best) if best else 'less than ' + plain(RATES[0])} without equalisation." + (" This standard's receivers equalise, so check the chip's own loss budget." if v == INCONCLUSIVE and link["eq"] else ""),
            fix="" if v == PASS else "Look at the impedance, stub and return-path findings of this link first.")
        ny = need / 2 * 1e9
        rl = float(-db(s11[np.abs(r["f"] - max(ny, r["f"][0])).argmin()]))
        il = float(-db(s21[np.abs(r["f"] - max(ny, r["f"][0])).argmin()]))
        data["loss"], data["return"] = round(il, 2), round(rl, 1)
        if need >= 1:
            add(f"reflection at {ny / 1e9:.3g} GHz", PASS if rl >= 15 else INCONCLUSIVE, value=rl, limit=15, unit="dB return loss", note="Higher is better. At 15 dB, 3% of the power bounces back.")
    # impedance along the way
    prof, short = [], 0.05 * 1000 / (need or 1) / 6.5            # mm that matter: a twentieth of a bit
    zs = [(x[2], x[4]) for x in net.lines if x[8] != "via" and x[6]]
    zd = np.array([z for z, _ in zs]) * len(r["halves"]) if zs else np.array([])
    w = np.array([l for _, l in zs])
    if len(zd):
        mean = float((zd * w).sum() / w.sum())
        off = float(w[np.abs(zd / link["ohms"] - 1) > 0.15].sum())
        data["zmean"], data["zmin"], data["zmax"] = round(mean, 1), round(float(zd.min()), 1), round(float(zd.max()), 1)
        long = net.length() > (1000 / (need or 0.5)) / 6.5 * 0.1
        dev, tol = abs(mean / link["ohms"] - 1), link["tol"]
        if need and need >= 0.2 and long and tol:
            add("impedance", PASS if dev <= tol else FAIL if link["kind"] in BACKED and dev - 0.05 > tol and best < need and not link["eq"] else INCONCLUSIVE, value=mean, limit=link["ohms"], unit="ohm", u=0.05 * mean,
                note=f"Average over the route; it ranges from {zd.min():.0f} to {zd.max():.0f} ohm. Aim for {link['ohms']} ohm within {100 * tol:.0f}%." + (f" {off:.0f} mm is more than 15% off." if off > 0.5 else ""),
                fix="" if dev <= tol else ("Widen the tracks, or bring the pair closer together." if mean > link["ohms"] else "Narrow the tracks, or move the pair apart."))
    # no plane beneath
    gap = sum(x[4] for x in net.lines if x[8] != "via" and not x[6])
    where = max(((x[4], x[7][0]) for x in net.lines if x[8] != "via" and not x[6]), default=None, key=lambda x: x[0])
    if need and need >= 0.1 and gap > max(1.0, short):
        add("track without a plane beside it", INCONCLUSIVE, value=gap, unit="mm", xy=where[1], where=f"near ({where[1][0]:.2f}, {where[1][1]:.2f})",
            note="Return current has to detour there. That raises impedance, crosstalk and radiated noise.", fix="Fill the plane under this route, or move the route.")
    st = bare(net, ports)
    if st and st[0] > 0.3 and need:
        q = 1000 / (4 * st[0] * 6.6)                               # quarter wave, GHz
        at = net.at[st[1]][:2]
        v = PASS if q > 5 * need / 2 else INCONCLUSIVE if q > need / 2 or link["eq"] else FAIL      # at or below half the bit rate it removes the signal itself
        if v != PASS or st[0] > 2:
            add("stub", v, value=st[0], unit="mm", xy=at, where=f"ends at ({at[0]:.2f}, {at[1]:.2f})", note=f"This branch absorbs the signal around {q:.1f} GHz.", fix="" if v == PASS else "Route through the part instead of branching to it, or shorten the branch.")
    if len(r["halves"]) == 2:
        sk = abs(r["delay"][0] - r["delay"][1])
        data["skew"] = round(sk, 1)
        if need:
            lim = link["skew"]
            if lim:
                add("mismatch within the pair", PASS if sk <= lim else INCONCLUSIVE, value=sk, limit=lim, unit="ps", note=f"About {sk / 6.5:.2g} mm of track. One bit lasts {1000 / need:.0f} ps; the limit is what layout guides for this link allow.", fix="" if sk <= lim else "Lengthen the faster half close to where the mismatch starts.")
    # layer changes without a ground via
    gv = [v.at for v in f.b.vias if v.net in f.ground] + [p.at for p in f.b.pads if p.net in f.ground and len(p.layers) > 1]
    far = [(min((math.dist(v.at, g) for g in gv), default=99), v.at) for v in f.b.vias if v.net in net.nets]
    if far and need and need >= 0.4 and len(f.b.copper) > 2:
        d, at = max(far)
        if d > VIA_NEAR:
            add("layer change without a ground via", INCONCLUSIVE, value=d, limit=VIA_NEAR, unit="mm", xy=at, where=f"via at ({at[0]:.2f}, {at[1]:.2f})", note="The return current cannot follow the signal here.", fix="Place a ground via next to this one.")
    x = crosstalk(f, cu, set(net.nets) | set(net.mate) | set(link["nets"]))
    if x and need:
        reach = max(1.0, 1000 / need * 0.35 / 2 / 6.5)              # mm of parallel run at which coupling stops growing
        n, c = max(x.items(), key=lambda t: t[1][0])
        k = min(1, c[1] / reach) * c[0] / max(c[1], 1e-9)
        data["crosstalk"] = round(100 * k, 1)
        if k > 0.05:
            add("crosstalk", INCONCLUSIVE, value=100 * k, limit=5, unit="% of the neighbour's swing", where=f"beside {n} for {c[1]:.0f} mm, {c[2]:.2f} mm apart", note="Estimate from spacing and height over the plane. 5% is a common design goal.", fix="Move them apart: at least 0.76 mm between fast pairs, or twice the track width between single tracks, or bring the plane closer.")
    pick = slice(None, None, 4)
    data["f"] = np.round(r["f"][pick] / 1e9, 3).tolist()
    data["s21"], data["s11"] = np.round(db(s21[pick]), 2).tolist(), np.round(db(s11[pick]), 2).tolist()
    data["profile"] = [[round(float(a), 1), round(float(l), 2)] for a, l in zip(zd, w)][:400]
    data["path"] = [[round(x[7][0][0], 2), round(x[7][0][1], 2), round(x[7][1][0], 2), round(x[7][1][1], 2), f.b.copper.index(x[8])] for h in r["halves"] for x in h[0].lines if x[7]]
    return out, {**data, "checks": out}


def groups(f, links):
    """Lanes that must arrive together, by name without the lane number."""
    g = {}
    for l in links:
        if l.get("delay") is not None:
            g.setdefault((l["kind"], re.sub(r"\d+", "#", l["nets"][0])), []).append(l)
    return {k: v for k, v in g.items() if len(v) > 1}


def review(f, most=40, half=None):
    """(checks, links with plot data, how many were left out). half: 0 or 1 to share the links between two processes."""
    try:
        cu = Copper(f.b)
        if not cu.stack.rows:
            raise Refused("The board has no stackup, so impedance and speed cannot be worked out. Set it in KiCad under Board Setup, Physical Stackup.")
    except Refused as e:
        return [Check("highspeed", "High-speed analysis", INCONCLUSIVE, note=str(e))], [], 0
    links = find(f)
    out, data = [], []
    for l in links[:most] if half is None else links[:most][half::2]:
        c, d = analyse(f, cu, l)
        out += c
        data.append(d)
    if not links:
        out.append(Check("highspeed", "No high-speed links found", NOT_CHECKED, note="No differential pairs, fast clocks or memory buses were recognised by name."))
    return out, data, max(0, len(links) - most)
