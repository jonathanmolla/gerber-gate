"""Manufacturers' limits in mm: built-in ones from their public pages, and the user's own."""
import json
import math
import os
import re
from pathlib import Path

FIELDS = {"track": "Narrowest track", "space": "Copper to copper", "edge": "Copper to board edge", "ring": "Ring around plated holes", "via_ring": "Ring around vias", "via": "Smallest via pad",
          "hole": "Smallest hole", "hole_max": "Largest hole", "npth": "Smallest unplated hole", "hole_hole": "Hole to hole", "pad_hole_hole": "Pad hole to pad hole", "hole_copper": "Hole to copper",
          "hole_track": "Plated hole to track", "text": "Legend text height", "legend": "Legend line width", "size": "Smallest board side", "layers": "Most layers"}
READ = "read 2026-12-22"


def _jlc(layers, heavy):
    t, s, r = {(2, False): (0.10, 0.10, 0.18), (4, False): (0.09, 0.09, 0.15), (2, True): (0.16, 0.16, 0.254), (4, True): (0.15, 0.15, 0.254)}[(2 if layers <= 2 else 4, heavy)]
    return {"track": t, "space": s, "ring": r, "edge": 0.2, "via": 0.25, "via_ring": 0.05, "hole": 0.15, "hole_max": 6.3, "npth": 0.5, "hole_hole": 0.2, "pad_hole_hole": 0.45, "hole_copper": 0.2, "hole_track": 0.28,
            "text": 1.0, "legend": 0.15, "size": 3.0, "layers": 32, "thick": [0.4, 0.6, 0.8, 1.0, 1.2, 1.6, 2.0], "inner_um": 15.2}


def _pcbway(layers, heavy):
    return {"track": 0.10, "space": 0.10, "ring": 0.15, "hole": 0.15, "hole_max": 6.0, "text": 0.8, "legend": 0.15, "size": 3.0, "layers": 14, "thick": [0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.6, 2.0, 2.4, 2.6, 2.8, 3.0, 3.2]}


def _oshpark(layers, heavy):
    k = 2 if layers <= 2 else 4 if layers <= 4 else 6
    t, r, h, v = {2: (0.1524, 0.127, 0.254, 0.508), 4: (0.127, 0.1016, 0.254, 0.4572), 6: (0.127, 0.1016, 0.2032, 0.4064)}[k]
    return {"track": t, "space": t, "ring": r, "via_ring": r, "hole": h, "via": v, "edge": 0.381, "legend": 0.127, "hole_hole": 0.127, "hole_copper": 0.254 if k == 4 else 0.127, "size": 6.35, "layers": 6, "thick": [0.8, 1.6]}


def _eurocircuits(layers, heavy):
    t = 0.200 if heavy else 0.150
    return {"track": t, "space": t, "ring": 0.125, "via_ring": 0.125, "hole": 0.25, "npth": 0.35, "hole_hole": 0.25, "hole_copper": 0.200, "legend": 0.10, "thick": []}


BUILT_IN = {"JLCPCB": (_jlc, "jlcpcb.com/capabilities/pcb-capabilities"), "PCBWay": (_pcbway, "pcbway.com/capabilities.html"), "OSH Park": (_oshpark, "docs.oshpark.com"),
            "Eurocircuits": (_eurocircuits, "Eurocircuits classification, pattern class 6, drill class C")}


def store():
    return Path(os.environ.get("PCBVERIFY_HOME") or Path.home() / ".pcbverify") / "makers.json"


def custom():
    try:
        d = json.loads(store().read_text(encoding="utf-8"))
        return {k: clean(k, v) for k, v in d.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def clean(name, values):
    """A user's limits, checked. The name ends up in KiCad's rules file, so it may hold plain characters only."""
    if not re.fullmatch(r"[\w .&+-]{1,40}", str(name)) or name in BUILT_IN:
        raise ValueError("Give your manufacturer a name of its own, with letters, numbers and spaces.")
    out = {}
    for k in FIELDS:
        v = values.get(k)
        if v in (None, ""):
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{FIELDS[k]} must be a number.") from None
        if not math.isfinite(v) or not 0 <= v <= 1000:
            raise ValueError(f"{FIELDS[k]} must be between 0 and 1000.")
        out[k] = v
    out["thick"] = [float(x) for x in values.get("thick") or [] if 0 < float(x) < 20]
    return out


def save(name, values):
    d = {**custom(), name: clean(name, values)}
    store().parent.mkdir(parents=True, exist_ok=True)
    store().write_text(json.dumps(d, indent=1), encoding="utf-8")


def remove(name):
    d = custom()
    d.pop(name, None)
    store().write_text(json.dumps(d, indent=1), encoding="utf-8")


def limits(name="JLCPCB", layers=2, heavy=False):
    """(limits, where they come from). A limit that the maker does not state is absent, and is reported as not checked."""
    if name in BUILT_IN:
        f, src = BUILT_IN[name]
        return f(layers, heavy), f"{src}, {READ}"
    mine = custom()
    if name not in mine:
        raise ValueError(f"No manufacturer called {name} is saved.")
    return mine[name], "your own limits"


def rules(name, l, legend=("F.Silkscreen", "B.Silkscreen")):
    """The limits as KiCad design rules."""
    pth, npth = "A.Pad_Type == 'Through-hole'", "A.Pad_Type == 'NPTH, mechanical'"
    top = f" (max {l['hole_max']:g}mm)" if l.get("hole_max") else ""
    rows = [("track width", "track", None, "track_width"), ("copper spacing", "space", None, "clearance"), ("copper to board edge", "edge", None, "edge_clearance"),
            ("via diameter", "via", "A.Type == 'Via'", "via_diameter"), ("hole size", "hole", None, "hole_size"), ("unplated hole size", "npth", npth, "hole_size"),
            ("ring around plated holes", "ring", pth, "annular_width"), ("via ring", "via_ring", "A.Type == 'Via'", "annular_width"), ("hole to hole", "hole_hole", None, "hole_to_hole"),
            ("pad hole to pad hole", "pad_hole_hole", "A.Type == 'Pad' && B.Type == 'Pad'", "hole_to_hole"), ("hole to copper", "hole_copper", None, "hole_clearance"),
            ("plated hole to track", "hole_track", f"{pth} && B.Type == 'Track'", "hole_clearance"), ("legend text height", "text", None, "text_height"), ("legend line width", "legend", None, "text_thickness")]
    out = ["(version 1)"]
    for title, key, cond, kind in rows:
        if l.get(key) is None:
            continue
        for layer in ([f'(layer "{n}")' for n in legend] if title.startswith("legend") else [""]):
            out.append(f'(rule "{name} {title}" {layer} ' + (f'(condition "{cond}") ' if cond else "") + f"(constraint {kind} (min {l[key]:g}mm){top if kind == 'hole_size' else ''}))")
    return "\n".join(out) + "\n"
