"""Gap 22: manufacturer limits come only from what the person imports, never from our own figures."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "skills", "kicad", "scripts"))
from pcb.dfm import analyze_dfm  # noqa: E402
from project_config import load_config_from_path  # noqa: E402
import fab_release_gate as gate  # noqa: E402

SEG = {"layer": "F.Cu", "net": 1, "net_name": "A", "x1": 0.0, "y1": 0.0, "x2": 5.0, "y2": 0.0, "width": 0.09}
TRACKS = {"segments": [SEG], "arcs": []}
VIAS = {"vias": [{"drill": 0.15, "size": 0.3, "x": 9.0, "y": 9.0}]}


def dfm(limits=None, intent=None):
    return analyze_dfm([], TRACKS, VIAS, {}, None, design_intent=intent, fab_limits=limits)


class FabLimits(unittest.TestCase):
    def test_nothing_imported_gives_one_note_with_the_sizes(self):
        r = dfm()
        self.assertEqual([v["severity"] for v in r["violations"]], ["info"])
        for size in ("0.09", "0.15", "0.075"):
            self.assertIn(size, r["violations"][0]["summary"])
        self.assertEqual((r["dfm_tier"], r["violation_count"]), ("not_judged", 0))

    def test_what_was_not_measured_is_said(self):
        all_four = {"min_track_width": 0.09, "min_track_spacing": 0.09, "min_drill": 0.15, "min_annular_ring": 0.075}
        self.assertIn("track spacing", " ".join(v["summary"].lower() for v in dfm(all_four)["violations"]))
        self.assertEqual(analyze_dfm([], {}, {}, {}, None, fab_limits=all_four)["dfm_tier"], "not_judged")

    def test_pad_rings_count(self):
        pad = {"number": "1", "type": "thru_hole", "shape": "circle", "width": 1.05, "height": 1.05, "drill": 1.0, "abs_x": 1, "abs_y": 1}
        r = analyze_dfm([{"reference": "J1", "pads": [pad]}], TRACKS, VIAS, {}, None, fab_limits={"min_annular_ring": 0.07})
        self.assertIn("0.025 mm (pad J1)", " ".join(v["summary"] for v in r["violations"] if v["severity"] == "warning"))

    def test_imported_limits_are_used_and_named(self):
        r = dfm({"manufacturer": "Acme", "source": "acme page", "min_track_width": 0.1, "min_drill": 0.15})
        warn = [v for v in r["violations"] if v["severity"] == "warning"]
        self.assertEqual([v["parameter"] for v in warn], ["track_width"])
        self.assertIn("Acme", warn[0]["summary"])
        self.assertIn("acme page", warn[0]["description"])
        note = [v for v in r["violations"] if v["severity"] == "info"]
        self.assertIn("ring", note[0]["summary"])         # the import says nothing about rings
        self.assertNotIn("drill", note[0]["summary"])
        self.assertEqual(r["dfm_tier"], "beyond_limits")

    def test_ipc_class_nobody_named_is_a_note(self):
        assumed = dfm()["ipc_class_compliance"]["violations"]
        named = dfm(intent={"ipc_class": 2})["ipc_class_compliance"]["violations"]
        self.assertEqual(([v["severity"] for v in assumed], [v["severity"] for v in named]), (["info"], ["warning"]))

    def test_config_drops_what_is_not_a_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, ".gerber-gate.json")
            with open(p, "w", encoding="utf-8") as f:
                f.write('{"fab_limits": {"manufacturer": "A", "min_drill": 0.3, "min_track_width": "5mil", '
                        '"min_annular_ring": -1, "layers": 4}}')
            self.assertEqual(load_config_from_path(p)["fab_limits"], {"manufacturer": "A", "min_drill": 0.3})

    def test_release_check_does_not_pass_what_was_not_judged(self):
        self.assertEqual(gate.check_dfm({"dfm_summary": {"dfm_tier": "not_judged", "metrics": {"a": 1}}})[0]["status"], "skip")


if __name__ == "__main__":
    unittest.main()
