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
