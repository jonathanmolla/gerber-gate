"""What counts as one way for the current, what copper.py measures, and the proof on boards where the strip is there.

Tests that start KiCad are skipped without it.
"""
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import boards as made
import test_bench_plant as t
from bench import plant, truth
from pcbverify import kicad_cli
from test_bench_plant import (CLI, ENDS, OUTLINE, ROOT, STRAIGHT, TALL, base, make_ready, needs_kicad, pad, pour, seg, uid, via)


def setUpModule():
    t.FETCH.start()
    if CLI:
        t.start(Stretch, Proved)


def tearDownModule():
    t.FETCH.stop()
    t.stop()


def proof(folder, name, body, ids, width=0.28, strength="harmful", neck=2.0):
    """The checks of section 7 on a board where the strip `ids` is already there."""
    ready = make_ready(base(folder, body, name=name), Path(folder, "work-" + name))
    pcb = kicad_cli.copy_project(ready.pcb, Path(folder, "case-" + name))    # unchanged, so already refilled
    case = plant._Case(pcb, ready.text, ready.errors, ready.unconnected)
    return plant._prove(ready, case, ids, 1, strength, width, neck)


def part(ref, *pads, w=2.0, h=3.0):
    """One footprint with a pad of the net P at each place."""
    inside = "".join(f' (pad "{n}" smd rect (at {x} 0) (size {w} {h}) (layers "F.Cu") (net "P") (uuid "{uid(ref, n)}"))'
                     for n, (x, _) in enumerate(pads, 1))
    return (f'(footprint "t:t" (layer "F.Cu") (uuid "{uid(ref)}") (at 0 {pads[0][1]}) (property "Reference" "{ref}")'
            f' (property "Value" "v"){inside})\n')


def arc(start, mid, end, w=2.0):
    return (f'(arc (start {start[0]} {start[1]}) (mid {mid[0]} {mid[1]}) (end {end[0]} {end[1]}) (width {w})'
            f' (layer "F.Cu") (net "P") (uuid "{uid("a", start, end)}"))\n')


def detour(layer="F.Cu", y=14, w=2.0, foot=10):
    """A second way beside the straight track, from x = 8 to x = 38."""
    return (seg(8, foot, 8, y, w, layer) + seg(8, y, 38, y, w, layer) + seg(38, y, 38, foot, w, layer))


def drawn(kind, points, w=2.0, style="solid", fill="no", layer="F.Cu", net="P"):
    """A shape drawn on copper, with the net P or with none."""
    if kind in ("poly", "curve"):
        at = f'(pts {" ".join(f"(xy {x} {y})" for x, y in points)})'
    else:
        names = {"arc": ("start", "mid", "end"), "circle": ("center", "end")}.get(kind, ("start", "end"))
        at = " ".join(f"({n} {x} {y})" for n, (x, y) in zip(names, points))
    fill = f" (fill {fill})" if kind in ("rect", "circle", "poly") else ""
    return (f'(gr_{kind} {at} (stroke (width {w}) (type {style})){fill} (layer "{layer}")' + (f' (net "{net}")' if net else "")
            + f' (uuid "{uid("g", kind, points, layer)}"))\n')


def drawn_path(*points, w=2.0):
    return "".join(drawn("line", pair, w) for pair in zip(points, points[1:]))


def folded(y, gap, turn=0):
    """One 0.25 mm track out and back beside itself, with `gap` between the two, turned by `turn` degrees."""
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    at = lambda x, v: (round(x * c - v * s, 4), round(y + x * s + v * c, 4))
    far = 0.25 + gap
    a, b, e, f = at(0, 0), at(30, 0), at(30, far), at(0, far)
    body = (pad("J1", *a, 0.1, 0.1) + pad("J2", *f, 0.1, 0.1)
            + seg(*a, *b, 0.25) + seg(*b, *e, 0.25) + seg(*e, *f, 0.25))
    return body, 60 + far - 0.1      # the track from pad to pad, along its middle


# 1 A: the two thin tracks lose 2.4% of 5 V; the arms of the second lie 0.1 mm apart
LOSSY = (pad("J1", 0, 10.1) + seg(0, 10.1, 10.4, 10.1) + pad("J3", 11.3, 10.1, 2, 2.2) + pad("J2", 12, 14)
         + seg(12.2, 10.1, 37, 10.1, 0.25) + seg(37, 10.1, 37, 10.45, 0.25) + seg(37, 10.45, 17, 10.45, 0.25)
         + seg(17, 10.45, 17, 14, 0.25) + seg(17, 14, 12, 14, 0.25))

RING = [(0, 10, 15, 10), (15, 10, 20, 6), (20, 6, 25, 10), (15, 10, 20, 14), (20, 14, 25, 10), (25, 10, 40, 10)]
LONG = [uid("s", 0, 10, 40, 10, "F.Cu")]
FIRST = [uid("s", 0, 10, 30, 10, "F.Cu")]


@needs_kicad
class Stretch(t.Pooled):
    """Boards where only part of the track carries all the current."""

    @classmethod
    def jobs(cls, d):
        def of(body, strength="harmful"):
            return t.outcome, (body, strength), {}

        return {"halfway": of(STRAIGHT + pad("J3", 15, 10, 3, 3)),
                "stub_short": of(pad("J1", 0, 10) + pad("J2", 3.5, 10) + seg(0, 10, 40, 10)),
                "stub": of(pad("J1", 0, 10) + pad("J2", 6, 10) + seg(0, 10, 40, 10), "harmless"),
                "detour": of(STRAIGHT + detour(), "borderline"),
                "detour_under": of(STRAIGHT + detour("B.Cu") + via(8, 10) + via(38, 10), "borderline"),
                "two_pads": of(STRAIGHT + part("R1", (8, 10), (38, 10))),
                "lossy": (t.outcome, (LOSSY, "harmless", 1, 1.0), {}),
                "drawn_beside": of(STRAIGHT + drawn_path((0, 10), (0, 14), (40, 14), (40, 10))),
                "drawn_detour": of(STRAIGHT + drawn_path((8, 10), (8, 14), (38, 14), (38, 10), w=0.5), "borderline"),
                "unnamed": of(STRAIGHT + drawn("line", [(8, 10), (8, 14)], 0.5, net=""))}

    def test_a_dead_end_is_not_the_strip(self):
        """40 mm of track, but the current leaves it after 2.5 mm."""
        self.skipped("too_short", "stub_short")

    def test_only_the_track_up_to_the_load_is_measured(self):
        _, fault = self.done["stub"].result()
        self.assertAlmostEqual(fault.detail["length_low"], 5.0, delta=0.2)
        self.assertAlmostEqual(fault.xy[0], 3.0, delta=0.2)

    def test_a_stretch_with_a_detour_is_not_the_strip(self):
        for name in ("detour", "detour_under"):
            with self.subTest(name):
                _, fault = self.done[name].result()
                self.assertLess(fault.detail["length_high"], 7.5)
                self.assertLess(fault.xy[0], 8)

    def test_a_part_with_pads_on_both_sides_may_join_them_inside(self):
        self.assertIn("parallel", self.skipped("parallel_path", "two_pads"))

    def test_two_arms_close_together_are_not_one_piece_of_copper(self):
        self.skipped("base_drops_too_much", "lossy")

    def test_a_drawn_path_beside_the_track_is_another_way(self):
        self.assertIn("parallel", self.skipped("parallel_path", "drawn_beside"))

    def test_a_drawn_detour_shares_the_current(self):
        _, fault = self.done["drawn_detour"].result()
        self.assertLess(fault.detail["length_high"], 7.5)

    def test_a_drawing_without_a_net_that_touches_the_supply(self):
        """KiCad gives it the net when it loads the board, and writes that when it saves."""
        self.skipped("drawn_copper", "unnamed")

    def test_a_pad_halfway_leaves_only_the_longer_part(self):
        _, fault = self.done["halfway"].result()
        self.assertAlmostEqual(fault.detail["length_low"], 23.0, delta=0.3)
        self.assertGreater(fault.xy[0], 20)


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


def off(p, a, b):
    """Distance from p to the line from a to b."""
    ab, ap = (b[0] - a[0], b[1] - a[1]), (p[0] - a[0], p[1] - a[1])
    n = ab[0] ** 2 + ab[1] ** 2
    t = max(0, min(1, (ap[0] * ab[0] + ap[1] * ab[1]) / n)) if n else 0
    return math.hypot(ap[0] - t * ab[0], ap[1] - t * ab[1])


def copper_py(folder, jobs):
    """Many questions for copper.py in one process, which loads pcbnew once."""
    question, answer = Path(folder, "jobs.json"), Path(folder, "answers.json")
    question.write_text(json.dumps(jobs), encoding="utf-8")
    code = ("import sys, json, os; sys.path.insert(0, 'bench'); import copper\n"
            "out = [copper.run(j) for j in json.load(open(sys.argv[1], encoding='utf-8'))]\n"
            "open(sys.argv[2], 'w', encoding='utf-8').write(json.dumps(out)); os._exit(0)\n")
    subprocess.run([sys.executable, "-B", "-c", code, str(question), str(answer)], cwd=ROOT, check=True, timeout=90,
                   stdin=subprocess.DEVNULL, capture_output=True, env={**os.environ, "OPENBLAS_NUM_THREADS": "2"})
    return json.loads(answer.read_text(encoding="utf-8"))


@needs_kicad
class Measuring(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)

    def measure(self, body, job="measure", **more):
        entry = base(self.dir, body, name=f"m{len(list(self.dir.iterdir()))}")
        rail = entry.rails[0]
        return plant._ask(CLI, job, {"pcb": entry.pcb, "net": "P", "source": rail["source"], "load": rail["load"], **more})

    def test_neck_is_the_width_of_the_narrowest_way(self):
        for w in (1.0, 2.0):
            with self.subTest(w):
                neck = self.measure(ENDS + seg(0, 10, 40, 10, w))["neck"]
                self.assertLessEqual(round(abs(neck - w), 6), 0.01, neck)

    def test_a_narrow_detour_that_touches_partway_across(self):
        """It covers only the edge of the 2 mm track, so the free copper stays in one piece."""
        body = STRAIGHT + detour(y=14, w=0.3, foot=10.9)
        free = self.measure(body, ids=LONG)["free"]
        self.assertAlmostEqual(free["length"], 7.35, delta=0.2)
        self.assertLess(free["mid"][0], 8)

    def test_nothing_passes_all_the_current(self):
        """A detour from one end to the other."""
        body = ENDS + seg(0, 10, 40, 10) + seg(0, 10, 0, 14) + seg(0, 14, 40, 14) + seg(40, 14, 40, 10)
        self.assertEqual(self.measure(body, ids=LONG)["free"]["length"], 0)

    def test_the_line_follows_arcs(self):
        for radius in (10, 0.4):
            with self.subTest(radius):
                a, m, b = (10, 10), (10 + radius, 10 - radius), (10 + 2 * radius, 10)
                body = (pad("J1", 0, 10) + pad("J2", 40, 10) + seg(0, 10, 10, 10, 0.5) + arc(a, m, b, 0.5)
                        + seg(b[0], 10, 40, 10, 0.5))
                ids = [uid("s", 0, 10, 10, 10, "F.Cu"), uid("a", a, b), uid("s", b[0], 10, 40, 10, "F.Cu")]
                line = self.measure(body, ids=ids)["free"]["line"]
                for k in range(101):
                    t = math.pi * (1 + k / 100)
                    p = (10 + radius + radius * math.cos(t), 10 + radius * math.sin(t))
                    self.assertLessEqual(min(off(p, q, r) for q, r in zip(line, line[1:])), 0.1, p)

    def test_resistance_is_never_too_low(self):
        """Straight bars wherever they fall on the grid; the margin of plant.py is part of the value."""
        widths, offsets = (0.25, 0.5, 0.7, 0.9, 1.0, 1.57, 2.0), (0, 0.03, 0.07, 0.1, 0.15)
        jobs = []
        for w in widths:
            for n, o in enumerate(offsets):
                y = 10 + o
                entry = base(self.dir, pad("J1", 0, y) + pad("J2", 40, y) + seg(0, y, 40, y, w), name=f"b{w}-{n}")
                jobs.append({"job": "path", "pcb": entry.pcb, "net": "P", "source": ["J1.1"], "load": ["J2.1"],
                             "thick": {"F.Cu": 0.035, "B.Cu": 0.035}, "grid": plant.GRID})
        ohms = copper_py(self.dir, jobs)
        for job, got in zip(jobs, ohms):
            name = Path(job["pcb"]).parent.name
            w = float(name[1:].split("-")[0])
            ratio = got["ohms"] * plant.GRID_MARGIN / truth.track_ohms(39, w, 0.035)
            with self.subTest(name):
                self.assertGreaterEqual(ratio, 1.0)
                if w >= 0.5:
                    self.assertLessEqual(ratio, 1.15)

    def path_job(self, body, name, job="path"):
        entry = base(self.dir, body, name=name)
        return {"job": job, "pcb": entry.pcb, "net": "P", "source": ["J1.1"], "load": ["J2.1"],
                "thick": {"F.Cu": 0.035, "B.Cu": 0.035}, "grid": plant.GRID}

    def test_a_folded_track_is_never_read_too_low(self):
        """The gap is narrower than a cell of the grid, level, upright and at an angle."""
        jobs, lengths = [], []
        for gap in (0.005, 0.05, 0.15):
            for turn in (0, 90, 45):
                for n, o in enumerate((0, 0.07, 0.15)):
                    body, length = folded(10 + o, gap, turn)
                    jobs.append(self.path_job(body, f"f{gap}-{turn}-{n}"))
                    lengths.append(length)
        for job, length, got in zip(jobs, lengths, copper_py(self.dir, jobs)):
            with self.subTest(Path(job["pcb"]).parent.name):
                ratio = got["ohms"] * plant.GRID_MARGIN / truth.track_ohms(length, 0.25, 0.035)
                self.assertGreaterEqual(ratio, 1.0)

    def test_the_copper_is_read_thinner_than_it_is(self):
        """Without that, a bar a little wider than a whole number of samples can count one sample too many.

        The grid starts at the edge of the pads, so these widths, in samples, fall just so on its lines.
        """
        widths = [k * plant.GRID / 16 for k in (9.2, 9.4, 11.2)]
        jobs = [self.path_job(pad("J1", 0, 10) + pad("J2", 40, 10) + seg(0, 10, 40, 10, w), f"t{n}")
                for n, w in enumerate(widths)]
        for width, got in zip(widths, copper_py(self.dir, jobs)):
            with self.subTest(width):
                self.assertGreaterEqual(got["ohms"], truth.track_ohms(39, width, 0.035))

    def test_drawn_copper_joins_like_a_track(self):
        """Every kind of shape, from J1 to J2, also inside a footprint."""
        shapes = {"line": drawn("line", [(0, 10), (40, 10)]),
                  "arc": drawn("arc", [(0, 10), (20, 2), (40, 10)]),
                  "rect": drawn("rect", [(0, 10), (40, 15)]),
                  "filled": drawn("rect", [(0, 8), (40, 12)], 0, fill="yes"),
                  "circle": drawn("circle", [(20, 10), (40, 10)]),
                  "poly": drawn("poly", [(0, 9), (40, 9), (40, 11), (0, 11)], 0, fill="yes"),
                  "curve": drawn("curve", [(0, 10), (10, 2), (30, 18), (40, 10)]),
                  "footprint": drawn("line", [(0, 10), (40, 10)]).replace("(gr_line", '(footprint "t:t" (layer "F.Cu")'
                               ' (at 0 0) (property "Reference" "X1") (fp_line', 1).rstrip() + ")\n"}
        jobs = [self.path_job(ENDS + body, name, "joined") for name, body in shapes.items()]
        jobs.append(self.path_job(ENDS + shapes["line"], "ohms"))
        got = copper_py(self.dir, jobs)
        for name, answer in zip(shapes, got):
            with self.subTest(name):
                self.assertTrue(answer["joined"])
        self.assertGreaterEqual(got[-1]["ohms"] * plant.GRID_MARGIN, truth.track_ohms(39, 2, 0.035))
        self.assertLessEqual(got[-1]["ohms"], truth.track_ohms(39, 2, 0.035) * 1.05)

    def test_drawn_copper_that_cannot_be_measured(self):
        """KiCad gives a dashed line's shape as if it were whole."""
        with self.assertRaises(plant.Skip) as e:
            self.measure(ENDS + drawn("line", [(0, 10), (40, 10)], style="dash"), "joined")
        self.assertEqual(e.exception.code, "drawn_copper")

    def test_only_the_source_and_load_pads_are_perfect_joins(self):
        """A pad as wide as the track, partway along it, is just more track; a plated one too, but for its hole."""
        bar = pad("J1", 0, 10) + pad("J2", 40, 10) + seg(0, 10, 40, 10)
        jobs = [self.path_job(bar, "bare"), self.path_job(bar + pad("J3", 20, 10, 6, 2), "smd"),
                self.path_job(bar + pad("J3", 20, 10, 6, 2, layers='"*.Cu"', drill=0.3), "plated")]
        bare, smd, plated = (got["ohms"] for got in copper_py(self.dir, jobs))
        self.assertGreaterEqual(smd, 0.999 * bare)
        self.assertGreaterEqual(plated, 0.97 * bare)

    def test_a_plated_hole_still_joins_the_layers(self):
        body = (pad("J1", 0, 10) + pad("J2", 40, 10) + seg(0, 10, 20, 10)
                + pad("J3", 20, 10, 3, 3, layers='"*.Cu"', drill=1.0) + seg(20, 10, 40, 10, layer="B.Cu") + via(40, 10))
        got = self.measure(body, "path", thick={"F.Cu": 0.035, "B.Cu": 0.035}, grid=plant.GRID)
        self.assertAlmostEqual(got["ohms"], truth.track_ohms(37.5, 2, 0.035), delta=0.05 * got["ohms"])

    def test_drawn_copper_without_a_net_that_touches(self):
        """It could be a way round."""
        with self.assertRaises(plant.Skip) as e:
            self.measure(ENDS + seg(0, 10, 40, 10) + drawn("line", [(10, 10), (30, 14)], 0.5, net=""), "joined")
        self.assertEqual(e.exception.code, "drawn_copper")

    def test_drawn_copper_without_a_net_elsewhere_is_ignored(self):
        away = drawn("line", [(10, 14), (30, 14)], 0.5, net="") + drawn("line", [(10, 10), (30, 10)], net="", layer="B.Cu")
        self.assertTrue(self.measure(ENDS + seg(0, 10, 40, 10) + away, "joined")["joined"])

    def test_resistance_of_a_bar(self):
        bar = made.zone([(0, 8.5), (20, 8.5), (20, 11.5), (0, 11.5)])
        body = pad("J1", 0.1, 10, 0.2, 3) + pad("J2", 19.9, 10, 0.2, 3) + bar
        got = self.measure(body, "path", thick={"F.Cu": 0.035, "B.Cu": 0.035}, grid=plant.GRID)
        self.assertAlmostEqual(got["ohms"], 0.003251, delta=0.003251 * 0.01)
        self.assertFalse(got["needs_vias"])

    def test_a_path_through_vias_needs_them(self):
        body = (pad("J1", 0, 10) + pad("J2", 40, 10) + seg(0, 10, 10, 10) + via(10, 10)
                + seg(10, 10, 30, 10, layer="B.Cu") + via(30, 10) + seg(30, 10, 40, 10))
        got = self.measure(body, "path", thick={"F.Cu": 0.035, "B.Cu": 0.035}, grid=plant.GRID)
        self.assertTrue(got["needs_vias"])
        self.assertAlmostEqual(got["drill"], 0.3)
        self.assertAlmostEqual(got["ohms"], truth.track_ohms(39, 2, 0.035), delta=0.001)


if __name__ == "__main__":
    unittest.main()
