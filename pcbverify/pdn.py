"""Power delivery: rail impedance against its target, decoupling at every supply pin, regulator loops and how much current each rail can carry."""
import math
import re

import numpy as np

from . import parts
from .auto import KNOWN, TYPICAL, UNKNOWN
from .checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check
from .network import value

MU0 = 4e-7 * math.pi
ESL = {"1206": 1.0e-9, "1210": 1.0e-9}      # 0.5 nH for 0805 and smaller, which is on the safe side for the smallest
RIPPLE = 0.05             # allowed change of the rail voltage: a design choice
STEP = 0.5                # share of the peak current that switches at once: a design choice
DROP, RISE = 0.03, 20.0    # voltage drop and copper heating aimed for: design choices
TOP = 50e6                # the model stops here: above it the chip's package and die decide, and they are not known


def caps(f, net):
    """Fitted capacitors between a rail and ground: [(ref, farads, rail pad, ground pad)]."""
    out = []
    for p in f.by_net.get(net, []):
        if re.match(r"^C\d", p.ref) and f.fitted(p.ref):
            o = next((q for q in f.b.pads if q.ref == p.ref and q.net in f.ground), None)
            k, v = value(f.b.parts.get(p.ref, ""))
            if o and v and k in ("C", None) and v < 0.1:
                out.append((p.ref, v, p, o))
    return out


def kind(f, ref):
    """"bulk" for an electrolytic, polymer or tantalum capacitor and "ceramic" for a ceramic one, by footprint and value, or None if they do not say."""
    text = f'{f.b.info[ref]["lib"]} {f.b.parts.get(ref, "")}'
    if re.search(r"cp_|capae|c_?radial|elec|elko|elco|tant|polar|polymer|alum|eia-?\d{4}", text, re.I):
        return "bulk"
    return "ceramic" if re.search(r"(?<!\d)(0201|0402|0603|0805|1206|1210|1812|2220|1005|1608|2012|3216|3225)(?!\d)|mlcc|ceram|capc\d|c_disc|x[5-8][rst](?![a-z])|c0g|np0", text, re.I) else None


def bulk(f, ref, v):
    """Whether a capacitor of v farads counts as a large, slow one: by its kind, or by its size if that is unknown."""
    return kind(f, ref) == "bulk" or not kind(f, ref) and v > 1e-4


def _height(f, net):
    """Distance from the outer copper to the nearest ground plane, mm."""
    b = f.b
    area = {}
    for q in b.fills:
        if q.net in f.ground:
            area[q.layer] = area.get(q.layer, 0) + 1
    z = [abs(b.z[l] - b.z[b.copper[0]]) for l in b.copper[1:] if l in area]
    return max(0.05, min(z, default=1.5))


def loop(d, h, w=0.5):
    """Inductance of a supply path of d mm over a plane h mm below, H."""
    return MU0 * d * 1e-3 * h / (w + 2 * h) * 1.2 if d > 0 else 0.0


def here(r):
    """What is drawn from this net itself; what goes on through a coil or transistor has its own capacitors there. A."""
    return sum(parts.used(l) for l in r["loads"].values())


def rail(f, net, r, chips):
    """Impedance of one rail over frequency, seen from its chips: capacitors, their mounting and the path to the nearest supply pin."""
    c = caps(f, net)
    if not c or not r["volts"]:
        return None
    h = _height(f, net)
    fr = np.logspace(4, 8.5, 240)
    w = 2j * math.pi * fr
    y = 1 / (0.01 + w * 30e-9)                                 # regulator or cable: 10 mOhm, slow above some 50 kHz
    pins = [p.at for p in f.by_net[net] if p.ref in chips]
    for ref, v, p, _ in c:
        lib = f.b.info[ref]["lib"]
        left = 0.55 if v >= 1e-6 else 0.9 if v >= 1e-7 else 1.0      # class 2 ceramics lose capacitance under voltage and with age
        big = bulk(f, ref, v)
        esr = 0.1 if big else 0.004 + 2e-9 / math.sqrt(v * 1e-6) * 0.5
        l = (2e-9 if big else next((ESL[k] for k in ESL if k in lib), 0.5e-9)) + 2 * MU0 * h * 1e-3 / (2 * math.pi) * math.log(8 * max(h, 0.1) / 0.3 + 1.5) + 0.2e-9
        l += loop(min((math.dist(p.at, q) for q in pins), default=0), h)
        y = y + 1 / (esr + w * l + 1 / (w * v * left))
    z = np.abs(1 / y)
    target = r["volts"] * RIPPLE / (STEP * max(here(r), 0.02))
    over = (z > target) & (fr < TOP) & (fr > 1e5)
    return {"net": net, "f": np.round(fr, 0).tolist(), "z": [float(f"{v:.4g}") for v in z], "target": float(f"{target:.4g}"), "caps": len(c), "total": sum(v for _, v, *_ in c),
            "worst": float((z / target)[(fr < TOP) & (fr > 1e5)].max()), "at": float(fr[(z / target * ((fr < TOP) & (fr > 1e5))).argmax()]), "over": bool(over.any())}


def review(f):
    """(checks, rails with plot data)."""
    b, out, plots = f.b, [], []
    for net, r in sorted(f.rails.items(), key=lambda x: -x[1]["amps"]):
        name = net.rsplit("/", 1)[-1]
        chips = {k: l for k, l in r["loads"].items() if k not in f.regs and k[:1] not in "JPX" and parts.used(l)}
        if not chips:
            continue
        d = rail(f, net, r, chips)
        firm = all(l["grade"] in (KNOWN, TYPICAL) for l in chips.values())
        blind = [k for k, l in chips.items() if l["grade"] == UNKNOWN]
        if d:
            plots.append(d)
            out.append(Check("pdn", f"{name}: impedance against its target", INCONCLUSIVE if d["over"] and not blind else PASS if firm and not d["over"] else NOT_CHECKED, value=1000 * d["target"] * d["worst"], limit=1000 * d["target"], unit="mohm",
                             note=f"{d['caps']} capacitors, {d['total'] * 1e6:.3g} uF. Highest compared with the target at {d['at'] / 1e6:.3g} MHz. The target keeps {r['volts']:g} V within {100 * RIPPLE:g}% when {1000 * STEP * here(r):.0f} mA switches, which is a common design goal and not a limit of your parts" + ("." if firm else f"; the current of {', '.join(blind[:6])} is not known, so this is not a result yet." if blind else "; the current is an estimate."),
                             fix="" if not d["over"] or blind else "Add larger capacitors (10 uF or more)." if d["at"] < 1e6 else "Add more small capacitors close to the chips, each with its own ground via."))
        cs = caps(f, net)
        far = []
        for ref in chips:
            pins = [p for p in f.by_net[net] if p.ref == ref]
            if not cs:
                own = parts.library(f.name[ref])[1] or {}
                module = f.radios.get(ref, {}).get("module")
                names = [x for n, x in f.pins(ref).values() if n == net]
                backup = bool(names) and all(re.fullmatch(r"v_?bat", x, re.I) for x in names)      # makers only recommend a capacitor at the backup battery pin
                out.append(Check("pdn", f"{ref}: no decoupling on {name}", FAIL if own.get("decouple") and not backup and not f.plug_in(ref) and not module else INCONCLUSIVE, xy=pins[0].at, note="No fitted capacitor connects this supply to ground." + (" Its maker asks for 100 nF at each supply pin." if own.get("decouple") and not backup and not module else " Its datasheet says which capacitors it needs."),
                                 fix="Add the capacitors its datasheet asks for, as close to the supply pins as possible."))
                continue
            for p in pins:
                c = min(cs, key=lambda c: math.dist(c[2].at, p.at))
                far.append((math.dist(c[2].at, p.at), p, c[0]))
        if far:
            gap, p, c = max(far, key=lambda x: x[0])
            path, own = loop(gap, _height(f, net)) * 1e9, 1.3
            near = path <= own or (d and not d["over"])        # the path matters when it adds more than the capacitor has by itself, and the supply is not quiet enough without it
            out.append(Check("pdn", f"{name}: farthest supply pin from a capacitor", NOT_CHECKED if blind or not firm and near else PASS if near else INCONCLUSIVE, value=gap, unit="mm", xy=p.at, where=f"{p.name} to {c}",
                             note=f"The path adds about {path:.1f} nH to roughly {own:.1f} nH in the capacitor and its vias. No standard sets a distance; chip makers ask for as close as possible, because every nanohenry slows the capacitor down.",
                             fix="" if near else f"Move {c} closer to {p.name}, or add a capacitor there."))
    # input loop of each switching regulator
    for ref, x in f.regs.items():
        if x["kind"] != "switching" or not x["in_pad"]:
            continue
        vin = next(p for p in b.pads if p.name == x["in_pad"])
        g = [p for p in b.pads if p.ref == ref and p.net in f.ground]
        cs = caps(f, x["in"])
        if not cs or not g:
            out.append(Check("pdn", f"{ref}: input capacitor", INCONCLUSIVE if cs or not f.name[ref] else FAIL, xy=vin.at, note="No capacitor was found between its input and ground. A switching regulator cannot work without one." if not cs else "Its ground pin was not recognised.", fix="" if cs else "Place a ceramic capacitor directly across the input and ground pins."))
            continue
        near = lambda c: math.dist(c[2].at, vin.at) + min(math.dist(c[3].at, q.at) for q in g)
        c = min(cs, key=near)
        d = near(c)
        out.append(Check("pdn", f"{ref}: input current loop", NOT_CHECKED, value=d, unit="mm", xy=c[2].at, where=f"{c[0]} to {ref}", note=f"Pad-to-pad length of the path that switches the full current at every cycle, about {loop(d, _height(f, x['in'])) * 1e9:.1f} nH. Makers ask for this capacitor to sit as close as possible and give no figure, so compare it with the layout in the datasheet."))
    if not out:
        out.append(Check("pdn", "Power delivery", NOT_CHECKED, note="No supply with a chip on it was recognised."))
    return out, plots


def capacity(f, checks, res):
    """How much current every solved rail can carry, from the solved drop and heating, which grow with current."""
    out, rows = [], []
    for net, r in f.rails.items():
        drop = [c for c in checks if c.suite == "power" and c.name.startswith(net + " drop at") and c.value]
        hot = [c.value for c in checks if c.suite == "current" and c.name.startswith(net + " ") and c.unit == "°C" and c.value]
        solved = r.get("solved")
        if not drop or not solved:
            continue
        by_drop = min(solved * c.limit / c.value for c in drop)
        by_heat = solved * (RISE / max(hot)) ** 0.44 if hot and max(hot) > 0 else math.inf
        can = min(by_drop, by_heat)
        rows.append({"net": net, "volts": r["volts"], "need": solved, "can": can, "why": "voltage drop" if by_drop < by_heat else "copper heating", "source": r["source"], "from": r["why"], "loads": [{"ref": k, "ma": round(1000 * l["amps"], 1), "why": l["why"], "grade": l["grade"]} for k, l in sorted(r["loads"].items(), key=lambda x: -x[1]["amps"])]})
        out.append(Check("power", f"{net.rsplit('/', 1)[-1]}: current it can carry", (PASS if can >= solved and not any("temperature could not be worked out" in c.note for c in drop) else INCONCLUSIVE) if all(l["grade"] in (KNOWN, TYPICAL) for l in r["loads"].values()) else NOT_CHECKED, value=can, unit="A", note=f"Before a {100 * DROP:g}% voltage drop or {RISE:g} °C of copper heating, both common design goals. Limited by {rows[-1]['why']}. " + (f"Its parts draw up to {solved:.3g} A." if all(l["grade"] in (KNOWN, TYPICAL) for l in r["loads"].values()) else "Compare it with the real current; that of some parts is not confirmed.")))
    return out, rows
