"""Planting on real boards, only the visible ones. Skipped without KiCad or the network."""
import unittest
from pathlib import Path

import test_bench_plant as t
from bench import boards, plant


def real(folder, name, board, strength):
    """One narrow fault on a listed board. Never a hidden one."""
    entry = next(b for b in boards.load(t.ROOT / "bench" / "boards.toml") if b.id == board)
    if entry.hidden:
        raise AssertionError(f"{board} is hidden")
    try:
        boards.fetch(entry)
    except OSError as e:
        raise unittest.SkipTest(f"cannot fetch {board}: {e}")
    return plant.narrow(plant.ready(entry, Path(folder, name), t.CLI), 1, strength)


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
        return {"eez": (real, ("eez-dcp405plus", "harmful"), {}), "pigarage": (real, ("pigarage", "harmless"), {})}

    def test_eez_harmful(self):
        _, fault = self.done["eez"].result()
        self.assertAlmostEqual(fault.detail["length_low"], 29.05, delta=0.5)
        self.assertAlmostEqual(fault.detail["width"], 0.50, delta=0.02)
        self.assertEqual(fault.detail["layer"], "B.Cu")

    def test_pigarage_already_drops_too_much_for_a_harmless_fault(self):
        self.skipped("base_drops_too_much", "pigarage")


if __name__ == "__main__":
    unittest.main()
