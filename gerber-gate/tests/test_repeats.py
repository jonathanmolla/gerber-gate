"""Small remarks that repeat become one finding, and no place is lost."""
import unittest

import circuit  # noqa: F401
from diff_engine import diff_pcb
from repeats import join_repeats


def base(rule, severity="warning", **more):
    return {"detector": "d", "rule_id": rule, "category": "dfm", "severity": severity, "confidence": "heuristic", "evidence_source": "topology",
            "summary": "s", "description": "d", "components": [], "nets": [], "pins": [], "recommendation": "Move via at least 0.5mm away.", **more}


def via(part, pad, x, state="untented", severity="warning"):
    return base("VP-001", severity, component=part, pad=pad, via_x=x, via_y=1.0, tented=False, components=[part], nets=["GND"], summary=f"Via in pad: {part}:{pad} ({state})")


def edge(x, d):
    return base("BV-001", via_x=x, via_y=2.0, edge_clearance_mm=d)


def thin(net, w):
    return base("CC-002", net=net, min_track_width_mm=w, max_track_width_mm=0.2, nets=[net])


class Join(unittest.TestCase):
    def go(self, *f):
        f = list(f)
        join_repeats(f)
        return f

    def test_vias_in_pads(self):
        f, = self.go(via("U1", "49", 1), via("U1", "49", 2), via("C3", "1", 3))
        self.assertEqual((f["count"], f["components"], f["severity"], len(f["places"])), (3, ["U1", "C3"], "warning", 3))
        self.assertTrue(f["summary"].startswith("3 vias inside solder pads of 2 parts (untented): U1, C3"), f["summary"])

    def test_states_and_severities_stay_apart(self):
        out = self.go(via("U1", "1", 1), via("U1", "1", 2), via("U2", "1", 1, "tented", "info"), via("U2", "1", 2, "tented", "info"))
        self.assertEqual(sorted((f["severity"], f["count"]) for f in out), [("info", 2), ("warning", 2)])
        self.assertEqual(len({f["detection_id"] for f in out}), 2)

    def test_edge_names_the_nearest(self):
        f, = self.go(edge(5, 0.46), edge(6, 0.12), edge(7, 0.3))
        self.assertIn("nearest 0.12mm at (6, 2.0)", f["summary"])

    def test_thin_tracks_name_all_nets(self):
        f, = self.go(*(thin(f"N{i}", 0.15) for i in range(60)), thin("SCK", 0.09))
        self.assertIn("61 signal nets have narrow tracks, down to 0.09mm: SCK, N0", f["summary"])
        self.assertEqual((len(f["nets"]), len(f["places"])), (61, 61))

    def test_one_alone_and_other_rules_are_untouched(self):
        a, b, c = via("U1", "1", 1), base("PM-001"), base("PM-001")
        self.assertEqual(self.go(a, b, c), [a, b, c])

    def test_suppressed_and_odd_ones_are_left(self):
        s = {**edge(1, 0.1), "suppressed": True}
        odd = base("BV-001")
        self.assertEqual(self.go(s, odd, edge(2, 0.2)), [s, odd, edge(2, 0.2)])

    def compare(self, a, b):
        return diff_pcb({"findings": self.go(*a)}, {"findings": self.go(*b)}, 5).get("findings") or {}

    def test_a_new_place_shows_between_two_versions(self):
        old = [via("U1", "1", 1), via("U1", "1", 2), via("U2", "1", 3), thin("A", 0.1), thin("B", 0.1), edge(1, 0.1), edge(2, 0.1)]
        self.assertEqual(self.compare(old, old), {})
        d = self.compare(old, old + [via("C10", "1", 9), via("U1", "1", 4), thin("C", 0.1), edge(3, 0.2)])
        self.assertEqual(sorted(f["summary"] for f in d["new"]), ["Narrow signal track: C, 0.1mm", "Via 0.2mm from the board edge at (3, 2.0)",
                                                                  "Via in pad: C10:1 (untented)", "Via in pad: U1:1 (untented)"])
        self.assertEqual(d["resolved"], [])
        one = self.compare(old[:1], old[:2])
        self.assertEqual((len(one["new"]), len(one["resolved"])), (1, 0))

    def test_a_changed_place_shows(self):
        for a, b in ((via("U1", "1", 1), via("U1", "1", 1, "exposed")), (edge(1, 0.3), edge(1, 0.01)), (thin("A", 0.15), thin("A", 0.08))):
            for n in (1, 2):
                d = self.compare([a] * n, [b] * n)
                self.assertEqual((len(d["new"]), len(d["resolved"])), (n, n))

    def test_a_missing_figure_is_left_alone(self):
        odd = [{**edge(1, 0.1), "edge_clearance_mm": None}, {**thin("A", 0.1), "min_track_width_mm": None}, {**via("U1", "1", 1), "component": None}]
        self.assertEqual(self.go(*odd, *odd), odd + odd)

    def test_twice_is_the_same_as_once(self):
        once = self.go(edge(5, 0.4), edge(6, 0.3))
        self.assertEqual(self.go(*once), once)


if __name__ == "__main__":
    unittest.main()
