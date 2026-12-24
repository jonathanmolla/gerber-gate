"""`thin_path`: a ring without the net's copper around one end, crossed by one strip. Skipped without KiCad."""
import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

import test_bench_plant as t
from bench import plant
from pcbverify.sexpr import parse, splice
from test_bench_plant import CLI, base, make_ready, needs_kicad, pad, pour, seg, uid, via

ENDS = pad("J1", 0, 10) + pad("J2", 20, 10)
POUR = pour(-4, 0.5, 26, 19.5)
POURED = ENDS + POUR
TWO_LAYERS = (pad("J1", 0, 10, layers='"*.Cu"', drill=0.3) + pad("J2", 20, 10, layers='"*.Cu"', drill=0.3) + POUR
              + pour(-4, 0.5, 26, 19.5, "B.Cu") + "".join(via(x, y) for x in (-2, 6, 10, 14, 24) for y in (3, 17)))
# a resistor on the net that would lead across the ring around J2
RESISTOR = POURED + (f'(footprint "t:t" (layer "F.Cu") (uuid "{uid("R1")}") (at 14 10) (property "Reference" "R1")'
                     f' (property "Value" "v") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net "P") (uuid "{uid("R1", 1)}"))'
                     f' (pad "2" smd rect (at 3 0) (size 1 1) (layers "F.Cu") (net "P") (uuid "{uid("R1", 2)}")))\n')
STRENGTHS = ("harmful", "borderline", "harmless")


def setUpModule():
    t.FETCH.start()
    if CLI:
        t.start(Thin)


def tearDownModule():
    t.FETCH.stop()
    t.stop()


def thin(folder, name, body, strength="harmful", amps=5.0, end="load"):
    ready = make_ready(base(folder, body, amps, name=name), Path(folder, "work-" + name))
    return ready, plant.thin_path(ready, 1, strength, end)


def without(ready, text, ids):
    """The board with those tracks deleted, as KiCad refills it."""
    root = parse(text)
    edits = [(n.start, n.end, "") for n in root.all("segment") if n.value("uuid") in ids]
    folder = Path(tempfile.mkdtemp(prefix="without-", dir=ready.pcb.parent.parent))
    return plant._build(ready, splice(text, edits), folder)


@needs_kicad
class Thin(t.Pooled):
    """Two pads in a 30 x 20 mm pour."""

    @classmethod
    def jobs(cls, d):
        cls.ready = make_ready(base(d, POURED, 5.0, name="poured"), d / "work")

        def one(_, name, strength):
            return plant.thin_path(cls.ready, 1, strength)

        def of(body, *args, **kw):
            return thin, (body, *args), kw

        return {**{s: (one, (s,), {}) for s in STRENGTHS}, "layers": of(TWO_LAYERS), "resistor": of(RESISTOR),
                "source": of(POURED, end="source"), "tracks": of(ENDS + seg(0, 10, 20, 10)),
                "close": of(pad("J1", 0, 10) + pad("J2", 2, 10) + POUR),
                # the same board under the same name, elsewhere: ids are made from the name
                "again": (lambda folder, _: thin(folder / "twice", "poured", POURED), (), {})}

    def test_all_three_strengths(self):
        widths = [self.done[s].result()[1].detail["width"] for s in STRENGTHS]
        self.assertLess(widths[0], widths[1])
        self.assertLess(widths[1], widths[2])

    def test_what_the_fault_says(self):
        text, fault = self.done["harmful"].result()
        d = fault.detail
        self.assertEqual((fault.board, fault.kind, fault.strength, fault.net, fault.refs),
                         ("poured", "thin_path", "harmful", "P", ("J1", "J2")))
        self.assertEqual((d["rail"], d["site"], d["layer"], d["removed"], d["kicad_new"]), (1, 0, "F.Cu", [], []))
        self.assertTrue(d["added"])
        self.assertTrue(all(f'(uuid "{i}")' in text for i in d["added"]))
        self.assertGreater(d["rise_short"], 105)
        self.assertLess(abs(fault.xy[0] - 20) + abs(fault.xy[1] - 10), 8, fault.xy)      # in the ring around the load
        json.dumps(asdict(fault))

    def test_the_strip_is_the_only_way(self):
        for s in ("harmful", "borderline"):
            with self.subTest(s):
                text, fault = self.done[s].result()
                self.assertAlmostEqual(fault.detail["neck_after"], fault.detail["width"], delta=0.03)
                left = without(self.ready, text, fault.detail["added"])
                self.assertEqual(len(left.unconnected), len(self.ready.unconnected) + 1)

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

    def test_two_runs_agree(self):
        text, fault = self.done["harmful"].result()
        _, (again, fault_again) = self.done["again"].result()
        self.assertEqual(again, text)
        self.assertEqual(asdict(fault_again), asdict(fault))


if __name__ == "__main__":
    unittest.main()
