"""Gaps 13, 15, 16, 17, 25 and 33: bare mask areas, drills over pads, switching speed, paste count, shifter direction, filters."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills")
for part in ("kicad/scripts", "emc/scripts"):
    sys.path.insert(0, os.path.join(ROOT, part))

from analyze_gerbers import analyze_gerbers
from domain_detectors import _BIDIR_KEYWORDS, _UNIDIR_KEYWORDS
from emc_rules import check_switching_harmonics
from kicad_core.parts import lookup_switching_freq
from kicad_core.sexp import parse
from pcb.copper import analyze_bare_mask, analyze_drill_over_pad
from pcb.reader import extract_mask_areas


def pad(number="1", net="VIN", x=0, y=0, w=1.7, h=1.7, drill=1.0, kind="thru_hole", layers=("*.Cu", "*.Mask"), **more):
    out = {"number": number, "net_name": net, "abs_x": x, "abs_y": y, "width": w, "height": h, "type": kind, "layers": list(layers), **more}
    if drill:
        out["drill"] = drill
    return out


def smd(number, net, x, y=0, layers=("F.Cu", "F.Mask", "F.Paste")):
    return pad(number, net, x, y, 1, 1, None, "smd", layers)


class DrillOverPad(unittest.TestCase):
    def go(self, *pads):
        return [(f["rule_id"], f["severity"]) for f in analyze_drill_over_pad([{"reference": "J1", "pads": list(pads)}])]

    def test_hole_as_large_as_the_pad(self):
        self.assertEqual(self.go(pad(drill=2.0)), [("HC-002", "error")])
        self.assertEqual(self.go(pad(drill=1.7)), [("HC-002", "error")])
        self.assertEqual(self.go(pad(w=3.0, drill=1.7)), [("HC-002", "warning")])
        self.assertEqual(self.go(pad(w=3.0, h=1.6, drill=2.5, drill_h=1.0)), [])
        self.assertEqual(self.go(pad(w=3.0, h=1.6, drill=1.0, drill_h=1.6)), [("HC-002", "warning")])

    def test_what_is_not_a_fault(self):
        for p in (pad(), pad(drill=2.0, net=""), pad(number="", drill=2.0), pad(drill=2.0, is_custom=True), pad(drill=2.0, _drill_offset=True), pad(drill=2.0, kind="np_thru_hole")):
            self.assertEqual(self.go(p), [], p)
        self.assertEqual(self.go(pad(drill=2.0), pad(w=4, h=4, drill=None, kind="smd")), [])     # a second pad 1 carries the copper
        self.assertEqual(self.go(pad(drill=2.0), pad("2", "GND", w=4, h=4, drill=None, kind="smd")), [("HC-002", "error")])


class BareMask(unittest.TestCase):
    SQUARE = "(pts (xy -5 -5) (xy 5 -5) (xy 5 5) (xy -5 5))"

    def go(self, shape, *pads):
        areas = extract_mask_areas(parse(f"(kicad_pcb (version 20241229) {shape})"))
        return [(f["rule_id"], f["severity"]) for f in analyze_bare_mask(areas, [{"reference": "U1", "pads": list(pads)}])]

    def test_area_over_pads_of_two_nets(self):
        two = smd("1", "A", -1), smd("2", "B", 1)
        for shape in (f'(gr_poly {self.SQUARE} (stroke (width 0) (type solid)) (fill solid) (layer "F.Mask"))',
                      '(gr_rect (start -5 -5) (end 5 5) (stroke (width 0.1) (type solid)) (fill yes) (layer "F.Mask"))',
                      f'(zone (net 0) (net_name "") (layer "F.Mask") (hatch edge 0.5) (polygon {self.SQUARE}))'):
            self.assertEqual(self.go(shape, *two), [("MK-001", "warning")], shape)

    def test_hole_in_the_area(self):
        ring = '(zone (net 0) (net_name "") (layer "F.Mask") (polygon (pts (xy -20 -20) (xy 20 -20) (xy 20 20) (xy -20 20))) (polygon %s))' % self.SQUARE
        self.assertEqual(self.go(ring, smd("1", "A", -1), smd("2", "B", 1)), [])
        self.assertEqual(self.go(ring, smd("1", "A", -10), smd("2", "B", 10)), [("MK-001", "warning")])
        apart = '(zone (net 0) (net_name "") (layer "F.Mask") (polygon (pts (xy 20 20) (xy 40 20) (xy 40 40) (xy 20 40))) (polygon %s))' % self.SQUARE
        self.assertEqual(self.go(apart, smd("1", "A", -1), smd("2", "B", 1)), [("MK-001", "warning")])

    def test_what_is_not_a_fault(self):
        area = f'(gr_poly {self.SQUARE} (stroke (width 0) (type solid)) (fill solid) (layer "%s"))'
        two = smd("1", "A", -1), smd("2", "B", 1)
        self.assertEqual(self.go(area % "B.Mask", *two), [])                                     # the other side
        self.assertEqual(self.go(area % "F.SilkS", *two), [])
        self.assertEqual(self.go(area % "F.Mask", smd("1", "A", -1), smd("2", "A", 1)), [])     # one net
        self.assertEqual(self.go(area % "F.Mask", smd("1", "A", -1), smd("2", "B", 9)), [])     # outside
        fingers = [smd(str(i), f"N{i}", i, layers=("F.Cu", "F.Mask")) for i in range(4)]
        self.assertEqual(self.go(area % "F.Mask", *fingers), [])                                 # an edge connector gets no solder
        self.assertEqual(self.go('(gr_rect (start -5 -5) (end 5 5) (stroke (width 0.1) (type solid)) (fill no) (layer "F.Mask"))', *two), [])


class Speed(unittest.TestCase):
    def go(self, value, **more):
        return check_switching_harmonics({"findings": [{"detector": "detect_power_regulators", "rule_id": "PR-DET", "ref": "U1", "value": value, "topology": "switching", **more}]})

    def test_speeds_from_datasheets(self):
        for part, speed in (("AP63203WU-7", 1.1e6), ("AP63200WU", 500e3), ("TPS40305", 1.2e6), ("SY8089AAAC", 1.0e6), ("SY8089A1AAC", 1.5e6),
                            ("TPS62A06DRLR", 2.2e6), ("LM3671MF 3.3", 2.0e6), ("LMR51635YDDCR", 1.1e6), ("LMR51635XDDCR", 400e3)):
            self.assertEqual(lookup_switching_freq(part), speed, part)
        self.assertIsNone(lookup_switching_freq("LMR51635"))

    def test_one_line_that_says_what_is_assumed(self):
        known, = self.go("AP63203WU-7", switching_frequency_hz=1.1e6)
        self.assertEqual((known["severity"], known["frequency_assumed"]), ("info", False))
        guess, = self.go("XYZ123", switching_frequency_hz=500e3)
        self.assertEqual((guess["severity"], guess["frequency_assumed"]), ("info", True))
        self.assertIn("assumed", guess["summary"])
        self.assertEqual(self.go("XYZ123", switching_frequency_hz=0), [])


class PasteCount(unittest.TestCase):
    HEAD = "%FSLAX46Y46*%\n%MOMM*%\n%TF.FileFunction,{}*%\nG04 start*\n"

    def go(self, copper, paste, named=True):
        def layer(function, spots):
            text = self.HEAD.format(function)
            for number, (role, count) in enumerate(spots, 10):
                text += (f"%TA.AperFunction,{role}*%\n" if named else "") + f"%ADD{number}C,1.000000*%\n" + ("%TD*%\n" if named else "")
                text += f"D{number}*\n" + "".join(f"X{i * 2000000}Y{number * 2000000}D03*\n" for i in range(count))
            return text + "M02*\n"
        with tempfile.TemporaryDirectory() as d:
            for name, text in (("b-F_Cu.gtl", layer("Copper,L1,Top", copper)), ("b-F_Paste.gtp", layer("Paste,Top", paste))):
                with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                    f.write(text)
            return [(f["rule_id"], f["severity"]) for f in analyze_gerbers(d)["findings"] if f["rule_id"] == "GR-004"]

    def test_vias_need_no_paste(self):
        self.assertEqual(self.go([("SMDPad,CuDef", 10), ("ViaPad", 40), ("ComponentPad", 10)], [("Other", 10)]), [])
        self.assertEqual(self.go([("SMDPad,CuDef", 10), ("ViaPad", 40)], [("Other", 4)]), [("GR-004", "warning")])
        self.assertEqual(self.go([("BGAPad,CuDef", 200), ("SMDPad,CuDef", 20)], [("Other", 20)]), [("GR-004", "warning")])

    def test_files_that_do_not_name_their_pads(self):
        self.assertEqual(self.go([("x", 50)], [("x", 10)], named=False), [("GR-004", "info")])


class Shifters(unittest.TestCase):
    def test_txs_parts_work_both_ways(self):
        self.assertTrue(any(k in "txs0108epwr" for k in _BIDIR_KEYWORDS))
        self.assertFalse(any(k in "txs0108epwr" for k in _UNIDIR_KEYWORDS))


if __name__ == "__main__":
    unittest.main()
