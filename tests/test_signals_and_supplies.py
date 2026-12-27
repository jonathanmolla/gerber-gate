"""Gaps 67 and 68: signals that are named like a supply (RS-001), and pins that have no logic level (VM-001)."""
import unittest

from circuit import C, J, R, chip, circuit
from repeats import by_place, join_lists
from signal_detectors import audit_rail_sources
from validation_detectors import validate_voltage_levels

RAILS = {"GND", "+3V3", "+5V", "+12V"}


def sources(*parts, rails=()):
    ctx = circuit(*parts, rails=RAILS | set(rails))
    return {f["nets"][0]: f["severity"] for f in audit_rail_sources(ctx) if f["rule_id"] == "RS-001"}


def crossings(*parts):
    return [f for f in validate_voltage_levels(circuit(*parts, rails=RAILS)) if f["rule_id"] == "VM-001"]


class NamedLikeASupply(unittest.TestCase):
    MCU = dict(VDD="+3V3:power_in", GND="GND:power_in")

    def test_a_signal_is_information(self):                                         # bldc PWR_HOLD, jfox +3V3_IMU1_FLG, cluster PWR_FLT
        for net in ("PWR_HOLD", "+3V3_IMU_FLG", "PWR_FLT"):
            got = sources(J("J1", "+3V3", "GND"), chip("U1", "STM32F405", **self.MCU, PB9=net + ":bidirectional"), R("R3", "10k", net, "X"), rails=[net])
            self.assertEqual(got.get(net), "info", net)

    def test_a_supply_stays_a_warning(self):
        for pin, kind in (("VDD", "power_in"), ("VCC", "passive"), ("VIN", "input"), ("VBAT", "bidirectional")):
            got = sources(J("J1", "+3V3", "GND"), chip("U1", "SENSOR", GND="GND:power_in", **{pin: f"VDD_IO:{kind}"}), rails=["VDD_IO"])
            self.assertEqual(got.get("VDD_IO"), "warning", pin)
        got = sources(J("J1", "+3V3", "GND"), chip("U1", "SENSOR", GND="GND:power_in", A="VDD_IO:passive"), C("C1", "100nF", "VDD_IO"), rails=["VDD_IO"])
        self.assertEqual(got.get("VDD_IO"), "warning")


class NoLogicLevel(unittest.TestCase):
    MCU = dict(VDD="+3V3:power_in", GND="GND:power_in")

    def test_a_bridge_and_its_current_sensor(self):                                 # bldc
        self.assertEqual(crossings(chip("U4", "LM5109BMA", VDD="+12V:power_in", VSS="GND:power_in", HS="SW_A:passive"),
                                   chip("U5", "INA240A2D", VS="+3V3:power_in", GND="GND:power_in", more={"+": "SW_A:input", "-": "PH_A:input"})), [])

    def test_led_driver_sinks(self):                                                # qssc
        self.assertEqual(crossings(chip("U1", "TLC5947", VCC="+3V3:power_in", GND="GND:power_in", OUT0="CAT0:passive"),
                                   chip("U2", "LEDARRAY", VCC="+12V:power_in", GND="GND:power_in", K0="CAT0:passive")), [])

    def test_a_real_crossing_stays(self):
        five = chip("U1", "74HCT541", VCC="+5V:power_in", GND="GND:power_in", Y0="D0:output")
        got = crossings(five, chip("U2", "STM32F405", **self.MCU, PA0="D0:input"))
        self.assertEqual([(f["severity"], f["nets"]) for f in got], [("error", ["D0"])])
        # a pin that is only called SW1 or IN on an ordinary part of the same kind
        got = crossings(five, chip("U2", "STM32F405", **self.MCU, IN="D0:input"))
        self.assertEqual(len(got), 1)

    def test_a_bus_is_one_line(self):                                               # picothing: 19
        n = 8
        parts = [chip("U1", "74HCT541", VCC="+5V:power_in", GND="GND:power_in", more={f"Y{i}": f"D{i}:output" for i in range(n)}),
                 chip("U2", "STM32F405", **self.MCU, more={f"PA{i}": f"D{i}:input" for i in range(n)})]
        got = crossings(*parts)
        self.assertEqual(len(got), n)
        join_lists(got)
        self.assertEqual([(f["count"], f["severity"]) for f in got], [(n, "error")])
        self.assertIn("8 signals join 5.0 V and 3.3 V parts", got[0]["summary"])
        self.assertEqual(sorted(got[0]["nets"]), [f"D{i}" for i in range(n)])
        self.assertEqual(sorted(got[0]["components"]), ["U1", "U2"])


def line(rule, text, part="U1", net="N", severity="warning"):
    return {"detector": "x", "rule_id": rule, "severity": severity, "category": "c", "confidence": "heuristic", "evidence_source": "topology", "summary": text,
            "description": text + ".", "components": [part], "nets": [net], "pins": [], "recommendation": f"Look at {part}."}


class JoinedLines(unittest.TestCase):
    def test_every_part_stays_in_the_line(self):                                    # devhub: 15 chips, echoguard: 8
        for rule, text, says in (("DC-002", "No decoupling cap found near {}", "4 chips have no supply capacitor near them: U0, U1, U2, U3"),
                                 ("CG-AUD", "Connector {} has no ground pins (8 pins)", "4 connectors have no ground pin: U0, U1, U2, U3"),
                                 ("SJ-DET", "{} (SolderJumper_2_Open) \u2014 open by default, between A \u2194 B", "4 solder jumpers are open as the board is made: U0, U1, U2, U3"),
                                 ("TV-001", "Thermal vias: {} none (0/5 min)", "4 parts have few vias under their heat pad: U0, U1, U2, U3"),
                                 ("PU-001", "{} pin INT (INT) missing pull-up resistor", "4 pins have no pull-up resistor: U0 INT, U1 INT, U2 INT, U3 INT"),
                                 ("PU-001", "Possible: {} pin INT (INT) has no pull-up resistor on this board", "Possible: 4 pins have no pull-up resistor: U0 INT, U1 INT, U2 INT, U3 INT")):
            rows = [line(rule, text.format(f"U{i}"), f"U{i}", f"N{i}") for i in range(4)]
            before = [dict(r) for r in rows]
            join_lists(rows)
            self.assertEqual([r["summary"] for r in rows], [says])
            self.assertEqual(rows[0]["components"], ["U0", "U1", "U2", "U3"])
            self.assertEqual([p["summary"] for p in by_place(rows)], [r["summary"] for r in before])

    def test_few_stay_as_they_are(self):
        rows = [line("DC-002", f"No decoupling cap found near U{i}", f"U{i}") for i in range(2)]
        join_lists(rows)
        self.assertEqual(len(rows), 2)

    def test_different_things_are_not_mixed(self):
        rows = ([line("PU-001", f"U{i} pin BOOT0 (B) missing pull-down resistor", f"U{i}") for i in range(4)] + [line("PU-001", f"U{i} pin SDA (S) missing pull-up resistor", f"U{i}") for i in range(4)]
                + [line("DC-002", f"No decoupling cap found near U{i}", f"U{i}", severity=s) for i in range(3) for s in ("error", "warning")])
        join_lists(rows)
        self.assertEqual(sorted((r["rule_id"], r["severity"], r["count"]) for r in rows), [("DC-002", "error", 3), ("DC-002", "warning", 3), ("PU-001", "warning", 4), ("PU-001", "warning", 4)])
        self.assertEqual(len({r["detection_id"] for r in rows}), 4)

    def test_long_sheet_names_are_left_out(self):
        rows = [line("VM-001", f"Net /d534eede-17f0-43ad-81f3-32646e52a781/D{i}: 5.0V / 3.3V domain crossing without level shifter", net=f"/d534eede-17f0-43ad-81f3-32646e52a781/D{i}") for i in range(4)]
        join_lists(rows)
        self.assertEqual(rows[0]["summary"], "4 signals join 5.0 V and 3.3 V parts without a level shifter: D0, D1, D2, D3")


if __name__ == "__main__":
    unittest.main()
