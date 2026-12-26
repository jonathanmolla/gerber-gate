# Fixes to kicad-happy

What Gerber Gate changed after importing kicad-happy 84dd153, in the order of `gaps.md`. The code is in `skills/`, our tests in `tests/`.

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

## Gaps 18 to 20

| Gap | What changed | Rules | Tests |
|---|---|---|---|
| 18 | KiCad's own check runs when KiCad 8 or newer is installed, on a copy in a temporary folder. Copper that touches other copper, a hole or the edge is an error; a distance under the board's own limit is a warning, one per kind. Its list of open nets corrects ours. Half-holes on the edge, a pad placed twice on one spot and bare copper inside one part are warnings, as they are often meant that way. Without KiCad our own check still finds copper across an unplated hole | KD-000, KD-001, KD-002, HC-001, RT-001 | `test_kicad_drc` |
| 19 | Via in pad, thin signal track and via near the edge: one finding per board and state, with every place in `places`. Comparing two versions of a board still works place by place | VP-001, CC-002, BV-001 | `test_repeats` |
| 20 | A part named U or IC is a connector, diode or LED only with proof from its footprint, part number and pins. Without proof it stays a chip, so no real chip loses its checks | DC-002, VM-001 | `test_not_a_chip` |

Results on the 27 boards of the second set:

| | Before | After |
|---|---|---|
| Errors and warnings | 1079 | 691 |
| False alarms | 34 | 26 |
| Real problems found | 29 | 31 |

The 2 added real problems are OpenFC's +3.3V track and the J15 pad, which both run through USB1's holes. The 12 other KiCad findings are warnings on 5 boards. On OpenFC, the largest board, KiCad's check adds about 20 s.

On the first set (35 copies) KiCad's check added 38 false errors at first: half-holes on the edge of royalblue, pads placed twice on robot and royalblue, bare copper inside parts on openair-max. The three kinds above came from that.

First set now: 655 errors and warnings before, 597 after, and no earlier finding lost.

Each fix had its own Sonnet tester and one recheck (about 370,000 tokens for the three). What the rechecks still found was fixed and has tests of ours, but no second recheck.

Left as it is:

- One short circuit can give up to three KiCad findings (tracks cross, nets touch, solder mask).
- KiCad's silkscreen, library and text remarks are only counted, in `kicad_drc.not_shown`.
- Connectors on a pin header footprint whose value does not say so (`2x5`), and XT60 or Molex parts named U, still count as chips.
- The trust level counts lines, so a board with many joined remarks reads as more certain than before.


## Gap 27: faults from real boards

The faults come from `real-faults.md`: 4 of 17 caught before, 10 of 17 after. The new checks were written with these faults in view, so 10 is not a fair score.

| Check | What is new |
|---|---|
| PO-006 | a chip whose ground pin is on a positive supply; an error when its supply pin is on ground as well |
| XP-002 | USB-C contacts on the wrong nets, by the contact numbers that the USB-C standard fixes |
| PO-001 | a plain capacitor symbol on a polarised (`CP_`) footprint counts as polarised |
| PO-002, PO-003 | diodes and LEDs without pin names: pad 1 of KiCad's own footprints is the cathode. Only for parts known to conduct one way |
| PO-004 | a protection transistor behind a fuse, with its gate straight on ground, or with two gate resistors and a clamp |

On 89 board folders (fixed versions and the older sets included) the new checks added no finding that proved false. One Sonnet tester ran 166 small circuits, then 83 more in the recheck; what it found is fixed and has tests. The last four repairs (gate straight on ground, more diode names, more ground pin names, "NP" without a space) had no second recheck.

Known and left as it is: a chip with its ground pin on one supply and its supply pin on another is taken to float on purpose, so nothing is said.

## Gaps 12, 13, 15 to 17, 25 and 28 to 33

| Gap | What is new |
|---|---|
| 12, 32 | Surge parts such as SMAJ and SMBJ count as protection. ES-001 measures to the connector the part protects: along its signal first, then its supply, through up to two parts in series. A button or potentiometer is no connector. A surge part on another supply does not count for a connector (IO-001) |
| 13 | MK-001, "possible": an area drawn on a solder mask layer uncovers soldered pads of several nets |
| 15 | SW-001 is one information line per regulator, because every switching regulator reaches those bands. It says when the speed is assumed. New speeds from datasheets for AP6320x, TPS4030x, SY8089A, TPS62A0x, LM3671 and LMR516x5 |
| 16 | GR-004 compares the paste with the SMD and BGA pads. Files that do not name their pads give information only |
| 17 | TXS parts are two-way |
| 25 | HC-002: a plated hole as large as its pad |
| 28 | NT-001: one line per board for unused I/O pins, spare outputs and connector contacts. Feedback, enable, reset, boot, supply and similar pins keep their own line |
| 29 | XV-002 and XV-003: the same value written two ways, an added rating, or a number at the end of a footprint name is one information line. Letter case counts (1m, 1M), and so does "not fitted" on one side |
| 30 | DC-002: information for a whole module or display; DC-001, a warning, when each supply of a large part has a capacitor inside its outline; tubes and drawings are skipped |
| 31 | RS-001 "Possible", one line per chip: supply pins with only their own capacitors, when their names are numbered pairs or state less than 2 V. The chip may make those supplies itself. Plain or higher ones (VDD, VDD_3V3) stay errors |
| 33 | IO-001, no filter near a connector: a warning, not an error, and one line per board |

| Errors and warnings | Before | After |
|---|---|---|
| First set (18 boards, 17 copies with a planted mistake) | 494 | 412 |
| Second set (27 boards) | 542 | 464 |
| Learning boards (15) | 398 | 264 |

All 31 real problems in the second set are still found, and so are the planted mistakes found before. The "before" of the learning boards is from before gap 27. The faults from real boards give the same result as after gap 27.

Two Sonnet testers ran about 830 made-up cases, then about 150 new ones in one recheck each. What they found is repaired and tested, but the repairs made after the recheck were not rechecked by them. Left as it is:

- MK-001 does not see thick lines on the mask, a strip that misses the pad centres, or pads without paste.
- A display or relay module on SMD pads whose name is not known stays an error (DC-002).
- A power connector behind a fuse can get the "no filter" remark, as information, although a surge part sits behind the fuse.
- Hiding the joined NT-001 line for one part hides it for all parts. Nothing in the skill does that today.

## Gaps 14, 21 to 24 and 26

| Gap | What changed | Rules | Tests |
|---|---|---|---|
| 22 | No built-in manufacturer limits. Only `fab_limits` in `.kicad-happy.json` count; without them one note lists the board's smallest sizes. An IPC class that nobody named gives a note | DFM-001, DFM-002 | `test_fab_limits` |
| 24 | Parts marked "exclude from board", logos beside the board and half-holes are notes. For each pair of grounds it says what joins them: one joint, a shield or isolation is a note; none, a ring, or isolation that is bridged is a warning | XV-001, PM-002, GP-005 | `test_deliberate_choices` |
| 26 | A supply is followed through fuses, coils, diodes, transistors and jumpers to where it comes in. "Possible" when only a small header reaches a 3.3 V supply on a board powered elsewhere | RS-001 | `test_supply_source` |
| 23 | Selector switches, links to a supply pin, other chips and timing pins can hold a pin. A push button cannot | PU-001 | `test_pull_ups` |
| 14 | A clock that goes to the connector, also through two series parts, is no longer blamed on it | CK-003 | `test_fast_nets` |
| 21 | Only the length without a plane counts, against how fast the signal is. DDR, PCIe, HDMI, SuperSpeed and antenna lines are recognised and judged more strictly | GP-001 | `test_fast_nets` |

Results on the 27 boards of the second set:

| | Before | After |
|---|---|---|
| Errors and warnings | 691 | 542 |
| Known false alarms | 26 | 0 |
| Real problems found | 31 | 31 |

First set: 597 errors and warnings before, 494 after. Every planted mistake that was found before is still found.

The false alarms were found on these same boards, so 0 says nothing about a new board. 509 of the 542 are remarks judged by group.

Three Sonnet testers and one recheck (about 530,000 tokens) found about 40 problems in the first versions. What the recheck found was repaired and has our own tests, but no second recheck.

Left as it is: an output connector behind a fuse or shunt counts as a way in for a supply; a ground called GND_USB that only a capacitor and 1 Mohm tie to GND is a warning.

## Limits we chose

- GP-001: a gap matters from a sixth of the distance that the signal's edge spans, at 5.6 ps/mm: 9 mm for USB, SPI and clocks, 1.2 mm for the very fast ones; half of it is a warning. The sixth is a common rule of thumb and our choice. Edge times: 300 ps (USB-IF, USB 2.0 Electrical Compliance Test Specification v1.08) and 42.5 ps (Diodes, HDMI 2.0 compliance report of the PI3HDX1204B1), both read from search results.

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
| `test_emc_usb_connectors`, `test_unfitted_readers` | a missing filter is a warning now, not an error |
| `test_spice_input_root`, `test_what_if_cli_modes` | removed: they test parts that were not imported |

## Sources of part figures

Read from the makers' datasheets through search results, not all opened as PDF: TPS54620 0.8 V, TPS54622 0.6 V (EP version), TPS54821 0.6 V, TPS54331 0.8 V (SLVS839), TPS62130 0.8 V, TLV62569 0.6 V, MP1584 0.8 V (Rev. 1.1), MT3608 0.6 V, SY8089 0.6 V, RT8059 0.6 V (DS8059-06), AP63203 3.3 V and AP63205 5.0 V. EN may float on TPS54331 ("Float this pin to enable"), MP1584 (1 µA pull-up) and XL6009 ("Floating is default high").

Switching speeds, from datasheet text in search results: AP63200 and AP63201 500 kHz, AP63203 and AP63205 1.1 MHz (Diodes DS41326 Rev. 3-2); TPS40303 300 kHz, TPS40304 600 kHz, TPS40305 1.2 MHz (TI SLUS964D); SY8089A 1 MHz (Silergy AN_SY8089A), SY8089A1 1.5 MHz (Silergy product page, given as the minimum); TPS62A06 2.2 MHz (TI SLUSET0A); TPS62A01 and TPS62A02 2.4 MHz (TI SLUSEG9E); LM3671 2 MHz (TI SNVS294S); LMR51625 and LMR51635 400 kHz as X version and 1.1 MHz as Y version (TI SLUSF64B).
