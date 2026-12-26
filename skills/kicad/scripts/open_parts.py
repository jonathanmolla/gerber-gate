"""NT-002: a part with an end that connects to nothing. NT-003: a schematic that connects almost nothing.

A capacitor, diode or transistor with one open leg does nothing, whatever the type of its pin. KiCad's symbols call these
pins passive, and NT-001 lists passive pins as information only: on 87 boards with faults that their makers fixed later, five
of the faults were hidden there. A spare contact of a relay or a three-way switch, an unused resistor of an array and a pin
with a no-connect mark are left as they are.
"""

from __future__ import annotations

import collections
import re

from detector_helpers import is_fitted
from finding_schema import make_finding, make_provenance

_TWO_ENDS = {"resistor", "capacitor", "inductor", "diode", "led", "fuse", "ferrite_bead", "thermistor", "varistor", "battery", "switch", "crystal",
             "buzzer", "speaker", "motor", "current_sense"}
_TERMINAL = re.compile(r"(D|S|G|C|E|B|DRAIN|SOURCE|GATE|COLLECTOR|EMITTER|BASE)\d*")
_NOT_MEANT = re.compile(r"(?:.*[_/])?(?:NC|N/C|DNC|NO_?CONNECT|UNUSED|SPARE|RESERVED|RSVD|SBU)(?:[_\d].*)?", re.I)
_EMPTY = 0.9                        # share of the pins that are alone, above which the schematic itself is the finding


def _finding(rule, severity, comp, summary, why, fix, nets, pins, impact):
    out = make_finding(
        detector="open_parts", rule_id=rule, category="connectivity", summary=summary, description=why, severity=severity,
        confidence="deterministic", evidence_source="topology", components=[comp] if comp else [], nets=nets, pins=pins, recommendation=fix,
        report_section="Connectivity", impact=impact, provenance=make_provenance("open_parts", "deterministic", [comp] if comp else []), schema_era="v3.0")
    return out


def _pin(p):
    name = p.get("pin_name") or ""
    return f"{p['pin_number']} ({name})" if name not in ("", "~", p["pin_number"]) else str(p["pin_number"])


def check_open_parts(components: list[dict], nets: dict, single: list[dict]) -> list[dict]:
    """The new findings. Takes the lines about the same pins out of `single`, the findings of NT-001."""
    parts = {c["reference"]: c for c in components if is_fitted(c)}
    on = collections.defaultdict(dict)                                      # {reference: {pin number: (pin, net name, alone, marked)}}
    for name, net in nets.items():
        for p in net["pins"]:
            if p["component"] in parts:
                on[p["component"]][p["pin_number"]] = (p, name, len(net["pins"]) == 1, bool(net.get("no_connect")))
    pins = [x for ref in on for x in on[ref].values() if not x[3]]
    alone = sum(x[2] for x in pins)
    if len(pins) >= 20 and alone >= _EMPTY * len(pins):
        single[:] = []
        return [_finding("NT-003", "error", "", f"The schematic connects almost nothing: {alone} of {len(pins)} pins are alone on their net",
                         "The symbols are placed, but wires or labels do not join their pins. Nearly every other finding about the circuit follows from this.",
                         "Draw the connections, or check that the right schematic file was opened, then run the check again.", [], [], "There is no circuit to check")]
    out, told = [], set()
    for ref, own in on.items():
        comp, kind = parts[ref], parts[ref]["type"]
        label = f"{ref} ({comp['value']})" if comp.get("value") else ref
        open_ = [(p, name) for p, name, single_, marked in own.values() if single_ and not marked]
        if not open_:
            continue
        what = None
        if kind in _TWO_ENDS and len(own) == 2:
            what = (f"{label} connects to nothing: both its ends are open" if len(open_) == 2
                    else f"{label} does nothing: its pin {_pin(open_[0][0])} connects to nothing")
        elif kind == "transistor":
            ends = collections.defaultdict(list)
            for p, _, single_, marked in own.values():
                m = _TERMINAL.fullmatch((p.get("pin_name") or "").strip().upper())
                ends[m[1][0] if m else None].append(single_ and not marked)
            dead = sorted(t for t, states in ends.items() if t and all(states))
            if None not in ends and len(ends) == 3 and dead:
                what = f"{label} cannot work: its pin{'s' * (len(open_) > 1)} {', '.join(_pin(p) for p, _ in open_)} connect{'s' * (len(open_) == 1)} to nothing"
        elif kind == "test_point" and len(own) == 1:
            what = f"Test point {label} connects to nothing"
        elif kind == "connector" and len(own) > 1:
            # one or two named signals that reach only this plug; more of them is a plug shared with another board, or work in progress
            named = [(p, n) for p, n in open_ if not n.startswith("__unnamed") and not _NOT_MEANT.fullmatch(n)]
            if 1 <= len(named) <= 2 and len(open_) * 2 <= len(own):
                open_ = named
                listed = " and ".join(f"{n.rsplit('/', 1)[-1]} (pin {p['pin_number']})" for p, n in named)
                what = f"{label} has a named signal that goes nowhere else: {listed}"
        if not what:
            continue
        names = [n.rsplit("/", 1)[-1] for _, n in open_ if not n.startswith("__unnamed")]
        out.append(_finding("NT-002", "warning", ref, what, "No other pin is on the same net." + (f" The net is called {', '.join(names)}: compare the spelling with the label at the other end." if names else ""),
                            "Add the missing wire or correct the label. If it is meant, put KiCad's no-connect mark on the pin.",
                            [n for _, n in open_], [f"{ref}.{p['pin_number']}" for p, _ in open_], "The part has no effect on the circuit"))
        told |= {f"{ref}.{p['pin_number']}" for p, _ in open_}
    single[:] = [f for f in single if not told & set(f.get("pins") or [])]
    return out
