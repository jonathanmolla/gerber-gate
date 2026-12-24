"""`thin_path` at either end, on both layers, and where it has no case. Skipped without KiCad."""
import unittest

import test_bench_plant as t
from bench import plant
from test_bench_plant import CLI, needs_kicad, pad, pour, seg, uid, via
from test_bench_thin import ENDS, POUR, POURED, thin, without

TWO_LAYERS = (pad("J1", 0, 10, layers='"*.Cu"', drill=0.3) + pad("J2", 20, 10, layers='"*.Cu"', drill=0.3) + POUR
              + pour(-4, 0.5, 26, 19.5, "B.Cu") + "".join(via(x, y) for x in (-2, 6, 10, 14, 24) for y in (3, 17)))
# a resistor on the net that would lead across the ring around J2
RESISTOR = POURED + (f'(footprint "t:t" (layer "F.Cu") (uuid "{uid("R1")}") (at 14 10) (property "Reference" "R1")'
                     f' (property "Value" "v") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net "P") (uuid "{uid("R1", 1)}"))'
                     f' (pad "2" smd rect (at 3 0) (size 1 1) (layers "F.Cu") (net "P") (uuid "{uid("R1", 2)}")))\n')


def setUpModule():
    t.FETCH.start()
    if CLI:
        t.start(Ends)


def tearDownModule():
    t.FETCH.stop()
    t.stop()


@needs_kicad
class Ends(t.Pooled):
    """Two pads in a 30 x 20 mm pour, and boards like it."""

    @classmethod
    def jobs(cls, d):
        def of(body, *args, **kw):
            return thin, (body, *args), kw

        return {"layers": of(TWO_LAYERS), "resistor": of(RESISTOR), "source": of(POURED, end="source"),
                "tracks": of(ENDS + seg(0, 10, 20, 10)), "close": of(pad("J1", 0, 10) + pad("J2", 2, 10) + POUR)}

    def test_a_pour_on_each_layer_is_cut_on_each(self):
        ready, (text, fault) = self.done["layers"].result()
        self.assertEqual(len(without(ready, text, fault.detail["added"]).unconnected), len(ready.unconnected) + 1)

    def test_a_part_cannot_bridge_the_ring(self):
        ready, (text, fault) = self.done["resistor"].result()
        rail = ready.base.rails[0]
        got = plant._ask(CLI, "ring", plant._question(rail, ready.pcb, inner=rail["load"], other=rail["source"], band=3, r=0.3))
        self.assertEqual({uid("R1", 1), uid("R1", 2)} - set(got["taken"]), set())

    def test_the_ring_around_the_source(self):
        _, (_, fault) = self.done["source"].result()
        self.assertEqual(fault.detail["site"], 1)
        self.assertLess(fault.xy[0], 10)

    def test_a_net_without_a_pour_has_none(self):
        self.skipped("no_pour", "tracks")

    def test_ends_too_close_for_any_ring(self):
        self.assertIn("rings tried", self.skipped("ring_meets_other_end", "close"))


if __name__ == "__main__":
    unittest.main()
