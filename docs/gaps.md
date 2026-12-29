# Gaps in the open source engine, ranked

**Status 2026-12-26: gaps 1 to 11 and 18 to 20 are fixed (`fixes.md`). So are 12 to 17 and 21 to 61, as far as files alone allow; 62 to 65 are instructions for the written review. The limits that remain are listed in `fixes.md`.** The text below describes the unmodified version.

Version 84dd153 (v3.0.3), unmodified, scripts only. Its written review with Claude was not tested and may catch some of the misses.

On three finished boards it gave 228 errors and warnings: **5 real, 64 false, 156 harmless or arguable, 3 not settled** (`judged.md`). Of 12 mistakes put into two of the boards, it flagged 2, listed 3 only as information, and said nothing about 7.

"How often" is my estimate from three boards and general experience, not a measurement. Size: small = one check changed, medium = several checks or a new one, large = a new check that also needs part data.

| # | Gap | Type | What goes wrong | Proof | How often | Size |
|---|---|---|---|---|---|---|
| 1 | Backwards and swapped parts | missed | Says nothing when a diode, LED, zener, tantalum capacitor or protection transistor is backwards, or when a memory chip's data pins are swapped | 5 of 5 planted mistakes silent; also silent on a reversed supply diode in a small test (`mini.py`, `or_reversed`) | High: a common mistake that can destroy the board | Medium for polarity; large for chip pins |
| 2 | Wrong supply voltage | missed | It finds the two resistors that set a regulator's output, but never says that the "5 V" supply will be 3.3 V | servo R4 changed from 1.37 k to 2.2 k: silent | Medium: any board with an adjustable regulator | Medium |
| 3 | Capacitor checks accept the wrong capacitor | missed | Any capacitor near a chip counts as its supply capacitor. Parts with names like `C_A_5` are skipped without a word | Real fault on robot-motor: both motor drivers lack the 0.1 µF the datasheet asks for. Renaming servo's parts took the capacitor check from 1 chip to 0, with no message | High | Medium |
| 4 | Slow signals treated as fast | false alarm | Plane gaps and missing ground vias are errors even on servo, LED, button and strap lines. A name containing "USB" or "ETH" is enough | 73 of the 228 findings (GP-001 and RP-001): 0 real, 12 false, 61 harmless | Very high: every board tested | Medium |
| 5 | "Not fully routed" when it is | false alarm | Reports a finished supply net as broken into pieces, as an error | 3 of 3 such errors false on 2 of 3 boards; KiCad finds 0 unconnected | High where supplies use copper areas | Small, if KiCad's own check decides |
| 6 | Pull-ups not seen | false alarm | Calls I2C "non-functional" when the pull-ups sit behind a small resistor, or may be on the other board | 15 false on STM32H753; repeated with 0 Ω, 33 Ω and a connector (`mini.py`, `i2c_*`) | High for sensor boards | Small |
| 7 | Missing pull-up not reported | missed | If the line also reaches a processor, it assumes the processor supplies the pull-up. It also does not know the pin name `FAULT_N` | robot R9 removed: silent. It speaks up only with the pin renamed and the processor disconnected | Medium. Should say "possible", since firmware can supply the pull-up | Small |
| 8 | Missing or wrong helper parts only whispered | missed | A missing bootstrap capacitor (the regulator will not work properly) or a 300 pF crystal capacitor appears only as information | servo C2, robot C8, robot C21 | Medium | Medium |
| 9 | Charge-pump pins called unpowered | false alarm | An error for each pin that is meant to have only a capacitor | 6 of 6 false on robot-motor (DRV8874 datasheet) | Medium: motor drivers and similar | Small |
| 10 | Edge connectors | false alarm | USB, RJ45 and plug connectors are errors for hanging over the edge. Fiducials and logos are flagged too | 9 false on 2 boards | High | Small |
| 11 | Paperwork shown as errors | false alarm | No part numbers, datasheets or fiducials is an "error", although the board may be fine. A folder called `05-datasheets` is not found | 7 findings on 3 boards; folder case repeated | Very high | Small |
| 12 | Protection parts misread | false alarm | Common SMAJ surge parts are not recognised. Button protection is blamed on a distant connector | SMAJ part beside a connector: error stays; a PESD part clears it. 4 false on STM32H753 | Medium | Small |
| 13 | Bare solder mask areas | missed | A mask-free area over parts is not reported, and KiCad does not warn of solder bridges either | servo with a bare bottom side: nothing new (`boards.py`) | Low | Medium |
| 14 | Clock blamed on its own connector | false alarm | Warns that a clock passes near the connector it is meant to reach | 2 on STM32H753 | Medium: any debug header | Small |
| 15 | Wrong switching speed | false alarm | Assumes 500 kHz when it does not know the regulator | 2 of 3 wrong: really 1.1 and 2.2 MHz | High, but little harm | Small |
| 16 | Paste check counts vias | false alarm | Says solder paste is missing, because vias and through-hole pads are counted | servo Gerbers: two warnings (35% and 15%); robot had none. Reports from users agree; I did not check each servo pad | Medium | Small |
| 17 | Level shifter direction | wrong detail | Calls the two-way TXS0108E one-way | repeated; information only | Low | Small |

## New gaps from the second set (27 boards, `second-set.md`), most important first. 18 to 20 are fixed

| # | Gap | Type | Proof | Size |
|---|---|---|---|---|
| 18 | KiCad's own check is not used, and copper over a drilled hole is not seen | missed | openfc: +3.3V track through a hole, silent. Also hole spacing or ring width on 3 boards | Small: run KiCad's DRC when it is installed |
| 19 | The same small remark repeated | noise | via in pad 255, thin signal track 119, via near edge 37: 411 of 1079. One line per board would do | Small |
| 20 | Connectors and diodes named U are taken for chips | false alarm | 8 on 2 boards, 4 of them errors about 10 V on a 3.3 V pin | Small |
| 21 | Plane gaps on short tracks are errors | noise | 50 errors on 13 boards, many on tracks of a few mm; none shown harmful | Medium |
| 22 | Built-in manufacturer limits shown as errors | against our rule | DFM-001 and DFM-002: 23. Limits should come only from imported capabilities | Small |
| 23 | Pull-up check misses switches, 0 ohm links and timing pins | false alarm | 5 of 10 | Small |
| 24 | Logos, half-hole pads, isolated grounds | false alarm | 6, 3 and 1 | Small |
| 25 | A drill larger than its pad is not reported | missed | made-up case: 2.0 mm drill in a 1.7 mm pad. KiCad's check is silent too. Not seen on a real board | Small |
| 26 | Supplies said to have no source | false alarm | RS-001: 46 warnings on the 27 boards, 7 judged false. The supply comes in at a connector, or through a fuse, diode or transistor | Medium |
| 27 | Parts wired backwards in ways the checks skipped | missed | `study/real_faults.txt`: chip supplied backwards, polarised footprint under a plain capacitor symbol, diodes without pin names, protection transistor behind a fuse, USB-C contacts swapped. 6 of the 13 misses on 17 real faults (`real-faults.md`) | Medium |

## New gaps from the learning boards (15 boards, 398 errors and warnings), found and fixed 2026-12-26

| # | Gap | Type | Proof | Size |
|---|---|---|---|---|
| 28 | One line for each unused pin | noise | NT-001: 69 of 398, on 9 boards. Mostly spare chip pins without KiCad's "no connect" mark. One line per board would do, but a feedback or enable pin left open must keep its own line | Small |
| 29 | The same value or footprint written two ways | false alarm | XV-002 and XV-003: 50 lines on 2 boards. "100uF 50V" against "100uF/50V" (airsensor), and an added `_169009` at the end of footprint names (icesio). Real differences, such as PDTC114TM against PDTC114TYM, must stay | Small |
| 30 | "No supply capacitor" when there is one, or when the part needs none | false alarm | DC-002: 5 of 8 errors. The capacitor sits under or inside a large part (printerio U3, paw3395 U2), or the part is a logo, a bare display or a plug-in module (bitaxe U3, icesio U$2, acidsynth U1). The other 3 (airsensor U1, skysweep U1 and U3) hold up: the nearest one is 21, 18 and 10 mm away | Medium |
| 31 | Supplies made inside a chip | false alarm | bitaxe, processor U14: 2 errors "no path to a supply" and 6 warnings "no source" on pins with only their own capacitor. The pattern points to supplies made in the chip; its datasheet is still to be checked | Medium |
| 32 | Surge protection compared with the wrong connector | false alarm | ES-001 on airsensor: D1 protects the 24 V input at J1, but its distance is measured to J3 | Small |
| 33 | "No filter near a connector" as an error | noise | IO-001: 21 of the 398 lines, on audio jacks, terminals and power plugs. It is advice on radio noise; the board works without it | Small |

## New gaps from the fair test (`real-faults.md`), most useful first

| # | Gap | Type | Proof | Size |
|---|---|---|---|---|
| 34 | A chip's own supply pins the wrong way round: VDD on ground, VSS on the supply | missed | swarm, later version: dU1 and dU2, nothing said | Small |
| 35 | Pin numbers that belong to another package or part | missed | 6 of the 33 misses. KiCad's own symbol library can serve as the reference for parts it has (ESP-12F, HEF4066); others need the datasheet | Large |
| 36 | Data and clock, or send and receive, swapped at the processor | missed | stripctl, condor, picofusion. The pin's own list of functions decides | Medium |
| 37 | One-way surge diode backwards under a two-way symbol | missed | devhub D1, SMAJ20A: the part number says one-way | Small |
| 38 | Enable fed by the output it switches on; supply input of a chip that reaches nothing | missed | teacup U7 and U12 | Small |
| 39 | Helper parts with a value that cannot work: 1 nF bootstrap capacitor, 1 k gate resistor, fixed-voltage regulator with a divider, too little current into a voltage reference | missed | gdhb, forge, buchla | Medium |
| 40 | Transistor gate without a resistor to hold it off | missed | fuel Q1 to Q3 | Small |
| 41 | Two separate nets of the schematic joined on the board; antenna shield left open | missed | s3power, rc6m | Small |
| 42 | Negative supplies not recognised by name (`VN`, `VN_L`) | false alarm | buchla C106, C206: errors | Small |
| 43 | "No path to a supply" through two diodes, or on a pin with only a capacitor to another pin of the same chip | false alarm | picofusion U3, pmw3610 U1: 3 errors | Small |
| 44 | USB supply capacitor behind a fuse or bead; USB-C resistors inside a power chip | false alarm | zereader, lidar, powerbank | Small |
| 45 | One line for each part or net when the cause is one: values that are only the symbol's name, clocks near connectors, plane coverage | noise | mackerel08 45 lines, lidar 11, buchla 60 | Small |

Not possible from the files alone: connector order against another board (bmu, irstrobe), and which socket a jumper is meant to choose (step 3).

## New gaps from the third test (`real-faults.md`), most useful first. Fixed 2026-12-26

| # | Gap | Type | Proof | Size |
|---|---|---|---|---|
| 46 | A capacitor, diode, transistor or test point with one pin on nothing is only listed as information | missed | tcu D4, capdis C_byp1, bread C41, mdb Q15 and J9, meetinghub TP1, train U2: 6 faults | Small |
| 47 | Pins of the processor module that are not free: read at start (ESP32-S3 GPIO0, 3, 45, 46), taken by the memory (GPIO35 to 37, GPIO16 and 17 on the WROVER), driven at start (GPIO39) | missed | moray, airhockey, calclock, ereader twice: 5 faults. One table with its sources | Small |
| 48 | Transistor pin order against the package: small MOSFETs are 1 gate, 2 source, 3 drain; the tab is the drain; a PNP or P-channel part with its output side on the supply | missed | cluster, ecu, tpcharge, lepd2, timepix: 5 faults. Then three-pin regulators (giris) | Medium |
| 49 | Nets joined by mistake: gate with drain or source, base with emitter, two different names on one net, an LED with both pins on ground | missed | psvr, gamma, bfdac twice, mcuboard: 5 faults | Medium |
| 50 | Supply chips wired in a way that cannot work: input on ground, switching regulator without a coil, feedback pin of a fixed one, enable with the wrong polarity, second regulator fed by its own output | missed | hrvbadge, gridnet, digidash, midi2ble twice, rover, puck: 6 faults | Medium |
| 51 | Send and receive not crossed when the chip sits behind a connector or its pin has a port name | missed | gamma, canbms, giris: 3 faults | Small |
| 52 | A supply pin with no capacitor anywhere on its net is only listed as information, or not at all | missed | hockey, tpcharge, hrvbadge, zamek: 4 faults | Medium |
| 53 | Backwards parts under a home-made symbol whose pins are only numbered 1 and 2 | missed | cupwarm Z1, Z3, Z4, spf D5, princeton C12, capdis D1 to D4: 4 faults. The footprint knows which pad is the cathode or plus | Medium |
| 54 | Exposed pad on no net or on a wrong one; pads of the board that the symbol does not have | missed | terror U19, tpcharge, sailb1, poefan J6: 4 faults | Small |
| 55 | I2C without pull-ups when only the net names say it is I2C, or on the low side of a level | missed | amplid, comms: 2 faults | Small |
| 56 | Above a limit: transistor gate, enable pin, supply of a level shifter. Needs the datasheet figure | missed | sunsprout, batbank, rtdm, einkbox, quad: 5 faults | Large |
| 57 | False wiring faults: LEDs on a negative supply (`N15A`, `VEE15`), the chip's own reference pins (VCOM, VBG, AVDD, DVDD, LDO), a supply through a net tie, "same address" though the address pins differ, USB-C pins that go to a chip, ground of a battery gauge, a net KiCad calls `<NO NET>` | false alarm | bfdac, dsproj, amplid, sunsprout, pdnkit, shield, vuul, picothing, usbhub, batbank, moray: 24 lines | Small |
| 58 | A schematic that connects nothing: say so once instead of judging it | noise | trackball | Small |

Not possible from the files alone, or only with the documents of a module: connector order (alia, tarsus, bothat, riser, badj, lepd 3), module pinouts (hockey, rheostat, allstar, supercart, max3237), values that depend on use (batbank 2, bldc, burnwing). The skill's written review reads datasheets and may find some of these. That was not tested.

## New gaps from the test of the written review (`study/review_test.md`). Fixed 2026-12-26, 62 to 65 as instructions

| # | Gap | Type | Proof | Size |
|---|---|---|---|---|
| 59 | Symbol pins with letters (D, G, S or TXP) and a footprint with numbered pads: nothing is connected. Only noticed when there is a board | missed | teacup Q1 and Q2, fuel Q4 and Q5. bfdac Q920 to Q957, where the review saw it, belong to a second board and are marked "Exclude from board" (NT-006 names such parts now) | Small |
| 60 | A diode symbol with two pins on a footprint with three (BAT54 in SOT-23) | missed | bfdac D516 and seven more | Small |
| 61 | Pin order of a Qwiic or STEMMA QT connector: 1 ground, 2 supply, 3 SDA, 4 SCL | missed | shield U1, U14, U17 | Small |
| 62 | Pull-down resistor too weak against the pull-up inside the processor | missed, also by the review | pcbeu R702 | Small |
| 63 | Thin track in the feed of a regulator | missed, also by the review | calclock (0.2 mm), dosing 3, cluster 3 | Medium |
| 64 | No large capacitor where the supply enters the board | missed, also by the review | kvm 3 | Small |
| 65 | The review's instructions: compare with the maker's circuit part by part, look up what unused pins need, what each pin does in download mode, and put a danger under faults even when it needs a condition | missed | nrfkey 1 and 2, calclock 1, einkbox 1 | Small |

## New gaps: the owner's question whether the scripts read datasheets, and the noise in the reports. Fixed 2026-12-26

| # | Gap | Type | Proof | Size |
|---|---|---|---|---|
| 66 | The scripts know only the limits built in for a few parts. A needed capacitor, a voltage above a pin's limit or a pin that may not float was left to Claude's reading | missed | tpcharge, digidash, puck, hockey, gridnet, midi2ble, ereader | Large |
| 67 | A signal named like a supply is said to have no source | false alarm | jfox (+3V3_IMU1_FLG and three more), hrvbadge, bldc, cluster, dosing, psvr, treddy | Small |
| 68 | "Voltage crossing" on pins that have no logic level | false alarm | qssc (64 lines), bldc (3), solarpump | Small |
| 69 | One remark about many parts takes many lines | noise | devhub 15, condor 5, echoguard 8, vco 8 | Small |
| 70 | A coil switched by a transistor without a diode | missed | traktor 1 and 2 | Small |
| 71 | A part that is wired so that it does nothing: a 0 Ω resistor across a choke, a clamp diode with the signal on its end, two grounds that never meet | missed | mccan 4, odsp 1, ebike 2 | Small |
| 72 | Supplies that work against each other: a converter on VBUS, a module without supply, a gate or a divider above its limit | missed | ebike 4, smk 1, venusio 3 | Medium |
| 73 | The ESP32's auto-reset transistors with their emitters on ground; an I2C bus of a chip with Bosch pin names without pull-ups | missed | xebook 1, pouch 4 | Small |
| 74 | Sheets that fell short: BQ25185, TPS63000, ESP32-C6; no rule for an input that asks for a share of its own supply | missed | cicala 2, oapogee 1, bsh 3, venusio 5 | Small |
| 75 | Program errors: CN1 taken for a capacitor, "RECOM R-78B5.0-2.0" taken for a 2 V part, one line for each heat pad of a module | false alarm | traktor, emup, tracker | Small |
| 76 | A processor pin that cannot do its job: driving from a pin that only reads, a button without a pull-up on a pin that has none inside, an analog signal on a pin without an analog input or on ADC2 of an ESP32 with Wi-Fi | missed | step 4 | Small |
| 77 | KiCad refills the copper areas before the check, so shorts in the copper as saved are not seen, and Gerbers can be made from that copper | missed | mvave 1 | Small |
| 78 | An I2C bus without pull-ups (one line, or a header on the bus) | missed | vandimmer 1, meanwell 1 | Small |
| 79 | Crystal and its capacitors do not fit together (load of the part number) | missed | uarthub 1 | Small |
| 80 | A capacitor whose voltage rating is below what the surge diode on its net lets through | missed | ecu 1, ecu 2 | Small |
| 81 | A Pico's VBUS pin joined to a supply that the board makes itself | missed | stpc 1 | Small |
| 82 | Open-drain fault lines shared by plug-in cards without a pull-up | missed | stpc 2 | Small |
| 83 | Crystal and flash clock tracks: length and vias against the maker's advice | missed | ds2000 1, ds2000 2 | Medium |
| 84 | A surge protector whose lines are one net on both sides (the tracks can bypass it), or that sits behind the series resistor | missed | tome 1, tome 2 | Medium |
| 85 | Symbol pins with names on pads with numbers: compare the net of each pad with the pin of the part | missed | ring 1 (and its sensor) | Medium |
| 86 | Transistors: an emitter follower driven by logic that should switch 12 V; a bipolar base without a resistor; an N-channel MOSFET where a P-channel is needed | missed | heat 1, heat 2, nixos 1 | Medium |
| 87 | A programming header without a ground pin; plug polarity against the footprint (XT90, JST) | missed | nanoleaf 1, bms40 1, fsc 2 | Small |
| 88 | The review does not ask: what drives this pin while the board is off, what the maker wants on unused pins, where the clock tracks run | missed | seed3 1, tome 3, ds2000 | Small (instructions) |

Gaps 77 to 88 were fixed on 2026-12-28 and 29, with an independent test and a recheck (`fixes.md`, which also lists the rare cases still open).

## New gaps from the third blind test and the sixth fault list (2026-12-29)

Fixed on 2026-12-28, with an independent test and a recheck (`fixes.md`). What needs the drawing of another part (lpgmix 1, f7comp 1, phantom 1) and gaps 99 and 100 are instructions for the review.

"Seen by the review" means that Claude found it and the scripts did not; a check in the scripts would find it every time.

| # | Gap | Type | Proof | Size |
|---|---|---|---|---|
| 89 | Rows or columns of a footprint mirrored against the part's drawing or the board it plugs into: switches, two-row headers, modules | missed | lpgmix 1; f7comp 1, phantom 1, dcprot 1 and the module of autofeeder (scripts silent or unclear) | Medium |
| 90 | The package that the part number stands for does not fit the footprint (BAT54-7-F is SOT-23, on SOD-123; INA226 is VSSOP-10, on SOIC-10) | missed | o2probe 2, solar 4 | Medium |
| 91 | Trip point of a shunt reference (TL431, AZ431) with its reference current and spread, against the supply that it has to tell apart | missed | hyperosci 1 | Small |
| 92 | What a diode's drop leaves for a MOSFET's gate: is it off or on for certain with the diode that is fitted | missed | hyperosci 2 (the review even advises keeping the 1N4148) | Medium |
| 93 | Two supplies on one rail with nothing between them (a module's USB 5 V and the board's own converter or battery), and a chip that is fed through its inputs while its rail is off | seen by the review | microwave 1, hyperosci's cell charged from USB, ioboard 1 | Medium |
| 94 | Ground pins of a chip left open on the board: the script says that the ground is in pieces, but not which pins are cut off | unclear | soundboard 1 | Small |
| 95 | Pins of common parts against their sheet: TP4056, DW01A, FS8205A, TS5A3159A, STUSB4500 (RESET is active high) | seen by the review | autofeeder, digifant 1, zudopd 1 | Small (pin sheets) |
| 96 | A common-anode display on a driver for common cathode | seen by the review | microwave | Small |
| 97 | An oscillator's output against the limit of the clock input that it drives | seen by the review | ampminer 1 | Small |
| 98 | Reset time from its resistor and capacitor against what the chip needs | seen by the review | ampminer 3 | Small |
| 99 | Review: a calculation that shows a circuit cannot do its job belongs in section 1, not under small points | missed | hyperosci 1; before it einkbox | Small (instructions) |
| 100 | Review: a footprint with another body width is no fault when the leads land on its pads; compare lead span and pads | false entry | microwave U5: leads end 2.9 to 3.1 mm from the middle, pads reach from 2.2 to 4.0 mm | Small (instructions) |

Corrected on 2026-12-28: opamp 1 was listed under 94 as well (wires that end next to a pin). In the file that we have, KiCad's own netlist shows every one of those pins connected, so there is nothing for a script to find.

Left out: digifant 2 (R10 should be 220 ohm), because the value follows from the maker's car and not from the files.

## Recommended first five

1. **Backwards parts (1)**, starting with polarity. Chip pin swaps come later, because they need datasheet data.
2. **Wrong supply voltage (2).**
3. **Supply capacitors (3).** It already missed a real fault on a real board.
4. **Slow signals treated as fast (4).** The biggest cut in noise: about a third of all findings.
5. **"Not fully routed" (5).** Small, and a false error like this costs trust.

Three find more real faults and two cut noise. Gap 6 is the next best: small, and 15 false alarms on one board.

## Not repeated, or not tested

- **Did not happen in my test:** diode-fed supplies (#77, false error), ULN2003 inputs (#76), USB-B taken for USB-C and a chip taken for protection (#61), ground named `<GND>` (#72), net ties (#50). My tests are simple, so other layouts may still fail.
- **Partly:** 3.3 V into a 5 V 74HC04 is flagged (#76), and the warning is deserved, because that chip needs about 3.5 V. The reason it gives was not checked. A 74HCT04 is rightly left alone.
- **CAN termination by jumper (#78):** still not recognised, but now only information.
- **Not tested:** ground fill threshold (#80), the capacitor-to-via check (#72), and 1T45 level shifters (#76).
- **Skipped as rare for hobbyists:** bus entries on crossing wires (#87), LTspice on Windows (#71).
