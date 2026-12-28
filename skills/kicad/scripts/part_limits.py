"""Well-known parts used outside their limits, and two circuits that look protected and are not.

PW-007  level shifter with too much voltage on its A side
PW-008  MOSFET that its gate voltage cannot fully turn on
PW-009  more than 20 V between gate and source
PW-010  reverse protection of a battery that a charger defeats
PW-011  enable pin on a supply that it does not stand

Every limit here comes from the maker's document:
- TI TXB0108 (SCES643, rev. L) and TXS0108E (SCES642, rev. L), recommended operating conditions: VCCA at most 3.6 V, and VCCA <= VCCB.
  TI's Voltage Translation Buying Guide (SLYY165A) gives the A side of the family 3.6 V at most as well.
- Infineon IRF1010E, IRF530N, IRF520N, IRF3205Z, IRF4905S and IRF9540NS; Vishay IRF520; MCC IRF640: on-resistance stated at a gate voltage of
  10 V only, threshold 2 to 4 V. The IRL types (IRL540N) are the versions for logic levels.
- Alpha & Omega AO4407A: on-resistance stated at 20, 10 and 6 V.
- Analog Devices AN-171: the usual reverse protection of a battery fails when a battery charger is behind it.
- TI TPS709 (rev. H): EN at most 7 V, 6.5 V recommended, clamped inside; TPS54331 (rev. H): EN at most 6 V.
"""

from __future__ import annotations

import re

from detector_helpers import is_fitted
from finding_schema import make_finding, make_provenance

_SHIFTER = re.compile(r"(?<![A-Z0-9])TX[BS]0?1\d\d", re.I)
_TEN_VOLT_GATE = re.compile(r"(?<![A-Z0-9])(?:IRF(?:Z[234]4|5[1-4]0|6[1-4]0|7[1-4]0|8[1-4]0|1010|3205|4905|5305|95[1-4]0)[ENVZ]?S?(?:TRL|TRR|PBF)*(?![A-Z0-9])|FQP\d+[NP]\d+(?![A-Z0-9]*L))", re.I)
_SIX_VOLT_GATE = re.compile(r"(?<![A-Z0-9])AO4407A", re.I)
_USB_PD = re.compile(r"FUSB30\d|STUSB|CH224|CH221|HUSB2|IP2721|TPS6598|TPS2576|CYPD|AP3377|MAX7795", re.I)
_LOW_ENABLE = {"TPS709": (6.5, "TI TPS709, rev. H"), "TPS54331": (6.0, "TI TPS54331, rev. H")}
_CHARGER = re.compile(r"TP40\d\d|TP5\d00|MCP738\d\d|BQ2[0-9]\d{3}|LTC40\d\d|MAX1811|MAX1555|LTH7|IP530\d|IP2312|AXP\d{3}|STC4054|SGM4105\d|MCP7384\d", re.I)
_CHARGER_CELL_PIN = re.compile(r"V?BATT?\d?|BATOUT|SRN")
_CELL_NET = re.compile(r"V?_?(?:BATT?|BATTERY|LIPO|CELL)(?:_?(?:IN|RAW|P|PLUS|\+))?\+?", re.I)


# Largest gate to source voltage of P-channel MOSFETs that take less than the usual 20 V. AO3401A: Alpha & Omega datasheet; DMP2035U, DMG3415U: Diodes
# datasheets; IRLML6401: IRF PD-93756; DMG2305UX and IRLML6402: distributors' listings (Digi-Key, RS)
_GATE_LIMIT = {"AO3401A": 12, "AO3401": 12, "DMP2035U": 8, "DMG3415U": 8, "DMG2305UX": 8, "IRLML6401": 8, "IRLML6402": 12}
_ARRAY = re.compile(r"(?<![A-Z0-9])(?:U[LD][NQ]2[08]\d\d|TPL7407|TBD62[03]8\d)", re.I)
_LOW_GATE = re.compile(r"(?<![A-Z0-9])(" + "|".join(sorted(_GATE_LIMIT, key=len, reverse=True)) + r")(?!\d)", re.I)


def _clean(name):
    return re.sub(r"[{}~\s_]", "", name or "").upper()                        # KiCad writes V_{CCA}


def _part(comp):
    return " ".join(str(comp.get(k) or "") for k in ("value", "mpn")) + " " + str(comp.get("lib_id") or "").rpartition(":")[2]


def _finding(ctx, rule, comp, severity, sure, summary, why, fix, impact, nets, others=()):
    return make_finding(
        detector="check_part_limits", rule_id=rule, category="power", summary=("" if sure else "Possible: ") + summary, description=why, severity=severity,
        confidence="deterministic" if sure else "heuristic", evidence_source="topology", components=[comp["reference"], *others], nets=[n for n in dict.fromkeys(nets) if n],
        recommendation=fix, report_section="Part limits", impact=impact, provenance=make_provenance("part_limits", "deterministic" if sure else "heuristic", [comp["reference"]]),
        schema_era="v1.4", source=ctx.source)


def check_part_limits(ctx, w):
    from gate_checks import _label, _name, _terminals
    out, seen = [], set()
    for comp in ctx.components:
        ref = comp["reference"]
        if ref in seen or not is_fitted(comp) or comp["type"] not in ("ic", "transistor"):
            continue
        seen.add(ref)
        if comp["type"] == "ic":
            pins = {_clean(name): net for name, net in w.pins(ref).values()}
            out += [f for f in (_shifter(ctx, w, comp, pins, _label, _name), _enable(ctx, w, comp, pins, _label, _name)) if f]
        elif "G" in (t := _terminals(w, comp)):
            out += [f for f in (_gate(ctx, w, comp, t, _label, _name), _charged_from_behind(ctx, w, comp, t, _label, _name)) if f]
    return out


def _shifter(ctx, w, comp, pins, label, name):
    a, b = pins.get("VCCA"), pins.get("VCCB")
    if not _SHIFTER.search(_part(comp)) or not a or not b:
        return None
    va, vb = w.volts(a), w.volts(b)
    if va is None or va <= 3.6 and (vb is None or va <= vb):
        return None
    problem = f"its A side is on {name(a)}, and at most 3.6 V is allowed there" if va > 3.6 else f"its A side ({name(a)}) has more voltage than its B side ({name(b)})"
    return _finding(ctx, "PW-007", comp, "error", True, f"{label(comp)} has its supplies the wrong way round: {problem}",
                    f"This level shifter takes at most 3.6 V on VCCA, and VCCA must not be above VCCB. Here VCCA is on {name(a)} and VCCB on {name(b)}. Source: TI datasheets of the TXB0108 and TXS0108E.",
                    "Put the lower voltage and its signals on the A side and the higher voltage and its signals on the B side.", "The level shifter can be destroyed", [a, b])


def _from_usb(w, net):
    """5 V from a USB plug on the net or behind a fuse, bead or diode. The name VBUS alone is not enough: motor drivers use it for 24 V."""
    if re.search(r"USB", net, re.I):
        return True
    near = [net] + [w.far(c["reference"], net) for c, _, _ in w.on(net) if c["type"] in ("fuse", "ferrite_bead", "diode", "inductor", "switch", "jumper", "resistor")]
    return any(c["type"] == "connector" and re.search(r"USB|TYPE-?C", " ".join(str(c.get(k) or "") for k in ("value", "lib_id", "footprint", "description")), re.I)
               for n in near if n and w.level(n) != "ground" for c, _, _ in w.on(n))


def _enable(ctx, w, comp, pins, label, name):
    part = _part(comp).upper()
    limit, source = next((v for k, v in _LOW_ENABLE.items() if re.search(rf"(?<![A-Z0-9]){k}", part)), (None, None))
    en = pins.get("EN") or pins.get("ENABLE")
    if not limit or not en or en != (pins.get("IN") or pins.get("VIN")):
        return None
    volts = w.volts(en)
    if volts is None and _from_usb(w, en) and not any(_USB_PD.search(_part(c)) for c in ctx.components if c["type"] == "ic"):
        volts = 5.0                                                     # USB gives more only when a power delivery chip asks for it
    if volts is not None and volts <= limit:
        return None
    return _finding(ctx, "PW-011", comp, "error" if volts else "warning", bool(volts), f"the enable pin of {label(comp)} is straight on {name(en)}; it takes at most {limit:g} V",
                    f"The input of this regulator stands a high voltage, its enable pin does not. Source: {source}. The part starts by itself when the pin is left open."
                    + ("" if volts else f" The voltage of {name(en)} is not in its name, so check it."),
                    f"Leave the enable pin open, or feed it through a divider that keeps it below {limit:g} V.", "The regulator can be destroyed", [en])


def _drive(ctx, w, comp, t):
    """(largest gate voltage in use, how it comes about), or None. Only for circuits that leave no doubt."""
    ref, gate, source = comp["reference"], t["G"], t["S"]
    if w.level(source) == "ground":
        line = [gate] + [w.far(c["reference"], gate) for c, _, _ in w.on(gate, ref) if c["type"] == "resistor"]
        line = [n for n in line if n and not w.level(n)]
        parts = [(c, pin) for n in line for c, pin, _ in w.on(n, ref)]
        if any(c["type"] in ("transistor", "connector", "diode", "opto", "switch") for c, _ in parts):
            return None
        from gate_checks import _has_gpio
        chips = [c for c, _ in parts if c["type"] == "ic"]
        supply = max((w.volts(n) or 0 for name, n in w.pins(chips[0]["reference"]).values() if re.match(r"V_?(?:CC|DD)", _clean(name or "")) and w.level(n) == "positive"), default=0) if chips else 0      # not VIN: a regulator follows it
        if len(chips) == 1 and supply <= 5.5 and _has_gpio(w, chips[0]):
            return 5.0, f"a pin of {chips[0]['reference']} gives 3.3 V, or 5 V at most"
        return None
    # high side, turned on by a gate that a resistor holds on ground
    if w.level(source) not in ("positive", None) or w.level(t["D"]) == "ground":
        return None
    if w.level(gate) != "ground" and not any(c["type"] == "resistor" and w.level(w.far(c["reference"], gate)) == "ground" for c, _, _ in w.on(gate, ref)):
        return None
    if _one_cell(w, source, ref) or _one_cell(w, t["D"], ref):
        return 4.2, "one lithium cell gives at most 4.2 V"
    volts = w.volts(source) if w.level(source) == "positive" else None
    return (volts, f"{source.rpartition('/')[2]} is {volts:g} V") if volts else None


def _one_cell(w, net, ref):
    """The net is that of a single lithium cell: a charger for one cell is on it."""
    return any(c["type"] == "ic" and _CHARGER.search(_part(c)) and _CHARGER_CELL_PIN.fullmatch(_clean(pin)) and not re.search(r"BQ24[167]\d\d|BQ25[67]\d\d|LTC400[26789]", _part(c), re.I)
               for c, pin, _ in w.on(net, ref))


def _gate(ctx, w, comp, t, label, name):
    from gate_checks import _channel
    ref, needs = comp["reference"], 10 if _TEN_VOLT_GATE.search(_part(comp)) else 6 if _SIX_VOLT_GATE.search(_part(comp)) else None
    if needs and (drive := _drive(ctx, w, comp, t)) and drive[0] < needs * 0.8:
        return _finding(ctx, "PW-008", comp, "warning", False, f"{label(comp)} may not turn on fully: its datasheet starts at {needs} V on the gate, and here {drive[1]}",
                        f"The on-resistance of this MOSFET is stated for {needs} V and more. Its threshold can be as high as {4 if needs == 10 else 2.5:g} V, so at a lower voltage it may conduct badly, get hot, or not turn on at all.",
                        f"Choose a MOSFET whose datasheet states the on-resistance at {'2.5 V or 4.5 V' if drive[0] < 5 else '4.5 V or lower'}, or drive the gate with {needs} V.",
                        "The transistor gets hot, or the load gets too little", [t["G"], t["S"]])
    # a P-channel transistor on a high supply with its gate pulled to ground
    known = _LOW_GATE.search(_part(comp))
    limit = _GATE_LIMIT[known[1].upper()] if known else 20
    # the supply can come through a fuse
    feeds = [t["S"], *(w.far(c["reference"], t["S"]) for c, _, _ in w.on(t["S"], ref) if c["type"] in ("fuse", "ferrite_bead"))]
    supply = next((n for n in feeds if n and w.level(n) == "positive" and w.volts(n)), None)
    volts = w.volts(supply) if supply else None
    if volts is None or volts < limit * (0.99 if known else 1.001) or _channel(comp) == "N" or any(c["type"] == "diode" for c, _, _ in w.on(t["G"], ref)):
        return None
    ohms = ctx.parsed_values.get
    near = [(ohms(c["reference"]), w.far(c["reference"], t["G"])) for c, _, _ in w.on(t["G"], ref) if c["type"] == "resistor"]
    down, up = [o for o, far in near if w.level(far) == "ground"], [o for o, far in near if far == t["S"]]
    if not down and w.level(t["G"]) != "ground":                         # a second transistor pulls the gate down, with or without a resistor
        from gate_checks import _terminals
        for net, more in [(t["G"], 0)] + [(far, o) for o, far in near if far and far != t["S"] and not w.level(far) and o is not None]:
            for c, pin, _ in w.on(net, ref):
                k = _terminals(w, c) if c["type"] == "transistor" else {}
                pulls = c["type"] == "switch" and any(w.level(n) == "ground" for _, n in w.pins(c["reference"]).values())       # a button to ground
                array = c["type"] == "ic" and _ARRAY.search(_part(c)) and re.fullmatch(r"O(?:UT)?\d|\dC|C\d", _clean(pin))           # a ULN2003 output
                if pulls or array or k and net == k.get("D", k.get("C")) and w.level(k.get("S", k.get("E"))) == "ground":
                    down = [more]
    if w.level(t["G"]) != "ground" and (len(down) != 1 or len(up) > 1 or None in down + up):
        return None
    share = 1 if not up or not down else up[0] / (up[0] + down[0])
    if volts * share < limit * (0.99 if known else 1.001):              # a 12 V supply on a gate for 12 V has no margin
        return None
    return _finding(ctx, "PW-009", comp, "warning", bool(known), f"{label(comp)} gets {volts * share:.0f} V between gate and source, and " + (f"stands {limit} V at most" if known else "most MOSFETs stand 20 V at most"),
                    f"The source is on {name(supply)} ({volts:g} V) and the gate is pulled to ground" + (f" through a divider that leaves {volts * share:.0f} V" if share < 1 else "") + ". Nothing limits the voltage between them.",
                    "Look up VGS in the datasheet. Fit a zener diode from source to gate, or a divider, so that the gate gets no more than " + ("10 to 15" if limit == 20 else f"{limit * 0.8:.0f}") + " V.", "The gate oxide can break down and the transistor then stays on", [t["G"], t["S"]])


def _charged_from_behind(ctx, w, comp, t, label, name):
    """Battery - P-channel MOSFET with its gate on ground - charger: with the cell reversed, the charger itself turns the transistor on."""
    from gate_checks import _channel
    ref = comp["reference"]
    if _channel(comp) == "N" or w.level(t["S"]) == "ground" or w.level(t["D"]) == "ground":
        return None
    around = [(c["type"], w.far(c["reference"], t["G"])) for c, _, _ in w.on(t["G"], ref) if c["type"] != "test_point"]
    held = w.level(t["G"]) == "ground" or any(kind == "resistor" and w.level(far) == "ground" for kind, far in around) and all(        # with the usual zener or resistor to the source
        kind in ("resistor", "diode", "capacitor") and (far == t["S"] or w.level(far) == "ground") for kind, far in around)
    if not held or not (cell := next((c for c, _, _ in w.on(t["D"], ref) if c["type"] in ("battery", "connector")), None)):
        return None
    charger = next((c for c, pin, _ in w.on(t["S"], ref) if c["type"] == "ic" and _CHARGER.search(_part(c)) and _CHARGER_CELL_PIN.fullmatch(_clean(pin))), None)
    if not charger:
        return None
    return _finding(ctx, "PW-010", comp, "warning", False, f"{label(comp)} does not protect against a reversed battery while {charger['reference']} is charging",
                    f"{ref} sits between {cell['reference']} and the charger {charger['reference']}, with its gate on ground. With the battery the wrong way round and the charger powered, the charger raises {name(t['S'])}, "
                    f"which turns {ref} on, and it then drives current into the reversed battery. Source: Analog Devices AN-171.",
                    "Use a connector that fits one way only and check the polarity of the battery, or a protection circuit made for chargers (AN-171 shows two).", "A reversed battery is not blocked and can overheat",
                    [t["D"], t["S"]], [charger["reference"]])
