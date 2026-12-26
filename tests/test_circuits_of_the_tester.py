"""Circuits with which an independent tester broke the checks for gaps 46 to 65: right ones that were reported, and faults that slipped through."""
import unittest

from circuit import C, D, J, R, chip, circuit, part
from gate_checks import run_gate_checks


def said(rule, *parts, labels=None):
    ctx = circuit(*parts)
    for net, names in (labels or {}).items():
        ctx.nets[net]["labels"] = [{"type": "global_label", "name": n} for n in names]
    return [(f["severity"], f["components"][0]) for f in run_gate_checks(ctx) if f["rule_id"] == rule]


def mos(ref, value, g, s, d, footprint="", numbers="123", lib="Transistor_FET:X"):
    return part(ref, "transistor", {numbers[0]: ("G", g), numbers[1]: ("S", s), numbers[2]: ("D", d)}, value, lib, footprint)


def bridge(tx="A", rx="B", value="CP2102"):
    return chip("U1", value, TXD=tx, RXD=rx, VDD="+3V3:power_in")


class RightCircuits(unittest.TestCase):
    def test_transceivers_and_modems_whose_txd_is_an_input(self):
        def mcu(tx, rx):
            return chip("U2", "STM32", more={"USART1_TX": tx, "USART1_RX": rx})
        lin = chip("U1", "TJA1021", TXD="A", RXD="B", LIN="LIN", VBAT="+12V:power_in", GND="GND")
        k_line = chip("U1", "L9637D", TX="A", RX="B", K="KL", VS="+12V:power_in", GND="GND")
        microchip = chip("U1", "MCP2021A-500xSN", TXD="A", RXD="B", LBUS="LIN", VBB="+12V:power_in", VSS="GND")
        for u in (lin, k_line, microchip, bridge(value="SARA-R410M")):
            self.assertEqual(said("XP-006", u, mcu("A", "B")), [], u["value"])
            self.assertEqual(len(said("XP-006", u, mcu("B", "A"))), 1, u["value"])
        self.assertEqual(len(said("XP-006", bridge(), mcu("A", "B"))), 1)

    def test_two_names_for_one_signal(self):
        def names(*pair):
            return said("NT-005", R("R1", "1k", "X", "GND"), labels={"X": pair})
        for pair in ("SCK SCLK", "CS NSS", "ESP_TX GPS_RX", "MCU_TXD USB_RXD", "SPI_SCK SD_CLK", "SPI_MOSI SD_CMD", "I2S_BCLK BCK", "SPI_SCK LCD_SCLK", "LED_DATA WS2812_DIN", "SERVO PWM1",
                     "USB_DM USB_DN", "SD_CS SD_SS", "CS_SD SPI_CS", "SPI_DATA LED_DIN", "LED1 STATUS", "DIO1 IRQ_LORA", "DS18B20_DQ ONEWIRE"):
            self.assertEqual(names(*pair.split()), [], pair)
        for pair in ("UART1_TX UART1_RX", "SDA SCL", "SPI_MOSI SPI_MISO", "SPI_SCLK SPI_CS", "USB_DP USB_DN", "USB_MUX_SEL XMOS_USB_DP", "HVN LO_N",
                     "CS_SD CS_LCD", "MOTOR_EN LCD_RESET", "LED_RED LED_GREEN", "BTN_UP BTN_DOWN", "INT_ACCEL INT_GYRO", "DATA_LED DATA_SENSOR", "TX RX", "TX1 RX1"):
            self.assertEqual(len(names(*pair.split())), 1, pair)
        self.assertEqual([names(*p.split())[0][0] for p in ("TX RX", "TXD RXD", "UART1_TX UART1_RX")], ["warning", "warning", "error"])

    def test_a_junction_fet_as_a_current_source(self):
        load = R("R1", "1k", "S", "GND"), J("J1", "+12V", "GND")
        self.assertEqual(said("NT-004", mos("Q1", "J201", "S", "S", "+12V"), *load), [])
        self.assertEqual(said("NT-004", mos("Q1", "LND150", "S", "S", "+12V"), *load), [])
        self.assertEqual(said("NT-004", mos("Q1", "BSS138", "S", "S", "+12V"), *load), [("error", "Q1")])

    def test_an_igbt_that_never_turns_on(self):
        def board(gate):
            return said("NT-004", part("Q1", "transistor", {"1": ("G", gate), "2": ("C", "+12V"), "3": ("E", "S")}, "IRG4PC40", "x:IGBT"), R("R1", "1k", "S", "GND"), J("J1", "+12V", "GND", gate))
        self.assertEqual(board("S"), [("error", "Q1")])
        self.assertEqual(board("DRIVE"), [])

    def test_a_link_is_meant(self):
        self.assertEqual(said("NT-004", R("R1", "LINK", "A", "A")), [])
        self.assertEqual(said("NT-004", R("R1", "10k", "A", "A")), [("error", "R1")])

    def test_ready_modules_bring_their_capacitors(self):
        for value in ("HC-SR04", "SSD1306_OLED", "HC-05", "DFPlayer Mini", "Pololu A4988", "ProMicro", "DHT22"):
            self.assertEqual(said("HP-008", chip("U1", value, VCC="+5V:power_in", GND="GND:power_in", A="A"), J("J1", "+5V", "GND")), [], value)
        bare = {**chip("U1", "ESP32-S3-WROOM-1", VDD="+3V3:power_in", GND="GND:power_in", IO4="A"), "footprint": "RF_Module:ESP32-S3-WROOM-1"}
        self.assertEqual(said("HP-008", bare), [("warning", "U1")])
        boost = {**chip("U1", "TPS61040", VDD="+3V3:power_in", GND="GND:power_in", A="A", B="B"), "description": "Boost converter for LCD bias supply"}
        self.assertEqual(said("HP-008", boost), [("warning", "U1")])

    def test_a_charger_module_has_its_pad(self):
        u = part("U1", "ic", {str(i): (n, f"N{i}") for i, n in enumerate(("IN+", "IN-", "B+", "B-", "OUT+", "OUT-"), 1)}, "TP4056 module", "x:y", "mine:TP4056_Module_TypeC")
        self.assertEqual(said("PN-004", u), [])
        self.assertEqual(said("PN-004", {**u, "value": "TP4056", "footprint": "mine:TypeC_charger"}), [])

    def test_an_enable_on_usb(self):
        def reg(net, *more):
            return said("PW-011", chip("U1", "TPS70933", IN=f"{net}:power_in", EN=f"{net}:input", OUT="+3V3", GND="GND"), C("C1", "1u", net), *more)
        plug = part("J1", "connector", {"1": ("VBUS", "VBUS"), "2": ("GND", "GND")}, "USB_B_Micro", "Connector:USB_B_Micro")
        self.assertEqual(reg("VBUS", plug), [])
        self.assertEqual(reg("USB_VBUS"), [])
        self.assertEqual(len(reg("VBUS", plug, chip("U2", "FUSB302", VBUS="VBUS"))), 1)
        self.assertEqual(len(reg("VBUS", J("J1", "VBUS", "GND"))), 1)                      # the 24 V of a motor driver has the same name
        self.assertEqual(len(reg("+12V")), 1)

    def test_a_logic_chip_on_12_volts_drives_a_mosfet(self):
        def board(supply):
            logic = chip("U1", "CD40106", VDD=f"{supply}:power_in", GND="GND", A1="IN", A2="X", A3="Y", A4="G")
            return said("PW-008", logic, mos("Q1", "IRF540N", "G", "GND", "LOAD"), J("J1", "LOAD", "+12V"))
        self.assertEqual(board("+12V"), [])
        self.assertEqual(len(board("+5V")), 1)
        nano = chip("A1", "Arduino_Nano", VIN="+12V:power_in", D3="G", D4="A", D5="B", D6="C", GND="GND", more={"5V": "+5V:power_out"})
        self.assertEqual(len(said("PW-008", nano, mos("Q1", "IRF540N", "G", "GND", "LOAD"), J("J1", "LOAD", "+12V"))), 1)      # its pins give 5 V, whatever is on VIN

    def test_a_read_only_pin_that_something_else_drives(self):
        led = part("D1", "led", {"1": ("K", "GND"), "2": ("A", "L")}, "red"), R("R2", "1k", "IN34", "L")
        esp = chip("U1", "ESP32-WROOM-32E", IO34="IN34", IO4="X"), R("R9", "1k", "X", "GND")
        self.assertEqual(said("EP-002", *esp, *led), [("error", "U1")])
        self.assertEqual(said("EP-002", *esp, *led, part("K1", "relay", {"1": ("COM", "+3V3"), "2": ("NO", "IN34")}, "G5V")), [])
        self.assertEqual(said("EP-002", *esp, *led, D("D2", "PIR", "IN34"), J("J1", "PIR", "GND")), [])
        self.assertEqual(said("EP-002", *esp, part("D1", "led", {"1": ("K", "GND"), "2": ("A", "IN34")}, "BPW34 photodiode"), R("R2", "100k", "IN34", "+3V3")), [])

    def test_a_push_button_at_a_soft_power_switch(self):
        def soft(*more):
            return said("PW-004", chip("U1", "STM6601", VCC="+3V3:power_in", OUT="EN1", SW="PB", GND="GND"), *more)
        self.assertEqual(soft(part("SW1", "switch", {"1": ("1", "PB"), "2": ("2", "GND")}, "SW_Push")), [])

    def test_the_booster_of_a_linear_regulator(self):
        q = part("Q1", "transistor", {"1": ("B", "REGIN"), "2": ("E", "EMIT"), "3": ("C", "+5V")}, "BD140 PNP", "x:PNP")
        u = chip("U1", "LM7805", IN="REGIN:power_in", GND="GND:power_in", OUT="+5V:power_out")
        self.assertEqual(said("PO-007", q, u, R("R2", "0.6", "+12V", "EMIT"), D("D1", "EMIT", "REGIN")), [])

    def test_pads_in_a_grid(self):
        grid = part("U1", "ic", {"A1": ("VDD", "+3V3"), "A2": ("GND", "GND"), "B1": ("SDA", "S"), "B2": ("SCL", "C")}, "X", "x:y", "Package_LGA:LGA-4_1.0x1.0mm_Layout2x2")
        self.assertEqual(said("PN-005", grid), [])


    def test_kicad_footprints_whose_pads_are_numbered_higher(self):
        opto = part("U1", "ic", {"1": ("A", "DRV"), "3": ("C", "GND"), "4": ("E", "G2"), "6": ("C", "OUT")}, "TLP185", "Isolator:TLP185", "Package_SO:SOIC-4_4.55x3.7mm_P2.54mm")
        array = part("U2", "ic", {str(i): (f"IO{i}", f"L{i}" if i < 17 else "GND") for i in range(1, 18)}, "TPD8F003", "Power_Protection:TPD8F003", "Package_SON:WSON-16_3.3x1.35_P0.4mm")
        self.assertEqual(said("PN-004", opto), [])
        self.assertEqual(said("PN-004", array), [])


class FaultsThatSlippedThrough(unittest.TestCase):
    def test_serial_ports_of_chips_that_have_can_as_well(self):
        def mcu(ref, tx, rx, n):
            return chip(ref, "MCU", more={"USART1_TX": tx, "USART1_RX": rx, "PD1/CAN_TX": f"C{n}", "PD0/CAN_RX": f"D{n}"})
        self.assertEqual(len(said("XP-006", mcu("U1", "A", "B", 1), mcu("U2", "A", "B", 2))), 1)
        self.assertEqual(said("XP-006", mcu("U1", "A", "B", 1), mcu("U2", "B", "A", 2)), [])

    def test_bare_esp32_chips(self):
        for value in ("ESP32-D0WD-V3", "ESP32-D0WDQ6", "ESP32-U4WDH", "ESP32-S0WD"):
            self.assertEqual(said("EP-003", chip("U1", value, IO0="B", IO4="X"), R("R1", "10k", "B", "GND"), R("R2", "1k", "X", "GND")), [("error", "U1")], value)
        self.assertEqual(said("EP-003", chip("U1", "ESP32-C3-WROOM-02", IO0="B", IO4="X"), R("R1", "10k", "B", "GND"), R("R2", "1k", "X", "GND")), [])

    def test_memory_pins_under_their_old_names(self):
        led = part("D1", "led", {"1": ("K", "GND"), "2": ("A", "L")}, "red")
        self.assertEqual(len(said("EP-001", chip("U1", "ESP32-WROOM-32", more={"SHD/SD2": "L", "SWP/SD3": "M"}), led, R("R1", "1k", "M", "GND"))), 1)
        self.assertEqual(said("EP-001", chip("U1", "ESP32-WROOM-32", more={"SHD/SD2": "L", "SWP/SD3": "M"}), J("J1", "L", "M")), [])

    def test_can_transceivers(self):
        def board(a, b):
            return (said("XP-006", chip("U1", "SN65HVD230", D=a, R=b, CANH="H", CANL="L", VCC="+3V3:power_in"), chip("U2", "MCU", TXD="A", RXD="B")),
                    said("XP-006", chip("U1", "MCP2551", TXD=a, RXD=b, CANH="H", CANL="L", VDD="+5V:power_in"), chip("U2", "STM32F103", more={"PA12/CAN_TX": "A", "PA11/CAN_RX": "B"})))
        self.assertEqual(board("A", "B"), ([], []))
        self.assertEqual([len(x) for x in board("B", "A")], [1, 1])

    def test_load_sharing_with_a_gate_resistor(self):
        def board(s, d):
            return said("PO-007", mos("Q1", "AO3401A P-channel", "G", s, d, lib="Device:Q_PMOS"), R("R1", "1k", "VBUS", "G"), R("R2", "100k", "G", "GND"), D("D1", "VBUS", "VSYS", "SS14"), J("J1", "VBUS", "GND"), J("J2", "VBAT", "GND"))
        self.assertEqual(board("VSYS", "VBAT"), [])
        self.assertEqual(board("VBAT", "VSYS"), [("error", "Q1")])

    def test_reverse_protection_with_the_usual_gate_parts(self):
        parts = (mos("Q1", "AO3401A P-channel", "G", "CELL", "BAT+", lib="Device:Q_PMOS"), J("J1", "BAT+", "GND"), chip("U1", "TP4056", BAT="CELL", VCC="+5V:power_in", GND="GND"))
        self.assertEqual(len(said("PW-010", *parts, R("R1", "100k", "G", "GND"), D("D1", "G", "CELL", "BZX84C8V2"))), 1)
        self.assertEqual(said("PW-010", *parts, R("R1", "100k", "G", "GND"), D("D1", "+5V", "G")), [])                 # the input turns it off

    def test_supersot(self):
        q = part("Q1", "transistor", {"1": ("S", "A"), "2": ("G", "B"), "3": ("D", "C")}, "X", "mine:NMOS", "Package_TO_SOT_SMD:SuperSOT-3")
        self.assertEqual(said("PN-003", q), [("error", "Q1")])

    def test_supply_pins_named_after_their_voltage(self):
        for pin in ("3V3", "VDD3P3", "VCC_3V3", "VDD_IO", "VCC+"):
            self.assertEqual(said("HP-008", chip("U1", "XYZ", GND="GND:power_in", A="A", more={pin: "+3V3:power_in"}), J("J1", "+3V3", "GND")), [("warning", "U1")], pin)


if __name__ == "__main__":
    unittest.main()
