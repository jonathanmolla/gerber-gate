"""Uses KiCad's own design rule check, when KiCad is installed, next to the analyzer's checks.

KD-000  the check did not run, and why (info)
KD-001  what KiCad found against the board's own rules, one finding per kind of problem. Copper that touches
        other copper, a hole or the edge is an error, one finding per pair of nets and parts, or per hole;
        a distance or size that is only under the board's own limit is a warning.
KD-002  the board's own settings switch off a check that matters (info)
KD-003  the copper areas as saved in the file are out of date and touch or crowd other copper. KD-001 looks at
        the refilled areas; Gerber files can be made from the saved ones.
RT-001  corrected from KiCad's list of unconnected items, which counts refilled copper areas.
HC-001  (pcb/copper.py) copper across an unplated hole; only kept when KiCad did not check it.

KiCad reads a copy of the board and its rules in a temporary folder: opened in place, it would write a
.kicad_prl file next to the board.
"""

from __future__ import annotations

import collections
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

from finding_schema import make_finding
from repeats import join_lists, join_repeats

TIME_LIMIT = 300
SHOWN = 6

# kind -> (what is wrong, what to do). Kinds that other rules already report, and drawing remarks
# (silkscreen, text, library differences), are only counted.
_KINDS = {
    "shorting_items": ("Different nets touch each other", "Separate them: this is a short circuit."),
    "tracks_crossing": ("Tracks of different nets cross on one layer", "Reroute one of them: this is a short circuit."),
    "clearance": ("Copper of different nets is too close", "Move the copper apart."),
    "creepage": ("Creepage distance is too short", "Increase the distance along the surface or add a slot."),
    "hole_clearance": ("Copper is too close to a drilled hole", "Move the copper away from the hole."),
    "hole_to_hole": ("Drilled holes are too close together", "Move the holes apart."),
    "holes_co_located": ("Holes are drilled on top of each other", "Remove one of the holes."),
    "copper_edge_clearance": ("Copper is too close to the board edge", "Move the copper away from the edge."),
    "annular_width": ("The copper ring around a hole is too thin", "Use a larger pad or via, or a smaller hole."),
    "track_width": ("A track is outside the allowed width", "Change the width or the rule."),
    "connection_width": ("A copper connection is too narrow", "Widen the neck in the copper."),
    "via_diameter": ("A via is smaller than allowed", "Use a larger via or change the rule."),
    "drill_out_of_range": ("A drill size is outside the allowed range", "Change the hole size or the rule."),
    "microvia_drill_out_of_range": ("A microvia drill is outside the allowed range", "Change the hole size or the rule."),
    "items_not_allowed": ("Something is inside a keep-out area", "Move it out of the area, or change the area."),
    "zones_intersect": ("Copper areas of different nets overlap", "Give the areas different priorities or separate them."),
    "solder_mask_bridge": ("Solder mask opening spans different nets", "Keep solder mask between the nets."),
    "invalid_outline": ("The board outline is not valid", "Close the outline on Edge.Cuts."),
    "diff_pair_gap_out_of_range": ("A differential pair's gap is outside its rule", "Reroute the pair or change the rule."),
    "diff_pair_uncoupled_length_too_long": ("A differential pair runs apart for too long", "Route the pair together."),
    "length_out_of_range": ("A track length is outside its rule", "Adjust the length."),
    "skew_out_of_range": ("Length difference is outside its rule", "Match the lengths."),
    "too_many_vias": ("A net has more vias than its rule allows", "Reroute with fewer vias."),
}
_SHORTS = {"shorting_items", "tracks_crossing", "holes_co_located", "invalid_outline"}
_DISTANCES = {"clearance", "hole_clearance", "copper_edge_clearance", "hole_to_hole", "annular_width"}
_MATTERS = {*_KINDS, "unconnected_items"}
_ELSEWHERE = {"courtyards_overlap": "PM-001", "unconnected_items": "RT-001"}


def find_cli() -> str | None:
    """KiCad's command line program: KICAD_CLI, the PATH, then the usual install folders, newest first."""
    named = os.environ.get("KICAD_CLI")
    if named:
        return named if os.path.isfile(named) else None
    on_path = shutil.which("kicad-cli")
    if on_path:
        return on_path
    if sys.platform == "win32" or os.name == "nt":
        roots = [os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432"),
                 os.path.join(os.environ.get("LOCALAPPDATA") or "", "Programs") if os.environ.get("LOCALAPPDATA") else None]
        found = {p for r in roots if r for p in glob.glob(os.path.join(glob.escape(r), "KiCad", "*", "bin", "kicad-cli.exe"))}
        return max(found, key=_version_of_path, default=None)
    if sys.platform == "darwin":
        p = "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
        return p if os.path.isfile(p) else None
    return None


def _version_of_path(path: str) -> tuple:
    folder = os.path.basename(os.path.dirname(os.path.dirname(path)))
    return tuple(int(n) for n in re.findall(r"\d+", folder))


def run_drc(pcb_path: str, cli: str | None = None, limit: float = TIME_LIMIT) -> tuple[dict | None, str]:
    """(KiCad's report, "") or (None, why there is none)."""
    cli = cli or find_cli()
    if not cli:
        return None, "KiCad's command line program (kicad-cli, KiCad 8 or newer) was not found"
    def ask(extra):
        """(KiCad's report or None, what it said); raises when it cannot run."""
        if os.path.exists(out):
            os.remove(out)
        p = subprocess.run([*base, *extra, board], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=limit, stdin=subprocess.DEVNULL)
        try:
            with open(out, encoding="utf-8") as f:
                report = json.load(f)
            if isinstance(report, dict) and isinstance(report.get("violations"), list):
                return report, p
        except (OSError, ValueError):
            pass
        return None, p

    with tempfile.TemporaryDirectory(prefix="gerber-gate-", ignore_cleanup_errors=True) as tmp:
        out = os.path.join(tmp, "drc.json")
        board = os.path.join(tmp, "board.kicad_pcb")
        stem = os.path.splitext(os.path.abspath(pcb_path))[0]
        try:
            shutil.copyfile(pcb_path, board)
            for ext in (".kicad_pro", ".kicad_dru"):
                if os.path.isfile(stem + ext):
                    shutil.copyfile(stem + ext, os.path.join(tmp, "board" + ext))
        except OSError as e:
            return None, f"the board could not be read ({e.strerror or e})"
        base = [cli, "pcb", "drc", "--severity-error", "--severity-warning", "--format", "json", "--output", out]
        why = ""
        # KiCad 8 cannot refill copper areas from the command line and refuses the option
        for extra in (["--refill-zones"], []):
            try:
                report, p = ask(extra)
            except subprocess.TimeoutExpired:
                return None, f"it took longer than {limit:g} s"
            except OSError as e:
                return None, f"it could not be started ({e.strerror or e})"
            if report:
                report["_refilled"] = bool(extra)
                report["_own_rules"] = any(os.path.isfile(stem + e) for e in (".kicad_pro", ".kicad_dru"))
                if extra and _has_filled_areas(board):
                    try:
                        report["_saved"] = (ask([])[0] or {}).get("violations")
                    except (subprocess.TimeoutExpired, OSError):
                        pass
                return report, ""
            said = [s for s in (p.stderr + "\n" + p.stdout).splitlines() if s.strip()]
            why = said[-1].strip()[:200] if said else f"exit code {p.returncode}"
            if "refill" not in (p.stderr + p.stdout).lower():
                break
        return None, f"it gave no report: {why}"


def _has_filled_areas(board: str) -> bool:
    with open(board, encoding="utf-8", errors="replace") as f:
        return any("(filled_polygon" in line for line in f)


def stale_copper(report: dict) -> dict | None:
    """What the saved copper areas do that the refilled ones do not."""
    def bad(violations):
        out = {}
        for v in violations or []:
            if not isinstance(v, dict) or v.get("type") not in ("clearance", "hole_clearance", "shorting_items", "copper_edge_clearance", "zones_intersect"):
                continue
            items = [i for i in v.get("items") or [] if isinstance(i, dict)]
            names = [re.sub(r", length [\d.]+ mm", "", str(i.get("description") or "")) for i in items]
            limit, actual = _numbers(v.get("description") or "")
            if any(n.startswith("Zone [") for n in names):
                out.setdefault((v["type"], *sorted(names), _spot(items)), (limit, actual, v))
        return out
    if not report.get("_saved"):
        return None
    now = bad(report["violations"])
    zero = lambda x: x[1] is not None and x[1] <= 0.001
    new = {k: x for k, x in bad(report["_saved"]).items() if k not in now or zero(x) and not zero(now[k])}
    touch = [v for _, a, v in new.values() if v["type"] != "copper_edge_clearance" and len(_nets(v["items"])) > 1 and (v["type"] in ("shorting_items", "zones_intersect") or a is not None and a <= 0.001)]
    close = [v for l, a, v in new.values() if a is not None and l and a < l / 2]
    if not touch and not close:
        return None
    vs = touch or close
    nets = list(dict.fromkeys(_name(n) for v in vs for n in _nets(v["items"])))
    what = f"joins {_some(nets, 4).replace(';', ',')}" if touch else f"comes too close to other copper ({len(close)} place{'s' * (len(close) > 1)})"
    return make_finding(
        detector="kicad_drc", schema_era="v3.0", rule_id="KD-003", category="design_rules", severity="error" if touch else "warning",
        confidence="deterministic", evidence_source="geometry", nets=nets,
        summary=f"The copper areas saved in the board file are out of date: the saved copper {what}",
        description=f"KiCad refills the areas before its check, and then this is gone. In the file as it is saved: {_some([_where(v) for v in vs])}. "
                    "Gerber files made from the saved areas carry this fault.",
        recommendation="In KiCad, press B to refill all areas, save the board, and make the Gerber files again. Check any Gerber files you already have.")


def _name(text: str) -> str:
    return text.replace("{slash}", "/").replace("{backslash}", "\\")


def _nets(items: list) -> list[str]:
    """The nets in KiCad's texts: 'Track [+3V3] on F.Cu', 'Pad 1 [/A[0]] of J1 on F.Cu'."""
    out = []
    for i in items:
        m = re.search(r"\[(.*)\](?= (?:of|on|in)\b|,|$)", i.get("description") or "")
        if m and m.group(1) != "<no net>" and m.group(1) not in out:
            out.append(m.group(1))
    return out


def _parts(items: list) -> list[str]:
    out = []
    for i in items:
        d = re.sub(r"'.*'", "", str(i.get("description") or ""))     # words printed on the board
        m = re.match(r"Footprint (.+)$", d) or re.search(r"\bof (.+?)(?: on .*)?$", re.sub(r"\[.*\]", "", d))
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return out


def _numbers(text: str) -> tuple[float | None, float | None]:
    """(limit, actual) in mm from '... clearance 0.2000 mm; actual 0.0000 mm)'."""
    a = re.search(r"actual (-?[\d.]+(?:e[-+]?\d+)?)", text)
    m = re.search(r"(-?[\d.]+) mm; actual", text)
    return (float(m.group(1)) if m else None), (float(a.group(1)) if a else None)


def _where(v: dict) -> str:
    items = [i for i in v.get("items") or [] if isinstance(i, dict)]
    text = " and ".join(re.sub(r", length [\d.]+ mm", "", i.get("description") or "?") for i in items[:2])
    pos = next((i["pos"] for i in items if isinstance(i.get("pos"), dict)
                and all(isinstance(i["pos"].get(k), (int, float)) for k in "xy")), None)
    return f"{text or 'the board'}" + (f" near ({pos['x']:.1f}, {pos['y']:.1f})" if pos else "")


def _some(texts: list[str], n: int = SHOWN) -> str:
    seen = list(dict.fromkeys(texts))
    return "; ".join(seen[:n]) + (f"; and {len(seen) - n} more" if len(seen) > n else "")


# What KiCad calls an error and is often meant that way
_SPECIAL = {
    "twice": ("The same hole is placed twice on one spot", "Delete one of the two pads, so the hole is not drilled twice."),
    "half": ("Plated holes lie across the board edge", "Fine if they are meant as half-holes (castellated): set that in the pad's fabrication "
             "property and order it. Otherwise move them inside."),
    "bare": ("Copper without a net touches a pad of the same part", "Check that this copper does not join two nets of the part, unless that is its purpose."),
}


def _through_pad(items: list) -> bool:
    return any(str(i.get("description") or "").startswith("PTH pad") for i in items)


def _spot(items: list) -> tuple | None:
    pos = items[0].get("pos") if items else None
    return (pos.get("x"), pos.get("y")) if isinstance(pos, dict) else None


def _same_hole_twice(report: dict) -> set:
    """Spots where a part has the same pad twice, one on the other."""
    out = set()
    for v in report["violations"]:
        items = [i for i in v.get("items") or [] if isinstance(i, dict)] if isinstance(v, dict) and v.get("type") == "holes_co_located" else []
        if len(items) == 2 and items[0].get("description") == items[1].get("description") and _spot(items):
            out.add(_spot(items))
    return out


def _pads_on_edge(report: dict) -> collections.Counter:
    """How many plated holes of each part lie across the edge."""
    out: collections.Counter = collections.Counter()
    for v in report["violations"]:
        if isinstance(v, dict) and v.get("type") == "copper_edge_clearance" and (_numbers(v.get("description") or "")[1] or 0) <= 0:
            items = [i for i in v.get("items") or [] if isinstance(i, dict)]
            if _through_pad(items):
                out.update(_parts(items))
    return out


def findings_from(report: dict, already: list[dict]) -> tuple[list[dict], dict]:
    """KD-001 findings and how many of KiCad's other remarks were left out, by kind."""
    at_edge = {str(c): f["severity"] for f in already if f.get("rule_id") == "PM-002" and f.get("severity") in ("warning", "error")
               for c in f.get("components") or []}
    asks = "the board's own rule" if report.get("_own_rules", True) else "KiCad's standard rule"
    twice, on_edge = _same_hole_twice(report), _pads_on_edge(report)
    groups: dict = collections.OrderedDict()
    left_out: collections.Counter = collections.Counter()
    for v in report["violations"]:
        if not isinstance(v, dict) or v.get("excluded"):
            continue
        kind, items = v.get("type") or "?", [i for i in v.get("items") or [] if isinstance(i, dict)]
        text, nets, parts = v.get("description") or "", _nets(items), _parts(items)
        known = kind in _KINDS
        if not known and (v.get("severity") != "error" or kind in _QUIET or kind in _ELSEWHERE):
            left_out[kind] += 1
            continue
        if kind == "zones_intersect" and len(nets) < 2:
            left_out[kind] += 1     # one net's own areas: they join, nothing is shorted
            continue
        limit, actual = _numbers(text)
        # With a limit of 0 KiCad gives no distance: the copper then lies across the edge or the hole
        touches = (kind in _SHORTS or kind == "zones_intersect" or kind in _DISTANCES and actual is not None and actual <= 0
                   or kind in ("copper_edge_clearance", "hole_clearance", "hole_to_hole") and actual is None)
        if kind == "copper_edge_clearance" and parts and all(at_edge.get(p) in ("error", "error" if touches else "warning") for p in parts):
            left_out[kind] += 1     # PM-002 names that part already, as at least as severe
            continue
        if kind == "annular_width" and touches and _spot(items) in twice:
            left_out[kind] += 1     # the ring is there: KiCad subtracts the second, identical pad's hole
            continue
        special = None
        if kind == "holes_co_located" and len(nets) < 2:
            special = "twice"
        elif kind == "copper_edge_clearance" and touches and len(parts) == 1 and on_edge[parts[0]] > 1 and _through_pad(items):
            special = "half"
        elif touches and kind in ("clearance", "shorting_items") and len(parts) == 1 and len(nets) == 1 and len(items) == 2 \
                and all(_parts([i]) for i in items):
            special = "bare"
        touches = touches and not special
        key = (special, False) if special else (kind, True, tuple(sorted(nets)), tuple(sorted(parts))) if touches else (kind, False)
        if touches and kind == "annular_width":
            key = (kind, True)
        elif touches and kind == "hole_clearance" and items and isinstance(items[-1].get("pos"), dict):
            key = (kind, True, tuple(items[-1]["pos"].values()))    # one finding per hole
        groups.setdefault(key, []).append((v, nets, parts, limit, actual, text))
    out = []
    for key, rows in groups.items():
        kind, touches = key[:2]
        title, todo = _SPECIAL.get(kind) or _KINDS.get(kind, (re.sub(r"\s*\(.*", "", rows[0][5]) or kind, "Open the board in KiCad and run Inspect, Design Rules Checker."))
        nets = list(dict.fromkeys(n for r in rows for n in r[1]))
        parts = list(dict.fromkeys(p for r in rows for p in r[2]))
        places = [_where(r[0]) for r in rows]
        if touches and kind in _DISTANCES:
            title = {"clearance": "Different nets touch each other", "hole_clearance": "Copper runs into a drilled hole",
                     "copper_edge_clearance": "Copper reaches the board edge", "hole_to_hole": "Drilled holes run into each other",
                     "annular_width": "No copper is left around a hole"}[kind]
            todo = {"clearance": "Separate them: this is a short circuit.",
                    "hole_clearance": "Move the copper: the drill cuts it, or the hole joins it to another net.",
                    "copper_edge_clearance": "Pull the copper back: cutting out the board damages it.",
                    "hole_to_hole": "Move the holes apart: the drill breaks out or wanders.",
                    "annular_width": "Use a larger pad or a smaller hole: the drill removes the whole pad."}[kind]
        measured = [(r[4], r[3]) for r in rows if r[4] is not None]
        size = ""
        if measured and not touches and kind not in _SPECIAL:
            got, rule = max(measured, key=lambda m: abs(m[0] - m[1]) if m[1] is not None else -m[0])
            says = "" if rule is None else f" where {asks} {'allows at most' if got > rule else 'asks for'} {rule:.3f} mm"
            size = f", {got:.3f} mm{says}" + (" at worst" if len(measured) > 1 else "")
        count = f" ({len(rows)} places)" if len(rows) > 1 else ""
        out.append(make_finding(
            detector="kicad_drc", schema_era="v3.0", rule_id="KD-001", category="design_rules",
            summary=f"{title}{count}{size}: {_some(places, 2)}",
            description=f"KiCad's own design rule check reports: {rows[0][5]}. Where: {_some(places)}.",
            severity="error" if touches else "warning", confidence="deterministic", evidence_source="geometry",
            components=parts, nets=nets, recommendation=todo, report_section="Design Rules",
            impact="Wrong or damaged connection" if touches else f"Outside {asks}s",
            kicad_type=rows[0][0].get("type"), count=len(rows), places=places[:50],
        ))
    return out, dict(sorted(left_out.items()))


# drawing, library and layout-taste remarks that KiCad may class as errors
_QUIET = {
    "starved_thermal", "footprint_type_mismatch", "lib_footprint_issues", "lib_footprint_mismatch", "silk_overlap", "silk_over_copper",
    "silk_edge_clearance", "text_height", "text_thickness", "text_on_edge_cuts", "padstack", "padstack_invalid", "isolated_copper",
    "copper_sliver", "track_dangling", "via_dangling", "missing_courtyard", "malformed_courtyard", "npth_inside_courtyard",
    "pth_inside_courtyard", "duplicate_footprints", "missing_footprint", "extra_footprint", "net_conflict", "footprint_symbol_mismatch",
    "unresolved_variable", "footprint_filters_mismatch", "nonmirrored_text_on_back_layer", "mirrored_text_on_front_layer",
    "track_angle", "track_segment_length", "assertion_failure", "generic_warning", "generic_error",
}


def _switched_off(report: dict) -> dict:
    """Checks that the board's own settings ignore: {kind: KiCad's name for it}."""
    return {c["key"]: c.get("description") or c["key"] for c in report.get("ignored_checks") or [] if isinstance(c, dict) and c.get("key")}


def _correct_routing(result: dict, report: dict) -> None:
    """KiCad refills the copper areas first, so its list of unconnected items decides."""
    items = report.get("unconnected_items")
    if not isinstance(items, list) or not report.get("_refilled"):
        return
    if "unconnected_items" in _switched_off(report):
        return
    items = [v for v in items if isinstance(v, dict)]
    open_nets: dict = collections.OrderedDict()
    for v in items:
        rows = [i for i in v.get("items") or [] if isinstance(i, dict)]
        for n in _nets(rows)[:1]:
            open_nets.setdefault(_name(n), []).append(v)
    findings, conn = result["findings"], result.get("connectivity")
    ours = {_name(str(n)): f for f in findings if f.get("rule_id") == "RT-001" for n in (f.get("nets") or [])[:1]}
    for n, f in ours.items():
        if n not in open_nets and f.get("severity") != "info":
            f["severity"] = "info"
            f["summary"] = f"Net {n} looked unrouted here, but KiCad's own check finds it connected"
            f["description"] = (f.get("description") or "") + " KiCad's own check, after refilling the copper areas, finds this net connected."
    for n, vs in open_nets.items():
        if n in ours:
            continue
        places = [_where(v) for v in vs]
        findings.append(make_finding(
            detector="kicad_drc", schema_era="v3.0", rule_id="RT-001", category="connectivity", summary=f"Net {n} is not fully connected: {_some(places, 2)}",
            description=f"KiCad's own check finds {len(vs)} missing connection{'s' * (len(vs) > 1)} on net {n}: {_some(places)}.",
            severity="error", confidence="deterministic", evidence_source="topology", nets=[n],
            components=list(dict.fromkeys(p for v in vs for p in _parts(v.get("items") or []))),
            recommendation=f"Route the missing connection of {n}.", net_name=n))
    if isinstance(conn, dict) and "unrouted_count" in conn:
        conn["unrouted_count"] = len(open_nets)
        conn["routing_complete"] = not open_nets


def refresh(result: dict) -> None:
    """Sort again and count again after findings were added, changed or joined."""
    from finding_schema import compute_trust_summary, sort_findings
    findings = result["findings"]
    join_lists(findings)
    sort_findings(findings)
    result["trust_summary"] = compute_trust_summary(findings)
    counts = collections.Counter(str(f.get("severity", "info")).lower() for f in findings)
    result["summary"] = {**(result.get("summary") or {}), "total_findings": len(findings),
                         "by_severity": {s: counts[s] for s in ("error", "warning", "info")}}


def add_kicad_drc(result: dict, pcb_path: str, wanted: bool = True) -> None:
    """Run the check and merge it into *result*, the PCB analyzer's output."""
    findings = result.setdefault("findings", [])
    join_repeats(findings)
    off = not wanted or os.environ.get("GERBER_GATE_NO_KICAD")
    report, why = (None, "it was switched off") if off else run_drc(pcb_path)
    if report is None:
        result["kicad_drc"] = {"ran": False, "reason": why}
        findings.append(make_finding(
            detector="kicad_drc", schema_era="v3.0", rule_id="KD-000", category="design_rules", severity="info", confidence="deterministic", evidence_source="geometry",
            summary=f"KiCad's own design rule check was not used: {why}",
            description=f"KiCad's own design rule check was not used: {why}. Clearances, hole spacing and the board's own rules were not fully checked.",
            recommendation="In KiCad, open the board and run Inspect, Design Rules Checker."))
        refresh(result)
        return
    off = _switched_off(report)
    if "hole_clearance" not in off:     # KiCad measures the same thing against the real copper
        findings[:] = [f for f in findings if f.get("rule_id") != "HC-001"]
    ignored = [off[k] for k in off if k in _MATTERS]
    if ignored:
        findings.append(make_finding(
            detector="kicad_drc", schema_era="v3.0", rule_id="KD-002", category="design_rules", severity="info", confidence="deterministic", evidence_source="geometry",
            summary=f"The board's settings switch off {len(ignored)} of KiCad's checks: {', '.join(ignored)}",
            description=f"KiCad was not asked to check: {', '.join(ignored)}. Problems of these kinds may be missing from this report.",
            recommendation="In KiCad, open Board Setup, Violation Severity, and set them to warning or error."))
    new, left_out = findings_from(report, findings)
    findings.extend(new)
    old = stale_copper(report)
    if old:
        findings.append(old)
    _correct_routing(result, report)
    result["kicad_drc"] = {"ran": True, "kicad_version": report.get("kicad_version"), "zones_refilled": report["_refilled"],
                           "violations": len(report["violations"]), "unconnected": len(report.get("unconnected_items") or []),
                           "not_shown": left_out, "switched_off": sorted(off)}
    refresh(result)
