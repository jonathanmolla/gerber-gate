"""Matching the app's findings to a planted fault, and power_only."""
import ast
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from boards import board, pad, seg, zone    # before NumPy: it sets the thread limit
from test_analyse import load

from bench import run, score
from bench.plant import Fault
from pcbverify import analyse, checks, copper
from pcbverify.checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check

STRIP = "0.2 mm track on F.Cu, (10.00, 10.00) to (20.00, 10.00)"


def fault(kind="narrow", strength="harmful", net="+5V", refs=("J1", "U1"), line=((10, 10), (20, 10))):
    return Fault("b", kind, strength, net, refs, (15, 10), {"layer": "F.Cu", "line": [list(p) for p in line], "rail": 1})


def heat(verdict=FAIL, value=90.0, where=STRIP, net="+5V"):
    return Check("current", f"{net} track heating", verdict, value, 20, unit="°C", where=where, xy=(10, 10))


def drop(verdict=PASS, value=10.0, load="U1.1", net="+5V", note="", where=""):
    return Check("power", f"{net} drop at {load}", verdict, value, 50, unit="mV", note=note, where=where)


class Results(unittest.TestCase):
    def test_one_of_each(self):
        cool = [heat(PASS, 5.0)]
        self.assertEqual(score.result(fault(), cool, [heat()], told=True), "caught")
        self.assertEqual(score.result(fault(), cool, [heat(INCONCLUSIVE, 25.0)], told=True), "flagged")
        self.assertEqual(score.result(fault(), cool, [], told=True), "missed")
        self.assertEqual(score.result(fault(), cool, [heat(PASS, 5.0)], told=True), "wrongly passed")

    def test_already_on_the_unchanged_board(self):
        self.assertEqual(score.result(fault(), [heat()], [heat()]), "missed")
        self.assertEqual(score.result(fault(), [heat(value=90.0)], [heat(value=98.0)]), "missed")
        self.assertEqual(score.result(fault(), [heat(value=90.0)], [heat(value=99.0)]), "caught")
        self.assertEqual(score.result(fault(), [heat(INCONCLUSIVE)], [heat()]), "caught")
        # the same supply, but heat on other copper than before
        other = heat(value=80.0, where="0.3 mm track on F.Cu, (12.00, 10.00) to (14.00, 10.00)")
        self.assertEqual(score.result(fault(), [heat()], [other]), "caught")

    def test_capacity_is_worse_when_lower(self):
        can = lambda a: Check("power", "+5V: current it can carry", INCONCLUSIVE, a, unit="A")
        self.assertTrue(score.is_new(can(2.0), [can(3.0)]))
        self.assertFalse(score.is_new(can(4.0), [can(3.0)]))

    def test_right_net_wrong_kind(self):
        c = Check("thermal", "+5V track heating", FAIL, 90, 20, xy=(10, 10))
        self.assertEqual(score.result(fault(), [], [c]), "missed")

    def test_distance_is_from_the_line(self):
        def at(y):
            return Check("power", "Something", FAIL, where=f"F.Cu at (19.0, {y})")
        self.assertEqual(score.result(fault(), [], [at(14.0)]), "caught")
        self.assertEqual(score.result(fault(), [], [at(16.0)]), "missed")
        bent = fault(line=((10, 10), (40, 10)))     # 4 mm from the line, far from xy
        self.assertEqual(score.result(bent, [], [Check("power", "Something", FAIL, xy=(40, 14))]), "caught")

    def test_told_needs_the_strip_to_be_named(self):
        elsewhere = heat(where="0.2 mm track on F.Cu, (60.00, 10.00) to (70.00, 10.00)")
        elsewhere.xy = (60, 10)
        under = heat(where=STRIP.replace("F.Cu", "B.Cu"))
        for c in (elsewhere, under, drop(FAIL, 90.0)):
            self.assertEqual(score.result(fault(), [], [c], told=True), "flagged", c.where)
            self.assertEqual(score.result(fault(), [], [c]), "caught")
        self.assertEqual(score.result(fault(), [], [drop(FAIL, 90.0, where=f"60% {STRIP}; 9% vias")], told=True), "caught")
        self.assertEqual(score.result(fault("drop_vias"), [], [elsewhere], told=True), "caught")

    def test_parts_and_other_supplies(self):
        self.assertEqual(score.result(fault(), [], [drop(FAIL, net="+3V3")]), "missed")      # names U1, but another supply
        self.assertEqual(score.result(fault(), [], [drop(PASS, net="+3V3")]), "missed")
        self.assertFalse(score.about(fault(net="+5V"), drop(net="+5V_USB", load="J9.1")))
        self.assertFalse(score.about(fault(refs=("U1",)), Check("power", "Something", FAIL, note="see U11.1")))

    def test_neck_ground_is_not_matched_by_ground_alone(self):
        ground = fault("neck_ground", net="GND", refs=("U1",))
        far = Check("layers", "GND is split", FAIL, where="B.Cu at (80, 80)")
        self.assertEqual(score.result(ground, [], [far]), "missed")
        self.assertEqual(score.result(ground, [], [drop(FAIL)]), "caught")                   # the supply's drop at the load

    def test_cannot_judge(self):
        lost = drop(FAIL, None, note="U1.1 is not connected to the source by copper.")
        self.assertEqual(score.result(fault(), [lost], [lost, heat(PASS, 0.0)]), "not checked")
        self.assertEqual(score.result(fault(), [], [lost, heat(PASS, 0.0)]), "not checked")
        self.assertEqual(score.result(fault(), [], [lost, heat()]), "caught")
        thick = Check("power", "Copper thickness", INCONCLUSIVE, note="The board file gives no thickness for F.Cu.")
        self.assertEqual(score.result(fault(), [], [thick]), "not checked")

    def test_order_and_place(self):
        a, b, c, d = heat(FAIL, 30.0), heat(FAIL, 300.0), drop(FAIL, None), heat(INCONCLUSIVE, 900.0)
        self.assertEqual(score.order([d, c, a, b, drop()]), [b, a, c, d])
        other = Check("power", "+3V3 drop at U9.1", FAIL, 900, 10)
        self.assertEqual(score.place(fault(), [], [other, heat()]), 2)
        self.assertIsNone(score.place(fault(), [], [other]))

    def test_new_failures(self):
        self.assertEqual(score.new_failures([heat()], [heat(), drop()]), [])
        self.assertEqual(len(score.new_failures([], [heat(), drop()])), 1)


class Stages(unittest.TestCase):
    RAIL = {"net": "+5V", "load": ["U1.1"], "amps": 5.0}

    def at(self, *after, told=True):
        return score.stage(fault(), self.RAIL, list(after), told)

    def test_supply(self):
        self.assertEqual(self.at(heat(PASS), told=False), "supply")
        self.assertEqual(self.at(drop(load="U9"), heat(PASS), told=False), "supply")
        self.assertEqual(self.at(drop(load="U1"), heat(PASS), told=False), "heat")

    def test_current(self):
        def carries(amps):
            c = heat(NOT_CHECKED, 1.0)
            c.note = f"Carries {amps} A, 9 A/mm². IPC-2221 estimate."
            return [drop(load="U1"), c]
        self.assertEqual(self.at(*carries("0.10"), told=False), "current")
        self.assertEqual(self.at(*carries("12.00"), told=False), "current")
        self.assertEqual(self.at(*carries("2.60"), told=False), "heat")
        self.assertEqual(self.at(*carries("0.10")), "heat")     # `told` was given the current

    def test_connect(self):
        lost = drop(FAIL, None, note="U1.1 is not connected to the source by copper.")
        self.assertEqual(self.at(lost, heat(PASS, 0.0)), "connect")

    def test_not_checked(self):
        unfilled = drop(INCONCLUSIVE, None, note="+5V has a zone that is not filled.")
        self.assertEqual(self.at(unfilled), "not checked")
        broke = Check("power", "Power and heat", INCONCLUSIVE, note="This analysis could not run: 'U5'")
        self.assertEqual(self.at(broke, told=False), "not checked")

    def test_heat(self):
        self.assertEqual(self.at(heat(PASS, 5.0)), "heat")
        self.assertEqual(self.at(heat(INCONCLUSIVE, 25.0)), "heat")

    def test_place(self):
        elsewhere = heat(where="0.2 mm track on F.Cu, (60.00, 10.00) to (70.00, 10.00)")
        elsewhere.xy = (60, 10)
        self.assertEqual(self.at(elsewhere), "place")

    def test_unknown(self):
        self.assertEqual(self.at(), "unknown")
        self.assertEqual(self.at(heat()), "unknown")        # failed there, but it did before too


def solve_errors():
    """Every (status, text) pcbverify can raise when it cannot solve a net, read from its source."""
    found = []
    for path in Path(copper.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == "SolveError":
                status, said = node.args
                parts = said.values if isinstance(said, ast.JoinedStr) else [said]
                found.append((status.value, "".join(p.value if isinstance(p, ast.Constant) else "7" for p in parts)))
    return found


class CannotJudge(unittest.TestCase):
    def test_every_solver_error_is_covered(self):
        found = solve_errors()
        self.assertGreaterEqual(len(found), 5)
        b = small()
        rail = {"net": "+5V", "source": ["J1.1"], "load": ["U1.1"], "amps": 1.0, "volts": 5.0}
        with tempfile.TemporaryDirectory() as d:
            Path(d, "s.toml").write_text(run.told_setup(rail, {"F.Cu": 0.035}), encoding="utf-8")
            for status, said in found:
                with mock.patch.object(checks, "NetModel", side_effect=copper.SolveError(status, said)):
                    told = checks.verify_physics(b, checks.load_setup(Path(d, "s.toml"), b))[0]
                    auto = analyse.power_only(b)
                for mode in (told, auto):
                    drops = [c for c in mode if " drop at " in c.name]
                    self.assertTrue(drops, said)
                    self.assertTrue(all(map(score.cannot_judge, drops)), said)
                self.assertEqual(score.result(fault(), [], told, told=True), "not checked", said)

    def test_a_number_is_a_judgement(self):
        self.assertFalse(score.cannot_judge(drop(FAIL, 90.0)))
        self.assertFalse(score.cannot_judge(drop(NOT_CHECKED, None)))
        self.assertTrue(score.cannot_judge(drop(INCONCLUSIVE, float("nan"))))


def small():
    out = seg(5, 10, 45, 10, 0.3, net="+5V")
    for ref, x in (("J1", 5), ("U1", 45), ("C1", 40)):
        out += pad(ref, x, 10, net="+5V") + pad(ref, x, 14, net="GND", num="2")
    out += zone([(0, 0), (50, 0), (50, 20), (0, 20)], "B.Cu", "GND")
    out += "".join(f'(gr_line (start {a} {b}) (end {c} {d}) (layer "Edge.Cuts"))'
                   for a, b, c, d in ((0, 0, 50, 0), (50, 0, 50, 20), (50, 20, 0, 20), (0, 20, 0, 0)))
    return load(board(out.replace('(property "Reference" "U1") (property "Value" "v")',
                                  '(property "Reference" "U1") (property "Value" "ESP32-WROOM-32")')))


# what run() said about this board before power_only was moved out of it
BEFORE = [("thermal", INCONCLUSIVE, "Hottest point on the board"), ("power", FAIL, "+5V drop at U1"),
          ("current", PASS, "+5V track heating"), ("circuit", INCONCLUSIVE, "1 resistors, capacitors or inductors have no value"),
          ("layers", INCONCLUSIVE, "Stackup is complete"), ("layers", NOT_CHECKED, "Copper balance"),
          ("layers", NOT_CHECKED, "Return path of fast signals"), ("pdn", FAIL, "U1: no decoupling on +5V")]


class PowerOnly(unittest.TestCase):
    def test_a_pure_move(self):
        b = small()
        with mock.patch.object(analyse, "find_cli", lambda: None):
            whole = analyse.run(b)["checks"]
        suites = {s for s, _, _ in BEFORE}
        self.assertEqual([(c.suite, c.verdict, c.name) for c in whole if c.suite in suites], BEFORE)
        alone = analyse.power_only(small())
        self.assertEqual(alone, [c for c in whole if c.suite in suites - {"circuit"}])


if __name__ == "__main__":
    unittest.main()
