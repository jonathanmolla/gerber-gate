"""`plant_all`: which faults it asks for, in what order, and what it records of those that are not planted."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_bench_plant as t
from bench import plant
from test_bench_plant import CLI, STRAIGHT, base, make_ready, needs_kicad, pad, seg

STRENGTHS = ("harmful", "borderline", "harmless")


def setUpModule():
    t.FETCH.start()


def tearDownModule():
    t.FETCH.stop()


def fault(kind, line):
    return plant.Fault("made", kind, "?", "P", (), (0, 0), {"line": line})


class Order(unittest.TestCase):
    """The methods are stand-ins."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        entry = base(d.name, STRAIGHT)
        entry.rails.append(dict(entry.rails[0], net="Q"))
        self.ready = plant.Ready(entry, Path(entry.pcb), "", {}, set(), set(), "no-kicad")
        self.asked, self.middles = [], [[10, 10], [15, 10], [30, 10]]
        self.lines = {"load": [[0, 0], [10, 0]], "source": [[0, 20], [10, 20]]}

    def plant_all(self):
        def method(kind):
            def planted(ready, rail, strength, *args):
                site = args[0] if args else 0
                self.asked.append((rail, kind, site, strength))
                if kind == "neck_ground":
                    raise plant.Skip("no_ground_pad", "none")
                return f"{kind} {site} {strength}", fault(kind, self.lines.get(site, [[0, 0], [1, 0]]))
            return planted

        def ask(cli, job, args, on_error="kicad_failed"):
            self.assertEqual(job, "chains")
            return {"joined": True, "tracks": 3, "chains": [["a"], ["b"], ["c"]], "middles": self.middles}

        patches = [mock.patch.object(plant, name, method(name))
                   for name in ("narrow", "thin_path", "neck_ground", "drop_vias")]
        for p in patches + [mock.patch.object(plant, "_ask", ask)]:
            p.start()
            self.addCleanup(p.stop)
        return plant.plant_all(self.ready)

    def test_the_order(self):
        self.plant_all()
        # the second chain lies 5 mm from the first, the third 20 mm
        wanted = [(r, kind, site, s) for r in (1, 2)
                  for kind, site in (("narrow", 0), ("narrow", 2), ("thin_path", "load"), ("thin_path", "source"),
                                     ("neck_ground", 0), ("drop_vias", 0))
                  for s in STRENGTHS]
        self.assertEqual(self.asked, wanted)

    def test_cases_and_skips(self):
        cases, skips = self.plant_all()
        self.assertEqual(len(cases), 2 * 5 * 3)
        self.assertEqual(cases[0][0], "narrow 0 harmful")
        self.assertEqual(skips[0], {"board": "made", "rail": 1, "kind": "neck_ground", "site": 0, "strength": "harmful",
                                    "code": "no_ground_pad", "reason": "none"})
        self.assertEqual(len(skips), 2 * 3)

    def test_two_strips_at_one_place_are_one_case(self):
        self.lines["source"] = [[12, 3], [12, 9]]       # 3.6 mm from the load's
        cases, skips = self.plant_all()
        twice = [s for s in skips if s["code"] == "duplicate"]
        self.assertEqual([(s["kind"], s["site"], s["strength"]) for s in twice[:3]],
                         [("thin_path", 1, s) for s in STRENGTHS])
        self.assertEqual(len(cases), 2 * 4 * 3)

    def test_skips_name_the_site_as_the_faults_do(self):
        self.lines["source"] = self.lines["load"]
        _, skips = self.plant_all()
        self.assertEqual({s["site"] for s in skips if s["kind"] == "thin_path"}, {1})


@needs_kicad
class Whole(unittest.TestCase):
    def test_kicad_that_hangs_on_one_fault(self):
        """The others still run."""
        real = plant.kicad_cli.drc

        def drc(cli, pcb, **kw):
            if "-narrow-0-borderline-" in pcb.parent.name:
                raise subprocess.TimeoutExpired(cli, 600)
            return real(cli, pcb, **kw)

        with tempfile.TemporaryDirectory() as d:
            body = pad("J1", 0, 10) + pad("J2", 40, 10) + seg(0, 10, 40, 10)
            ready = make_ready(base(d, body), Path(d, "work"))
            with mock.patch.object(plant.kicad_cli, "drc", drc):
                cases, skips = plant.plant_all(ready)
        self.assertEqual([(f.kind, f.strength) for _, f in cases], [("narrow", "harmful"), ("narrow", "harmless")])
        said = {(s["kind"], s["site"], s["strength"]): s["code"] for s in skips}
        self.assertEqual(said[("narrow", 0, "borderline")], "kicad_failed")
        for strength in STRENGTHS:
            self.assertEqual(said[("thin_path", 0, strength)], "no_pour")
            self.assertEqual(said[("thin_path", 1, strength)], "no_pour")
            self.assertEqual(said[("neck_ground", 0, strength)], "no_ground_pad")
            self.assertEqual(said[("drop_vias", 0, strength)], "no_vias")
        self.assertEqual(len(skips), 13)


if __name__ == "__main__":
    unittest.main()
