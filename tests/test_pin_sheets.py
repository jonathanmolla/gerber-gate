"""DT-001 to DT-006: the board against pin sheets. Most circuits are faults of real boards that the skill missed before."""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from circuit import C, J, L, R, ROOT, chip, circuit, part
from gate_checks import run_gate_checks
import pin_sheets

SOURCE = {"source": "Maker, data sheet rev. 1", "url": "https://example.com/x.pdf"}


def sheet(part_number, *pins, package="", **more):
    return {"part": part_number, "match": [part_number + "*"], **({"package": package} if package else {}), **SOURCE,
            "pins": [{"page": 3, **p} for p in pins], **more}


def said(sheets, *parts, rule="DT-", rails=None, shipped=()):
    """The findings from these sheets alone: ours say more about some of the parts used here."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "datasheets" / "pins"
        folder.mkdir(parents=True)
        for i, s in enumerate(sheets if isinstance(sheets, list) else [sheets]):
            (folder / f"{i}.json").write_text(json.dumps(s), encoding="utf-8")
        ctx = circuit(*parts, **({"rails": rails} if rails else {}))
        ctx.project_dir = tmp
        with mock.patch.object(pin_sheets, "_shipped", lambda: tuple(shipped)):
            found = run_gate_checks(ctx)
    return [(f["rule_id"], f["severity"], f["summary"]) for f in found if f["rule_id"].startswith(rule) and f["rule_id"] != "DT-006"]


class WhatAPinMayBeOn(unittest.TestCase):
    def test_a_pin_that_must_stay_open(self):                                         # openrx: pin 1 of the oscillator on ground
        s = sheet("OSC5032", {"name": "TRI", "on": ["open"], "why": "The maker uses this pin for its own test."})
        osc = lambda net: chip("U1", "OSC5032", TRI=net, GND="GND", OUT="CLK", VDD="+3V3:power_in")
        rest = (J("J1", "CLK", "+3V3", "GND"), C("C1", "100n", "+3V3"))
        got = said(s, osc("GND"), *rest)
        self.assertEqual([x[:2] for x in got], [("DT-002", "error")])
        self.assertIn("must be left open", got[0][2])
        self.assertEqual(said(s, osc("N1"), *rest), [])

    def test_unused_pins_that_may_not_float(self):                                    # nrfkey: load switch pins of the nPM1300
        s = sheet("NPM1300", {"name": "LSIN1", "on": ["ground", "supply", "signal"]}, {"name": "LSIN2", "on": ["ground", "supply", "signal"]})
        pmic = lambda a, b: chip("U1", "NPM1300", LSIN1=a, LSIN2=b, VBUS="+5V:power_in", GND="GND")
        rest = (J("J1", "+5V", "GND"), C("C1", "10u", "+5V"))
        self.assertEqual([x[0] for x in said(s, pmic("N1", "N2"), *rest)], ["DT-002", "DT-002"])
        self.assertEqual(said(s, pmic("GND", "GND"), *rest), [])
        self.assertEqual([x[1] for x in said(s, pmic("GND", "N2"), *rest)], ["warning"])

    def test_ground_through_a_bead_or_a_link_counts(self):
        s = sheet("MP1584", {"name": "EP", "on": ["ground"]})
        reg = chip("U1", "MP1584EN", EP="PAD", VIN="+12V:power_in", GND="GND")
        rest = (J("J1", "+12V", "GND"), C("C1", "10u", "+12V"))
        self.assertEqual(said(s, reg, R("R1", "0", "PAD", "GND"), *rest), [])
        self.assertEqual(said(s, reg, R("R1", "10k", "PAD", "GND"), *rest), [])       # held low
        self.assertEqual([x[1] for x in said(s, reg, R("R1", "10k", "PAD", "SIG"), J("J2", "SIG"), *rest)], ["error"])

    def test_a_supply_with_a_strange_name_is_no_fault(self):
        s = sheet("MP1584", {"name": "VIN", "on": ["supply"]})
        self.assertEqual(said(s, chip("U1", "MP1584EN", VIN="FROM_SWITCH", GND="GND", SW="A"), J("J1", "FROM_SWITCH", "GND", "A")), [])


class Voltages(unittest.TestCase):
    def test_above_the_limit(self):                                                   # batbank: enable of a TPS709 on the pack voltage
        s = sheet("TPS62X", {"name": "EN", "volts": {"max": 6.5, "absolute": 7}}, {"name": "VIN", "volts": {"min": 2.7, "max": 30}})
        reg = lambda en, vin="+12V": chip("U1", "TPS62X", EN=en, VIN=vin + ":power_in", GND="GND", OUT="OUT")
        rest = (J("J1", "+12V", "GND", "OUT", "+3V3"), C("C1", "10u", "+12V"))
        self.assertEqual([x[:2] for x in said(s, reg("+12V"), *rest)], [("DT-003", "error")])
        self.assertEqual(said(s, reg("+3V3"), *rest), [])
        self.assertEqual([x[:2] for x in said(s, reg("PULL"), R("R1", "100k", "PULL", "+12V"), *rest)], [("DT-003", "warning")])
        self.assertEqual(said(s, reg("PULL"), R("R1", "100k", "PULL", "+12V"), R("R2", "47k", "PULL", "GND"), *rest), [])

    def test_recommended_and_destroying(self):
        s = sheet("TPS62X", {"name": "VIN", "volts": {"max": 6, "absolute": 13}})
        reg = lambda net: chip("U1", "TPS62X", VIN=net + ":power_in", GND="GND", OUT="OUT")
        got = [said(s, reg(n), J("J1", n, "GND", "OUT"), C("C1", "10u", n), rails={"GND", n}) for n in ("+5V", "+12V", "+24V")]
        self.assertEqual([[x[1] for x in g] for g in got], [[], ["warning"], ["error"]])

    def test_against_the_chips_own_supply(self):                                      # einkbox 2: an input above the supply of a TPL5110
        s = sheet("TPL5110", {"name": "DONE", "volts": {"over": {"pin": "VDD", "by": 0.3}}})
        board = lambda up: said(s, chip("U1", "TPL5110", DONE="D", VDD="+3V3:power_in", GND="GND"), R("R1", "10k", "D", up), C("C1", "100n", "+3V3"), J("J1", "+3V3", "GND", "D", "+5V"))
        self.assertEqual([x[:2] for x in board("+5V")], [("DT-003", "warning")])
        self.assertIn("at most 3.6 V", board("+5V")[0][2])
        self.assertEqual(board("+3V3"), [])

    def test_below_the_limit(self):
        s = sheet("TPA3255", {"name": "VDD", "volts": {"min": 10.8, "max": 13.2}})
        amp = lambda net: chip("U1", "TPA3255", VDD=net + ":power_in", GND="GND", OUT="O")
        self.assertIn("needs at least 10.8 V", said(s, amp("+5V"), J("J1", "+5V", "GND", "O"), C("C1", "1u", "+5V"))[0][2])
        self.assertEqual(said(s, amp("+12V"), J("J1", "+12V", "GND", "O"), C("C1", "1u", "+12V")), [])


class PartsAtAPin(unittest.TestCase):
    PHY = sheet("LAN8720A", {"name": "RBIAS", "needs": [{"part": "resistor", "to": "ground", "min": "12.1k", "max": "12.1k"}]},
                {"name": "VDDCR", "needs": [{"part": "capacitor", "to": "ground", "min": "470n", "max": "1u"}]})

    def board(self, *parts, rbias="BIAS", core="CORE"):
        return said(self.PHY, chip("U1", "LAN8720A-CP-TR", RBIAS=rbias, VDDCR=core, VDDIO="+3V3:power_in", GND="GND"), C("C9", "100n", "+3V3"), J("J1", "+3V3", "GND"), *parts)

    def test_missing_resistor(self):                                                  # poefan 2
        good = (R("R1", "12.1k", "BIAS", "GND"), C("C1", "470n", "CORE"))
        self.assertEqual(self.board(*good), [])
        self.assertEqual([x[:2] for x in self.board(good[1])], [("DT-004", "error")])
        self.assertIn("12.1 kΩ", self.board(good[1])[0][2])
        self.assertEqual([x[:2] for x in self.board(good[1], rbias="N1")], [("DT-004", "error")])

    def test_value(self):
        self.assertIn("gives 1.2 kΩ", self.board(R("R1", "1k2", "BIAS", "GND"), C("C1", "1u", "CORE"))[0][2])
        self.assertEqual(self.board(R("R1", "12k", "BIAS", "GND"), C("C1", "1u", "CORE")), [])
        self.assertIn("give 20 µF", self.board(R("R1", "12.1k", "BIAS", "GND"), C("C1", "10u", "CORE"), C("C2", "10u", "CORE"))[0][2])
        self.assertEqual(self.board(R("R1", "12.1k", "BIAS", "GND"), C("C1", "220n", "CORE"), C("C2", "220n", "CORE")), [])      # two small ones add up

    def test_coil_between_two_pins(self):
        s = sheet("IP5306", {"name": "SW", "needs": [{"part": "inductor", "to": "BAT", "min": "1u", "max": "1u"}]})
        ic = chip("U1", "IP5306", SW="SW", BAT="VBAT", GND="GND")
        rest = (J("J1", "VBAT", "GND"), C("C1", "22u", "VBAT"))
        self.assertEqual(said(s, ic, L("L1", "SW", "VBAT", "1uH"), *rest), [])
        self.assertEqual([x[0] for x in said(s, ic, J("J2", "SW"), *rest)], ["DT-004"])
        self.assertIn("coil", said(s, ic, J("J2", "SW"), *rest)[0][2])


class PowerUp(unittest.TestCase):
    def test_a_strap_held_the_wrong_way(self):                                        # uzetang: a resistor pulls the boot strap high
        s = sheet("TANG9K", {"name": "MODE", "start": "low", "why": "High starts the programming mode."}, {"name": "RUN", "start": "high"})
        board = lambda *p, mode="M", run="R": said(s, chip("U1", "TANG9K", MODE=mode, RUN=run, VCC="+3V3:power_in", GND="GND"), C("C1", "1u", "+3V3"), J("J1", "+3V3", "GND", "M", "R"), *p)
        self.assertEqual([x[:2] for x in board(R("R1", "10k", "M", "+3V3"))], [("DT-005", "warning")])
        self.assertEqual(board(R("R1", "10k", "M", "GND"), R("R2", "10k", "R", "+3V3")), [])
        self.assertEqual([x[:2] for x in board(run="GND")], [("DT-005", "error")])
        self.assertEqual(board(), [])                                                 # nothing pulls it: the chip's own pull decides


class PinTable(unittest.TestCase):
    TABLE = sheet("LPS22DF", {"number": "1", "name": "VDD_IO"}, {"number": "7", "name": "INT"}, {"number": "9", "name": "VDD"}, package="LGA-10")

    def test_two_pins_exchanged(self):                                                # hockey 1
        chip_ = lambda a, b, fp="x:LGA-10_2x2mm": part("U1", "ic", {"1": ("VDD_IO", "+3V3", "power_in"), "7": (a, "+3V3" if a == "VDD" else "I"), "9": (b, "+3V3" if b == "VDD" else "I"), "8": ("GND", "GND")}, "LPS22DF", footprint=fp)
        rest = (J("J1", "+3V3", "GND", "I"), C("C1", "100n", "+3V3"))
        self.assertEqual([x[:2] for x in said(self.TABLE, chip_("VDD", "INT"), *rest)], [("DT-001", "error")])
        self.assertEqual(said(self.TABLE, chip_("INT", "VDD"), *rest), [])
        self.assertEqual(said(self.TABLE, chip_("VDD", "INT", "x:Breakout"), *rest), [])      # another package has other numbers


class Sheets(unittest.TestCase):
    GOOD = sheet("MP1584", {"number": "2", "name": "EN", "volts": {"max": 6}}, package="SOIC-8")

    def test_what_a_sheet_must_have(self):
        self.assertEqual(pin_sheets.problems(self.GOOD), [])
        for change in (lambda s: s.pop("source"), lambda s: s["pins"][0].pop("page"), lambda s: s["pins"][0].update(page=0), lambda s: s.pop("package"),
                       lambda s: s.update(match=["MP*"]), lambda s: s["pins"][0].update(on=["somewhere"]), lambda s: s["pins"][0].update(volts={"max": "6 V"}), lambda s: s["pins"][0].update(volts={"over": {"pin": "VDD"}}), lambda s: s["pins"][0].update(volts={}),
                       lambda s: s["pins"][0].update(needs=[{"part": "diode", "to": "ground"}]), lambda s: s["pins"][0].update(maximum=6), lambda s: s.update(pins=[]),
                       lambda s: s.update(package="("), lambda s: s["pins"][0].update(start="up")):
            bad = copy.deepcopy(self.GOOD)
            change(bad)
            self.assertTrue(pin_sheets.problems(bad), bad)
        for odd in ([], "x", None, {"pins": 3}, {"pins": [3]}, {"match": 4, "pins": [{"volts": 3, "needs": 4, "number": {}}]}):
            self.assertTrue(pin_sheets.problems(odd))

    def test_a_sheet_without_page_is_not_used(self):
        bad = copy.deepcopy(self.GOOD)
        bad["pins"][0].update(volts={"max": 6}, page=None)
        self.assertEqual(said(bad, chip("U1", "MP1584EN", EN="+12V", VIN="+12V:power_in", GND="GND"), J("J1", "+12V", "GND"), C("C1", "10u", "+12V")), [])

    def test_the_value_counts_and_not_a_borrowed_symbol(self):
        u = {**chip("U1", "TPS7A20", EN="+12V", VIN="+12V:power_in", GND="GND"), "lib_id": "x:MP1584"}
        rest = (J("J1", "+12V", "GND"), C("C1", "10u", "+12V"))
        self.assertEqual(said(sheet("MP1584", {"name": "EN", "volts": {"max": 6}}), u, *rest), [])
        self.assertEqual(len(said(sheet("MP1584", {"name": "EN", "volts": {"max": 6}}), {**u, "value": "Buck"}, *rest)), 1)

    def test_a_carrier_board_is_not_the_chip(self):                                   # servo: LSM6DS3 on a small board of its own
        s = sheet("LSM6DS3", {"number": "2", "name": "SDX", "on": ["ground", "supply"]}, {"number": "8", "name": "VDD", "volts": {"max": 3.6}}, package="LGA-?14")
        rest = (J("J1", "+5V", "GND", "A"), C("C1", "10u", "+5V"))
        module, bare = {"1": ("VDD", "+5V"), "2": ("GND", "GND"), "11": ("SDX", "N1")}, {"8": ("VDD", "+5V"), "2": ("SDX", "N1"), "6": ("GND", "GND")}
        run = lambda footprint, pins: sorted(x[0] for x in said(s, part("U1", "ic", pins, "LSM6DS3", footprint=footprint), *rest))
        self.assertEqual(run("electronics:LSM6DS3_module", module), [])
        self.assertEqual(run("electronics:LSM6DS3", bare), ["DT-002", "DT-003"])      # the datasheet's numbers: the chip itself
        self.assertEqual(run("Package_LGA:LGA-14", bare), ["DT-002", "DT-003"])
        self.assertEqual(run("", module), ["DT-002", "DT-003"])                       # nothing says that it is a board

    def test_one_capacitor_serves_the_net(self):                                      # hockey: two pins of one supply
        s = sheet("NPM1300", {"name": "PVDD", "needs": [{"part": "capacitor", "to": "ground"}]}, {"name": "VSYS", "needs": [{"part": "capacitor", "to": "ground"}]})
        got = said(s, chip("U1", "NPM1300", PVDD="VSYS", VSYS="VSYS", GND="GND"), J("J1", "VSYS", "GND"))
        self.assertEqual([x[0] for x in got], ["DT-004"])

    def test_said_once_with_the_older_rules(self):                                   # rtdm, digidash
        rest = (J("J1", "+5V", "+3V3", "GND", "A", "B"), C("C1", "10u", "+5V"), C("C2", "10u", "+3V3"))
        s = sheet("TXB0108", {"name": "VCCA", "volts": {"max": 3.6, "absolute": 4.6}})
        shifter = chip("U1", "TXB0108PW", VCCA="+5V:power_in", VCCB="+3V3:power_in", GND="GND", A1="A", B1="B")
        self.assertEqual(said(s, shifter, *rest), [])
        self.assertEqual([x[0] for x in said(s, shifter, *rest, rule="PW-")], ["PW-007"])
        s = sheet("LM2576", {"name": "OUT", "needs": [{"part": "inductor", "to": "any"}]})
        buck = chip("U1", "LM2576T-5", VIN="+5V:power_in", OUT="SW", FB="SW", GND="GND")
        self.assertEqual(len(said(s, buck, *rest)) + len(said(s, buck, *rest, rule="PW-004")), 1)

    def test_every_shipped_sheet_is_right(self):
        for path in sorted(pin_sheets.SHIPPED.glob("*.json")):
            with self.subTest(path.name):
                self.assertEqual(pin_sheets.problems(json.loads(path.read_text(encoding="utf-8"))), [])

    def test_forms_for_the_reviewer(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = {"components": [part("U1", "ic", {"1": ("VIN", "A"), "2": ("EN", "B"), "3": ("GND", "GND")}, "XYZ123-3.3", footprint="Package_TO_SOT_SMD:SOT-23-5")],
                      "nets": {"A": {"pins": [{"component": "U1", "pin_number": "1", "pin_name": "VIN"}]}}}
            for c in result["components"]:
                c.pop("_nets")
            Path(tmp, "sch.json").write_text(json.dumps(result), encoding="utf-8")
            run = lambda *a: subprocess.run([sys.executable, str(ROOT / "skills/kicad/scripts/pin_sheets.py"), *a], capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"})
            self.assertIn("1 forms", run("forms", str(Path(tmp, "sch.json")), str(Path(tmp, "pins"))).stdout)
            form = json.loads(next(Path(tmp, "pins").glob("*.json")).read_text(encoding="utf-8"))
            self.assertEqual([p["name"] for p in form["pins"]], ["VIN", "EN", "GND"])
            got = run("check", str(Path(tmp, "pins")))
            self.assertEqual(got.returncode, 1)                                       # an empty form is not a sheet yet
            self.assertIn("source is missing", got.stdout)


if __name__ == "__main__":
    unittest.main()
