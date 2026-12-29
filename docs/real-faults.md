# Test on faults that makers found in their own boards

2026-12-26. 15 boards from GitHub, each taken just before its maker fixed a real fault, with the fixed version as the control. Nobody here chose or placed the faults. List: `study/real_faults.txt`. Fetch them with `study/fetch_faults.py`. The boards stay out of this repository, because many have no licence.

The skill was frozen before the boards were fetched. KiCad's own check was off, and only errors and warnings count.

**Frozen skill: 4 of 17 faults caught. After gap 27: 10 of 17.** The second figure is not a fair test, because the new checks were written with these faults in view. The next fair test needs faults nobody has looked at yet.

| Board | Fault | Frozen | After gap 27 | Why it is still missed |
|---|---|---|---|---|
| b02 | LED D3 backwards | caught, "possible" | caught | |
| b03 | LED D7 backwards | caught, "possible" | caught | |
| coinhat | D1 symbol and footprint disagree | caught | caught | |
| coinhat | flyback diode D3 backwards | missed | caught | |
| coinhat | flyback diode D4 backwards | missed | caught | |
| coinhat | StepStick module pinout | missed | missed | needs the module's documents |
| rccar | boost diode D1 backwards | caught | caught | |
| buck | output capacitor C6 backwards | missed | caught | |
| trashboy | port expander supplied backwards | missed | caught | |
| airq1 | protection transistor Q1 the wrong way round | missed | caught, "possible" | |
| ambusb | USB-C power contacts swapped | missed | caught | |
| airj4 | J4 order reversed against the radar module | missed | missed | needs the module's datasheet |
| ambamp | PAM8403H amplifier pinout | missed | missed | needs the datasheet |
| buzz | battery connector swapped | missed | missed | the board does not say how the battery is wired |
| cyberkeys | 43 key diodes reversed | missed | missed | both directions work; the firmware decides |
| osl | Schottky symbol against its footprint | missed | missed | the schematic names no footprint |
| life3 | reset diode D1 backwards | missed | missed | there is only a layout, no schematic |

Not counted: welld, whose schematic has no wires yet; its maker says the AP63205 needs feedback resistors, but that part has a fixed 5.0 V output (`fixes.md`, sources). Also not counted: the feedback resistors on rccar. Their maker called them a guess, but with the MT3608's 0.6 V reference (the figure in the maker's own note) they give 5.2 V on a net called SYS_5V.

The skill's written review reads datasheets, so it may find the three pinout faults. That was not tested here: these are the scripts alone.

Also found: airj4 is an earlier version of airq1's board, and the skill flags the same protection transistor there. The USB-C check also finds the swapped contacts in the amplifier board of the same maker (ambamp), before and after its own fix.

## Second test, the fair one (2026-12-26)

26 more boards with 49 faults, written down from the makers' own words before any check ran (`study/real_faults2.txt`, commit 136207e, whose message says 50 by mistake). Skill frozen at 00b517d, KiCad's own check off, only errors and warnings count.

**12 of 45 faults caught (27 %).** The first frozen test gave 4 of 17 (24 %). So on faults it was not written for, the skill finds about one in four, whatever the higher score on known faults says.

After gaps 34 to 45 were fixed it finds 28 of these 45 (`fixes.md`). That is no fair score: the fixes were written for these faults.

Four of the 49 do not count: two on stripctl and one on pami are not in the files (KiCad's own netlist and check agree with the skill), and c3dev's schematic is in an old format KiCad 5 used.

| Kind of fault | Caught | Missed |
|---|---|---|
| Missing or unconnected | snips 1 (enable), teacup 3 (I2C), load 1 (enable), rc6m 1 (I2C), fuel 1 (USB-C), fuel 2 (supply), vco 3 (supply capacitors), load 3 (parts not on the board), cm5drone 1 (reference pin) | teacup 2 (supply inputs), teacup 4, pami 2 (partly: names a chip on that supply), step 2, fuel 3 (gates), rc6m 2 (antenna shield), cm5drone 3 (partly: names the misspelt net) |
| Wrong value | condor 1 (crystal), load 2 (output voltage) | snips 2, step 1, gdhb 1, gdhb 2, buchla 2, forge 1 |
| Backwards | tmcgw 1 (LED) | swarm 1 (two chips), devhub 1 (surge diode), buchla 1 (capacitors) |
| Pin numbers of the wrong part or package | | j48 1, disco 1, disco 2, drone 1, solar 1, vco 1 |
| Signals or connector order swapped | | stripctl 1, condor 2, bmu 1, irstrobe 1, picofusion 1, cm5drone 2, vco 2 |
| Other connections | | teacup 1 (enable fed by its own output), step 3, step 4, s3power 1 (two nets joined) |

**Three "fixes" made things worse**, so for these the faulty version is the later one:

- swarm: chips dU1 and dU2 were right. The fix put ground on VDD and 12 V on VSS, confirmed with KiCad's netlist. The skill said nothing.
- vco: the AD633JRZ is an SOIC part and had the right pins. The fix gave it the PDIP pin order. Source: Analog Devices AD633 datasheet, page 5, tables 4 and 5.
- stripctl: the fix moved SDA to the pin its symbol calls GPIO43 and SCL to GPIO42. On this chip family I2C data is on even pins and clock on odd ones. It also tied the clock chip's reset to SCL.

Two more came with the fixes: wrong pin numbers on rc6m's LT5560 and Si5351A, confirmed in both datasheets and never listed by the maker.

Real faults it found that were not on the list: LEDs D1 and D3 backwards on forge (the maker turned them in the same fix), and D1 and D2 on drone, where symbol and footprint disagree.

False errors on these boards: buchla C106 and C206 "backwards" on a negative supply called `VN_L`, and picofusion U3 "no path to a supply" though two diodes feed it.

## The 10 sealed boards, opened 2026-12-26

66 errors and 195 warnings, none of them looked at while the skill was changed. No planted or known faults here, so this measures noise.

- Real: zereader's ground is in two pieces (KiCad agrees); on c2c64 a crystal pad touches a button track (KiCad's own check); supply capacitors far away on mackerel08 U15 and megadesk U4.
- False: 2 errors on pmw3610 (a capacitor between two pins of the same chip), "no capacitor on the USB supply" on zereader and lidar though it sits behind the fuse or bead, and missing USB-C resistors on powerbank, whose charger chip handles those pins itself.
- Mostly true but of little use: distances to the board edge (40 lines) and overlapping part outlines (29). Repeats: 51 lines "value differs" on two boards because the layout holds only the symbol's name, and 14 lines for clocks near connectors.

## Third test, fair as well (2026-12-26)

87 more boards from 85 repositories, with 149 faults written down from the makers' own words before any board was downloaded (`study/real_faults3.txt`, commit 75a1351). Skill frozen at 9ffca46, KiCad's own check off, only errors and warnings count.

**28 of 142 faults caught (20 %).** The two fair tests before gave 4 of 17 and 12 of 45. Together: 44 of 204, or 22 %. The fixes for gaps 34 to 45 did not raise the score on faults nobody has looked at. This test has three times as many faults as the last one, so its figure is the steadiest of the three.

Seven of the 149 do not count, because the fault is not in the files: servo (R1 sits on the buzzer, not on the servo), psvr 2 (the pull-ups are there), comms 2 (the enable has a pull-up), gamepad (the wiring is right before the fix), pickit (only the net names changed), core2 (KiCad finds nothing unconnected either) and trackball (its schematic connects nothing at all, KiCad agrees).

| Kind of fault | Caught | Missed |
|---|---|---|
| Missing or unconnected | tcu 1, jfox 1, jfox 2, airhockey 1 (the ground part), ds2, kvm 1, lima, solarpump, keystone, amplid 2, amplid 3, lepd 2, openstomp 1, shield | tcu 2 \*, capdis 3 \*, bread \*, mdb \*, meetinghub \*, hockey 2 \*, dsproj 1, dsproj 2, gridnet, digidash 1, train, pelec, amplid 1, comms 1, hottub, epaper 2, hrvbadge 2, hrvbadge 3, zamek 2, tpcharge 3, poefan 2, nrfkey 2, kvm 3, moray 2, beehive 2, terror, pdnkit 1 |
| Backwards | timepix 2, adum, ecu 2, accord, zamek 1, spf 2, digidash 2 | capdis 1, spf 1, cupwarm, princeton |
| Pin numbers or footprint wrong | poefan 1 | timepix 1, lepd2, cluster 1, ecu 1, giris 1, tpcharge 1, tpcharge 2, hockey 1, batbank 3, rheostat, supercart, max3237, treddy, allstar, ereader 1, openstomp 2, sailb1 2, poefan 3 |
| Signals or connector order swapped | rover 1 | gamma 1, canbms, giris 2, midi2ble 3, cdcbadge 1, alia, tarsus, bothat, riser, badj, lepd 3, nrfkey 1 |
| Nets joined by mistake | usbhub, sailb1 1 | psvr 1, gamma 2, bfdac 1, bfdac 2, capdis 2, esbadge, mcuboard, vuul, digidash 3 |
| Chip wired in a way that cannot work | puck 1 (one of the two regulators) | hrvbadge 1, midi2ble 1, midi2ble 2, rover 2, qssc 1, qssc 2, openrx, dosing 1, dosing 2, puck 2, einkbox 1, epaper 1, beehive 1, amplid 4, pdnkit 2, pdnkit 3, ereader 4 |
| Wrong value or above a limit | kvm 2, picothing | sunsprout, batbank 1, batbank 2, rtdm, einkbox 2, quad, zamek 3, cluster 2, epaper 3, burnwing, bldc, pcbeu, lepd 1, puck 3, giris 3, giris 4, giris 5 |
| Pins of the processor module that are taken or read at start | | moray 1, airhockey 2, calclock 1, cdcbadge 2, ereader 2, ereader 3, uzetang |
| Track too thin or too long | | dosing 3, calclock 2, cluster 3 |

\* The skill saw these six, but listed them only as information. Under the rule they are missed.

vuul's crossing tracks are reported in normal use, because KiCad's own check finds them. It was off here.

**Real faults it found that no maker listed**, still there after their fixes: on train two logic chips get their supply backwards (KiCad's netlist agrees); on qssc ten surge diodes sit backwards; on allstar two (D7, D9); on tcu the TXS0108E and on poefan the CH340C have other pin numbers than KiCad's own symbols; on esbadge the I2C bus of the two sensors has no pull-ups; on gridnet two LEDs are backwards; on tcu, epaper and poefan 12 diodes and LEDs have a symbol and a footprint that disagree about pin 1.

**False alarms.** The 87 boards give 5,078 errors and warnings, 31 for the median board. 1,276 of them are nets not yet routed on 19 unfinished boards, 1,054 are holes in solder pads. Of the 120 lines that claim a wiring fault, all were checked by hand: 24 are false (20 %), 2 are not settled (servo: the sensors may be modules with their own pull-ups) and 4 follow from trackball's empty schematic. The false ones are gap 57.

**The wiring itself is read correctly.** On 85 of the 87 boards no pin is connected differently than in KiCad's own netlist (`study/netlist_check.py`; badj lacks two pins). On trackball KiCad finds no connections either, and giris is a file KiCad does not open. So the misses are missing checks, not wrong reading.

## The written review, tested on ten of these boards (2026-12-26)

Ten boards of the third test drawn at random, one new agent each, nothing said about known faults: **11 of 18 faults caught, against 4 of 18 for the scripts alone**, and none of its 118 entries turned out false. Details and limits: `study/review_test.md`. This is the first measurement of what someone who uses the skill really gets.

## Fourth list, the third fair test of the scripts alone (2026-12-26)

27 new boards from 27 repositories, 103 faults written down from the makers' words before any board was downloaded (`study/real_faults4.txt`, commit 5bbe659, which is also the frozen skill: 149 pin sheets, less noise). KiCad's own check off, only errors and warnings count.

**13 of 103 faults caught (13 %).** Each of the 13 is gone from the report once the maker's fix is in. The fair tests so far: 4 of 17, 12 of 45, 28 of 142, 13 of 103; together 57 of 307, or 19 %. Difference to the last test: more than half of these lists come from a review of the whole board (missing protection, weak values, placement), not from a board that did not work.

| Caught | Board and fault |
|---|---|
| Missing or unconnected | ebike 1 (VIN behind its own capacitors), ebike 3 (USB data), ebike 5 (BOOT0), smk 3, glance 4 (relay driver without pull-down), bsh 1 and ebike 9 (USB without ESD protection) |
| Joined, swapped or wrong numbers | cicala 1 (divider resistor bridged), launch (SDA and SCL), venusio 1 (PCA9615), emup 1 (-12 V pin without a pad), cnc (board differs from the schematic), dilder 3 (copper into a hole) |

**The pin sheets caught none of them.** Of the chips with a fault, only six had a sheet, and those sheets did not hold the figure that mattered (BQ25185: the thermistor pin; TPS63001: the output capacitor; USB2512B, TPS2553, AP7361C, nPM1300). About 20 of the 90 missed faults are of the kind that a complete sheet finds. In normal use Claude fills in the missing sheets during the review; that part was not measured here.

**Noise is lower:** 395 errors and warnings on 27 boards, 13 for the median board (31 in the test before).

**Since repaired:** gaps 70 to 75 (`fixes.md`) find 14 more of these faults, which makes 27 of 103. The checks were written with these boards in view, so this is no fair score.

**The wiring is read correctly:** on 26 of the 27 boards every pin is connected as in KiCad's own netlist (emup lacks two pins; dilder is a file KiCad does not open).

## Fifth list, fourth fair test of the scripts, and the second blind test of the review (2026-12-28)

23 new boards, 45 faults, written down from the makers' words before any download (`study/real_faults5.txt`, commit 8666a1d; skill frozen at f34c231, 153 pin sheets). KiCad's own check on, as in normal use.

**Scripts alone: 7 of 45 (16 %).** Caught: flexgrid 1 (USBLC6 backwards), fsc 1 (source and drain exchanged), genesis 1 (3.3 V across eight nets), heat 4 (no bypass), vandimmer 2 (overlapping drills), airwriter 1 (nets not routed), hobo 3 (C8 too far). All fair tests of the scripts so far: 4 of 17, 12 of 45, 28 of 142, 13 of 103, 7 of 45; together 64 of 352, or 18 %.

**Scripts and review together, on ten of them drawn at random: 14 of 21 (67 %), nothing false among 87 entries**; 11 of 18 (61 %) without a board that held only notes. Details and limits: `study/review_test.md`. What was missed is in gaps 77 to 88.

## Sixth list, fifth fair test of the scripts, and the third blind test of the review (2026-12-28)

20 new boards, 37 faults, written down from the makers' words before any download (`study/real_faults6.txt`; skill frozen at cfaed00).

**Scripts alone: 5 of 37 (14 %).** All fair tests of the scripts so far: 69 of 389, or 18 %.

**Scripts and review together, on ten of them drawn at random: 12 of 17 (71 %), one false entry among 101.** All three blind tests: 37 of 56 (66 %), one false among 306. Details and limits: `study/review_test.md`. What was missed is in gaps 89 to 100.
