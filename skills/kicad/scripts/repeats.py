"""One finding per board for a small remark that repeats, with every place kept in it.

VP-001 (via in a pad), BV-001 (via near the edge) and CC-002 (thin signal track) each say one thing about how
the board was drawn. Reported place by place they made up 411 of 1079 errors and warnings on 27 boards.
NT-001 joins only the pins that may stay open (`unused_pin`): 69 of 398 lines on 15 other boards.
IO-001 is advice on radio noise: 20 of 283 lines on the same 15 boards.
A remark that occurs once is left as it was.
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
        if rule not in _KEEP or rule in _WHOLE and not isinstance(f.get("places"), list):
            out.append(f)
            continue
        places = f["places"] if isinstance(f.get("places"), list) else [f]
        try:
            out += [_row(rule, f.get("severity"), p) for p in places]
        except (KeyError, TypeError, ValueError):
            out.append(f)
    return out
