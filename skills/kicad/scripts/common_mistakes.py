"""Mistakes that many makers describe in their own boards, found by the wiring alone.

HP-009  a motor, relay or other coil switched by a transistor, with no diode for the current that has to go on
SP-002  a 0 Ω resistor across a coil, choke, bead, fuse or diode, which then does nothing
PW-012  the output of a converter joined straight to the VBUS of a USB socket that takes power
PW-013  a processor module whose supply pins all connect to nothing, on a board that has another supply
XP-008  an auto-reset transistor with its emitter on ground instead of on the other control line
PO-008  a double diode (BAV99, BAT54S) with the signal on an end instead of in the middle
NT-007  two grounds of one chip that nothing on the board joins
PW-014  a divider that gives a processor's pin more than the processor's supply
"""

from __future__ import annotations

import re

from detector_helpers import is_fitted
from kicad_core.netnames import net_leaf

GND, POS, NEG = "ground", "positive", "negative"

_COIL_WORD = re.compile(r"(?<![A-Z])(?:MOTOR|HORN|SOLENOID|VALVE|PUMP|FAN|RELAY|COIL|INJECTOR|VIBRATOR)\d*(?![A-Z])")
_COIL_PART = re.compile(r"motor(?!ola)|solenoid|(?<![a-z])fan(?![a-z])", re.I)
_BYPASSED = ("inductor", "ferrite_bead", "fuse", "filter", "diode")
_USB_DEVICE = re.compile(r"USB[-_ ]?(?:B|MINI|MICRO)|(?:MICRO|MINI)[-_ ]?USB", re.I)
_SWITCH_PIN = re.compile(r"(?:SW|LX|PH|PHASE)\d*")
_INPUT_PIN = re.compile(r"P?V?IN[A-Z]?\d*|VI|VBUS|USB\w*|VCC|VDD")
_OUTPUT_PIN = re.compile(r"P?V?OUT[A-Z]?\d*|VO|OUTPUT")
_MODULE = re.compile(r"xiao|pico(?!f)|(?<![a-z])nano|super[-_ ]?mini|d1[-_ ]?mini|pro[-_ ]?micro|teensy|feather|dev[-_ ]?kit|nodemcu|qt[-_ ]?py|stamp|nice!?nano", re.I)
_SUPPLY_PIN = re.compile(r"\+?(?:3V3|3\.3V|5V|5V0|VIN|VCC|VDD|VBAT|BAT\+?|VSYS|VBUS|RAW|V\+)(?:_?(?:OUT|IN))?")
_SERIES_PAIR = re.compile(r"(?<![A-Z0-9])(?:BAV99|BAT54S|BAS40-?04|BAS70-?04|BAR43S)(?!\d)", re.I)
_LEG = re.compile(r"([EBCGDS])(\d?)")


def _plain(name):
    return re.sub(r"[~{}\s]", "", str(name or "")).upper()


def _legs(w, comp):
    """[(control net, low side net, load net)] for each N-type transistor in a part."""
    text = f"{comp.get('value')} {comp.get('lib_id')} {comp.get('description')}"
    if re.search(r"PNP|P[-_ ]?MOS|P[-_ ]?CH|PMOS|_P_|-P-", text, re.I):
        return []
    found = {}
    for name, net in w.pins(comp["reference"]).values():
        for part in _plain(name).split("/"):
            if m := _LEG.fullmatch(part):
                found.setdefault(m[2], {})[{"G": "B", "D": "C", "S": "E"}.get(m[1], m[1])] = net
    return [(f["B"], f["E"], f["C"]) for f in found.values() if len(f) == 3 and all(f.values())]


def check_coil_diodes(ctx, w):
    from gate_checks import _finding, _label, _name
    out, seen = [], set()
    for comp in ctx.components:
        if comp["type"] != "transistor" or not is_fitted(comp):
            continue
        for _, low, load in _legs(w, comp):
            if load in seen or w.level(low) != GND or w.level(load):
                continue
            seen.add(load)
            parts = [c for c, _, _ in w.on(load)]
            # a second transistor to the supply is a half bridge: its own diode carries the current
            if re.search(r"IGN|SPARK", net_leaf(load).upper()) or re.search(r"IGBT", str(comp.get("value")), re.I):
                continue                                                # an ignition coil has to reach a high voltage: a diode would spoil it
            if any(c["type"] == "diode" for c in parts) or any(
                    c["type"] == "transistor" and any(w.level(n) == POS for _, n in w.pins(c["reference"]).values()) for c in parts):
                continue
            # a fan with three or four wires has its own electronics
            coil = next((c for c in parts if c["type"] != "transistor" and not (len(w.pins(c["reference"])) > 2 and re.search(r"fan", str(c.get("value")), re.I)) and len(w.pins(c["reference"])) >= 2 and (c["type"] == "relay" or _COIL_PART.search(f"{c.get('lib_id')} {c.get('value')}"))
                         and any(w.level(n) == POS for _, n in w.pins(c["reference"]).values())), None)
            plug = next((c for c in parts if c["type"] == "connector"), None) if _COIL_WORD.search(net_leaf(load).upper()) else None
            if not coil and not plug:
                continue
            what = _label(coil) if coil else f"the load on {plug['reference']} ({_name(load)})"
            others = [(coil or plug)["reference"]]
            out.append(_finding(ctx, "HP-009", comp, f"no diode across {what}, which {_label(comp)} switches",
                                "When the transistor switches off, the current in a coil goes on and drives the voltage up until something breaks down, most often the transistor.",
                                f"Add a diode across the coil, with its cathode on the supply and its anode on {_name(load)}, or fit it at the motor.", [load], bool(coil) and coil["type"] != "connector",
                                "The transistor can fail after some time", others, "warning"))
    return out


def check_bridged_parts(ctx, w):
    from gate_checks import _finding, _label
    links, out = {}, []
    for c in ctx.components:
        if c["type"] == "resistor" and is_fitted(c) and ctx.parsed_values.get(c["reference"]) == 0 and len(w.pins(c["reference"])) == 2:
            a, b = ctx.get_two_pin_nets(c["reference"])
            if a and b and a != b:
                links.setdefault(frozenset((a, b)), []).append(c["reference"])
    for comp in ctx.components if links else ():
        if comp["type"] not in _BYPASSED or not is_fitted(comp) or comp.get("in_bom") is False:      # not in the parts list: the link takes its place
            continue
        nets = {n for _, n in w.pins(comp["reference"]).values() if n}
        pairs = [pair for pair in links if pair <= nets]
        over = sorted(r for pair in pairs for r in links[pair])
        # a part with several windings or diodes: each of its nets has to be in a bridge, for one link can also join two of them on purpose
        if over and len(w.pins(comp["reference"])) == 2 or len(pairs) > 1 and frozenset().union(*pairs) == nets and 2 * len(pairs) == len(nets):
            many = len(over) > 1
            out.append(_finding(ctx, "SP-002", comp, f"{' and '.join(over)} (0 Ω) bridge{'' if many else 's'} {_label(comp)}, which then does nothing",
                                "A resistor of 0 Ω joins the same nets as the part, so the current goes around it.",
                                f"Mark {' and '.join(over)} as not fitted, or leave {comp['reference']} out.", sorted(nets), True, "The part has no effect", over, "warning"))
    return out


def _takes_usb_power(ctx, w, comp):
    if comp["type"] != "connector" or not is_fitted(comp):
        return False
    pins = w.pins(comp["reference"]).values()
    for name, net in pins:
        if re.fullmatch(r"CC[12]?", _plain(name)) and net:
            if any(c["type"] == "resistor" and 4000 <= (ctx.parsed_values.get(c["reference"]) or 0) <= 6500 and w.level(w.far(c["reference"], net)) == GND for c, _, _ in w.on(net, comp["reference"])):
                return True
    return bool(_USB_DEVICE.search(f"{comp.get('lib_id')} {comp.get('value')} {comp.get('footprint')}")) and any(_plain(n) in ("VBUS", "D+", "D-") for n, _ in pins)


def check_usb_backfeed(ctx, w):
    from gate_checks import _finding, _label, _name
    out, seen = [], set()
    for plug in ctx.components:
        if not _takes_usb_power(ctx, w, plug):
            continue
        for net in {n for name, n in w.pins(plug["reference"]).values() if _plain(name) in ("VBUS", "VCC", "+5V") and n and w.level(n) != GND} - seen:
            seen.add(net)
            makers = [(c, pin, None) for c, pin, kind in w.on(net) if c["type"] == "ic" and _OUTPUT_PIN.fullmatch(_plain(pin))]
            for coil, _, _ in w.on(net):
                far = w.far(coil["reference"], net) if coil["type"] == "inductor" and len(w.pins(coil["reference"])) == 2 else None
                makers += [(c, pin, coil) for c, pin, _ in (w.on(far) if far else ()) if c["type"] == "ic" and _SWITCH_PIN.fullmatch(_plain(pin))]
            for chip, pin, coil in makers:
                inputs = [n for name, n in w.pins(chip["reference"]).values() if _INPUT_PIN.fullmatch(_plain(name)) and n]
                if net in inputs or not inputs or all(w.level(n) == GND for n in inputs) or _MODULE.search(f"{chip.get('value')} {chip.get('lib_id')}"):
                    continue                                            # a boost converter that runs from VBUS, or a module with a USB socket of its own
                out.append(_finding(ctx, "PW-012", chip, f"the output of {_label(chip)} is joined to VBUS of {plug['reference']} ({_name(net)})",
                                    f"{plug['reference']} takes power from a computer or charger. With both connected, the converter and the USB source feed one net, and the board pushes current back into the USB port.",
                                    "Put a diode, a power switch or a power multiplexer between the two supplies.", [net], False, "The USB port or the converter can be damaged",
                                    [plug["reference"], *([coil["reference"]] if coil else [])]))
                break
    return out


_ISOLATOR = re.compile(r"ISO|ADUM|SI8\d|MAX149|ACS7|AMC1|HCPL|TLP|(?:EL|PC|LTV)-?8\d\d|ADM2[46]|opto|\d{4}[ST]?[-_]?1W|B\d{4}|TMR|TMA|TME|MGJ|NME|UCC2\d|1ED|2ED|RECOM|TRACO|LTM28|ACPL|6N13|HMC", re.I)
_GROUND_PIN = re.compile(r"[ADPS]?GND[ADPS]?|VSS[AD]?|(?:THERMAL_?)?PAD|EP|E?PAD")
_JOINS = ("resistor", "inductor", "ferrite_bead", "net_tie", "jumper", "fuse", "switch", "diode")


def check_split_grounds(ctx, w):
    from gate_checks import _finding, _label, _name
    root = {}

    def top(n):
        while root.setdefault(n, n) != n:
            n = root[n]
        return n
    for c in ctx.components:
        # fitted or not: whoever drew a link knows about the two grounds. A module joins its ground pins itself
        if c["type"] in _JOINS or _MODULE.search(f"{c.get('value')} {_symbol(c)}"):
            nets = [n for _, n in w.pins(c["reference"]).values() if n and w.level(n) == GND]
            for n in nets[1:]:
                root[top(n)] = top(nets[0])
    out, seen = [], set()
    for comp in _each(ctx, "ic"):
        if _ISOLATOR.search(f"{comp.get('value')} {comp.get('lib_id')} {comp.get('description')}"):
            continue
        groups = {}
        for num, (name, net) in w.pins(comp["reference"]).items():
            # a net called VSS can be a negative supply
            if net and w.level(net) == GND and _GROUND_PIN.fullmatch(_plain(name)) and re.search(r"GND|GROUND|^0V", net_leaf(net).upper()):
                groups.setdefault(top(net), {}).setdefault(net, f"{num} ({name})")
        if len(groups) != 2:
            continue
        (a, b) = (next(iter(g.items())) for g in groups.values())
        key = frozenset((a[0], b[0]))
        if key in seen:
            continue
        seen.add(key)
        out.append(_finding(ctx, "NT-007", comp, f"{_name(a[0])} and {_name(b[0])} are never joined, and {_label(comp)} uses both",
                            f"Pin {a[1]} is on {_name(a[0])} and pin {b[1]} on {_name(b[0])}. No net tie, resistor, bead or jumper joins them, so the currents of one have no way back.",
                            "Join the two grounds at one place, usually below this chip, or use one ground net.", sorted(key), False, "The circuit on one of the grounds does not work", severity="error"))
    return out


def check_divider_over_supply(ctx, w):
    from gate_checks import _finding, _has_gpio, _label, _name, _named_volts
    out = []
    for chip in _each(ctx, "ic"):
        ref = chip["reference"]
        volts = [v[1] for name, n in w.pins(ref).values() if n and w.level(n) == POS and (v := _named_volts(w, n))]
        if not volts or max(volts) > 3.7 or not _has_gpio(w, chip):
            continue
        for num, (name, net) in w.pins(ref).items():
            if not net or w.level(net) or re.search(r"FB|BUS", _plain(name)):
                continue
            ends = [(c["reference"], ctx.parsed_values.get(c["reference"]), w.far(c["reference"], net)) for c, _, _ in w.on(net, ref) if c["type"] == "resistor" and len(w.pins(c["reference"])) == 2]
            down, up = [e for e in ends if w.level(e[2]) == GND], [e for e in ends if w.level(e[2]) == POS]
            if len(ends) != 2 or len(down) != 1 or len(up) != 1 or not down[0][1] or not up[0][1] or any(c["type"] in ("diode", "transistor") for c, _, _ in w.on(net, ref)):
                continue
            source = _named_volts(w, up[0][2])
            got = source[1] * down[0][1] / (down[0][1] + up[0][1]) if source else 0
            if got > max(volts) + 0.3:
                out.append(_finding(ctx, "PW-014", chip, f"{up[0][0]} and {down[0][0]} give {got:.1f} V at pin {num} ({name}) of {_label(chip)}, which runs from {max(volts):g} V",
                                    f"The divider hangs on {_name(up[0][2])} ({source[1]:g} V). Most pins take at most 0.3 V more than the chip's supply.",
                                    f"Lower {down[0][0]} or raise {up[0][0]}, so that the pin gets no more than {max(volts):g} V.", [net, up[0][2]], False, "The pin can be damaged", [up[0][0], down[0][0]], "warning"))
    return out


def _symbol(comp):
    return str(comp.get("lib_id") or "").rpartition(":")[2]


def check_module_without_supply(ctx, w):
    from gate_checks import _finding, _label
    out, supplied = [], None
    for comp in ctx.components:
        if comp["type"] not in ("ic", "connector") or not is_fitted(comp) or not _MODULE.search(f"{comp.get('value')} {_symbol(comp)}"):
            continue
        ref, pins = comp["reference"], w.pins(comp["reference"])
        busy = {num for num, (_, net) in pins.items() if net and w.on(net, ref)}
        supplies = {num: name for num, (name, _) in pins.items() if _SUPPLY_PIN.fullmatch(_plain(name))}
        grounded = any(w.level(net) == GND for num, (_, net) in pins.items() if num in busy)
        if not supplies or set(supplies) & busy or not grounded or len(busy) < 4:
            continue
        if supplied is None:
            supplied = any(w.level(net) == POS and any(c["type"] in ("connector", "battery") for c, _, _ in w.on(net)) for net in ctx.nets)
        if supplied:
            listed = ", ".join(dict.fromkeys(re.sub(r"[~{}]", "", n) for n in supplies.values()))
            out.append(_finding(ctx, "PW-013", comp, f"{_label(comp)} gets no supply from this board: {listed} connect{'s' * (len(supplies) == 1)} to nothing",
                                "The board has a supply, but it does not reach this module. The module runs only while a cable is in its own USB socket.",
                                f"Connect the board's supply to the right supply pin of {ref}.", [pins[n][1] for n in supplies], False, "The board does not start on its own supply", severity="warning"))
    return out


def _each(ctx, kind):
    """Each fitted part of this type once: a part with several units is several entries."""
    seen = set()
    for comp in ctx.components:
        if comp["type"] == kind and comp["reference"] not in seen and is_fitted(comp):
            seen.add(comp["reference"])
            yield comp


def check_auto_reset(ctx, w):
    """Espressif's circuit has two NPN transistors: base of one on DTR and its emitter on RTS, and the other way round. DTR and RTS rest high, so with
    the emitter on ground the transistor is on all the time and holds EN or GPIO0 low (ESP32 DevKitC schematic; ESP32 hardware design guidelines)."""
    from gate_checks import _finding, _label
    out = []
    for comp in _each(ctx, "transistor"):
        held = {}
        for base, low, load in _legs(w, comp):
            if w.level(low) != GND:
                continue
            lines = [base, *(w.far(c["reference"], base) for c, _, _ in w.on(base, comp["reference"]) if c["type"] == "resistor" and len(w.pins(c["reference"])) == 2)]
            line = next((_plain(pin) for n in lines if n and not w.level(n) for c, pin, _ in w.on(n, comp["reference"]) if c["type"] == "ic" and re.fullmatch(r"(?:DTR|RTS)\d?#?", _plain(pin))), None)
            pin = next((_plain(p) for c, p, _ in w.on(load, comp["reference"]) if c["type"] == "ic" and re.search(r"(?<![A-Z])(?:EN|CHIP_?PU|(?:GP)?IO0)(?![A-Z0-9])", _plain(p))
                        and re.search(r"ESP|WROOM|WROVER", f"{c.get('value')} {c.get('lib_id')}", re.I)), None)
            if line and pin:
                held[load] = (line, pin.split("/")[0])
        if held:
            said = " and ".join(f"{line} holds {pin} low" for line, pin in held.values())
            out.append(_finding(ctx, "XP-008", comp, f"the auto-reset transistor {_label(comp)} has its emitter on ground, so {said} whenever the line is idle",
                                "DTR and RTS rest high. In Espressif's circuit each emitter goes to the other line, so that both transistors are off when both lines are at the same level.",
                                "Connect the emitter of the transistor on DTR to RTS, and the emitter of the one on RTS to DTR.", list(held), False, "The ESP does not start while the USB bridge is powered", severity="error"))
    return out


def check_series_pairs(ctx, w):
    """BAV99, BAT54S, BAS40-04 in SOT-23 and SOT-323: pin 1 is an anode, pin 2 a cathode, pin 3 the middle (Nexperia and onsemi data sheets, pinning tables)."""
    from gate_checks import _finding, _label, _name
    out = []
    for comp in _each(ctx, "diode"):
        if not _SERIES_PAIR.search(f"{comp.get('value')} {comp.get('mpn')}"):
            continue
        nets = {num: net for num, (_, net) in w.pins(comp["reference"]).items()}
        if set(nets) != {"1", "2", "3"} or not all(nets.values()) or not w.level(nets["3"]):
            continue
        for end, other in (("2", "1"), ("1", "2")):
            if not w.level(nets[end]) and w.level(nets[other]) and nets[other] != nets["3"]:
                out.append(_finding(ctx, "PO-008", comp, f"{_label(comp)} has its middle pin 3 on {_name(nets['3'])} and the signal {_name(nets[end])} on pin {end}",
                                    "The two diodes of this part sit one after the other, and pin 3 is the point between them. A clamp needs the signal there, pin 1 on the lower supply and pin 2 on the higher one.",
                                    f"Exchange pin 3 and pin {end} of {comp['reference']}.", [nets[end], nets["3"]], False, "One diode conducts all the time and pulls the signal to the supply", severity="error"))
    return out


COMMON_MISTAKES = (check_coil_diodes, check_bridged_parts, check_usb_backfeed, check_module_without_supply, check_auto_reset, check_series_pairs, check_split_grounds,
                   check_divider_over_supply)
