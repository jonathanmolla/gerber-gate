"""Backwards parts and swapped signals. Every wrong circuit has a right one beside it that must stay silent."""
import unittest

from circuit import C, D, J, L, LED, R, chip, circuit, part
from gate_checks import run_gate_checks


def found(*parts):          # the circuits leave out parts that the pin sheets (DT) ask for
    return [(f["rule_id"], f["components"][0], f["severity"]) for f in run_gate_checks(circuit(*parts)) if f["rule_id"] not in ("HP-006", "HP-008", "PN-002") and not f["rule_id"].startswith("DT-")]


POLAR = dict(lib="Device:C_Polarized", footprint="Capacitor_SMD:CP_Elec_5x5.3")
MCU = chip("U9", "MCU", VDD="+3V3:power_in", PA0="SIG", PA1="SIG2")


def fet(ref, d, g, s, value, **more):
    return part(ref, "transistor", {"1": ("G", g), "2": ("S", s), "3": ("D", d)}, value, **more)


class Case(unittest.TestCase):
    def silent(self, *parts):
        self.assertEqual(found(*parts), [])

    def flagged(self, rule, ref, *parts, severity=None):
        got = found(*parts)
        self.assertEqual([g[:2] for g in got], [(rule, ref)])
        if severity:
            self.assertEqual(got[0][2], severity)


class Capacitors(Case):
    def test_right_way(self):
        self.silent(C("C1", "10uF", "+5V", **POLAR))
        self.silent(C("C1", "10uF", "GND", "-12V", **POLAR))
        self.silent(C("C1", "10uF", "+12V", "+5V", **POLAR))

    def test_backwards(self):
        self.flagged("PO-001", "C1", C("C1", "10uF", "GND", "+5V", **POLAR), severity="error")
        self.flagged("PO-001", "C1", C("C1", "10uF", "-12V", "GND", **POLAR))
        self.flagged("PO-001", "C1", C("C1", "10uF", "+5V", "+12V", **POLAR))

    def test_plain_symbol_on_a_polarised_footprint(self):
        self.flagged("PO-001", "C1", C("C1", "10uF", "GND", "+5V", lib="Device:C", footprint="Capacitor_THT:CP_Radial_D5.0mm_P2.00mm"))

    def test_named_pins_win_over_numbers(self):
        self.silent(part("C1", "capacitor", {"1": ("-", "GND"), "2": ("+", "+5V")}, "10uF", lib="x:CAP_POL"))

    def test_without_polarity_or_evidence(self):
        self.silent(C("C1", "10uF", "GND", "+5V", lib="Device:C", footprint="Capacitor_SMD:C_0805"))
        self.silent(C("C1", "10uF", "GND", "+5V", lib="Device:C_Unpolarized"))
        self.silent(C("C1", "10uF", "AUDIO_OUT", "GND", **POLAR), C("C2", "10uF", "SIG", "OUT", **POLAR))
        self.silent(C("C1", "10uF", "GND", "+5V", dnp=True, **{k: v for k, v in POLAR.items()}))


class Leds(Case):
    def test_right_way(self):
        self.silent(LED("D1", "+3V3", "N1"), R("R1", "1k", "N1", "GND"))
        self.silent(LED("D1", "N1", "GND"), R("R1", "1k", "N1", "+3V3"))
        self.silent(LED("D1", "+3V3", "N1"), R("R1", "1k", "N1", "SIG"), MCU)
        self.silent(LED("D1", "N1", "GND"), R("R1", "1k", "N1", "SIG"), MCU)
        self.silent(LED("D1", "+5V", "N1"), R("R1", "1k", "N1", "+3V3"))

    def test_backwards(self):
        self.flagged("PO-003", "D1", LED("D1", "N1", "+3V3"), R("R1", "1k", "N1", "GND"), severity="error")
        self.flagged("PO-003", "D1", LED("D1", "GND", "N1"), R("R1", "1k", "N1", "+3V3"), severity="error")
        self.flagged("PO-003", "D1", LED("D1", "N1", "+3V3"), R("R1", "1k", "N1", "SIG"), MCU, severity="warning")
        self.flagged("PO-003", "D1", LED("D1", "GND", "N1"), R("R1", "1k", "N1", "SIG"), MCU, severity="warning")

    def test_polarity_indicator_and_charlieplexing(self):
        self.silent(LED("D1", "N1", "GND"), LED("D2", "GND", "N1"), R("R1", "1k", "N1", "+12V"))
        self.silent(LED("D1", "SIG", "SIG2"), LED("D2", "SIG2", "SIG"), MCU)

    def test_led_string(self):
        self.silent(LED("D1", "+12V", "N1"), LED("D2", "N1", "N2"), R("R1", "1k", "N2", "GND"))


class Diodes(Case):
    def test_clamps(self):
        self.silent(D("D1", "GND", "+5V", "SMAJ5.0A"), D("D2", "GND", "SIG", "PESD5V0S1UL"), MCU, D("D3", "SIG", "+3V3", "BAT54"))
        self.flagged("PO-002", "D1", D("D1", "+5V", "GND", "SMAJ5.0A"), severity="error")
        self.flagged("PO-002", "D2", D("D2", "SIG", "GND", "PESD5V0S1UL"), MCU, severity="warning")

    def test_two_way_tvs(self):
        self.silent(D("D1", "+5V", "GND", "SMAJ5.0CA"), D("D2", "SIG", "GND", "SMBJ24CA-TR"), MCU)

    def test_back_to_back_zeners(self):
        self.silent(D("D1", "+12V", "M", "BZX84C12"), D("D2", "GND", "M", "BZX84C12"))
        self.silent(D("D1", "M", "GND", "BZX84C12"), D("D2", "M", "SIG", "BZX84C12"), MCU)

    def test_negative_supply(self):
        self.silent(D("D1", "-12V", "GND", "BZX84C12"), D("D2", "-12V", "GND", "SMAJ12A"))

    def test_gate_zener(self):
        rest = fet("Q1", "VBUS", "G", "VCC", "AO4407"), R("R1", "33k", "G", "GND"), J("J1", "VBUS", "GND")
        self.silent(D("D5", "G", "VCC", "MM1Z12"), *rest)
        self.flagged("PO-002", "D5", D("D5", "VCC", "G", "MM1Z12"), *rest)

    def buck(self, diode):
        return (chip("U1", "LM2596", VIN="+12V:power_in", OUT="SW:output", FB="+5V", GND="GND:power_in"), L("L1", "SW", "+5V"), diode,
                C("C1", "100uF", "+5V"), J("J1", "+12V", "GND"))

    def test_catch_diode(self):
        self.silent(*self.buck(D("D1", "GND", "SW", "SS34")))
        self.flagged("PO-002", "D1", *self.buck(D("D1", "SW", "GND", "SS34")), severity="error")

    def test_boost_diode(self):
        rest = chip("U1", "MT3608", IN="+5V:power_in", SW="SW", FB="FB", GND="GND:power_in"), L("L1", "+5V", "SW"), C("C1", "22uF", "OUT")
        for out in ("+12V", "OUT"):
            self.silent(D("D1", "SW", out, "SS34"), *rest)
            self.flagged("PO-002", "D1", D("D1", out, "SW", "SS34"), *rest, severity="error")

    def test_bridge_driver_diodes(self):
        rest = chip("U1", "L298N", OUT1="M1:output", VS="+12V:power_in"), J("J1", "M1", "M2")
        self.silent(D("D1", "M1", "+12V"), D("D2", "GND", "M1"), *rest)
        self.flagged("PO-002", "D1", D("D1", "+12V", "M1"), *rest)

    def test_module_that_feeds_an_output(self):
        got = found(chip("A1", "ESP32-DevKit", more={"5V": "+5V:power_in"}), D("D1", "+5V", "SERVO_V"), J("J1", "SERVO_V", "GND"))
        self.assertTrue(all(g[2] == "warning" for g in got))

    def test_relay_diode(self):
        rest = part("K1", "relay", {"1": ("~", "+12V"), "2": ("~", "COIL")}), fet("Q1", "COIL", "SIG", "GND", "2N7002"), MCU
        self.silent(D("D1", "COIL", "+12V"), *rest)
        self.flagged("PO-002", "D1", D("D1", "+12V", "COIL"), *rest, severity="error")

    def test_input_diode(self):
        rest = J("J1", "+12V", "GND"), chip("U1", "AMS1117", VI="VIN:power_in", VO="+3V3:power_out", GND="GND:power_in"), C("C1", "10uF", "VIN")
        self.silent(D("D1", "+12V", "VIN", "SS34"), *rest)
        self.flagged("PO-002", "D1", D("D1", "VIN", "+12V", "SS34"), *rest, severity="error")

    def test_two_supplies_joined_by_diodes(self):
        rest = J("J1", "VBUS", "GND"), J("J2", "VBAT", "GND"), chip("U1", "LDO", VIN="VIN:power_in", OUT="+3V3:power_out")
        self.silent(D("D1", "VBUS", "VIN", "SS34"), D("D2", "VBAT", "VIN", "SS34"), *rest)

    def test_diode_around_a_regulator(self):
        self.silent(D("D1", "+5V", "+12V"), chip("U1", "LM7805", VI="+12V:power_in", VO="+5V:power_out"), J("J1", "+12V", "GND"))

    def test_backup_supply(self):
        self.silent(D("D1", "+3V3", "VBAT", "RB521"), chip("U1", "RTC", VBAT="VBAT:power_in"), chip("U2", "LDO", VO="+3V3:power_out"))

    def test_footprint(self):
        a1 = {"1": ("A", "+5V"), "2": ("K", "SIG")}
        fp = "Diode_SMD:D_SOD-123"
        self.flagged("PO-005", "D1", part("D1", "diode", a1, "1N4148W", footprint=fp), MCU, severity="error")
        self.silent(part("D1", "diode", a1, "1N4148W", footprint="My_Parts:D_SOD-123"), MCU)
        self.silent(D("D1", "+5V", "SIG", footprint=fp), MCU)


class Transistors(Case):
    def test_supply_protection(self):
        rest = R("R1", "33k", "G", "GND"), J("J1", "VBUS", "GND"), chip("U1", "LDO", VIN="VCC:power_in")
        self.silent(fet("Q1", "VBUS", "G", "VCC", "AO4407"), *rest)
        self.flagged("PO-004", "Q1", fet("Q1", "VCC", "G", "VBUS", "AO4407"), *rest)

    def test_switched_supply_is_not_protection(self):
        rest = R("R1", "33k", "G", "VBUS"), J("J1", "VBUS", "GND"), chip("U1", "LDO", VIN="VCC:power_in")
        self.silent(fet("Q1", "VCC", "G", "VBUS", "AO3401"), fet("Q2", "G", "SIG", "GND", "2N7002"), MCU, *rest)

    def test_header_on_the_protected_side(self):
        rest = R("R1", "100k", "G", "GND"), J("J2", "VCC", "GND"), chip("U1", "LDO", VIN="VCC:power_in")
        self.silent(fet("Q1", "BATIN", "G", "VCC", "AO3401"), part("TP1", "test_point", {"1": ("1", "BATIN")}), *rest)
        self.silent(fet("Q1", "BATIN", "G", "VCC", "AO3401"), chip("U2", "TP4056", BAT="BATIN:power_out"), *rest)

    def test_battery_power_path(self):
        self.silent(fet("Q1", "VBAT", "VBUS", "VCC", "AO3401"), R("R1", "100k", "VBUS", "GND"), J("J1", "VBUS", "GND"), J("J2", "VBAT", "GND"))

    def test_low_side_switch(self):
        rest = R("R1", "1k", "+12V", "N1"), LED("D1", "N1", "N2"), R("R2", "100", "N2", "OUT"), MCU
        n = dict(lib="Transistor_FET:Q_NMOS_GSD")
        self.silent(fet("Q1", "OUT", "SIG", "GND", "X", **n), *rest)
        load = part("K1", "relay", {"1": ("~", "+12V"), "2": ("~", "OUT")}), D("D2", "OUT", "+12V"), MCU
        self.silent(fet("Q1", "OUT", "SIG", "GND", "X", **n), *load)
        self.flagged("PO-004", "Q1", fet("Q1", "GND", "SIG", "OUT", "X", **n), *load, severity="error")


class Swapped(Case):
    def flash(self, a, b):
        return (chip("U2", "W25Q16", more={"~{CS}": "QSPI_SS", "CLK": "QSPI_CLK", "DI(IO0)": a, "DO(IO1)": b, "IO2": "QSPI_SD2", "IO3": "QSPI_SD3"}),
                chip("U1", "RP2040", QSPI_SS="QSPI_SS", QSPI_SCLK="QSPI_CLK", QSPI_SD0="QSPI_SD0", QSPI_SD1="QSPI_SD1", QSPI_SD2="QSPI_SD2", QSPI_SD3="QSPI_SD3"))

    def test_flash(self):
        self.silent(*self.flash("QSPI_SD0", "QSPI_SD1"))
        self.flagged("XP-001", "U2", *self.flash("QSPI_SD1", "QSPI_SD0"))

    def test_i2c(self):
        ok = chip("U1", "BME280", SDA="SDA", SCL="SCL"), R("R1", "4.7k", "SDA", "+3V3"), R("R2", "4.7k", "SCL", "+3V3")
        self.silent(*ok, chip("U2", "EEPROM", SDA="SDA", SCL="SCL"))
        self.flagged("XP-001", "U2", *ok, chip("U2", "EEPROM", SDA="SCL", SCL="SDA"), severity="error")

    def test_usb_through_resistors(self):
        j = part("J1", "connector", {"2": ("D-", "USB_D-"), "3": ("D+", "USB_D+")})
        r = R("R1", "27", "USB_D+", "A"), R("R2", "27", "USB_D-", "B")
        self.silent(j, *r, chip("U1", "RP2040", USB_DP="A", USB_DM="B"))
        self.flagged("XP-001", "U1", j, *r, chip("U1", "RP2040", USB_DP="B", USB_DM="A"), severity="error")

    def test_spi(self):
        pins = dict(CS="CS:input", SCK="SCK")
        self.silent(chip("U1", "ADC", SDI="SPI_MOSI", SDO="SPI_MISO", **pins))
        self.flagged("XP-001", "U1", chip("U1", "ADC", SDI="SPI_MISO", SDO="SPI_MOSI", **pins), severity="error")

        self.flagged("XP-001", "U1", chip("U1", "MCP3008", Din="SPI_MISO", Dout="SPI_MOSI", **pins), severity="error")
        self.flagged("XP-001", "U1", chip("U1", "bridge", DO="SPI_MOSI", DI="SPI_MISO", CS="CS", SCK="SCK"), severity="warning")

    def test_usb_pin_names(self):
        j = part("J1", "connector", {"2": ("D-", "DM"), "3": ("D+", "DP")})
        for plus, minus in (("UD+", "UD-"), ("IO20/USB_D+", "IO19/USB_D-")):
            self.silent(j, chip("U1", "X", more={plus: "DP", minus: "DM"}))
            self.flagged("XP-001", "U1", j, chip("U1", "X", more={plus: "DM", minus: "DP"}), severity="error")

    def test_can(self):
        self.silent(chip("U1", "SN65HVD230", CANH="CANH", CANL="CANL"))
        self.flagged("XP-001", "U1", chip("U1", "SN65HVD230", CANH="CANL", CANL="CANH"))

    def test_names_that_only_look_alike(self):
        self.silent(chip("U1", "HUB", USBDM_DN1="USB_DP1", DP="DATA_P", TXD="RXD", D0="DB1", D1="DB0"), chip("U2", "MCU", PB6="SDA", PB7="SCL"))


if __name__ == "__main__":
    unittest.main()
