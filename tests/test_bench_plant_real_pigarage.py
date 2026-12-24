"""A real board with no case to plant, only a visible one. Skipped without KiCad or the network."""
import unittest

import test_bench_plant as t
from test_bench_plant_real import real


def setUpModule():
    if t.CLI:
        t.start(Real)


def tearDownModule():
    t.stop()


@t.needs_kicad
class Real(t.Pooled):
    @classmethod
    def jobs(cls, d):
        return {"pigarage": (real, ("pigarage", "harmless"), {})}

    def test_pigarage_already_drops_too_much_for_a_harmless_fault(self):
        self.skipped("base_drops_too_much", "pigarage")


if __name__ == "__main__":
    unittest.main()
