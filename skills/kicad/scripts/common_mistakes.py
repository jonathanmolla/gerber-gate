"""Mistakes that many makers describe in their own boards, found by the wiring alone.

HP-009  a motor, relay or other coil switched by a transistor, with no diode for the current that has to go on
SP-002  a 0 Ω resistor across a coil, choke, bead, fuse or diode, which then does nothing
PW-012  the output of a converter joined straight to the VBUS of a USB socket that takes power
PW-013  a processor module whose supply pins all connect to nothing, on a board that has another supply
XP-008  an auto-reset transistor with its emitter on ground instead of on the other control line
PO-008  a double diode (BAV99, BAT54S) with the signal on an end instead of in the middle
NT-007  two grounds of one chip that nothing on the board joins
PW-014  a divider that gives a processor's pin more than the processor's supply
PW-015  a capacitor rated for less than the surge diode on its net lets through
XP-009  a fault line that several plug-in cards pull low and nothing pulls high
RV-011  a bipolar transistor that drives a load from its emitter, with a base that only gets the processor's level
SP-003  a bipolar base on a processor's pin without a resistor
PO-009  an N-channel MOSFET with its source towards the load on the plus side and a gate that cannot rise above it
XP-010  a programming header without ground
RV-012  a TL431 whose own input current moves the voltage at which it trips
RV-013  a P-channel MOSFET that a diode has to switch off, with less left at its gate than it needs
PW-016  the USB supply of a plug-in module reaches the output of the board's own converter through a diode
PW-017  a logic chip whose inputs a module drives while the module runs from its own USB and the chip has no supply
XP-011  a common-anode display on a driver for common-cathode displays, or the other way round
PO-010  a battery plug (AMASS XT30, XT60, XT90) with plus on the pad that is minus on KiCad's footprint
"""

from __future__ import annotations

import re

from detector_helpers import is_esd_array_ic, is_fitted
from kicad_core.netnames import net_leaf
from kicad_core.values import highest_rated_voltage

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
_PICO = re.compile(r"(?:raspberry ?pi|rpi|(?<![a-z])mcu_module:?)[-_ ]*(?:[a-z_]*)pico|^pico[-_ ]?(?:2|w|2w|h|wh)?(?![a-z])|rp2[03][45]0[-_ ]?pico", re.I)
_SMJ = re.compile(r"(?<![A-Z0-9])(?:SM[ABCF]J|SMAF|P6SMBJ|1\.5SMCJ|5\.0SMDJ|SMDJ|SM8S)(\d+(?:\.\d+)?)C?A(?![0-9])", re.I)
# these carry the breakdown voltage in their name, not the voltage they hold off
_KE = re.compile(r"(?<![A-Z0-9])(?:1\.5KE|P6KE|P4KE|P6SMB|1\.5SMC|P4SMA)(\d+(?:\.\d+)?)C?A(?![0-9])", re.I)
_HAS_RESISTORS = re.compile(r"(?<![A-Z0-9])(?:P?DT[ACD]\d|[LMS]*MUN[52]\d|DR[AC][2359]\d{3}|KR[AC]\d{3}|RN[12]\d{3}|BCR[1-5]\d\d|UMH\d|UMD\d|EMH\d|FJ[VX]\d|NSBC|NSVMUN|ULN2)", re.I)
_GATE_CHIP = re.compile(r"74[A-Z]{1,4}\d|SN74", re.I)
_FAULT_LINE = re.compile(r"(?:[A-Z0-9]+_)?(?:[/!]|N_?)?(?:FAULT|FLT|IRQ|ALERT|INTR?|ERR(?:OR)?)\d?(?:_?[NBL]|#)?")
_NPN = re.compile(r"NPN|(?<![A-Z0-9])(?:TIP12[012]|TIP3[13]|TIP41|2N2222|2N3904|MMBT3904|MMBT2222|BC547|BC337|BC817|BC847|S8050|SS8050|2SC\d|TIP102|BD13[579]|MPSA1[34]|MPSA42|2SD\d|D882|MMBTA|BCP5[46])", re.I)
_N_FET = re.compile(r"NMOS|N[-_ ]?MOS|N[-_ ]?CH|(?<![A-Z0-9])(?:DMG2302|DMG3414|AO3400|AO3402|SI2300|SI2302|SI2304|SI2306|SI2312|SI2318|PMV16|PMV20|PMV30|BSS138|2N7002|IRLML2502|IRLML6344|IRLML6244|IRLZ44|FDN337|DMN\d)", re.I)
_PROCESSOR = re.compile(r"ESP32|ESP8266|WROOM|STM32|ATMEGA|ATTINY|ATSAM|SAMD|RP20|RP23|NRF5|(?<![A-Z])PIC\d|ARDUINO|TEENSY|XIAO|PICO(?!F)|GD32|CH32|LPC\d|MSP430|WT0132|CH55\d|PY32|CH340|CP210\d|FT23\d|74[A-Z]{1,4}\d", re.I)
_FROM_USB = re.compile(r"\+?(?:USB_?)?(?:VBUS|VUSB|USB_?5V|5V_?USB)(?:_?IN)?|NET-\([A-Z]+\d+-VBUS\)")
_FROM_CELL = re.compile(r"\+?(?:V?BATT?(?:ERY)?|BAT_?P|LIPO|V_?CELL)\+?")
_PLUS_WIRE = re.compile(r"(?:V?_?BATT?(?:ERY)?(?:_?IN)?|PACK|B|P|V|VIN|LIPO)_?(?:\+|P|POS)|\+?V?_?BATT?(?:ERY)?(?:_?(?:IN|RAW))?|\+BATT|VIN|\+\d.*")
_MINUS_WIRE = re.compile(r"(?:V?_?BATT?(?:ERY)?(?:_?IN)?|PACK|B|P)_?(?:-|M|N|NEG)")
# drivers that source the segments and sink the digits (Etek ET6226 rev. 1.4 p. 2, Titan Micro TM1650 and TM1640, Maxim MAX7219, ams AS1107), and the TM1637 family, which does the opposite
_FOR_CATHODE = re.compile(r"(?<![A-Z0-9])(?:ET6226|TM16(?:50|40|52|38)|MAX72(?:19|21)|AS1107)", re.I)
_FOR_ANODE = re.compile(r"(?<![A-Z0-9])TM1637", re.I)
_ANODE_DISPLAY, _CATHODE_DISPLAY = (re.compile(rf"common[-_ ]?{name}|(?<![A-Z0-9])(?:{parts})", re.I) for name, parts in (("anode", r"[CSD]A\d\d-\d\d|[2-8]\d[1-6]1B[A-Z]"), ("cathode", r"[CSD]C\d\d-\d\d|[2-8]\d[1-6]1A[A-Z]")))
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
        # a Pico's VBUS pin is the 5 V of its own USB socket (Raspberry Pi Pico datasheet, 2.1 and 4.5)
        pico = plug["type"] != "connector" and is_fitted(plug) and _PICO.search(f"{plug.get('value')} {plug.get('lib_id')}")
        if not pico and not _takes_usb_power(ctx, w, plug):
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
                if chip is plug:
                    continue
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


def _small(ctx, c, most=0.5):
    ohms = ctx.parsed_values.get(c["reference"])
    return c["type"] == "resistor" and ohms is not None and ohms <= most


def _passes_supply(ctx, w, c, net):
    """The supply goes on behind this part with nearly the same voltage: a fuse, bead or 0 Ω, or a diode in its forward direction."""
    if c["type"] == "diode":
        return any(_plain(name) == "A" and n == net for name, n in w.pins(c["reference"]).values()) and not _ZENER.search(f"{c.get('value')} {c.get('lib_id')}")
    return c["type"] in ("ferrite_bead", "fuse", "net_tie") or _small(ctx, c)


def _leaf(net):
    """The last part of a net's name in capitals, without bars and spaces; {slash} is part of the name, "Net-(J1-~{INT})" is INT."""
    leaf = re.sub(r"[~\s]|\{slash\}|\{(?=\w+\})|(?<=\w)\}", "", net_leaf(net)).upper()
    m = re.fullmatch(r"NET-\([A-Z]+\d+[A-Z]?-(.+)\)", leaf)
    return m[1] if m else leaf


def check_surge_rating(ctx, w):
    """A surge diode SMxJ24A holds 24 V off and lets through 38.9 V at its full pulse: 1.62 times its number, from Littelfuse's SMAJ, SMBJ and SMCJ
    tables (SMBJ15A 24.4 V, SMBJ33A 53.3 V, SMBJ58A 93.6 V)."""
    from gate_checks import _finding, _name
    out = []
    for comp in _each(ctx, "diode"):
        name = f"{comp.get('mpn')} {comp.get('value')}"
        m, ke = _SMJ.search(name), _KE.search(name)
        m = m or ke
        ends = [n for _, n in w.pins(comp["reference"]).values()]
        if not m or len(ends) != 2 or float(m[1]) < 10 or sum(w.level(n) == GND for n in ends) != 1:
            continue
        net = next(n for n in ends if w.level(n) != GND)
        nets = [net]
        for n in nets:
            for c, _, _ in w.on(n) if len(nets) < 6 else ():
                if _two_ends(w, c) and _passes_supply(ctx, w, c, n) and (far := w.far(c["reference"], n)) and far not in nets and w.level(far) != GND:
                    nets.append(far)
        clamp = float(m[1]) * (1.39 if m is ke else 1.62)                   # 1.5KE33A: 45.7 V (Littelfuse 1.5KE and P6KE tables)
        weak = {}
        for n in nets:
            for c, _, _ in w.on(n):
                rated = highest_rated_voltage(c.get("value") or "") if c["type"] == "capacitor" and _two_ends(w, c) and w.level(w.far(c["reference"], n)) == GND else None
                if rated and rated < clamp * 0.97:
                    weak[c["reference"]] = rated
        if weak:
            low = min(weak.values())
            hard = low < float(m[1]) * (0.95 if m is ke else 1.11)                             # below the voltage at which the diode starts to conduct at all
            out.append(_finding(ctx, "PW-015", comp, f"{', '.join(sorted(weak))} on {_name(net)} {'are' if len(weak) > 1 else 'is'} rated {low:g} V, and {comp['reference']} ({m[0]}) lets surges of up to about {clamp:.0f} V through",
                                "A surge diode only holds the supply near its clamping voltage. Capacitors behind it see that voltage during the surge.",
                                f"Use capacitors for at least {clamp:.0f} V there, or a surge diode with a lower clamping voltage if the supply allows it.", [net], False, "Capacitors can fail during a surge",
                                sorted(weak), severity="warning" if hard or low < clamp * 0.95 else "info"))
    return out


def check_shared_fault_line(ctx, w):
    from gate_checks import _finding, _name
    out = []
    for net in ctx.nets:
        if not _FAULT_LINE.fullmatch(_leaf(net)) or _leaf(net).startswith("LED_") or w.level(net):
            continue
        on = w.on(net)
        plugs = {c["reference"] for c, _, _ in on if c["type"] == "connector"}
        if len(plugs) < 2:
            continue
        pulled = False
        for c, _, _ in list(on):
            if c["type"] == "resistor" and _two_ends(w, c):
                far = w.far(c["reference"], net)
                if w.level(far) == GND:
                    continue
                pulled = pulled or bool(w.level(far)) or not _small(ctx, c, 1000)      # a small one leads on to the processor
                on += [x for x in w.on(far, c["reference"]) if not w.level(far)]
                pulled = pulled or any(x["type"] == "resistor" and w.level(w.far(x["reference"], far)) in (POS, NEG) for x, _, _ in w.on(far, c["reference"]) if _two_ends(w, x))
        chips = [(c, kind) for c, _, kind in on if c["type"] in ("ic", "module") and not is_esd_array_ic(c)]
        if pulled or len(chips) != 1 or chips[0][1] in ("output", "tri_state") or not _PROCESSOR.search(f"{chips[0][0].get('value')} {chips[0][0].get('lib_id')} {chips[0][0].get('mpn')}") or _GATE_CHIP.search(str(chips[0][0].get("value"))):
            continue
        if {c["type"] for c, _, _ in on} - {"connector", "ic", "module", "test_point", "capacitor", "diode", "resistor"}:
            continue
        chips = [chips[0][0]]
        out.append(_finding(ctx, "XP-009", chips[0], f"{_name(net)} is shared by {len(plugs)} plugs and {chips[0]['reference']}, and nothing on this board pulls it high",
                            "Fault and interrupt lines that several cards share are normally open drain: each card can only pull the line low. Without a pull-up its level is undefined when no card reports a fault.",
                            f"Add a pull-up (about 10 kΩ) from {_name(net)} to the processor's supply, or switch on the processor's own pull-up in software.", [net], False, "False or missed fault signals", sorted(plugs)))
    return out


def _bipolar(comp):
    return bool(_NPN.search(f"{comp.get('value')} {comp.get('lib_id')} {comp.get('description')}")) and not _P_TYPE.search(f"{comp.get('value')} {comp.get('lib_id')}")


def _legs_by_name(w, comp):
    found = {}
    for name, net in w.pins(comp["reference"]).values():
        if (m := _LEG.fullmatch(_plain(name))) and not m[2]:
            found.setdefault(m[1], net)
    return found


def _logic_pin(ctx, w, net, ref):
    """The processor or logic chip whose signal pin is on the net."""
    return next((c for c, pin, _ in w.on(net, ref) if c["type"] in ("ic", "module") and not _SUPPLY_PIN.fullmatch(_plain(pin)) and _PROCESSOR.search(f"{c.get('value')} {c.get('lib_id')} {c.get('mpn')}")), None)


def check_bipolar_drive(ctx, w):
    from gate_checks import _finding, _label, _name
    out = []
    for comp in _each(ctx, "transistor"):
        legs = _legs_by_name(w, comp)
        if not _bipolar(comp) or not {"B", "C", "E"} <= set(legs) or not all(legs[k] for k in "BCE") or w.level(legs["B"]):
            continue
        if _HAS_RESISTORS.search(f"{comp.get('value')} {comp.get('lib_id')} {comp.get('mpn')}"):
            continue
        chip = direct = _logic_pin(ctx, w, legs["B"], comp["reference"])
        through = next((c for c, _, _ in w.on(legs["B"], comp["reference"]) if c["type"] == "resistor" and _two_ends(w, c) and not w.level(w.far(c["reference"], legs["B"]))), None)
        if not chip and through:
            chip = _logic_pin(ctx, w, w.far(through["reference"], legs["B"]), through["reference"])
        if not chip:
            continue
        if w.level(legs["C"]) == POS and not w.level(legs["E"]):
            volts = ctx.get_net_voltage(legs["C"]) if hasattr(ctx, "get_net_voltage") else None
            m = re.search(r"(\d+)V(\d?)|(\d+(?:\.\d+)?)V?$", net_leaf(legs["C"]).upper())
            volts = volts or (float(f"{m[1]}.{m[2] or 0}") if m and m[1] else float(m[3]) if m else None)
            if volts and volts >= 6.5:
                out.append(_finding(ctx, "RV-011", comp, f"{_label(comp)} gives its load from the emitter, and {chip['reference']} drives the base with 5 V or less: the load gets at most about 4 V of the {volts:g} V",
                                    "An emitter follows the base about 0.7 V lower (1.4 V for a Darlington). The rest of the supply stays across the transistor and heats it.",
                                    "Put the load between the supply and the collector with the emitter on ground, or use a P-channel MOSFET or a high-side switch.", [legs["B"], legs["E"]], False,
                                    "The load gets too little voltage and the transistor overheats", [chip["reference"]]))
        elif w.level(legs["E"]) == GND and direct:
            out.append(_finding(ctx, "SP-003", comp, f"the base of {_label(comp)} is on {chip['reference']} without a resistor",
                                "The base of a bipolar transistor is a diode to its emitter. Without a resistor it pulls the pin down to about 0.7 V (1.4 V for a Darlington) and draws all the current that the pin can give.",
                                f"Put a resistor between {_name(legs['B'])} and the base; about 1 kΩ is usual.", [legs["B"]], False, "The processor's pin is overloaded", [chip["reference"]]))
    return out


def check_battery_switch(ctx, w):
    """The usual switch between USB and a battery is a P-channel MOSFET with its gate on VBUS and a pull-down: it conducts while USB is away. An N-channel one conducts while USB is there."""
    from gate_checks import _finding, _label, _name
    out = []
    for comp in _each(ctx, "transistor"):
        legs = _legs_by_name(w, comp)
        text = f"{comp.get('value')} {comp.get('lib_id')} {comp.get('mpn')}"
        if not {"G", "S", "D"} <= set(legs) or _P_TYPE.search(text) or not _N_FET.search(text):
            continue
        g, s, d = legs["G"], legs["S"], legs["D"]
        if not (g and s and d) or len({g, s, d}) < 3 or not _FROM_USB.fullmatch(net_leaf(g).upper()) or GND in (w.level(s), w.level(d)):
            continue
        battery = next((n for n in (s, d) if _FROM_CELL.fullmatch(net_leaf(n).upper()) or any(c["type"] == "battery" for c, _, _ in w.on(n))), None)
        down = any(c["type"] == "resistor" and w.level(w.far(c["reference"], g)) == GND for c, _, _ in w.on(g))
        other = d if battery == s else s
        others = {c["type"] for c, _, _ in w.on(other, comp["reference"])}
        measures = "resistor" in others and others <= {"resistor", "capacitor", "test_point"}             # only a divider that measures the battery
        if battery and down and not measures:
            out.append(_finding(ctx, "PO-009", comp, f"{_label(comp)} is an N-channel MOSFET between {_name(battery)} and {_name(d if battery == s else s)} with its gate on {_name(g)}; this switch needs a P-channel one",
                                "With the gate on the USB supply and pulled down, the battery should be connected while USB is away. An N-channel MOSFET does the opposite: without USB it is off, and only its body diode may conduct.",
                                "Use a P-channel MOSFET (for example DMG2305UX or AO3401A), drain to the battery and source to the load.", [g, s, d], False, "The board does not run from its battery"))
    return out


def _reaches_ground(ctx, w, net):
    return any(_two_ends(w, c) and (c["type"] in ("ferrite_bead", "net_tie") or _small(ctx, c)) and w.level(w.far(c["reference"], net)) == GND for c, _, _ in w.on(net))


def check_programming_header(ctx, w):
    from gate_checks import _finding, _name
    out, plugs = [], [c for c in ctx.components if c["type"] == "connector" and is_fitted(c)]
    for comp in plugs:
        pins = w.pins(comp["reference"])
        nets = [n for _, n in pins.values()]
        if not 3 <= len(pins) <= 8 or any(w.level(n) == GND or n and _reaches_ground(ctx, w, n) for n in nets) or not re.search(r"Conn_0[12]x|PinHeader|PinSocket|JST|UART|SWD|PROG|DEBUG", f"{comp.get('lib_id')} {comp.get('footprint')} {comp.get('value')}", re.I):
            continue
        names = {}
        for n in dict.fromkeys(n for n in nets if n and not w.level(n)):
            for at in (n, *(w.far(c["reference"], n) for c, _, _ in w.on(n, comp["reference"]) if _two_ends(w, c) and _small(ctx, c, 1000))):
                if at and not w.level(at) and (chip := _logic_pin(ctx, w, at, comp["reference"])):
                    pin = next((_plain(p) for c, p, _ in w.on(at) if c is chip), "")
                    names[n] = " ".join((_leaf(n), _leaf(at), pin)).replace("SWD_IO", "SWDIO").replace("SWD_CLK", "SWCLK")
                    break
        lines = list(names)
        if sum(bool(re.search(r"(?<![A-Z])U?TXD?\d?(?![A-Z])", x)) for x in names.values()) > 1 and sum(bool(re.search(r"(?<![A-Z])U?RXD?\d?(?![A-Z])", x)) for x in names.values()) > 1:
            continue                                                    # a block of jumpers between two chips
        serial = any(re.search(r"(?<![A-Z])U?TXD?\d?(?![A-Z])", x) for x in names.values()) and any(re.search(r"(?<![A-Z])U?RXD?\d?(?![A-Z])", x) for x in names.values())
        swd = any("SWDIO" in x for x in names.values()) and any("SWCLK" in x for x in names.values())
        if not serial and not swd:
            continue
        beside = [c["reference"] for c in plugs if c is not comp and len(w.pins(c["reference"])) <= 2 and any(w.level(n) == GND for _, n in w.pins(c["reference"]).values())]
        out.append(_finding(ctx, "XP-010", comp, f"{comp['reference']} carries {'the serial lines' if serial else 'SWDIO and SWCLK'} but no ground",
                            "The programmer and the board need a common ground, or the signals have no return path." + (f" {', '.join(beside[:3])} may serve for it." if beside else ""),
                            f"Add a ground pin to {comp['reference']}.", lines, False, "The adapter cannot talk to the board when it is the only connection", severity="info" if beside else "warning"))
    return out


def check_battery_plug(ctx, w):
    """KiCad's AMASS footprints XT30, XT60 and XT90 print "-" beside pad 1 and "+" beside pad 2 (Connector_AMASS library, KiCad 10)."""
    from gate_checks import _finding, _name
    out = []
    for comp in ctx.components:
        if comp["type"] != "connector" or not is_fitted(comp) or not re.search(r"AMASS_XT(?:30|60|90)", str(comp.get("footprint"))):
            continue
        nets = {num: net for num, (_, net) in w.pins(comp["reference"]).items()}
        one, two = nets.get("1"), nets.get("2")
        if not one or not two or one == two:
            continue
        def behind(net):                                                # an unnamed wire to a fuse is what lies behind it
            return next((far for c, _, _ in w.on(net, comp["reference"]) if _two_ends(w, c) and (c["type"] in ("fuse", "ferrite_bead") or _small(ctx, c)) and (far := w.far(c["reference"], net))), net) if re.match(r"Net-\(|__unnamed", net_leaf(net)) else net
        one, two = behind(one), behind(two)
        plus, minus = (bool(_PLUS_WIRE.fullmatch(net_leaf(one).upper())) or w.level(one) == POS), (bool(_MINUS_WIRE.fullmatch(net_leaf(two).upper())) or w.level(two) == GND)
        if plus and (minus or not _PLUS_WIRE.fullmatch(net_leaf(two).upper()) and w.level(two) != POS):
            out.append(_finding(ctx, "PO-010", comp, f"{comp['reference']} has {_name(one)} on pad 1 and {_name(two)} on pad 2, and KiCad's footprint for this plug marks pad 1 as minus",
                                "The XT plugs only fit one way round, so the battery arrives with plus and minus exchanged.",
                                f"Exchange the two nets of {comp['reference']}.", [one, two], minus and w.level(two) == GND, "The battery is connected backwards", severity="error"))
    return out


_TL431 = re.compile(r"(?<![A-Z0-9])(?:TL432|(?!AZ431L)[A-Z]{2}431)(?!\d)", re.I)


def _chain(ctx, w, comp, net, stop=()):
    """(names, sum, net at the end) of a resistor and those in series behind it. A resistor to one of the stop nets does not count."""
    names, ohms = [comp["reference"]], ctx.parsed_values.get(comp["reference"])
    net = w.far(comp["reference"], net)
    while net and ohms and not w.level(net) and len(names) < 5:
        others = [c for c, _, _ in w.on(net, names[-1]) if c["type"] not in ("test_point", "capacitor")]
        if len(others) != 1 or others[0]["type"] != "resistor" or not _two_ends(w, others[0]) or others[0]["reference"] in names or w.far(others[0]["reference"], net) in stop:
            break
        more = ctx.parsed_values.get(others[0]["reference"])
        names, ohms, net = [*names, others[0]["reference"]], more and ohms + more, w.far(others[0]["reference"], net)
    return " + ".join(names), ohms, net


def check_shunt_trip(ctx, w):
    """V = 2.495 V x (1 + R1/R2) + Iref x R1, with Iref 2 uA typical and 4 uA at most (TI TL431, SLVS543S, 6.5 and 7.3)."""
    from gate_checks import _finding, _label, _name
    out = []
    for comp in ctx.components:
        if comp["type"] not in ("ic", "transistor", "diode", "other") or not is_fitted(comp) or not _TL431.search(f"{comp.get('value')} {comp.get('mpn')}"):
            continue
        pins = {_plain(name): net for name, net in w.pins(comp["reference"]).values()}
        ref = pins.get("REF") or pins.get("R") or pins.get("ADJ")
        if not ref or w.level(ref):
            continue
        ends = [_chain(ctx, w, c, ref, [n for n in pins.values() if n and not w.level(n)]) for c, _, _ in w.on(ref) if c["type"] == "resistor" and _two_ends(w, c)]
        down, up = [e for e in ends if e[2] and w.level(e[2]) == GND], [e for e in ends if e[2] and w.level(e[2]) != GND]
        if len(up) > 1:                                                 # a resistor and a capacitor to the cathode keep the loop stable: no direct current
            up = [e for e in up if {c["type"] for c, _, _ in w.on(e[2], e[0].split(" + ")[-1])} - {"test_point"} != {"capacitor"}]
        if not down or len(up) != 1 or not all(e[1] for e in down + up) or up[0][2] in (pins.get("K"), pins.get("C"), pins.get("CATHODE")) and len(ends) > 2:
            continue
        (r1, high, top), low, r2 = up[0], 1 / sum(1 / e[1] for e in down), " and ".join(e[0] for e in down)
        plain, more = 2.495 * (1 + high / low), 2e-6 * high
        if more < 0.03 * plain:
            continue
        out.append(_finding(ctx, "RV-012", comp, f"{_label(comp)} trips at about {plain + more:.2f} V and not at {plain:.2f} V, because its input current flows through {r1}",
                            f"{r1} and {r2} alone give {plain:.2f} V. The reference input takes 2 µA, and up to 4 µA, through {r1} ({high / 1000:g} kΩ), which adds {more:.2f} V and up to {2 * more:.2f} V (TI TL431, SLVS543S, 6.5). "
                            f"The part's own tolerance comes on top. This matters when {_name(top)} has to be told apart from a voltage close by.",
                            f"Make both resistors smaller, so that {r1} is at most about {0.01 * plain / 4e-6 / 1000:.0f} kΩ, and work the trip point out again.", [ref, top], False, "The circuit switches at another voltage than intended", re.findall(r"[^\s+]+(?<!and)", f"{r1} {r2}")))
    return out


_SILICON = re.compile(r"(?<![A-Z0-9])(?:1N4148|1N914|LL4148|BAS16|BAV\d\d|1N400\d|M7(?!\d)|S1[A-M](?![A-Z0-9]))", re.I)
# P-channel types for 10 V at the gate: they begin to conduct at 1 to 4 V
_HIGH_THRESHOLD = re.compile(r"(?<![A-Z0-9])(?:IRF9Z\d\d|IRF[A-Z]{0,2}\d{4}|IRF49\d\d|FQ[PDB]|NDP|SUP|BSS84|AO4407|AOD4\d\d|TP0610)", re.I)
_SCHOTTKY = re.compile(r"schottky|(?<![A-Z0-9])(?:SS[1-5]\d|SK\d\d|B58\d\d|B\d\d0|1N58\d\d|MBR|BAT\d\d|PMEG|RB\d\d\d|SL\d\d)", re.I)


def _anode_side(w, net, kind):
    """[(diode, net at its anode)] for the diodes of this kind that point at the net."""
    out = []
    for c, pin, _ in w.on(net):
        if c["type"] == "diode" and _plain(pin) in ("K", "C") and _two_ends(w, c) and kind.search(f"{c.get('value')} {c.get('mpn')} {c.get('lib_id')} {c.get('description')}") and (far := w.far(c["reference"], net)):
            out.append((c["reference"], far))
    return out


def check_gate_left_low(ctx, w):
    """A supply that is plugged in feeds the source through a Schottky diode and has to lift the gate as well. Through a silicon diode the gate stays 0.2 to 0.4 V lower."""
    from gate_checks import _finding, _label, _name
    out = []
    for comp in _each(ctx, "transistor"):
        legs = _legs_by_name(w, comp)
        if not {"G", "S", "D"} <= set(legs) or not legs["G"] or not legs["S"] or not _P_TYPE.search(f"{comp.get('value')} {comp.get('lib_id')} {comp.get('mpn')} {comp.get('description')}"):
            continue
        if _HIGH_THRESHOLD.search(f"{comp.get('value')} {comp.get('mpn')}"):
            continue
        gates = [legs["G"], *(far for c, _, _ in w.on(legs["G"]) if c["type"] == "resistor" and _two_ends(w, c) and (ctx.parsed_values.get(c["reference"]) or 1e9) <= 10e3 and (far := w.far(c["reference"], legs["G"])) and not w.level(far))]
        gate, source = [d for g in gates for d in _anode_side(w, g, _SILICON)], _anode_side(w, legs["S"], _SCHOTTKY)
        pair = next(((a, b, n) for a, n in gate for b, m in source if n == m), None)
        if pair:
            a, b, rail = pair
            out.append(_finding(ctx, "RV-013", comp, f"{_label(comp)} may stay partly on: {a} lifts its gate to about 0.7 V below {_name(rail)}, and {b} lifts its source to about 0.35 V below it",
                                f"To switch off, the gate of a P-channel MOSFET has to be as high as its source. Here it stays about 0.3 to 0.4 V lower, and some small MOSFETs begin to conduct at such a voltage (DMG3415U: from 0.3 V, Diodes DS31735).",
                                f"Use a Schottky diode with a low drop for {a} (for example a BAT54 or BAT85) and check the lowest threshold in the datasheet of {comp['reference']}, or drive the gate from {_name(rail)} without a diode.",
                                [legs["G"], legs["S"], rail], False, "The two supplies are not separated", [a, b]))
    return out


_USB_MODULE = re.compile(r"xiao|(?<![a-z])pico(?!f)|(?<![a-z])nano(?!s)|super[-_ ]?mini|d1[-_ ]?mini|pro[-_ ]?micro|dev[-_ ]?kit|nodemcu|c[36][-_ ]?zero|s3[-_ ]?zero|rp2040[-_ ]?zero|blue[-_ ]?pill|feather|qt[-_ ]?py|teensy", re.I)
_NOT_DRIVING = re.compile(r"N?RST|N?RESET|RUN|EN|BOOT0?|MISO|CIPO|(?:U?\d?_?)RXD?\d?|AREF|VREF|ADC_?VREF|NC|3V3_?EN|SW(?:CLK|DIO)")
_VIN_IS_USB = re.compile(r"dev[-_ ]?kit[-_ ]?v1|nodemcu", re.I)          # USB reaches their VIN pin through a diode
_USB_5V = re.compile(r"\+?5V|VBUS|USB|VUSB|5V0|VIN5V")


# these keep a current from running back, or are no supply at all
_BLOCKS_BACK = re.compile(r"(?<![A-Z0-9])(?:TPS211\d|TPS2121|TPS212\d|LM66[12]\d\d|LTC44\d\d|MAX4040\d|SiP32431|TPS2051|AP22\d\d\d)", re.I)
_SIGNAL_INPUT = re.compile(r"\d?(?:IN)?[+-]|IN\d?[+-]|\+IN|-IN")


def _supplier(w, rail):
    """The converter whose output the rail is, straight or behind its coil."""
    from gate_checks import _name
    def makes(c, name, pattern):
        return c["type"] == "ic" and pattern.fullmatch(_plain(name)) and not _MODULE.search(f"{c.get('value')} {c.get('lib_id')}") and (
            not any(_SIGNAL_INPUT.fullmatch(_plain(n)) for n, _ in w.pins(c["reference"]).values()) or any(re.fullmatch(r"V?OUT?-", _plain(n)) for n, _ in w.pins(c["reference"]).values()))
    return next((c for c, name, _ in w.on(rail) if makes(c, name, _OUTPUT_PIN)), None) or next(
        (chip for coil, _, _ in w.on(rail) if coil["type"] == "inductor" and _two_ends(w, coil) for chip, name, _ in w.on(w.far(coil["reference"], rail) or "") if makes(chip, name, _SWITCH_OR_OUT)
         and not any(_OUTPUT_PIN.fullmatch(_plain(n)) and m not in (None, rail, w.far(coil["reference"], rail)) for n, m in w.pins(chip["reference"]).values())), None)          # a boost converter's coil is at its input


def _usb_modules(ctx, w):
    """[(module, its pins)] for the plug-in processor modules that have a USB socket of their own."""
    return [(c, pins) for c in ctx.components if c["type"] not in ("connector", "resistor", "capacitor") and is_fitted(c) and _USB_MODULE.search(text := f"{c.get('value')} {c.get('lib_id')}") and not re.search("jetson", text, re.I)
            and len(pins := w.pins(c["reference"])) >= 14]


def check_module_usb(ctx, w):
    from gate_checks import _finding, _label, _name
    out = []
    for module, pins in _usb_modules(ctx, w):
        fives = {n for name, n in pins.values() if n and (_USB_5V.fullmatch(_plain(name)) or _plain(name) == "VIN" and _VIN_IS_USB.search(f"{module.get('value')} {module.get('lib_id')}")) and w.level(n) != GND}
        for net in sorted(fives):
            for d, pin, _ in w.on(net, module["reference"]):
                if d["type"] != "diode" or _plain(pin) != "A" or not _two_ends(w, d) or not (rail := w.far(d["reference"], net)):
                    continue
                source = _supplier(w, rail)
                if source and not _BLOCKS_BACK.search(f"{source.get('value')} {source.get('mpn')}") and rail not in {n for name, n in w.pins(source["reference"]).values() if _INPUT_PIN.fullmatch(_plain(name))}:
                    out.append(_finding(ctx, "PW-016", source, f"the USB supply of {_label(module)} feeds the output of {_label(source)} through {d['reference']}",
                                        f"With only USB plugged in, the 5 V of {module['reference']} go through {d['reference']} to {_name(rail)}, which is the output of {source['reference']}. Most converters let a current run back to their input, so USB feeds everything on that side too. "
                                        f"And with {_name(rail)} on, {d['reference']} blocks: {module['reference']} gets nothing from it.",
                                        f"Turn {d['reference']} round if {module['reference']} is to run from {_name(rail)}, or put a diode or power switch behind {source['reference']} as well.", [net, rail], False,
                                        "USB feeds the converter from behind", [module["reference"], d["reference"]]))
    return out


_OWN_SUPPLY = re.compile(r"\+?5V|VBUS|USB|VUSB|5V0|VIN5V|\+?3V3|3\.3V|\+?3\.3V|3V3OUT|VSYS")


def _fed_by(ctx, w, module):
    """The nets that get a supply from the module: its own supply pins and what follows them through switches, jumpers, fuses, coils, forward diodes, transistors, regulators and load switches."""
    text = f"{module.get('value')} {module.get('lib_id')}"
    seen = {n for name, n in w.pins(module["reference"]).values() if n and w.level(n) != GND and (_OWN_SUPPLY.fullmatch(_plain(name)) or _plain(name) == "VIN" and _VIN_IS_USB.search(text))}
    queue = list(seen)
    while queue and len(seen) < 40:
        net = queue.pop()
        for c, pin, _ in w.on(net, module["reference"]):
            name, others = _plain(pin), [(_plain(p), n) for p, n in w.pins(c["reference"]).values() if n and n != net and w.level(n) != GND]
            if c["type"] in ("capacitor", "connector", "led") or c["type"] == "diode" and name != "A" or c["type"] == "resistor" and (ctx.parsed_values.get(c["reference"]) or 0) > 1:
                continue
            if c["type"] == "transistor":
                others = [] if name in ("G", "B") else [(p, n) for p, n in others if p not in ("G", "B")]
            elif c["type"] == "ic":
                others = [(p, n) for p, n in others if _INPUT_PIN.fullmatch(name) and (_OUTPUT_PIN.fullmatch(p) or _SWITCH_OR_OUT.fullmatch(p))]
            elif c["type"] not in ("diode", "resistor", "inductor", "ferrite_bead", "fuse", "jumper", "switch", "net_tie") and len(w.pins(c["reference"])) > 3:
                continue
            for _, n in others:
                if n not in seen:
                    seen.add(n)
                    queue.append(n)
    return seen


def check_unpowered_logic(ctx, w):
    """Inputs of a 74HC or 74HCT chip have a diode to its supply pin. Driven high while the supply is off, they feed the chip (TI SN74HC and SN74HCT datasheets: inputs above VCC + 0.5 V draw clamp current)."""
    from gate_checks import _finding, _label, _name
    out = []
    for module, pins in _usb_modules(ctx, w):
        own = {n for _, n in pins.values() if n}
        for chip in ctx.components:
            if chip["type"] != "ic" or not is_fitted(chip) or not re.search(r"74HCT?\d", f"{chip.get('value')} {chip.get('mpn')}", re.I):
                continue
            supply = next((n for name, n in w.pins(chip["reference"]).values() if _plain(name) in ("VCC", "VDD") and n), None)
            if not supply or supply in own or supply in _fed_by(ctx, w, module):
                continue                                                # the module's USB feeds the chip too
            maker = _supplier(w, supply) or next((c for c, _, _ in w.on(supply) if c["type"] == "connector" and any(w.level(n) == GND for _, n in w.pins(c["reference"]).values()) and len(w.pins(c["reference"])) <= 4), None)
            driven = set()
            for name, n in w.pins(chip["reference"]).values():
                if not n or w.level(n) or re.fullmatch(r"\d?(?:Y|Q|QH|O|OUT)\d*'?|Q[A-HPS]\d?'?", _plain(name)) or any(c is chip and kind in ("output", "tri_state") for c, _, kind in w.on(n)):
                    continue
                near = [n, *(far for c, _, _ in w.on(n, chip["reference"]) if c["type"] == "resistor" and _two_ends(w, c) and (ctx.parsed_values.get(c["reference"]) or 1e9) <= 1000 and (far := w.far(c["reference"], n)) and not w.level(far))]
                driven |= {n for m in near if any(k == m and not _NOT_DRIVING.fullmatch(_plain(p)) for p, k in pins.values())}
            driven = sorted(driven)
            if maker and driven:
                out.append(_finding(ctx, "PW-017", chip, f"{_label(chip)} gets signals from {_label(module)} while its own supply {_name(supply)} is off, when only the module's USB is plugged in",
                                    f"{_name(supply)} comes from {maker['reference']}, not from {module['reference']}. The high outputs of {module['reference']} then feed {chip['reference']} through the protection diodes at its inputs, and its outputs can switch what follows.",
                                    f"Use a chip whose inputs may be high without supply (74LVC, 74AHCT), hold the lines low in the program until {_name(supply)} is there, or feed {_name(supply)} from the module as well.", [supply, *driven[:6]], False,
                                    "The chip is half on while the board is off", [module["reference"]]))
    return out


def check_display_polarity(ctx, w):
    """The driver's digit pins sink the current of a whole digit: they fit the cathodes of a common-cathode display. With a common-anode display every LED is the wrong way round."""
    from gate_checks import _finding, _label
    out = []
    for comp in ctx.components:
        text = f"{comp.get('value')} {comp.get('mpn')} {comp.get('lib_id')} {comp.get('description')}"
        anode, cathode = bool(_ANODE_DISPLAY.search(text)), bool(_CATHODE_DISPLAY.search(text))
        if comp["type"] in ("resistor", "capacitor", "connector", "transistor") or not is_fitted(comp) or anode == cathode or not re.search(r"digit|segment|display|(?<![A-Z0-9])(?:[SCD][AC]\d\d-|[2-8]\d[1-6]1[AB][A-Z])", text, re.I):
            continue
        mine = {n for _, n in w.pins(comp["reference"]).values() if n and not w.level(n)}
        for n in list(mine):                                            # through the resistors of the segments
            mine |= {far for c, _, _ in w.on(n) if c["type"] == "resistor" and _two_ends(w, c) and (far := w.far(c["reference"], n)) and not w.level(far)}
        for chip in ctx.components:
            wrong = _FOR_CATHODE if anode else _FOR_ANODE
            if chip["type"] != "ic" or not is_fitted(chip) or not wrong.search(f"{chip.get('value')} {chip.get('mpn')} {chip.get('lib_id')}"):
                continue
            shared = sorted(mine & {n for _, n in w.pins(chip["reference"]).values() if n})
            if len(shared) < 6:
                continue
            digits = {n for name, n in w.pins(chip["reference"]).values() if re.fullmatch(r"(?:DIG|GRID|GR)_?\d+", _plain(name))}
            if sum(bool(re.fullmatch(r"(?:SEG)?_?[A-G]|SEG_?\d", _plain(name))) and n in digits for name, n in w.pins(comp["reference"]).values()) >= 6:
                continue                                                # segments on the digit pins: turned on purpose, and the program turns the data
            has, wants = ("anode", "cathode") if anode else ("cathode", "anode")
            out.append(_finding(ctx, "XP-011", comp, f"{_label(comp)} is a common-{has} display, and {_label(chip)} drives common-{wants} displays",
                                f"{chip['reference']} gives the current at its segment pins and takes it at its digit pins" + (", so" if anode else " the other way round, so") + f" the LEDs of {comp['reference']} are the wrong way round between them.",
                                f"Use the common-{wants} version of the display, or a driver for common-{has} displays.", shared[:8], False, "The display stays dark", [chip["reference"]], severity="error"))
    return out


COMMON_MISTAKES = (check_shunt_trip, check_gate_left_low, check_module_usb, check_unpowered_logic, check_display_polarity, check_surge_rating, check_shared_fault_line, check_bipolar_drive, check_battery_switch, check_programming_header, check_battery_plug,
                   check_coil_diodes, check_bridged_parts, check_usb_backfeed, check_module_without_supply, check_auto_reset, check_series_pairs, check_split_grounds,
                   check_divider_over_supply)
