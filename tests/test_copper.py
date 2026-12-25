"""The copper solver against closed-form resistance."""
import math
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from boards import board, pad, seg, spin, via, zone
from pcbverify import copper
from pcbverify.copper import RHO_20C as RHO, NetModel, SolveError
from pcbverify.kicad import read_board

T = 0.035


def solve(body, scale=1.0, src="A", dst="B", temp=20):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d, "b.kicad_pcb")
        p.write_text(board(body), encoding="utf-8")
        b = read_board(p)
    m = NetModel(b, "P", temp, b.thickness, 0.020, scale)
    return m.solve([q for q in b.pads if q.ref == src], {"L": ([q for q in b.pads if q.ref == dst], 1.0)}), m


class Closed(unittest.TestCase):
    def near(self, got, want, rel):
        self.assertLess(abs(got / want - 1), rel, f"got {got * 1e3:.4f} mohm, expected {want * 1e3:.4f}")

    def test_track_pad_edge_to_pad_edge(self):
        r, _ = solve(pad("A", 0, 0) + pad("B", 30, 0) + seg(0, 0, 30, 0))
        self.near(r.drop["L"], RHO * 29 / T, 1e-6)

    def test_temperature(self):
        r, _ = solve(pad("A", 0, 0) + pad("B", 30, 0) + seg(0, 0, 30, 0), temp=60)
        self.near(r.drop["L"], RHO * 29 / T * 1.1572, 1e-6)

    def test_t_junction_mid_segment(self):
        r, _ = solve(pad("A", 0, 0) + pad("B", 10, 10) + seg(0, 0, 20, 0) + seg(10, 0, 10, 10))
        self.near(r.drop["L"], RHO * (9.5 + 9.5) / T, 1e-6)

    def test_parallel_tracks_share(self):
        body = pad("A", 0, 0, 1, 9) + pad("B", 30, 0, 1, 9)
        r, _ = solve(body + seg(0, -3, 30, -3) + seg(0, 3, 30, 3, 2))
        self.near(r.drop["L"], RHO * 29 / T / 3, 1e-6)

    def test_two_vias_in_parallel(self):
        body = pad("A", 0, 0) + pad("B", 30, 0, layers='"B.Cu"')
        body += seg(0, 0, 15, 0) + seg(15, 0, 30, 0, layer="B.Cu") + via(15, 0)
        one, _ = solve(body)
        barrel = RHO * 1.565 / (math.pi * .020 * (.3 - .020))
        self.near(one.drop["L"], RHO * 29 / T + barrel, 1e-6)

    def test_pour_strip_any_width(self):
        for w in (0.37, 1.0, 3.37):
            pts = [(0, -w / 2), (40, -w / 2), (40, w / 2), (0, w / 2)]
            r, _ = solve(pad("A", 0, 0, 1, 5) + pad("B", 40, 0, 1, 5) + zone(pts))
            self.near(r.drop["L"], RHO * 39 / (w * T), 0.01)

    def test_pour_strip_at_an_angle(self):
        for deg in (17, 45):
            pts = spin([(0, -1), (40, -1), (40, 1), (0, 1)], deg)
            bx, by = spin([(40, 0)], deg)[0]
            r, _ = solve(pad("A", 0, 0, 1, 4, pr=-deg) + pad("B", bx, by, 1, 4, pr=-deg) + zone(pts))
            self.near(r.drop["L"], RHO * 39 / (2 * T), 0.05)

    def test_spreading_between_round_pads_on_a_disc(self):
        # Method of images: insulated disc of radius R, pads of radius a at +-b.
        R, b, a = 20, 5, 1.0
        pts = [(R * math.cos(k * math.pi / 90), R * math.sin(k * math.pi / 90)) for k in range(180)]
        c = R * R / b
        want = RHO / (math.pi * T) * (math.acosh(b / a) + math.log((c + b) / (c - b)))
        r, _ = solve(pad("A", -b, 0, 2 * a, 2 * a, shape="circle") +
                     pad("B", b, 0, 2 * a, 2 * a, shape="circle") + zone(pts))
        self.near(r.drop["L"], want, 0.04)

    def test_track_buried_in_pour_is_not_counted_twice(self):
        pts = [(0, -1), (40, -1), (40, 1), (0, 1)]
        ends = pad("A", 0, 0, 1, 5) + pad("B", 40, 0, 1, 5)
        plain, _ = solve(ends + zone(pts))
        both, _ = solve(ends + zone(pts) + seg(0, 0, 40, 0, 0.5))
        self.near(both.drop["L"], plain.drop["L"], 0.02)

    # Entering a pour adds up to one square per end: the track hands over at a single grid point.
    def test_track_between_two_pours_carries_the_current(self):
        square, drop = RHO / T, {}
        for gap in (20, 40):
            left = [(-5, -5), (5, -5), (5, 5), (-5, 5)]
            right = [(x + gap + 10, y) for x, y in left]
            r, _ = solve(pad("A", 0, 0, 9, 9) + pad("B", gap + 10, 0, 9, 9) + zone(left) + zone(right) +
                         seg(0, 0, gap + 10, 0))
            drop[gap] = r.drop["L"]
            self.assertTrue(gap < r.drop["L"] / square < gap + 2, r.drop["L"] / square)
        self.near(drop[40] - drop[20], 20 * square, 0.01)

    def test_track_that_leaves_and_reenters_one_pour(self):
        # A U-shaped pour: the track across its mouth is a shortcut beside the pour.
        u = [(0, 0), (4, 0), (4, 26), (16, 26), (16, 0), (20, 0), (20, 30), (0, 30)]
        pads = pad("A", 2, 2, 3, 3) + pad("B", 18, 2, 3, 3)
        around = solve(pads + zone(u))[0].drop["L"]
        across = solve(pads + zone(u) + seg(2, 2, 18, 2))[0].drop["L"]
        beside = lambda squares: 1 / (1 / around + T / (RHO * squares))
        self.assertTrue(beside(12) < across < beside(14), across)

    def test_shares_add_up_to_the_drop(self):
        body = pad("A", 0, 0) + pad("B", 30, 0) + seg(0, 0, 12, 0, .5) + seg(12, 0, 30, 0, 2)
        r, m = solve(body)
        el, pours = m.shares("L")
        self.assertAlmostEqual(sum(el.values()) + sum(pours.values()), r.drop["L"], 9)

    def test_break_is_open(self):
        r, _ = solve(pad("A", 0, 0) + pad("B", 30, 0) + seg(0, 0, 14, 0) + seg(16, 0, 30, 0))
        self.assertIn("L", r.broken)

    def curve(self, radius, width, step_deg, joggle=0.0):
        """A quarter circle drawn as short straight pieces, with a straight lead at each end."""
        n = round(90 / step_deg)
        pts = [(radius * math.sin(math.radians(90 * k / n)), radius * (1 - math.cos(math.radians(90 * k / n))))
               for k in range(n + 1)]
        path = [(-20, 0)] + pts + [(radius, radius + 20)]
        body = pad("A", -20, 0) + pad("B", radius, radius + 20)
        body += "".join(seg(*a, *b, width) for a, b in zip(path, path[1:]))
        want = RHO * (sum(math.dist(a, b) for a, b in zip(path, path[1:])) - 1) / (width * T)
        return solve(body)[0].drop["L"], want

    def test_wide_curve_of_short_pieces_keeps_its_length(self):
        # Pieces shorter than half the width overlap their neighbours; that is not a short circuit.
        for radius, width, step in ((3, 1, 6), (5, 4, 5), (10, 8, 3), (20, 0.5, 6)):
            with self.subTest(radius=radius, width=width):
                got, want = self.curve(radius, width, step)
                self.near(got, want, 1e-6)

    def test_track_end_that_only_overlaps_still_connects(self):
        body = pad("A", 0, 0) + pad("B", 20, 5) + seg(0, 0, 20, 0, 1) + seg(20, 0.4, 20, 5, 1)
        r, _ = solve(body)
        self.assertNotIn("L", r.broken)
        self.near(r.drop["L"], RHO * (19.5 + 4.1) / T, 0.03)

    def test_copper_that_only_touches_with_its_width_still_connects(self):
        """Its centre line stays outside, as KiCad allows. Copper just short of touching is open."""
        both = '"F.Cu" "B.Cu"'
        square = [(10, -5), (20, -5), (20, 5), (10, 5)]
        for name, body in {
            "a track beside a pad": lambda gap: pad("A", 0, 0) + pad("B", 20, 1.5 + gap) + seg(0, 0, 20, 0, 2),
            "a track that ends before a pad": lambda gap: pad("A", 0, 0) + pad("B", 20, 0) + seg(0, 0, 18.5 - gap, 0, 2),
            "a via beside a pad": lambda gap: pad("A", 0, 0) + pad("B", 20, 0.8 + gap, layers='"B.Cu"') + seg(0, 0, 20, 0) + via(20, 0),
            "a via beside a pour": lambda gap: pad("A", 0, 0) + pad("B", 15, 0, layers='"B.Cu"') + zone(square, "B.Cu") + seg(0, 0, 9.7 - gap, 0) + via(9.7 - gap, 0),
            "a track that ends before a pour": lambda gap: pad("A", 0, 0) + pad("B", 15, 0) + zone(square) + seg(0, 0, 9 - gap, 0, 2),
        }.items():
            with self.subTest(name):
                r, _ = solve(body(-0.3))
                self.assertGreater(r.drop["L"], 0)
                self.assertIn("L", solve(body(0.05))[0].broken)

    def test_a_pad_that_touches_a_connected_track_is_no_shortcut(self):
        """The pad at the end is reached already, so touching the side of a bent track adds nothing."""
        bent = pad("A", 0, 0) + seg(0, 0, 10, 0) + seg(10, 0, 10, 1.6) + seg(10, 1.6, 0, 1.6)
        self.near(solve(bent + pad("B", 0, 1.6, h=1.4))[0].drop["L"], solve(bent + pad("B", 0, 1.6, h=1.0))[0].drop["L"], 0.03)

    def test_via_on_a_wide_track_of_short_pieces(self):
        pts = [(k * 0.5, 0) for k in range(61)]
        body = pad("A", 0, 0) + pad("B", 30, 0) + "".join(seg(*a, *b, 4) for a, b in zip(pts, pts[1:]))
        plain = solve(body)[0].drop["L"]
        self.near(plain, RHO * 29 / (4 * T), 1e-6)
        self.assertGreater(solve(body + via(15.2, 0))[0].drop["L"], plain * 0.97)

    def test_gap_in_pour_is_open(self):
        z = zone([(0, -1), (19.8, -1), (19.8, 1), (0, 1)]) + zone([(20.2, -1), (40, -1), (40, 1), (20.2, 1)])
        r, _ = solve(pad("A", 0, 0, 1, 3) + pad("B", 40, 0, 1, 3) + z)
        self.assertIn("L", r.broken)

    def test_unfilled_zone_is_refused(self):
        with self.assertRaises(SolveError) as e:
            solve(pad("A", 0, 0) + pad("B", 30, 0) + seg(0, 0, 30, 0) +
                  zone([(0, -1), (40, -1), (40, 1)], filled=False))
        self.assertEqual(e.exception.status, "out_of_domain")



class Direct(unittest.TestCase):
    """The direct solver and the shortcuts may only save time."""
    BODY = (pad("A", 1, 1) + pad("B", 39, 19, layers='"B.Cu"') + pad("C", 60, 0) + zone([(0, 0), (22, 0), (22, 9), (19, 9), (19, 20), (0, 20)]) +
            zone([(17, 0), (40, 0), (40, 20), (17, 20)], layer="B.Cu") + via(20, 4) + via(18, 15, 0.8, 0.4) + seg(5, 19.5, 30, 24, 0.3) + seg(30, 24, 39, 19, 0.3, "B.Cu"))

    @unittest.skipUnless(copper.splu, "SciPy is not there")
    def test_same_answer_as_step_by_step(self):
        fast, m = solve(self.BODY)
        volts, ohms = m.losses("L")
        self.assertTrue(m._ready["direct"])
        with mock.patch.object(copper, "splu", None):
            slow, k = solve(self.BODY)
            volts2, ohms2 = k.losses("L")
        self.assertGreater(fast.nodes, 1000)
        self.assertEqual(fast.nodes, slow.nodes)
        self.assertAlmostEqual(fast.drop["L"] / slow.drop["L"], 1, 8)
        self.assertAlmostEqual(ohms / ohms2, 1, 8)
        self.assertLess(abs(volts - volts2).max(), 1e-8 * fast.drop["L"])

    @unittest.skipUnless(copper.splu, "SciPy is not there")
    def test_both_find_the_same_break(self):
        for off in (copper.splu, None):
            with mock.patch.object(copper, "splu", off):
                self.assertIn("not connected", solve(self.BODY, dst="C")[0].broken["L"])

    def test_a_failed_direct_solve_falls_back(self):
        want = solve(self.BODY)[0].drop["L"]
        with mock.patch.object(copper, "_factors", lambda *a: lambda b, tol: None):
            self.assertAlmostEqual(solve(self.BODY)[0].drop["L"] / want, 1, 8)

    def test_the_nearest_edge_is_never_left_out(self):
        rnd = random.Random(1)
        for _ in range(300):
            pts = [(rnd.uniform(0, 9), rnd.uniform(0, 9)) for _ in range(rnd.randint(3, 12))]
            at, r = (rnd.uniform(-3, 12), rnd.uniform(-3, 12)), rnd.uniform(0, 3)
            far = {(a, b): copper._project(at, a, b)[1] for a, b in zip(pts, pts[1:] + pts[:1])}
            close = copper._near(pts, at, r, {})
            if min(far.values()) <= r:
                self.assertIn(min(far, key=far.get), close)


if __name__ == "__main__":
    unittest.main()
