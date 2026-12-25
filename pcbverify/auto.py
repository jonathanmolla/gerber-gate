"""Works out what a board is: voltages, supplies, loads, links, clocks and radios.

Evidence comes from net names, pin names, part values and part numbers, plus a BOM if there is one. Every guess keeps
its reason and a grade: 'known' (written in the files, typed in, or in the part's datasheet), 'typical' (a datasheet limit
that the real value stays below), 'assumed' (an estimate) or 'unknown' (a placeholder that only lets the solver run).
Nothing that rests on an estimate or a placeholder may pass or fail a board.
"""
import csv
import io
import math
import re
import zipfile
from dataclasses import replace
from pathlib import Path
from xml.etree import ElementTree

from . import parts, supplies
from .network import value
from .parts import ASSUMED, KNOWN, TYPICAL, UNKNOWN, used

GROUND = re.compile(r"(^|[/_\-. ])(a|d|p|s|c|e|u|gnd|v)?-?(gnd|vss|ground)\w*($|[/_\-. ])|^/?(0|0v|gnd\w*|earth|chassis|shield)$", re.I)

# Rough peak supply current in mA and the band of any radio, by part family. These are estimates, never proof; figures from datasheets are in parts.LIBRARY.
FAMILIES = [
    (r"ESP32-?S3", 500, 2442e6), (r"ESP32-?C[36]", 350, 2442e6), (r"ESP32", 500, 2442e6), (r"ESP8266|ESP-?12", 400, 2442e6),
    (r"NRF5[234]\w*|BL65[2-4]|MDBT50|BM15\w|BT840\w?|RAK48\d\d", 30, 2442e6), (r"CC26\d\d|CC13\d\d|BGM\d+|EFR32", 40, 2442e6), (r"CYW43\w*|BCM43\w*|AP62\d\d|AW-\w+|RAK4\d+", 400, 2442e6),
    (r"SX12[67]\w*|RFM9\w*|LLCC68|RA-0\d|E22-\w+", 120, 915e6), (r"CC1101|RFM69\w*|SI44\w+", 45, 868e6), (r"MAX-?M\d+|NEO-?M?\d\w*|SAM-?M\d+|L76\w*|L80\w*|ZED-F9\w*|MAX2769", 60, 1575.42e6),
    (r"CM[45]\b|COMPUTE ?MODULE|RASPBERRY", 2500, None), (r"JETSON\w*", 5000, None), (r"SIM7\w+|SIM8\w+|BG9\d\w*|EC2\d\w*|SARA-\w+|LARA-\w+", 2000, 850e6), (r"PN532|RC522|ST25\w+|NFC\w*", 150, 13.56e6),
    (r"RP2040", 100, None), (r"RP2350", 120, None), (r"STM32H\w+", 400, None), (r"STM32[FGLUW]\w+", 120, None), (r"ATMEGA\w+|ATTINY\w+", 25, None), (r"ATSAM\w+|SAMD\w+", 60, None), (r"PIC\d+\w+", 40, None),
    (r"ICE40\w*", 80, None), (r"ECP5\w*|LFE5\w*", 800, None), (r"XC7[AKZS]\w*", 1500, None), (r"XC6S\w*|EP4C\w*|10M\d+\w*", 500, None), (r"CY7C68\w*", 90, None), (r"FE310\w*", 150, None),
    (r"FT232\w*|FT2232\w*|FT601\w*|CP210\w*|CH34\d\w*", 100, None), (r"LAN87\w+|KSZ\d+\w*|DP838\w+|RTL8\w+", 150, None), (r"W25Q\w+|IS25\w+|MX25\w+|GD25\w+|AT25\w+", 25, None),
    (r"USB25\w+|FE1\.1\w*|GL85\w+|CYUSB\w+|USB5\w+", 250, None), (r"MT41\w+|MT40\w+|IS43\w+|K4B\w+|H5T\w+", 300, None), (r"TUSB\w+|HD3SS\w+", 100, None),
    (r"24LC\w+|24AA\w+|24C\d+\w*|TMP\d+\w*|BME\d+\w*|BMP\d+\w*|SHT\w+|LIS\w+|MPU\w+|ICM\w+|ADXL\w+", 5, None), (r"WS28\w+|SK68\w+", 60, None), (r"PAM\d+\w*|MAX98\w+|TPA\d+\w*", 800, None),
    (r"SN74\w+|74\w+|TXB\w+|TXS\w+|PCA\d+\w*|TCA\d+\w*|LM358\w*|LM324\w*|TL07\w*|MCP600\w*|OPA\d+\w*|TLV\d+\w*", 10, None)]
LINEAR = r"AMS1117|LM1117|NCP1117|LD1117|LDL1117|AP2112|AP2114|AP7361\w*|AP211\d|AP22\d\d|MCP170\d|MCP182\d|XC62\d\d|MIC5\d{3}|TPS7\w+|TLV7\w+|LP\d{4}|LT17\d\d|LT30\d\d|ADP1\d\d|HT7\d\d\d|RT9\d{3}|ME6211|NCP\d{3,4}|LM78\w*|LM79\w*|78[LM]?\d\d|L78\w*|LM317|TLV1117|STLQ\w+|LDK\w+|SPX\w+|BD\d+GA|CAT62\d\d|UA78\w+"
SWITCHER = r"TPS5\w+|TPS6[1-9]\w+|TPS82\w+|LMR\w+|LM25\d\d|LM26\d\d|LM5\d{3}|LMZ\w+|MP[12]\d{3}\w*|AP3\d{3}|AP6\d{3,}|AOZ\w+|LT8\w+|LTC3\w+|LTM\w+|SY8\d+|RT8\d+|MCP16\w+|NCP3\w+|XL\d{4}|ST1S\w+|TLV6\w+|MIC2\w+|MAX17\w+|ADP2\w+|BD9\w+|IR38\w+|MT3608|SIC4\w+"
CHARGER = r"MCP738\w+|TP40\w+|BQ2\w+|LTC40\w+|IP53\w+"
BATTERY_NET = r"(^|[/_+\-])(v?bat\w*|vbatt\w*|li-?ion|lipo)"


SIGNAL = r"(vsync|hsync|xtal|(?<![a-z])(sda|scl|gpio|uart|reset|rst|_mux))|(_|\b)(sw|mux|en|sense|sns|flag|flt|pg|ok|good|det|int|sel|on|pwm)\d?$"      # endings of signals that carry a supply's name
EFFICIENCY = 0.9          # a buck converter at full load, when its curve is not known; an estimate
PLUG_IN = r"\bCM[45]\b|COMPUTE ?MODULE|RASPBERRY|JETSON|SODIMM|M\.2|MINIPCIE"      # these get rid of their heat themselves


def is_ground(net):
    return bool(net) and bool(GROUND.search(net))


def volts_from_name(net):
    """Voltage written in a net name: +3V3, VDD_1V2, 12V, 1.8V, VBUS. None if it does not say."""
    n = net.rsplit("/", 1)[-1]
    if n.startswith(("Net-(", "unconnected-")) or re.search(SIGNAL, n, re.I):
        return None
    if m := re.search(r"(?<![0-9A-Za-z.])(?:[A-Z]*?[_+]?)?[Vv]?(\d{1,2})[Vv](\d{1,3})(?!\d)", n) or re.search(r"(\d{1,2})[Vv](\d{1,3})(?![\dA-Za-z])", n):
        return float(f"{m[1]}.{m[2]}")
    if m := re.search(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s?[Vv](?![A-Za-z0-9])", n):
        return float(m[1])
    if m := re.search(r"(?:VDD|VCC|VOUT|V|P)_?(\d)P(\d{1,2})(?!\d)", n, re.I) or re.search(r"(?<!\d)(\d)P(\d{1,2})V?(?!\d)", n):
        return float(f"{m[1]}.{m[2]}")
    if re.search(r"vbus|usb_?v|^\+?vusb", n, re.I):
        return 5.0
    return None


def output_from_mpn(mpn):
    """Fixed output voltage written in a regulator's part number."""
    m = re.search(r"[-_](\d\.\d{1,2})(?!\d)", mpn) or re.search(r"[-_](\d)V(\d)", mpn, re.I)
    if m:
        return float(m[1]) if "." in m[1] else float(f"{m[1]}.{m[2]}")
    if m := re.search(r"(?:XC6\d{3}[A-Z]|HT7\d|ME6211C)(\d)(\d)", mpn, re.I):
        return float(f"{m[1]}.{m[2]}")
    if m := re.search(r"[-_](33|25|18|15|12|50|28|30)(?=[A-Z_\-]|$)", mpn, re.I):
        return int(m[1]) / 10
    if m := re.search(r"(?:LM|L|UA|MC)?78[LM]?(05|06|08|09|10|12|15|24)", mpn, re.I):
        return float(m[1])
    return None


def read_bom(name, raw):
    """BOM as {ref: {column: text}} from .csv, .tsv or .xlsx."""
    if name.lower().endswith(".xlsx"):
        rows = _xlsx(raw)
    else:
        text = raw.decode("utf-8-sig", "replace")
        head = text[:4000]
        rows = list(csv.reader(io.StringIO(text), delimiter=max(",;\t|", key=head.count)))
    pick = None
    for i, r in enumerate(rows[:30]):
        low = [str(c).strip().lower() for c in r]
        k = next((j for j, c in enumerate(low) if re.fullmatch(r"ref(erence)?s?( ?des(ignators?)?)?|designators?|ref\.? ?des\.?|parts?|reference\(s\)|position", c)), None)
        if k is not None and sum(bool(c) for c in low) > 1:
            pick = i, k, low
            break
    if not pick:
        raise ValueError(f"{name}: no column with reference designators (such as 'Reference' or 'Designator') was found")
    i, k, head = pick
    out = {}
    for r in rows[i + 1:]:
        if len(r) > k:
            for ref in re.split(r"[,;\s]+", str(r[k])):
                m = re.fullmatch(r"([A-Za-z]+)(\d+)-(?:[A-Za-z]+)?(\d+)", ref)
                for x in [f"{m[1]}{n}" for n in range(int(m[2]), min(int(m[3]), int(m[2]) + 500) + 1)] if m else [ref]:
                    if x:
                        out[x] = {h: str(c).strip() for h, c in zip(head, r) if h and str(c).strip()}
    return out


def _xlsx(raw):
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    z = zipfile.ZipFile(io.BytesIO(raw))
    if sum(i.file_size for i in z.infolist()) > 100_000_000:
        raise ValueError("the workbook is too large")
    def tree(n):
        data = z.read(n)
        if b"<!DOCTYPE" in data[:2000]:
            raise ValueError("the workbook is not a normal Excel file")
        return ElementTree.fromstring(data)
    words = ["".join(t.text or "" for t in s.iter(f"{{{ns['m']}}}t")) for s in tree("xl/sharedStrings.xml").findall("m:si", ns)] if "xl/sharedStrings.xml" in z.namelist() else []
    sheet = sorted(n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))[0]
    rows = []
    for r in tree(sheet).iter(f"{{{ns['m']}}}row"):
        row = []
        for c in r.findall("m:c", ns):
            col = 0
            for ch in re.match(r"[A-Z]+", c.get("r", "A"))[0]:
                col = col * 26 + ord(ch) - 64
            row += [""] * (col - len(row))
            v = c.find("m:v", ns)
            t = "".join(x.text or "" for x in c.iter(f"{{{ns['m']}}}t"))
            row[col - 1] = words[int(v.text)] if c.get("t") == "s" and v is not None else t or (v.text if v is not None else "")
        rows.append(row)
    return rows


class Facts:
    """Everything known about one board."""

    def __init__(self, b, bom=None, labels=None):
        b = replace(b, parts=dict(b.parts), info={r: dict(i) for r, i in b.info.items()})      # what is learnt here must not change the board itself
        self.b, self.bom, self.labels, self.own_value = b, bom or {}, labels or {}, dict(b.parts)
        for r, row in self.bom.items():
            if r in b.info and any(re.search(r"\bdn[pf]\b|do not (populate|place|fit)", v, re.I) or (k in ("dnp", "dnf") and v.lower() not in ("0", "no", "false")) for k, v in row.items()):
                b.info[r]["dnp"] = True
        for r in b.info:                                   # a value that was typed, or one from the parts list where the board has none
            row = next((v for k, v in self.bom.get(r, {}).items() if k.strip().lower() in ("value", "comment")), "")
            if self.labels.get(r, {}).get("value"):
                b.parts[r] = self.labels[r]["value"]
            elif parts.readable(r, b.parts.get(r, "")) is None and parts.readable(r, row) is not None:
                b.parts[r] = row
        found = {r: parts.number_of(b.info[r], self.bom.get(r, {}), self.labels.get(r)) for r in b.info}
        self.name, self.name_from = {r: x[0] for r, x in found.items()}, {r: x[1] for r, x in found.items()}
        self.odd_pads = {}
        for r, i in b.info.items():                        # a transistor's datasheet knows its pads better than the names on the board, which may be missing or wrong
            pads = (parts.library(self.name[r], parts.FETS)[1] or {}).get("pads", {})
            if pads and pads.keys() <= i["pins"].keys():
                wrong = {n: name for n, (_, name) in i["pins"].items() if n in pads and re.fullmatch(r"(g|d|s|gate|drain|source)\d*", name, re.I) and name[0].upper() != pads[n]}
                if wrong:
                    self.odd_pads[r] = wrong
                else:
                    i["pins"] = {n: (net, pads.get(n, name)) for n, (net, name) in i["pins"].items()}
        self.by_net = {}
        for p in b.pads:
            self.by_net.setdefault(p.net, []).append(p)
        self.ground = {n for n in {*self.by_net, *(q.net for q in b.fills)} if is_ground(n)}
        area = {}
        for f in b.fills:
            area[f.net] = area.get(f.net, 0) + _area(f.pts)
        self.area = area
        if not self.ground and area:
            left = {n: a for n, a in area.items() if n and volts_from_name(n) is None}       # a net named +3V3 is a supply, however large its pour
            self.ground = {max(left, key=left.get)} if left else set()
        self.main_ground = max(self.ground, key=lambda n: (area.get(n, 0), len(self.by_net.get(n, []))), default=None)
        self.rails = {}
        self.back = supplies.returns(self)
        self._regulators()
        self._rails()
        self._loads()
        self._clocks()
        self._radios()

    def fitted(self, ref):
        return ref in self.b.info and not self.b.info[ref]["dnp"]

    def plug_in(self, ref):
        return bool(re.search(PLUG_IN, f"{self.name[ref]} {self.b.parts.get(ref, '')} {self.b.info[ref]['lib']}", re.I))

    def pins(self, ref):
        return self.b.info[ref]["pins"]

    def pin(self, ref, pattern):
        """(pad number, net) of the first pin whose name matches."""
        return next(((n, net) for n, (net, name) in self.pins(ref).items() if net and re.search(pattern, name, re.I)), None)

    def family(self, ref):
        text = f"{self.name[ref]} {self.b.parts.get(ref, '')} {self.b.info[ref]['lib'].split(':')[-1]}".upper()
        return next(((ma, band, pat) for pat, ma, band in FAMILIES if re.search(r"(?<![A-Z0-9])(?:" + pat + ")", text)), None)

    # ------------------------------------------------------------ power

    def _regulators(self):
        self.regs = {}
        for r in self.b.info:
            text = f"{self.name[r]} {self.b.parts.get(r, '')}".upper()
            kind = next((k for k, pat in (("charger", CHARGER), ("linear", LINEAR), ("switching", SWITCHER)) if re.search(r"(?<![A-Z0-9])(?:" + pat + ")", text)), None)
            if not self.fitted(r) or r[:1] in "RCLDJ":
                continue
            i, o = self.pin(r, r"^(p?v_?in\w*|in\d?|vi|vcc_?in|vdd)$"), self.pin(r, r"^(v_?out\w*|out\d?|vo|vreg\w*)$")
            sw = self.pin(r, rf"^({supplies.SWITCH_PIN})$")
            single = None
            if sw and (kind == "switching" or self.pin(r, r"^(fb|vsns|vsense)\w*$")):
                coil = next((q for p in self.by_net.get(sw[1], []) if p.ref[:1] == "L" for q in self.b.pads if q.ref == p.ref and q.net != sw[1]), None)
                single = coil and supplies.converter(self, coil.ref)
                if coil and i and coil.net == i[1]:         # a boost converter: its coil hangs on the input
                    coil = None
                    if not o or o[1] == i[1]:
                        coil = next((q for p in self.by_net[sw[1]] if (d := supplies.diode(self, p.ref)) and d[0] == sw[1] for q in self.by_net[d[1]] if q.ref == p.ref), None)
                o, kind = ((sw[0], coil.net) if coil else o), "switching"
                source = coil.name if coil else (f"{r}.{o[0]}" if o else None)
            else:
                source = f"{r}.{o[0]}" if o else None
            role = lambda p: self.b.info[r].get("roles", {}).get(p[0], "")
            if kind is None and i and o and i[1] != o[1] and self.pin(r, r"gnd|vss") and self.pin(r, r"^(p?v_?in\w*|in\d?|vi)$") \
                    and (role(o) == "power_out" or 3 <= len(self.pins(r)) <= 8 and (role(i), role(o)) != ("input", "output")):
                kind = "linear"                            # a small part with an input, an output and ground, or one whose output is marked as power. One that calls its input VDD uses the power itself
            if kind == "charger":
                o = o or self.pin(r, r"^v?bat\w*$")
                source = f"{r}.{o[0]}" if o else None
            if not kind or not o or not source or (i and i[1] == o[1]) or o[1] in self.ground:
                continue
            v, why = output_from_mpn(self.name[r]) if kind == "linear" else None, "its part number"
            code = (parts.library(self.name[r])[1] or {}).get("vout")
            if code and (m := re.search(code, self.name[r], re.I)):
                v = float(f"{m[1]}.{m[2]}")
            if v is None:
                v, why = self._divider(r, o[1]), "its feedback resistors"
            enter = single["in"].name if single and i and single["in"].net == i[1] and single["out"].name == source else f"{r}.{i[0]}" if i else None      # with a separate transistor the current goes through that
            self.regs[r] = {"kind": kind, "in": i[1] if i else None, "in_pad": enter, "out": o[1], "source": source, "volts": v, "why": why, "sw": sw[1] if sw else None, "found": "its part number and pins"}
        known = {x["sw"] for x in self.regs.values()} | {x["out"] for x in self.regs.values()}
        for r in self.b.info:                              # converters whose controller is unknown, or made of single parts
            c = supplies.converter(self, r) if supplies.is_("L", r) and self.fitted(r) else None
            if c and not {c["sw"], c["out"].net} & known:
                known |= {c["sw"], c["out"].net}
                ref = c["in"].ref if c["in"].ref not in self.regs else r
                self.regs[ref] = {"kind": "switching", "in": c["in"].net, "in_pad": c["in"].name, "out": c["out"].net, "source": c["out"].name, "volts": None, "why": "", "sw": c["sw"], "found": f"coil {r}, which is switched at {c['sw']}"}

    def _divider(self, r, out):
        fb = self.pin(r, r"^(v?fb\w*|adj\w*|vsns\w*|vsense\w*)$")
        if not fb:
            return None
        top = bottom = None
        for p in self.by_net.get(fb[1], []):
            if p.ref[:1] == "R" and self.fitted(p.ref):
                o = next((q for q in self.b.pads if q.ref == p.ref and q.net != fb[1]), None)
                k, x = value(self.b.parts.get(p.ref, ""))
                if o and x and k in ("R", None):
                    top, bottom = (x, bottom) if o.net == out else (top, x if o.net in self.ground else bottom)
        named = volts_from_name(out)
        if top and bottom:
            tries = {ref: ref * (1 + top / bottom) for ref in (0.5, 0.6, 0.765, 0.8, 1.0, 1.21, 1.225, 1.25)}
            if named:                                  # the name decides which reference voltage the part has
                best = min(tries.values(), key=lambda v: abs(v - named))
                return round(best, 3) if abs(best / named - 1) < 0.08 else None
        return None

    def named(self, net):
        """What the name of a net says: "name" of a supply, "volts" if it only holds a voltage, "signal", or nothing."""
        base = net.rsplit("/", 1)[-1]
        if re.search(SIGNAL, net, re.I):
            return "signal"
        if volts_from_name(net) is not None:
            return "name" if re.match(r"[+V]", base, re.I) else "volts"
        supply = r"(\+?(v(cc|dd|in|sys|bus|out|mot|ref)|vdda|avdd)|\+v(?!se?ns))\w*"
        if re.search(BATTERY_NET, base, re.I) and not net.endswith("-") or re.fullmatch(supply, base, re.I):
            return "name"
        return "volts" if re.fullmatch(supply + r"\+", base, re.I) else ""          # VOUT+ may also be half of a pair of signals

    def _rails(self):
        for n, found in supplies.find(self).items():
            ps = self.by_net[n]
            v, why, grade = volts_from_name(n), "its name", KNOWN
            reg = next((r for r, x in self.regs.items() if x["out"] == n), None)
            if reg and self.regs[reg]["volts"]:
                v, why = self.regs[reg]["volts"], f"{reg}, from {self.regs[reg]['why']}"
            usb = lambda ref: re.search(r"usb|type-?c", self.b.info[ref]["lib"] + self.b.parts.get(ref, "") + self.name[ref] + ref, re.I)
            if v == 5 and not re.search(r"\d", n.rsplit("/", 1)[-1]) and found["source_why"].startswith("connector") and not usb(found["source"].rsplit(".", 1)[0]):
                v = None                                   # VBUS from anything but a USB socket may be the supply of a motor drive, of any voltage
            up = self.rails.get(found["up"])
            if v is None and up and up["volts"]:           # a part in series passes the voltage on; a transistor may be off and a diode loses some
                v, origin = up["volts"], up.get("origin") or f"that of {found['up']}, {up['why']}"
                why = found["origin"] = origin
                grade = ASSUMED if supplies.diode(self, found["through"]) or supplies.channel(self, found["through"]) is not None else up["grade"]
            if v is None and re.search(BATTERY_NET, n.rsplit("/", 1)[-1], re.I) and not n.endswith("-"):
                v, why, grade = 4.2, "a lithium cell at full charge", ASSUMED
            if v is None and any(p.ref[:1] in "JPX" and re.fullmatch(r"vbus\w*", self.pins(p.ref).get(p.number, ("", ""))[1], re.I) for p in ps):
                v, why, grade = 5.0, "a USB connector's VBUS pin", KNOWN
            self.rails[n] = {"volts": v, "why": why if v is not None else "not stated anywhere", "grade": grade if v is not None else ASSUMED, "reg": reg, "loads": {}, "area": self.area.get(n, 0), **found}
        for n in reversed(list(self.rails)):               # and the other way: before a resistor, bead, fuse or coil in series the voltage is that of the supply behind it
            r = self.rails[n]
            up = self.rails.get(r["up"])
            if up and up["volts"] is None and r["volts"] and r["grade"] == KNOWN and re.match(r"(R|FB|F|L)\d", r["through"] or ""):
                up.update(volts=r["volts"], grade=KNOWN, why=f"that of {n} behind {r['through']}, {r['why']}")
        for r, x in self.regs.items():
            if x["in"] in self.rails:
                self.rails[x["in"]].setdefault("feeds", []).append(r)
        for n, r in self.rails.items():
            if r["up"] in self.rails:
                self.rails[r["up"]].setdefault("passes", {}).setdefault(r["through"], []).append(n)

    def _loads(self):
        order = sorted(self.rails, key=lambda n: sum(1 for x in self.regs.values() if x["in"] == n))
        for n in order:
            rail = self.rails[n]
            for p in self.by_net[n]:
                r = p.ref
                if r != (rail["source"] or "").rsplit(".", 1)[0] and r[:1] in "JPX" and self.fitted(r) and re.search(r"usb", self.b.info[r]["lib"] + self.b.parts.get(r, "") + self.name[r], re.I) and (rail["volts"] or 5) == 5:
                    rail["loads"].setdefault(r, {"pads": [], **self._socket(r, *(parts.outlet(self, r, rail["reg"], n) or (500, ASSUMED, "a USB port, which may deliver 500 mA")))})["pads"].append(p.name)
                    continue
                if r[:1] in "CRLJFTXYKBS" and not re.match(r"^(IC|U)", r) or not self.fitted(r) or r == (rail["source"] or "").rsplit(".", 1)[0] or r == rail["reg"] or re.match(r"^(D|TP|H|MH|FB|JP|P|CN|Q|LOGO)\d*", r):
                    continue
                if any(x["in"] == n for q, x in self.regs.items() if q == r):
                    continue
                f = self.family(r)
                if not f and (not re.match(r"^(U|IC|M|MOD|MODULE|A|N)\d", r, re.I) or re.search(r"connector|header|socket|terminal|jst|mount", self.b.info[r]["lib"], re.I) or len(self.pins(r)) < 3):
                    continue
                on = {}
                for net, name in self.pins(r).values():
                    on.setdefault(net, []).append(name)
                on.setdefault(n, [""])                   # two pads of one number may lie on two nets
                has_side = {net for net, names in on.items() if any(re.search(parts.SIDE_PIN, x, re.I) for x in names)}
                side = {net for net, names in on.items() if all(re.search(parts.SIDE_PIN, x, re.I) for x in names)}      # nothing but side pins on it
                rails_of = {net for net in on if net in self.rails} - side
                k = len(self.pins(r))
                own, typed = parts.library(self.name[r])[1] or {}, self.labels.get(r, {}).get("ma")
                sheet = parts.draws(own, on[n])
                if n in side:                             # only the figures for these very pins hold, and a pin without one may take more
                    fig = [x for x in on[n] if parts.figured(own, x)]
                    sheet = parts.draws(own, fig) if fig else None
                    if sheet and len(fig) < len(on[n]) and sheet[0] < 1:
                        sheet = None
                chip = typed is not None or not sheet or sheet[3] == parts.whole(own)      # an amount for the chip as a whole, not for this supply alone
                main = lambda net: any(parts.main_pin(own, x) for x in on[net])
                ma, grade, why = ((typed, KNOWN, "typed in") if typed is not None else sheet[:3] if sheet else
                                  (f[0], ASSUMED, "a rough estimate for this family") if f and self.name[r] else (5 if k <= 10 else 20 if k <= 32 else 50, UNKNOWN, "not known; a placeholder" + ("" if self.name[r] else ", because the part is not identified")))
                mains = [x for x in rails_of if main(x)] or list(rails_of)      # where no pin's name says which is a supply, any may be
                counted = [x for x in mains if typed is not None or not (y := parts.draws(own, on[x])) or y[3] == parts.whole(own)]
                more = {}
                if not chip:                                  # its datasheet gives a figure for this supply alone
                    more = {"every": {n}}
                    if sheet[3]:
                        more["chips"] = {r: (sheet[3] / 1000, parts.whole(own) / 1000)}
                elif n in side and not (sheet and typed is None):
                    ma, grade, why = 1, UNKNOWN, "not known; a placeholder"
                elif n in counted:                            # all of it may come in through any one of its supplies
                    part = (sheet[3] if sheet and typed is None else ma) / 1000
                    more = {"own": grade, "chips": {r: (part, part)}, "every": {x for x in (rails_of if own else on) if x in self.rails and not all(re.fullmatch(supplies.SENSE_PIN, y, re.I) for y in on[x])}}      # every: all supplies it may come from
                    if len(counted) > 1:                      # an upper limit then, so nothing fails on it
                        grade, why = TYPICAL if typed is not None or sheet else grade, why + ", counted on each of its supplies"
                else:                                         # no supply pin of it is here: share by the number of pins
                    over = (rails_of - has_side) | {n}
                    if len(over) > 1:
                        ma *= len(on[n]) / sum(len(on[x]) for x in over)
                        if typed is not None or sheet:
                            grade, why = ASSUMED, "a share of the chip's current by its number of pins; no supply pin of it is here"
                rail["loads"].setdefault(r, {"pads": [], "amps": ma / 1000, "grade": grade, "why": why, **more})["pads"].append(p.name)
            self._sockets(n, rail)
        done = {}
        def total(n):                                      # regulators draw what their own output needs, and parts in series what is drawn behind them
            if n in done:
                return done[n]
            rail, done[n] = self.rails[n], 0               # 0 ends a loop
            for r in rail.get("feeds", []):
                x = self.regs[r]
                out = x["out"]
                if out not in self.rails or out == n:
                    continue
                i_out, vi, vo = total(out), rail["volts"], self.rails[out]["volts"]
                worst, why = min((l["grade"] for l in self.rails[out]["loads"].values()), key=[UNKNOWN, ASSUMED, TYPICAL, KNOWN].index, default=UNKNOWN), f"feeds {out}"
                own = parts.library(self.name[r])[1] or {}
                set_ = parts.charge_current(self, r) if x["kind"] == "charger" else None
                low, least = own.get("eff", (None, 0))
                curve = low if vo and vo >= least else None
                if x["kind"] == "charger":                  # the charge current is what its resistor sets, whatever hangs on the battery
                    i_out, worst, why = (set_[0] / 1000, KNOWN, f"charge current set by {set_[1][0]}") if set_ else (max(i_out, 0.1), UNKNOWN, "charge current not known; a placeholder")
                if x["kind"] == "switching" and worst != UNKNOWN:
                    worst = ASSUMED if curve is None or worst == ASSUMED else TYPICAL      # without its curve, the efficiency is an estimate
                eff = curve or EFFICIENCY
                i_in = i_out if x["kind"] != "switching" or not vi or not vo else i_out * vo / vi / eff
                rail["loads"][r] = {"pads": [x["in_pad"]], "amps": i_in, "grade": worst, "why": why}
                empty = own.get("trickle", 0.64) * 4.2      # full current starts at this cell voltage, which is when a linear charger is hottest
                loss = (vi - vo) * i_out if x["kind"] == "linear" and vi and vo else (1 / eff - 1) * (vo or 0) * i_out if x["kind"] == "switching" or x["sw"] else (vi - empty) * i_out if x["kind"] == "charger" and vi else 0
                x.update(amps=i_out, watts=max(0, loss), grade=worst)
            for ref, nets in rail.get("passes", {}).items():
                on = {}                                    # what leaves and comes back through one part, as at a motor, counts once
                for m in nets:
                    total(m)
                    for k, l in self.rails[m]["loads"].items():
                        on[k] = max(on.get(k, l), l, key=lambda l: l["amps"])
                if on:
                    old = rail["loads"].get(ref, {"pads": [p.name for p in self.by_net[n] if p.ref == ref], "amps": 0, "grade": KNOWN, "why": ""})
                    amps = parts.once(on.values())[0]
                    worst = min((old["grade"], *(l["grade"] for l in on.values())), key=[UNKNOWN, ASSUMED, TYPICAL, KNOWN].index)
                    all_, chips = parts.once([old, *on.values()])
                    rail["loads"][ref] = {**old, "amps": all_, "chips": chips, "passed": amps, "grade": worst, "why": f"{old['why']}; passes it on to {', '.join(nets)}".lstrip("; ")}
            done[n] = parts.once(rail["loads"].values())[0]
            return done[n]
        for n in self.rails:
            self.rails[n]["amps"] = total(n)
        links = supplies.links(self)
        for n, r in self.rails.items():                    # amps is the most a supply gives, least what is sure; a loop is cut short in amps
            r["least"] = min(parts.least(self, n, links), r["amps"])

    def _sockets(self, n, rail):
        """Connectors that may take current from a supply. A chip beside them is surer, so then only connectors with nothing but supplies on them count, and where power comes in none, unless their current is typed in."""
        source = (rail["source"] or "").rsplit(".", 1)[0]
        refs = {r: [p.name for p in self.by_net[n] if p.ref == r] for r in dict.fromkeys(p.ref for p in self.by_net[n]) if supplies.connector(self, r) and r != source and r not in rail["loads"]}
        if rail["reg"] and self.regs[rail["reg"]]["kind"] == "charger":
            if refs and not rail["loads"]:
                ref, got = next(iter(refs)), parts.charge_current(self, rail["reg"])
                rail["loads"][ref] = {"pads": refs[ref][:1], **(self._socket(ref, got[0], KNOWN, f"the battery, charged at the current set by {got[1][0]}") if got else self._socket(ref, 100, UNKNOWN, "leaves through this connector; not known, a placeholder"))}
            return
        typed = {r for r in refs if self.labels.get(r, {}).get("ma") is not None}
        if rail["source_why"].startswith("connector") and (rail["loads"] or rail.get("feeds") or rail.get("passes")):
            refs = {r: x for r, x in refs.items() if r in typed}
        elif rail["loads"]:
            power = lambda r: all(net in self.rails or net in self.back for net, _ in self.pins(r).values() if net and not net.startswith("unconnected-"))
            refs = {r: x for r, x in refs.items() if r in typed or power(r)}
        for r, pads in refs.items():
            rail["loads"][r] = {"pads": pads, **self._socket(r, *(parts.outlet(self, r, rail["reg"], n) or (100 / max(1, len(refs.keys() - typed)), UNKNOWN, "leaves through this connector; not known, a placeholder")))}

    def _socket(self, ref, ma, grade, why):
        typed = self.labels.get(ref, {}).get("ma")
        return {"amps": ma / 1000, "grade": grade, "why": why} if typed is None else {"amps": typed / 1000, "grade": KNOWN, "why": "typed in"}

    def setup(self, ambient=25.0):
        """Rails and hot parts in the form the solver takes."""
        out = {"board": {"ambient_c": ambient}, "rail": [], "part": [], "left": {}}      # left: supplies that cannot be solved, with the reason
        g = self.main_ground
        gnd = lambda ref: [p for p in self.by_net.get(g, []) if p.ref == ref][:12]
        find = lambda name, net: [p for p in self.by_net[net] if p.name == name]
        for n, r in self.rails.items():
            loads = {k: l for k, l in r["loads"].items() if l["amps"] >= 0.001}
            if not r["source"] or not loads:
                out["left"][n] = "no source was recognised" if not r["source"] else "its loads draw less than 1 mA" if any(l["amps"] for l in r["loads"].values()) else "no part that draws from it was recognised"
                continue
            src = find(r["source"], n)
            if r["through"]:                               # the current comes through all pads of a part in series
                src = [p for p in self.by_net[n] if p.ref == r["through"]] if r["through"] not in self.regs and n not in self.drivers else src
            if not src:
                continue
            # A chip's current counted on two supplies reaches the solver twice where their copper is shared, here and in the ground. That only adds drop and heat,
            # so it can make a result look worse, never better. analyse turns a FAIL with a figure into INCONCLUSIVE; a FAIL without one is a break, whatever the current.
            rows = []
            for ref, l in sorted(loads.items(), key=lambda x: -x[1]["amps"])[:12]:
                ps = [p for name in dict.fromkeys(l["pads"]) for p in find(name, n)]
                if ps and not {p.name for p in ps} & {p.name for p in src}:
                    rows.append({"name": ref, "at": ps, "amps": l["amps"], "ground": gnd(ref), "max_drop_mv": 1000 * 0.03 * (r["volts"] or 3.3), "chips": l.get("chips", {})})
            root = r
            while root["up"] in self.rails:                # the return current goes back to where the supply started
                root = self.rails[root["up"]]
            sg = gnd(src[0].ref) or (gnd(r["reg"]) if r["reg"] else []) or gnd((root["source"] or "").rsplit(".", 1)[0]) or (gnd(root["reg"]) if root["reg"] else [])
            if not rows:
                out["left"][n] = "what draws from it sits on the pad it comes from"
            else:
                out["rail"].append({"net": n, "volts": r["volts"], "source": src, "ground": sg, "load": [{**l, "ground": l["ground"] if sg else []} for l in rows]})
        for ref, x in self.regs.items():
            if x.get("watts", 0) > 0.01 and x["grade"] != UNKNOWN:
                out["part"].append({"ref": ref, "watts": x["watts"]})
        out["unheated"] = sorted({ref for r in self.rails.values() for ref, l in r["loads"].items() if used(l) and (not r["volts"] and used(l) >= 0.01 or l["grade"] == UNKNOWN)
                                  and ref[:1] not in "JPX" and not self.plug_in(ref)} | set(parts.missing(self)))
        whole = {}                                        # a chip's current as a whole heats it once, on however many supplies it is counted
        for n, r in self.rails.items():
            for ref, l in r["loads"].items():
                if ref not in self.regs and ref[:1] not in "JPX" and not self.plug_in(ref) and l["grade"] != UNKNOWN and (r["volts"] or 0) * used(l) > 0.05:
                    watts = r["volts"] * used(l)
                    part, most = l.get("chips", {}).get(ref, (0, 1))
                    if part == most:
                        watts, whole[ref] = max(0, watts - whole.get(ref, 0)), max(watts, whole.get(ref, 0))
                    old = next((p for p in out["part"] if p["ref"] == ref), None)
                    if old:
                        old["watts"] += watts
                    else:
                        out["part"].append({"ref": ref, "watts": watts})
        return out

    # ------------------------------------------------------------ clocks and radios

    def _clocks(self):
        self.clocks = {}
        for r in self.b.info:
            text = f"{self.b.parts.get(r, '')} {self.name[r]}"
            if self.fitted(r) and (re.match(r"^(Y|X|XTAL|OSC)\d", r) or re.search(r"crystal|oscillator|xtal|tcxo", self.b.info[r]["lib"] + text, re.I)):
                if m := re.search(r"(\d+(?:\.\d+)?)\s*(k|M)(?:Hz)?(?![a-z])", text, re.I):
                    self.clocks[r] = float(m[1]) * (1e6 if m[2] == "M" or m[2] == "m" else 1e3)

    def _radios(self):
        self.radios = {}
        for r in self.b.info:
            f = self.family(r)
            if f and f[1] and self.fitted(r) and r[:1] not in "RCLJ" and len(self.pins(r)) > 3:
                lib = (self.b.info[r]["lib"] + self.b.parts.get(r, "") + self.name[r]).upper()
                module = bool(re.search(r"WROOM|WROVER|MINI-1|MODULE|MDBT50|BM15|BT840|BL65\d|RFM\d|RA-0\d|E22-|ESP-12|RAK\d", lib)) or len(self.b.info[r]["body"]) and _span(self.b.info[r]["body"]) > 14
                self.radios[r] = {"hz": f[1], "module": bool(module), "own_antenna": bool(module) and not re.search(r"WROOM-\w+U|MINI-1U|-U\b|-U-", lib) and not self.pin(r, r"^(ant|rf)\w*$")}


def _area(pts):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2


def _span(pts):
    xs, ys = zip(*pts)
    return max(max(xs) - min(xs), max(ys) - min(ys))
