"""PN-007  the part number is made in another package than the footprint is drawn for.

Two sources: the letters that TI, Microchip and ST put behind the part number for the package, and KiCad's symbol library, whose symbols name the footprints that a part fits.
Only packages whose leads cannot meet are told apart: SOT-23 against SOD-123, a 0.5 mm MSOP against a 1.27 mm SOIC. Body widths and lead lengths are not compared."""
from __future__ import annotations

import re

import kicad_symbols
from detector_helpers import is_fitted

# what a footprint or package name says about the leads
_KINDS = (
    ("SOT-563", r"SOT-?(?:563|553|583|666)|SOT-5X3"), ("SOT-523", r"SOT-?523|SC-?75|SC-?89"), ("SC-70", r"SOT-?(?:323|353|363)|SC-?70"),
    ("SOT-23", r"SOT-?23|TSOT-?23|SC-?59|SOT-?25(?!\d)|SOT-?26(?!\d)|TO-?236|TSOP-?[56](?!\d)"), ("SOT-223", r"SOT-?223|TO-?261"), ("SOT-89", r"SOT-?89|TO-?243"),
    ("SOD-123", r"SOD-?123"), ("SOD-323", r"SOD-?323"), ("SOD-523", r"SOD-?523"), ("SOD-923", r"SOD-?923"), ("MELF", r"MELF|SOD-?80"),
    ("SMC", r"(?<![A-Z])SMC(?![A-Z])|DO-?214AB"), ("SMB", r"(?<![A-Z])SMB(?![A-Z])|DO-?214AA"), ("SMA", r"(?<![A-Z])SMA(?![A-Z])|DO-?214AC"),
    ("a fine-pitch package such as MSOP or TSSOP", r"MSOP|VSSOP|TSSOP|SSOP|QSOP|USOP|[µU]MAX"), ("a no-lead package such as QFN or SON", r"QFN|DFN|LFCSP|(?<![A-Z])[VWUX]?SON|LGA|LCC"), ("QFP", r"QFP"),
    ("SOIC", r"SOIC|(?<![A-Z])SO-?\d|(?<![A-Z])H?SOP"), ("DIP", r"DIP"), ("a TO package", r"(?<![A-Z])TO-?\d"), ("BGA", r"BGA|CSP|WLP"))
# Texas Instruments: package letters before the packing letter (TI "Packaging terminology", package designators)
_TI = re.compile(r"(?:TPS|TLV|TPD|TPA|TS5A|TXS|TXB|TXU|INA|OPA|LMV|LMR|LMZ|BQ|DRV|SN\d\d|ADS|DAC|TMP|TCA|PCA95|REF|UCC|ISO|LP59|LM\d)[A-Z0-9]*?\d[A-Z]{0,2}?(DBV|DBZ|DCK|DCN|DDF|DGK|DGS|DGN|DGQ|DCU|DBQ|DBT|PWP|(?<![D-Z])PW|DDA|DRL|DRV|RPW|DPW|DQN|RUN|RVC|DSG|DRC|DSK|DSQ|RGT|RGE|RSM|RTE)[RT]?(?:G4|E4|Q1)?")
_TI_KIND = {**dict.fromkeys(("DBV", "DBZ", "DCN", "DDF"), "SOT-23"), "DCK": "SC-70", "DRL": "SOT-563", "DDA": "SOIC",
            **dict.fromkeys(("DGK", "DGS", "DGN", "DGQ", "DCU", "DBQ", "DBT", "PWP", "PW"), _KINDS[14][0]), **dict.fromkeys(("DRV", "RPW", "DPW", "DQN", "RUN", "RVC", "DSG", "DRC", "DSK", "DSQ", "RGT", "RGE", "RSM", "RTE"), _KINDS[15][0])}
# Diodes Incorporated and Nexperia sell the plain BAT54, BAT54A, BAT54C and BAT54S in SOT-23 only (Diodes DS11005; Nexperia BAT54 series data sheet)
_BAT54 = re.compile(r"BAT54[ACS]?(?:-7-F|-13-F|,\d{3}|LT1G)")
# KiCad's library names one or two packages of a part, and many parts are sold in more. It counts only when the part has fine or hidden leads there and wide ones on the board:
# such a chip rarely comes in a big package too. Logic families come in everything.
_FINE = {_KINDS[14][0], _KINDS[15][0], "BGA"}
_WIDE = {"SOIC", "DIP", "SOT-23", "SOT-223", "SOT-89", "a TO package"}
_LOGIC = re.compile(r"(?:SN|CD|MC|HEF|HCF|M)?(?:74|54|4[05]\d\d)")
_BOARD = re.compile(r"module|breakout|board|socket|adapter|header|carrier|conn", re.I)


def kinds(text):
    text = str(text or "").upper().replace("_", " ")
    out = []
    for name, pattern in _KINDS:
        if re.search(pattern, text):
            out.append(name)
            text = re.sub(pattern, " ", text)
    return out


def _number_of_leads(text):
    m = re.search(r"(?:SOT-?23|SOT-?\d{3}|SOIC|SOP|SON|DFN|QFN|QFP|DIP|SO)-?(\d+)", str(text or "").upper().replace("SOT-23-", "SOT23-"))
    return int(m[1]) if m else None


def check_packages(ctx, w):
    from gate_checks import _finding, _label
    out, by_part = [], {}
    for comp in ctx.components:
        footprint = str(comp.get("footprint") or "").rpartition(":")[2]
        if comp["type"] not in ("ic", "transistor", "diode", "led", "other") or not is_fitted(comp) or not footprint or _BOARD.search(footprint):
            continue
        have = kinds(footprint)
        if len(have) != 1:
            continue
        numbers = [n.upper() for n in (str(comp.get("mpn") or ""), (str(comp.get("value") or "").split() or [""])[0]) if n and re.search(r"\d", n)]
        by_part.setdefault((tuple(numbers), footprint, have[0]), []).append(comp)
    for (numbers, footprint, have), comps in by_part.items():
        want = source = None
        for n in numbers:
            if m := _TI.fullmatch(n):
                want, source = {_TI_KIND[m[1]]}, f"{n} ends in {m[1]}, TI's letters for that package."
            elif _BAT54.fullmatch(n):
                want, source = {"SOT-23"}, "Diodes Incorporated (DS11005) and Nexperia make this part number in SOT-23 only."
            if want:
                break
        sure = bool(want)
        if not want and have in _WIDE:
            for n, symbols in kicad_symbols.find({n for n in numbers if not _LOGIC.match(n)}).items():
                fits = [s for s in symbols if s["footprints"]]
                named = [set(kinds(p)) for s in fits for p in s["footprints"]]
                if fits and named and all(len(k) == 1 and k <= _FINE for k in named):
                    want, source = set().union(*named), f"KiCad's library has {fits[0]['library']}:{fits[0]['name']} for {' or '.join(dict.fromkeys(p for s in fits for p in s['footprints']))}."
                    break
        if not want or have in want:
            continue
        out.append(_finding(ctx, "PN-007", comps[0], f"{_label(comps[0])} is made in {' or '.join(sorted(want))}, and its footprint {footprint} is {have}",
                            f"{source} The leads do not land on these pads." if sure else f"{source} The maker may also sell it in this package; that has to be looked up.",
                            "Compare the order code in the datasheet with the footprint. Change the footprint, or order the version that fits it.", [], False, "The part cannot be soldered on",
                            [c["reference"] for c in comps[1:]], severity="error" if sure else "warning"))
    return out
