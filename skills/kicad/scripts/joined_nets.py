"""Wires that were joined by mistake.

NT-004  a part with both ends on one net, so a wire goes around it     NT-005  one net with the names of two different signals
"""

from __future__ import annotations

import itertools
import re

from detector_helpers import is_fitted
from finding_schema import make_finding, make_provenance
from transistor_pins import ON_WITHOUT_GATE

_LINK = re.compile(r"LINK|JUMPER|NET-?_?TIE|SHORT|BRIDGE", re.I)
_TWO_ENDED = ("resistor", "capacitor", "inductor", "ferrite_bead", "diode", "led", "fuse", "crystal", "thermistor", "varistor")


def _finding(ctx, rule, severity, sure, summary, why, fix, impact, parts, nets):
    return make_finding(
        detector="check_joined_nets", rule_id=rule, category="wiring", summary=("" if sure else "Possible: ") + summary, description=why, severity=severity,
        confidence="deterministic" if sure else "heuristic", evidence_source="topology", components=parts, nets=nets, recommendation=fix, report_section="Joined wires", impact=impact,
        provenance=make_provenance("joined_nets", "deterministic" if sure else "heuristic", parts), schema_era="v1.4", source=ctx.source)


def check_joined_nets(ctx, w):
    from gate_checks import _label, _name, _terminals, _text
    out, around, seen = [], {}, set()
    for comp in ctx.components:
        ref = comp["reference"]
        if ref in seen or not is_fitted(comp):
            continue
        seen.add(ref)
        nets = [net for _, net in w.pins(ref).values()]
        if comp["type"] in _TWO_ENDED and len(nets) == 2 and nets[0] and nets[0] == nets[1]:
            ohms = ctx.parsed_values.get(ref)
            if comp["type"] != "resistor" or (ohms is None or ohms > 0) and not _LINK.search(str(comp.get("value") or "")):                                  # a 0 ohm link in parallel with a track is a choice
                around.setdefault(nets[0], []).append(comp)
        elif comp["type"] == "transistor" and not re.search(ON_WITHOUT_GATE, _text(comp), re.I) and (t := _terminals(w, comp, igbt=True)):      # a junction FET with gate on source is a current source
            control, others = ("G", ("S", "D") if "S" in t else ("E",)) if "G" in t else ("B", ("E",))                          # base on collector makes a diode, which is common
            with_it = [o for o in others if t[o] == t[control]]
            if len(with_it) == 1 and len(ctx.nets[t[control]]["pins"]) > 2 - (w.level(t[control]) is not None):
                words = {"G": "gate", "S": "source", "D": "drain", "B": "base", "E": "emitter"}
                a, b = words[control], words[with_it[0]]
                off = with_it[0] in ("S", "E")
                out.append(_finding(ctx, "NT-004", "error" if off else "warning", False, f"{a} and {b} of {_label(comp)} are on one net, {_name(t[control])}",
                                    f"With its {a} on its {b}, {ref} " + ("never turns on." if off else "cannot be switched off: it conducts as soon as the voltage across it passes its threshold.")
                                    + " In a schematic this comes from a wire that touches both pins.",
                                    f"Look at the wires around {ref}. If this is meant, as in a clamp or an unused transistor, nothing has to change.", "The transistor does not switch", [ref], [t[control]]))
    for net, comps in around.items():
        refs = [c["reference"] for c in comps]
        what = _label(comps[0]) if len(refs) == 1 else ", ".join(refs[:8]) + (f" and {len(refs) - 8} more" if len(refs) > 8 else "")
        out.append(_finding(ctx, "NT-004", "error", True, f"Both ends of {what} are on one net, {_name(net)}",
                            f"A wire goes around {'these parts' if len(refs) > 1 else 'this part'}, so {'they do' if len(refs) > 1 else 'it does'} nothing, and what should be on the two sides is joined.",
                            "Find the wire or label that joins the two ends.", "Two signals that should be apart are one", refs, [net]))
    out += _two_names(ctx, w)
    return out


# --- NT-005 --------------------------------------------------------------------------------------------------

_OPPOSITE = [{"SDA", "SCL"}, {"MOSI", "MISO", "SCK", "CS"}, {"DP", "DM"}, {"P", "N"}, {"P", "M"}, {"TX", "RX"}, {"TXD", "RXD"}, {"CANH", "CANL"}, {"L", "R"}]
_CROSSED = {"TX", "RX", "TXD", "RXD"}
_SAME_WORD = {"SCLK": "SCK", "CLK": "SCK", "BCLK": "SCK", "BCK": "SCK", "NSS": "CS", "SS": "CS", "CSN": "CS", "NCS": "CS", "DN": "DM", "TXD": "TX", "RXD": "RX"}
# words that name one signal from its two ends
_ALIKE = [{"SCK"}, {"MOSI", "COPI", "SDI", "DIN", "DI", "CMD"}, {"MISO", "CIPO", "SDO", "DOUT", "DO"}, {"DIN", "DOUT"}, {"TX", "RX"}, {"DM"}, {"DP"}, {"SDA"}, {"SCL"}]      # lines that many parts share
_ALIKE_ONE = [{"CS", "SEL", "LATCH", "LOAD"}, {"EN", "RST", "RESET", "NRST", "RSTN", "NRESET"}, {"INT", "IRQ", "ALERT", "DRDY"}, {"BTN", "BUTTON", "SW", "KEY", "BOOT"}, {"LED", "STATUS", "STAT"},
              {"DQ", "ONEWIRE", "OW", "DATA"}]                          # each part has its own: CS_SD and CS_LCD are two signals
_HOST = {"SPI", "I2C", "UART", "MCU", "CPU", "UC", "ESP", "ESP32", "STM", "STM32", "PICO", "HOST", "MAIN"}
_PORT = re.compile(r"(?:GPIO|GP|D?IO|D|A|P[A-K]?|USER_IO|PIN|CH|NET)[-_]?\d+|PWM_?\d*|TP_?\w+", re.I)              # a processor pin or a header position: any signal may have that second name
_POWER = re.compile(r"GND|VSS|EPAD|EARTH|SHIELD|CHASSIS|V(?:CC|DD|BUS)|V(?:EE|BAT|SYS|IN|OUT|REF|IO|PP|M|S)\b|(?<![A-Z])[+-]?\d+V\d*|\d+\.\d+V|PWR|POWER|SUPPLY", re.I)


def _words(name):
    name = re.sub(r"\{slash\}", "/", name).upper()
    name = re.sub(r"\+$", "_P", re.sub(r"-$", "_N", re.sub(r"[~{}]", "", name)))
    return [_SAME_WORD.get(x, x) for x in re.split(r"[^A-Z0-9]+|(?<=[A-Z])(?=\d)", name) if x]


def _two_names(ctx, w):
    out = []
    for net, info in ctx.nets.items():
        names = sorted({lb["name"] for lb in info.get("labels") or [] if isinstance(lb, dict) and lb.get("type") in ("label", "global_label") and lb.get("name")})
        if len(names) < 2:
            continue
        opposite, unlike = [], []
        for a, b in itertools.combinations(names, 2):
            x, y = _words(a), _words(b)
            only = set(x) ^ set(y)
            if x == y:
                continue
            if len(set(x) - set(y)) == 1 == len(set(y) - set(x)) and any(only <= o for o in _OPPOSITE):
                opposite.append((a, b))
            elif _unlike(a, b, x, y):
                unlike.append((a, b))
        if not opposite and not unlike:
            continue
        a, b = (opposite or unlike)[0]
        listed = " and ".join([a, b]) if len(names) == 2 else ", ".join(names[:6]) + (f" and {len(names) - 6} more" if len(names) > 6 else "")
        x, y = set(_words(a)), set(_words(b))
        sure = opposite and any(len(t) > 1 for t in x ^ y) and (not x ^ y <= _CROSSED or any(t.isalpha() for t in x & y))      # TX on the sheet of the processor can be RX on that of the module
        out.append(_finding(ctx, "NT-005", "error" if sure else "warning", False, f"{listed} are one net",
                            f"The schematic has {len(names)} names on this net" + (f", and {a} and {b} are two sides of one connection that must stay apart." if opposite else ", and they do not look like the same signal."),
                            "Find the wire or label that joins them. If one signal really has two names, nothing has to change.", "Two signals are joined and neither works",
                            sorted({p["component"] for p in info["pins"]})[:12], [net]))
    return out


def _one_signal(x, y):
    """Two names, as sets of words, that are usual for one signal seen from its two ends: ESP_TX and GPS_RX, SPI_MOSI and SD_CMD."""
    if any(x & f and y & f for f in _ALIKE) or "DATA" in x ^ y and any((x if "DATA" in y else y) & f for f in _ALIKE[1:4]):
        return True
    for f in _ALIKE_ONE:
        if x & f and y & f:
            a, b = ({t for t in z - f if t.isalpha()} - _HOST for z in (x, y))
            if not a or not b or a == b:
                return True
    return False


def _unlike(a, b, x, y):
    if min(len(a), len(b)) < 3 or _PORT.fullmatch(a.strip("/~{}")) or _PORT.fullmatch(b.strip("/~{}")) or "{slash}" in a + b:
        return False
    if _POWER.search(a) and _POWER.search(b):
        return False
    if _one_signal(set(x), set(y)):
        return False
    letters = [{t for t in z if len(t) > 1 and not t.isdigit()} for z in (x, y)]
    if not all(letters) or letters[0] <= letters[1] or letters[1] <= letters[0]:
        return False
    if len(x) == len(y) and x[1:] == y[1:] or x[-1] == y[-1] and len(x[-1]) > 1 or len(x) > 2 < len(y) and x[-2:] == y[-2:]:                  # IN3+ and SIG3+, VC.N1 and VOUT.N1: one signal before and after a stage
        return False
    return True
