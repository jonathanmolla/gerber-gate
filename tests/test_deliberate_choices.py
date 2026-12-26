"""Gap 24: parts left off the board, half-holes and separate grounds that are meant that way."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for sub in ("kicad", "emc"):
    sys.path.insert(0, os.path.join(ROOT, "skills", sub, "scripts"))
from cross_analysis import check_cross_validation  # noqa: E402
from emc_rules import check_ground_domains  # noqa: E402
from pcb.assembly import analyze_placement  # noqa: E402


class LeftOffTheBoard(unittest.TestCase):
    def check(self, *parts):
        sch = {"components": [{"reference": r, "value": "X", "footprint": "", "on_board": on} for r, on in parts]}
        return [(f["severity"], f["components"]) for f in check_cross_validation(sch, {"footprints": []})]

    def test_excluded_symbol_is_a_note_and_a_forgotten_one_a_warning(self):
        self.assertEqual(self.check(("G1", False), ("R1", True)), [("info", ["G1"]), ("warning", ["R1"])])

    def test_unit_that_is_on_the_board_counts(self):
        self.assertEqual(self.check(("U1", False), ("U1", True)), [("warning", ["U1"])])


SQUARE = [(0, 0), (20, 0), (20, 20), (0, 20)]
OUTLINE = {"bounding_box": {"min_x": 0, "min_y": 0, "max_x": 20, "max_y": 20, "width": 20, "height": 20},
           "edges": [{"type": "line", "start": list(a), "end": list(b)} for a, b in zip(SQUARE, SQUARE[1:] + SQUARE[:1])]}


def pad(number, x, y=10.0, **more):
    return {"number": number, "type": "thru_hole", "drill": 1.0, "abs_x": x, "abs_y": y, "width": 1.6, "height": 1.6, **more}


class HalfHoles(unittest.TestCase):
    def severity(self, *pads, library="Connector:PinHeader_1x02"):
        fp = {"reference": "J1", "library": library, "value": "", "x": 19, "y": 10, "layer": "F.Cu", "pads": list(pads),
              "courtyard": {"min_x": 17, "min_y": 8, "max_x": 20.5, "max_y": 12}}
        return [f["severity"] for f in analyze_placement([fp], OUTLINE).get("edge_clearance_warnings", [])]

    def test_edge_row_with_an_inner_row_is_meant(self):
        row = [p for i in range(3) for p in (pad(str(i), 20.01, 8.0 + i), pad(str(i), 18.4, 8.0 + i))]
        self.assertEqual(self.severity(*row), ["info"])

    def test_one_doubled_pad_over_the_edge_is_an_error(self):
        self.assertEqual(self.severity(pad("9", 20.1), pad("9", 18.4), pad("1", 17.5)), ["error"])
        self.assertEqual(self.severity(pad("1", 20.1), pad("2", 20.1, 12.0), pad("1", 18.4)), ["error"])
        self.assertEqual(self.severity(*(pad(n, x, y) for n, y in (("1", 8.0), ("2", 12.0)) for x in (20.1, 14))), ["error"])      # a push button

    def test_castellated_property_is_meant(self):
        for x in (19.999, 20.0, 20.01):
            self.assertEqual(self.severity(pad("1", x, _property="pad_prop_castellated"), library="x:Mod"), ["info"], x)

    def test_plain_header_cut_by_the_edge_is_an_error(self):
        self.assertEqual(self.severity(pad("1", 20.01), pad("2", 17.5)), ["error"])

    def test_hole_past_the_edge_is_an_error(self):
        self.assertEqual(self.severity(pad("1", 20.8), pad("1", 18.4)), ["error"])


def grounds(parts, schematic=None, sides=None):
    """parts: reference -> value of parts between GND and AGND."""
    sides = sides or {"GND": ["U1"], "AGND": ["U2"]}
    return check_ground_domains({
        "ground_domains": {"domain_count": 2, "domains": [{"net": n, "component_count": 9 - i, "components": c + list(parts)}
                                                          for i, (n, c) in enumerate(sides.items())],
                           "multi_domain_components": [{"component": r, "ground_nets": ["GND", "AGND"]} for r in parts]},
        "footprints": [{"reference": r, "value": v, "library": "Jumper:" + v if r[:2] == "JP" else "", "connected_nets": ["GND", "AGND"]} for r, v in parts.items()]},
        schematic)[0]


class SeparateGrounds(unittest.TestCase):
    def test_one_joint_is_right_and_two_are_not(self):
        self.assertEqual(grounds({"R1": "0R"})["severity"], "info")
        self.assertEqual(grounds({"NT1": ""})["severity"], "info")
        self.assertEqual(grounds({"R1": "0R", "FB1": "600R"})["severity"], "warning")

    def test_nothing_or_only_a_capacitor_joins_them(self):
        self.assertIn("Nothing on the board joins AGND to GND", grounds({})["description"])
        self.assertIn("U5 has pins on both", grounds({"U5": "DRV"})["description"])
        self.assertEqual([grounds({"C1": "1n"})["severity"], grounds({"R1": "1M"})["severity"]], ["warning"] * 2)

    def test_what_joins(self):
        for parts, want in (({"RS1": "10m"}, "info"), ({"R1": "R_0603_0R"}, "info"), ({"R1": "0R_0603"}, "info"), ({"R1": "0R DNP"}, "warning"),
                            ({"JP1": "SolderJumper-2_P1.3mm_Bridged"}, "info"), ({"JP1": "SolderJumper-2_P1.3mm_Open"}, "warning"), ({"R1": "10k_0603"}, "warning")):
            self.assertEqual(grounds(parts)["severity"], want, parts)

    def test_shield(self):
        def chassis(net, *parts):
            return check_ground_domains({"ground_domains": {"domain_count": 2, "domains": [
                {"net": "GND", "component_count": 9, "components": ["U1"]},
                {"net": net, "component_count": 2, "components": [p["reference"] for p in parts]}]}, "footprints": list(parts)})[0]["severity"]
        shell = {"reference": "J1", "pad_nets": {"S1": {"net": "PGND", "pin": "SHIELD"}, "1": {"net": "VBUS", "pin": "VBUS"}}}
        power = {"reference": "J1", "pad_nets": {"1": {"net": "VBAT", "pin": "1"}, "2": {"net": "PGND", "pin": "2"}}}
        cap, hole, chip = {"reference": "C1"}, {"reference": "H1"}, {"reference": "U2"}
        self.assertEqual([chassis("PGND", *p) for p in ((shell, cap), (shell, hole), (cap, hole))], ["info"] * 3)
        self.assertEqual([chassis("PGND", *p) for p in ((power, cap), (cap,), (shell, chip), (shell, power))], ["warning"] * 4)
        self.assertEqual([chassis(n, power, {"reference": r}) for n, r in (("SHIELD_GND", "CY1"), ("FGND", "GDT1"), ("GNDPE", "C2"))], ["info"] * 3)
        self.assertEqual([chassis("CHASSIS", power, cap), chassis("CHASSIS", power, chip)], ["info", "warning"])

    def web(self, *joints, sch=None):
        """joints: (reference, value, ground, ground, ...)"""
        nets = sorted({n for j in joints for n in j[2:]})
        return check_ground_domains({
            "ground_domains": {"domain_count": len(nets), "domains": [{"net": n, "component_count": 9 - i, "components": [f"U{i + 1}"]} for i, n in enumerate(nets)],
                               "multi_domain_components": [{"component": j[0], "ground_nets": list(j[2:])} for j in joints]},
            "footprints": [{"reference": j[0], "value": j[1], "library": "", "connected_nets": list(j[2:])} for j in joints]}, sch)[0]

    def test_ring_of_grounds(self):
        a, b, c = ("R1", "0", "AGND", "GND"), ("R2", "0", "AGND", "PGND"), ("R3", "0", "GND", "PGND")
        self.assertEqual(self.web(a, b)["severity"], "info")
        f = self.web(a, b, c)
        self.assertEqual(f["severity"], "warning")
        self.assertIn("closes a ring", f["description"])

    def test_isolation_by_way_of_a_third_ground(self):
        sch = {"findings": [{"detector": "detect_isolation_barriers", "rule_id": "IB-DET", "isolation_components": [{"reference": "U9"}, {"reference": "FB1"}]}]}
        f = self.web(("U9", "ADUM", "GND", "GND_ISO"), ("R1", "0", "AGND", "GND"), ("R2", "0", "AGND", "GND_ISO"), sch=sch)
        self.assertEqual(f["severity"], "warning")
        self.assertIn("by way of another ground", f["description"])
        self.assertEqual(self.web(("U9", "ADUM", "AGND", "GND", "GND_ISO"), sch=sch)["severity"], "warning")
        self.assertIn("joined at one place", self.web(("FB1", "BLM", "AGND", "GND"), sch=sch)["description"])

    def test_odd_data(self):
        self.assertEqual(check_ground_domains({"ground_domains": {"domain_count": 2, "domains": []}}), [])

    def test_isolation_is_a_note_until_something_bridges_it(self):
        sch = {"findings": [{"detector": "detect_isolation_barriers", "rule_id": "IB-DET",
                             "isolation_components": [{"reference": "U3"}]}]}
        self.assertEqual(grounds({"U3": "ADUM1201"}, sch)["severity"], "info")
        f = grounds({"U3": "ADUM1201", "R9": "0"}, sch)
        self.assertEqual(f["severity"], "warning")
        self.assertIn("R9 joins them", f["description"])


if __name__ == "__main__":
    unittest.main()
