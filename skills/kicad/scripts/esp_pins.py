"""Pins of an ESP32 that are not free.

EP-001  taken by the flash or PSRAM of the module     EP-002  can only read, but is wired to drive something
EP-003  read at start-up and held at the wrong level  EP-004  read at start-up and used: a list, as information

Sources, all from Espressif, read on 2026-12-26:
- which pins start-up reads and which the memory takes: ESP-IDF Programming Guide v5.5, GPIO & RTC GPIO, "GPIO Summary" of each chip
- the level start-up needs: ESP Hardware Design Guidelines, Schematic Checklist, table "Boot Mode Control" of each chip
- pins that the ESP32-S3 sets itself in USB-OTG download mode: the same checklist, table "IO Pad Status After Chip Initialization"
"""

from __future__ import annotations

import re

from detector_helpers import is_fitted, symbol_name
from finding_schema import make_finding, make_provenance

_GPIO = re.compile(r"(?<![A-Z0-9])(?:GP)?IO_?(\d{1,2})(?!\d)")
_FLASH_NAMES = {"CLK": 6, "SD0": 7, "SD1": 8, "SD2": 9, "SD3": 10, "CMD": 11}      # the memory pins on older ESP32 symbols (ESP32-WROOM-32 data sheet, pin definitions)
_SENSOR_NAMES = {"SENSOR_VP": 36, "SENSOR_VN": 39, "VDET_1": 34, "VDET_2": 35}        # the names of four pins on many symbols (same table)
_BOOT = "it picks normal start or download mode"
# chip: (its name, {pin start-up reads: what for}, pin that must be high, pins of the flash and PSRAM, pins that can only read)
_CHIPS = (
    (r"ESP32-?S3", {0: _BOOT, 3: "it picks the source of JTAG signals", 45: "it picks the voltage of the memory", 46: _BOOT}, 0, set(range(26, 33)), set()),
    (r"ESP32-?S2", {0: _BOOT, 45: "it picks the voltage of the memory", 46: _BOOT}, 0, set(range(26, 33)), {46}),
    (r"ESP32-?C3", {2: _BOOT, 8: _BOOT, 9: _BOOT}, 9, set(range(12, 18)), set()),
    (r"ESP32-?C5", {2: "", 7: "", 25: "", 27: _BOOT, 28: _BOOT}, 28, set(range(16, 23)), set()),
    (r"ESP32-?C6", {4: "", 5: "", 8: _BOOT, 9: _BOOT, 15: ""}, 9, set(range(24, 31)), set()),
    (r"ESP32-?H2", {2: "", 3: "", 8: _BOOT, 9: _BOOT, 25: ""}, 9, set(range(15, 22)), set()),
    (r"ESP32-?P4", {n: "" for n in range(34, 39)}, None, set(), set()),
    (r"ESP32(?!-?(?:[CHPE]\d|S[1-9]))", {0: _BOOT, 2: _BOOT, 5: "", 12: "it picks the voltage of the memory", 15: ""}, 0, set(range(6, 12)), set(range(34, 40))),
)
_WEAK_PULL = 20000                      # a resistor up to this beats the pull of about 45 k inside the chip (RPU and RPD, DC characteristics of each datasheet)


def _names(comp):
    """What the part is called; the name of the library it is in says nothing about it."""
    return " ".join((str(comp.get("value") or ""), str(comp.get("mpn") or ""), symbol_name(comp.get("lib_id") or ""))).upper()


def _family(text):
    return next((row for row in _CHIPS if re.search(row[0], text)), None)


def _octal(text):
    """Whether an ESP32-S3 has octal memory, which takes GPIO33 to 37 as well: R8 and R16 parts and the WROOM-2. None: the part number does not say."""
    if re.search(r"(?:N\d+|S3)\)?R(?:8|16)|WROOM-2", text):
        return True
    return False if re.search(r"(?<![A-Z])N\d+(?:R2)?(?![\dR])|S3FN8|S3FH4R2|S3R2|MINI-1", text) else None


def _finding(ctx, rule, comp, severity, sure, what, why, fix, nets, impact, others=()):
    return make_finding(
        detector="check_esp_pins", rule_id=rule, category="wiring", summary=("" if sure else "Possible: ") + what, description=why, severity=severity,
        confidence="deterministic" if sure else "heuristic", evidence_source="datasheet", components=[comp["reference"], *others], nets=list(dict.fromkeys(nets)),
        recommendation=fix, report_section="Processor pins", impact=impact, provenance=make_provenance("esp_pins", "deterministic" if sure else "heuristic", [comp["reference"]]),
        schema_era="v1.4", source=ctx.source)


def check_esp_pins(ctx, w):
    out, seen = [], set()
    for comp in ctx.components:
        ref = comp["reference"]
        text = _names(comp)
        chip = _family(text)
        if ref in seen or comp["type"] != "ic" or not is_fitted(comp) or not chip:
            continue
        seen.add(ref)
        _, strapping, high, memory, read_only = chip
        used = {}                                                       # {GPIO number: (net, the other parts on it)}
        for name, net in w.pins(ref).values():
            m = _GPIO.search(re.sub("|".join(_SENSOR_NAMES), lambda k: f"IO{_SENSOR_NAMES[k[0]]}", (name or "").upper()) if chip is _CHIPS[-1] else (name or "").upper())
            old = None if m or chip is not _CHIPS[-1] else next((n for t in re.split(r"[/\s]", (name or "").upper()) if (n := _FLASH_NAMES.get(t))), None)
            others = [x for x in w.on(net, ref) if x[0]["type"] != "test_point"] if net and not w.level(net) else []
            if m and others:
                used.setdefault(int(m[1]), (net, others))
            elif old and any(x[0]["type"] != "connector" for x in others):   # boards like the DevKitC bring these pins to a header, where they do no harm
                used.setdefault(old, (net, others))
        if len(used) < 2:
            continue
        name = f"{ref} ({comp.get('value') or 'ESP32'})"
        out += _memory(ctx, comp, name, text, chip, used, memory)
        out += reads_only(ctx, w, comp, name, used, read_only, {n: f"GPIO{n}" for n in used}, "GPIO34 to 39 of the ESP32 have no output (ESP32-S2: GPIO46).")
        wrong = _held(ctx, w, comp, name, used, high)
        out += wrong
        told = {n for f in wrong for n in f["gpio"]}
        plain = {n: v for n, v in used.items() if n in strapping and n not in told and not _only_boot_parts(w, v)}
        if plain:
            listed = "; ".join(f"GPIO{n} ({_leaf(net)})" + (f", {strapping[n]}" if strapping[n] else "") for n, (net, _) in sorted(plain.items()))
            extra = [n for n in (38, 39, 40) if n in used] if chip is _CHIPS[0] else []
            more = (f" The ESP32-S3 also sets {', '.join(f'GPIO{n}' for n in extra)} itself in USB download mode (GPIO38 and 39 low, GPIO40 high): look whether that may switch something on." if extra else "")
            out.append(_finding(ctx, "EP-004", comp, "info", True, f"{name} uses pins that it reads at start-up: {', '.join(f'GPIO{n}' for n in sorted(plain))}",
                                f"The chip reads these pins when it starts, and they are ordinary pins afterwards: {listed}." + more,
                                "Check that nothing connected to these pins pulls them the other way at power-up, a cable or a sensor included.",
                                [net for net, _ in plain.values()], "The board may not start with some parts plugged in"))
    return out


def _leaf(net):
    return "unnamed net" if net.startswith("__unnamed") else re.split(r"[/.]", net)[-1]


def _memory(ctx, comp, name, text, chip, used, memory):
    # a bare chip has its memory on these pins: that is what they are for
    def storage(others):
        return any(c["type"] == "ic" and re.search(r"FLASH|PSRAM|W25|GD25|MX25|XM25|EN25|IS25|BY25|ZB25|P25Q|APS\d|LY68|ESP-?PSRAM", " ".join(str(c.get(k) or "") for k in ("value", "mpn", "lib_id", "description")).upper())
                   for c, _, _ in others)
    taken, sure, why = {n for n in memory if n in used}, True, ""
    if chip is _CHIPS[0]:
        octal = _octal(text)
        if octal is not False and (more := {n for n in range(33, 38) if n in used}):
            taken, sure = taken | more, bool(octal)
            why = " On an ESP32-S3 with octal memory (part numbers with R8 or R16) GPIO33 to 37 belong to it." + ("" if octal else " The part number here does not say which memory is inside: with N8 or N8R2 these pins are free.")
    elif chip is _CHIPS[-1]:
        extra = {n for n in (16, 17) if n in used}
        if extra and re.search(r"WROVER|PICO-D4|PICO-V3", text):
            taken |= extra
            why = " On this module GPIO16 and 17 go to the memory as well."
        elif 16 in extra and re.search(r"N\d+R\d", text):
            taken.add(16)
            why = " On modules with PSRAM (part numbers with R2) GPIO16 goes to it."
    taken = sorted(n for n in taken if not storage(used[n][1]))
    if not taken:
        return []
    pins = ", ".join(f"GPIO{n} ({_leaf(used[n][0])})" for n in taken)
    return [_finding(ctx, "EP-001", comp, "error" if sure else "warning", sure, f"{name}: {pins} belong{'s' * (len(taken) == 1)} to the memory inside the module",
                     f"The module uses {pins} for its own flash or PSRAM.{why}", "Move these signals to free pins" + (", or order a module without octal memory and write its full part number in the schematic." if not sure else "."),
                     [used[n][0] for n in taken], "The program crashes or does not start when it uses these pins")]


# an input by its name as well: many home-made symbols call every pin an input
_WAITS = re.compile(r"MS[123]|M[0-2]|(?:N?STEP|DIR|SLEEP|SLP|N?EN|N?ENABLE|OE|SHDN|SCLK|SCK|SPICLK|MOSI|SDI|DIN|DI|SI|N?CS|N?SS|N?RST|N?RESET|LATCH|RCLK|SRCLK|SER|STCP|SHCP|PWM|LRCK|BCLK|BCK|MCLK|WS|TRIG|I\d|\dB|U?\d?RXD?\d?|[AB]?IN[12]?|[AB]IN[12]|[HL]IN)[AB12]?")


def reads_only(ctx, w, comp, name, used, read_only, label, why):
    """A pin that can only read, on a net where nothing else could be the source and something waits to be driven."""
    out = []
    for n in sorted(read_only & set(used)):
        net, others = used[n]
        seen = list(others)
        for c, _, _ in others:
            if c["type"] == "resistor" and (far := w.far(c["reference"], net)) and not w.level(far):
                seen += w.on(far, c["reference"])
        if any(re.search(r"PHOTO|\bBPW\d|\bLDR", _names(c)) for c, _, _ in seen):
            continue                                                    # a light sensor drawn as a diode or LED
        driven = [(c, pin) for c, pin, _ in seen if c["type"] == "transistor" and re.fullmatch(r"[GB]\d?|GATE|BASE", pin.strip().upper()) or c["type"] == "led"]
        waits = [(c, pin) for c, pin, kind in seen if c["type"] == "ic" and kind == "input" and _WAITS.fullmatch(re.sub(r"[~{}/\s]", "", pin).upper())]
        source = [c for c, pin, kind in seen if c["type"] == "ic" and not any(c is x for x, _ in waits) or c["type"] in ("connector", "switch", "sensor", "optocoupler", "thermistor", "relay", "other")
                  or c["type"] == "diode" and (far := w.far(c["reference"], net)) and not w.level(far)
                  or c["type"] == "transistor" and re.fullmatch(r"[DCSE]\d?|DRAIN|COLLECTOR|SOURCE|EMITTER", pin.strip().upper())]
        driven += waits
        if driven and not source:
            c = driven[0][0]
            target = f"{c['reference']} ({c.get('value')}, pin {driven[0][1]})" if c["type"] == "ic" else c["reference"]
            out.append(_finding(ctx, "EP-002", comp, "error", True, f"{name}: {label[n]} ({_leaf(net)}) can only read, but it should {'drive' if c['type'] == 'ic' else 'switch'} {target}",
                                f"{why} Nothing else on the net can drive {c['reference']}.", f"Move {_leaf(net)} to a pin that can drive.",
                                [net], f"{c['reference']} never switches", [c["reference"]]))
    return out


def _held(ctx, w, comp, name, used, high):
    """The start-up pin held low, or the memory voltage pin of the ESP32 held high, by a resistor on the board."""
    out = []
    for n, bad in ((high, "ground"), (12, "positive")):
        if n is None or n not in used or bad == "positive" and _family(_names(comp)) is not _CHIPS[-1]:
            continue
        net, others = used[n]
        pulls = {}
        for c, _, _ in others:
            ohms = ctx.parsed_values.get(c["reference"])
            if c["type"] == "resistor" and ohms is not None and (lv := w.level(w.far(c["reference"], net))):
                pulls.setdefault(lv, []).append((ohms, c["reference"]))
        if bad not in pulls or min(pulls[bad])[0] > _WEAK_PULL or len(pulls) > 1:
            continue                                                    # none, a weak one, or a divider: not for this check
        r = min(pulls[bad])[1]
        f = _finding(ctx, "EP-003", comp, "error" if bad == "ground" else "warning", bad == "ground",
                     f"{name} does not start its program: {r} holds GPIO{n} low" if bad == "ground" else f"{name}: {r} pulls GPIO12 up, which sets the memory to 1.8 V at start-up",
                     f"GPIO{n} is read at power-up. Low means download mode, so the chip waits for a new program instead of running." if bad == "ground"
                     else "GPIO12 (MTDI) is read at power-up. High sets the memory supply to 1.8 V, and the usual modules have 3.3 V flash.",
                     f"Connect {r} to {'3.3 V' if bad == 'ground' else 'ground'} instead, or leave it out: the chip has a weak pull of its own the right way.", [net], "The board does not start", [r])
        f["gpio"] = [n]
        out.append(f)
    return out


def _only_boot_parts(w, entry):
    """Nothing but a button, a pull resistor, a capacitor, a programming plug or the usual reset transistor."""
    net, others = entry
    return all(c["type"] in ("switch", "resistor", "capacitor", "jumper", "connector") and (c["type"] != "resistor" or w.level(w.far(c["reference"], net)))
               or c["type"] == "transistor" and re.fullmatch(r"C\d?|D\d?|COLLECTOR|DRAIN", pin.strip().upper()) for c, pin, _ in others) and any(c["type"] in ("switch", "resistor", "transistor") for c, _, _ in others)
