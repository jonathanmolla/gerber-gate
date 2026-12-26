"""Transistors with two pins exchanged.

PN-003  the symbol gives the pins an order that this package does not have
PO-007  a P-type transistor whose current enters at the wrong side

Where the pin orders come from: KiCad 10's own symbol library, counted on 2026-12-26. Of its symbols whose footprint is one of these
packages, 230 have the order below. The exceptions are junction FETs, one part with seven legs and one radio transistor (2SC1945); the
first two are left out here, and a part that KiCad knows by name is compared with its own symbol instead (PN-001). On the test boards
8 transistors on 4 boards broke the order: the makers of 3 of those boards later corrected 7 of them.
SuperSOT-3 is Fairchild's name for the same outline (onsemi FDN340P data sheet: 1 gate, 2 source, 3 drain). Rohm numbers its SC-59 parts differently, so that package is not judged.
"""

from __future__ import annotations

import re

from detector_helpers import is_fitted
from finding_schema import make_finding, make_provenance

_ORDERS = (
    (r"SOT-?23(?:-3)?(?![-\d])|TO-236|SUPERSOT-?3(?!\d)", {"1": "G", "2": "S", "3": "D"}, {"1": "B", "2": "E", "3": "C"}),
    (r"SOT-?323(?![-\d])|SC-?70(?![-\d])", {"1": "G", "2": "S", "3": "D"}, {"1": "B", "2": "E", "3": "C"}),
    (r"TO-?252|TO-?263(?!-[4-9])|TO-?220-3|TO-?247-3|D2?PAK(?![-\d])|SOT-?223", {"1": "G", "2": "D", "3": "S", "4": "D"}, {"1": "B", "2": "C", "3": "E", "4": "C"}),
    (r"POWERPAK_?SC-?70-6L?_SINGLE", {"1": "D", "2": "D", "3": "G", "4": "S", "5": "D", "6": "D"}, None),
)
ON_WITHOUT_GATE = r"JFET|DEPLETION|LND150|\bDN[23]\d{3}|BSS1(?:26|39|69)|BSP1(?:29|35|49)|CPC3[79]\d\d|2SK(?:30|117|170|208|209)(?!\d)|LSK\d{3}|MMBFJ?\d|\bJ[12]\d\d\b|BF24[45]|BF25\d|BF54[56]|BSR5[678]|2N54\d\d"      # junction FETs and depletion types conduct with the gate on the source
_OTHER_KIND = re.compile(ON_WITHOUT_GATE + r"|TRIAC|THYRISTOR|\bSCR\b|BT1[0-9]\d|\bIGBT", re.I)
_LETTER = {"GATE": "G", "DRAIN": "D", "SOURCE": "S", "BASE": "B", "COLLECTOR": "C", "EMITTER": "E"}
_FULL = {v: k.lower() for k, v in _LETTER.items()}


def _letter(name):
    name = (name or "").strip().upper()
    m = re.fullmatch(r"(GATE|DRAIN|SOURCE|BASE|COLLECTOR|EMITTER|[GDSBCE])\d*", name)
    return m and _LETTER.get(m[1], m[1])


def check_transistor_pins(ctx, w):
    from gate_checks import _channel, _label, _name, _terminals, _text
    out, seen = [], set()
    for comp in ctx.components:
        ref = comp["reference"]
        if comp["type"] != "transistor" or ref in seen or not is_fitted(comp):
            continue
        seen.add(ref)
        if _OTHER_KIND.search(_text(comp)):
            continue
        found = _package(ctx, w, comp, _label, _name) or _wrong_way(w, comp, _channel(comp), _terminals(w, comp), _label, _name)
        if found:
            rule, summary, why, fix, nets = found
            out.append(make_finding(
                detector="check_transistor_pins", rule_id=rule, category="wiring", summary=summary, description=why, severity="error", confidence="heuristic",
                evidence_source="topology", components=[ref], nets=list(dict.fromkeys(nets)), recommendation=fix, report_section="Transistor pins",
                impact="The transistor conducts all the time or never", provenance=make_provenance("transistor_pins", "heuristic", [ref]), schema_era="v1.4", source=ctx.source))
    return out


def _package(ctx, w, comp, label, net_name):
    package = (comp.get("footprint") or "").rpartition(":")[2].upper()
    row = next((r for r in _ORDERS if re.search(r"(?<![A-Z0-9])(?:" + r[0] + ")", package)), None)
    pins = w.pins(comp["reference"])
    mine = {num: _letter(name) for num, (name, _) in pins.items()}
    if not row or w.reference(comp) or not all(mine.values()) or len(set(mine.values())) != 3:
        return None                                                     # KiCad has a symbol for this very part: PN-001 compares with that
    usual = row[1] if "G" in mine.values() and "D" in mine.values() else row[2] if "B" in mine.values() else None
    if not usual or not set(mine) <= set(usual):
        return None
    wrong = [num for num in sorted(mine) if mine[num] != usual[num]]
    if not wrong:
        return None
    listed = ", ".join(f"pin {num} is the {_FULL[mine[num]]} here and usually the {_FULL[usual[num]]}" for num in wrong[:4])
    ref = comp["reference"]
    return ("PN-003", f"Possible: {label(comp)} has two pins exchanged: {listed}",
            f"In the package {package} nearly all transistors have {', '.join(f'{num} {_FULL[t]}' for num, t in usual.items())}. The symbol {comp.get('lib_id')} says otherwise, so the pads get the wrong nets.",
            f"Compare the pin table in the datasheet of {ref} with the symbol, and use a symbol with the right order (KiCad has one for each).", [pins[num][1] for num in wrong])


def _wrong_way(w, comp, channel, t, label, net_name):
    """A PNP with its collector on a supply, or a P-channel MOSFET between a diode-fed supply and a battery that charges through its body diode."""
    ref = comp["reference"]
    if not t:
        return None
    if "C" in t:
        kind = _pnp(comp)
        fed = any(c["type"] in ("resistor", "fuse", "inductor", "ferrite_bead", "diode") and (far := w.far(c["reference"], t["E"])) not in (None, t["C"]) and w.level(far) == "positive"
                  for c, _, _ in w.on(t["E"], ref))                     # the booster transistor of a linear regulator: emitter behind a small resistor on the input
        if kind and not fed and w.level(t["C"]) == "positive" and w.level(t["E"]) is None and _drives(w, t["E"], ref) and w.level(t["B"]) is None:
            return ("PO-007", f"{label(comp)} is reversed: its collector is on {net_name(t['C'])} and its emitter drives {net_name(t['E'])}",
                    f"The current of a PNP transistor enters at the emitter. {ref} has its collector on the supply, so it works as a very weak transistor the wrong way round, and more than about 5 V between emitter and base can damage it.",
                    f"Swap collector and emitter of {ref}, and check the pin numbers in its datasheet.", (t["C"], t["E"]))
        return None
    if channel != "P":
        return None
    d, s, g = t["D"], t["S"], t["G"]
    if d == s or w.level(d) == "ground" or w.level(s) == "ground":
        return None
    # load sharing: the gate and a diode are both on the input, the diode feeds the load. The source belongs to the load, the drain to the battery.
    gate = {g} | {w.far(c["reference"], g) for c, _, _ in w.on(g, ref) if c["type"] == "resistor"}
    for c, pin, _ in w.on(d, ref):
        if c["type"] == "diode" and w.far(c["reference"], d) in gate - {d, s} and w.level(w.far(c["reference"], d)) != "ground" and (pin or "").strip().upper() in ("K", "CATHODE", "C") and w.level(s) == "positive":
            return ("PO-007", f"{label(comp)} is reversed: its body diode charges {net_name(s)} from {net_name(d)} without any control",
                    f"{c['reference']} feeds {net_name(d)} from {net_name(g)}, which also switches {ref} off. For that the source must be on {net_name(d)} and the drain on {net_name(s)}. "
                    f"Here it is the other way round, so the body diode conducts from {net_name(d)} to {net_name(s)} even when {ref} is off.",
                    f"Swap drain and source of {ref}.", (d, s, g))
    return None


def _pnp(comp):
    text = " ".join(str(comp.get(k) or "") for k in ("value", "mpn", "lib_id", "description", "keywords")).upper()
    return bool(re.search(r"PNP|\bBC(?:32[78]|55[6-9]|56\d|80[78]|85[6-9])|2N(?:3906|2907|4403|5401)|MMBT(?:3906|2907|4403|A56|A92|5401)|\bS?8550|\bS?9012|\bBCP5[1-3]|\bBCX5[1-3]", text)) and "NPN" not in text


def _drives(w, net, ref):
    """Something other than the transistor's own bias hangs on the net."""
    return any(c["type"] in ("led", "relay", "motor", "connector", "buzzer", "ic", "inductor", "diode") for c, _, _ in w.on(net, ref))
