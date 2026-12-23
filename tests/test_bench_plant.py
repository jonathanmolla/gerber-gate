"""Planting faults: the width chosen, what counts as one way for the current, and the proof on the saved board.

Tests that start KiCad are skipped without it. Real boards are only the visible ones.
"""
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from unittest import mock

import boards as made
from bench import boards, plant, truth
from pcbverify import kicad_cli

ROOT = Path(__file__).resolve().parent.parent
CLI = kicad_cli.find_cli()
needs_kicad = unittest.skipUnless(CLI, "KiCad is not installed")


def uid(*parts):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "/".join(map(str, parts))))


def pad(ref, x, y, w=1.0, h=1.0, net="P", num="1", layers='"F.Cu"', drill=None):
    """made.pad, with fixed ids so that two runs read the same board."""
    text = made.pad(ref, x, y, w, h, net=net, num=num, layers=layers, drill=drill)
    text = text.replace(f'(uuid "{ref}-{num}")', f'(uuid "{uid(ref, num)}")')
    return text.replace('(layer "F.Cu") (at', f'(layer "F.Cu") (uuid "{uid(ref)}") (at', 1)


def seg(x1, y1, x2, y2, w=2.0, layer="F.Cu"):
    return made.seg(x1, y1, x2, y2, w, layer=layer, uuid=uid("s", x1, y1, x2, y2, layer))


def via(x, y):
    return made.via(x, y).replace('(uuid "v")', f'(uuid "{uid("v", x, y)}")')


def pour(x1, y1, x2, y2, layer="F.Cu"):
    xy = " ".join(f"(xy {x} {y})" for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2)))
    return (f'(zone (net "P") (layer "{layer}") (uuid "{uid("z", x1, y1, layer)}") (hatch edge 0.5) (connect_pads yes (clearance 0.2))'
            f' (min_thickness 0.1) (fill yes (thermal_gap 0.3) (thermal_bridge_width 0.3)) (polygon (pts {xy})))\n')


OUTLINE = f'(gr_rect (start -5 0) (end 45 20) (stroke (width 0.05) (type default)) (fill no) (layer "Edge.Cuts") (uuid "{uid("o")}"))\n'
ENDS = pad("J1", 0, 10) + pad("J2", 40, 10)
TALL = pad("J1", 0, 10, h=6) + pad("J2", 40, 10, h=6)
STRAIGHT = ENDS + seg(0, 10, 40, 10)


def base(folder, body, amps=3.0, volts=5.0, name="made"):
    """A base board on disk and the entry that would list it."""
    folder = Path(folder, name)
    folder.mkdir(parents=True)
    pcb = folder / "made.kicad_pcb"
    pcb.write_text(made.board(body + OUTLINE), encoding="utf-8")
    rail = {"net": "P", "source": ["J1.1"], "load": ["J2.1"], "amps": amps, "outer": True, "volts": volts, "basis": "made up"}
    return boards.Base(id=name, family=name, licence="made up", commit="0" * 40, files=[], pcb=str(pcb), rails=[rail],
                       regulators=[], hidden=False)


def make_ready(entry, work):
    return plant.ready(entry, work, CLI)


def fetch(entry, real=boards.fetch):
    """A made board is already on disk; a listed one is downloaded as usual."""
    return Path(entry.pcb) if entry.licence == "made up" else real(entry)


FETCH = mock.patch.object(plant.boards, "fetch", fetch)     # once for the module: the jobs run in threads


TEMP = []


def start(*classes):
    """KiCad takes seconds for each board, so every slow job starts here, three at a time, and the tests read them."""
    TEMP.append(tempfile.TemporaryDirectory())
    with ThreadPoolExecutor(3) as ex:
        for cls in classes:
            folder = Path(TEMP[-1].name, cls.__name__)
            folder.mkdir()
            cls.done = {name: ex.submit(job, folder, name, *args, **kw)
                        for name, (job, args, kw) in cls.jobs(folder).items()}


def stop():
    while TEMP:
        TEMP.pop().cleanup()


def setUpModule():
    FETCH.start()
    if CLI:
        start(Planted, Proved)     # the longest first


def tearDownModule():
    FETCH.stop()
    stop()


class Widths(unittest.TestCase):
    # amps, length, volts, harmful, borderline, harmless
    TABLE = [(3, 40, 5, 0.28, 0.35, 1.57), (3, 10, 5, 0.15, 0.35, 1.57), (3, 3, 5, None, None, 1.57),
             (5, 10, 5, 0.26, 0.71, 3.17), (5, 6, 5, 0.17, None, 3.17), (8, 10, 5, 0.43, 1.35, 6.06),
             (2, 10, 12, None, 0.20, 0.90), (0.1, 40, 5, None, None, 0.10)]

    def check(self, amps, length, volts, outer, wanted):
        for strength, want in zip(("harmful", "borderline", "harmless"), wanted):
            with self.subTest(amps=amps, length=length, volts=volts, strength=strength):
                got = plant.choose_width(strength, amps, length, 0.035, outer, volts)
                if want is None:
                    self.assertIsNone(got)
                else:
                    self.assertIsNotNone(got)
                    self.assertAlmostEqual(got, want, delta=0.005)

    def test_outside_copper(self):
        for amps, length, volts, *wanted in self.TABLE:
            self.check(amps, length, volts, True, wanted)

    def test_inside_copper(self):
        self.check(3, 10, 5, False, (0.17, None, 4.08))

    def test_resistance_of_a_strip(self):
        self.assertAlmostEqual(truth.track_ohms(10, 0.26, 0.035), 0.018945, delta=1e-6)

    def test_the_checks_of_the_app_are_not_used(self):
        for name in ("plant.py", "copper.py"):
            text = Path(ROOT, "bench", name).read_text(encoding="utf-8")
            imports = " ".join(re.findall(r"^\s*(?:from|import) .*$", text, re.M))
            for module in ("network", "thermal", "analyse", "auto"):
                self.assertNotRegex(imports, rf"\b{module}\b", name)
            self.assertNotRegex(imports, r"pcbverify[.\w]*\b(copper)\b|pcbverify.*import.*\bcopper\b", name)
        self.assertNotIn("pcbverify", Path(ROOT, "bench", "copper.py").read_text(encoding="utf-8"))

    def test_only_copper_py_uses_pcbnew(self):
        self.assertNotRegex(Path(ROOT, "bench", "plant.py").read_text(encoding="utf-8"), r"(?m)^\s*(import|from) pcbnew")

    def test_every_constant_is_explained_in_the_rules(self):
        rules = Path(ROOT, "references", "rules.md").read_text(encoding="utf-8")
        said = dict(re.findall(r"^\| bench `plant\.(\w+)` \| `([^`]*)` \|", rules, re.M))
        have = {n: repr(v) for n, v in vars(plant).items() if n.isupper() and isinstance(v, (int, float))}
        self.assertEqual(have, said)
        source = Path(ROOT, "bench", "copper.py").read_text(encoding="utf-8")
        have = dict(re.findall(r"^([A-Z][A-Z0-9_]*) = ([\d.]+)", source, re.M))
        self.assertEqual(have, dict(re.findall(r"^\| bench `copper\.(\w+)` \| `([^`]*)` \|", rules, re.M)))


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


def outcome(folder, name, body, strength="harmful", site=0, amps=3.0):
    """A new board and one narrow fault on it."""
    ready = make_ready(base(folder, body, amps, name=name), Path(folder, "work-" + name))
    return plant.narrow(ready, 1, strength, site)


def proof(folder, name, body, ids, width=0.28, strength="harmful", neck=2.0):
    """The checks of section 7 on a board where the strip `ids` is already there."""
    ready = make_ready(base(folder, body, name=name), Path(folder, "work-" + name))
    case = plant._build(ready, ready.text, Path(folder, "case-" + name))
    return plant._prove(ready, case, ids, 1, strength, width, neck)


def twice(folder, name):
    """The same fault planted from the start by two processes of their own, one after the other."""
    code = ("import json, sys, tempfile; from dataclasses import asdict; from pathlib import Path\n"
            "sys.path[:0] = ['.', 'tests']\n"
            "import test_bench_plant as t\n"
            "t.FETCH.start()\n"
            "with tempfile.TemporaryDirectory() as d:\n"
            "    text, fault = t.outcome(d, 'made', t.STRAIGHT)\n"
            "Path(sys.argv[1]).write_text(json.dumps([text, asdict(fault)]), encoding='utf-8')\n")
    out = [Path(folder, f"{name}-{n}.json") for n in (1, 2)]
    for p in out:
        subprocess.run([sys.executable, "-c", code, str(p)], cwd=ROOT, check=True, timeout=150)
    return [p.read_text(encoding="utf-8") for p in out]


class Pooled(unittest.TestCase):
    def code(self, name):
        with self.assertRaises(plant.Skip) as e:
            self.done[name].result()
        return e.exception.code, str(e.exception)

    def skipped(self, code, name):
        got, reason = self.code(name)
        self.assertEqual(got, code, reason)
        return reason


POURED = TALL + seg(0, 10, 40, 10) + pour(-0.5, 12, 40.5, 16)
UNDER = TALL + seg(0, 10, 40, 10) + pour(-0.5, 11, 40.5, 16, "B.Cu") + via(0, 12.5) + via(40, 12.5)


class Thickness(unittest.TestCase):
    def test_copper_nobody_states(self):
        """Refused before KiCad is started, which would write a stackup of its own into the file."""
        with tempfile.TemporaryDirectory() as d:
            entry = base(d, STRAIGHT)
            pcb = Path(entry.pcb)
            pcb.write_text(made.board(STRAIGHT + OUTLINE, stackup=False), encoding="utf-8")
            with self.assertRaises(plant.Skip) as e:
                plant.ready(entry, Path(d, "work"), "no-kicad")
        self.assertEqual(e.exception.code, "no_thickness")


class Checks(unittest.TestCase):
    """Each check of section 7 on its own, with KiCad's answers made up: the test of a check fails without it."""

    STRIP = uid("s", 0, 10, 40, 10, "F.Cu")

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        pcb = Path(d.name, "case.kicad_pcb")
        pcb.write_text(made.board(STRAIGHT + OUTLINE), encoding="utf-8")
        rail = base(d.name, STRAIGHT).rails[0]
        entry = replace(base(d.name, STRAIGHT, name="other"), rails=[rail])
        self.ready = plant.Ready(entry, pcb, "", {"F.Cu": 0.035}, set(), set(), "no-kicad")
        self.case = plant._Case(pcb, pcb.read_text(encoding="utf-8"), set(), set())
        self.stripped = replace(self.case, unconnected={("x", 1)})
        self.free = {"layer": "F.Cu", "outer": True, "pieces": 1, "loops": 0, "area": 11.2, "length": 40.0,
                     "span": [0.0, 40.0], "bridged": [], "mid": [20, 10], "line": []}
        self.neck, self.joined, self.way_round, self.whole = 0.28, True, False, 0.005

    def prove(self, strength="harmful", width=0.28, neck_before=2.0, **more):
        def ask(cli, job, args, on_error="kicad_failed"):
            if job == "joined":
                return {"joined": self.way_round}
            return {"joined": self.joined, "neck": self.neck, "free": self.free}

        with mock.patch.object(plant, "_build", lambda *a: self.stripped), mock.patch.object(plant, "_ask", ask), \
                mock.patch.object(plant, "_whole_way", lambda *a: self.whole):
            return plant._prove(self.ready, self.case, [self.STRIP], 1, strength, width, neck_before, **more)

    def refused(self, code, **more):
        with self.assertRaises(plant.Skip) as e:
            self.prove(**more)
        self.assertEqual(e.exception.code, code, str(e.exception))

    def harmless(self):
        self.neck, self.free["area"] = 2.0, 80.0
        return {"strength": "harmless", "width": 2.0}

    def test_a_good_strip_passes(self):
        self.assertAlmostEqual(self.prove()["length_low"], 40.0)
        self.assertEqual(self.prove(**self.harmless())["drop_total"], 3.0 * 0.005)

    def test_copper_left_unconnected(self):
        self.case = replace(self.case, unconnected={("y", 1)})
        self.refused("strands_copper")

    def test_kicad_sees_nothing_lost_without_the_strip(self):
        self.stripped = self.case
        self.refused("parallel_path")

    def test_the_copper_still_joins_without_the_strip(self):
        self.way_round = True
        self.refused("parallel_path")

    def test_the_load_is_cut_off(self):
        self.joined = False
        self.refused("cut_off")

    def test_no_stretch_carries_all_the_current(self):
        self.free.update(area=0.0, length=0, span=None, mid=None)
        self.refused("not_one_strip")

    def test_an_added_strip_in_pieces(self):
        self.free["pieces"] = 2
        self.refused("not_one_strip")
        self.prove(one_piece=False)

    def test_a_loop(self):
        self.free["loops"] = 1
        self.refused("not_one_strip", one_piece=False)

    def test_the_stretch_is_not_where_the_width_was_chosen(self):
        self.refused("not_one_strip", span=[30.0, 45.0])
        self.refused("not_one_strip", span=[0.0, 100.0])
        self.prove(span=[0.5, 39.0])

    def test_a_part_across_the_strip(self):
        self.free["bridged"] = ["R1"]
        self.assertRaisesRegex(plant.Skip, "parallel", self.prove)

    def test_two_lengths_that_disagree(self):
        self.free["area"] = 20.0
        self.refused("length_unclear")

    def test_a_new_narrow_place(self):
        self.neck = 0.2
        self.refused("new_neck")

    def test_a_harmful_strip_that_is_not_the_narrowest(self):
        self.neck = 0.4
        self.refused("not_narrowest")

    def test_a_new_error_from_kicad(self):
        self.case = replace(self.case, errors={("clearance", ("a",))})
        self.refused("side_effect")
        self.case = replace(self.case, errors={("track_width", ("someone else",))})
        self.refused("side_effect")
        self.case = replace(self.case, errors={("track_width", (self.STRIP,))})
        self.assertEqual(self.prove()["kicad_new"], ["track_width"])

    def test_the_label_on_the_short_strip_counts_too(self):
        """On a long track this is borderline; 3 mm of it is cool and drops little, so it is harmless."""
        self.neck, self.free["area"], self.free["length"] = 0.8, 2.4, 3.0
        self.refused("wrong_strength", strength="borderline", width=0.8)

    def test_a_harmless_drop_counts_the_whole_way(self):
        self.whole = 0.02
        self.refused("wrong_strength", **self.harmless())

    def test_a_result_the_app_cannot_read(self):
        self.case.pcb.write_text("(kicad_pcb", encoding="utf-8")
        self.refused("unreadable")

    def test_a_resistance_that_cannot_be_worked_out(self):
        def ask(cli, job, args, on_error="kicad_failed"):
            raise plant.Skip(on_error, "the grid does not show a way from source to load")

        with mock.patch.object(plant, "_ask", ask), self.assertRaises(plant.Skip) as e:
            plant._whole_way(self.ready, self.ready.base.rails[0], self.case.pcb)
        self.assertEqual(e.exception.code, "no_resistance")


@needs_kicad
class Planted(Pooled):
    """One straight track, and the boards that must not get a fault."""

    @classmethod
    def jobs(cls, d):
        cls.entry = base(d, STRAIGHT)
        cls.downloaded = Path(cls.entry.pcb).read_bytes()
        cls.ready = make_ready(cls.entry, d / "work")

        def one(_, name):
            return plant.narrow(cls.ready, 1, name)

        def of(body, *args, **kw):
            return outcome, (body, *args), kw

        return {"harmful": (one, (), {}), "borderline": (one, (), {}), "harmless": (one, (), {}),
                "poured": of(POURED), "under": of(UNDER), "pours_only": of(ENDS + pour(-0.5, 8, 40.5, 12)),
                "second_chain": of(STRAIGHT, site=1), "little_current": of(STRAIGHT, amps=0.1),
                "unseen": of(pad("J1", 0, 10) + pad("J2", 6, 10) + seg(0, 10, 6, 10, w=0.3), "harmless"),
                "short": of(pad("J1", 0, 10) + pad("J2", 3, 10) + seg(0, 10, 3, 10)),
                "halfway": of(STRAIGHT + pad("J3", 15, 10, 3, 3)), "again": (twice, (), {}),
                "stub_short": of(pad("J1", 0, 10) + pad("J2", 3.5, 10) + seg(0, 10, 40, 10)),
                "stub": of(pad("J1", 0, 10) + pad("J2", 6, 10) + seg(0, 10, 40, 10), "harmless"),
                "detour": of(STRAIGHT + detour(), "borderline"),
                "detour_under": of(STRAIGHT + detour("B.Cu") + via(8, 10) + via(38, 10), "borderline"),
                "two_pads": of(STRAIGHT + part("R1", (8, 10), (38, 10)))}

    def case(self, strength):
        return self.done[strength].result()

    def test_three_strengths_are_three_widths(self):
        w = [self.case(s)[1].detail["width"] for s in ("harmful", "borderline", "harmless")]
        self.assertLess(w[0], w[1])
        self.assertLess(w[1], w[2])

    def test_only_the_width_of_the_strip_changes(self):
        for s in ("harmful", "borderline", "harmless"):
            with self.subTest(s):
                text, fault = self.case(s)
                widened, n = re.subn(rf'\(width {fault.detail["width"]:g}\)', "(width 2)", text)
                self.assertEqual((widened, n), (self.ready.text, 1))

    def test_what_the_fault_says(self):
        _, fault = self.case("harmful")
        d = fault.detail
        self.assertEqual((fault.board, fault.kind, fault.strength, fault.net), ("made", "narrow", "harmful", "P"))
        self.assertEqual(fault.refs, ("J1", "J2"))
        self.assertAlmostEqual(fault.xy[0], 20, delta=0.1)
        self.assertAlmostEqual(fault.xy[1], 10, delta=0.01)
        self.assertEqual((d["rail"], d["site"], d["layer"], d["outer"], d["thick"], d["amps"], d["volts"]),
                         (1, 0, "F.Cu", True, 0.035, 3.0, 5.0))
        self.assertAlmostEqual(d["length_low"], 39, delta=0.3)
        self.assertLessEqual(d["length_low"], d["length_high"])
        self.assertGreaterEqual(d["rise_long"], d["rise_short"])
        self.assertGreater(d["rise_short"], 105)
        self.assertIsNone(d["drop_total"])
        self.assertAlmostEqual(d["neck_after"], d["width"], delta=0.03)
        self.assertAlmostEqual(d["neck_before"], 1.0, delta=1.01)
        self.assertEqual(d["base_neck"], d["neck_before"])
        self.assertEqual((d["added"], d["removed"], d["kicad_new"]), ([], [], []))
        self.assertRegex(d["before_sha256"], "^[0-9a-f]{64}$")
        self.assertEqual(set(d), {"rail", "site", "layer", "outer", "thick", "amps", "volts", "width", "length_low",
                                  "length_high", "rise_long", "rise_short", "drop_strip", "drop_total", "neck_before",
                                  "neck_after", "base_neck", "line", "added", "removed", "kicad_new", "before_sha256"})
        json.dumps(asdict(fault))
        whole = self.case("harmless")[1].detail
        self.assertLessEqual(whole["drop_total"], 0.05)
        self.assertGreaterEqual(whole["drop_total"], whole["drop_strip"])

    def test_the_downloaded_file_is_not_touched(self):
        self.case("harmful")
        self.assertEqual(Path(self.entry.pcb).read_bytes(), self.downloaded)

    def test_a_pour_beside_the_track_is_another_way(self):
        self.assertIn("parallel", self.skipped("parallel_path", "poured"))

    def test_a_pour_under_the_board_is_another_way(self):
        self.assertIn("parallel", self.skipped("parallel_path", "under"))

    def test_a_supply_in_pours_only_has_no_strip(self):
        self.skipped("no_only_path", "pours_only")

    def test_no_such_chain(self):
        self.skipped("no_only_path", "second_chain")

    def test_too_little_current_to_harm(self):
        self.skipped("current_too_low", "little_current")

    def test_a_change_nobody_could_see(self):
        self.skipped("not_narrower", "unseen")

    def test_a_short_piece(self):
        self.skipped("too_short", "short")

    def test_a_pad_halfway_leaves_only_the_longer_part(self):
        _, fault = self.done["halfway"].result()
        self.assertAlmostEqual(fault.detail["length_low"], 23.0, delta=0.3)
        self.assertGreater(fault.xy[0], 20)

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

    def test_kicad_that_hangs_skips_that_fault_only(self):
        real = plant.kicad_cli.drc

        def drc(cli, *args, **kw):
            if cli == "stand-in":
                raise subprocess.TimeoutExpired(cli, 600)
            return real(cli, *args, **kw)

        with mock.patch.object(plant.kicad_cli, "drc", drc):
            with self.assertRaises(plant.Skip) as e:
                plant.narrow(replace(self.ready, cli="stand-in"), 1, "harmful")
        self.assertEqual(e.exception.code, "kicad_failed")
        with mock.patch.object(plant, "TIME_LIMIT", 0.01), self.assertRaises(plant.Skip) as e:
            plant.narrow(self.ready, 1, "harmful")
        self.assertEqual(e.exception.code, "kicad_failed")

    def test_two_runs_in_separate_processes_agree(self):
        one, two = self.done["again"].result()
        self.assertEqual(one, two)
        self.assertEqual(json.loads(one)[0], self.case("harmful")[0])


RING = [(0, 10, 15, 10), (15, 10, 20, 6), (20, 6, 25, 10), (15, 10, 20, 14), (20, 14, 25, 10), (25, 10, 40, 10)]
LONG = [uid("s", 0, 10, 40, 10, "F.Cu")]
FIRST = [uid("s", 0, 10, 30, 10, "F.Cu")]


@needs_kicad
class Proved(Pooled):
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
