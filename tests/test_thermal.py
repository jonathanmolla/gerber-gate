"""The heat model against closed forms."""
import math
import unittest
from types import SimpleNamespace as NS

from pcbverify.thermal import K_CU, K_FR4, Plate, ipc_area, ipc_rise


def plate(w, h, cell, copper=True):
    rect = [(0, 0), (w, 0), (w, h), (0, h), (0, 0)]
    fills = [NS(layer="F.Cu", pts=[(-1, -1), (w + 1, -1), (w + 1, h + 1), (-1, h + 1)])] if copper else []
    return Plate(NS(outline=list(zip(rect, rect[1:])), copper=["F.Cu"], fills=fills, tracks=[],
                    z={"F.Cu": 1.6}), {"F.Cu": 0.035}, cell)


class Heat(unittest.TestCase):
    def test_ipc_known_point(self):
        # 1 mm x 35 um is 54.25 sq mil: I = 0.048 * 10^0.44 * 54.25^0.725 = 2.392 A for 10 K.
        self.assertAlmostEqual(ipc_rise(2.392, 0.035, True), 10, delta=0.02)
        self.assertGreater(ipc_rise(2, 0.035, False), ipc_rise(2, 0.035, True))

    def test_ipc_area_inverts_rise(self):
        self.assertAlmostEqual(ipc_area(3, ipc_rise(3, 0.05, True), True), 0.05, 9)

    def test_even_heating_loses_all_power_to_air(self):
        p = plate(50, 40, 1)
        t = p.solve([([(i, j) for i in range(50) for j in range(40)], 2.0)], 10)
        self.assertAlmostEqual(t.max(), 2.0 / (2 * 10 * 50 * 40e-6), 4)

    def test_long_strip_is_a_cooling_fin(self):
        p = plate(200, 4, 1)
        t = p.solve([([(0, j) for j in range(4)], 0.5)], 10)
        s = K_CU * 0.035 + K_FR4 * 1.6                      # W/K per square
        m = math.sqrt(2 * 10e-6 / s)
        want = 0.5 / (4 * s * m) * math.cosh(m * 199.5) / math.sinh(m * 200)
        self.assertAlmostEqual(t[0].max() / want, 1, delta=0.02)

    def test_copper_spreads_heat(self):
        hot = [plate(50, 50, 1, c).solve([([(25, 25)], 1.0)], 10).max() for c in (True, False)]
        self.assertLess(hot[0], hot[1] / 3)

    def test_round_outline(self):
        c = [(20 + 20 * math.cos(a), 20 + 20 * math.sin(a)) for a in [k * math.pi / 60 for k in range(121)]]
        p = plate(40, 40, 0.5)
        q = Plate(NS(outline=list(zip(c, c[1:])), copper=[], fills=[], tracks=[], z={"F.Cu": 1.6}), {}, 0.5)
        self.assertAlmostEqual(q.area / (math.pi * 400), 1, delta=0.01)
        self.assertAlmostEqual(p.area, 1600, 6)


if __name__ == "__main__":
    unittest.main()
