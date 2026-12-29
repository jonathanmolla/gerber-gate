"""XV-005 and XV-006: pads against symbol pins, and long lists joined into one line."""
import unittest

import circuit  # noqa: F401
from cross_analysis import check_pad_nets
from repeats import by_place, join_lists


def both(sch, board, kinds=None, drop=()):
    """sch and board: {ref: {pin: net}}"""
    kinds = kinds or {}
    nets = {}
    for ref, pins in sch.items():
        for num, net in pins.items():
            nets.setdefault(net, {"pins": []})["pins"].append({"component": ref, "pin_number": num, "pin_name": "~"})
    s = {"components": [{"reference": r, "type": kinds.get(r, "ic"), "lib_id": "Device:X", "value": "v", "pin_nets": p, "in_bom": True, "on_board": True, "dnp": False} for r, p in sch.items()], "nets": nets}
    b = {"footprints": [{"reference": r, "library": "L:F", "pad_nets": {k: {"net": n} for k, n in p.items() if n}, "pads_without_net": [k for k, n in p.items() if not n]} for r, p in board.items()]}
    return check_pad_nets(s, b)


SCH = {"U1": {"1": "A", "2": "B", "3": "GND"}, "U2": {"1": "A", "2": "B", "3": "GND"}, "U3": {"1": "A", "2": "B", "3": "GND"}, "R1": {"1": "A", "2": "B"}}
KIND = {"R1": "resistor"}


class Pads(unittest.TestCase):
    def test_same_wiring_with_other_names(self):
        board = {r: {k: "/x/" + n for k, n in p.items()} for r, p in SCH.items()}
        self.assertEqual(both(SCH, board, KIND), [])

    def test_the_same_name_decides_a_tie(self):                       # ring: the LED, not the resistors, is wired differently
        sch = {**SCH, "D2": {"1": "RED", "2": "RED_A"}, "R6": {"1": "X", "2": "RED"}, "R7": {"1": "Y", "2": "RED_A"}}
        board = {**sch, "D2": {"1": "RED_A", "2": "RED"}}
        said = both(sch, board, {**KIND, "D2": "ic", "R6": "resistor", "R7": "resistor"})[0]["summary"]
        self.assertIn("D2.1", said)
        self.assertNotIn("R6", said)
        two = both({**sch, "D3": sch["D2"]}, {**board, "D3": board["D2"]}, {**KIND, "R6": "resistor", "R7": "resistor"})[0]["summary"]
        self.assertIn("D3.1", two)                                    # two wrong parts do not outvote one right resistor
        self.assertNotIn("R6", two)

    def test_one_pad_on_another_net(self):
        got = both(SCH, {**SCH, "U3": {"1": "A", "2": "GND", "3": "GND"}}, KIND)
        self.assertEqual([(f["rule_id"], f["severity"], f["components"]) for f in got], [("XV-006", "error", ["U3"])])
        self.assertIn("U3.2 is on GND, not on B", got[0]["summary"])

    def test_pad_without_a_net(self):
        self.assertIn("U3.2 is on no net", both(SCH, {**SCH, "U3": {"1": "A", "2": None, "3": "GND"}}, KIND)[0]["summary"])

    def test_a_resistor_turned_round_is_no_difference(self):
        self.assertEqual(both(SCH, {**SCH, "R1": {"1": "B", "2": "A"}}, KIND), [])
        self.assertTrue(both(SCH, {**SCH, "R1": {"1": "B", "2": "A"}}, {"R1": "diode"}))

    def test_a_net_that_never_reached_the_board(self):
        sch = {**SCH, "U4": {"1": "EN"}, "R2": {"1": "EN", "2": "GND"}}
        got = both(sch, {**sch, "U4": {"1": None}, "R2": {"1": None, "2": "GND"}}, KIND)
        self.assertIn("2 pads are wired differently", got[0]["summary"])

    def test_a_crystal_turned_round(self):
        self.assertEqual(both(SCH, {**SCH, "R1": {"1": "B", "2": "A"}}, {"R1": "crystal"}), [])

    def test_pin_without_a_pad(self):
        got = both({**SCH, "Q1": {"B": "A", "C": "B", "E": "GND"}}, {**SCH, "Q1": {"1": None, "2": None, "3": None}}, KIND)
        self.assertEqual([(f["rule_id"], f["severity"], f["components"]) for f in got], [("XV-005", "error", ["Q1"])])

    def test_a_second_pin_of_a_connected_net_needs_no_pad(self):
        self.assertEqual(both({**SCH, "J1": {"1": "GND", "SH": "GND"}}, {**SCH, "J1": {"1": "GND"}}, KIND), [])


def line(rule, summary, ref="U1", net="N", severity="warning", **more):
    return {"detector": "d", "rule_id": rule, "category": "c", "severity": severity, "confidence": "deterministic", "evidence_source": "topology", "summary": summary,
            "description": summary + ".", "components": [ref], "nets": [net], "pins": [], "recommendation": "r", **more}


class Lists(unittest.TestCase):
    def test_many_open_nets_become_one_line_and_keep_every_place(self):
        rows = [line("RT-001", f"Unrouted net N{i} (2 pads)", net=f"N{i}", severity="error") for i in range(20)]
        got = list(rows)
        join_lists(got)
        self.assertEqual((len(got), got[0]["count"], got[0]["severity"], len(got[0]["nets"])), (1, 20, "error", 20))
        self.assertEqual([f["summary"] for f in by_place(got)], [f["summary"] for f in rows])

    def test_few_stay_as_they_are(self):
        rows = [line("RT-001", f"Unrouted net N{i} (2 pads)", net=f"N{i}", severity="error") for i in range(5)]
        got = list(rows)
        join_lists(got)
        self.assertEqual(got, rows)

    def test_errors_and_warnings_stay_apart(self):
        got = [line("PM-001", "Courtyard overlap", severity=s, components=[f"R{i}", f"R{i + 9}"]) for i in range(6) for s in ("error", "warning")]
        join_lists(got)
        self.assertEqual(sorted(f["severity"] for f in got), ["error", "warning"])

    def test_an_open_supply_pin_keeps_its_own_line(self):
        got = [line("NT-001", f"Single-pin net: P{i}", pins=[f"U1.{i}"], pin_name=f"P{i}", pin_type="output") for i in range(9)]
        got.append(line("NT-001", "Single-pin net: VREF", pins=["U1.78"], pin_name="VREF", pin_type="power_in"))
        join_lists(got)
        self.assertEqual(sorted(f["summary"] for f in got), ["9 pins of U1 connect to nothing: P0, P1, P2, P3, P4, P5, P6, P7 and 1 more", "Single-pin net: VREF"])

    def test_board_values_that_are_only_a_symbol_name(self):
        got = [line("XV-002", f'C{i}: value mismatch — "0.1uF" vs "C"', ref=f"C{i}") for i in range(5)] + [line("XV-002", 'C9: value mismatch — "1uF" vs "2uF"', ref="C9")]
        join_lists(got)
        self.assertEqual(len(got), 2)
        self.assertTrue(any(f["summary"].startswith("5 parts have only the name") for f in got))


if __name__ == "__main__":
    unittest.main()
