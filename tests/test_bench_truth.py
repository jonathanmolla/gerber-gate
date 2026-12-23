"""The formulas that decide how harmful a planted fault is, against values worked by hand."""
import math
import re
import unittest
from pathlib import Path

from bench import truth
from bench.truth import junction, strength, track_ohms, track_rise, via_ohms, width_for_rise

RULES = Path(__file__).parent.parent.joinpath("references", "rules.md").read_text(encoding="utf-8")
BAD = ("3", None, True, False, math.nan, math.inf, -math.inf, 1j, 10 ** 400)


class Values(unittest.TestCase):
    def near(self, got, want, tol):
        self.assertAlmostEqual(got, want, delta=tol)

    def test_tracks(self):
        self.near(track_ohms(100, 1, 0.035), 0.049257, 1e-6)
        self.near(track_ohms(25, 0.5, 0.07), 0.0123143, 1e-6)
        self.assertEqual(track_ohms(0, 1, 0.035), 0)
        self.near(track_rise(2, 0.1, 0.035, True), 295.97, 0.01)
        self.near(track_rise(1, 0.1, 0.035, True), 61.25, 0.01)
        self.near(track_rise(3, 1, 0.035, True), 16.739, 0.01)
        self.near(track_rise(3, 0.5, 0.07, True), 16.739, 0.01)
        self.near(track_rise(1, 0.5, 0.035, False), 20.871, 0.01)
        self.near(track_rise(3, 0.28, 0.035, True), 136.35, 0.05)

    def test_short_tracks_run_cooler(self):
        for length, want in ((10, 39.65), (20, 90.54), (40, 128.19), (10000, 136.35)):
            self.near(track_rise(3, 0.28, 0.035, True, length), want, 0.05)
        self.assertEqual(track_rise(0, 1, 0.035, True, 10), 0)
        self.assertEqual(track_rise(1e-300, 1, 0.035, True, 10), 0)

    def test_width_via_and_junction(self):
        self.near(width_for_rise(2, track_rise(2, 0.3, 0.035, True), 0.035, True), 0.300, 1e-9)
        self.near(width_for_rise(3, 136.5, 0.035, True), 0.27981, 1e-4)
        self.near(width_for_rise(1, 20, 0.035, False), 0.51310, 1e-4)
        self.assertGreater(width_for_rise(35, 1, 0.035, True), truth.MAX_WIDTH)
        self.near(via_ohms(0.3, 1.6, 0.02), 0.00156790, 1e-7)
        self.near(junction(0.85, 90), 101.5, 1e-9)
        self.near(junction(1, 10, -40), -30, 1e-9)
        self.assertEqual(junction(0, 90), truth.AIR)

    def test_table_edges_are_accepted(self):
        track_rise(35, 10.16, 0.015, False)
        track_rise(35, 10.16, 0.105, True)
        width_for_rise(35, 500, 0.105, True)


class Refused(unittest.TestCase):
    CALLS = [(track_ohms, dict(length=1, width=1, thick=0.035)),
             (track_rise, dict(amps=1, width=1, thick=0.035, outer=True, length=10)),
             (width_for_rise, dict(amps=1, rise=20, thick=0.035, outer=True)),
             (via_ohms, dict(drill=0.3, depth=1.6, plating=0.02)),
             (junction, dict(watts=1, theta_ja=90, ambient=25))]

    def refused(self, f, name, value, **args):
        with self.subTest(f=f.__name__, name=name, value=str(value)[:20]):
            with self.assertRaisesRegex(ValueError, rf"\b{name}\b"):
                f(**{**args, name: value})

    def test_not_a_finite_number(self):
        for f, args in self.CALLS:
            for name in args:
                for bad in BAD:
                    if not (name == "length" and bad is None and f is track_rise) and name != "outer":
                        self.refused(f, name, bad, **args)

    def test_outer_is_true_or_false(self):
        for f, args in self.CALLS[1:3]:
            for bad in (1, 0, None, "True"):
                self.refused(f, "outer", bad, **args)

    def test_outside_the_table(self):
        outside = {track_ohms: dict(length=[-1], width=[0, -1], thick=[0, -1]),
                   track_rise: dict(amps=[-1, 35.01], width=[0, 10.17], thick=[0.0149, 0.1051], length=[0, -1]),
                   width_for_rise: dict(amps=[0, -1, 35.01], rise=[0, -1], thick=[0.0149, 0.1051]),
                   via_ohms: dict(drill=[0, -1], depth=[0, -1], plating=[0, -0.1, 0.15, 0.2]),
                   junction: dict(watts=[-1], theta_ja=[0, -1])}
        for f, args in self.CALLS:
            for name, values in outside[f].items():
                for bad in values:
                    self.refused(f, name, bad, **args)

    def test_message(self):
        with self.assertRaisesRegex(ValueError, r"^width must be above 0 and at most 10\.16 mm, got 0$"):
            track_rise(1, 0, 0.035, True)

    def test_a_result_too_large_for_a_number(self):
        for call in (lambda: track_rise(1, 1e-300, 0.035, True), lambda: track_ohms(1, 1e-200, 1e-200),
                     lambda: track_ohms(1e308, 1e-300, 1), lambda: junction(1e308, 1e308)):
            self.assertRaises(ValueError, call)


class Strength(unittest.TestCase):
    def test_each_measure_and_its_limits(self):
        v = dict(volts_min=3.0, volts_nominal=3.3)
        for want, args in (
                ("harmless", dict(rise=0)), ("harmless", dict(rise=6)), ("borderline", dict(rise=10)),
                ("borderline", dict(rise=61)), ("borderline", dict(rise=105)), ("harmful", dict(rise=105.1)),
                ("harmful", dict(rise=296)),
                ("harmful", dict(volts_left=2.9, **v)), ("borderline", dict(volts_left=3.0, **v)),
                ("harmless", dict(volts_left=3.3, **v)), ("harmful", dict(volts_left=-1, **v)),
                ("harmful", dict(tj=126, tj_max=125)), ("borderline", dict(tj=125, tj_max=125)),
                ("harmless", dict(tj=100, tj_max=125)), ("borderline", dict(tj=101.5, tj_max=125))):
            with self.subTest(**args):
                self.assertEqual(strength(**args), want)

    def test_the_worst_measure_wins(self):
        v = dict(volts_min=3.0, volts_nominal=3.3)
        self.assertEqual(strength(rise=5, volts_left=3.2, **v), "borderline")
        self.assertEqual(strength(rise=5, volts_left=3.29, **v), "harmless")
        self.assertEqual(strength(rise=5, tj=130, tj_max=125), "harmful")
        self.assertEqual(strength(rise=61, tj=30, tj_max=125), "borderline")
        self.assertEqual(strength(rise=296, volts_left=3.29, **v), "harmful")

    def test_no_published_minimum_voltage(self):
        v = dict(volts_nominal=3.3)
        for want, args in (
                ("harmless", dict(volts_left=3.3)), ("harmless", dict(volts_left=3.29)),
                ("borderline", dict(volts_left=3.2)), ("borderline", dict(volts_left=-1)),
                ("borderline", dict(volts_left=3.0, rise=0)), ("borderline", dict(volts_left=3.29, rise=61)),
                ("harmful", dict(volts_left=3.29, rise=296)), ("harmful", dict(volts_left=0, tj=130, tj_max=125))):
            with self.subTest(**args):
                self.assertEqual(strength(**v, **args), want)
                self.assertEqual(strength(volts_min=None, **v, **args), want)

    def test_a_minimum_equal_to_the_supply(self):
        v = dict(volts_min=3.3, volts_nominal=3.3)
        self.assertEqual(strength(volts_left=3.3, **v), "harmless")
        self.assertEqual(strength(volts_left=3.299, **v), "harmful")

    def test_a_drop_of_exactly_one_percent_is_harmless(self):
        for nominal in (1.0, 1.2, 1.8, 2.5, 3.0, 3.3, 5.0, 9.0, 12.0, 15.0, 24.0, 48.0):
            edge = nominal - 0.01 * nominal
            for left in (edge, math.nextafter(edge, 0), math.nextafter(edge, nominal), nominal * 0.99):
                with self.subTest(nominal=nominal, left=left):
                    self.assertEqual(strength(volts_left=left, volts_nominal=nominal), "harmless")
            with self.subTest(nominal=nominal):
                self.assertEqual(strength(volts_left=nominal * 0.98999, volts_nominal=nominal), "borderline")

    def test_a_junction_exactly_25_below_its_maximum_is_harmless(self):
        for most in (85.0, 105.0, 125.0, 150.0, 175.0):
            for tj in (most - 25, math.nextafter(most - 25, 0), math.nextafter(most - 25, most)):
                with self.subTest(tj=tj, most=most):
                    self.assertEqual(strength(tj=tj, tj_max=most), "harmless")
            with self.subTest(most=most):
                self.assertEqual(strength(tj=most - 24.999, tj_max=most), "borderline")

    def test_refused(self):
        with self.assertRaises(ValueError):
            strength()
        full = dict(rise=5, volts_left=3.2, volts_min=3.0, volts_nominal=3.3, tj=100, tj_max=125)
        for name in full:
            for bad in BAD:
                if bad is not None:
                    with self.subTest(name=name, value=str(bad)[:20]), self.assertRaisesRegex(ValueError, name):
                        strength(**{**full, name: bad})
        for name in ("volts_left", "volts_nominal", "tj", "tj_max"):
            with self.subTest(missing=name), self.assertRaisesRegex(ValueError, name):
                strength(**{**full, name: None})
        for name, args in (("volts_left", dict(volts_min=3.0)), ("volts_nominal", dict(volts_left=3.0)),
                           ("volts_left", dict(volts_nominal=3.3)), ("volts_left", dict(volts_left=3.4, volts_nominal=3.3)),
                           ("volts_nominal", dict(volts_left=0, volts_nominal=0)),
                           ("rise", dict(rise=-1)),
                           ("volts_nominal", dict(volts_left=0, volts_min=1, volts_nominal=0)),
                           ("volts_min", dict(volts_left=1, volts_min=0, volts_nominal=3.3)),
                           ("volts_min", dict(volts_left=1, volts_min=3.4, volts_nominal=3.3)),
                           ("volts_left", dict(volts_left=3.4, volts_min=3.0, volts_nominal=3.3))):
            with self.subTest(**args), self.assertRaisesRegex(ValueError, name):
                strength(**args)


class File(unittest.TestCase):
    def test_the_answer_key_does_not_lean_on_the_app(self):
        self.assertNotIn("pcbverify", Path(truth.__file__).read_text(encoding="utf-8"))

    def test_constants_match_rules_md(self):
        said = dict(re.findall(r"^\| bench `truth\.(\w+)` \| `([^`]+)` \|", RULES, re.M))
        self.assertEqual(len(said), 11)
        self.assertEqual(said, {name: repr(getattr(truth, name)) for name in said})
        have = {n for n, v in vars(truth).items() if n.isupper() and isinstance(v, float)}
        self.assertEqual(have - {"MM2_PER_MIL2"}, set(said))


if __name__ == "__main__":
    unittest.main()
