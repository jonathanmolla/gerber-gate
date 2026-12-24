"""Seeded faults: every one must stop the board from passing."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from boards import board, pad, seg, zone
from pcbverify.checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, load_setup, verify_physics
from pcbverify.cli import main
from pcbverify.kicad import read_board
from pcbverify.kicad_cli import _checks
from pcbverify.report import overall
from pcbverify.sexpr import parse
from pcbverify.trial import widen

EDGE = "".join(f'(gr_line (start {a} {b}) (end {c} {d}) (layer "Edge.Cuts"))\n' for a, b, c, d in
               ((-5, -10, 45, -10), (45, -10, 45, 10), (45, 10, -5, 10), (-5, 10, -5, -10)))
GND = [(-4, 2), (44, 2), (44, 9), (-4, 9)]


def good(width=4, extra=""):
    return board(EDGE + pad("L1", 0, 0, 2, 4, "3V3") + pad("J2", 32, 0, 2, 4, "3V3") +
                 pad("L1", 0, 5, 2, 2, "GND", num="2") + pad("J2", 32, 5, 2, 2, "GND", num="2") +
                 seg(0, 0, 32, 0, width, net="3V3", uuid="main") + zone(GND, net="GND") + extra)


SETUP = """[board]
ambient_c = 50
max_board_c = 105
max_copper_rise_c = 30
[[rail]]
net = "3V3"
source = "L1.1"
ground = "L1.2"
[[rail.load]]
at = "J2.1"
ground = "J2.2"
amps = 3
max_drop_mv = 30
[[part]]
ref = "L1"
watts = 0.2
theta_jb = 20
max_tj_c = 125
"""


def run(text, setup=SETUP):
    with tempfile.TemporaryDirectory() as d:
        p, s = Path(d, "b.kicad_pcb"), Path(d, "s.toml")
        p.write_text(text, encoding="utf-8", newline="")
        s.write_text(setup, encoding="utf-8")
        b = read_board(p)
        return verify_physics(b, load_setup(s, b))[0]


def find(checks, name):
    return next(c for c in checks if name in c.name)


class Faults(unittest.TestCase):
    def test_good_board_passes(self):
        c = run(good())
        self.assertEqual(overall(c), PASS, [(x.name, x.verdict, x.value, x.note) for x in c])

    def test_narrow_track_fails_and_names_the_track(self):
        c = find(run(good(1)), "drop")
        self.assertEqual(c.verdict, FAIL)
        self.assertIn("1 mm track", c.where)
        self.assertEqual(c.target["changes"][0][0], ["main"])

    def test_suggested_width_really_passes(self):
        text = good(1)
        c = find(run(text), "drop")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "b.kicad_pcb")
            p.write_text(text, encoding="utf-8")
            b = read_board(p)
        self.assertEqual(find(run(widen(b.text, b.tracks, c.target["changes"])), "drop").verdict, PASS)

    def test_overheated_track(self):
        c = run(good(0.5), SETUP.replace("max_drop_mv = 30", "max_drop_mv = 900"))
        self.assertEqual(find(c, "track heating").verdict, FAIL)

    def test_broken_track(self):
        text = good().replace("(start 0 0) (end 32 0)", "(start 0 0) (end 25 0)")
        self.assertEqual(find(run(text), "drop").verdict, FAIL)

    def test_only_the_cut_load_is_blamed(self):
        text = good(extra=pad("J3", 10, -6, 2, 2, "3V3") + seg(10, 0, 10, -3, 1, net="3V3", uuid="stub"))
        s = SETUP.replace("[[part]]", '[[rail.load]]\nat = "J3.1"\namps = 0.1\nmax_drop_mv = 30\n[[part]]')
        c = run(text, s)
        self.assertEqual(find(c, "J3.1").verdict, FAIL)
        self.assertEqual(find(c, "J2.1").verdict, INCONCLUSIVE)

    def test_many_rule_errors_are_grouped(self):
        v = [{"type": "clearance", "severity": "error", "items": []}] * 50
        self.assertEqual(len(_checks("DRC", "rules", {"violations": v})), 4)

    def test_split_ground(self):
        text = good().replace(zone(GND, net="GND"), zone([(-4, 2), (15, 2), (15, 9), (-4, 9)], net="GND") +
                              zone([(16, 2), (44, 2), (44, 9), (16, 9)], net="GND"))
        self.assertEqual(find(run(text), "drop").verdict, FAIL)

    def test_hot_part(self):
        c = run(good(), SETUP.replace("watts = 0.2", "watts = 6"))
        self.assertEqual(find(c, "junction").verdict, FAIL)
        self.assertEqual(find(c, "Hottest").verdict, FAIL)

    def test_unfilled_zone_cannot_pass(self):
        text = good().replace(zone(GND, net="GND"), zone(GND, net="GND", filled=False))
        self.assertEqual(overall(run(text)), INCONCLUSIVE)

    def test_missing_stackup_cannot_pass(self):
        text = good().replace("(stackup", "(ignored")
        self.assertEqual(overall(run(text)), INCONCLUSIVE)
        self.assertEqual(overall(run(text, SETUP.replace("[board]", "[board]\ncopper_um = 35"))), PASS)

    def test_result_within_its_error_is_not_a_pass(self):
        c = find(run(good()), "drop")
        s = SETUP.replace("max_drop_mv = 30", f"max_drop_mv = {c.value * 1.01:.4f}")
        self.assertEqual(find(run(good(), s), "drop").verdict, INCONCLUSIVE)

    def test_no_setup_is_not_a_pass(self):
        c = run(good(), "")
        self.assertTrue(all(x.verdict == NOT_CHECKED for x in c))
        self.assertEqual(overall(c), INCONCLUSIVE)

    def test_bad_setup_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p, s = Path(d, "b.kicad_pcb"), Path(d, "b.pcbverify.toml")
            p.write_text(good(), encoding="utf-8")
            for a, b in (("max_drop_mv", "max_dorp_mv"), ('"J2.1"', '"J2.9"'), ("amps = 3", "amps = nan"),
                         ("amps = 3", "amps = -3"), ('at = "J2.1"', 'at = "J2.2"')):
                s.write_text(SETUP.replace(a, b), encoding="utf-8")
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(main(["check", str(p), "--no-rules"]), 3, b)

    def test_design_is_never_modified(self):
        with tempfile.TemporaryDirectory() as d:
            p, s = Path(d, "b.kicad_pcb"), Path(d, "b.pcbverify.toml")
            p.write_text(good(1), encoding="utf-8")
            s.write_text(SETUP, encoding="utf-8")
            before = p.read_bytes(), sorted(x.name for x in Path(d).iterdir())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["check", str(p), "--no-rules"]), 1)
            self.assertEqual(before, (p.read_bytes(), sorted(x.name for x in Path(d).iterdir())))

    def test_excluded_drc_error_is_reported(self):
        v = {"type": "clearance", "severity": "error", "excluded": True, "items": []}
        self.assertEqual(overall(_checks("DRC", "rules", {"violations": [v]})), INCONCLUSIVE)

    def test_damaged_file_is_refused(self):
        for bad in ("(kicad_pcb (version 1)", "(a) (b)", "hello"):
            with self.assertRaises(ValueError):
                parse(bad)


class Grids(unittest.TestCase):
    def corner(self, width):
        """A track that ends 0.12 mm inside the corner of a pour."""
        body = pad("L1", 2, 2, net="3V3") + pad("J2", 30, 20, net="3V3") + seg(8.88, 8.88, 30, 20, width, net="3V3") + zone([(0, 0), (9, 0), (9, 9), (0, 9)], net="3V3")
        return find(run(board(body), SETUP.split("[[part]]")[0].replace('ground = "L1.2"\n', "").replace('ground = "J2.2"\n', "")), "drop at")

    def test_a_load_that_only_the_fine_grid_reaches_is_undecided(self):
        """Used to stop with KeyError: 'J2.1'."""
        c = self.corner(.1)
        self.assertEqual((c.verdict, c.value), (INCONCLUSIVE, None))
        self.assertIn("finer of two grids", c.note)

    def test_a_wider_track_that_laps_onto_the_corner_is_measured(self):
        self.assertGreater(self.corner(.5).value, 0)


if __name__ == "__main__":
    unittest.main()
