"""XP-006  send and receive of a serial link not crossed, or crossed where they must not be.

Between two processors, or a processor and a USB bridge, TX goes to RX. A CAN or RS-485 transceiver is the other way round: its TXD is
the input for what the processor sends, so TX goes to TXD. The same holds for LIN and K-line transceivers, and for u-blox cellular modules, which name
their pins from the side of the processor (SARA-R4 data sheet, UBX-16024152: TXD is an input, circuit 103 of ITU-T V.24).
"""

from __future__ import annotations

import re

from detector_helpers import is_fitted
from finding_schema import make_finding, make_provenance

_WORD = re.compile(r"(?:(?:LP)?(?:US?ART|U))?\d?_?(TX|RX)D?\d?")
_CAN_WORD = re.compile(r"(?:F?D)?CAN\d?_?(TX|RX)D?\d?")
_OTHER = {"TX": "RX", "RX": "TX"}
_SMALL = 1500                           # ohms: a series resistor, not a pull-up


def _word_role(name, word=_WORD):
    """TX, RX or None for a pin or net name with exactly one of the two in it."""
    found = {m[1] for x in re.split(r"[/.\s(),-]|(?<=\d)_(?=[A-Z])", re.sub(r"[{}~]", "", name or "").upper()) if (m := word.fullmatch(x.strip("_")))}
    return found.pop() if len(found) == 1 else None


def _net_role(net):
    if net.startswith("__unnamed"):
        return None
    found = {x[:2] for x in re.split(r"[^A-Z0-9]+", re.split(r"[/.]", net.upper())[-1]) if re.fullmatch(r"(?:TX|RX)D?\d?", x)}
    return found.pop() if len(found) == 1 else None


def _transceiver(w, ref):
    names = {re.sub(r"[{}~]", "", n or "").upper() for n, _ in w.pins(ref).values()}
    if re.search(r"\b(?:SARA|LARA|TOBY|LISA|LEON|LENA)-", str((w.ctx.comp_lookup.get(ref) or {}).get("value") or "").upper()):
        return True
    return bool({"CANH", "CANL"} <= names or names & {"LIN", "LBUS", "K"} and names & {"TXD", "TX"} and len(names) <= 14 or {"A", "B"} <= names and names & {"DE", "RE", "DI", "RO"} or {"BUS+", "BUS-"} <= names)


_BUS_PINS = {"D": "TX", "DI": "TX", "R": "RX", "RO": "RX"}                # SN65HVD230 and MAX485: the driver's input takes what the processor sends


def _pin_role(ctx, w, comp, num, name, can=False):
    role = can and _word_role(name, _CAN_WORD) or _word_role(name)
    if role:
        return role
    alts = ((ctx.lib_symbols.get(comp.get("lib_name") or comp.get("lib_id")) or ctx.lib_symbols.get(comp.get("lib_id")) or {}).get("alternates") or {}).get(num)
    if not alts and (known := w.any_package(comp)):
        alts = next((known["alternates"].get(n) for n, own in known["pins"].items() if own.split("/")[0].split("-")[0] == (name or "?").split("/")[0].split("-")[0]), None)
    found = {m[1] for a in alts or () if (m := re.fullmatch(r"(?:F?D)?CAN\d*_(TX|RX)" if can else r"(?:LP)?US?ART\d+_(TX|RX)", str(a["name"] if isinstance(a, dict) else a).upper()))}
    return found.pop() if len(found) == 1 else None


def _reached(ctx, w, net, ref):
    """(component, pin number, pin name) on the net and behind one series resistor."""
    nets = [net]
    for c, _, _ in w.on(net, ref):
        ohms = ctx.parsed_values.get(c["reference"])
        if c["type"] == "resistor" and ohms is not None and ohms <= _SMALL and (far := w.far(c["reference"], net)) and not w.level(far):
            nets.append(far)
    for n in dict.fromkeys(nets):
        for p in (ctx.nets.get(n) or {}).get("pins", []):
            c = ctx.comp_lookup.get(p["component"])
            if c and c["type"] == "ic" and p["component"] != ref and is_fitted(c):
                yield c, str(p["pin_number"]), p.get("pin_name") or ""


def check_serial_lines(ctx, w):
    from gate_checks import _label, _name
    out, told = [], set()
    for comp in ctx.components:
        ref = comp["reference"]
        if comp["type"] != "ic" or not is_fitted(comp):
            continue
        own, bus = {}, _transceiver(w, ref)
        can = bus and any((n or "").upper() == "CANH" for n, _ in w.pins(ref).values())
        for num, (name, net) in w.pins(ref).items():
            if net and not w.level(net) and (role := _word_role(name) or bus and _BUS_PINS.get((name or "").strip().upper())):
                own.setdefault(role, []).append((num, name, net))
        if set(own) != {"TX", "RX"} or any(len(v) != 1 for v in own.values()) or ref in told:
            continue                                                    # one serial port with plain names: a bridge, a radio, a GPS or a transceiver
        wrong, partner = [], None
        for role, ((num, name, net),) in own.items():
            others = [(c, n, p, r) for c, n, p in _reached(ctx, w, net, ref) if (r := _pin_role(ctx, w, c, n, p, can)) and not (_transceiver(w, c["reference"]) and not bus)]
            if others:
                if all((r == role) != bus for *_, r in others):
                    wrong.append((num, name, net, f"{others[0][0]['reference']} pin {others[0][1]} ({others[0][2]})"))
                    partner = others[0][0]["reference"]
                else:
                    wrong = []
                    break
            elif bus and _net_role(net) == _OTHER[role]:
                wrong.append((num, name, net, "a net named for the other direction"))
        if len(wrong) != 2:
            continue
        told |= {ref, partner}
        listed = "; ".join(f"pin {num} ({name}) is on {_name(net)}, with {what}" for num, name, net, what in wrong)
        rule = ("On a transceiver TXD is an input: it takes what the processor sends, so it belongs on the processor's TX, and RXD on its RX." if bus
                else "The sending pin of one chip must go to the receiving pin of the other. Here both senders are on one wire and both receivers on the other.")
        out.append(make_finding(
            detector="check_serial_lines", rule_id="XP-006", category="wiring", summary=f"Possible: send and receive are exchanged at {_label(comp)}: {listed}",
            description=rule, severity="error", confidence="heuristic", evidence_source="topology", components=[ref] + ([partner] if partner else []), nets=[net for _, _, net, _ in wrong],
            recommendation="Swap the two wires at one end. Ignore this if the net names are meant the other way round, or if the processor can swap the two pins by software and the program does so.",
            report_section="Serial links", impact="The two chips cannot talk to each other", provenance=make_provenance("serial_lines", "heuristic", [ref]), schema_era="v1.4", source=ctx.source))
    return out
