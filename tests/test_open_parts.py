"""Gap 46 and 58: a part with an open end is a warning of its own, and a schematic without connections is said once."""
import unittest

from circuit import C, D, J, L, R, circuit, part
from open_parts import check_open_parts
from repeats import by_place, join_lists


def found(*parts, single=(), marked=()):
    ctx = circuit(*parts)
    for n in marked:
        ctx.nets[n]["no_connect"] = True
    single = list(single)
    return check_open_parts(ctx.components, ctx.nets, single), single


FILL = [R(f"R{i}", "10k", "+5V", "GND") for i in range(90, 99)]


class OpenParts(unittest.TestCase):
    def said(self, *parts, **more):
        return [f["summary"] for f in found(*parts, *FILL, **more)[0]]

    def test_two_ended_parts(self):
        self.assertEqual(self.said(C("C41", "22u", "__unnamed_1")), ["C41 (22u) does nothing: its pin 1 connects to nothing"])
        self.assertEqual(self.said(D("D4", "__unnamed_1", "GATE"), R("R1", "1k", "GATE", "GND")), ["D4 (1N4148) does nothing: its pin 2 (A) connects to nothing"])
        self.assertEqual(self.said(C("C1", "1u", "__unnamed_1", "__unnamed_2")), ["C1 (1u) connects to nothing: both its ends are open"])
        self.assertEqual(self.said(C("C1", "1u", "+5V"), L("L1", "+5V", "GND")), [])

    def test_the_name_of_the_net_is_shown_to_compare_it(self):
        f = found(R("R1", "5k1", "USB_CC1", "GND"), *FILL)[0][0]
        self.assertIn("USB_CC1", f["description"])
        self.assertEqual((f["severity"], f["components"], f["nets"], f["pins"]), ("warning", ["R1"], ["USB_CC1"], ["R1.1"]))

    def test_a_no_connect_mark_and_a_part_that_is_not_fitted_are_meant(self):
        self.assertEqual(self.said(C("C41", "22u", "X"), marked=["X"]), [])
        self.assertEqual(self.said({**C("C41", "22u", "X"), "dnp": True}), [])

    def test_transistor(self):
        q = lambda c, name="C": part("Q15", "transistor", {"1": ("B", "IN"), "2": ("E", "+5V"), "3": (name, c)}, "MMBT3906")
        self.assertEqual(self.said(q("misspelt"), R("R1", "1k", "IN", "GND")), ["Q15 (MMBT3906) cannot work: its pin 3 (C) connects to nothing"])
        self.assertEqual(self.said(q("OUT"), R("R1", "1k", "IN", "OUT")), [])
        # one of the drain pins is enough
        power = part("Q1", "transistor", {"1": ("G", "IN"), "2": ("S", "GND"), "3": ("D", "OUT"), "4": ("D", "__unnamed_1")}, "X")
        self.assertEqual(self.said(power, R("R1", "1k", "IN", "OUT")), [])

    def test_parts_with_spare_ends(self):
        relay = part("K1", "relay", {"1": ("~", "+5V"), "2": ("~", "GND"), "3": ("~", "__unnamed_1")}, "Relay")
        throw = part("SW1", "switch", {"1": ("A", "+5V"), "2": ("B", "GND"), "3": ("C", "__unnamed_1")}, "SPDT")
        pack = part("RN1", "resistor_network", {"1": ("R1.1", "+5V"), "2": ("R1.2", "GND"), "3": ("R2.1", "__unnamed_1"), "4": ("R2.2", "__unnamed_2")}, "R_Pack")
        self.assertEqual(self.said(relay, throw, pack), [])

    def test_test_point_and_connector(self):
        tp = part("TP1", "test_point", {"1": ("1", "+5V_AUDIO")}, "+5V_AUDIO")
        self.assertEqual(self.said(tp), ["Test point TP1 (+5V_AUDIO) connects to nothing"])
        self.assertEqual(self.said(J("J9", "+5V", "GND", "tx_controller", "GND")), ["J9 (Conn) has a named signal that goes nowhere else: tx_controller (pin 3)"])
        self.assertEqual(self.said(J("J9", "+5V", "GND", "__unnamed_1", "NC_3", "GND", "+5V")), [])          # an unused contact, and one that is called so
        self.assertEqual(self.said(J("J1", "+5V", "GND", "PA1", "PA2", "PA3", "+5V", "GND", "GND")), [])      # a plug shared with another board

    def test_the_information_line_about_the_same_pin_goes(self):
        line = {"rule_id": "NT-001", "pins": ["C41.1"], "components": ["C41"]}
        other = {"rule_id": "NT-001", "pins": ["U1.4"], "components": ["U1"]}
        self.assertEqual(found(C("C41", "22u", "X"), *FILL, single=[line, other])[1], [other])

    def test_many_are_one_line_with_every_place(self):
        out, _ = found(*(C(f"C{i}", "1u", f"__unnamed_{i}") for i in range(5)), *FILL)
        before = list(out)
        join_lists(out)
        self.assertEqual([f["summary"] for f in out], ["5 parts have an end that connects to nothing: C0, C1, C2, C3, C4"])
        self.assertEqual([p["pins"] for p in by_place(out)], [p["pins"] for p in before])

    def test_a_schematic_without_connections(self):
        loose = [R(f"R{i}", "1k", f"__unnamed_{2 * i}", f"__unnamed_{2 * i + 1}") for i in range(12)]
        out, single = found(*loose, single=[{"rule_id": "NT-001", "pins": ["R1.1"]}])
        self.assertEqual([(f["rule_id"], f["severity"], f["summary"]) for f in out], [("NT-003", "error", "The schematic connects almost nothing: 24 of 24 pins are alone on their net")])
        self.assertEqual(single, [])
        self.assertEqual([f["rule_id"] for f in found(*loose[:4])[0]], ["NT-002"] * 4)                          # too small to say that


if __name__ == "__main__":
    unittest.main()
