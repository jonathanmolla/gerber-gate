# Fixes to the open source engine

What Gerber Gate changed after importing the open source engine 84dd153, in the order of `gaps.md`. The code is in `skills/`, our tests in `tests/`.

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
| 22 | No built-in manufacturer limits. Only `fab_limits` in the project's settings file count; without them one note lists the board's smallest sizes. An IPC class that nobody named gives a note | DFM-001, DFM-002 | `test_fab_limits` |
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

## Gaps 34 to 45: what the fair test missed

**28 of the 45 faults are caught now, 12 before.** The checks were written with these faults in view, so 28 is not a fair score. The next fair test needs new boards.

| Gap | What is new | Faults it now finds |
|---|---|---|
| 34 | A small sheet letter in front of a reference (`dU1`, `bC10`) no longer hides what the part is | swarm 1 |
| 35 | PN-001: pin numbers against KiCad's own symbol for the same part and package, when KiCad is installed. PN-002: an information line with the pin tables that KiCad's library cannot confirm; SKILL.md tells Claude to compare each with the datasheet | solar 1. PN-002 lists the parts of j48 1, disco 1, drone 1 and vco 1 |
| 35 | XV-005, an error: a wired symbol pin that no pad of the footprint has | disco 2 |
| 36 | XP-004, "possible": I2C or SPI nets on pins whose hardware can only do the opposite role, for STM32 and other parts whose KiCad symbol lists its functions, RP2040 and RP2350. UART is left out, because its names are ambiguous | stripctl 1, condor 2 |
| 37 | PO-002 knows one-way surge diodes under KiCad's symbol with pins A1 and A2 | devhub 1 |
| 38 | PW-001: enable fed by the output it switches on. PW-002: a chip whose supply inputs reach nothing | teacup 1, teacup 2 |
| 39 | HP-004: bootstrap capacitor far too small. HP-005: 470 ohm or more between a gate driver and its transistor. HP-007: a gate divider that leaves less than 0.8 V. RV-001 knows fixed versions of TPS63xxx | gdhb 1, gdhb 2, snips 2, forge 1 |
| 40 | HP-006, one line per board: gates that only a processor pin drives, when they switch a load | fuel 3 |
| 41 | XV-006: pads on another net on the board than in the schematic, recognised by what they join and not by name. XP-003: antenna connector whose shield connects to nothing | s3power 1, rc6m 2 |
| - | XP-005: a surge part whose named nets reach no other part | cm5drone 3 |
| 42 | `VN` and `VN_L` are negative supplies when a `VP` stands beside them | |
| 43 | PP-001: a supply through a diode, a capacitor between two pins of the same chip, "Possible" when the pin's name is not a supply's | |
| 44 | USB: the capacitor behind a fuse, bead or diode counts; a power chip with CC pins of its own handles the port | |
| 45 | Many alike lines of RT-001, PM-001, PM-002, XV-002 to XV-004, RP-002, CK-003 and DC-003, and many open pins of one part, become one line with every place kept in it. An open supply pin keeps its own line | |

| Errors and warnings | Before | After |
|---|---|---|
| 26 boards with known faults, later version | 1022 | 383 |
| Learning boards (25) | 500 | 330 |
| Second set (27) | 452 | 349 |

Most of the drop is joining, not removal: the places are all still there. Apart from the false alarms named above, no line was lost.

On the 80 or so other boards the new checks add 7 lines, and each is true of the files: XP-004 on acidsynth and gem, HP-006 on zereader, XV-006 on openair-max, XV-005 on royalblue54L, the planted transistor in `bad-fet`, found by PN-001 as well, and one clock line.

**Two real faults that the maker never listed**, on rc6m: the mixer LT5560 and the clock chip Si5351A have wrong pin numbers. The datasheets agree with the skill (Linear Technology LT5560, page 2, pin drawing; Silicon Labs Si5351A/B/C-B, page 33, table 20).

KiCad's own schematic parity check agrees with XV-005 and XV-006 on the six boards compared. It lists 199 conflicts on s3power, nearly all renamed nets; XV-006 names the 3 pads that differ.

Still missed, 17 of 45: three pin tables that need a datasheet and AD633 (PN-002 hands them to Claude), connector order against another board (bmu 1, irstrobe 1), send and receive or signal swaps without a fixed rule (picofusion 1, cm5drone 2, vco 2), missing capacitors on some supplies (teacup 4, pami 2, step 2), and what only the design's purpose tells (step 1, step 3, step 4, buchla 1, buchla 2).

One Sonnet tester found 10 mistakes in the new checks and, in the one recheck, 8 more, mostly from the first repairs. All 18 are repaired and have tests of their own; the last 8 repairs were not rechecked by the tester. Left as it is:

- XV-006 reports a two-pin speaker or buzzer that is turned round, because some have a polarity.
- XP-004 says nothing about an RP2040 whose SPI goes only to a plain pin header or to another processor: it may be the slave there.
- HP-006 needs four pins with usual port names (PA1, RB2, GPIO3, IO4, D5) to take a chip for a processor.

## Gaps 46 to 65: what the third test and the written review missed

**65 of the 142 faults of the third test are caught now, 28 before.** The checks were written with these faults in view, so 65 is not a fair score. The next fair test needs new boards.

| Gap | What is new | Faults it now finds |
|---|---|---|
| 46, 58 | NT-002: a part with an end on nothing is a warning, joined into one line when there are many. NT-003: a schematic that connects nothing is said once | tcu 2, capdis 3, bread, mdb, meetinghub |
| 47 | EP-001 to EP-004: ESP32 pins that belong to the memory, can only read, or are held wrong at start-up. EP-004 lists the start-up pins in use, as information | ereader 2 |
| 48 | PN-003: pin order that a transistor's package does not have. PO-007: PNP or P-channel part turned round | timepix 1, cluster 1, ecu 1, lepd2, tpcharge 1. PN-001 also finds giris 1 |
| 49 | NT-004: both ends of a part, or two terminals of a transistor, on one net. NT-005: two unlike signal names on one net | psvr 1, mcuboard, bfdac 1, bfdac 2 |
| 50 | PW-003 to PW-006: power input on ground, switching pin without its coil, coil on the wrong side, charger kept off. PW-001 knows more enable pins | hrvbadge 1, gridnet, digidash 1, midi2ble 1, rover 2, and the second half of puck 1 |
| 51 | XP-006: send and receive not crossed, transceivers included | gamma 1, canbms |
| 52 | HP-008: a supply without any capacitor | hockey 2, tpcharge 3 |
| 53 | PO-002 understands home-made symbols, surge parts called Z1, and a bridge turned round | cupwarm, spf 1, capdis 1 |
| 54 | PN-004: pads that the symbol lacks, such as the pad under a chip; a pin that the footprint has no pad for; the pad of a TP4056 on something other than ground | terror 1, poefan 3, sailb1 2, tpcharge 2 |
| 55 | PR-001: I2C without pull-ups also for chips that are not on the list, by their pin names; "Possible" | amplid 1 |
| 56 | PW-007 to PW-011: known parts outside the limits of their datasheets | rtdm, quad, batbank 1, einkbox 1 |
| 57 | The false wiring faults of the third test | 20 false lines gone, 2 more now say "Possible". No real one was lost |
| 59, 60 | PN-005: lettered pins on numbered pads. PN-006: diode with two pins on three pads | teacup Q1 and Q2; fuel Q4, Q5 and D1; bfdac, 8 diodes. No maker listed them; on fuel the board file confirms that Q4 gets no net |
| 61 | XP-007: order of a Qwiic or STEMMA QT connector | shield U1, U14, U17 |
| 62 to 65 | SKILL.md: five things that reviews skip (the maker's circuit part by part, unused pins, the moment of start-up, the way of the supply, situations outside normal use), and a danger with a condition is a finding | not measured yet |
| - | NT-006, information: names the parts marked "Exclude from board", because most checks skip them (4 of 139 boards) | |

Gaps 62 to 64 have no check of their own: only one board proves each, and a rule made from one board would guess. They are instructions for the review instead.

Still missed: princeton C12 (a capacitor under a home-made symbol between two unnamed nets), start-up pins that EP-004 only lists as information (moray, airhockey, calclock, ereader 3), and values that need the datasheet of a part we have no limit for (sunsprout, einkbox 2).

**A fault that no maker listed**, found on the way: on gridnet the only ground pin of the IP5306 is the pad under it, and the chosen footprint has no such pad. The chip has no ground at all.

One Sonnet tester tried about 200 circuits and found 18 weak spots, no crash: eleven kinds of right circuits that were reported (LIN and K-line transceivers and u-blox modems, two names for one signal such as SCK and SCLK, a junction FET as a current source, ready modules without a capacitor of their own, a TP4056 module, an enable on USB, 12 V logic, a relay contact on a read-only pin, a push button at a soft power switch, a link resistor) and seven faults that slipped through. The raw output of the tests held three more: pads in a grid, the booster transistor of a 7805, and a photodiode. All are repaired, each with a test in `test_circuits_of_the_tester.py`. Not done: PN-003 for three-pin TSOT-23, because no source for its usual pin order was found.

In the one recheck the old points were gone, except one LIN transceiver (MCP2021A). It found nine new spots. Seven were repairs that had gone too far and let a real fault through: `CS_SD` joined with `CS_LCD`, TX joined with RX, VBUS as a 24 V motor supply, a module fed through VIN, a chip with both UART and CAN pins, an IGBT with its gate on its emitter, and a converter "for LCD" taken for a display. The other two: the MCP2021A, and two KiCad footprints whose pads are numbered higher than their name says. All nine are repaired and have tests. The tester did not check these last nine repairs.

Sources: TXD is an input on u-blox cellular modules (SARA-R4 data sheet, UBX-16024152); the pad of the TP4056 goes to ground or stays open (Top Power TP4056 data sheet). The others stand at the top of each file (`esp_pins.py`, `transistor_pins.py`, `part_limits.py`, `missing_pads.py`).

## Gap 66: figures from datasheets, checked by the scripts

The scripts could not see a fault that only the datasheet reveals: a capacitor that a pin needs, a voltage above a pin's limit, a pin that may not float. Claude read the datasheet during the review, and compared by eye.

A **pin sheet** now holds what a datasheet says about each pin of one part, with the page for every figure. `pin_sheets.py` compares the sheets with the whole schematic:

| Rule | What it says |
|---|---|
| DT-001 | the symbol has other pin numbers than the datasheet |
| DT-002 | a pin is open, on ground, on a supply or on a signal where the datasheet does not allow it |
| DT-003 | too much or too little voltage: an error above the absolute maximum, a warning outside the recommended range |
| DT-004 | a needed capacitor, resistor or coil is missing, or has another value |
| DT-005 | a pin that is read at power-up is held at the wrong level |
| DT-006 | information: chips without a sheet |

149 sheets for common parts are in `skills/kicad/parts/`, all read from the makers' documents. For the other chips the reviewer fills in a form and runs the check again (`skills/kicad/SKILL.md`, "Fill in the pin sheets").

**What it found.** 21 lines on 11 of the 139 stored boards, none of them said by an older rule.

- From the makers' own fault lists: puck 3 (three capacitors of 1 µF where the datasheets ask for 2.2 and 4.7 µF), and the missing halves of hockey 2 (VSYS, VBUSOUT) and tpcharge 3 (BAT). HP-008 had found only one supply of each.
- Not on any list: poefan's LM2596 and CH340C have no ground (KiCad's netlist agrees), gridnet's three regulators and chargers, the chargers of midi2ble, ereader and esbadge have no capacitor where the datasheet asks for one, doorbell's amplifier has 300 nF instead of 10 µF, two pins of rover's motion sensor are open.
- Remarks rather than faults: allstar (IO46 high only blocks the download mode), sf-redboard (2.2 instead of 4.7 µF).
- These are learning boards, and the sheets were written while looking at them. So this is no score. Only a fair test on new boards can say how much closer it comes to the target.

**How false alarms are kept down**

- A sheet without source or page is not used, and a sheet never takes away another finding.
- Pin numbers count only when the footprint is the sheet's package. A small board that carries the chip is left out: it has parts of its own.
- What an older rule already says about the same pin is not said again.
- "Possible" stands before everything that depends on a reading of the circuit.

**Known limits.** The sheets cover 17 % of the chips on these boards: 487 of 564 kinds of chip are on one board only. So most of the gain has to come from the sheets that Claude fills in during a review, and that has not been measured yet.

**The independent test (a new Sonnet session).** It compared about 70 sheets with their datasheets and tried to break the script. 13 errors, all fixed, each with a test (`FromTheIndependentTest` in `tests/test_pin_sheets.py`):

- Script: a strange number or list in a project's sheet stopped the whole check, a pattern could run for ever, a project's sheet could replace a finding of ours, a voltage in a signal's name (12V_ADC behind a divider) was read as a supply, an older rule could hide a second fault on the same net, a capacitor array was not seen, and the command line gave raw error texts.
- Sheets: BQ25895 stopped at pin 10 of 25, limits were missing for LP5907, TLV743P and the logic supply of the TB6612FNG, GPIO2 of the ESP32-C3 and the lowest supply of the CH340G were stricter than the datasheet, and a larger bootstrap capacitor than the usual one was called wrong.

The 139 boards give the same 21 lines after these corrections.

**The recheck** found all 13 fixed, and two new errors that the corrections had made. Both are repaired, and the tester's own scripts now give the right answer:

- A supply with a bleeder and a pull-up or a light on it was taken for the middle of a divider, so an over-voltage on it was not said. Now a divider needs one resistor to ground and one up to a supply.
- The LM5164's bootstrap capacitor had lost its largest value (2.5 nF), which its maker does state.

After it 22 sheets were added (LM317, LM78xx, 74HC595, WS2812B, L298N, nRF24L01+, RFM95W and others). They cover 291 of 1,422 chips on the stored boards (20 %, before 17 %), and find 26 lights on 3.3 V that need at least 3.5 V (hrvbadge, one line in the report) and a radio module with two of its three ground pins not on ground (servo).

**The test of these 22** (a third new Sonnet session, against the datasheets' text and with circuits for every sheet) found 14 errors, all repaired, each with a test in `tests/test_pin_sheets.py`:

- Right circuits called wrong: a voltage that the chip makes itself (VREG of the A4988, VDD of the BQ27441, VOUT of the MCP4725) when its net had a supply's name; the A4988's and DW01's capacitors that go to another pin instead of to ground; the L298N's logic supply, called Vss, taken for ground; an unused bridge of the L298N switched off; an antenna wire on a pad.
- Faults that were not said: 5 V on the data line of a 24LC256 that runs on 3.3 V, any voltage on a PCF8574 whose supply pin is called VDD, the A4988's sense pins straight on ground, a WS2812B above 5.3 V.
- Sheets used for the wrong part: "TLV1117-*" also took the TLV1117LV, "LM340-*" the LM3405. Such patterns are refused now.
- The absolute ratings of six parts named the wrong page.

**The recheck** found all of them repaired, and two new places where the repairs hid real faults: a chip's own supply pin shorted to a board supply that no other chip uses, and a supply pin on ground through a small resistor. Both are repaired: a sheet now says which pins make a voltage of their own and how high it is (`makes`), and only a sense pin may reach ground through a sense resistor. One case cannot be told from the schematic: an output called VOUT on a supply of the same name that comes in at a connector.

## Gaps 67 to 69: noise

| Gap | What changed | Rule |
|---|---|---|
| 67 | A signal with a supply in its name (PWR_HOLD, 3V3_FLG) is information: it has a signal's word in its name and a logic pin or transistor on it, and no capacitor and no supply pin. A USB socket called USBC1 counts as a connector | RS-001 |
| 68 | No "voltage crossing" on pins without a logic level: the sense pins of a current sensor, the sinks of an LED driver | VM-001 |
| 69 | The same remark about many parts is one line that names them all: chips without a capacitor nearby, connectors without ground, signals near the edge, open solder jumpers, missing pull-ups, voltage crossings, the same pin sheet finding for a row of equal parts. `places` keeps every single finding | DC-002, CG-AUD, BE-001, SJ-DET, PU-001, VM-001, DT-002 to DT-005 |

Measured on 115 stored schematics: RS-001 warnings from 70 to 47, VM-001 from 102 to 34. None of the lines that went away was a fault from the makers' lists. Joining took 59 full reports from 789 to 680 errors and warnings.

**The independent test (another new Sonnet session)** found nine errors in the first version, all repaired, each with a test in `tests/test_signals_and_supplies.py`: a supply with an unusual pin name (VIO, VDD_3V3) or a misspelt one with only pull-ups on it became information, a pin called SW1 or +IN on any part lost its voltage check, a converter's switch pin wired to a processor was no longer said, joining the heat pad lines spoiled the heat calculation (these stay apart now), and four joined lines counted or named things wrongly. The first version had 39 warnings from RS-001: 8 of those that it had hidden are back.

**The recheck** found all nine repaired and one error left: a real supply without a source became information when its name held a signal's word (+3V3_ADC, 5V_KEY) or a chip select was tied to it (+3V3_IMU). Repaired with a test; the 115 schematics give the same 47 warnings.

## Gaps 70 to 75: what the third fair test of the scripts missed

**27 of the 103 faults of that test are caught now, 13 before.** The checks were written with these faults in view, so 27 is not a fair score; the fair one stays 13. The next fair test needs new boards. All findings but one are gone in the version that the maker repaired (smk still has no supply at its module, as the battery is soldered on by hand).

| Gap | What is new | Faults it now finds |
|---|---|---|
| 70 | HP-009: a relay, motor or other coil without a diode; not at an ignition coil or a half bridge. | traktor 1 and 2 |
| 71 | SP-002: a fitted 0 Ω resistor across a coil, choke, bead, fuse or diode. PO-008: BAV99 or BAT54S with a supply on the middle pin. NT-007: two grounds of one chip that nothing joins; not at isolators and modules | mccan 4, odsp 1, ebike 2 |
| 72 | PW-012: a converter's output on the VBUS of a USB socket that takes power. PW-013: a processor module without any supply pin connected. PW-009 knows the gate limit of seven common P-channel MOSFETs and a gate that a second transistor pulls down. PW-014: a divider that gives a processor more than its supply | ebike 4, smk 1, venusio 3 |
| 73 | XP-008: auto-reset transistors with their emitters on ground. PR-001 knows SDX and SCX | xebook 1, pouch 4 |
| 74 | Two new sheets (ESP32-C6-MINI-1, SK6812), four completed. New field `high`: an input that counts as high only from a share of its supply, driven by a part on a lower one | cicala 2, oapogee 1, bsh 3, venusio 5 |
| 75 | CN is a connector. A maker's name before the part number is skipped when a voltage is read. V12_AUX and V24 are 12 V and 24 V. Three or more heat pads of one part are one line | |

Measured on 166 stored boards (139 older ones and these 27): the new checks give one line besides the ones above, and it agrees with the schematic: emup's Nano has no supply. False hits of the first version were removed: ignition coils, optocouplers and other isolators, a negative supply called VSS, modules that join their grounds inside, fans with three wires, and 0 Ω links in place of a diode that is not in the parts list. The 27 boards gave 404 errors and warnings, 395 before, and a median of 13 as before. That full run was made before NT-007, PW-014, the gate limits and the joining of PO-008 were added; it has to be repeated.

**Independent test (2026-12-28):** a new tester built 163 circuits; 125 were judged rightly, 26 mistakes were missed and 12 right circuits were reported. All but two are repaired: two 0 Ω links in a row around a fuse, and a relay with an unusual built-in diode, stay as they are. New since then: coils on the high side or with a shunt, magnetic buzzers, the open COM pin of a ULN2003, converters behind a fuse, boost converters, headers that carry DTR and RTS, dividers for 5 V processors and in front of a filter, a gate pulled down by a button or a ULN2003, lights that run from a USB plug. The full test suite on 9a3f40a had one failure of 4,669 tests: a test circuit with 24 V on a gate that stands 12 V, which the skill now reports rightly.

**Recheck (2026-12-28):** of the first circuits one is still wrong (two 0 Ω links in a row around a fuse). Of 151 new ones, which also cover gap 76, 140 were judged rightly, 11 mistakes were missed, and no right circuit was reported. Repaired since: TB6612 taken for an isolator, VIN taken for the supply of a Nano's pins, a stepper on a plug behind a ULN2003, the pin names SENSOR_VP and SENSOR_VN, inputs called I1 and RXD, an optocoupler on a pin without a pull-up. Left as it is: a gate pulled down through a diode and a button. The 27 boards give 391 errors and warnings (404 before the repairs, 395 before gap 70), median 13.

## Gap 76: pins that cannot do their job (2026-12-28)

EP-002 knows A6 and A7 of the Arduino Nano and ATmega328P (measure only) and inputs of chips as well as gates and LEDs. EP-005: a button or open transistor on a pin without a pull-up inside and none on the board. EP-006: an analog signal on ADC2 of the ESP32, which stops with Wi-Fi, or on GPIO5 of the ESP32-C3. EP-007: an analog signal on a pin without an analog input (ESP32 family, RP2040, RP2350, ATmega328P). On 166 stored boards: one hit, a real fault that its maker lists (step 4, missed until now), and no false alarm; the 18 analog signals it recognised are all on pins that can measure. Two new sheets: Arduino Nano (VIN 7 to 15 V) and Raspberry Pi Pico (VSYS 1.8 to 5.5 V). The recheck above covers it.

Sources: ESP-IDF Programming Guide v5.5, GPIO and ADC pages of each chip; Microchip ATmega328P 1.1.9; Arduino Nano user manual page 2; Raspberry Pi Pico 2 datasheet release 5, pages 10 and 13; BAV199 pinning from Philips 1999, page 2, MMBD7000 from onsemi.

Sources: level of WS2812B 0.7 VDD (Worldsemi WS2812B page 3), of SK6812MINI-E 0.7 VDD (OPSCO Rev. 04 page 6), of 74HC595 3.15 V at 4.5 V (TI SCLS041J page 4); output capacitor of TPS63000 15 µF (TI SLVS520 section 8.2.2.3.2); GPIO8 of the ESP32-C6 (Espressif module datasheets, boot mode table); gate limits: AO3401A ±12 V (Alpha & Omega), DMP2035U and DMG3415U ±8 V (Diodes), IRLML6401 ±8 V (IRF), DMG2305UX ±8 V and IRLML6402 ±12 V (distributors' listings).

## Gaps 77 to 88 (2026-12-28 and 29)

These rules were written with the 45 faults of the fifth list in view, so what they catch there is no fair score. That one stays 7 of 45.

| Gap | What is new | Faults it now finds |
|---|---|---|
| 77 | KD-003: KiCad checks the copper as saved too, not only refilled | mvave 1 |
| 78 | PR-001 knows a bus by its net names when it runs from a chip to a plug | vandimmer 1, meanwell 1 |
| 79 | XT-001 takes the load from the crystal's part number (Abracon's code; LCSC C70590, 12 pF) | uarthub 1 |
| 80 | PW-015: capacitor rated below the surge diode's clamping voltage | ecu 1, ecu 2 |
| 81 | PW-012 knows the VBUS pin of a Pico | stpc 1 |
| 82 | XP-009: a shared fault line without a pull-up | stpc 2 |
| 83 | CL-001, CL-002: clock tracks, measured along the copper from pad to pad | ds2000 1, ds2000 2 |
| 84 | ES-003: the track passes the protector by. A protector behind a series resistor (tome 2) is only a question of the review: it still protects the chip | none on this list |
| 85 | XV-006 names the right part when two pairings of nets are equally good | ring 1 |
| 86 | RV-011, SP-003, PO-009 | heat 1, heat 2, nixos 1 |
| 87 | XP-010, PO-010. Pin order of JST battery plugs has no standard, so fsc 2 stays open | nanoleaf 1, bms40 1 |
| 88 | "Questions for every board" in `references/deep-review.md` | for the review |

PO-010 also finds three XT plugs on older boards. Two makers (tarsus, alia) later exchanged exactly these wires; the third board (spf) still has battery minus on the pad that is printed "+".

The search in KiCad's symbol libraries is kept for the run and skips libraries that cannot fit: the tests of `test_common_mistakes.py` take 8 s instead of 50.

**Independent test (2026-12-29):** a new tester built 285 circuits: 220 judged rightly, 55 mistakes missed, 9 right circuits reported, one crash (a transistor without a value). After the repairs its cases stand at 275 of 286. Left as they are: capacitors behind a MOSFET used as a diode, supplies of unknown voltage, surge diodes below 10 V, pull-downs in resistor arrays, a 10-pin SWD header without ground, a crystal behind a series resistor, pull-ups drawn but not fitted, and a pull-up behind an open jumper.

**Recheck (2026-12-29):** 179 new circuits, 123 of them correct: 167 judged rightly, 3 mistakes missed, 9 right circuits reported, no crash. All twelve are repaired: transistors with a built-in base resistor by more names, a card reader on SPI, oscillators with a supply pin, a net called LED_ERR, two-digit load codes of ABM10 and ABM11, and a saved short that refilling turns into a small distance. These last repairs have tests of their own but were not checked by a third tester.

**The makers' repaired versions:** of twelve boards with a new entry about the maker's known fault or wiring, eleven had none in the repaired version. The twelfth, meanwell, was reported wrongly after its repair: its pull-ups go to a sensor supply behind 47 Ω. That is repaired as well, and a supply behind up to 100 Ω, a bead or a fuse now counts.

Sources: clamping voltages from Littelfuse's SMAJ, SMBJ and SMCJ tables; polarity from KiCad 10's Connector_AMASS footprints; crystal C70590 from LCSC's page; Abracon's code from distributor listings (ABM8G-14.7456MHZ-18-D2Y-T is 18 pF).

## Gaps 89 to 100 (2026-12-28)

These rules were written with the faults of the sixth list in view, so what they catch there is no fair score. That one stays as it was measured.

| Gap | What is new | What it now finds |
|---|---|---|
| 89 | XV-007: eleven processor modules (`module_layouts.json`) against the pads on the board. XV-008: chips and headers numbered as a mirror image | dcprot 1, the module of autofeeder; not on any list: solar J3, spf U1 and U2, bldcesp Q2 to Q4 |
| 90 | PN-007: the package that the part number stands for | o2probe 2, solar 4; bldcesp U2 |
| 91 | RV-012: input current of a TL431 | hyperosci 1 |
| 92 | RV-013: gate behind a silicon diode | hyperosci 2 |
| 93 | PW-016, PW-017: a module's own USB supply | microwave 1, ioboard 1; also emup U3 and U4 |
| 94 | RT-001 names the pads that are cut off | soundboard 1 |
| 95 | Six new pin sheets (159 now) and two more pins of the TP4056 | autofeeder U2, digifant 1, zudopd 1 |
| 96 | XP-011: display and driver of opposite polarity | microwave |
| 97, 98 | DT-003 for the level of a clock, DT-005 for the time of a reset | ampminer 1 and 3 |
| 89, 99, 100 | Instructions for the review: places of numbered pads, KiCad's two-row sockets, calculations that belong in section 1, bodies of another width | for the review |

An older false alarm is gone as well: a buck chip that makes a negative supply (zudopd U4, LM2596) was reported for its ground pin.

**The makers' repaired versions:** of the listed mistakes above, all but three are gone from the results after the maker's repair. Autofeeder (module mirrored, wrong charger pins), microwave (display) and rfid (reference pin on ground, capacitor values) still have them in the repaired files, and zudopd still has its open VBUS_VS_DISCH pin, which was on no list.

**Noise:** on 403 stored schematics the six new schematic rules give 13 lines, and on 348 boards the two footprint rules give 15. None is clearly false.

**Independent test (2026-12-28):** a new tester built 411 cases: 364 judged rightly, 35 mistakes missed, 12 right circuits reported, no crash. After the repairs the same cases stand at 401 of 411.

**Recheck (2026-12-28):** the 33 kinds of errors were run again and none was still wrong, apart from four left on purpose. 167 new cases: 137 judged rightly, 10 mistakes missed, 18 right circuits reported (most by PW-017, which had just been widened), no crash. After the last repairs the same cases stand at 166 of 167. These last repairs have tests of their own but were not checked by a third tester.

Left as they are: a clock line with only a 1 kΩ resistor in it, a clipped-sine oscillator by name only, a reset time within a third of the limit, a feedback resistor from the cathode of a TL431, diodes whose pins are called 1 and 2, a chip's supply behind its own bead, and a Feather footprint with both rows starting level.

Not covered by a script: a switch whose rows are exchanged (lpgmix 1) and a socket wired from the other board's top view (f7comp 1, phantom 1). They need the drawing of the other part, so they are questions for the review. A cell that a module's USB charges through a switch (hyperosci) is left to it too.

Sources: TL431 input current 2 µA, at most 4 µA (TI SLVS543S, 6.5); DMG3415U can begin to conduct at 0.3 V, 0.55 V typical (Diodes DS31735 Rev. 12); BAT54-7-F in SOT-23 (Diodes DS11005 Rev. 25-2). The source of each module's pin order is in `module_layouts.json`, that of each pin in its sheet.

## Limits we chose

- ES-003's 5 mm, CL-001's 25 mm (10 mm with two vias) and CL-002's 30 mm (three vias) are our choices, set so that ordinary boards stay quiet: 11 lines on 107 boards.

- HP-004's 4.7 nF for drivers with separate transistors, 1.5 nF for chips with their own, HP-005's 470 ohm and HP-007's 0.8 V are our choices, far from usual values, so the findings say "Possible".
- GP-001: a gap matters from a sixth of the distance that the signal's edge spans, at 5.6 ps/mm: 9 mm for USB, SPI and clocks, 1.2 mm for the very fast ones; half of it is a warning. The sixth is a common rule of thumb and our choice. Edge times: 300 ps (USB-IF, USB 2.0 Electrical Compliance Test Specification v1.08) and 42.5 ps (Diodes, HDMI 2.0 compliance report of the PI3HDX1204B1), both read from search results.

- HP-002's 33 pF is our choice, not a datasheet figure. Most crystals ask for 6 to 20 pF, so the finding says "Possible" and sends the reader to the crystal's datasheet.
- DC-010 and DC-002 keep the open source engine's 10 mm.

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
| `test_bootstrap_switch_node` | a pin whose name is not a supply's (SW, BST) and that reaches no supply is a "Possible" warning, not an error |
| `test_spice_input_root`, `test_what_if_cli_modes` | removed: they test parts that were not imported |

## Sources of part figures

Fixed-voltage versions: TPS630701 5 V (TI SLVSC58B, device comparison), TPS63021 3.3 V (SLVS916), TPS63061 5 V (SLVSA92C), TPS63001 3.3 V (TI product page). Bootstrap capacitor: LM5164 1.5 to 2.5 nF, and a larger one damages it (TI SNVSAU4C, SNVSB51C). 2N7002 gate threshold 1.0 to 2.5 V (onsemi 2N7002K). EN1 and EN2 of BQ24074 set the input current limit (TI SLUS810N).

Read from the makers' datasheets through search results, not all opened as PDF: TPS54620 0.8 V, TPS54622 0.6 V (EP version), TPS54821 0.6 V, TPS54331 0.8 V (SLVS839), TPS62130 0.8 V, TLV62569 0.6 V, MP1584 0.8 V (Rev. 1.1), MT3608 0.6 V, SY8089 0.6 V, RT8059 0.6 V (DS8059-06), AP63203 3.3 V and AP63205 5.0 V. EN may float on TPS54331 ("Float this pin to enable"), MP1584 (1 µA pull-up) and XL6009 ("Floating is default high").

Switching speeds, from datasheet text in search results: AP63200 and AP63201 500 kHz, AP63203 and AP63205 1.1 MHz (Diodes DS41326 Rev. 3-2); TPS40303 300 kHz, TPS40304 600 kHz, TPS40305 1.2 MHz (TI SLUS964D); SY8089A 1 MHz (Silergy AN_SY8089A), SY8089A1 1.5 MHz (Silergy product page, given as the minimum); TPS62A06 2.2 MHz (TI SLUSET0A); TPS62A01 and TPS62A02 2.4 MHz (TI SLUSEG9E); LM3671 2 MHz (TI SNVS294S); LMR51625 and LMR51635 400 kHz as X version and 1.1 MHz as Y version (TI SLUSF64B).
