"""`drop_vias`: all but one via of a group is removed, which the supply can stand. Skipped without KiCad."""
import json
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from unittest import mock

import boards as made
import test_bench_plant as t
from bench import plant
from test_bench_plant import CLI, OUTLINE, STRAIGHT, base, make_ready, needs_kicad, pad, seg, uid, via
from test_bench_ring import resistor

# from J1 on the front to J2 on the back, through vias halfway
UNDER = (pad("J1", 0, 10) + pad("J2", 40, 10, layers='"B.Cu"') + seg(0, 10, 20, 10, 3)
         + seg(20, 10, 40, 10, 3, "B.Cu"))
FOUR = "".join(via(x, y) for x in (19.4, 20.6) for y in (9.4, 10.6))
IDS = sorted(uid("v", x, y) for x in (19.4, 20.6) for y in (9.4, 10.6))


def setUpModule():
    t.FETCH.start()
    if CLI:
        t.start(Vias)


def tearDownModule():
    t.FETCH.stop()
    t.stop()


def dropped(folder, name, body, strength="harmless", amps=3.0, site=0):
    ready = make_ready(base(folder, body, amps, name=name), Path(folder, "work-" + name))
    return ready, plant.drop_vias(ready, 1, strength, site)


@needs_kicad
class Vias(t.Pooled):
    @classmethod
    def jobs(cls, d):
        def of(body, *args, **kw):
            return dropped, (body, *args), kw

        return {"four": of(UNDER + FOUR), "borderline": of(UNDER + FOUR, "borderline"),
                "harmful": of(UNDER + FOUR, "harmful"), "one": of(UNDER + via(20, 10)), "none": of(STRAIGHT),
                "second": of(UNDER + FOUR, site=1), "much": of(UNDER + FOUR, amps=30.0),
                "bridged": of(UNDER + FOUR + resistor("R1", 10, 10, "Q").replace('(net "Q")', '(net "P")')
                              .replace('(at 1.5 0)', '(at 20 0)')
                              .replace(f'(layers "F.Cu") (net "P") (uuid "{uid("R1", "2")}")',
                                       f'(layers "B.Cu") (net "P") (uuid "{uid("R1", "2")}")'))}

    def test_four_vias_leave_one(self):
        ready, (text, fault) = self.done["four"].result()
        d = fault.detail
        self.assertEqual((fault.board, fault.kind, fault.strength, fault.net, fault.refs),
                         ("four", "drop_vias", "harmless", "P", ("J1", "J2")))
        self.assertEqual(len(d["removed"]), 3)
        self.assertEqual(sum(f'(uuid "{i}")' in text for i in IDS), 1)
        self.assertEqual((d["rail"], d["site"], d["added"], d["kicad_new"]), (1, 0, [], []))
        self.assertAlmostEqual(d["drop_strip"], 3 * 0.00173, delta=0.0005)
        self.assertGreaterEqual(d["drop_total"], d["drop_strip"])
        self.assertLessEqual(d["drop_total"], 0.05)
        self.assertAlmostEqual(fault.xy[0], 20, delta=0.61)
        json.dumps(asdict(fault))

    def test_only_a_harmless_fault_is_offered(self):
        self.skipped("via_too_good", "borderline")
        self.skipped("via_too_good", "harmful")

    def test_one_via_cannot_be_dropped(self):
        self.skipped("no_vias", "one")

    def test_a_supply_without_vias(self):
        self.skipped("no_vias", "none")

    def test_there_is_one_group(self):
        self.skipped("no_vias", "second")

    def test_a_supply_that_already_loses_too_much(self):
        self.skipped("base_drops_too_much", "much")

    def test_a_part_that_may_join_the_two_sides(self):
        self.assertIn("R1", self.skipped("parallel_path", "bridged"))


class ViaChecks(unittest.TestCase):
    """Each check on the board without the vias, with KiCad's answers made up: the test of a check fails without it."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        pcb = Path(d.name, "case.kicad_pcb")
        pcb.write_text(made.board(UNDER + via(20, 10) + OUTLINE), encoding="utf-8")
        self.kept = uid("v", 20, 10)
        entry = base(d.name, UNDER)
        text = pcb.read_text(encoding="utf-8")
        self.ready = plant.Ready(entry, pcb, text, {"F.Cu": 0.035, "B.Cu": 0.035}, set(), set(), "no-kicad")
        self.case = plant._Case(pcb, pcb.read_text(encoding="utf-8"), set(), set())
        self.stripped = replace(self.case, unconnected={("x", 1)})
        self.neck, self.joined, self.way_round, self.whole = 0.6, True, False, 0.005

    def prove(self):
        def ask(cli, job, args, on_error="kicad_failed"):
            return {"joined": self.way_round} if job == "joined" else {"joined": self.joined, "neck": self.neck}

        with mock.patch.object(plant, "_build", lambda *a: self.stripped), mock.patch.object(plant, "_ask", ask), \
                mock.patch.object(plant, "_whole_way", lambda *a: self.whole):
            return plant._prove_vias(self.ready, self.case, self.kept, 1, 0.3, 1.6, 0.6)   # drill, depth, neck before

    def refused(self, code):
        with self.assertRaises(plant.Skip) as e:
            self.prove()
        self.assertEqual(e.exception.code, code, str(e.exception))

    def test_a_good_board_passes(self):
        self.assertEqual(self.prove()["drop_total"], 3.0 * 0.005)

    def test_copper_left_unconnected(self):
        self.case = replace(self.case, unconnected={("y", 1)})
        self.refused("strands_copper")

    def test_a_way_round_the_last_via(self):
        self.way_round = True
        self.refused("parallel_path")

    def test_the_load_is_cut_off(self):
        self.joined = False
        self.refused("cut_off")

    def test_a_new_narrow_place(self):
        self.neck = 0.5
        self.refused("new_neck")

    def test_a_pour_left_without_copper(self):
        text = self.case.text
        end = text.rindex(")")
        self.case = replace(self.case, text=text[:end] + '(zone (net "P") (layer "F.Cu") (uuid "empty"))' + text[end:])
        self.refused("unfilled_pour")

    def test_a_new_error_from_kicad(self):
        self.case = replace(self.case, errors={("clearance", ("a",))})
        self.refused("side_effect")

    def test_the_whole_way_drops_too_much(self):
        self.whole = 0.02
        self.refused("wrong_strength")

    def test_a_result_the_app_cannot_read(self):
        self.case.pcb.write_text("(kicad_pcb", encoding="utf-8")
        self.refused("unreadable")


if __name__ == "__main__":
    unittest.main()
