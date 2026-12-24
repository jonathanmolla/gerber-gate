"""The ring of `thin_path` on its own: what is cut, what refuses it, and where strips may go. Skipped without KiCad."""
import math
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

import boards as made
import test_bench_plant as t
from bench import plant
from pcbverify.kicad import read_board
from test_bench_copper import drawn
from test_bench_plant import CLI, base, make_ready, needs_kicad, pad, pour, seg, uid
from test_bench_thin import ENDS, POURED


def setUpModule():
    t.FETCH.start()


def tearDownModule():
    t.FETCH.stop()


def filled(layer="F.Cu", net="P"):
    """A pour that is already filled, so that copper.py can be asked without KiCad's refill."""
    return made.zone([(-4, 0.5), (26, 0.5), (26, 19.5), (-4, 19.5)], layer, net)


def resistor(ref, x, y, to="Q"):
    """A resistor from the net P to the net `to`."""
    pads = "".join(f' (pad "{n}" smd rect (at {dx} 0) (size 1 1) (layers "F.Cu") (net "{net}") (uuid "{uid(ref, n)}"))'
                   for n, dx, net in (("1", 0, "P"), ("2", 1.5, to)))
    return (f'(footprint "t:t" (layer "F.Cu") (uuid "{uid(ref)}") (at {x} {y}) (property "Reference" "{ref}")'
            f' (property "Value" "v"){pads})\n')


@needs_kicad
class Ring(unittest.TestCase):
    """What copper.py answers about one ring around J2 (3 mm wide, 0.3 mm from the pad) and the strips across it."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)

    def ask(self, body, job="ring", **more):
        entry = base(self.dir, body, name=f"r{len(list(self.dir.iterdir()))}")
        rail = entry.rails[0]
        more = {"inner": rail["load"], "other": rail["source"], "band": 3, "r": 0.3, **more}
        return plant._ask(CLI, job, plant._question(rail, entry.pcb, **more))

    def refused(self, code, body, **more):
        with self.assertRaises(plant.Skip) as e:
            self.ask(body, **more)
        self.assertEqual(e.exception.code, code, str(e.exception))
        return str(e.exception)

    def test_pours_are_cut_and_crossing_tracks_removed(self):
        got = self.ask(ENDS + filled() + seg(12, 10, 20, 10))
        self.assertEqual(got["remove"], [uid("s", 12, 10, 20, 10, "F.Cu")])
        (pieces,) = got["zones"].values()
        self.assertEqual(sorted(map(len, pieces)), [1, 2])     # the inside, and the rest with a hole

    def test_a_track_that_leads_nowhere_stays(self):
        got = self.ask(ENDS + filled() + seg(22, 10, 23, 10, 0.5))
        self.assertEqual(got["remove"], [])

    def test_drawn_copper_across_the_ring(self):
        self.refused("parallel_path", ENDS + filled() + drawn("line", [(12, 10), (20, 10)], 0.5))

    def test_two_parts_that_lead_round_through_another_net(self):
        self.assertIn("Q", self.refused("parallel_path", ENDS + filled() + resistor("R1", 8, 6) + resistor("R2", 20, 9)))
        self.ask(ENDS + filled() + resistor("R1", 8, 6))
        self.ask(ENDS + filled() + resistor("R1", 8, 6, "GND") + resistor("R2", 20, 9, "GND"))

    def test_the_other_end_within_reach(self):
        self.refused("ring_meets_other_end", pad("J1", 0, 10) + pad("J2", 3, 10) + filled())

    def test_no_pour_at_the_ring(self):
        self.refused("no_pour", ENDS + seg(0, 10, 20, 10))

    def test_strips_keep_clear_of_other_copper_and_the_edge(self):
        body = pad("J1", 0, 2) + pad("J2", 20, 2) + pad("J3", 23, 2, 1, 3, net="Q") + filled()
        taken = self.ask(body)["taken"]
        tries = [("F.Cu", 3, 0.3), ("F.Cu", 10, 0.3)]
        strips = self.ask(body, "route", taken=taken, tries=tries, clear=plant.CLEAR, edge=plant.EDGE)["strips"]
        self.assertTrue(strips)
        for strip in strips:
            for a, b in zip(strip["points"], strip["points"][1:]):
                for k in range(51):
                    x, y = (a[i] + (b[i] - a[i]) * k / 50 for i in (0, 1))
                    self.assertGreaterEqual(y - 0.15, plant.EDGE - 0.002, (x, y))
                    aside = max(22.5 - x, x - 23.5, 0), max(0.5 - y, y - 3.5, 0)     # from the pad of the net Q
                    self.assertGreaterEqual(math.hypot(*aside) - 0.15, plant.CLEAR - 0.002, (x, y))

    def test_strips_end_well_inside_the_copper(self):
        """Not on the edge of the pad, where one program sees a joint and another does not."""
        body = ENDS + made.zone([(-4, 0.5), (16.3, 0.5), (16.3, 19.5), (-4, 19.5)], "F.Cu", "P")      # none around J2
        for length in (3, 10):
            strips = self.ask(body, "route", taken=[uid("J2", "1")], tries=[("F.Cu", length, 0.3)], clear=plant.CLEAR, edge=plant.EDGE)["strips"]
            for strip in strips:
                x, y = min((strip["points"][0], strip["points"][-1]), key=lambda p: math.dist(p, (20, 10)))
                self.assertLessEqual(max(abs(x - 20), abs(y - 10)), 0.5 - 0.05, (length, x, y))

    def test_a_part_of_a_pour_that_gets_no_copper_is_dropped(self):
        """A pour that runs on past J2, where a pad of another net leaves no room for copper."""
        body = ENDS + pad("J3", 32, 10, 18, 5, net="Q") + pour(-4, 8.5, 40, 11.5)
        ready = make_ready(base(self.dir, body, 5.0, name="past"), self.dir / "work")
        rail = ready.base.rails[0]
        case, _ = plant._ring(ready, rail, rail["load"], rail["source"], 3, 0.3, False, "x")
        self.assertEqual(plant._unfilled(case.text), set())
        self.assertEqual(read_board(case.pcb).unfilled, [])
        self.assertEqual(case.text.count("(zone"), 2)        # inside the ring, and between J1 and the ring

    def test_a_cut_that_upsets_kicad(self):
        """No strip could take the error away, so none is tried."""
        real = plant._build

        def build(ready, text, folder):
            case = real(ready, text, folder)
            return replace(case, errors=case.errors | {("starved_thermal", ("a",))})

        ready = make_ready(base(self.dir, POURED, 5.0, name="upset"), self.dir / "work")
        rail = ready.base.rails[0]
        with mock.patch.object(plant, "_build", build), self.assertRaises(plant.Skip) as e:
            plant._ring(ready, rail, rail["load"], rail["source"], 3, 0.3, False, "x")
        self.assertEqual(e.exception.code, "side_effect")

    def test_a_ring_that_leaves_a_pad_without_copper(self):
        """J3 is fed by a narrow pour that runs past J2, so the ring cuts it off."""
        body = ENDS + pad("J3", 36, 10) + pour(-4, 8.5, 40, 11.5)
        ready = make_ready(base(self.dir, body, 5.0, name="stranded"), self.dir / "work")
        rail = ready.base.rails[0]
        with self.assertRaises(plant.Skip) as e:
            plant._ring(ready, rail, rail["load"], rail["source"], 3, 0.3, False, "x")
        self.assertEqual(e.exception.code, "ring_strands_pads")


if __name__ == "__main__":
    unittest.main()
