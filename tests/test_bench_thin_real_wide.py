"""The wide `thin_path` on a real board, and a supply that has none. Skipped without KiCad or the network."""
import unittest

import test_bench_plant as t
from test_bench_thin_real import real


def setUpModule():
    if t.CLI:
        t.start(Real)


def tearDownModule():
    t.stop()


@t.needs_kicad
class Real(t.Pooled):
    """The visible boards."""

    @classmethod
    def jobs(cls, d):
        return {"buck": (real, ("buck-pi5", 1, ("harmless",), "source"), {}),
                "owl": (real, ("owl-driver", 2, ("harmful",), "load"), {})}

    def test_buck_source_takes_the_wide_strip(self):
        fault, = self.done["buck"].result()
        self.assertEqual((fault.strength, fault.detail["site"]), ("harmless", 1))

    def test_owl_supply_with_pads_close_together_has_none(self):
        self.skipped("ring_meets_other_end", "owl")


if __name__ == "__main__":
    unittest.main()
