"""One finding per board for a small remark that repeats, with every place kept in it.

VP-001 (via in a pad), BV-001 (via near the edge) and CC-002 (thin signal track) each say one thing about how
the board was drawn. Reported place by place they made up 411 of 1079 errors and warnings on 27 boards.
NT-001 joins only the pins that may stay open (`unused_pin`): 69 of 398 lines on 15 other boards.
IO-001 is advice on radio noise: 20 of 283 lines on the same 15 boards.
A remark that occurs once is left as it was.
_LISTS are ordinary findings that are joined only when a board has many of them, as an unfinished one does: on 26 boards
with known faults, 127 lines about one board's missing tracks hid the rest. Errors and warnings are never mixed.
"""

from __future__ import annotations

import collections
import re

_KEEP = {
    "VP-001": ("component", "pad", "via_x", "via_y", "tented", "nets"),
    "BV-001": ("via_x", "via_y", "edge_clearance_mm"),
    "CC-002": ("net", "min_track_width_mm", "max_track_width_mm", "copper_layers", "segment_count", "via_count"),
    "NT-001": ("unused_pin", "summary", "components", "detector", "nets", "pins", "net_display_name", "pin_type", "pin_name"),
    "IO-001": ("summary", "components", "description", "detector", "category", "confidence", "recommendation", "nets", "fix_params"),
}
# rule: (how many it takes, what is said of them, "{n}" being the number, advice or None for that of the first)
_LISTS = {
    "NT-002": (4, "{n} parts have an end that connects to nothing", "Look for missing wires and misspelt labels at these parts, and mark the ends that are meant to stay open with KiCad's no-connect flag."),
    "RT-001": (12, "{n} nets are not fully connected", "Route these nets. With this many the board looks unfinished; check it again when it is routed."),
    "PM-002": (4, "{n} parts are {kind}", None),
    "PM-001": (6, "{n} pairs of parts overlap", "Move these parts apart, or correct their courtyards if the parts themselves fit."),
    "XV-002": (4, "{n} parts have {kind}", "Update PCB from schematic, so that both say the same."),
    "XV-003": (4, "{n} parts have another footprint on the board than in the schematic", "Update PCB from schematic, or assign the board's footprints to the symbols."),
    "XV-004": (4, "{n} parts have another part number on the board than in the schematic", None),
    "RP-002": (4, "{n} nets have little copper of a plane under them", "Give these nets a plane without gaps below them, the fastest ones first."),
    "CK-003": (3, "{n} times a clock track passes near a connector", "Move these clock tracks away from the connectors, or put ground between them."),
    "VM-001": (4, "{n} signals join {kind} parts without a level shifter", "Check in the datasheets which of these pins take the higher voltage, and put level shifters on the others."),
    "DC-002": (3, "{n} chips have no supply capacitor near them", "Place a 100 nF capacitor next to the supply pins of each of these chips."),
    "CG-AUD": (3, "{n} connectors have {kind}", None),
    "BE-001": (3, "{n} signals run close to the board edge", None),
    "SJ-DET": (3, "{n} solder jumpers are open as the board is made", None),
    "ES-003": (3, "{n} surge protectors are passed by the tracks they should protect", "Lead each track from its connector straight over the pad of the protector and only then on to the chip."),
    "PU-001": (4, "{kind}", None),
    "PO-008": (3, "{n} double diodes have a supply on the middle pin and the signal on an end", None),
    "HP-009": (3, "{n} transistors switch a coil without a diode", None),
    **{f"DT-00{i}": (3, "{kind}", None) for i in (2, 3, 4, 5)},                      # the same thing at the same net, as with a row of lights
    "DC-003": (4, "{n} supply capacitors are far from a via", "Place a via next to the pads of these capacitors, with short wide tracks."),
}
_OPEN_PINS = 4                      # NT-001: that many pins of one part that connect to nothing
_WHOLE = ("NT-001", "IO-001")      # their places are the findings as they were
SHOWN = 8


def _listed(names: list[str], n: int = SHOWN) -> str:
    names = list(dict.fromkeys(names))
    return ", ".join(names[:n]) + (f" and {len(names) - n} more" if len(names) > n else "")


def _joined(rule: str, rows: list[dict]) -> dict:
    first, n = rows[0], len(rows)
    out = {k: first.get(k) for k in ("detector", "rule_id", "category", "severity", "confidence", "evidence_source")}
    if rule == "VP-001":
        parts = list(dict.fromkeys(r["component"] for r in rows))
        state = _state(first)
        most = collections.Counter(r["component"] for r in rows).most_common()
        out["summary"] = f"{n} vias inside solder pads of {len(parts)} part{'s' * (len(parts) > 1)} ({state}): {_listed([c for c, _ in most])}"
        out["description"] = (f"{n} vias sit inside SMD pads ({state}). " + ("Solder may run into them unless they are filled and capped. "
                              if first["severity"] != "info" else "") + "Most: " + ", ".join(f"{c} ({k})" for c, k in most[:SHOWN]) + ".")
        out["recommendation"] = "" if first["severity"] == "info" else "Order filled and capped vias, or move these vias out of the pads."
    elif rule == "BV-001":
        rows = sorted(rows, key=lambda r: r["edge_clearance_mm"])
        near = rows[0]
        out["summary"] = f"{n} vias are close to the board edge, the nearest {near['edge_clearance_mm']:g}mm at ({near['via_x']}, {near['via_y']})"
        out["description"] = f"{n} vias are less than 0.5mm from the board edge, from {near['edge_clearance_mm']:g} to {rows[-1]['edge_clearance_mm']:g}mm."
        out["recommendation"] = first["recommendation"].replace("Move via", "Move these vias")
    elif rule == "NT-001":
        per = collections.defaultdict(list)
        for r in rows:
            per[(r.get("components") or ["?"])[0]].append(str(r.get("pin_name") or "") or str((r.get("pins") or ["?"])[0]).rsplit(".", 1)[-1])
        most = sorted(per.items(), key=lambda x: (-len(x[1]), x[0]))
        out["summary"] = f"{n} unused pins of {len(per)} part{'s' * (len(per) > 1)} have no \"no connect\" mark: " + _listed([f"{c} ({len(v)})" for c, v in most])
        out["description"] = ("These I/O pins, spare outputs and contacts connect to nothing. That is common and usually meant, but a forgotten wire looks the same. "
                              + "; ".join(f"{c}: {', '.join(v)}" for c, v in most) + ".")
        out["recommendation"] = "Look for a forgotten wire in this list, and mark the rest with KiCad's no-connect flag."
    elif rule == "IO-001":
        where = _listed([c for r in rows for c in r["components"]], 40)
        out["summary"] = f"{n} connectors have no EMC filter near them: {_listed([c for r in rows for c in r['components']])}"
        out["description"] = f"No ferrite bead, common-mode choke or surge part within 25mm of {where}. A cable there can send out radio noise. The board works without a filter."
        out["recommendation"] = "Needed only if the board must pass a radio noise test or a cable picks up noise. `places` has the advice for each connector."
    else:
        rows = sorted(rows, key=lambda r: (r["min_track_width_mm"], str(r["net"])))
        thin, names = rows[0]["min_track_width_mm"], [str(r["net"]) for r in rows]
        out["summary"] = f"{n} signal nets have narrow tracks, down to {thin:g}mm: {_listed(names)}"
        out["description"] = f"{n} signal nets have tracks of 0.15mm or less, the narrowest {thin:g}mm: {_listed(names, 40)}."
        out["recommendation"] = "Check that your manufacturer makes tracks this narrow."
    if rule == "VP-001" and "tent" in (first.get("recommendation") or "") and out["recommendation"]:
        out["recommendation"] = "Order filled and capped vias, cover them with solder mask (tent them), or move these vias out of the pads."
    out["components"] = list(dict.fromkeys(c for r in rows for c in r.get("components") or []))
    out["nets"] = list(dict.fromkeys(x for r in rows for x in r.get("nets") or []))
    out["pins"] = []
    out["report_context"] = first.get("report_context") or {}
    out["count"] = n
    out["places"] = [{k: r[k] for k in _KEEP[rule] if k in r} | ({"state": _state(r)} if rule == "VP-001" else {}) for r in rows]
    # one of these per kind on a board, so its identity does not follow its first part or net
    out["detection_id"] = f"{rule}-{_state(first) if rule == 'VP-001' else 'all'}-{first['severity']}"
    return out


def _kind(f: dict) -> str:
    """What a line of _LISTS says, where one rule says two things."""
    rule, text = f["rule_id"], f.get("summary") or ""
    if rule == "PM-002":
        return "outside the board outline" if "off-board" in text else "close to the board edge"
    if rule == "XV-002":
        board = m[1] if (m := re.search(r'"([^"]*)"$', text)) else ""
        return ("only the name of a symbol or footprint as their value on the board" if "never synchronised" in text or re.fullmatch(r"(?:C|R|L|D|Q|LED)(?:_\w+)?", board)
                else "another value on the board than in the schematic")
    if rule == "CG-AUD":
        return "no ground pin" if "no ground pins" in text else "few ground pins"
    if rule == "PU-001" and (missing := re.search(r"(?:has no|missing) (pull-(?:up|down)) resistor", text)):
        return ("Possible: " if text.startswith("Possible") else "") + "{n} pins have no " + missing[1] + " resistor"
    if rule == "PU-001" or rule == "BE-001" and not text.startswith("Signal near"):      # a pin that floats in one position of a switch; the total of the edge check
        return text
    if rule == "VM-001":
        return re.sub(r"^.*: ([\d.]+)V / ([\d.]+)V .*$", r"\1 V and \2 V", text)
    if rule.startswith("DT-") and f.get("components"):
        sure = text.removeprefix("Possible: ")
        return ("" if sure == text else "Possible: ") + "{n} parts " + sure.removeprefix(f"{f['components'][0]} ")
    return ""


def _item(f: dict) -> str:
    """One line of a list, shortened to what differs."""
    rule, text, parts, nets = f["rule_id"], f.get("summary") or "", f.get("components") or [], f.get("nets") or []
    if rule in ("XV-002", "XV-003", "XV-004"):
        said = re.search(r'"[^"]*" vs .*$', text)
        return f"{parts[0]} ({said[0]})" if parts and said else text
    if rule == "PM-001":
        return " and ".join(parts[:2])
    if rule == "PU-001" and (said := re.match(r"(?:Possible: )?(\S+) pin (\S+)", text)):
        return f"{said[1]} {said[2]}"
    if rule == "CK-003" and nets and parts:
        return f"{nets[0]} near {parts[0]}"
    return re.sub(r"^.*/[0-9a-f]{8}-[0-9a-f-]{27}/", "", str(nets[0])) if rule in ("RT-001", "RP-002", "VM-001", "BE-001") and nets else str(parts[0]) if parts else text


def _list_line(rule: str, rows: list[dict]) -> dict:
    first, n = rows[0], len(rows)
    out = {k: first.get(k) for k in ("detector", "rule_id", "category", "severity", "confidence", "evidence_source")}
    if rule == "NT-001":
        ref = first["components"][0]
        names = [str(r.get("pin_name") or (r.get("pins") or ["?"])[0]) for r in rows]
        out["summary"] = f"{n} pins of {ref} connect to nothing: {_listed(names)}"
        out["description"] = f"Each of these pins of {ref} is alone on its net: {_listed(names, 200)}."
        out["recommendation"] = "Look for missing wires and misspelt labels, and mark the pins that are meant to stay open with KiCad's no-connect flag."
    else:
        _, what, advice = _LISTS[rule]
        what, items = what.format(n=n, kind=_kind(first).replace("{n}", str(n))), [_item(r) for r in rows]
        items = [f"{x} ({many} times)" if many > 1 else x for x, many in collections.Counter(items).items()]
        out["summary"] = f"{what}: {_listed(items)}"
        out["description"] = f"{what}. " + " ".join(dict.fromkeys((r.get("description") or r["summary"]).strip() for r in rows))
        out["recommendation"] = advice or first.get("recommendation") or ""
    out["components"] = list(dict.fromkeys(c for r in rows for c in r.get("components") or []))
    out["nets"] = list(dict.fromkeys(x for r in rows for x in r.get("nets") or []))
    out["pins"] = list({str(x): x for r in rows for x in r.get("pins") or []}.values())      # VM-001 keeps a dict for each pin
    out["report_context"] = first.get("report_context") or {}
    if first.get("schema_era"):
        out["schema_era"] = first["schema_era"]
    out["count"], out["places"] = n, rows
    out["detection_id"] = f"{rule}-{first['components'][0] + ('-supply' if first.get('pin_type') == 'power_in' else '') if rule == 'NT-001' else _kind(first) or 'all'}-{first['severity']}"
    return out


def join_lists(findings: list[dict]) -> None:
    """Joins the lines of _LISTS, and pins of one part that connect to nothing. Call it when no later step looks for single lines."""
    groups = collections.defaultdict(list)
    for f in findings:
        rule = f.get("rule_id")
        if "count" in f or f.get("suppressed") or f.get("severity") not in ("error", "warning"):
            continue
        if rule in _LISTS:
            groups[rule, f["severity"], _kind(f)].append(f)
        elif rule == "NT-001" and f.get("pins") and f.get("components"):
            groups[rule, f["severity"], f["components"][0], f.get("pin_type") == "power_in"].append(f)      # an open supply pin must not hide among spare ones
    gone, new = set(), []
    for (rule, *_), rows in groups.items():
        if len(rows) >= (_LISTS[rule][0] if rule in _LISTS else _OPEN_PINS):
            gone |= {id(r) for r in rows}
            new.append(_list_line(rule, rows))
    findings[:] = [f for f in findings if id(f) not in gone] + new


def _state(f: dict) -> str:
    m = re.search(r"\(([^()]*)\)$", f.get("summary") or "")
    return m.group(1) if m else "in pad"


def join_repeats(findings: list[dict]) -> None:
    """Replaces repeats in place. Findings that lack the expected fields are left alone."""
    groups = collections.defaultdict(list)
    for f in findings:
        rule = f.get("rule_id")
        if rule in _KEEP and "count" not in f and not f.get("suppressed") and all(f.get(k) is not None for k in _KEEP[rule][:3]):
            groups[rule, f.get("severity"), _state(f) if rule == "VP-001" else ""].append(f)
    gone, new = set(), []
    for (rule, *_), rows in groups.items():
        if len(rows) > 1:
            gone |= {id(r) for r in rows}
            new.append(_joined(rule, rows))
    findings[:] = [f for f in findings if id(f) not in gone] + new


def _row(rule: str, severity, place: dict) -> dict:
    if rule in _WHOLE:
        return {"rule_id": rule, "severity": severity, **place}                       # the finding as it was before it was joined
    if rule == "VP-001":
        text, parts, nets = f"Via in pad: {place['component']}:{place['pad']} ({place.get('state') or _state(place)})", [place["component"]], place.get("nets") or []
    elif rule == "BV-001":
        text, parts, nets = f"Via {place['edge_clearance_mm']:g}mm from the board edge at ({place['via_x']}, {place['via_y']})", [], []
    else:
        text, parts, nets = f"Narrow signal track: {place['net']}, {place['min_track_width_mm']:g}mm", [], [place["net"]]
    # its own id: the comparison would otherwise match by rule and part alone
    return {"finding_id": f"{rule}:{text}", "rule_id": rule, "severity": severity, "summary": text, "components": parts, "nets": nets}


def by_place(findings) -> list:
    """Every place as a finding of its own again, so that two runs can be compared place by place."""
    out = []
    for f in findings if isinstance(findings, list) else []:
        rule = f.get("rule_id") if isinstance(f, dict) else None
        if rule in _LISTS or rule == "NT-001" and isinstance(f.get("places"), list) and all(isinstance(p, dict) and "rule_id" in p for p in f["places"]):
            places = f.get("places")
            out += [{"severity": f.get("severity"), **p} for p in places if isinstance(p, dict)] if isinstance(places, list) else [f]
            continue
        if rule not in _KEEP or rule in _WHOLE and not isinstance(f.get("places"), list):
            out.append(f)
            continue
        places = f["places"] if isinstance(f.get("places"), list) else [f]
        try:
            out += [_row(rule, f.get("severity"), p) for p in places]
        except (KeyError, TypeError, ValueError):
            out.append(f)
    return out
