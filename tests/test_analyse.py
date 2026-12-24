"""The automatic analyzers against closed forms, planted faults and published measurements."""
import json
import math
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from boards import board, pad, seg, via, zone    # before NumPy: it sets the thread limit
import numpy as np

from pcbverify import auto, highspeed, makers, network, pdn, radio, thermal
from pcbverify.kicad import read_board


def load(text):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d, "b.kicad_pcb")
        p.write_text(text, encoding="utf-8")
        return read_board(p)


def pair(gap=0.3, plane=True, cut=False):
    """A 40 mm USB pair over ground, from U1 to J1."""
    out = ""
    for k, n in enumerate(("USB_DP", "USB_DN")):
        y = 10 + k * (0.6 + gap)
        out += seg(5, y, 45, y, 0.6, net=n, uuid=f"t{k}") + pad("U1" , 5, y, .5, .5, n, num=str(k + 1)) + pad("J1", 45, y, .5, .5, n, num=str(k + 1))
    if plane:
        out += zone([(0, 0), (50, 0), (50, 20), (0, 20)], "B.Cu", "GND") if not cut else zone([(0, 0), (15, 0), (15, 20), (0, 20)], "B.Cu", "GND") + zone([(35, 0), (50, 0), (50, 20), (35, 20)], "B.Cu", "GND")
    return load(board(out).replace('(type "core") (thickness 1.53)', '(type "core") (thickness 0.3) (epsilon_r 4.3) (loss_tangent 0.02)'))


class Links(unittest.TestCase):
    def test_pairs_by_name(self):
        got = highspeed.pairs(["PCIE_TX0_P", "PCIE_TX0_N", "D+", "D-", "USB_DP", "USB_DM", "CANH", "LED_P", "RESET_N"])
        self.assertEqual({frozenset(p) for p in got}, {frozenset(p) for p in (("PCIE_TX0_P", "PCIE_TX0_N"), ("D+", "D-"), ("USB_DP", "USB_DM"))})

    def test_perfect_channel_has_an_open_eye_and_a_notch_closes_it(self):
        f = np.arange(256) * 5e9 / 32
        self.assertGreater(highspeed.eye(np.exp(-2j * math.pi * f * 1e-10), 5, f)[0], 0.8)
        echo = 1 - 0.9 * np.exp(-2j * math.pi * f * 4e-10)              # a strong echo two bits late
        self.assertLess(highspeed.eye(echo, 5, f)[0], 0.2)

    def test_line_delay_and_missing_plane(self):
        good, bad = (highspeed.review(auto.Facts(pair(cut=c))) for c in (False, True))
        d = good[1][0]
        self.assertEqual((d["kind"], d["need"]), ("USB 2", 0.48))
        self.assertLess(d["skew"], 0.5)
        self.assertGreater(d["fastest"], 5)
        self.assertFalse([c for c in good[0] if "without a plane" in c.name])
        hit = [c for c in bad[0] if "without a plane" in c.name]
        self.assertAlmostEqual(hit[0].value, 20, delta=3)

    def test_open_stub_absorbs_at_a_quarter_wave(self):
        """Checked in the lab on Antmicro's board (references/README.md); here against the formula."""
        b = load(board(seg(5, 10, 45, 10, 0.57, net="N") + seg(25, 10, 25, 20, 0.57, net="N", uuid="q") + pad("J1", 5, 10, .3, .3, "N") + pad("J2", 45, 10, .3, .3, "N")
                       + zone([(0, 0), (50, 0), (50, 30), (0, 30)], "B.Cu", "GND")).replace("(thickness 1.53)", "(thickness 0.3) (epsilon_r 4.3) (loss_tangent 0.02)"))
        n = network.Net(network.Copper(b), "N", {"GND"})
        f = np.linspace(1e9, 8e9, 1401)
        s = np.abs(n.sparams([n.pad("J1.1"), n.pad("J2.1")], f)[:, 1, 0])
        ps = next(x[3] for x in n.lines)                                # delay per mm
        self.assertAlmostEqual(f[s.argmin()] / 1e9, 1000 / (4 * 10 * ps), delta=0.25)


    def test_more_series_nets_than_are_followed(self):
        """Used to crash: the far pad of a part on an unfollowed net has no node."""
        out = seg(5, 10, 45, 10, 0.5, net="USB_DP") + seg(5, 11, 45, 11, 0.5, net="USB_DN", uuid="n")
        for k, n in enumerate(("USB_DP", "USB_DN")):
            out += pad("U1", 5, 10 + k, .5, .5, n, num=str(k + 1)) + pad("J1", 45, 10 + k, .5, .5, n, num=str(k + 1))
        for k in range(9):
            out += pad(f"R{k + 1}", 8 + 4 * k, 10, .4, .4, "USB_DP", num="1") + pad(f"R{k + 1}", 8 + 4 * k, 8, .4, .4, f"X{k}", num="2")
        b = load(board(out + zone([(0, 0), (50, 0), (50, 20), (0, 20)], "B.Cu", "GND")).replace('(type "core") (thickness 1.53)', '(type "core") (thickness 0.3) (epsilon_r 4.3) (loss_tangent 0.02)'))
        b.parts.update({f"R{k + 1}": "22" for k in range(9)})
        checks, data, _ = highspeed.review(auto.Facts(b))
        self.assertTrue(data)
        self.assertTrue([c for c in checks if "parts not followed" in c.name], [c.name for c in checks])


class Radio(unittest.TestCase):
    def test_patch_against_a_measured_antenna(self):
        """37.4 x 29 mm on 1.6 mm FR-4, measured at 2.48 GHz (github.com/BRshreya29/RF_Energy_Harvester). The result was known beforehand."""
        self.assertAlmostEqual(radio.patch(37.4, 29.0, 1.6, 4.4)[1] / 2.48e9, 1, delta=0.03)

    def test_an_led_is_not_a_socket(self):
        """"LED_Small" holds the letters SMA."""
        b = load(board(pad("U1", 5, 10, .5, .5, "LED1", num="7") + pad("D1", 20, 10, .5, .5, "LED1", num="2") + pad("J1", 30, 10, .5, .5, "X") + seg(5, 10, 20, 10, .3, net="LED1")))
        b.parts.update(D1="LED_Small", J1="U.FL")
        self.assertNotIn("LED1", [d["net"] for d in radio.feeds(auto.Facts(b))])
        self.assertTrue(all(radio.re.search(radio.SOCKET, t, radio.re.I) for t in ("Connector_Coaxial:SMA_Amphenol", "U.FL-R-SMT", "RP-SMA", "Coaxial")))
        self.assertFalse(any(radio.re.search(radio.SOCKET, t, radio.re.I) for t in ("LED_Small", "Plasma")))

    def test_feed_line_does_not_count_as_patch(self):
        p = [(0, 0), (0, 29), (15.7, 29), (15.7, 21), (17.2, 21), (17.2, 54), (20.1, 54), (20.1, 21), (21.6, 21), (21.6, 29), (37.4, 29), (37.4, 0)]
        self.assertTrue(np.allclose(sorted(radio.body_size([p], None)), [29, 37.4], atol=0.1))


class Power(unittest.TestCase):
    def test_values(self):
        for t, want in (("100n", 1e-7), ("4u7", 4.7e-6), ("0.1uF/16V", 1e-7), ("10k", 1e4), ("4R7", 4.7), ("22pF", 22e-12)):
            self.assertAlmostEqual(network.value(t)[1] / want, 1, 6, t)

    def test_voltages_from_names_but_not_from_signals(self):
        for n, v in (("+3V3", 3.3), ("VDD_1V8", 1.8), ("+12V", 12), ("VBUS", 5), ("VBUS_EN", None), ("Net-(U1-VBUS_SENSE)", None), ("GPIO12", None)):
            self.assertEqual(auto.volts_from_name(n), v, n)

    def test_bom_columns_and_ranges(self):
        b = auto.read_bom("x.csv", b'Comment;Designator;MPN\n100n;"C1, C3-C5";ABC\n')
        self.assertEqual((sorted(b), b["C4"]["mpn"]), (["C1", "C3", "C4", "C5"], "ABC"))
        with self.assertRaises(ValueError):
            auto.read_bom("x.csv", b"a,b\n1,2\n")

    def test_missing_decoupling_is_found(self):
        body = "".join(pad("U1", 10 + k, 10, .5, .5, n, num=str(k + 1)) for k, n in enumerate(("+3V3", "GND", "A", "B"))) + pad("J1", 2, 10, 1, 1, "+3V3") + seg(2, 10, 10, 10, .5, net="+3V3") + zone([(0, 0), (30, 0), (30, 20), (0, 20)], "B.Cu", "GND")
        f = auto.Facts(load(board(body).replace('"Value" "v"', '"Value" "STM32F103"')))
        f.rails["+3V3"]["source"] = "J1.1"
        self.assertIn("U1: no decoupling on +3V3", [c.name for c in pdn.review(f)[0]])


class Heat(unittest.TestCase):
    def test_all_heat_leaves_through_the_faces(self):
        e = [(0, 0), (60, 0), (60, 40), (0, 40), (0, 0)]
        b = NS(outline=list(zip(e, e[1:])), copper=["F.Cu", "B.Cu"], fills=[], tracks=[], vias=[], pads=[], z={"F.Cu": 0, "B.Cu": 1.6})
        p = thermal.Plate(b, {"F.Cu": .035, "B.Cu": .035}, 1)
        q = NS(at=(30, 20), polys=[[(25, 15), (35, 15), (35, 25), (25, 25)]], layers=("F.Cu",), number="1", drill=0)
        r = p.settle(b, [([q], 1.0)], [], 25, film=10)
        side = (10 + 8) * 1.6 / 2 * 200 * 1e-6
        out = 10e-6 * (r["top"].sum() + r["bottom"].sum()) + sum((18 * 0.8e-6) * (r[k][0].sum() + r[k][-1].sum() + r[k][:, 0].sum() + r[k][:, -1].sum()) for k in ("top", "bottom"))
        self.assertAlmostEqual(out, 1.0, delta=0.03)
        self.assertGreater(r["parts"][0], r["top"].max())

    def test_film_is_in_the_textbook_range(self):
        for up, lo, hi in ((True, 10, 16), (False, 7, 12)):
            self.assertTrue(lo < float(thermal.film_h(np.array(40.0), 25, 20, up)) < hi)


    def test_unknown_heat_is_not_a_pass(self):
        from pcbverify.checks import INCONCLUSIVE, verify_physics
        body = pad("U1", 10, 10, .5, .5, "VCC", num="1") + pad("U1", 12, 10, .5, .5, "GND", num="2") + pad("J1", 2, 10, 1, 1, "VCC") + pad("J1", 2, 14, 1, 1, "GND", num="2") + seg(2, 10, 10, 10, .5, net="VCC") + zone([(0, 0), (30, 0), (30, 20), (0, 20)], "F.Cu", "GND")
        b = load(board(body))
        s = auto.Facts(b).setup()
        s.update(cells=5000, unheated=["U1"])
        s["board"]["max_board_c"] = 100
        got = [c for c in verify_physics(b, s)[0] if c.name.startswith("Hottest")]
        self.assertTrue(all(c.verdict == INCONCLUSIVE for c in got), got)

    def test_ground_heating_is_no_surer_than_the_currents_that_return(self):
        """Ground is not a supply, so it has no loads of its own; that must not read as 'every current is known'."""
        from pcbverify import analyse
        chip = '(footprint "t:t" (layer "F.Cu") (at 30 10) (property "Reference" "U1") (property "Value" "v")' + "".join(
            f' (pad "{n}" smd rect (at 0 {y}) (size 1 1) (layers "F.Cu") (net "{net}") (uuid "u{n}"))' for n, y, net in ((1, 0, "+3V3"), (2, 4, "GND"), (3, 8, "A"))) + ")"
        body = pad("J1", 2, 10, 1, 1, "+3V3") + pad("J1", 2, 14, 1, 1, "GND", num="2") + chip
        f = auto.Facts(load(board(body + seg(2, 10, 30, 10, 1, net="+3V3") + seg(2, 14, 30, 14, 1, net="GND"))))
        for grade, verdict in ((auto.UNKNOWN, "NOT CHECKED"), (auto.ASSUMED, "NOT CHECKED"), (auto.KNOWN, "PASS")):
            with self.subTest(grade=grade):
                for l in f.rails["+3V3"]["loads"].values():
                    l["grade"] = grade
                got = {c.name: c.verdict for c in analyse.power(f)[0]}
                self.assertEqual(got["GND track heating"], verdict)
                self.assertEqual(got["+3V3 track heating"], verdict)

    def test_bracket_that_kicad_leaves_out(self):
        from pcbverify.sexpr import parse
        n = parse("(pad (teardrops (curved_edges no)filter_ratio 0.9) (enabled yes)))")
        self.assertEqual(n.get("teardrops").value("filter_ratio"), "0.9")
        with self.assertRaises(ValueError):
            parse("(a (b no)other 0.9) (c yes))")


class Whole(unittest.TestCase):
    """Everything together on one small board, as the app runs it."""

    def test_full_run(self):
        from pcbverify import analyse
        body = "".join(pad("U1", 10 + k, 10, .5, .5, n, num=str(k + 1)) for k, n in enumerate(("+3V3", "GND", "USB_DP", "USB_DN")))
        body += pad("J1", 2, 10, 1, 1, "+3V3") + pad("J1", 2, 14, 1, 1, "GND", num="2", layers='"*.Cu"', drill=0.5) + pad("U1", 11, 14, 1, 1, "GND", num="9", layers='"*.Cu"', drill=0.5) + seg(11, 10, 11, 14, .5, net="GND", uuid="g") + seg(2, 10, 10, 10, .5, net="+3V3") + zone([(0, 0), (30, 0), (30, 20), (0, 20)], "B.Cu", "GND")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "b.kicad_pcb")
            p.write_text(board(body).replace('"Value" "v"', '"Value" "STM32F103"'), encoding="utf-8")
            r = analyse.run(read_board(p))
        self.assertTrue(json.dumps(r["data"]))
        self.assertEqual(set(r["data"]), {"parts", "layers", "power", "flow", "heat", "rf", "highspeed"})
        self.assertEqual([c.name for c in r["checks"] if "could not run" in c.note], [])
        self.assertIn("+3V3", [x["net"] for x in r["data"]["power"]["rails"]])


class Makers(unittest.TestCase):
    def test_built_in_and_own_limits(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"PCBVERIFY_HOME": d}):
            for m in makers.BUILT_IN:
                l, src = makers.limits(m, 4, False)
                self.assertTrue(l["track"] and src)
                self.assertIn(f"track_width (min {l['track']:g}mm)", makers.rules(m, l))
            makers.save("My shop", {"track": "0.3", "space": ""})
            self.assertEqual(makers.limits("My shop")[0], {"track": 0.3, "thick": []})
            self.assertNotIn("clearance", makers.rules("My shop", makers.limits("My shop")[0]))
            for name, v in (('x" (rule', {}), ("JLCPCB", {}), ("ok", {"track": "-1"}), ("ok", {"track": "thin"})):
                with self.assertRaises(ValueError):
                    makers.save(name, v)
            makers.remove("My shop")
            self.assertEqual(json.loads(makers.store().read_text()), {})


if __name__ == "__main__":
    unittest.main()
