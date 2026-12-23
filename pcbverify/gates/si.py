"""Checks impedance, pair skew, return paths and voltage drop on a KiCad board against locked budgets.

  si board.kicad_pcb --budget budget.toml

budget.toml (every section may repeat; anything missing is not checked):
  [[impedance]]
  nets = ["USB_D+", "USB_D-"]     # one net, or two for a differential pair
  ohms = 90
  tol_pct = 10
  [[skew]]
  nets = ["USB_D+", "USB_D-"]
  max_ps = 25
  [[return_path]]
  nets = ["USB_D+", "USB_D-"]
  reference = "GND"
  max_gap_mm = 0.5                # longest run with no plane under it
  max_stitch_mm = 3               # distance from a layer change to a reference via
  [[drop]]
  setup = "board.pcbverify.toml"  # voltage drop, current and temperature limits for pcbverify
"""
import argparse
import math
from pathlib import Path

import numpy as np

from ..checks import load_setup, verify_physics
from ..kicad import read_board
from ..sexpr import parse
from .common import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check, Refused, finish, judge, lock_limits, main
from .field import line

NEED = {"impedance": {"nets", "ohms", "tol_pct"}, "skew": {"nets", "max_ps"}, "return_path": {"nets", "reference", "max_gap_mm"},
        "drop": {"setup"}}
MAY = {"return_path": {"max_stitch_mm"}}


def inside(pts, polys):
    """Which points lie in any polygon."""
    p = np.asarray(pts, float).reshape(-1, 2)
    hit = np.zeros(len(p), bool)
    for poly in polys:
        a = np.asarray(poly, float)
        near = np.flatnonzero(~hit & (p >= a.min(0)).all(1) & (p <= a.max(0)).all(1))
        b, odd = np.roll(a, 1, 0), np.zeros(len(near), bool)
        x, y = p[near].T
        for (x1, y1), (x2, y2) in zip(a, b):
            m = (y1 > y) != (y2 > y)
            odd[m] ^= x[m] < (x2 - x1) * (y[m] - y1) / (y2 - y1) + x1
        hit[near[odd]] = True
    return hit


class Stack:
    def __init__(self, b):
        self.b, self.rows = b, []
        s = parse(b.text).get("setup")
        s = s.get("stackup") if s is not None else None
        for l in (s.all("layer") if s is not None else []):
            self.rows.append((l[1], l.value("type", ""), float(l.value("thickness", 0)), float(l.value("epsilon_r", 0) or 0)))
        self.mask = next((r[2] for r in self.rows if r[0] == "F.Mask"), 0.0)

    def between(self, a, c):
        """Thickness and mean permittivity of everything between two copper layers."""
        n = [r[0] for r in self.rows]
        if a not in n or c not in n:
            raise Refused("the board has no stackup. Set it in KiCad: Board Setup > Physical Stackup")
        i, j = sorted((n.index(a), n.index(c)))
        mid = self.rows[i + 1:j]
        die = [(r[2], r[3]) for r in mid if r[1] in ("core", "prepreg")]
        if not die or any(not t or not e for t, e in die):
            raise Refused(f"the stackup between {a} and {c} lacks a thickness or permittivity")
        t = sum(d[0] for d in die)
        return sum(r[2] for r in mid), t / sum(d[0] / d[1] for d in die)

    def planes(self, layer, pts, net=None):
        """Nearest copper layers above and below that have a pour under most of the points."""
        cu, i, out = self.b.copper, self.b.copper.index(layer), []
        for order in (range(i - 1, -1, -1), range(i + 1, len(cu))):
            for k in order:
                polys = [f.pts for f in self.b.fills if f.layer == cu[k] and (net is None or f.net == net)]
                if polys and inside(pts, polys).mean() > 0.5:
                    out.append(cu[k])
                    break
            else:
                out.append(None)
        return out


def tracks(b, net):
    t = [t for t in b.tracks if t.net == net]
    if not t:
        raise Refused(f"net {net} has no tracks on this board")
    return t


def samples(ts, step=0.2):
    out = []
    for t in ts:
        n = max(1, math.ceil(math.dist(t.a, t.b) / step))
        out += [(t.a[0] + (k + .5) / n * (t.b[0] - t.a[0]), t.a[1] + (k + .5) / n * (t.b[1] - t.a[1])) for k in range(n)]
    return out


def distance(p, segs):
    """Distance from each point to the nearest of many segments."""
    p, s = np.asarray(p, float), np.asarray(segs, float)
    a, d = s[:, 0], s[:, 1] - s[:, 0]
    l2 = np.maximum((d ** 2).sum(1), 1e-18)
    best = np.full(len(p), np.inf)
    for k in range(0, len(s), 4000):
        q = p[:, None] - a[None, k:k + 4000]
        t = np.clip((q * d[k:k + 4000]).sum(2) / l2[k:k + 4000], 0, 1)
        best = np.minimum(best, np.sqrt(((q - t[..., None] * d[k:k + 4000]) ** 2).sum(2)).min(1))
    return best


def sections(b, stack, nets):
    """Each distinct cross-section of a net or pair: (layer, width, length, ohms, u, ps/mm, text)."""
    out = {}
    pair = tracks(b, nets[1]) if len(nets) == 2 else []
    for t in tracks(b, nets[0]):
        out.setdefault((t.layer, t.width), []).append(t)
    rows = []
    for (layer, w), ts in out.items():
        pts = samples(ts)
        length = sum(math.dist(t.a, t.b) for t in ts)
        up, down = stack.planes(layer, pts)
        if not up and not down:
            rows.append((layer, w, length, None, None, None, "no plane above or below it"))
            continue
        gap = None
        if pair:
            mate = [(o.a, o.b) for o in pair if o.layer == layer]
            d = distance(pts, mate) if mate else np.array([np.inf])
            mw = next((o.width for o in pair if o.layer == layer), w)
            gap = float(np.median(d)) - (w + mw) / 2
            if gap > 5 * w or gap <= 0:
                rows.append((layer, w, length, None, None, None, "the two halves do not run side by side"))
                continue
        ref = down or up
        h, er = stack.between(layer, ref)
        edge = [(p, q) for f in b.fills if f.layer == layer and f.net not in nets for p, q in zip(f.pts, f.pts[1:] + f.pts[:1])]
        side = float(np.median(distance(pts, edge))) - w / 2 if edge else np.inf
        cop = round(side, 3) if 0 < side < 3 * h else None
        kw = {"gap": round(gap, 4) if gap else None, "coplanar": cop}
        if up and down:
            kw["h2"], kw["er2"] = stack.between(layer, up)
        elif layer in (b.copper[0], b.copper[-1]):
            kw["mask"] = stack.mask
        z, u, d = line(w, b.thickness[layer], h, er, **kw)
        text = f"{w:g} mm wide, {h:.3g} mm from {ref}, Er {er:.3g}" + (f", pair gap {gap:.3g} mm" if gap else "") + (f", copper {cop:g} mm beside it" if cop else "")
        rows.append((layer, w, length, z, u, d, text))
    return rows


def impedance(b, stack, c, cache):
    out = []
    name = " / ".join(c["nets"])
    for layer, w, length, z, u, _, text in cache(c["nets"]):
        title = f"{name} impedance on {layer}, {length:.1f} mm"
        if z is None:
            out.append(Check("si", title, FAIL, note=f"Not controlled: {text}."))
            continue
        out.append(Check("si", title, judge(abs(z - c["ohms"]), u, c["ohms"] * c["tol_pct"] / 100), value=z, unit="ohm",
                         note=f"Target {c['ohms']:g} ± {c['tol_pct']:g}%, model error ± {u:.1f} ohm. {text}.",
                         fix="" if abs(z - c["ohms"]) + u <= c["ohms"] * c["tol_pct"] / 100 else
                         ("Widen the trace or move the plane closer." if z > c["ohms"] else "Narrow the trace or move the plane away.")))
    return out


def delay(b, stack, net, cache):
    """Delay in ps and its uncertainty. Without a plane it lies between that of air and of solid board."""
    total = loose = 0.0
    for layer, w, length, z, u, d, _ in cache([net]):
        slow, fast = math.sqrt(max([r[3] for r in stack.rows] + [4.5])) / 0.299792458, 1 / 0.299792458
        total += length * (d if d is not None else (slow + fast) / 2)
        loose += 0 if d is not None else length * (slow - fast) / 2
    for v in b.vias:
        if v.net == net:
            used = [t.layer for t in b.tracks if t.net == net and min(math.dist(t.a, v.at), math.dist(t.b, v.at)) < v.size / 2]
            zs = [b.z[l] for l in used]
            total += (max(zs) - min(zs)) * math.sqrt(4.5) / 0.299792458 if zs else 0
    return total, loose


def return_path(b, stack, c):
    out = []
    for net in c["nets"]:
        ts, worst, changes = tracks(b, net), (0.0, None), []
        for layer in dict.fromkeys(t.layer for t in ts):
            mine = [t for t in ts if t.layer == layer]
            i = b.copper.index(layer)
            near = [b.copper[k] for k in (i - 1, i + 1) if 0 <= k < len(b.copper)]
            polys = [f.pts for f in b.fills if f.layer in near and f.net == c["reference"]]
            todo = {k: (samples([t], 0.1), t) for k, t in enumerate(mine)}
            runs = []                                      # uncovered stretches, joined where track ends meet
            for pts, t in todo.values():
                ok = inside(pts, polys) if polys else np.zeros(len(pts), bool)
                step, run = math.dist(t.a, t.b) / len(pts), []
                for p, good in list(zip(pts, ok)) + [((0, 0), True)]:
                    if not good:
                        run.append(p)
                    elif run:
                        runs.append([len(run) * step, run[0], run[-1]])
                        run = []
            merged = True
            while merged:
                merged = False
                for x in range(len(runs)):
                    for y in range(x + 1, len(runs)):
                        if min(math.dist(p, q) for p in runs[x][1:] for q in runs[y][1:]) < 0.15:
                            ends = max(((math.dist(p, q), p, q) for p in runs[x][1:] for q in runs[y][1:]))
                            runs[x] = [runs[x][0] + runs[y][0], ends[1], ends[2]]
                            del runs[y]
                            merged = True
                            break
                    if merged:
                        break
            for r in runs:
                if r[0] > worst[0]:
                    worst = (r[0], f"{layer}, ({r[1][0]:.2f}, {r[1][1]:.2f}) to ({r[2][0]:.2f}, {r[2][1]:.2f})")
        out.append(Check("si", f"{net}: longest run without {c['reference']} next to it", judge(worst[0], 0.1, c["max_gap_mm"]),
                         value=worst[0], limit=c["max_gap_mm"], unit="mm", where=worst[1] or "",
                         fix="" if worst[0] + .1 <= c["max_gap_mm"] else "Close the gap in the plane, or route around it."))
        if "max_stitch_mm" in c:
            ref = [v.at for v in b.vias if v.net == c["reference"]] + [p.at for p in b.pads if p.net == c["reference"] and len(p.layers) > 1]
            far = [(min((math.dist(v.at, r) for r in ref), default=math.inf), v.at) for v in b.vias if v.net == net]
            if far:
                d, at = max(far)
                out.append(Check("si", f"{net}: layer change to nearest {c['reference']} via", judge(d, 0, c["max_stitch_mm"]) if d < math.inf else FAIL,
                                 value=d if d < math.inf else None, limit=c["max_stitch_mm"], unit="mm", where=f"via at ({at[0]:.2f}, {at[1]:.2f})",
                                 fix="" if d <= c["max_stitch_mm"] else f"Add a {c['reference']} via beside it."))
    return out


def review(pcb, budget, where=Path("."), accept=None):
    for c in budget.get("drop", []):
        if "setup" in c:
            lock_limits(Path(where, c["setup"]), accept)
    b = read_board(pcb)
    stack, out, seen = Stack(b), [], {}

    def cache(nets):
        k = tuple(nets)
        if k not in seen:
            seen[k] = sections(b, stack, nets)
        return seen[k]

    for kind, items in budget.items():
        if kind not in NEED or not isinstance(items, list):
            raise Refused(f"unknown section [{kind}]. Allowed: {', '.join(NEED)}")
        for c in items:
            if NEED[kind] - set(c) or set(c) - NEED[kind] - MAY.get(kind, set()):
                raise Refused(f"[[{kind}]] takes {', '.join(sorted(NEED[kind] | MAY.get(kind, set())))}")
            try:
                if kind == "impedance":
                    out += impedance(b, stack, c, cache)
                elif kind == "skew":
                    both = [delay(b, stack, n, cache) for n in c["nets"]]
                    d, loose = [x[0] for x in both], sum(sorted(x[1] for x in both)[-2:])
                    diff = max(d) - min(d)
                    slow = c["nets"][d.index(max(d))]
                    out.append(Check("si", f"Skew: {', '.join(c['nets'])}", judge(diff, 0.03 * diff + loose, c["max_ps"]), value=diff, limit=c["max_ps"],
                                     unit="ps", u=0.03 * diff + loose, note=f"{slow} is the slowest. Uncertainty ± {0.03 * diff + loose:.1f} ps.", fix="" if diff * 1.03 + loose <= c["max_ps"] else "Lengthen the faster nets near the mismatch."))
                elif kind == "return_path":
                    out += return_path(b, stack, c)
                else:
                    p = Path(where, c["setup"])
                    out += verify_physics(b, load_setup(p, b))[0]
            except Refused as e:
                out.append(Check("si", f"{kind}: {', '.join(c.get('nets', [c.get('setup', '')]))}", INCONCLUSIVE, note=str(e)))
    for kind in NEED:
        if kind not in budget:
            out.append(Check("si", f"{kind.replace('_', ' ').capitalize()}", NOT_CHECKED, note="No budget was given."))
    return out


def cli(argv=None):
    ap = argparse.ArgumentParser(prog="si", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("board", type=Path)
    ap.add_argument("--budget", type=Path, required=True)
    ap.add_argument("--accept-limits", metavar="REASON")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    budget, _ = lock_limits(a.budget, a.accept_limits)
    return finish(review(a.board, budget, a.budget.parent, a.accept_limits), a.board.name, a.json)


if __name__ == "__main__":
    raise SystemExit(main(cli))
