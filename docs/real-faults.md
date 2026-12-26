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
