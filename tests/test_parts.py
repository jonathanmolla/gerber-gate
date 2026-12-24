"""Part identities, the circuit around known parts, current direction and layers, on boards with a known answer."""
import os
import tempfile
import unittest
from unittest import mock

from boards import board, pad, seg, via, zone
from pcbverify import analyse, auto, layers, network, parts, radio
from pcbverify.checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS
from test_analyse import load


def part(ref, value, pins, x=20.0, y=10.0, lib="t:t", extra=""):
    """pins: [(number, net, name)], 1 mm apart."""
    body = "".join(f' (pad "{n}" smd rect (at {k} 0) (size .5 .5) (layers "F.Cu") (net "{net}") (pinfunction "{name}") (uuid "{ref}{n}"))' for k, (n, net, name) in enumerate(pins))
    return f'(footprint "{lib}" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") (property "Value" "{value}"){extra}{body})\n'


def charger(prog="12.7k", vdd="+5V", cout="4.7uF", mpn="MCP73833-AMI/UN"):
    return load(board(part("U2", mpn, [("1", vdd, "VDD"), ("3", "PROG", "PROG"), ("5", "GND", "VSS"), ("9", "VBAT", "VBAT")]) + part("R4", prog, [("1", "PROG", ""), ("2", "GND", "")], y=20)
                      + part("C1", cout, [("1", "VBAT", ""), ("2", "GND", "")], y=24) + part("C2", "1uF", [("1", vdd, ""), ("2", "GND", "")], y=28)
                      + part("J3", "USB", [("1", vdd, "VBUS"), ("2", "GND", "GND")], x=2) + part("J2", "Battery", [("1", "VBAT", ""), ("2", "GND", "")], x=40)))


def said(f, name):
    return next(c for c in parts.circuit(f) if name in c.name)


class Values(unittest.TestCase):
    def test_the_ways_people_write_values(self):
        for t, want in (("u1", ("C", 1e-7)), ("4u7", ("C", 4.7e-6)), ("5.1K", ("R", 5100)), ("5k1", ("R", 5100)), ("R05", ("R", 0.05)), ("4r7", ("R", 4.7)), ("n47", ("C", 4.7e-10)), ("100n", ("C", 1e-7)), ("0.022uf", ("C", 2.2e-8)), ("4.7UF", ("C", 4.7e-6)), ("100 NF", ("C", 1e-7)), ("22PF", ("C", 2.2e-11)), ("10uh", ("L", 1e-5))):
            k, v = network.value(t)
            self.assertEqual(k, want[0], t)
            self.assertAlmostEqual(v / want[1], 1, 6, t)
        for t in ("DNP", "C1", "USB", "BLM18PG121SN1"):
            self.assertEqual(network.value(t), (None, None), t)

    def test_do_not_populate_inside_a_value(self):
        self.assertTrue(load(board(part("R1", "100, 1% (DNP)", [("1", "A", ""), ("2", "B", "")]))).info["R1"]["dnp"])


class Identity(unittest.TestCase):
    def test_a_word_is_no_part_number(self):
        for t in ("LDO", "MCU", "100n", "10uF 0805", "USB", "LED_RED", "v", ""):
            self.assertFalse(parts.is_part_number(t), t)
        for t in ("MCP73833-AMI/UN", "STM32F103", "BAT54CW-7-F", "TPS7A2030PDBVR"):
            self.assertTrue(parts.is_part_number(t), t)

    def test_unknown_chips_are_named_and_nothing_on_them_passes(self):
        b = load(board(part("U1", "chip", [("1", "+3V3", "VDD"), ("2", "GND", "GND"), ("3", "X", "")]) + part("J1", "in", [("1", "+3V3", ""), ("2", "GND", "")], x=2) + seg(2, 10, 20, 10, .5, net="+3V3") + seg(3, 10.0, 21, 10.0, .2, layer="B.Cu", net="GND")))
        f = auto.Facts(b)
        self.assertEqual(parts.missing(f), ["U1"])
        self.assertEqual(said(f, "not identified").verdict, INCONCLUSIVE)
        checks = analyse.power(f)[0]
        self.assertFalse([c for c in checks if "+3V3" in c.name and c.verdict in (PASS, FAIL)], checks)

    def test_labels_are_kept_checked_and_dropped_when_the_part_changes(self):
        b = load(board(part("U1", "chip", [("1", "+3V3", "VDD"), ("2", "GND", "GND"), ("3", "X", "")])))
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"PCBVERIFY_HOME": d}):
            parts.save(b, "b.kicad_pcb", {"U1": {"mpn": "STM32F103C8", "ma": "50"}})
            got = parts.labels(b, "b.kicad_pcb")
            self.assertEqual(got, {"U1": {"mpn": "STM32F103C8", "ma": 50.0}})
            f = auto.Facts(b, labels=got)
            self.assertEqual((f.name["U1"], f.name_from["U1"], parts.missing(f)), ("STM32F103C8", "your label", []))
            self.assertEqual(parts.labels(b, "other.kicad_pcb"), {})
            for ok in ("28C256-15", "628128"):
                self.assertEqual(parts.save(b, "b.kicad_pcb", {"U1": {"mpn": ok}})["U1"]["mpn"], ok)
            for bad in ({"U9": {"mpn": "STM32F103"}}, {"U1": {"mpn": "chip"}}, {"U1": {"ma": "lots"}}, {"U1": {"ma": -1}}, {"U1": {"mpn": "<b>x12345"}}):
                with self.assertRaises(ValueError):
                    parts.save(b, "b.kicad_pcb", bad)
            b.info["U1"]["lib"] = "t:other"
            self.assertEqual(parts.labels(b, "b.kicad_pcb"), {})


class Circuit(unittest.TestCase):
    def test_charger(self):
        f = auto.Facts(charger())
        c = said(f, "charge current")
        self.assertEqual(c.verdict, PASS)
        self.assertAlmostEqual(c.value, 78.74, 2)
        self.assertEqual({said(f, n).verdict for n in ("supply voltage", "input capacitance", "output capacitance")}, {PASS})

    def test_planted_faults_fail(self):
        self.assertEqual(said(auto.Facts(charger(prog="100")), "charge current").verdict, FAIL)           # 10 A
        self.assertEqual(said(auto.Facts(charger(vdd="+12V")), "supply voltage").verdict, FAIL)
        self.assertEqual(said(auto.Facts(charger(cout="100nF")), "output capacitance").verdict, FAIL)

    def test_usb_c_resistors(self):
        for r, want in (("5.1K", PASS), ("56k", INCONCLUSIVE)):
            f = auto.Facts(load(board(part("J1", "USB-C", [("A5", "CC1", "CC1"), ("B5", "CC2", "CC2"), ("A4", "VBUS", "VBUS"), ("A1", "GND", "GND")], lib="Connector_USB:USB_C_Receptacle")
                                      + part("R1", r, [("1", "CC1", ""), ("2", "GND", "")], y=20) + part("R2", r, [("1", "CC2", ""), ("2", "GND", "")], y=24))))
            self.assertEqual({c.verdict for c in parts.circuit(f) if "CC" in c.name}, {want})


class Direction(unittest.TestCase):
    def test_current_leaves_the_source_changes_layer_and_returns(self):
        body = pad("J1", 2, 10, 1, 1, "+3V3") + pad("J1", 2, 14, 1, 1, "GND", num="2") + pad("U1", 40, 10, 1, 1, "+3V3") + pad("U1", 40, 14, 1, 1, "GND", num="2") + pad("U1", 42, 12, 1, 1, "X", num="3")
        body += seg(2, 10, 15, 10, .5, net="+3V3") + via(15, 10, net="+3V3") + seg(25, 10, 15, 10, .5, layer="B.Cu", net="+3V3", uuid="b") + via(25, 10, net="+3V3").replace('"v"', '"v2"')      # the back track is drawn backwards
        body += zone([(24, 9), (41, 9), (41, 11), (24, 11)], "F.Cu", "+3V3") + seg(2, 14, 40, 14, .5, net="GND", uuid="g")
        f = auto.Facts(load(board(body).replace('"Value" "v"', '"Value" "STM32F103"')))
        d = analyse.flow(f, analyse.power(f)[1])
        for t in d["tracks"]:
            self.assertEqual(t[2] > t[0], t[8] == "+3V3", t)
            self.assertAlmostEqual(t[6], 0.15, 3)
        self.assertEqual(sorted((v[0], v[3], v[4]) for v in d["vias"]), [(15.0, 0, 1), (25.0, 1, 0)])
        mid = [p for p in d["pours"] if 28 < p[0] < 38]
        self.assertTrue(mid and all(p[3] > 0 for p in mid))
        self.assertEqual((d["ends"]["+3V3"]["from"][0], d["ends"]["+3V3"]["to"][0][0]), ("J1.1", "U1"))


class Layers(unittest.TestCase):
    def look(self, planes, body=""):
        t = board(seg(5, 10, 45, 10, .3, net="CLK") + body + "".join(planes)).replace("(thickness 1.53)", "(thickness 0.2) (epsilon_r 4.0)").replace("(general (thickness 1.6))", "(general (thickness 0.27))")
        c, d = layers.review(auto.Facts(load(t)))
        return {x.name: x for x in c}, d

    def test_solid_ground_passes(self):
        c, d = self.look([zone([(0, 0), (50, 0), (50, 20), (0, 20)], "B.Cu", "GND")])
        self.assertEqual(c["Fast signals run beside a whole ground plane"].verdict, PASS)
        self.assertEqual((d["layers"][1]["role"], d["layers"][0]["ground"]), ("ground plane", 40))
        self.assertEqual(c["Layers add up to the board's thickness"].verdict, PASS)

    def test_split_is_found_where_it_is(self):
        c, d = self.look([zone([(0, 0), (20, 0), (20, 20), (0, 20)], "B.Cu", "GND"), zone([(23, 0), (50, 0), (50, 20), (23, 20)], "B.Cu", "GND")])
        self.assertEqual(len(d["gaps"]), 1)
        self.assertAlmostEqual(d["gaps"][0][0], 21.5, delta=1.6)
        self.assertAlmostEqual(c["Top: fast signals or clocks without any plane"].value, 3, delta=0.6)

    def test_own_via_and_a_small_hole_are_no_gap(self):
        c, d = self.look([zone([(0, 0), (20, 0), (20, 20), (0, 20)], "B.Cu", "GND"), zone([(21, 0), (44.2, 0), (44.2, 20), (21, 20)], "B.Cu", "GND")], via(45, 10, net="CLK"))
        self.assertEqual(d["gaps"], [])

    def test_power_plane_is_named(self):
        c, _ = self.look([zone([(0, 0), (50, 0), (50, 20), (0, 20)], "B.Cu", "+3V3")])
        self.assertEqual(c["Top: fast signals or clocks over a power plane"].verdict, INCONCLUSIVE)

    def test_wrong_thickness(self):
        t = board(seg(5, 10, 45, 10, .3, net="CLK")).replace("(thickness 1.53)", "(thickness 0.2) (epsilon_r 4.0)")
        c = {x.name: x.verdict for x in layers.review(auto.Facts(load(t)))[0]}
        self.assertEqual(c["Layers add up to the board's thickness"], INCONCLUSIVE)


class Recognition(unittest.TestCase):
    def test_a_display_connector_from_ipex_is_no_antenna_socket(self):
        b = load(board(part("P1", "IPEX 20455-030E", [(str(k), f"S{k}", "") for k in range(6)]) + part("J2", "U.FL", [("1", "FEEDX", ""), ("2", "GND", "")], y=20)))
        self.assertEqual([x["net"] for x in radio.feeds(auto.Facts(b))], ["FEEDX"])

    def test_track_that_misses_the_via_centre_is_connected(self):
        b = load(board(seg(5, 10, 15.2, 10, .1, net="N") + via(15, 10, net="N") + seg(14.8, 10, 25, 10, .1, layer="B.Cu", net="N", uuid="b") + pad("J1", 5, 10, .3, .3, "N") + pad("J2", 25, 10, .3, .3, "N", layers='"B.Cu"')
                       + zone([(0, 0), (30, 0), (30, 20), (0, 20)], "B.Cu", "GND")).replace("(thickness 1.53)", "(thickness 0.3) (epsilon_r 4.3)"))
        n = network.Net(network.Copper(b), "N")
        p = [n.pad_node[(id(q), q.layers[0])] for q in b.pads]
        self.assertGreater(abs(n.sparams(p, [1e8])[0, 1, 0]), 0.9)


if __name__ == "__main__":
    unittest.main()
