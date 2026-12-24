"""Boards where only part of the track carries all the current. Skipped without KiCad."""
import unittest

import test_bench_plant as t
from test_bench_copper import detour, drawn, drawn_path, part
from test_bench_plant import CLI, STRAIGHT, needs_kicad, pad, seg, via


def setUpModule():
    t.FETCH.start()
    if CLI:
        t.start(Stretch)


def tearDownModule():
    t.FETCH.stop()
    t.stop()


# 1 A: the two thin tracks lose 2.4% of 5 V; the arms of the second lie 0.1 mm apart
LOSSY = (pad("J1", 0, 10.1) + seg(0, 10.1, 10.4, 10.1) + pad("J3", 11.3, 10.1, 2, 2.2) + pad("J2", 12, 14)
         + seg(12.2, 10.1, 37, 10.1, 0.25) + seg(37, 10.1, 37, 10.45, 0.25) + seg(37, 10.45, 17, 10.45, 0.25)
         + seg(17, 10.45, 17, 14, 0.25) + seg(17, 14, 12, 14, 0.25))

@needs_kicad
class Stretch(t.Pooled):
    """Boards where only part of the track carries all the current."""

    @classmethod
    def jobs(cls, d):
        def of(body, strength="harmful"):
            return t.outcome, (body, strength), {}

        return {"halfway": of(STRAIGHT + pad("J3", 15, 10, 3, 3)),
                "stub_short": of(pad("J1", 0, 10) + pad("J2", 3.5, 10) + seg(0, 10, 40, 10)),
                "stub": of(pad("J1", 0, 10) + pad("J2", 6, 10) + seg(0, 10, 40, 10), "harmless"),
                "detour": of(STRAIGHT + detour(), "borderline"),
                "detour_under": of(STRAIGHT + detour("B.Cu") + via(8, 10) + via(38, 10), "borderline"),
                "two_pads": of(STRAIGHT + part("R1", (8, 10), (38, 10))),
                "lossy": (t.outcome, (LOSSY, "harmless", 1, 1.0), {}),
                "drawn_beside": of(STRAIGHT + drawn_path((0, 10), (0, 14), (40, 14), (40, 10))),
                "drawn_detour": of(STRAIGHT + drawn_path((8, 10), (8, 14), (38, 14), (38, 10), w=0.5), "borderline"),
                "unnamed": of(STRAIGHT + drawn("line", [(8, 10), (8, 14)], 0.5, net=""))}

    def test_a_dead_end_is_not_the_strip(self):
        """40 mm of track, but the current leaves it after 2.5 mm."""
        self.skipped("too_short", "stub_short")

    def test_only_the_track_up_to_the_load_is_measured(self):
        _, fault = self.done["stub"].result()
        self.assertAlmostEqual(fault.detail["length_low"], 5.0, delta=0.2)
        self.assertAlmostEqual(fault.xy[0], 3.0, delta=0.2)

    def test_a_stretch_with_a_detour_is_not_the_strip(self):
        for name in ("detour", "detour_under"):
            with self.subTest(name):
                _, fault = self.done[name].result()
                self.assertLess(fault.detail["length_high"], 7.5)
                self.assertLess(fault.xy[0], 8)

    def test_a_part_with_pads_on_both_sides_may_join_them_inside(self):
        self.assertIn("parallel", self.skipped("parallel_path", "two_pads"))

    def test_two_arms_close_together_are_not_one_piece_of_copper(self):
        self.skipped("base_drops_too_much", "lossy")

    def test_a_drawn_path_beside_the_track_is_another_way(self):
        self.assertIn("parallel", self.skipped("parallel_path", "drawn_beside"))

    def test_a_drawn_detour_shares_the_current(self):
        _, fault = self.done["drawn_detour"].result()
        self.assertLess(fault.detail["length_high"], 7.5)

    def test_a_drawing_without_a_net_that_touches_the_supply(self):
        """KiCad gives it the net when it loads the board, and writes that when it saves."""
        self.skipped("drawn_copper", "unnamed")

    def test_a_pad_halfway_leaves_only_the_longer_part(self):
        _, fault = self.done["halfway"].result()
        self.assertAlmostEqual(fault.detail["length_low"], 23.0, delta=0.3)
        self.assertGreater(fault.xy[0], 20)


if __name__ == "__main__":
    unittest.main()
