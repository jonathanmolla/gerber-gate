# Fixes to kicad-happy

What Gerber Gate changed after importing kicad-happy 84dd153, in the order of `gaps.md`. The code is in `gerber-gate/skills`, our tests in `gerber-gate/tests`.

## Result

Errors and warnings only.

| Boards | Before | After |
|---|---|---|
| servo-hub | 16 | 3 |
| robot-motor | 76 | 32 |
| STM32H753 | 136 | 81 |
| **All three** | **228** | **116** |
| 15 KiCad demo boards | 1213 | 371 |

On the three boards, whose findings were judged one by one or by group (`judged.md`):

- Known false alarms: 64 before, 16 after. The 16 are RS-001 (3), UC-001 and UC-002 (2), SW-001 (2), ES-001 (4), CK-003 (2), CG-AUD, IO-002 and TV-001 (3): gaps 12, 14 and 15, and some without a number.
- All 5 real findings are still reported. Added: both motor drivers on robot-motor without their supply capacitor (a real fault it had missed), and the USB sockets J1 and J2 on STM32H753 with copper 0.45 mm from the edge where the board's rule is 0.5 mm. KiCad's DRC reports the same four connectors.
- New findings on the 15 demo boards were read, but not all were judged.

All 12 valid planted mistakes are now errors or warnings; before, 2 were.

## The fixes

| Gap | What changed | Rules | Tests |
|---|---|---|---|
| 1 | Polarised capacitors, diodes, zeners, LEDs and protection transistors the wrong way round; symbol and footprint that disagree on pin 1; swapped I2C, UART, SPI and flash signals | PO-001 to PO-005, XP-001 | `test_backwards_parts` |
| 2 | The voltage that the two resistors set is compared with the voltage in the supply's name | RV-001 | `test_output_voltage` |
| 3 | A supply capacitor must go to ground. Names such as `C_A_5` and `CIN` count, unfitted parts do not. A second supply without one is reported, and a linear regulator's output | DC-002, DC-010 | `test_supply_capacitors` |
| 4 | Only nets whose own name or pin says that they are fast can be an error or warning; all others are listed in one information finding | GP-001, RP-001 | `test_fast_nets` |
| 5 | Copper areas are joined by their exact shapes | RT-001 | `test_copper_joins` |
| 6, 7 | Pull-ups are seen behind series parts. "Possible" when the other board or a processor may supply them. More pin names, sensors named for SPI, clock chips, DS18B20 | PU-001, PR-001 | `test_pull_ups` |
| 8 | Missing bootstrap capacitor, missing charge-pump capacitor, crystal capacitors that differ three times or load the crystal with more than 33 pF | HP-001 to HP-003 | `test_helper_parts` |
| 9 | Charge-pump pins need no path to a supply | PP-001 | `test_helper_parts` |
| 10 | Connectors, switches, marks and logos may sit at the edge or hang over it. Their copper must keep the board's own distance | PM-002 | `test_edge_and_paperwork` |
| 11 | Missing part numbers, datasheets, fiducials and test points are information. `05-datasheets` and similar folders are found | DS-001, DS-002, SS-001, SS-002, FD-001, TE-001 | `test_edge_and_paperwork` |

## Limits we chose

- HP-002's 33 pF is our choice, not a datasheet figure. Most crystals ask for 6 to 20 pF, so the finding says "Possible" and sends the reader to the crystal's datasheet.
- DC-010 and DC-002 keep kicad-happy's 10 mm.

## How it was checked

- 35 board copies (18 boards, 17 with a planted mistake) before and after each fix.
- RT-001 against KiCad's DRC: no difference on 14 finished boards and on 12 copies with cut tracks (75 broken nets).
- A new Sonnet tester per fix or pair of related fixes, about 600 small circuits and 690 net names, then one recheck of about 430 cases. Most of what they found was fixed and tested; the main exceptions are below.

## Known and left as it is

- Output voltage: a resistor between divider and FB, or in series in the lower leg; inverting circuits; a filter or switch after the coil.
- Polarity: LED used as a light sensor; negative zener reference on a supply with an unusual name.
- Supply capacitors are counted per supply, not per pin, on chips with many supply pins.
- Switching nodes (SW, LX) are not in the fast-net list.
- A right-angle LED or a relay over the edge is still an error.
- Missing capacitors on a MAX3232's VS+ and VS-, a trimmer that cannot reach the named voltage, and TPS62133 (fixed 5 V) are not reported.
- MCU to a display header without pull-ups is not reported.

## Upstream tests changed on purpose

| Test | Why |
|---|---|
| `test_emc_zero_ground_vias` | a net called SIG is information now |
| `test_pu001_regulator_rail` | the text says "Possible" |
| `test_pullup_bridged_jumper`, `test_unfitted_checks` | one finding per bus, not two; an output nobody reads is information |
| `test_pu001_pin_names` | an LED on a STAT pin needs no pull-up |
| `test_regulator_suffix` | TPS54331 is now a known part, so the test uses an unknown one |
| `test_emc_missing_decoupling` | USBLC6 stood for "some chip"; it now needs no capacitor, so the test uses LM358 |
| `test_pcb_pm002_outline` | a connector may overhang |
| `test_spice_input_root`, `test_what_if_cli_modes` | removed: they test parts that were not imported |

## Sources of part figures

Read from the makers' datasheets through search results, not all opened as PDF: TPS54620 0.8 V, TPS54622 0.6 V (EP version), TPS54821 0.6 V, TPS54331 0.8 V (SLVS839), TPS62130 0.8 V, TLV62569 0.6 V, MP1584 0.8 V (Rev. 1.1), MT3608 0.6 V, SY8089 0.6 V, RT8059 0.6 V (DS8059-06), AP63203 3.3 V and AP63205 5.0 V. EN may float on TPS54331 ("Float this pin to enable"), MP1584 (1 µA pull-up) and XL6009 ("Floating is default high").
