"""Each gate must pass good input and stop on each kind of fault. Fast; no KiCad or ngspice needed."""
import contextlib
import copy
import io
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from boards import board, pad, seg, via, zone    # before NumPy: it sets the thread limit
import numpy as np

from pcbverify.checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS
from pcbverify.gates import bom, gate, ir, rf, si, spice
from pcbverify.gates.common import Refused, lock_limits
from pcbverify.gates.field import MODEL_ERROR, line

STACK = ('(stackup (layer "F.Cu" (type "copper") (thickness 0.035)) (layer "d" (type "core") (thickness 0.2) (material "FR4")'
         ' (epsilon_r 4.4) (loss_tangent 0.02)) (layer "B.Cu" (type "copper") (thickness 0.035)))')
FULL = [(-10, -10), (40, -10), (40, 10), (-10, 10)]


def write(d, body, name="b.kicad_pcb"):
    t = board(body)
    i, j = t.index("(stackup"), t.index(")\n", t.index("(stackup"))
    p = Path(d, name)
    p.write_text(t[:i] + STACK + t[j:], encoding="utf-8")
    return p


def verdicts(checks, word=""):
    return {c.verdict for c in checks if word in c.name}


class Temp(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)

    def quiet(self, f, *a):
        with contextlib.redirect_stdout(io.StringIO()) as o:
            r = f(*a)
        return r, o.getvalue()


class Limits(Temp):
    def test_loosened_limit_is_refused_until_a_reason_is_given(self):
        p = self.d / "l.toml"
        p.write_text("[a]\nmax = 10\n")
        lock_limits(p)
        lock_limits(p)
        p.write_text("[a]\nmax = 20\n")
        with self.assertRaisesRegex(Refused, "a.max: 10 -> 20"):
            lock_limits(p)
        lock_limits(p, "agreed")
        self.assertEqual(lock_limits(p)[0]["a"]["max"], 20)
        self.assertEqual(json.loads(Path(str(p) + ".lock").read_text())["history"][0]["reason"], "agreed")


class Ir(Temp):
    def setUp(self):
        super().setUp()
        self.ir = ir.build(write(self.d, pad("A", 0, 0) + pad("B", 10, 0) + pad("C", 0, 5, net="GND") + pad("D", 9, 5, net="GND")
                                 + seg(0, 0, 10, 0) + zone(FULL, "B.Cu", "GND")))

    def patch(self, *ops, base=None):
        return ir.apply(self.ir, {"base": base or ir.digest(self.ir), "why": "test", "ops": list(ops)})

    def fails(self, x):
        return {c.name for c in ir.check(x) if c.verdict == FAIL}

    def test_good_board_and_good_patch(self):
        self.assertEqual(self.fails(self.ir), set())
        new = self.patch({"op": "set_net_class", "name": "USB", "fields": {"impedance_ohm": 90, "reference_layer": "B.Cu"}},
                         {"op": "assign_net_class", "class": "USB", "nets": ["P"]})
        self.assertEqual(self.fails(new), set())
        self.assertEqual(self.ir["net_classes"], {})
        self.assertEqual(len(ir.compare(self.ir, new)), 2)

    def test_faulty_results_are_found(self):
        self.assertIn("Floating pin", self.fails(self.patch({"op": "disconnect_pin", "pin": "A.1", "no_connect": False})))
        self.assertIn("Floating pin", self.fails(self.patch({"op": "connect_pin", "pin": "A.1", "net": "NEW"})))
        self.assertIn("Impedance without a reference plane", self.fails(self.patch({"op": "set_net_class", "name": "X", "fields": {"impedance_ohm": 50}})))
        self.assertIn("Unknown net class", self.fails(self.patch({"op": "assign_net_class", "class": "no", "nets": ["P"]})))
        for k in ("epsilon_r", "loss_tangent", "thickness"):
            x = copy.deepcopy(self.ir)
            del x["stackup"][1][k]
            self.assertIn("Stackup incomplete", self.fails(x))
        x = copy.deepcopy(self.ir)
        del x["stackup"][0]["thickness"]
        self.assertIn("Stackup incomplete", self.fails(x))
        x = copy.deepcopy(self.ir)
        x["schematic"] = {"A": {"1": "P", "2": "Q"}}
        self.assertIn("Footprint does not match the symbol", self.fails(x))

    def test_mounting_pads_are_a_question_not_a_fault(self):
        x = copy.deepcopy(self.ir)
        x["pins"]["J1.MP"] = {"net": "", "type": ""}
        self.assertEqual(self.fails(x), set())
        self.assertIn(INCONCLUSIVE, verdicts(ir.check(x), "no matching symbol pin"))
        x["schematic"] = {"J1": {"MP": "GND"}}
        self.assertIn("Floating pin", self.fails(x))

    def test_bad_patches_are_refused(self):
        for op in ({"op": "move", "x": 1}, {"op": "connect_pin", "pin": "Z.9", "net": "P"}, {"op": "connect_pin", "pin": "A.1"},
                   {"op": "set_net_class", "name": "X", "fields": {"width": 1}}, {"op": "set_net_class", "name": "X", "fields": {"track_width": -1}},
                   {"op": "set_reference_plane", "layer": "F.Cu", "net": "GND"}, {"op": "assign_net_class", "class": "a", "nets": ["nope"]},
                   {"op": "connect_pin", "pin": "A.1", "net": "P", "x": 3}, {"op": "set_stackup_layer", "layer": "zz", "fields": {}}):
            with self.assertRaises(Refused, msg=str(op)):
                self.patch(op)
        with self.assertRaisesRegex(Refused, "different IR"):
            self.patch({"op": "connect_pin", "pin": "A.1", "net": "P"}, base="old")

    def test_rejected_patch_writes_nothing(self):
        a, b, c = self.d / "a.json", self.d / "p.json", self.d / "c.json"
        a.write_text(json.dumps(self.ir))
        b.write_text(json.dumps({"base": ir.digest(self.ir), "why": "x", "ops": [{"op": "disconnect_pin", "pin": "A.1", "no_connect": False}]}))
        self.assertEqual(self.quiet(ir.cli, ["apply", str(a), str(b), "-o", str(c)])[0], 1)
        self.assertFalse(c.exists())


class Field(unittest.TestCase):
    def test_microstrip_against_hammerstad_jensen(self):
        for u, er in ((1.0, 4.5), (4.0, 4.5), (1.0, 10.0)):
            f = 6 + (2 * math.pi - 6) * math.exp(-(30.666 / u) ** 0.7528)
            z = 59.9586 * math.log(f / u + math.sqrt(1 + 4 / u / u))
            a = 1 + math.log((u ** 4 + (u / 52) ** 2) / (u ** 4 + 0.432)) / 49 + math.log(1 + (u / 18.1) ** 3) / 18.7
            b = 0.564 * ((er - 0.9) / (er + 3)) ** 0.053
            want = z / math.sqrt((er + 1) / 2 + (er - 1) / 2 * (1 + 10 / u) ** (-a * b))
            got, unc, _ = line(u, 0.002, 1, er)
            self.assertLess(abs(got / want - 1), MODEL_ERROR)
            self.assertLess(abs(got - want), unc)

    def test_differential_stripline_against_cohn(self):
        def k(x):
            a, b = 1, math.sqrt(1 - x * x)
            while abs(a - b) > 1e-14:
                a, b = (a + b) / 2, math.sqrt(a * b)
            return math.pi / 2 / a
        x = math.tanh(math.pi * 0.1) / math.tanh(math.pi * 0.2)
        want = 2 * 30 * math.pi / 2 * k(math.sqrt(1 - x * x)) / k(x)
        self.assertLess(abs(line(0.2, 0.001, 0.5, 4, gap=0.2, h2=0.5)[0] / want - 1), MODEL_ERROR)


class Si(Temp):
    def review(self, body, **budget):
        return si.review(write(self.d, body), budget)

    def test_impedance(self):
        body = lambda w: seg(0, 0, 20, 0, w) + zone(FULL, "B.Cu", "GND")
        c = dict(nets=["P"], ohms=50, tol_pct=10)
        self.assertEqual(verdicts(self.review(body(0.37), impedance=[c]), "impedance on"), {PASS})
        self.assertEqual(verdicts(self.review(body(0.15), impedance=[c]), "impedance on"), {FAIL})
        self.assertEqual(verdicts(self.review(seg(0, 0, 20, 0, 0.37), impedance=[c]), "impedance on"), {FAIL})

    def test_pair_that_separates_is_not_controlled(self):
        far = seg(0, 0, 20, 0, 0.2, net="A") + seg(0, 5, 20, 5, 0.2, net="B") + zone(FULL, "B.Cu", "GND")
        self.assertEqual(verdicts(self.review(far, impedance=[dict(nets=["A", "B"], ohms=90, tol_pct=10)]), "impedance on"), {FAIL})

    def test_skew(self):
        body = seg(0, 0, 20, 0, 0.3, net="A") + seg(0, 2, 30, 2, 0.3, net="B") + zone(FULL, "B.Cu", "GND")
        c = next(c for c in self.review(body, skew=[dict(nets=["A", "B"], max_ps=20)]) if c.name.startswith("Skew"))
        self.assertEqual(c.verdict, FAIL)
        self.assertAlmostEqual(c.value, 10 * math.sqrt(3.3) / 0.2998, delta=4)
        self.assertEqual(verdicts(self.review(body, skew=[dict(nets=["A", "B"], max_ps=80)]), "Skew"), {PASS})

    def test_skew_without_a_plane_is_only_bounded(self):
        body = seg(0, 0, 20, 0, 0.3, net="A") + seg(0, 2, 20, 2, 0.3, net="B")
        self.assertEqual(verdicts(self.review(body, skew=[dict(nets=["A", "B"], max_ps=20)]), "Skew"), {INCONCLUSIVE})

    def test_split_plane_under_a_bent_track(self):
        split = zone([(-10, -10), (9, -10), (9, 10), (-10, 10)], "B.Cu", "GND") + zone([(11, -10), (40, -10), (40, 10), (11, 10)], "B.Cu", "GND")
        run = "".join(seg(x, 0, x + 0.5, 0, 0.3) for x in np.arange(0, 20, 0.5))
        r = [dict(nets=["P"], reference="GND", max_gap_mm=0.5)]
        c = next(c for c in self.review(run + split, return_path=r) if "longest" in c.name)
        self.assertEqual(c.verdict, FAIL)
        self.assertAlmostEqual(c.value, 2.0, delta=0.15)
        self.assertEqual(verdicts(self.review(run + zone(FULL, "B.Cu", "GND"), return_path=r), "longest"), {PASS})
        self.assertEqual(verdicts(self.review(run + zone(FULL, "B.Cu", "VCC"), return_path=r), "longest"), {FAIL})

    def test_layer_change_without_ground_via(self):
        body = seg(0, 0, 10, 0, 0.3) + via(10, 0) + seg(10, 0, 20, 0, 0.3, "B.Cu") + zone(FULL, "B.Cu", "GND") + zone(FULL, "F.Cu", "GND")
        r = [dict(nets=["P"], reference="GND", max_gap_mm=99, max_stitch_mm=3)]
        self.assertEqual(verdicts(self.review(body, return_path=r), "layer change"), {FAIL})
        self.assertEqual(verdicts(self.review(body + via(11, 1, net="GND"), return_path=r), "layer change"), {PASS})

    def test_missing_budget_or_net_never_passes(self):
        out = self.review(seg(0, 0, 9, 0), impedance=[dict(nets=["X"], ohms=50, tol_pct=5)])
        self.assertNotIn(PASS, verdicts(out))
        with self.assertRaises(Refused):
            self.review("", impedance=[dict(nets=["X"], ohms=50)])


class Rf(Temp):
    S = dict(f_min=1e9, f_max=6e9, er=4.4, tand=0.02, h=0.2, w=0.37, t=0.035, length=20, ports=2, z0=50)

    def test_plans_pass_their_own_rules(self):
        for extra in ({}, dict(h=0.1, w=0.18, f_max=2e10), dict(w=0.3, gap=0.2)):
            self.assertLessEqual(verdicts(rf.check_plan(rf.plan({**self.S, **extra}))), {PASS, NOT_CHECKED}, extra)

    def test_each_bad_setup_is_found(self):
        def change(f):
            p = copy.deepcopy(rf.plan(self.S))
            f(p)
            return {c.name for c in rf.check_plan(p) if c.verdict == FAIL}
        self.assertTrue(change(lambda p: p["boundary"].update({"y+": "PEC"})))
        self.assertTrue(change(lambda p: p["boundary"].update({"y+": "PML_4"})))
        self.assertTrue(change(lambda p: p["ports"][0].update(to_z=0.1)))
        self.assertTrue(change(lambda p: p["ports"][0].update(z0=75)))
        self.assertTrue(change(lambda p: p["ports"][1].update(measure_shift=0.1)))
        self.assertTrue(change(lambda p: p["mesh"].update(x=p["mesh"]["x"][::4])))
        self.assertTrue(change(lambda p: p["mesh"].update(z=[0.0] + p["mesh"]["z"][4:])))
        self.assertTrue(change(lambda p: p["mesh"].update(y=[v for v in p["mesh"]["y"] if abs(v) < 5])))
        self.assertTrue(change(lambda p: p["mesh"].update(y=[v for v in p["mesh"]["y"] if abs(v) > 0.18])))

    def s2p(self, gain=0.9, back=None, f=(1, 6), n=51, name="a.s2p"):
        rows = ["# GHz S RI R 50"]
        for x in np.linspace(*f, n):
            t = gain * np.exp(-1j * x)
            b = t if back is None else back * np.exp(-1j * x)
            rows.append(" ".join(f"{v:.6f}" for v in (x, .1, 0, t.real, t.imag, b.real, b.imag, .1, 0)))
        p = self.d / name
        p.write_text("\n".join(rows))
        return p

    def bad(self, *a, **k):
        return {c.name.split(":")[0] for c in rf.check_touchstone(*a, **k) if c.verdict == FAIL}

    def test_touchstone(self):
        good = self.s2p()
        self.assertEqual(self.bad(good, 1e9, 6e9, 50), set())
        self.assertIn("Covers the band", self.bad(good, 1e9, 8e9))
        self.assertIn("Reference impedance", self.bad(good, 1e9, 6e9, 75))
        self.assertIn("Passive", self.bad(self.s2p(1.1, name="b.s2p"), 1e9, 6e9))
        self.assertIn("Reciprocal", self.bad(self.s2p(0.9, 0.5, name="c.s2p"), 1e9, 6e9))
        self.assertIn("Largest phase step between points", self.bad(self.s2p(n=4, name="d.s2p"), 1e9, 6e9))
        self.assertIn("Change between the two meshes", self.bad(good, 1e9, 6e9, ref=self.s2p(0.8, name="e.s2p")))
        self.assertEqual(self.bad(good, 1e9, 6e9, ref=self.s2p(0.895, name="f.s2p")), set())
        (self.d / "g.s2p").write_text("# GHz S RI R 50\n1 2 3\n")
        with self.assertRaises(Refused):
            rf.touchstone(self.d / "g.s2p")

    def test_two_port_order_is_s11_s21_s12_s22(self):
        p = self.d / "o.s2p"
        p.write_text("# MHz S DB R 50\n1 -20 0 -6.0206 90 -40 0 -20 0\n")
        f, s, z = rf.touchstone(p)
        self.assertEqual(f[0], 1e6)
        self.assertAlmostEqual(abs(s[0, 1, 0]), 0.5, places=4)
        self.assertAlmostEqual(abs(s[0, 0, 1]), 0.01, places=6)


class Bom(unittest.TestCase):
    def test_values_in_part_numbers(self):
        for mpn, v in (("GRM219R71E105KA88D", 1e-6), ("RC0603FR-0710KL", 10e3), ("RC0603FR-074K7L", 4700), ("ERJ-3EKF1002V", 10e3)):
            self.assertAlmostEqual(bom.said_by_number(mpn)[1] / v, 1, places=6, msg=mpn)
        for t, v in (("10uF", 1e-5), ("4k7", 4700), ("100n", 1e-7), ("2.2k", 2200), ("0.1µF", 1e-7), ("470", 470)):
            self.assertAlmostEqual(bom.said_by_value(t) / v, 1, places=6, msg=t)
        self.assertIsNone(bom.said_by_value("MCP73833"))

    def test_shared_part_numbers(self):
        def go(parts):
            with mock.patch.object(bom, "board_parts", lambda _: {f"X{i}": dict(value=v, mpn=m, footprint="", pads={}) for i, (v, m) in enumerate(parts)}):
                return {c.name for c in bom.check("b", None) if c.verdict == FAIL}
        self.assertEqual(go([("USB1", "SM04B"), ("USB2", "SM04B")]), set())
        self.assertEqual(go([("0.1uF", "0402WGF1003TCE"), ("100k", "0402WGF1003TCE")]), {"One part number, several values"})
        self.assertEqual(go([("10uF", "GRM219R71E105KA88D")]), {"Value and part number disagree"})


class Spice(unittest.TestCase):
    def test_floating_nets_before_simulation(self):
        cs = spice.cards("t\nV1 in 0 1\nC1 in mid 1u\nC2 mid 0 1u\nM1 d g 0 0 nm\nR1 in d 1k\nR2 in tpyo 1k\n")
        loose, single = spice.floating(cs)
        self.assertEqual(loose, ["g", "mid"])
        self.assertIn("tpyo", single)

    def test_numbers(self):
        for t, v in (("10u", 1e-5), ("1meg", 1e6), ("5m", 5e-3), ("1.5k", 1500), ("2e-3", 2e-3)):
            self.assertAlmostEqual(spice.value(t), v)

    def test_phase_margin(self):
        f = np.logspace(0, 7, 2001)
        t = 1000 / (1 + 1j * f / 100) / (1 + 1j * f / 1e5)          # crosses 1 near 78.6 kHz
        fc = f[np.argmin(abs(abs(t) - 1))]
        want = 180 - math.degrees(math.atan(fc / 100) + math.atan(fc / 1e5))
        y = [[v.real, v.imag] for v in t]
        c = {"name": "pm", "take": "phase_margin"}
        self.assertAlmostEqual(spice.reduce(y, list(f), c), want, delta=0.5)
        with self.assertRaises(Refused):
            spice.reduce([[-a, -b] for a, b in y], list(f), c)


class Gate(Temp):
    def test_board_without_a_stackup_and_voltage(self):
        from pcbverify.kicad import read_board
        p = self.d / "n.kicad_pcb"
        p.write_text(board(seg(0, 0, 9, 0), stackup=False))
        b = read_board(p)
        self.assertEqual(verdicts(gate.escalate(b, []), "voltage"), {INCONCLUSIVE})
        self.assertEqual(verdicts(gate.escalate(b, [], 300), "300 V"), {INCONCLUSIVE})
        self.assertEqual(gate.escalate(b, [], 12), [])

    def test_default_limits_are_not_held_against_a_board_without_a_project(self):
        from types import SimpleNamespace as N
        from pcbverify.checks import Check
        c = [Check("rules", "DRC: 9 more track width", FAIL), Check("rules", "DRC: shorting items", FAIL)]
        out = gate.without_project(N(path=self.d / "x.kicad_pcb"), c)
        self.assertEqual([x.verdict for x in out], [FAIL, INCONCLUSIVE])
        (self.d / "x.kicad_pro").write_text("{}")
        self.assertEqual(gate.without_project(N(path=self.d / "x.kicad_pcb"), c), c)

    def test_other_formats_and_damaged_files_say_what_to_do(self):
        from pcbverify.kicad import read_board
        for name, text, want in (("a.PcbDoc", "x", "import"), ("a.kicad_pcb", "(kicad_pcb)(x)", "damaged")):
            p = self.d / name
            p.write_text(text)
            with self.assertRaisesRegex(ValueError, want):
                read_board(p)

    def test_flags(self):
        import re
        hit = lambda k, n: bool(re.search(gate.FLAGS[k][1], n, re.I))
        for k, yes, no in ((0, ["MAINS_L", "/AC_L", "230V"], ["BASELINE", "+3V3", "LED_LINEAR", "+12V"]), (1, ["PCIE_TX0", "USB3_RX+", "HDMI_D0"], ["USB_D+", "SDA", "CSIO-", "ADDR3", "GND_P"]),
                           (2, ["ANT", "/RF_IN", "GPS"], ["PERF", "INTERFERE", "CANTX"]), (3, ["VBAT", "/BAT+", "LIPO"], ["COMBAT", "GND"])):
            self.assertTrue(all(hit(k, n) for n in yes), (k, [n for n in yes if not hit(k, n)]))
            self.assertFalse(any(hit(k, n) for n in no), (k, [n for n in no if hit(k, n)]))


if __name__ == "__main__":
    unittest.main()
