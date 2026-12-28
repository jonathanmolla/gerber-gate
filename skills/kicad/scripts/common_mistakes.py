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
# motors, and buzzers that are a bare coil by their part number (CUI CMT, CEM and CSS, MLT-8530). A plain "buzzer" is often a piezo, and an active one (TMB12A05) has its own electronics
_COIL_PART = re.compile(r"motor(?!ola)|solenoid|(?<![a-z])fan(?![a-z])|(?<![A-Z0-9])(?:MLT-?\d{4}|C[ME][TM]-?\d{3,4}|CSS-?\d)|magnetic.*buzzer|buzzer.*magnetic", re.I)
# the signal that tells a motor or fan what to do, not the wire to its coil
_CONTROL_WORD = re.compile(r"(?<![A-Z])(?:PWM|N?EN|ENABLE|IN|CTRL|CTL|CONTROL|SIG|SIGNAL|TACHO?|SENSE|DIR|STEP|FAULT|CMD|TRIG|FG|RD|SPEED|STATUS)\d*(?![A-Z])")
_P_TYPE = re.compile(r"PNP|P[-_ ]?MOS|P[-_ ]?CH|PMOS|_P_|-P-|(?<![A-Z0-9])(?:AO3401|AO3407|AO3415|AO4407|SI2301|SI2305|SI2307|SI4435|IRLML640[12]|IRLML2246|IRLML2244|IRLML5203|IRF9\d|IRF4905|DMG2305|DMG2301|DMG3415|DMP\d|FDN340|FDN304|NDP6020|FQP27P|BSS84|S8550|SS8550|2N3906|MMBT3906|BC557|BC327|BC807|BC857|TIP42|TIP32|TIP12[567]|FMMT717|SI7\d\dP)", re.I)
_ZENER = re.compile(r"zener|tvs|(?<![A-Z0-9])(?:BZ[XTVG]\d|1N47\d\d|1N5[23]\d\d|MMSZ|SM[ABCF]\d*J|P6KE|P4SMA|1\.5KE|PESD|ESD)", re.I)
# transistors with a clamp and current limit of their own (Diodes ZXMS and BSP75, Infineon BTS and BSP7x, ST VN, onsemi NCV84, Infineon IPS)
_SELF_PROTECTED = re.compile(r"(?<![A-Z0-9])(?:BSP7[5-8]|BTS\d|ITS\d|ZXMS\d|VN[DNSLP]\d|NCV84\d|NCV83\d|IPS\d{4}|AUIPS)", re.I)
_RELAY_WITH_DIODE = re.compile(r"(?:SIL|DIP|MS|BE)\d\d-\d[ABC]\d\d-\d\d[DE]|(?:with|w/|built-?in|internal) ?(?:flyback |freewheel(?:ing)? )?diode", re.I)
_DARLINGTONS = re.compile(r"(?<![A-Z0-9])(?:U[LD][NQ]2[08]\d\d|MC141[1236]|TPL7407|TBD62[03]8\d)", re.I)
_BYPASSED = ("inductor", "ferrite_bead", "fuse", "filter", "diode", "led")
_USB_DEVICE = re.compile(r"USB[-_ ]?(?:B|MINI|MICRO)|(?:MICRO|MINI)[-_ ]?USB", re.I)
_SWITCH_PIN = re.compile(r"(?:SW|LX|PH|PHASE)\d*")
_SWITCH_OR_OUT = re.compile(r"(?:SW|LX|PH|PHASE|V?OUT|OUTPUT)\d*")        # KiCad's LM2596 calls its switch pin OUT
_INPUT_PIN = re.compile(r"P?V?IN[A-Z]?\d*\+?|VI|VBUS|USB\w*|VCC|VDD")
_OUTPUT_PIN = re.compile(r"P?V?OUT[A-Z]?\d*\+?|VO|OUTPUT")
_MODULE = re.compile(r"xiao|pico(?!f)|(?<![a-z])nano|super[-_ ]?mini|d1[-_ ]?mini|pro[-_ ]?micro|teensy|feather|dev[-_ ]?kit|nodemcu|qt[-_ ]?py|stamp|nice!?nano", re.I)
_SUPPLY_PIN = re.compile(r"\+?(?:3V3|3\.3V|5V|5V0|VIN|VCC|VDD|VBAT|BAT\+?|VSYS|VBUS|RAW|V\+)(?:_?(?:OUT|IN))?")
_IO_PIN = re.compile(r"(?<![A-Z])(?:GP|GPIO|IO|P[A-D]|A|D|EN|RUN|N?RST|N?RESET|BOOT|[AI]O?REF|AREF|VREF|3V3_?EN)_?\d*(?![A-Z0-9])")
_SERIES_PAIR = re.compile(r"(?<![A-Z0-9])(?:BAV99|BAV199|MMBD7000|BAT54S|BAS40-?04|BAS70-?04|BAR43S)(?!\d)", re.I)
_LEG = re.compile(r"([EBCGDS])(\d?)")


def _plain(name):
    return re.sub(r"[~{}\s]", "", str(name or "")).upper()


def _legs(w, comp, p_type=False):
    """[(control net, net of the source or emitter, load net)] for each N-type transistor in a part, or each P-type one."""
    text = f"{comp.get('value')} {comp.get('lib_id')} {comp.get('description')}"
    if bool(_P_TYPE.search(text)) != p_type:
        return []
    found = {}
    for name, net in w.pins(comp["reference"]).values():
        for part in _plain(name).split("/"):
            if m := _LEG.fullmatch(part):
                found.setdefault(m[2], {})[{"G": "B", "D": "C", "S": "E"}.get(m[1], m[1])] = net
    return [(f["B"], f["E"], f["C"]) for f in found.values() if len(f) == 3 and all(f.values())]


def _two_ends(w, comp):
    return len(w.pins(comp["reference"])) == 2


def _on_rail(ctx, w, net, rail):
    """The net is the rail, or reaches it through a resistor that measures the current."""
    return w.level(net) == rail or any(c["type"] == "resistor" and _two_ends(w, c) and (ctx.parsed_values.get(c["reference"]) or 99) <= 1 and w.level(w.far(c["reference"], net)) == rail for c, _, _ in w.on(net))


def _clamped(ctx, w, net, rail):
    """Something on the net takes the voltage peak. A plain diode does that only when it goes to the other side of the supply, not back to the rail of the transistor."""
    for c, _, _ in w.on(net):
        text = f"{c.get('value')} {c.get('lib_id')} {c.get('description')}"
        if c["type"] == "varistor" or c["type"] == "diode" and (not _two_ends(w, c) or w.level(w.far(c["reference"], net)) != rail or _ZENER.search(text)):
            return True
        if c["type"] == "transistor" and any(w.level(n) not in (None, rail) for _, n in w.pins(c["reference"]).values()):
            return True                                                 # a half bridge: its own diode carries the current
        if c["type"] == "relay" and _RELAY_WITH_DIODE.search(text):
            return True
    return False


def _coil_on(ctx, w, net, rail):
    """The relay, motor or buzzer between the net and the other side of the supply."""
    for c, pin, _ in w.on(net):
        pins, text = w.pins(c["reference"]), f"{c.get('lib_id')} {c.get('value')}"
        if c["type"] == "transistor" or len(pins) < 2 or not (c["type"] == "relay" or _COIL_PART.search(text)) or len(pins) > 2 and re.search(r"fan", str(c.get("value")), re.I):
            continue                                                    # a fan with three or four wires has its own electronics
        others = [(name, n) for name, n in pins.values() if n and n != net]
        if any(w.level(n) not in (None, rail) for _, n in others):
            return c
        other = others[0][1] if len(pins) == 2 and others else next((n for name, n in others if {_plain(name), _plain(pin)} == {"A1", "A2"}), None)
        if other and rail == GND and not w.level(other) and w.fed_from_outside(other):
            return c                                                    # a supply whose name does not say so
    return None


def check_coil_diodes(ctx, w):
    from gate_checks import _finding, _label, _name
    out, seen = [], set()
    for comp in ctx.components:
        if comp["type"] != "transistor" or not is_fitted(comp) or _SELF_PROTECTED.search(f"{comp.get('value')} {comp.get('mpn')}"):
            continue
        for rail, legs in ((GND, _legs(w, comp)), (POS, _legs(w, comp, True))):
            for _, low, load in legs:
                if load in seen or w.level(load) or not _on_rail(ctx, w, low, rail):
                    continue
                seen.add(load)
                leaf = net_leaf(load).upper()
                if re.search(r"IGN|SPARK", leaf) or re.search(r"IGBT", str(comp.get("value")), re.I) or _clamped(ctx, w, load, rail):
                    continue                                            # an ignition coil has to reach a high voltage: a diode would spoil it
                coil = _coil_on(ctx, w, load, rail)
                plug = next((c for c, _, _ in w.on(load) if c["type"] == "connector"), None) if _COIL_WORD.search(leaf) and not _CONTROL_WORD.search(leaf) else None
                if plug and any(c["type"] == "resistor" and _two_ends(w, c) and w.level(w.far(c["reference"], load)) not in (None, rail) for c, _, _ in w.on(load)):
                    plug = None                                         # with a pull-up it is a signal
                if not coil and not plug:
                    continue
                what = _label(coil) if coil else f"the load on {plug['reference']} ({_name(load)})"
                ends = f"its cathode on the supply and its anode on {_name(load)}" if rail == GND else f"its cathode on {_name(load)} and its anode on ground"
                out.append(_finding(ctx, "HP-009", comp, f"no diode across {what}, which {_label(comp)} switches",
                                    "When the transistor switches off, the current in a coil goes on and drives the voltage up until something breaks down, most often the transistor.",
                                    f"Add a diode across the coil, with {ends}, or fit it at the motor.", [load], bool(coil) and coil["type"] != "connector",
                                    "The transistor can fail after some time", [(coil or plug)["reference"]], "warning"))
    return out + _open_common(ctx, w)


def _coil_plug(w, net):
    """A plug whose net or value says that a coil is connected there."""
    leaf = net_leaf(net).upper()
    return next((c for c, _, _ in w.on(net) if c["type"] == "connector" and not _CONTROL_WORD.search(leaf)
                 and (_COIL_WORD.search(leaf) or re.search(r"STEPPER|28BYJ|SOLENOID|RELAY|MOTOR(?!OLA)", str(c.get("value")).upper()))), None)


def _open_common(ctx, w):
    """A ULN2003 and its relatives have the diodes inside, but only the COM pin connects them to the supply (TI ULN2003A data sheet, section 7.3)."""
    from gate_checks import _finding, _label
    out = []
    for comp in _each(ctx, "ic"):
        if not _DARLINGTONS.search(f"{comp.get('value')} {comp.get('mpn')} {comp.get('lib_id')}"):
            continue
        ref, pins = comp["reference"], w.pins(comp["reference"])
        common = [n for name, n in pins.values() if _plain(name) in ("COM", "COMMON", "CDCLAMP")]
        if not common or any(n and w.level(n) != GND and w.on(n, ref) for n in common):
            continue
        coils = []
        for name, n in pins.values():
            if n and not w.level(n) and not re.search(r"IN?\d|\dB|^B\d", _plain(name)) and not _clamped(ctx, w, n, GND) and (c := _coil_on(ctx, w, n, GND) or _coil_plug(w, n)):
                coils.append((c, n))
        if coils:
            out.append(_finding(ctx, "HP-009", comp, f"the COM pin of {_label(comp)} is not on the supply, so nothing takes the current of {', '.join(sorted({c['reference'] for c, _ in coils}))} when it switches off",
                                "The diodes inside this driver end at COM. They work only when COM is on the supply of the coils.", f"Connect COM of {ref} to the supply of the coils.",
                                [n for _, n in coils], True, "The driver can fail after some time", sorted({c["reference"] for c, _ in coils}), "warning"))
    return out


def check_bridged_parts(ctx, w):
    from gate_checks import _finding, _label
    links, ties, out = {}, {}, []
    for c in ctx.components:
        if c["type"] == "resistor" and is_fitted(c) and ctx.parsed_values.get(c["reference"]) == 0 and len(w.pins(c["reference"])) == 2:
            a, b = ctx.get_two_pin_nets(c["reference"])
            if a and b and a != b:
                links.setdefault(frozenset((a, b)), []).append(c["reference"])
        elif c["type"] == "net_tie" and is_fitted(c) and len(nets := {n for _, n in w.pins(c["reference"]).values() if n}) == 2:
            ties.setdefault(frozenset(nets), []).append(c["reference"])
    for comp in ctx.components if ties else ():
        nets = frozenset(n for _, n in w.pins(comp["reference"]).values() if n)
        if comp["type"] in ("ferrite_bead", "inductor") and is_fitted(comp) and _two_ends(w, comp) and nets in ties:
            out.append(_finding(ctx, "SP-002", comp, f"{' and '.join(ties[nets])} (net tie) bridges {_label(comp)}, which then does nothing", "A net tie is plain copper between the same two nets, so the current goes around the part.",
                                f"Leave out {comp['reference']} or the net tie.", sorted(nets), True, "The part has no effect", ties[nets], "warning"))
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

    def joined(net):
        """The net and those behind a fuse, bead or 0 Ω: none of them stops a current that flows back."""
        nets = [net]
        for n in nets:
            for c, _, _ in w.on(n) if len(nets) < 8 else ():
                if _two_ends(w, c) and (c["type"] in ("fuse", "ferrite_bead", "net_tie") or c["type"] == "resistor" and (ohms := ctx.parsed_values.get(c["reference"])) is not None and ohms <= 0.1):
                    if (far := w.far(c["reference"], n)) and far not in nets and w.level(far) != GND:
                        nets.append(far)
        return nets
    out, seen = [], set()
    for plug in ctx.components:
        if not _takes_usb_power(ctx, w, plug):
            continue
        for net in {n for name, n in w.pins(plug["reference"]).values() if _plain(name) in ("VBUS", "VCC", "+5V") and n and w.level(n) != GND} - seen:
            seen.add(net)
            group = joined(net)
            seen.update(group)
            makers = [(c, pin, None, n) for n in group for c, pin, _ in w.on(n) if c["type"] in ("ic", "module", "other") and _OUTPUT_PIN.fullmatch(_plain(pin))]
            for n in group:
                for part, _, _ in w.on(n):
                    if not _two_ends(w, part) or part["type"] not in ("inductor", "diode"):
                        continue
                    far = w.far(part["reference"], n)
                    coil = part["type"] == "inductor" or any(c["type"] == "inductor" for c, _, _ in (w.on(far) if far else ()))      # a boost converter ends in a diode, with its coil before it
                    makers += [(c, pin, part, n) for c, pin, _ in (w.on(far) if far and coil else ()) if c["type"] == "ic" and (_SWITCH_PIN if part["type"] == "diode" else _SWITCH_OR_OUT).fullmatch(_plain(pin))]
            for chip, pin, coil, at in makers:
                inputs = [n for name, n in w.pins(chip["reference"]).values() if _INPUT_PIN.fullmatch(_plain(name)) and n]
                if set(group) & set(inputs) or not inputs or all(w.level(n) == GND for n in inputs) or _MODULE.search(f"{chip.get('value')} {chip.get('lib_id')}"):
                    continue                                            # a boost converter that runs from VBUS, or a module with a USB socket of its own
                through = "" if at == net else f", through {_name(at)} and nothing that blocks a current,"
                out.append(_finding(ctx, "PW-012", chip, f"the output of {_label(chip)} is joined{through} to VBUS of {plug['reference']} ({_name(net)})",
                                    f"{plug['reference']} takes power from a computer or charger. With both connected, the converter and the USB source feed one net, and the board pushes current back into the USB port.",
                                    "Put a diode, a power switch or a power multiplexer between the two supplies.", [net], False, "The USB port or the converter can be damaged",
                                    [plug["reference"], *([coil["reference"]] if coil else [])]))
                break
    return out


_ISOLATOR = re.compile(r"ISO|ADUM|SI8\d|MAX149|ACS7|AMC1|HCPL|TLP|(?:EL|PC|LTV)-?8\d\d|ADM2[46]|opto|\d{4}[ST]?[-_]?1W|(?<![A-Z])B\d{4}|TMR|TMA|TME|MGJ|NME|UCC2\d|1ED|2ED|RECOM|TRACO|LTM28|ACPL|6N13|HMC", re.I)
_GROUND_PIN = re.compile(r"[ADPS]GND\d*|GND[ADPS]?\d*|VSS[AD]?|(?:THERMAL_?)?PAD|EP|E?PAD")
_JOINS = ("resistor", "inductor", "ferrite_bead", "net_tie", "jumper", "fuse", "switch", "diode")


def _meet_outside(w, grounds):
    """One plug carries these grounds, so the board at the other end can join them."""
    plugs = [{c["reference"] for c, _, _ in w.on(n) if c["type"] == "connector"} for n in grounds]
    return bool(set.intersection(*plugs))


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
        else:
            nets = []
        # the way through a shunt or through the transistors that switch the ground of a battery
        low = _two_ends(w, c) and (c["type"] in ("net_tie", "ferrite_bead", "fuse") or c["type"] == "resistor" and (ctx.parsed_values.get(c["reference"]) or 0) <= 1)
        if low or c["type"] == "transistor":
            nets += [n for name, n in w.pins(c["reference"]).values() if n and w.level(n) != POS and (low or re.fullmatch(r"[SDEC]\d?|DRAIN|SOURCE", _plain(name)))]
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
        # GND1 and GND2 are the two sides of a part that keeps them apart
        if len(groups) < 2 or {"GND1", "GND2"} <= {_plain(at.partition("(")[2].rstrip(")")) for g in groups.values() for at in g.values()}:
            continue
        a, b, *more = (next(iter(g.items())) for g in groups.values())
        key = frozenset(n for n, _ in (a, b, *more))
        if key in seen or _meet_outside(w, key):
            continue
        seen.add(key)
        others = "".join(f", and pin {at} on {_name(n)}" for n, at in more)
        out.append(_finding(ctx, "NT-007", comp, f"{_name(a[0])} and {_name(b[0])} are never joined, and {_label(comp)} uses both",
                            f"Pin {a[1]} is on {_name(a[0])} and pin {b[1]} on {_name(b[0])}{others}. No net tie, resistor, bead or jumper joins them, so the currents of one have no way back.",
                            "Join the two grounds at one place, usually below this chip, or use one ground net.", sorted(key), False, "The circuit on one of the grounds does not work", severity="error"))
    return out


def _pin_supply(w, chip):
    """The voltage of a processor's pins: 3.3 V for the kinds that have no other, else its highest named supply. None when that is not certain."""
    from gate_checks import _named_volts
    from pin_sheets import _THREE_VOLTS
    # VIN and RAW feed the regulator of a module, not its pins
    rails = [_named_volts(w, n) for name, n in w.pins(chip["reference"]).values() if n and w.level(n) == POS and _plain(name) not in ("VIN", "RAW")]
    known = [v[1] for v in rails if v]
    if _THREE_VOLTS.search(f"{chip.get('value')} {chip.get('lib_id')}"):
        return max((v for v in known if 1.7 <= v <= 3.6), default=3.3)
    return max(known) if known and None not in rails and 1.7 <= max(known) <= 5.5 else None


def check_divider_over_supply(ctx, w):
    from gate_checks import _finding, _has_gpio, _label, _name, _named_volts
    out = []
    for chip in _each(ctx, "ic"):
        ref = chip["reference"]
        most = _pin_supply(w, chip) if _has_gpio(w, chip) else None
        if not most:
            continue
        for num, (name, pin_net) in w.pins(ref).items():
            if not pin_net or w.level(pin_net) or re.search(r"FB|BUS", _plain(name)):
                continue
            net, near = pin_net, [c for c, _, _ in w.on(pin_net, ref) if c["type"] not in ("capacitor", "test_point")]
            if len(near) == 1 and near[0]["type"] == "resistor" and _two_ends(w, near[0]) and (far := w.far(near[0]["reference"], pin_net)) and not w.level(far):
                net = far                                               # a filter after the divider
            ends = [(c["reference"], ctx.parsed_values.get(c["reference"]), w.far(c["reference"], net)) for c, _, _ in w.on(net, ref) if c["type"] == "resistor" and _two_ends(w, c) and w.far(c["reference"], net) != pin_net]
            down, up = [e for e in ends if w.level(e[2]) == GND], [e for e in ends if w.level(e[2]) == POS]
            if len(ends) != 2 or len(down) != 1 or len(up) != 1 or not down[0][1] or not up[0][1] or any(c["type"] in ("diode", "transistor") for n in {net, pin_net} for c, _, _ in w.on(n, ref)):
                continue
            source = _named_volts(w, up[0][2])
            got = source[1] * down[0][1] / (down[0][1] + up[0][1]) if source else 0
            if got > most + 0.3:
                out.append(_finding(ctx, "PW-014", chip, f"{up[0][0]} and {down[0][0]} give {got:.1f} V at pin {num} ({name}) of {_label(chip)}, which runs from {most:g} V",
                                    f"The divider hangs on {_name(up[0][2])} ({source[1]:g} V). Most pins take at most 0.3 V more than the chip's supply.",
                                    f"Lower {down[0][0]} or raise {up[0][0]}, so that the pin gets no more than {most:g} V.", [net, up[0][2]], False, "The pin can be damaged", [up[0][0], down[0][0]], "warning"))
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
        # any pin on a supply will do: these pins have many names (V5, VUSB, 5V/VIN)
        if not supplies or set(supplies) & busy or not grounded or len(busy) < 4 or any(w.level(net) == POS and not _IO_PIN.search(_plain(name)) for name, net in pins.values() if net):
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
            line = next((_plain(pin) for n in lines if n and not w.level(n) for c, pin, _ in w.on(n, comp["reference"]) if c["type"] == "ic" and re.fullmatch(r"(?:DTR|RTS)\d?#?", _plain(pin))), None) or next(
                (m[1] for n in lines if n and not w.level(n) and any(c["type"] == "connector" for c, _, _ in w.on(n)) and (m := re.search(r"(?<![A-Z])(DTR|RTS)(?![A-Z])", net_leaf(n).upper()))), None)      # the bridge is on another board
            pin = next((_plain(p) for c, p, _ in w.on(load, comp["reference"]) if c["type"] == "ic" and re.search(r"ESP|WROOM|WROVER", f"{c.get('value')} {c.get('lib_id')}", re.I)
                        and re.search(r"(?<![A-Z])(?:EN|CHIP_?PU|(?:GP)?IO" + ("9" if re.search(r"ESP32-?(?:C[36]|H2)", f"{c.get('value')} {c.get('lib_id')}", re.I) else "0") + r")(?![A-Z0-9])", _plain(p))), None)
            if line and pin:
                held[load] = (line, pin.split("/")[0])
        if held:
            said = " and ".join(f"{line} holds {pin} low" for line, pin in held.values())
            out.append(_finding(ctx, "XP-008", comp, f"the auto-reset transistor {_label(comp)} has its emitter on ground, so {said} whenever the line is idle",
                                "DTR and RTS rest high. In Espressif's circuit each emitter goes to the other line, so that both transistors are off when both lines are at the same level.",
                                "Connect the emitter of the transistor on DTR to RTS, and the emitter of the one on RTS to DTR.", list(held), False, "The ESP does not start while the USB bridge is powered", severity="error"))
    return out


def check_series_pairs(ctx, w):
    """BAV99, BAT54S, BAS40-04 in SOT-23 and SOT-323: pin 1 is an anode, pin 2 a cathode, pin 3 the middle (Nexperia and onsemi data sheets, pinning tables);
    the same for BAV199 (Philips 1999, page 2) and MMBD7000 (onsemi, marking diagram)."""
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
