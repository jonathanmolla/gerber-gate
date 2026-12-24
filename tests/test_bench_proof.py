"""The proof of section 7 on boards where the strip is already there. Skipped without KiCad."""
import unittest
from pathlib import Path

import test_bench_plant as t
from bench import plant
from pcbverify import kicad_cli
from test_bench_copper import LONG
from test_bench_plant import CLI, ENDS, TALL, base, make_ready, needs_kicad, pad, pour, seg, uid


def setUpModule():
    t.FETCH.start()
    if CLI:
        t.start(Proved)


def tearDownModule():
    t.FETCH.stop()
    t.stop()


def proof(folder, name, body, ids, width=0.28, strength="harmful", neck=2.0):
    """The checks of section 7 on a board where the strip `ids` is already there."""
    ready = make_ready(base(folder, body, name=name), Path(folder, "work-" + name))
    pcb = kicad_cli.copy_project(ready.pcb, Path(folder, "case-" + name))    # unchanged, so already refilled
    case = plant._Case(pcb, ready.text, ready.errors, ready.unconnected)
    return plant._prove(ready, case, ids, 1, strength, width, neck)


RING = [(0, 10, 15, 10), (15, 10, 20, 6), (20, 6, 25, 10), (15, 10, 20, 14), (20, 14, 25, 10), (25, 10, 40, 10)]
FIRST = [uid("s", 0, 10, 30, 10, "F.Cu")]


@needs_kicad
class Proved(t.Pooled):
    """The checks on their own, so a strip that was added can be proved the same way."""

    @classmethod
    def jobs(cls, d):
        def of(body, ids, **kw):
            return proof, (body, ids), kw

        return {"way_round": of(TALL + seg(0, 10, 40, 10, 0.28) + pour(-0.5, 12, 40.5, 16), LONG),
                "ring": of(ENDS + "".join(seg(*l, w=0.28) for l in RING), [uid("s", *l, "F.Cu") for l in RING]),
                "pieces": of(ENDS + pad("J3", 15, 10, 3, 3) + seg(0, 10, 40, 10, 0.28), LONG),
                "new_neck": of(ENDS + seg(0, 10, 30, 10, 0.5) + seg(30, 10, 40, 10, 0.28), FIRST, width=0.5,
                               strength="borderline"),
                "not_narrowest": of(ENDS + seg(0, 10, 40, 10, 0.6), LONG, width=0.5),
                "label": of(ENDS + seg(0, 10, 40, 10, 2.0), LONG, width=2.0)}

    def test_a_strip_with_a_way_round(self):
        self.skipped("parallel_path", "way_round")

    def test_a_strip_bent_into_a_ring(self):
        self.skipped("not_one_strip", "ring")

    def test_an_added_strip_in_two_pieces(self):
        self.skipped("not_one_strip", "pieces")

    def test_a_cut_that_leaves_another_narrow_place(self):
        self.skipped("new_neck", "new_neck")

    def test_a_harmful_strip_that_is_not_the_narrowest(self):
        self.skipped("not_narrowest", "not_narrowest")

    def test_a_label_that_does_not_hold(self):
        self.skipped("wrong_strength", "label")


if __name__ == "__main__":
    unittest.main()
