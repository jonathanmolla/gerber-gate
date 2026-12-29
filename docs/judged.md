# Judged findings: the open source engine 84dd153, errors and warnings only

- **Real**: worth fixing or knowing. **False**: the statement is wrong, or the danger it names cannot apply to that net or part.
- **Judgement**: true or arguable, but harmless, a matter of assembly or EMC taste, or paperwork.
- **Not settled**: needs a datasheet figure that was not found.

| Board | Judged | Real | False | Judgement | Not settled |
|---|---|---|---|---|---|
| servo-hub | 16 | 0 | 2 | 14 | 0 |
| robot-motor | 76 | 3 | 14 | 59 | 0 |
| STM32H753 | 136 (32 errors, 104 warnings) | 2 | 48 | 83 | 3 |
| **All** | **228** | **5** | **64** | **156** | **3** |

Not judged: the 529 info findings (37, 125, 367). STM32H753 warnings were judged by group, not one by one. Judgement groups were not each measured again.

"KiCad" below means KiCad 10.0.3's netlist, ERC or DRC. Repeat the checks with `study/net.py`, `pads.py` and `cover.py`.

## servo-hub

| Rule | Count | Verdict | Evidence |
|---|---|---|---|
| RT-001 12V not fully routed | 1 | false | KiCad DRC: 0 unconnected |
| PM-002 J1 over the edge | 1 | false | J1 is a horizontal XT30 plug, meant to overhang |
| GP-001 plane gaps, S1 to S8 | 8 | judgement | the gaps exist (`cover.py`: 50 to 84% covered), but these are slow servo control signals |
| PM-002 L1, R2 near the edge | 2 | judgement | 0.55 and 0.62 mm; no DRC error |
| DS-002, FD-001, TE-001, SW-001 | 4 | judgement | paperwork, fiducials, test points, general EMC remark |

## robot-motor

| Rule | Count | Verdict | Evidence |
|---|---|---|---|
| PM-001 J3 over D6 and Q1 | 2 | real | KiCad DRC reports both |
| IO-001 J14 | 1 | real | netlist: no ESD part on the USB data lines |
| PP-001 on CPL, CPH, VCP | 6 | false | charge-pump pins that take only capacitors: DRV8874 datasheet SLVSF66A, pin functions and external components table. C24 to C26 and C7 are fitted |
| RS-001 VBUS, VCC have no source | 2 | false | netlist: power enters at J3 and J12, then passes Q1 |
| UC-001, UC-002 on J14 VBUS | 2 | false | netlist: that pin connects to nothing else |
| RP-001 ADDR_0, ADDR_1 (errors) | 2 | false | fixed address straps set by JP3 and JP4 |
| GP-001 USB_BOOT | 1 | false | a boot strap, treated as high speed because its name contains "USB" |
| SW-001 U3 | 1 | false | assumes 500 kHz; the AP63203 runs at 1.1 MHz (DS41326 rev. 2, features and electrical table) |
| GP-001, other nets | 18 | judgement | gaps exist, but the nets are motor outputs, encoder, serial and enable lines |
| RP-001, other nets | 14 | judgement | slow lines; the board has a full ground layer |
| PM-001, other pairs | 5 | judgement | KiCad agrees they overlap, but each pair is on the same nets: alternative connectors |
| NT-001 | 5 | judgement | true, unused pins; KiCad ERC says the same |
| SJ-DET | 4 | judgement | open jumpers, as designed |
| CK-003, IO-001 J1 and J2, FD-001 | 6 | judgement | true, EMC or assembly taste |
| DS-001, SS-001, TE-001, PM-002, GP-004, ES-002, ML-001 | 7 | judgement | one each; for ES-002, D6 is 10.7 mm from a ground via, but shares a ground pour with J3's plated pad 6.5 mm away |

**Real fault that the open source engine did not report:** motor drivers U1 and U2 have no 0.1 µF capacitor from supply to ground. The datasheet asks for one (SLVSF66A, external components table, CVM1; p. 10 in `references/rules.md`). The nearest supply-to-ground capacitors are 19.6 mm (U1) and 12.4 mm (U2) away. the open source engine counts the charge-pump capacitors C25 and C7 as decoupling.

## STM32H753

| Rule | Count | Verdict | Evidence |
|---|---|---|---|
| PM-002 J5, J6 | 2 | real | KiCad DRC: their copper is 0.13 mm from the edge, the board's own limit is 0.5 mm |
| PR-001 I2C pull-ups missing | 4 | false | netlist: R165 and R151 (2.2 kΩ) sit behind 0 Ω links R3, R6, R49, R50 |
| PU-001 SDA and SCL | 10 | false | same pull-ups |
| PU-001 U21 PG | 1 | false | R66 (10 kΩ) sits behind R71 (33 Ω) |
| PU-001 U10 TXEN | 1 | false | an input driven by the processor (R45) |
| PU-001 U6 INT_DRDY | 1 | false | push-pull by default: LPS25HB datasheet, CTRL_REG3, PP_OD = 0 |
| PU-001 U3 INT, U4 INT1, INT2 | 3 | not settled | output type at power-up not found |
| RT-001 +3V3, USBC_DRP_VBUS | 2 | false | KiCad DRC: 0 unconnected |
| PM-002 J1, J2, J3 | 3 | false | USB-C and RJ45 sockets, meant to overhang |
| PM-002 fiducials, logo | 5 | false | nothing there can be damaged |
| DC-002 U14 | 1 | false | C55 (100 nF) is 2.0 mm from its supply pin |
| GP-001 shield, LEDs, GPIO, supply nets | 7 | false | C114, LED1, LED2, USB_GPIO_INT, USB_GPIO_OUT1, FLASH_PWR, C117: not fast signals |
| RP-001 USB.ID, USB_GPIO_OUT2 | 2 | false | static lines, treated as fast because of "USB" |
| ES-001 D21, D23 to D25 | 4 | false | they protect the buttons SW1 to SW4, not J4 |
| CK-003 on J4, J10 | 2 | false | those clocks end at that connector |
| CG-AUD, IO-002 on J3 | 2 | false | RJ45 socket with built-in magnetics has no signal ground pins |
| TV-001 U17 | 1 | false | a small memory chip with its pad unconnected |
| RS-001 USB_VBUS | 1 | false | a sensing divider (R102, R103), not a supply |
| SW-001 U21 | 1 | false | assumes 500 kHz; the TPS62A06 runs at 2.2 MHz (SLUSET0A) |
| CC-002 narrow tracks | 20 | judgement | 0.125 mm logic tracks |
| GP-001, RP-001, CK-001, CK-003, others | 11, 10, 10, 4 | judgement | EMC remarks, not measured one by one |
| VP-001 | 11 | judgement | six test points, three under a battery contact, two thermal pads |
| PM-002, others | 9 | judgement | LEDs, resistors, spacers, C35 |
| DFM-001 | 3 | judgement | depends on the maker |
| TV-001 U10, U15; DS-002, TE-001, SK-001 | 5 | judgement | one each |
