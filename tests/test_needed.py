"""Nothing is verified until every part on the board is known."""
import json
import os
import tempfile
import unittest
from unittest import mock

from boards import board
from pcbverify import analyse, app, auto, parts
from pcbverify.checks import FAIL, INCONCLUSIVE, PASS
from test_analyse import load
from test_parts import part

TWO = [("1", "A", ""), ("2", "GND", "")]


def facts(*rows, bom=None, labels=None):
    return auto.Facts(load(board("".join(part(r, v, TWO, y=4 * k, lib=lib) for k, (r, v, lib) in enumerate(rows)))), bom, labels)


def needs(*rows, **k):
    return {x["ref"]: x["wants"] for x in parts.needed(facts(*rows, **k))}


class Needed(unittest.TestCase):
    def test_common_transistors_and_diodes_are_part_numbers(self):
        for t in ("2N7002", "1N4148", "1N5819", "2N3904", "2SC1815", "SS34", "SK34", "2920L700/12"):
            self.assertTrue(parts.is_part_number(t), t)
        for t in ("100n", "4k7", "10uF 0805", "0R", "600R", "2.2uH", "12V", "1N", "4n7", "Conn_01x04", "3V3", "25.000MHz", "1000000", "100n/50V"):
            self.assertFalse(parts.is_part_number(t), t)

    def test_a_value_is_enough_for_resistors_and_capacitors_only(self):
        self.assertEqual(needs(("R1", "10k", "t:t"), ("C1", "100n", "t:t")), {})
        self.assertEqual(needs(("R1", "R", "t:t"), ("C1", "~", "t:t")), {"R1": "value", "C1": "value"})
        self.assertEqual(needs(("L1", "2.2uH", "t:t"), ("FB1", "600R", "t:t"), ("F1", "2A", "t:t"), ("D1", "LED", "t:t"), ("Q1", "NMOS", "t:t"), ("Y1", "16MHz", "t:t")),
                         dict.fromkeys(("L1", "FB1", "F1", "D1", "Q1", "Y1"), "part number"))

    def test_a_kind_nobody_listed_is_asked_for(self):
        self.assertEqual(needs(("ZZ1", "thing", "t:t")), {"ZZ1": "part number"})

    def test_mechanical_and_plain_copper_parts_are_not_asked_for(self):
        self.assertEqual(needs(*((r, "x", "t:t") for r in ("J1", "TP1", "H1", "JP1", "NT1", "SW1", "FID1", "KK1"))), {})

    def test_parts_that_are_not_fitted_are_not_asked_for(self):
        self.assertEqual(needs(("U1", "chip", "t:t"), bom={"U1": {"mpn": "", "dnp": "yes"}}), {})

    def test_a_parts_list_or_typing_answers_it(self):
        rows = (("L1", "2.2uH", "t:t"), ("R1", "R", "t:t"))
        self.assertEqual(needs(*rows, bom={"L1": {"mpn": "XAL4020-222MEC"}, "R1": {"value": "10k"}}), {})
        f = facts(*rows, labels={"L1": {"mpn": "XAL4020-222MEC"}, "R1": {"value": "10k"}})
        self.assertEqual((parts.needed(f), f.b.parts["R1"]), ([], "10k"))

    def test_a_typed_resistor_is_no_chip(self):
        f = facts(("R1", "R", "t:t"), labels={"R1": {"value": "10k"}})
        self.assertEqual([x["ref"] for x in parts.table(f)], ["R1"])                # still listed, so that it can be changed
        self.assertEqual(parts.identity(f), [])

    def test_the_parts_list_does_not_change_the_board_itself(self):
        b = load(board(part("R1", "R", TWO)))
        auto.Facts(b, {"R1": {"value": "10k"}})
        self.assertEqual(b.parts["R1"], "R")

    def test_a_different_value_in_the_parts_list_is_asked_about(self):
        rows = (("R1", "4k7", "t:t"), ("R2", "10k", "t:t"), ("U1", "STM32F103C8", "t:t"))
        got = parts.needed(facts(*rows, bom={"R1": {"value": "10k"}, "R2": {"value": "10K"}, "U1": {"mpn": "STM32F103C8T6"}}))
        self.assertEqual([(x["ref"], x["wants"]) for x in got], [("R1", "value")])
        self.assertIn("4k7", got[0]["why"])
        self.assertIn("10k", got[0]["why"])
        self.assertEqual(needs(*rows, bom={"R1": {"value": "10k"}}, labels={"R1": {"value": "10k"}}), {})      # typing settles it


class Typed(unittest.TestCase):
    def test_a_typed_value_is_kept_and_a_bad_one_explained(self):
        b = load(board(part("R1", "R", TWO) + part("C1", "C", TWO, y=20)))
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"PCBVERIFY_HOME": d}):
            self.assertEqual(parts.save(b, "b", {"R1": {"value": "4k7"}, "C1": {"value": "100n"}}), {"R1": {"value": "4k7"}, "C1": {"value": "100n"}})
            self.assertEqual(parts.labels(b, "b")["R1"], {"value": "4k7"})
            for bad in ({"R1": {"value": "big"}}, {"R1": {"value": "100n"}}, {"C1": {"value": "10k"}}, {"R1": {"value": "<b>10k"}}):
                with self.assertRaises(ValueError):
                    parts.save(b, "b", bad)


    def test_a_short_part_number_can_be_typed_but_a_word_or_a_value_cannot(self):
        b = load(board(part("D1", "D", TWO)))
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"PCBVERIFY_HOME": d}):
            for ok in ("M7", "B340", "628128"):
                self.assertEqual(parts.save(b, "b", {"D1": {"mpn": ok}})["D1"]["mpn"], ok)
            for bad in ("diode", "LED", "100n", "4k7", "LED_1"):
                with self.assertRaises(ValueError, msg=bad):
                    parts.save(b, "b", {"D1": {"mpn": bad}})


class Stop(unittest.TestCase):
    def test_no_check_runs_while_a_part_is_unknown(self):
        b = load(board(part("L1", "2.2uH", TWO) + part("R1", "10k", TWO, y=20)))
        with mock.patch.object(analyse, "power", side_effect=AssertionError("it ran")), mock.patch.object(analyse, "find_cli", side_effect=AssertionError("it ran")):
            r = analyse.run(b)
        self.assertTrue(r["blocked"])
        self.assertEqual([(c.suite, c.verdict) for c in r["checks"]], [("parts", INCONCLUSIVE)])
        self.assertIn("L1", r["checks"][0].where)
        self.assertEqual([(x["ref"], x["wants"]) for x in r["data"]["parts"] if x["wants"]], [("L1", "part number")])
        self.assertTrue(json.dumps(r["data"]))
        self.assertEqual(app.overall(r["checks"]), INCONCLUSIVE)

    def test_a_result_that_stopped_cannot_be_exported(self):
        s = app.Session()
        s.result = {"checks": [], "blocked": True}
        with self.assertRaisesRegex(app.Problem, "part"):
            s.export("nowhere")
        s.tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
