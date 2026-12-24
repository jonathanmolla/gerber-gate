"""`thin_path` on real boards, only the visible ones. Skipped without KiCad or the network."""
import unittest
from pathlib import Path

import test_bench_plant as t
from bench import boards, plant


def real(folder, name, board, rail, strengths, end):
    """Thin paths on a listed board, made from one ready copy. Never a hidden one."""
    entry = next(b for b in boards.load(t.ROOT / "bench" / "boards.toml") if b.id == board)
    if entry.hidden:
        raise AssertionError(f"{board} is hidden")
    try:
        boards.fetch(entry)
    except OSError as e:
        raise unittest.SkipTest(f"cannot fetch {board}: {e}")
    ready = plant.ready(entry, Path(folder, name), t.CLI)
    return [plant.thin_path(ready, rail, s, end)[1] for s in strengths]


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
        return {"buck": (real, ("buck-pi5", 1, ("harmful", "borderline"), "source"), {})}

    def test_buck_source_takes_the_narrow_strengths(self):
        self.assertEqual([(f.kind, f.strength, f.detail["site"]) for f in self.done["buck"].result()],
                         [("thin_path", "harmful", 1), ("thin_path", "borderline", 1)])


if __name__ == "__main__":
    unittest.main()
