"""Supply chips that are wired in a way that cannot work.

PW-003  power input on ground     PW-004  switching output without its coil     PW-005  coil on the wrong side for this kind of converter
PW-006  charger or regulator that its enable pin keeps off
"""

from __future__ import annotations

import re

from detector_helpers import is_fitted
from finding_schema import make_finding, make_provenance
from kicad_core.classify import is_active_low_enable

_INPUT = re.compile(r"P?V?IN\d?|VI|VCC|VDD|VBUS|AVIN")
_OUTPUT = re.compile(r"V?OUT\d?|VO|VBAT|VSYS|SYS|SW\d?|LX\d?|PH")
_SWITCHING = re.compile(r"(?:SW|LX|PH|PHASE)\d?(?:_?[AB])?")
_STEP_UP = re.compile(r"\bboost\b|step-?\s?up", re.I)
_STEP_DOWN = re.compile(r"\bbuck\b|step-?\s?down", re.I)
_THROUGH = ("ferrite_bead", "fuse", "jumper", "net_tie", "switch")


def _clean(name):
    return re.sub(r"[{}~\s]", "", name or "").upper().partition("@")[0]


def _finding(ctx, rule, comp, severity, sure, summary, why, fix, impact, nets, others=()):
    return make_finding(
        detector="check_supply_wiring", rule_id=rule, category="wiring", summary=("" if sure else "Possible: ") + summary, description=why, severity=severity,
        confidence="deterministic" if sure else "heuristic", evidence_source="topology", components=[comp["reference"], *others], nets=[n for n in dict.fromkeys(nets) if n],
        recommendation=fix, report_section="Supply wiring", impact=impact, provenance=make_provenance("supply_wiring", "deterministic" if sure else "heuristic", [comp["reference"]]),
        schema_era="v1.4", source=ctx.source)


def check_supply_wiring(ctx, w):
    from gate_checks import _label, _name
    out, seen = [], set()
    for comp in ctx.components:
        ref = comp["reference"]
        if comp["type"] != "ic" or ref in seen or not is_fitted(comp):
            continue
        seen.add(ref)
        pins = {num: (_clean(name), net) for num, (name, net) in w.pins(ref).items()}
        for check in (_input_on_ground, _no_coil, _wrong_side, _kept_off):
            found = check(ctx, w, comp, pins, _label(comp), _name)
            if found:
                out.append(found)
    return out


def _input_on_ground(ctx, w, comp, pins, label, net_name):
    kinds = {num: kind for _, num, kind in _own(ctx, comp, pins)}
    inputs = [(num, net) for num, (name, net) in pins.items() if _INPUT.fullmatch(name) and net]
    if not inputs or not any(_OUTPUT.fullmatch(name) for name, _ in pins.values()) or any(w.level(net) != "ground" for _, net in inputs):
        return None
    if not any(kinds.get(num) == "power_in" for num, _ in inputs):
        return None                                                     # IN of a gate or an amplifier may be on ground
    if any(w.level(net) == "negative" for _, net in pins.values()):
        return None
    num = inputs[0][0]
    return _finding(ctx, "PW-003", comp, "error", True, f"The power input of {label} is on ground (pin {num}, {pins[num][0]})",
                    f"Pin {num} ({pins[num][0]}) is where the supply enters, and it is on {net_name(inputs[0][1])}.", f"Connect it to the supply that {comp['reference']} should use.",
                    "The chip has no supply, and its output is dead", [inputs[0][1]])


def _own(ctx, comp, pins):
    for num, (_, net) in pins.items():
        for p in (ctx.nets.get(net) or {}).get("pins", []):
            if p["component"] == comp["reference"] and str(p["pin_number"]) == str(num):
                yield net, num, p.get("pin_type") or ""


def _coil(w, net, ref, depth=1):
    """(coil, its other net) on this net, or behind a bead, jumper or small resistor."""
    for c, _, _ in w.on(net, ref):
        if c["type"] == "inductor":
            return c, w.far(c["reference"], net)
        if c["type"] == "transformer":
            return c, None
    if depth:
        for c, _, _ in w.on(net, ref):
            if c["type"] in _THROUGH and (far := w.far(c["reference"], net)) and (hit := _coil(w, far, c["reference"], 0)):
                return hit
    return None


def _is_converter(comp, names):
    return bool({"FB", "VFB", "VOUT", "OUT", "BST", "BOOT", "BS", "CB"} & names) and any(_INPUT.fullmatch(n) or n in ("BAT", "VBAT") for n in names)


def _no_coil(ctx, w, comp, pins, label, net_name):
    names = {name for name, _ in pins.values()}
    if not _is_converter(comp, names):
        return None
    text = " ".join(str(comp.get(k) or "") for k in ("description", "keywords", "value"))
    nodes = {net: name for name, net in pins.values() if net and _SWITCHING.fullmatch(name)}
    if not nodes and _STEP_DOWN.search(text) and "FB" in names and not re.search(r"module|integrated inductor|µModule", text, re.I):
        nodes = {net: name for name, net in pins.values() if net and name in ("OUT", "OUTPUT")}             # LM2576: OUT is the switching pin
    for net, name in nodes.items():
        if w.level(net) == "ground" or _coil(w, net, comp["reference"]):
            continue
        around = [c for c, _, _ in w.on(net, comp["reference"])]
        if any(c["type"] in ("transistor", "other", "connector", "ic", "transformer", "switch") for c in around):
            continue                                                    # a load switch, a push button at a soft power switch, or a part that may hold the coil
        others = [n for n in nodes if n != net and _coil(w, n, comp["reference"])]
        if others:
            continue                                                    # a second channel that is not used
        loop = [n for n, x in pins.values() if x == net and n in ("FB", "VFB")]
        return _finding(ctx, "PW-004", comp, "error", True, f"{label} has no coil at its switching pin {name}",
                        f"{comp['reference']} is a switching converter: {name} must go through a coil. " + (f"Here it goes straight to {loop[0]}." if loop else f"Here {'only ' + ', '.join(c['reference'] for c in around[:4]) if around else 'nothing'} is connected to it."),
                        f"Wire {name} as in the typical application of the datasheet, with the coil and, if the chip needs one, the diode.", "The supply does not work", [net])
    return None


def _wrong_side(ctx, w, comp, pins, label, net_name):
    text = " ".join(str(comp.get(k) or "") for k in ("description", "keywords"))
    up, down = bool(_STEP_UP.search(text)), bool(_STEP_DOWN.search(text))
    names = {name for name, _ in pins.values()}
    if up == down or not _is_converter(comp, names):
        return None
    inputs = {net for name, net in pins.values() if _INPUT.fullmatch(name) and net and w.level(net) != "ground"}
    for name, net in pins.values():
        if not net or not _SWITCHING.fullmatch(name) or not (hit := _coil(w, net, comp["reference"])) or not hit[1] or hit[1] == net:
            continue
        coil, far = hit
        reach = {far} | {w.far(c["reference"], far) for c, _, _ in w.on(far, coil["reference"]) if c["type"] in _THROUGH or c["type"] == "resistor" and (ctx.parsed_values.get(c["reference"]) or 1e9) < 1}
        if up and inputs and not inputs & reach and not any(p in ("IN", "VBAT", "BAT") for p, n in pins.values() if n in reach) and any(p in ("FB", "VFB", "VOUT", "OUT") for p, n in pins.values() if n == far or _divider(ctx, w, far, n)):
            return _finding(ctx, "PW-005", comp, "error", True, f"The coil {coil['reference']} of {label} is on its output, as in a step-down converter, but this chip steps up",
                            f"In a step-up converter the coil sits between the input and {name}, and a diode or the chip itself passes the current on to the output. {coil['reference']} goes from {name} to {net_name(far)}.",
                            "Wire the coil and the diode as in the typical application of the datasheet.", "The supply does not work and may destroy the chip", [net, far], [coil["reference"]])
        if down and inputs & {far}:
            return _finding(ctx, "PW-005", comp, "error", True, f"The coil {coil['reference']} of {label} is on its input, as in a step-up converter, but this chip steps down",
                            f"In a step-down converter the coil sits between {name} and the output. {coil['reference']} goes from {name} to {net_name(far)}, the input.",
                            "Wire the coil as in the typical application of the datasheet.", "The supply does not work and may destroy the chip", [net, far], [coil["reference"]])
    return None


def _divider(ctx, w, a, b):
    return any(c["type"] == "resistor" and w.far(c["reference"], a) == b for c, _, _ in w.on(a))


def _kept_off(ctx, w, comp, pins, label, net_name):
    raw = w.pins(comp["reference"])
    names = {name for name, _ in pins.values()}
    if not (any(_INPUT.fullmatch(n) for n in names) and any(_OUTPUT.fullmatch(n) or n in ("BAT",) for n in names)) or sum(bool(re.fullmatch(r"(?:EN|CE|ENABLE)\w?", n)) for n in names) > 3:
        return None
    for num, (name, net) in pins.items():
        shown = re.sub(r"[{}\s]", "", raw[num][0] or "").upper()
        if not net or name not in ("CE", "EN", "ENABLE", "CEN"):
            continue
        low = is_active_low_enable(shown, str(comp.get("value") or "").upper())
        high = w.level(net) == "positive" or any(n == net and (_INPUT.fullmatch(x) or _OUTPUT.fullmatch(x)) for x, n in pins.values())
        if low and high and name == "CE" and names & {"BAT", "VBAT"}:               # an LM66100 compares its CE with the output instead
            return _finding(ctx, "PW-006", comp, "error", False, f"{label} never charges: its charge enable pin {num} ({name}) works when it is low, and it is on {net_name(net)}",
                            f"The datasheet calls this pin active low. {net_name(net)} is a supply, so the pin is high all the time.", f"Connect pin {num} to ground, or to a pin of the processor that pulls it low.",
                            "The battery is never charged", [net])
    return None
