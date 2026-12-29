"""KiCad's own check merged into the PCB result, and copper across unplated holes."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import circuit  # noqa: F401  (sets the import path)
import kicad_drc
from pcb.copper import analyze_copper_over_holes


def v(kind, text, *items, severity="error"):
    return {"type": kind, "severity": severity, "description": text, "items": [{"description": i, "pos": {"x": 1.0, "y": 2.0}} for i in items]}


def report(*violations, unconnected=(), refilled=True, ignored=()):
    return {"violations": list(violations), "unconnected_items": list(unconnected), "_refilled": refilled, "kicad_version": "10.0.3",
            "ignored_checks": [{"key": k} for k in ignored]}


def merged(rep, *findings, count=0):
    res = {"findings": list(findings), "connectivity": {"unrouted_count": count, "routing_complete": not count}}
    with mock.patch.object(kicad_drc, "run_drc", return_value=(rep, "" if rep else "no KiCad")), mock.patch.dict(os.environ):
        os.environ.pop("GERBER_GATE_NO_KICAD", None)
        kicad_drc.add_kicad_drc(res, "x.kicad_pcb")
    return res


def rule(res, r):
    return [f for f in res["findings"] if f["rule_id"] == r]


HOLE = "Hole clearance violation (board setup constraints hole clearance 0.2000 mm; actual {} mm)"
RT = {"rule_id": "RT-001", "severity": "error", "nets": ["GND"], "components": [], "summary": "Incompletely routed net GND", "description": "d."}


class Merge(unittest.TestCase):
    def test_track_through_hole_is_an_error(self):
        f, = rule(merged(report(v("hole_clearance", HOLE.format("0.0000"), "Track [+3.3V] on F.Cu, length 1.6405 mm", "NPTH pad of USB1"))), "KD-001")
        self.assertEqual((f["severity"], f["nets"], f["components"]), ("error", ["+3.3V"], ["USB1"]))
        self.assertIn("runs into a drilled hole", f["summary"])

    def test_one_finding_per_hole(self):
        a, b = (v("hole_clearance", HOLE.format("0.0000"), x, "NPTH pad of USB1") for x in ("Track [+3.3V] on F.Cu", "Pad 1 [+3.3V] of J28 on F.Cu"))
        c = v("hole_clearance", HOLE.format("0.0000"), "Pad 1 [SCL] of J15 on F.Cu", "NPTH pad of USB1")
        c["items"][1]["pos"] = {"x": 1.0, "y": 8.0}
        self.assertEqual(sorted(f["count"] for f in rule(merged(report(a, b, c)), "KD-001")), [1, 2])

    def test_a_hair_under_the_limit_is_a_warning(self):
        f, = rule(merged(report(v("hole_clearance", HOLE.format("0.1985"), "Pad 1 [/A] of J54 on F.Cu", "NPTH pad of Card1"))), "KD-001")
        self.assertEqual(f["severity"], "warning")
        self.assertIn("0.199 mm where the board's own rule asks for 0.200 mm", f["summary"].replace("0.198 mm", "0.199 mm"))

    def test_forty_like_places_make_one_finding(self):
        many = [v("hole_to_hole", "Drilled hole too close to other hole (min 0.2495 mm; actual 0.2000 mm)", f"PTH pad {i} [A] of J8", "PTH pad 1 [A] of J8") for i in range(40)]
        f, = rule(merged(report(*many)), "KD-001")
        self.assertEqual((f["count"], f["severity"]), (40, "warning"))

    def test_two_shorts_stay_two_findings(self):
        r = merged(report(v("shorting_items", "Items shorting two nets", "Track [A] on F.Cu", "Track [B] on F.Cu"),
                          v("shorting_items", "Items shorting two nets", "Track [C] on F.Cu", "Track [D] on F.Cu")))
        self.assertEqual([f["severity"] for f in rule(r, "KD-001")], ["error", "error"])

    def test_same_net_areas_and_drawing_remarks_are_only_counted(self):
        r = merged(report(v("zones_intersect", "Copper zones intersect", "Zone [+3V3] on F.Cu, priority 1", "Zone [+3V3] on F.Cu and B.Cu, priority 1"),
                          v("silk_overlap", "Silkscreen clearance", "Reference field of J3"), v("courtyards_overlap", "Courtyards overlap", "Footprint A1", "Footprint A2")))
        self.assertEqual(rule(r, "KD-001"), [])
        self.assertEqual(r["kicad_drc"]["not_shown"], {"courtyards_overlap": 1, "silk_overlap": 1, "zones_intersect": 1})

    def test_areas_of_different_nets_are_an_error(self):
        f, = rule(merged(report(v("zones_intersect", "Copper zones intersect", "Zone [+3V3] on F.Cu, priority 0", "Zone [GND] on F.Cu, priority 0"))), "KD-001")
        self.assertEqual(f["severity"], "error")

    def test_unknown_kind_is_shown_not_dropped(self):
        f, = rule(merged(report(v("brand_new_rule", "Something new (rule x)", "Track [A] on F.Cu"))), "KD-001")
        self.assertEqual((f["severity"], f["kicad_type"]), ("warning", "brand_new_rule"))

    def test_kicad_corrects_a_false_unrouted_net(self):
        r = merged(report(), dict(RT), count=1)
        self.assertEqual(rule(r, "RT-001")[0]["severity"], "info")
        self.assertTrue(r["connectivity"]["routing_complete"])
        self.assertEqual(r["summary"]["by_severity"]["error"], 0)

    def test_kicad_adds_a_missed_open_net(self):
        r = merged(report(unconnected=[v("unconnected_items", "Missing connection", "Pad 1 [/X{slash}Y] of U1 on F.Cu", "Pad 2 [/X{slash}Y] of U2 on F.Cu")]))
        f, = rule(r, "RT-001")
        self.assertEqual((f["nets"], f["components"], r["connectivity"]["unrouted_count"]), (["/X/Y"], ["U1", "U2"], 1))

    def test_agreeing_net_is_reported_once(self):
        r = merged(report(unconnected=[v("unconnected_items", "Missing connection", "Pad 1 [GND] of U1", "Zone [GND] on F.Cu, priority 0")]), dict(RT), count=1)
        self.assertEqual([f["severity"] for f in rule(r, "RT-001")], ["error"])

    def test_without_refill_or_when_ignored_kicad_does_not_overrule(self):
        for rep in (report(refilled=False), report(ignored=("unconnected_items",))):
            self.assertEqual(rule(merged(rep, dict(RT), count=1), "RT-001")[0]["severity"], "error")

    def test_no_kicad_is_said_and_our_hole_check_stays(self):
        hc = {"rule_id": "HC-001", "severity": "error", "components": [], "nets": [], "summary": "s", "description": "d"}
        r = merged(None, dict(hc))
        self.assertEqual((rule(r, "KD-000")[0]["severity"], len(rule(r, "HC-001"))), ("info", 1))
        self.assertFalse(r["kicad_drc"]["ran"])
        self.assertEqual(rule(merged(report(), dict(hc)), "HC-001"), [])


    def test_a_switched_off_check_is_said_and_ours_stays(self):
        hc = {"rule_id": "HC-001", "severity": "error", "components": [], "nets": [], "summary": "s", "description": "d"}
        r = merged(report(ignored=("hole_clearance", "text_height")), dict(hc))
        self.assertEqual((len(rule(r, "HC-001")), rule(r, "KD-002")[0]["severity"]), (1, "info"))
        self.assertEqual(rule(merged(report(ignored=("text_height",))), "KD-002"), [])

    def test_copper_across_the_edge(self):
        edge = v("copper_edge_clearance", "Board edge clearance violation", "Segment on Edge.Cuts", "Pad 1 [K] of J1 on F.Cu")
        self.assertEqual(rule(merged(report(edge)), "KD-001")[0]["severity"], "error")
        near = {"rule_id": "PM-002", "components": ["J1"], "nets": [], "summary": "s", "description": "d"}
        self.assertEqual(len(rule(merged(report(edge), {**near, "severity": "warning"}), "KD-001")), 1)
        self.assertEqual(len(rule(merged(report(edge), {**near, "severity": "error"}), "KD-001")), 0)

    def test_a_hole_limit_of_zero_gives_no_distance(self):
        f, = rule(merged(report(v("hole_clearance", "Hole clearance violation", "Track [GND] on F.Cu", "NPTH pad of H1"))), "KD-001")
        self.assertEqual(f["severity"], "error")

    def test_half_holes_are_one_warning(self):
        def pad(n, ref):
            return v("copper_edge_clearance", "Board edge clearance violation (edge clearance 0.1270 mm; actual 0.0000 mm)", "Segment on Edge.Cuts", f"PTH pad {n} [N{n}] of {ref}")
        f, = rule(merged(report(*(pad(n, ref) for ref in ("J1", "J2") for n in range(14)))), "KD-001")
        self.assertEqual((f["severity"], f["count"], f["components"]), ("warning", 28, ["J1", "J2"]))
        self.assertEqual(rule(merged(report(pad(1, "J1"))), "KD-001")[0]["severity"], "error")

    def test_the_same_pad_twice(self):
        ring = v("annular_width", "Annular width (min annular width 0.0500 mm; actual 0.0000 mm)", "PTH pad 1 [GND] of H1")
        pair = v("holes_co_located", "Drilled holes co-located", "PTH pad 1 [GND] of H1", "PTH pad 1 [GND] of H1", severity="warning")
        r = merged(report(ring, ring, pair))
        self.assertEqual([(f["severity"], f["kicad_type"]) for f in rule(r, "KD-001")], [("warning", "holes_co_located")])
        self.assertEqual(r["kicad_drc"]["not_shown"], {"annular_width": 2})
        two = v("holes_co_located", "Drilled holes co-located", "PTH pad 1 [GND] of J1", "PTH pad 1 [VCC] of J2")
        self.assertEqual(rule(merged(report(two)), "KD-001")[0]["severity"], "error")

    def test_bare_copper_inside_a_part(self):
        def touch(a, b):
            return v("clearance", "Clearance violation (clearance 0.1000 mm; actual 0.0000 mm)", a, b)
        same = touch("Pad 5 [D] of Q1 on B.Cu", "Pad 9 [<no net>] of Q1 on B.Cu")
        self.assertEqual(rule(merged(report(same)), "KD-001")[0]["severity"], "warning")
        for other in (touch("Pad 5 [D] of Q1 on B.Cu", "Pad 9 [<no net>] of Q2 on B.Cu"), touch("Pad 5 [D] of Q1 on B.Cu", "Pad 9 [S] of Q1 on B.Cu"),
                      touch("Pad 5 [D] of Q1 on B.Cu", "Track [<no net>] on B.Cu")):
            self.assertEqual(rule(merged(report(other)), "KD-001")[0]["severity"], "error")

    def test_tiny_numbers(self):
        f, = rule(merged(report(v("drill_out_of_range", "Drill (min hole 0.2000 mm; actual 1.000e-05 mm)", "Blind via [GND] on F.Cu - B.Cu"))), "KD-001")
        self.assertIn("0.000 mm where the board's own rule asks for 0.200 mm", f["summary"])

    def test_words_on_the_board_are_no_part(self):
        self.assertEqual(kicad_drc._parts([{"description": "Text 'Made of tin' on F.Cu"}, {"description": "Pad 1 [A] of J2 on F.Cu"}]), ["J2"])

    def test_holes_in_holes_and_no_ring(self):
        r = merged(report(v("hole_to_hole", "Drilled holes (min 0.25 mm; actual 0.0000 mm)", "Via [A] on F.Cu - B.Cu", "NPTH pad of H1"),
                          v("annular_width", "Annular width (min 0.1300 mm; actual 0.0000 mm)", "PTH pad 1 [A] of J2")))
        self.assertEqual([f["severity"] for f in rule(r, "KD-001")], ["error", "error"])

    def test_the_worst_of_a_maximum(self):
        f, = rule(merged(report(*(v("length_out_of_range", f"Length (rule x max length 10.0000 mm; actual {a} mm)", "Track [A] on F.Cu") for a in ("10.0100", "30.0000")))), "KD-001")
        self.assertIn("30.000 mm where the board's own rule allows at most 10.000 mm", f["summary"])

    def test_odd_reports_and_names(self):
        odd = v("clearance", "Clearance (clearance 0.2000 mm; actual 0.1000 mm)", "Pad 1 [A of B] of J 1 on F.Cu")
        odd["items"][0]["pos"] = {"x": "left", "y": 1}
        r = merged(report(odd, "text", unconnected=["text"]))
        self.assertEqual(rule(r, "KD-001")[0]["components"], ["J 1"])
        self.assertIn("KiCad's standard rule", rule(merged({**report(odd), "_own_rules": False}), "KD-001")[0]["summary"])


class SavedCopper(unittest.TestCase):
    CLEAR = "Clearance violation (zone clearance 0.2000 mm; actual {} mm)"

    def got(self, saved, now=()):
        return rule(merged({**report(*now), "_saved": saved}), "KD-003")

    def test_a_short_in_the_saved_copper(self):
        short = v("clearance", self.CLEAR.format("0.0000"), "Via [/Q4_G] on F.Cu - B.Cu", "Zone [GND] on In1.Cu, priority 0")
        f = self.got([short])
        self.assertEqual([x["severity"] for x in f], ["error"])
        self.assertEqual(f[0]["nets"], ["/Q4_G", "GND"])
        self.assertEqual(self.got([short], [short]), [])        # still there after refilling: KD-001 says it
        self.assertEqual(self.got(None), [])
        near = v("clearance", self.CLEAR.format("0.1900"), "Via [/Q4_G] on F.Cu - B.Cu", "Zone [GND] on In1.Cu, priority 0")
        self.assertEqual(len(self.got([short], [near])), 1)     # refilling turns the short into a small distance

    def test_only_close_is_a_warning(self):
        near = lambda a: v("clearance", self.CLEAR.format(a), "Via [/A] on F.Cu - B.Cu", "Zone [GND] on In1.Cu, priority 0")
        self.assertEqual([x["severity"] for x in self.got([near("0.0500")])], ["warning"])
        self.assertEqual(self.got([near("0.1900")]), [])
        track = v("clearance", self.CLEAR.format("0.0000"), "Via [/A] on F.Cu - B.Cu", "Track [GND] on F.Cu, length 1.0 mm")
        self.assertEqual(self.got([track]), [])                 # no copper area


class RunIt(unittest.TestCase):
    def test_kicad_gets_a_copy(self):
        seen = []

        def fake(cmd, **kw):
            seen.append((cmd[-1], sorted(os.listdir(os.path.dirname(cmd[-1])))))
            return subprocess.CompletedProcess(cmd, 1, "", "no")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(subprocess, "run", fake):
            for ext in ("pcb", "pro", "dru", "prl"):
                (Path(d) / f"a.kicad_{ext}").write_text("x")
            kicad_drc.run_drc(str(Path(d) / "a.kicad_pcb"), cli="x")
            self.assertNotEqual(os.path.dirname(seen[0][0]), d)
            self.assertEqual(seen[0][1], ["board.kicad_dru", "board.kicad_pcb", "board.kicad_pro"])

    def test_a_missing_program_and_a_failing_one(self):
        with mock.patch.dict(os.environ, {"KICAD_CLI": str(Path(tempfile.gettempdir()) / "nothing-here")}):
            self.assertIn("not found", kicad_drc.run_drc("x.kicad_pcb")[1])
        got, why = kicad_drc.run_drc(__file__, cli=sys.executable)
        self.assertIsNone(got)
        self.assertIn("no report", why)

    def test_a_slow_one_is_stopped(self):
        with mock.patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("x", 1)):
            self.assertIn("longer than", kicad_drc.run_drc(__file__, cli="x", limit=1)[1])

    def test_nets_with_brackets(self):
        self.assertEqual(kicad_drc._nets([{"description": "Pad 1 [/D[0]] of U1 on F.Cu"}, {"description": "Track [Net-(U1-A)] on F.Cu, length 1 mm"},
                                          {"description": "Pad [<no net>] of U1 on F.Paste"}]), ["/D[0]", "Net-(U1-A)"])


def fp(ref, *pads):
    return {"reference": ref, "pads": list(pads)}


def hole(x, y, d, **more):
    return {"number": "", "type": "np_thru_hole", "abs_x": x, "abs_y": y, "width": d, "height": d, "drill": d, "shape": "circle", **more}


def seg(x1, y1, x2, y2, w=0.25):
    return {"segments": [{"x1": x1, "y1": y1, "x2": x2, "y2": y2, "width": w, "layer": "F.Cu", "net": 1}]}


class Holes(unittest.TestCase):
    def run_it(self, fps, tracks=None):
        return analyze_copper_over_holes(fps, tracks or {"segments": []}, {1: "+3V3"})

    def test_track_across_and_beside(self):
        f, = self.run_it([fp("USB1", hole(10, 10, 0.6))], seg(5, 10.2, 15, 10.2, 1.0))
        self.assertEqual((f["severity"], f["nets"], f["components"]), ("error", ["+3V3"], ["USB1"]))
        self.assertEqual(self.run_it([fp("USB1", hole(10, 10, 0.6))], seg(5, 10.5, 15, 10.5)), [])

    def test_pad_of_another_part(self):
        pad = {"number": "1", "type": "smd", "abs_x": 10.3, "abs_y": 10, "width": 2.2, "height": 1.6, "shape": "rect", "layers": ["F.Cu"], "net_name": "SCL"}
        self.assertEqual(self.run_it([fp("USB1", hole(10, 10, 0.6)), fp("J28", pad)])[0]["components"], ["USB1", "J28"])
        self.assertEqual(self.run_it([fp("USB1", hole(10, 10, 0.6), pad)]), [])
        self.assertEqual(self.run_it([fp("USB1", hole(10, 10, 0.6)), fp("J28", {**pad, "layers": ["F.Paste"]})]), [])

    def test_vias_and_arcs(self):
        f, = analyze_copper_over_holes([fp("H1", hole(10, 10, 3))], {"segments": []}, {1: "GND"}, {"vias": [{"x": 11, "y": 10, "size": 0.6, "net": 1}]})
        self.assertIn("a GND via", f["summary"])
        arc = {"start": [5, 10], "mid": [10, 10.5], "end": [15, 10], "width": 0.2, "layer": "F.Cu", "net": 1}
        self.assertEqual(len(self.run_it([fp("H1", hole(10, 10.4, 0.6))], {"segments": [], "arcs": [arc]})), 1)
        self.assertEqual(self.run_it([fp("H1", hole(10, 9, 0.6))], {"segments": [], "arcs": [arc]}), [])

    def test_slot_direction(self):
        slot = hole(10, 10, 3.0, drill_h=1.0, drill_shape="oval")
        self.assertEqual(len(self.run_it([fp("J1", slot)], seg(11.2, 5, 11.2, 15))), 1)
        self.assertEqual(self.run_it([fp("J1", {**slot, "angle": 90})], seg(11.2, 5, 11.2, 15)), [])


if __name__ == "__main__":
    unittest.main()
