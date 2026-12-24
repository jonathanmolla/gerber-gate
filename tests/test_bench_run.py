"""Running, resuming and reporting the score, with a stand-in analyzer."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from boards import board, pad, seg    # before NumPy: it sets the thread limit

from bench import boards, plant, run
from pcbverify.checks import FAIL, PASS, Check

RAIL = {"net": "+5V", "source": ["J1.1"], "load": ["U1.1", "U1.2"], "amps": 2.0, "outer": True, "volts": 5.0, "basis": "x"}


def base(name="one", hidden=False):
    return boards.Base(name, name, "MIT", "0" * 40, [], "b.kicad_pcb", [RAIL], [], hidden)


def fault(text, kind="narrow", strength="harmful", name="one"):
    return plant.Fault(name, kind, strength, "+5V", ("J1", "U1"), (15, 10),
                       {"rail": 1, "layer": "F.Cu", "line": [[10, 10], [20, 10]], "kicad_new": []})


def store_with(folder, b, strengths, skips=()):
    """A planted board, as plant_board leaves it."""
    at = Path(folder, b.id)
    at.mkdir(parents=True)
    ready = f"{b.id} unchanged"
    (at / f"{run._hash(ready)}.kicad_pcb").write_text(ready)
    cases = [run.save_case(at, f"{b.id} {i} {s}", fault("", strength=s, name=b.id)) for i, s in enumerate(strengths)]
    run._write(at / "planted.json", {"key": "k", "ready": run._hash(ready), "thick": {"F.Cu": 0.035, "B.Cu": 0.035},
                                     "cases": cases, "skips": list(skips)})


class StandIn:
    def __init__(self, stop_after=None, late=()):
        self.seen, self.stop_after, self.late = [], stop_after, late

    def __call__(self, pcb, mode, setup):
        if len(self.seen) == self.stop_after:
            raise KeyboardInterrupt
        text = Path(pcb).read_text()
        self.seen.append((text, mode))
        if text in self.late:
            raise run.NotFinished("stopped after 120 s")
        hot = "harmful" in text or "borderline" in text
        return [Check("current", "+5V track heating", FAIL if hot else PASS, 90 if hot else 1, 20,
                      where="0.2 mm track on F.Cu, (10.00, 10.00) to (20.00, 10.00)", xy=(10, 10))]


def quietly(f, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        return f(*a, **k), out.getvalue()


class Run(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)

    def score(self, bases, fake, **k):
        return quietly(run.score_all, bases, self.dir, fake, **k)[0]

    def test_scores_both_modes_and_does_not_repeat(self):
        store_with(self.dir, base(), ["harmful", "harmless"])
        fake = StandIn()
        self.assertEqual(self.score([base()], fake), 6)     # unchanged and two cases, twice
        self.assertEqual(self.score([base()], fake), 0)
        out = run.table([base()], self.dir)
        for mode in run.MODES:
            part = out.split(f"Mode {mode}\n")[1]
            self.assertRegex(part, r"narrow harmful +1 +1 +0 +0 +0 +0 +0 +1 +0")
            self.assertIn("narrow harmless: 1 cases, new failures 0, none 1", part)
        self.assertIn("Regulators are not covered", out)
        self.assertIn("Not yet approved by the independent tester: 2 of 2 cases", out)
        self.assertRegex(out, r"one +\+5V +PASS +PASS")

    def test_boards_from_another_planter_are_named(self):
        store_with(self.dir, base(), ["harmful"])
        said = quietly(run.score_all, [base()], self.dir, StandIn())[1]
        self.assertIn("Planted by another planter", said)
        self.assertIn("Planted by another planter: one.", run.table([base()], self.dir))
        planted = run._read(self.dir / "one" / "planted.json")
        run._write(self.dir / "one" / "planted.json", {**planted, "key": run._planter(base())})
        self.assertNotIn("another planter", run.table([base()], self.dir))

    def test_a_change_to_the_app_scores_again(self):
        store_with(self.dir, base(), ["harmful"])
        self.score([base()], StandIn())
        with mock.patch.object(run, "_sources", lambda folder: "changed"):
            self.assertEqual(self.score([base()], StandIn()), 4)

    def test_a_stopped_run_finishes_the_rest(self):
        store_with(self.dir, base(), ["harmful"])
        with self.assertRaises(KeyboardInterrupt):
            self.score([base()], StandIn(stop_after=2))
        with open(self.dir / "results.jsonl", "a") as f:
            f.write('{"key": "half')                        # cut short while being written
        self.assertEqual(self.score([base()], StandIn()), 2)
        self.assertEqual(len(run.results(self.dir)), 4)

    def test_not_finished_is_in_no_other_column(self):
        store_with(self.dir, base(), ["harmful"])
        fake = StandIn(late=("one 0 harmful",))
        self.score([base()], fake)
        self.assertRegex(run.table([base()], self.dir), r"narrow harmful +1 +0 +0 +0 +0 +0 +1 +0 +0")
        self.assertEqual(self.score([base()], StandIn()), 0)
        self.assertNotIn("Not caught, by stage", run.table([base()], self.dir))
        judged = [json.loads(l) for l in (self.dir / "judged.jsonl").read_text().splitlines()]
        self.assertEqual({(j["mode"], j["result"], j["stage"]) for j in judged}, {("auto", "not finished", None), ("told", "not finished", None)})
        self.assertEqual(self.score([base()], StandIn(), retry=True), 2)

    def test_hidden_boards_stay_shut(self):
        secret = base("secret", hidden=True)
        both = [base(), secret]
        self.assertEqual([b.id for b in run.choose(both, None, None)], ["one"])
        self.assertRaisesRegex(ValueError, "hidden", run.choose, both, ["secret"], None)
        self.assertEqual(len(run.choose(both, None, "first baseline")), 2)
        log = self.dir / "hidden-runs.md"
        with mock.patch.object(run, "HIDDEN_LOG", log):
            run.log_hidden("score", both, "first baseline")
        self.assertRegex(log.read_text(encoding="utf-8"), r"- \d{4}-\d\d-\d\d `\w+` score secret: first baseline")
        store_with(self.dir, base(), ["harmful"])
        store_with(self.dir, secret, ["harmful"], [{"board": "secret", "kind": "narrow", "code": "no_width", "reason": ""}])
        self.score(both, StandIn())
        out = run.table(both, self.dir)
        self.assertIn("2 cases, 1 of them on hidden boards", out)
        self.assertNotIn("secret", out)

    def test_the_table_stays_short(self):
        kinds = [(k, s) for k in run.KINDS for s in plant.STRENGTHS]
        skips = [{"board": "one", "kind": "narrow", "code": f"code{i}", "reason": "because " * 40} for i in range(30)]
        names = [base(f"b{i}") for i in range(20)]
        for b in names:
            store_with(self.dir, b, [], skips)
        planted = json.loads((self.dir / "b0" / "planted.json").read_text())
        for i in range(200):
            kind, strength = kinds[i % len(kinds)]
            planted["cases"].append(run.save_case(self.dir / "b0", f"case {i} {strength}", fault("", kind, strength, "b0")))
        run._write(self.dir / "b0" / "planted.json", planted)
        self.score(names, lambda *a: [Check("current", "+5V track heating", FAIL, 9, 2)])
        out = run.table(names, self.dir).split("\n")
        self.assertLessEqual(len(out), run.LINES)
        self.assertIn("200 cases", out[0])
        self.assertTrue(any(l.startswith("Skipped:") for l in out))

    def test_told_setup(self):
        text = run.told_setup(RAIL, {"F.Cu": 0.07, "B.Cu": 0.07})
        for line in ("ambient_c = 25", "max_copper_rise_c = 20", "copper_um = 70", 'at = "U1.2"', "amps = 1.0"):
            self.assertIn(line, text)
        self.assertNotIn("copper_um", run.told_setup(RAIL, {"F.Cu": 0.035, "In1.Cu": 0.0175}))


class Apart(unittest.TestCase):
    """The real analyses, in a process of their own, on a board small enough to take seconds."""

    def test_both_modes_and_the_time_limit(self):
        with tempfile.TemporaryDirectory() as d:
            pcb = Path(d, "b.kicad_pcb")
            pcb.write_text(board(seg(5, 10, 45, 10, 0.2, net="+5V") + pad("J1", 5, 10, net="+5V") + pad("U1", 45, 10, net="+5V")
                                 + pad("U1", 45, 10, net="+5V", num="2")), encoding="utf-8")
            told = run.apart(pcb, "told", run.told_setup(RAIL, {"F.Cu": 0.035}))
            self.assertIn(("current", FAIL), [(c.suite, c.verdict) for c in told])
            self.assertTrue(run.apart(pcb, "auto", ""))
            self.assertRaisesRegex(run.NotFinished, "stopped after", run.apart, pcb, "auto", "", 0.2)
            self.assertRaisesRegex(run.NotFinished, "is not on the board", run.apart, pcb, "told",
                                   run.told_setup({**RAIL, "load": ["U9.1"]}, {"F.Cu": 0.035}))


class Planting(unittest.TestCase):
    def test_each_case_is_saved_at_once_and_not_planted_again(self):
        made, calls = base(), []

        def narrow(ready, rail, strength, site=0):
            calls.append(strength)
            if strength == "borderline":
                raise plant.Skip("no_width", "0.2 mm is too narrow")
            if strength == "harmless" and len(calls) < 4:
                raise KeyboardInterrupt
            return f"board {strength}", fault("", strength=strength)

        def plant_all(ready):
            cases, skips = [], []
            for s in plant.STRENGTHS:
                try:
                    cases.append(plant.narrow(ready, 1, s, 0))
                except plant.Skip as e:
                    skips.append({"board": "one", "kind": "narrow", "code": e.code, "reason": str(e)})
            return cases, skips

        ready = plant.Ready(made, Path("x"), "unchanged", {"F.Cu": 0.035}, set(), set(), "cli")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(plant, "narrow", narrow), \
                mock.patch.object(plant, "plant_all", plant_all), mock.patch.object(plant, "ready", lambda *a: ready):
            with self.assertRaises(KeyboardInterrupt):
                quietly(run.plant_board, made, d, "cli")
            self.assertEqual(len(list(Path(d, "one").glob("*.kicad_pcb"))), 2)     # unchanged, and the first case
            quietly(run.plant_board, made, d, "cli")
            quietly(run.plant_board, made, d, "cli")
            self.assertEqual(calls, ["harmful", "borderline", "harmless", "harmless"])
            planted = json.loads(Path(d, "one", "planted.json").read_text())
            self.assertEqual(len(planted["cases"]), 2)
            self.assertEqual(planted["skips"][0]["code"], "no_width")
            self.assertIs(plant.narrow, narrow)

    def test_a_hidden_board_keeps_no_reason(self):
        made = base(hidden=True)

        def narrow(ready, rail, strength, site=0):
            raise plant.Skip("no_width", "0.2 mm is too narrow")

        def plant_all(ready):
            try:
                plant.narrow(ready, 1, "harmful", 0)
            except plant.Skip as e:
                return [], [{"board": "one", "kind": "narrow", "code": e.code, "reason": str(e)}]

        ready = plant.Ready(made, Path("x"), "unchanged", {"F.Cu": 0.035}, set(), set(), "cli")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(plant, "narrow", narrow), \
                mock.patch.object(plant, "plant_all", plant_all), mock.patch.object(plant, "ready", lambda *a: ready):
            _, said = quietly(run.plant_board, made, d, "cli")
            everything = said + "".join(p.read_text() for p in Path(d).rglob("*.json"))
            self.assertNotIn("0.2 mm", everything)


if __name__ == "__main__":
    unittest.main()
