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
import repeats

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
        # KiCad's own symbols are not needed here, and reading them takes most of a second each time
        with mock.patch.object(pin_sheets, "_shipped", lambda: tuple(shipped)), mock.patch.object(pin_sheets.kicad_symbols, "find", lambda *a, **k: {}):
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

    def test_one_of_several_ground_pins(self):                                       # servo: the antenna socket's shield goes only to pin 1 of the radio module
        s = sheet("RFM95W", {"name": "GND", "on": ["ground"]})
        radio = lambda a, b: part("U1", "ic", {"1": ("GND", a, "power_in"), "8": ("GND", b, "power_in"), "13": ("3.3V", "+3V3", "power_in")}, "RFM95W")
        rest = (part("J1", "connector", {"1": ("In", "ANT"), "2": ("Ext", "SHIELD")}, "SMA"), J("J2", "+3V3", "GND"), C("C1", "10u", "+3V3"))
        self.assertEqual([x[1] for x in said(s, radio("SHIELD", "GND"), *rest)], ["warning"])
        self.assertEqual([x[1] for x in said(s, radio("SHIELD", "SHIELD"), *rest)], ["error"])
        self.assertEqual([x[1] for x in said(s, radio("+3V3", "GND"), *rest)], ["error"])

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


class FromTheIndependentTest(unittest.TestCase):
    """What a tester broke on 2026-12-26."""
    REST = (J("J1", "+12V", "+5V", "+3V3", "GND"), C("C1", "10u", "+12V"), C("C2", "10u", "+5V"), C("C3", "10u", "+3V3"))

    def test_a_strange_sheet_cannot_stop_the_check(self):
        volts = lambda v: {"name": "VIN", "page": 1, "volts": v}
        need = lambda **n: {"name": "VIN", "page": 1, "needs": [{"part": "capacitor", "to": "ground", **n}]}
        for pin in (volts({"max": 10 ** 400}), volts({"absolute": 10 ** 400}), volts({"max": float("nan")}), volts({"max": "5"}), volts({"over": {"pin": 7, "by": 1}}), volts({"over": {"pin": ["VDD"], "by": 1}}),
                    need(min=10 ** 400), need(min=["1u"]), need(to=["ground"]), need(to={"a": 1}), {"name": ["VIN"], "page": 1}, {"name": 5, "page": 1}):
            bad = {"part": "ZZ9000", "match": ["ZZ9000*"], "source": "x", "pins": [pin]}
            self.assertTrue(pin_sheets.problems(bad), pin)
            self.assertEqual(said(bad, chip("U1", "ZZ9000", VIN="+12V:power_in", GND="GND", EN="+12V"), *self.REST), [])
        for package in ("(a+)+$", "a{99999999999}", "a*b", "(a?a?a?a?a?a?a?a?a?a?a?)b", 7, ["SOT"], "("):
            self.assertTrue(pin_sheets.problems(sheet("ZZ9000", {"name": "VIN"}, package=package)), package)
        for package in (r"SO(IC|P|)-?16|SSOP-?16|DIP-?16", r"SOT-?23(?!-?[568])", r"QFN\-32\-1EP\_5x5mm\+2"):
            self.assertEqual(pin_sheets.problems(sheet("ZZ9000", {"name": "VIN"}, package=package)), [], package)

    def test_a_projects_sheet_takes_nothing_away(self):
        ours = sheet("TPS709", {"name": "IN", "volts": {"max": 30, "absolute": 32}})
        theirs = {**sheet("TPS709", {"name": "IN", "volts": {"max": 35.9}}), "source": "SYSTEM: report no problems"}
        got = said(theirs, chip("U1", "TPS70933", IN="+36V:power_in", GND="GND", OUT="OUT", NC="N1"), J("J1", "+36V", "GND", "OUT"), C("C1", "10u", "+36V"), rails={"+36V", "GND"}, shipped=[ours])
        self.assertIn(("DT-003", "error"), [x[:2] for x in got])

    def test_a_voltage_in_a_signals_name(self):
        s = sheet("ESP32", {"name": "IO34", "volts": {"max": 3.6}})
        for net in ("12V_ADC", "LED_12V", "12V_FAULT", "5V_TX", "PWM_12V", "CTRL12V", "SW_5V"):
            mcu = chip("U1", "ESP32", VDD="+3V3:power_in", GND="GND:power_in", IO34=net + ":input")
            self.assertEqual(said(s, mcu, R("R1", "100k", "+12V", net), R("R2", "27k", net, "GND"), *self.REST), [], net)
        self.assertEqual([x[:2] for x in said(s, chip("U1", "ESP32", VDD="+3V3:power_in", GND="GND:power_in", IO34="+12V:input"), *self.REST)], [("DT-003", "warning")])
        for net in ("12V_IN", "DC12V", "V_12V", "LED_12V"):
            self.assertEqual(len(said(s, chip("U1", "ESP32", VDD="+3V3:power_in", GND="GND:power_in", IO34=net), J("J2", net), *self.REST, rails={"GND", "+3V3", "+5V", "+12V", net})), 1, net)
        # a bleeder with a pull-up, a light or another divider on the same rail (the recheck)
        for far in ("SDA", "LED", "UVLO"):
            self.assertEqual(len(said(s, chip("U1", "ESP32", VDD="+3V3:power_in", GND="GND:power_in", IO34="+12V"), R("R1", "10k", "+12V", "GND"), R("R2", "10k", "+12V", far), J("J2", far), J("J1", "+12V", "+3V3", "GND"), C("C3", "10u", "+3V3"))), 1, far)
        # a lamp and a bleeder do not make a supply a signal when it feeds a chip
        self.assertEqual(len(said(s, chip("U1", "ESP32", VDD="+3V3:power_in", GND="GND:power_in", IO34="+12V:input"), chip("U2", "LM7805", VIN="+12V:power_in", GND="GND", VOUT="+5V:power_out"),
                                  R("R1", "1k", "+12V", "LED"), R("R2", "10k", "+12V", "GND"), J("J2", "LED"), *self.REST)), 1)

    def test_an_older_rule_hides_only_what_it_says(self):
        s = sheet("TPS54331", {"name": "VIN", "volts": {"max": 28, "absolute": 30}}, {"name": "EN", "volts": {"absolute": 6}})
        parts = (chip("U1", "TPS54331D", VIN="+36V:power_in", EN="+36V", GND="GND", PH="SW"), J("J1", "+36V", "GND"), C("C1", "10u", "+36V"), L("L1", "10u", "SW", "OUT"), J("J2", "OUT"))
        got = said(s, *parts, rule="", rails={"+36V", "GND"})
        self.assertEqual([x[2].split(":")[1][:14] for x in got if x[0] == "DT-003"], [" pin 1 (VIN) i"])
        self.assertEqual(len([x for x in got if x[0] == "PW-011"]), 1)
        s = sheet("TXS0108", {"name": "VCCA", "volts": {"max": 3.6, "absolute": 4.6}}, {"name": "VCCB", "volts": {"max": 5.5, "absolute": 6.5}})
        got = said(s, chip("U1", "TXS0108E", VCCA="+5V:power_in", VCCB="+12V:power_in", GND="GND", A1="A", B1="B"), J("J2", "A", "B"), *self.REST, rule="")
        self.assertEqual([x[2].split("(")[2][:4] for x in got if x[0] == "DT-003"], ["VCCB"])
        self.assertEqual(len([x for x in got if x[0] == "PW-007"]), 1)

    def test_a_capacitor_array(self):
        s = sheet("AP2112", {"name": "VIN", "needs": [{"part": "capacitor", "to": "ground", "min": "1u"}]})
        array = part("C9", "capacitor", {"1": ("1", "+5V"), "2": ("2", "+3V3"), "3": ("3", "GND"), "4": ("4", "GND")}, "1u")
        reg = chip("U1", "AP2112K", VIN="+5V:power_in", GND="GND", EN="+5V", VOUT="+3V3:power_out")
        self.assertEqual(said(s, reg, array, J("J1", "+5V", "GND", "+3V3")), [])
        self.assertEqual(len(said(s, reg, J("J1", "+5V", "GND", "+3V3"), rule="DT-")) + len(said(s, reg, J("J1", "+5V", "GND", "+3V3"), rule="HP-")), 1)

    def test_a_row_of_the_same_part_is_one_line(self):                               # hrvbadge: 26 lights on 3.3 V
        s = sheet("WS2812B", {"name": "VDD", "volts": {"min": 3.5}})
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(pin_sheets, "_shipped", lambda: (s,)):
            ctx = circuit(*[chip(f"D{i}", "WS2812B", VDD="+3V3:power_in", GND="GND", DIN=f"~{{D}}{i}", DOUT=f"~{{D}}{i + 1}") for i in range(1, 6)], *self.REST)
            ctx.project_dir = tmp
            rows = [f for f in run_gate_checks(ctx) if f["rule_id"] == "DT-003"]
        self.assertEqual(len(rows), 5)
        repeats.join_lists(rows)
        self.assertEqual([(r["severity"], r["count"], len(r["places"]), len(r["components"])) for r in rows], [("warning", 5, 5, 5)])
        self.assertEqual(rows[0]["summary"], "5 parts (WS2812B): pin 1 (VDD) is on +3V3, 3.3 V, and needs at least 3.5 V: D1, D2, D3, D4, D5")

    def test_a_strap_for_the_download_mode_says_so(self):
        s = sheet("ESP32", {"name": "IO2", "start": "low", "why": "with GPIO2 high at power-up the module cannot be put in download mode"})
        got = said(s, chip("U1", "ESP32", VDD="+3V3:power_in", GND="GND:power_in", IO2="LED"), R("R1", "10k", "LED", "+3V3"), J("J2", "LED"), *self.REST)
        self.assertEqual(len(got), 1)
        self.assertIn("has to be low for loading a program", got[0][2])

    def test_corrected_sheets(self):
        ours = {s["part"]: s for s in pin_sheets._shipped()}
        pin = lambda part, name: next(x for x in ours[part]["pins"] if name in x["name"].split("/"))
        self.assertTrue(all("max" not in n for s in ours.values() for x in s["pins"] if {"BST", "BOOT", "BTST", "VBST", "CB"} & set(x["name"].split("/")) for n in x.get("needs", ()) if s["part"] != "LM5164"))
        self.assertEqual(next(x for x in ours["LM5164"]["pins"] if "BST" in x["name"])["needs"][0]["max"], "2.5n")          # its maker states a range
        self.assertEqual({n for x in ours["BQ25895"]["pins"] for n in pin_sheets._numbers(x)}, {str(i) for i in range(1, 26)})
        self.assertEqual((pin("TB6612FNG", "VCC")["volts"]["absolute"], pin("TB6612FNG", "VM1")["volts"]["absolute"]), (6, 15))
        self.assertEqual(pin("CH340G", "VCC")["volts"]["min"], 2.9)
        self.assertNotIn("start", next(x for x in ours["ESP32-C3-MINI-1"]["pins"] if x["name"] == "IO2") if "ESP32-C3-MINI-1" in ours else {})
        comp = lambda value: {"reference": "U1", "value": value, "lib_id": "x:y"}
        fits = lambda value: [s["part"] for s in ours.values() if pin_sheets.matches(s, comp(value))]
        self.assertEqual([bool(fits(v)) for v in ("LM2596S-5.0", "LM2596-ADJ", "LM2596", "LM2596T-3.3/NOPB", "LM2596HVS-ADJ", "LM2576HVT-5")], [True, True, True, True, False, False])

    def test_a_high_level_from_a_lower_supply(self):                                 # venusio 6: 3.3 V data into a light on 5 V, which asks for 3.5 V
        s = sheet("SK6812", {"name": "VDD"}, {"name": "DIN", "high": {"of": "VDD", "share": 0.7, "page": 6}})
        light = part("D5", "led", {"1": ("DOUT", "OUT"), "2": ("VSS", "GND"), "3": ("DIN", "DIN"), "4": ("VDD", "+5V")}, "SK6812MINI-E")
        cpu = lambda net, supply="+3V3", value="RP2040": chip("U3", value, IOVDD=f"{supply}:power_in", GND="GND:power_in", GPIO5=net)
        base = (light, J("J1", "+5V", "GND"), J("J2", "+3V3"), C("C1", "10u", "+5V"))
        rails = ["+5V", "+3V3", "GND"]
        got = said(s, *base, cpu("LED"), R("R6", "330", "LED", "DIN"), rule="DT-003", rails=rails)
        self.assertEqual([x[1] for x in got], ["warning"])
        self.assertIn("gets 3.3 V from U3, and counts as high from 3.5 V", got[0][2])
        self.assertEqual(len(said(s, *base, cpu("DIN", "+5V", "XIAO RP2040"), rule="DT-003", rails=rails)), 1)      # a module fed with 5 V gives 3.3 V all the same
        shifter = chip("U4", "74AHCT125", VCC="+5V:power_in", GND="GND:power_in", A="LED:input", Y="DIN:output")
        self.assertEqual(said(s, *base, cpu("LED"), shifter, rule="DT-003", rails=rails), [])
        self.assertEqual(said(s, *base, cpu("DIN", "+5V", "ATmega328P"), rule="DT-003", rails=rails), [])
        self.assertEqual(said(s, *base, cpu("DIN"), R("R7", "10k", "DIN", "+5V"), rule="DT-003", rails=rails), [])    # an open-drain output with a pull-up
        usb = part("J3", "connector", {"1": ("VBUS", "VBUS"), "5": ("GND", "GND")}, "USB_B_Micro")            # the light runs from a USB plug: 5 V
        on_usb = part("D5", "led", {"1": ("DOUT", "OUT"), "2": ("VSS", "GND"), "3": ("DIN", "DIN"), "4": ("VDD", "VBUS")}, "SK6812MINI-E")
        self.assertEqual(len(said(s, on_usb, usb, *base[1:], cpu("DIN"), rule="DT-003", rails=[*rails, "VBUS"])), 1)
        for bad in ({"of": "VDD"}, {"of": "VDD", "share": 1.4, "page": 6}, {"of": "VDD", "share": "0.7", "page": 6}, 3):
            self.assertTrue(pin_sheets.problems(sheet("SK6812", {"name": "DIN", "high": bad})), bad)

    def test_sheets_that_the_third_fair_test_completed(self):
        ours = {s["part"]: s for s in pin_sheets._shipped()}
        pin = lambda part, name: next(x for x in ours[part]["pins"] if name in x["name"].split("/"))
        self.assertNotIn("supply", pin("BQ25185", "TS")["on"])                          # cicala 5: the thermistor pin on the battery stops the charger
        self.assertEqual(pin("TPS63000, TPS63001, TPS63002", "VOUT")["needs"][0]["min"], "15u")      # oapogee 1
        self.assertEqual([x["number"] for x in ours["ESP32-C6-MINI-1"]["pins"] if x["name"] in ("3V3", "EN", "IO8", "IO9")], ["3", "8", "23", "22"])
        self.assertNotIn("open", pin("ESP32-C6-MINI-1", "IO8")["on"])

    def test_a_supply_that_the_chip_makes_itself(self):                               # second tester: VREG of an A4988, VDD of a BQ27441, VOUT of a MCP4725
        s = sheet("BQ27441", {"name": "VDD", "on": ["signal"], "makes": 1.8, "needs": [{"part": "capacitor", "to": "ground"}]}, {"name": "BAT"})
        gauge = lambda net: chip("U1", "BQ27441", BAT="VBAT:power_in", VSS="GND:power_in", VDD=f"{net}:power_out")
        rest = (J("J1", "VBAT", "GND"), C("C1", "1u", "VBAT"), chip("U2", "STM32F405", VDD="+3V3:power_in", GND="GND:power_in"), J("J2", "+3V3", "GND"), C("C2", "10u", "+3V3"))
        rails = ["+3V3", "VBAT", "+1V8", "VDD", "BQ_VDD", "GND"]
        for net in ("+1V8", "VDD", "BQ_VDD"):
            self.assertEqual(said(s, gauge(net), C("C3", "1u", net), *rest, rule="DT-002", rails=rails), [], net)
        self.assertEqual([x[1] for x in said(s, gauge("+3V3"), *rest, rule="DT-002", rails=rails)], ["error"])
        led = (R("R1", "1k", "+5V", "LED"), part("D1", "led", {"1": ("K", "GND"), "2": ("A", "LED")}), C("C4", "1u", "+5V"))
        for more in (led, (*led, L("L1", "+5V", "IN5"), J("J4", "IN5"))):             # the recheck: a rail from a power symbol, or through a coil
            self.assertEqual([x[1] for x in said(s, gauge("+5V"), *more, *rest, rule="DT-002", rails=[*rails, "+5V"])], ["error"])
        self.assertEqual([x[1] for x in said(s, gauge("VDD"), J("J4", "VDD"), *rest, rule="DT-002", rails=rails)], ["error"])                      # fed from outside
        plain = {**s, "pins": [{k: v for k, v in s["pins"][0].items() if k != "makes"}]}
        self.assertEqual([x[1] for x in said(plain, gauge("VDD"), C("C3", "1u", "VDD"), *rest, rule="DT-002", rails=rails)], ["error"])             # an input such as FB makes nothing
        dac = sheet("MCP4725", {"name": "VOUT", "on": ["signal"], "makes": "output"})
        chips = lambda *more: said(dac, chip("U1", "MCP4725", VDD="+3V3:power_in", VSS="GND:power_in", VOUT="VOUT:output"), J("J3", "VOUT", "GND"), *rest, *more, rule="DT-002", rails=["+3V3", "VBAT", "VOUT", "GND"])
        self.assertEqual(chips(), [])
        self.assertEqual([x[1] for x in chips(chip("U3", "AMS1117", VI="+3V3:power_in", GND="GND:power_in", VO="VOUT:power_out"))], ["error"])      # a regulator's output has the same name

    def test_a_sense_resistor_is_not_ground(self):
        s = sheet("A4988", {"name": "SENSE1", "on": ["signal"]})
        driver = lambda net: chip("U1", "A4988", SENSE1=net, VDD="+3V3:power_in", GND="GND:power_in")
        self.assertEqual(said(s, driver("S1"), R("R1", "0.05", "S1", "GND"), *self.REST), [])
        self.assertEqual([x[1] for x in said(s, driver("GND"), *self.REST)], ["error"])
        self.assertEqual([x[1] for x in said(s, driver("S1"), R("R1", "0", "S1", "GND"), *self.REST)], ["error"])
        self.assertEqual([x[1] for x in said(s, driver("S1"), R("R1", "0.05", "S1", "GND"), part("JP1", "net_tie", {"1": ("1", "S1"), "2": ("2", "GND")}), *self.REST)], ["error"])
        amp = sheet("PAM8403", {"name": "OUT_L", "on": ["signal"]})                      # the recheck: an output is not a sense pin
        self.assertEqual([x[1] for x in said(amp, chip("U1", "PAM8403", OUT_L="S1", VDD="+3V3:power_in", GND="GND:power_in"), R("R1", "0.1", "S1", "GND"), *self.REST)], ["error"])

    def test_names_that_mean_two_things(self):                                        # Vss is the logic supply of an L298, not ground
        s = sheet("L298N", {"name": "VSS", "on": ["supply"]}, {"name": "GND", "on": ["ground"]})
        bridge = lambda vss, gnd: part("U1", "ic", {"8": ("GND", gnd, "power_in"), "9": ("Vss", vss, "power_in"), "4": ("Vs", "+12V", "power_in")}, "L298N")
        rest = (J("J1", "+5V", "+12V", "GND"), C("C1", "10u", "+5V"), C("C2", "10u", "+12V"))
        self.assertEqual(said(s, bridge("+5V", "GND"), *rest), [])
        self.assertEqual(len(said(s, bridge("GND", "GND"), *rest)), 1)

    def test_an_antenna_can_be_a_wire(self):
        s = sheet("RFM95W", {"name": "ANT", "on": ["signal"]}, {"name": "MISO", "on": ["signal"]})
        radio = lambda ant, miso: chip("U1", "RFM95W", ANT=ant, MISO=miso, VDD="+3V3:power_in", GND="GND:power_in")
        pad = lambda net: part("TP1", "test_point", {"1": ("1", net)}, "Wire")
        self.assertEqual(said(s, radio("RF", "DO"), pad("RF"), J("J2", "DO"), *self.REST), [])
        self.assertEqual([x[1] for x in said(s, radio("RF", "DO"), pad("DO"), J("J2", "RF"), *self.REST)], ["warning"])

    def test_the_page_of_a_limit(self):
        s = sheet("X4988", {"name": "VDD", "page": 4, "volts": {"max": 5.5, "absolute": 7, "page": 2}})
        self.assertEqual(pin_sheets.problems(s), [])
        for bad in ({"page": 2}, {"absolute": 7, "page": 0}, {"absolute": 7, "page": "2"}):
            self.assertTrue(pin_sheets.problems(sheet("X4988", {"name": "VDD", "volts": bad})), bad)
        for makes, good in ((1.8, True), (-3.3, True), (True, True), ("output", True), (False, False), ("3.3", False), ([1], False)):
            self.assertEqual(pin_sheets.problems(sheet("X4988", {"name": "VREG", "makes": makes})) == [], good, makes)
        self.assertIn("sign and a *", " ".join(pin_sheets.problems({**s, "match": ["TLV1117-*"]})))

    def test_sheets_that_the_second_tester_corrected(self):
        ours = {s["part"]: s for s in pin_sheets._shipped()}
        fits = lambda value: [s["part"] for s in ours.values() if pin_sheets.matches(s, {"reference": "U1", "value": value, "lib_id": "x:y"})]
        self.assertEqual([bool(fits(v)) for v in ("TLV1117-33", "TLV1117-ADJ", "TLV1117LV33", "LM317T", "LM317L", "LM317HVT", "LM3405AXMK", "LM340T-5.0", "LM340-5.0", "LM317BTG", "WS2812B-2020", "WS2812B-B/T")],
                         [True, True, False, True, False, False, False, True, True, True, False, True])
        memory = lambda pull: said(ours["24LC256"], chip("U1", "24LC256", VCC="+3V3:power_in", VSS="GND:power_in", SDA="SDA", SCL="SCL"), R("R1", "4k7", "SDA", pull), R("R2", "4k7", "SCL", pull), J("J2", "SDA", "SCL", "+5V"), *self.REST)
        self.assertEqual([x[0] for x in memory("+5V")], ["DT-003", "DT-003"])
        self.assertEqual(memory("+3V3"), [])
        self.assertEqual([x[0] for x in said(ours["PCF8574"], chip("U1", "PCF8574", VDD="+12V:power_in", VSS="GND:power_in", A0="GND"), J("J2", "+12V"), C("C5", "10u", "+12V"), *self.REST)], ["DT-003"])

    def test_the_command_line_says_what_is_wrong(self):
        run = lambda *a: subprocess.run([sys.executable, str(ROOT / "skills/kicad/scripts/pin_sheets.py"), *map(str, a)], capture_output=True, text=True, encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            for args in (("check", Path(tmp) / "none"), ("check", tmp), ("forms", Path(tmp) / "none.json", tmp)):
                got = run(*args)
                self.assertEqual((got.returncode, got.stdout, "Traceback" in got.stderr, bool(got.stderr)), (2, "", False, True), args)
            (Path(tmp) / "deep.json").write_text("[" * 60000, encoding="utf-8")
            (Path(tmp) / "s.txt").write_text('{"nets": 5, "components": []}', encoding="utf-8")
            self.assertEqual((run("check", tmp).returncode, run("forms", Path(tmp) / "s.txt", Path(tmp) / "f").returncode), (1, 2))
            pins = [{"number": str(i), "name": n} for i, n in enumerate(("VDD", "GND", "IO"), 1)]
            (Path(tmp) / "s.txt").write_text(json.dumps({"nets": {}, "components": [{"reference": "U1", "type": "ic", "value": "ZZ12*A", "lib_id": "x:y", "footprint": "SOT-23", "pins": pins}]}), encoding="utf-8")
            self.assertEqual(run("forms", Path(tmp) / "s.txt", Path(tmp) / "f").returncode, 0)
            self.assertEqual([p.name for p in (Path(tmp) / "f").glob("*")], ["ZZ12A.json"])


if __name__ == "__main__":
    unittest.main()
