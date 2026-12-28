"""Pins of a processor that cannot do what the board asks of them. ESP32 pins that the module itself needs are in esp_pins.py.

EP-005  a button or open transistor on a pin without a pull resistor inside the chip, and none on the board
EP-006  an analog signal on a pin that cannot measure while Wi-Fi is on (ADC2 of the ESP32), or not at all by default (ADC2 of the ESP32-C3)
EP-007  an analog signal on a pin that has no analog input
EP-002  also here: A6 and A7 of an Arduino Nano or ATmega328P, which can only read, wired to drive something

Sources, read on 2026-12-28 unless they say otherwise:
- ESP32 family: ESP-IDF Programming Guide v5.5, "GPIO & RTC GPIO" (table of each chip, pins without output and pulls) and "ADC Oneshot Mode Driver" (ADC2 and Wi-Fi)
- ATmega328P data sheet (Microchip DS40002061B), 1.1.9: ADC6 and ADC7 are inputs of the A/D converter only, on the TQFP and QFN packages that the Nano uses
- RP2040 and RP2350: Raspberry Pi Pico 2 datasheet (release 5), section 2.1, and the data sheets of both chips: analog inputs on GPIO26 to 29, on the RP2350B GPIO40 to 47
"""

from __future__ import annotations

import re

from detector_helpers import is_fitted
from esp_pins import _finding, _leaf, _names, reads_only

GND, POS = "ground", "positive"
_IO = re.compile(r"(?<![A-Z0-9])(?:(?:GP)?IO_?|GPI|GP)(\d{1,2})(?!\d)")
_AVR = re.compile(r"(?<![A-Z0-9])(?:(A|ADC|D|P[BCD])_?(\d{1,2}))(?!\d)")
_ESP = "ESP-IDF Programming Guide v5.5"
# chip, not this one, pins with an analog input, those that fail with Wi-Fi, pins without a pull inside, what the last two are called
_CHIPS = (
    (r"ESP32-?S[23]", "", range(1, 21), (), ()),
    (r"ESP32-?C3", "", range(0, 6), (5,), ()),
    (r"ESP32-?C6", "", range(0, 7), (), ()),
    (r"ESP32-?C5", "", range(1, 7), (), ()),
    (r"ESP32-?H2", "", range(1, 6), (), ()),
    (r"ESP32(?!-?(?:[CHPE]\d|S[1-9]))", "", (0, 2, 4, 12, 13, 14, 15, 25, 26, 27, *range(32, 40)), (0, 2, 4, 12, 13, 14, 15, 25, 26, 27), range(34, 40)),
    (r"RP2350B", "", range(40, 48), (), ()),
    (r"RP2040|RP2350A|RASPBERRY ?PI[-_ ]?PICO|(?<![A-Z])PICO[-_ ]?(?:2|W|H)?(?![A-Z0-9])", r"DISPLAY|ICO-?D4|PROBE", range(26, 30), (), ()),
)
_SENSOR_NAMES = {"SENSOR_VP": 36, "SENSOR_VN": 39, "VDET_1": 34, "VDET_2": 35}        # on older symbols of the first ESP32 (ESP32-WROOM-32 data sheet, pin definitions)
_NANO = re.compile(r"ATMEGA(?:328|168|88|48)|ARDUINO[-_ ]?(?:NANO|PRO[-_ ]?MINI)")
_OTHER_NANO = re.compile(r"EVERY|NANO[-_ ]?(?:33|ESP|RP|R4|MATTER)|328PB")
_POT = re.compile(r"POTENTIOMETER|R_POT|TRIMPOT|R_TRIM|(?<![A-Z])POTI?(?![A-Z])", re.I)
_LIGHT = re.compile(r"PHOTORES|R_PHOTO|(?<![A-Z])LDR|GL55\d\d", re.I)
_ANALOG_OUT = re.compile(r"(?<![A-Z0-9])(?:INA(?:1[89]\d|21\d|24\d|28[1-6])|ACS7\d\d|TMP3[567]|LM35|LMT8\d|MCP970\d|AD8495)", re.I)
_ANALOG_NAME = re.compile(r"(?:.*[_-])?(?:ADC\d?|ANALOG|AIN\d?)|ADC_?(?:IN)?_?\d?")
_NOT_ANALOG = re.compile(r"(?<![A-Z])(?:N?CS|SS|S?CLK|SCK|N?INT|D?RDY|N?RST|RESET|DOUT|DIN|SD[AIO]|SCL|MISO|MOSI|EN|SYNC|START|BUSY|SEL|LRCK|BCK|DATA)(?![A-Z])")
_BATTERY = re.compile(r"(?<![A-Z])V?BATT?(?:ERY)?(?![A-Z])")


def _legs(w, comp):
    return {num: (str(name or "").upper(), net) for num, (name, net) in w.pins(comp["reference"]).items() if net}


def _between(w, comp, net):
    """The rails that the other legs of a part on this net are on."""
    return {w.level(n) for _, n in _legs(w, comp).values() if n != net}


def _analog(ctx, w, net, ref):
    """(what makes this net an analog signal, the part, whether that is sure), or None. Looks through one series resistor too."""
    nets = [net] + [far for c, _, _ in w.on(net, ref) if c["type"] == "resistor" and len(_legs(w, c)) == 2 and (far := w.far(c["reference"], net)) and not w.level(far)]
    for n in nets:
        parts = [(c, str(pin or "").upper()) for c, pin, _ in w.on(n, ref)]
        if n != net and any(c["type"] in ("transistor", "switch", "led") for c, _ in parts):
            continue
        for c, pin in parts:
            what, legs = _names(c) + " " + str(c.get("description") or "").upper(), _legs(w, c)
            if len(legs) == 3 and c["type"] not in ("ic", "transistor", "connector", "diode") and _POT.search(what) and _between(w, c, n) >= {GND, POS}:
                return f"the slider of {c['reference']}", c, True
            pulled = {w.level(w.far(r["reference"], n)) for r, _ in parts if r["type"] == "resistor" and r is not c and len(_legs(w, r)) == 2}
            if len(legs) == 2 and (c["type"] == "thermistor" or _LIGHT.search(what)) and {w.level(w.far(c["reference"], n))} | pulled >= {GND, POS}:
                return f"the voltage at {c['reference']}", c, True
            if c["type"] == "ic" and _ANALOG_OUT.search(_names(c)) and re.fullmatch(r"V?I?OUT\d?|O|VO\d?", pin):
                return f"the output of {c['reference']} ({c.get('value')})", c, True
        ends = {w.level(far): (c, far) for c, _ in parts if c["type"] == "resistor" and len(_legs(w, c)) == 2 and (far := w.far(c["reference"], n))}
        if GND in ends and POS in ends and not any(c["type"] in ("transistor", "switch", "diode", "led") for c, _ in parts) and (_BATTERY.search(_leaf(ends[POS][1]).upper()) or _BATTERY.search(_leaf(n).upper())):
            return f"the battery voltage behind {ends[POS][0]['reference']}", ends[POS][0], True
    leaf = _leaf(net).upper()
    if _ANALOG_NAME.fullmatch(leaf) and not _NOT_ANALOG.search(leaf) and not any(c["type"] == "ic" for c, _, _ in w.on(net, ref)):
        return f"the signal {_leaf(net)}", None, False
    return None


def _floats(ctx, w, net, ref):
    """The button or open transistor that is the only thing on a net, so that nothing sets its level while it is off."""
    nets = [net] + [far for c, _, _ in w.on(net, ref) if c["type"] == "resistor" and len(_legs(w, c)) == 2 and (far := w.far(c["reference"], net)) and not w.level(far)]
    parts = [(c, str(pin or "").upper(), n) for n in nets for c, pin, _ in w.on(n, ref) if c["type"] != "test_point"]
    opener = None
    for c, pin, n in parts:
        if c["type"] == "capacitor" or c["type"] == "resistor" and len(_legs(w, c)) == 2 and w.far(c["reference"], n) in nets:
            continue
        others = _between(w, c, n)
        if c["type"] == "switch" and others & {GND, POS} and not others >= {GND, POS} and len(_legs(w, c)) in (2, 4):
            opener = opener or c
        elif c["type"] == "transistor" and re.fullmatch(r"[CD]\d?|COLLECTOR|DRAIN", pin) and others & {GND}:
            opener = opener or c
        else:
            return None                                                 # a pull resistor, a chip, a plug: something else can set the level
    return opener


def check_pin_abilities(ctx, w):
    out, seen = [], set()
    for comp in ctx.components:
        ref, text = comp["reference"], _names(comp)
        if ref in seen or comp["type"] != "ic" or not is_fitted(comp):
            continue
        avr = bool(_NANO.search(text)) and not _OTHER_NANO.search(text)
        row = None if avr else next((r for r in _CHIPS if re.search(r[0], text) and not (r[1] and re.search(r[1], text))), None)
        if not avr and not row:
            continue
        seen.add(ref)
        used, label = {}, {}                                            # {pin: (net, the other parts on it)}, {pin: what the finding calls it}
        for name, net in w.pins(ref).values():
            plain = re.sub(r"[~{}\s]", "", str(name or "")).upper()
            others = [x for x in w.on(net, ref) if x[0]["type"] != "test_point"] if net and not w.level(net) else []
            if not others:
                continue
            if avr:
                found = {(("A" if k in ("A", "ADC", "PC") else k), int(n)) for k, n in _AVR.findall(plain)}
                pin = min(found, default=None)                          # "PC0 (ADC0)" is A0
                pin = pin if pin and (pin[0] != "A" or pin[1] < 8) else None
                name = pin and (f"A{pin[1]}" if pin[0] == "A" and "ADC" not in plain else f"ADC{pin[1]}" if pin[0] == "A" else "".join(map(str, pin)))
            else:
                m = _IO.search(plain)
                pin = int(m[1]) if m else next((n for k, n in _SENSOR_NAMES.items() if k in plain), None) if len(row[4]) else None
                name = f"GPIO{pin}"
            if pin is not None:
                used.setdefault(pin, (net, others))
                label.setdefault(pin, name)
        if len(used) < 2:
            continue
        who = f"{ref} ({comp.get('value') or 'processor'})"
        if avr:
            analog, wifi, bare = {p for p in used if p[0] == "A"}, (), {("A", 6), ("A", 7)}
            out += reads_only(ctx, w, comp, who, used, bare, label, "A6 and A7 (ADC6 and ADC7) of the ATmega328P only measure: they have no output.")
        else:
            analog, wifi, bare = row[2], row[3], row[4]
        for pin, (net, others) in sorted(used.items()):
            signal = _analog(ctx, w, net, ref)
            if signal and pin not in analog:
                what, part, sure = signal
                out.append(_finding(ctx, "EP-007", comp, "error" if sure else "warning", sure, f"{who}: {what} is on {label[pin]}, which has no analog input",
                                    f"{label[pin]} can tell only high from low. Analog inputs of this chip: {_listed(analog, avr)}.", f"Move {_leaf(net)} to one of the analog inputs.",
                                    [net], "The value cannot be measured", [part["reference"]] if part else []))
            elif signal and pin in wifi:
                what, part, _ = signal
                c3 = "C3" in row[0]
                out.append(_finding(ctx, "EP-006", comp, "warning", c3, f"{who}: {what} is on {label[pin]}, " + ("whose converter ADC2 Espressif no longer supports" if c3 else "which cannot measure while Wi-Fi is on"),
                                    ("ADC2 of the ESP32-C3 gives unstable results, and the driver refuses it by default." if c3 else f"{label[pin]} belongs to ADC2, which the ESP32 needs for Wi-Fi. Without Wi-Fi in the program this is fine.")
                                    + f" Source: {_ESP}.", f"Move {_leaf(net)} to {'GPIO0 to 4' if c3 else 'GPIO32 to 39 (ADC1)'}.", [net], "The value cannot be read", [part["reference"]] if part else []))
            if pin in bare and (opener := _floats(ctx, w, net, ref)):
                out.append(_finding(ctx, "EP-005", comp, "error", True, f"{who}: {_leaf(net)} floats while {opener['reference']} is open, because {label[pin]} has no pull-up inside",
                                    f"{label[pin]} is an input only and has no pull resistor that the program could switch on. Nothing on the board sets its level.",
                                    f"Add a resistor of about 10 kΩ from {_leaf(net)} to {'5 V' if avr else '3.3 V'} (or to ground when {opener['reference']} connects it to the supply).",
                                    [net], f"{opener['reference']} is read at random", [opener["reference"]]))
    return out


def _listed(pins, avr):
    if avr:
        return "A0 to A7"
    runs, nums = [], sorted(pins)
    for n in nums:
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ", ".join(f"GPIO{a}" if a == b else f"GPIO{a} to {b}" for a, b in runs)
