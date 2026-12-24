"""What copper.py measures: the narrowest way, the stretch that carries everything, drawn copper and resistance.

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
from test_bench_plant import CLI, ENDS, ROOT, STRAIGHT, base, needs_kicad, pad, pour, seg, uid, via


def setUpModule():
    t.FETCH.start()


def tearDownModule():
    t.FETCH.stop()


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


LONG = [uid("s", 0, 10, 40, 10, "F.Cu")]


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


def words(layer="F.Cu", at=(20, 10)):
    """Copper letters, which KiCad lets have no net."""
    return (f'(gr_text "________" (at {at[0]} {at[1]}) (layer "{layer}") (uuid "{uid("t", layer, at)}")'
            ' (effects (font (size 1 1) (thickness 0.4))))\n')


FONT = "(effects (font (size 1 1) (thickness 0.2)))"


def other_copper(kind, y=10):
    """Copper on F.Cu that is not a track, a pad, a pour or a line: from x = 10 to x = 30 around the height y."""
    if kind == "text":
        return words(at=(20, y))
    if kind == "text_box":
        return (f'(gr_text_box "a" (start 10 {y - 1}) (end 30 {y + 1}) (margins 0.5 0.5 0.5 0.5) (layer "F.Cu")'
                f' (uuid "{uid(kind, y)}") {FONT} (border yes) (stroke (width 0.2) (type solid)))\n')
    if kind == "dimension":
        return (f'(dimension (type aligned) (layer "F.Cu") (uuid "{uid(kind, y)}") (pts (xy 10 {y}) (xy 30 {y})) (height 0.5)'
                ' (format (units 3) (units_format 1) (precision 4)) (style (thickness 0.2) (arrow_length 1.27)'
                ' (text_position_mode 0) (extension_height 0.58) (extension_offset 0.5))'
                f' (gr_text "20" (at 20 {y}) (layer "F.Cu") (uuid "{uid(kind, y, "n")}") {FONT}))\n')
    if kind == "table":
        return (f'(table (column_count 1) (uuid "{uid(kind, y)}") (layer "F.Cu")'
                ' (border (external yes) (header yes) (stroke (width 0.2) (type solid)))'
                ' (separators (rows yes) (cols yes) (stroke (width 0.2) (type solid))) (column_widths 20) (row_heights 2)'
                f' (cells (table_cell "a" (start 10 {y - 1}) (end 30 {y + 1}) (margins 0.5 0.5 0.5 0.5) (span 1 1)'
                f' (layer "F.Cu") (uuid "{uid(kind, y, "c")}") {FONT})))\n')
    if kind == "field":
        return (f'(footprint "t:t" (layer "F.Cu") (uuid "{uid(kind, y)}") (at 20 {y}) (property "Reference" "X1" (at 0 0)'
                f' (layer "F.Cu") (uuid "{uid(kind, y, "r")}") {FONT}))\n')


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

    def codes(self, bodies):
        """The code that reading the net gives on each board: None when it reads."""
        jobs = [self.path_job(body, name, "drawn") for name, body in bodies.items()]
        code = ("import sys, json, os; sys.path.insert(0, 'bench'); import copper\n"
                "def one(j):\n"
                "    try:\n        copper.run(j)\n"
                "    except copper.Drawn as e:\n        return e.code\n"
                "out = [one(j) for j in json.load(open(sys.argv[1], encoding='utf-8'))]\n"
                "open(sys.argv[2], 'w', encoding='utf-8').write(json.dumps(out)); os._exit(0)\n")
        question, answer = self.dir / "jobs.json", self.dir / "answers.json"
        question.write_text(json.dumps(jobs), encoding="utf-8")
        subprocess.run([sys.executable, "-B", "-c", code, str(question), str(answer)], cwd=ROOT, check=True, timeout=90,
                       stdin=subprocess.DEVNULL, capture_output=True)
        return dict(zip(bodies, json.loads(answer.read_text(encoding="utf-8"))))

    def test_text_and_the_like_that_touch_the_supply(self):
        """None can be measured, and any could be a way round or make the strip wider."""
        kinds = ("text", "text_box", "dimension", "table", "field")
        main = ENDS + seg(0, 10, 40, 10)
        got = self.codes({**{k: main + other_copper(k) for k in kinds},
                          **{f"far_{k}": main + other_copper(k, 16) for k in kinds}})
        self.assertEqual(got, {**dict.fromkeys(kinds, "drawn_copper"), **{f"far_{k}": None for k in kinds}})

    def test_a_hatched_shape(self):
        """KiCad gives its shape as if it were solid."""
        got = self.codes({"hatched": ENDS + drawn("rect", [(0, 8), (40, 12)], 0.2, fill="hatch"),
                          "solid": ENDS + drawn("rect", [(0, 8), (40, 12)], 0.2, fill="yes")})
        self.assertEqual(got, {"hatched": "drawn_copper", "solid": None})

    def test_a_pour_inside_a_footprint(self):
        """Only the board's own pours are collected."""
        inside = f'(footprint "t:t" (layer "F.Cu") (uuid "{uid("fz")}") (at 0 0) (property "Reference" "X1") {pour(5, 9, 35, 11)})\n'
        self.assertEqual(self.codes({"inside": ENDS + seg(0, 10, 40, 10) + inside}), {"inside": "drawn_copper"})

    def test_a_drawing_that_touches_two_nets(self):
        """KiCad gives it neither net, so only its shape shows that it touches the supply."""
        body = ENDS + seg(0, 10, 40, 10) + pad("J3", 20, 14, 2, 2, net="Q") + drawn("line", [(20, 10), (20, 14)], 0.5, net="")
        self.assertEqual(self.codes({"two": body}), {"two": "drawn_copper"})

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
