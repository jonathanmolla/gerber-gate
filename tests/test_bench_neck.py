"""`neck_ground`: the same ring around the load's ground pads, on the way back. Skipped without KiCad."""
import json
import unittest
from dataclasses import asdict
from pathlib import Path

import test_bench_plant as t
from bench import plant
from test_bench_plant import CLI, base, make_ready, needs_kicad, pad, pour, seg, uid

# the supply's track along the top, its return through a ground pour below
SUPPLY = pad("J1", 0, 4) + pad("J2", 20, 4) + seg(0, 4, 20, 4)


def gnd(ref, x, y, num="2"):
    return pad(ref, x, y, net="GND", num=num)


def both(ref, x, y_supply=4, y_ground=13):
    """One connector with a pad on the supply and one on ground."""
    return (f'(footprint "t:t" (layer "F.Cu") (uuid "{uid(ref)}") (at {x} 0) (property "Reference" "{ref}") (property "Value" "v")'
            f' (pad "1" smd rect (at 0 {y_supply}) (size 1 1) (layers "F.Cu") (net "P") (uuid "{uid(ref, "1")}"))'
            f' (pad "2" smd rect (at 0 {y_ground}) (size 1 1) (layers "F.Cu") (net "GND") (uuid "{uid(ref, "2")}")))\n')


PLANE = pour(-4, 7, 26, 19.5).replace('(net "P")', '(net "GND")')
RETURN = both("J1", 0) + both("J2", 20) + seg(0, 4, 20, 4) + PLANE
STRENGTHS = ("harmful", "borderline", "harmless")


def setUpModule():
    t.FETCH.start()
    if CLI:
        t.start(Neck)


def tearDownModule():
    t.FETCH.stop()
    t.stop()


def neck(folder, name, body, strength="harmful", amps=5.0):
    ready = make_ready(base(folder, body, amps, name=name), Path(folder, "work-" + name))
    return ready, plant.neck_ground(ready, 1, strength)


@needs_kicad
class Neck(t.Pooled):
    """Two connectors in one ground pour."""

    @classmethod
    def jobs(cls, d):
        cls.ready = make_ready(base(d, RETURN, 5.0, name="plane"), d / "work")

        def one(_, name, strength):
            return plant.neck_ground(cls.ready, 1, strength)

        def of(body, *args, **kw):
            return neck, (body, *args), kw

        return {**{s: (one, (s,), {}) for s in STRENGTHS}, "no_ground": of(SUPPLY + PLANE),
                "chip": of(RETURN + gnd("U1", 21.5, 13)), "tie": of(RETURN + gnd("J2", 20, 16, "3").replace('(net "GND")', '(net "PGND")')),
                "capacitor": of(RETURN + gnd("C1", 22, 13, "1"), "borderline")}

    def test_all_three_strengths(self):
        widths = [self.done[s].result()[1].detail["width"] for s in STRENGTHS]
        self.assertLess(widths[0], widths[1])
        self.assertLess(widths[1], widths[2])

    def test_what_the_fault_says(self):
        _, fault = self.done["harmful"].result()
        self.assertEqual((fault.board, fault.kind, fault.strength, fault.net, fault.refs),
                         ("plane", "neck_ground", "harmful", "GND", ("J2",)))
        self.assertIn("returns", fault.detail["assumes"])
        self.assertAlmostEqual(fault.detail["neck_after"], fault.detail["width"], delta=0.03)
        self.assertLess(abs(fault.xy[0] - 20) + abs(fault.xy[1] - 13), 8, fault.xy)
        json.dumps(asdict(fault))

    def test_a_harmless_drop_counts_both_ways(self):
        _, fault = self.done["harmless"].result()
        supply = 5 * 1.724e-05 * 19 / (2 * 0.035)     # the track from pad to pad
        self.assertGreater(fault.detail["drop_total"], supply)

    def test_a_load_without_a_ground_pad(self):
        self.skipped("no_ground_pad", "no_ground")

    def test_a_chip_beside_the_connector(self):
        """Current could return through it, inside the ring."""
        self.skipped("ring_meets_other_end", "chip")

    def test_a_load_on_two_grounds(self):
        self.skipped("parallel_path", "tie")

    def test_a_capacitor_may_be_inside(self):
        _, (_, fault) = self.done["capacitor"].result()
        self.assertEqual(fault.kind, "neck_ground")


if __name__ == "__main__":
    unittest.main()
