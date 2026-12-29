# Gerber Gate

**Find the mistake before you pay for the board.**

KiCad checks that your board matches your schematic. It doesn't know what your chips need. Gerber Gate does the part a friend with experience would do: it reads your finished design, compares it with how the parts really work, and tells you what to fix, in plain words, before you order.

It is a free plugin for Claude. Ask it "check my board before I order it", and it does the rest.

| **4,769** | **232** | **100,340** | **7 of 10** | **1 in 306** |
|:---:|:---:|:---:|:---:|:---:|
| automated tests, all passing | real boards it was built and tested on | pin connections read | known mistakes found in the latest blind test | findings that turned out false |

## The kind of mistake it finds

All of these come from real boards that people had designed and shared:

- A power chip with **no ground at all**. Its only ground pin is the pad underneath, and the footprint didn't have one.
- A MOSFET placed **backwards**, so the battery was charged straight through it with no control.
- A battery charger whose heat pad was wired to **5 V instead of ground**.
- Five pull-up resistors with **both ends on the same net**, which joined the 3.3 V supply to the data lines.
- A pet feeder with its **battery shorted** by a track that touches the plug, ahead of the fuse.
- A processor module whose footprint was **mirrored**, so every pin would land on the wrong side.
- A USB hub with a **3.3 V clock on a pin that takes 2.45 V** at most.
- A four-digit display of the **wrong polarity** for its driver chip. No digit could ever light up.
- A connector wired in **reverse order**, so every plug-in module would get its power on the wrong pin.
- A smart ring whose motion sensor had its **data and clock lines on the wrong pins**. The maker hadn't noticed.
- A motor board that tied its own 5 V to **your computer's USB port**.
- A 3.3 V track running **straight across eight signals**: eight short circuits on one board.
- A board that could **hang after USB is unplugged**. The review worked out a stuck supply of about 2.6 V from the datasheets. The maker's own figure was 2.57 V.

## Watch it check a board

### A wireless cup warmer

This is a real review, shortened. The board is a wireless cup warmer with 58 parts that its maker shared on GitHub.

**You ask:**

> Check my board before I order it.

**1. It reads the whole design.** Every part, every pin and every connection, in the schematic and on the board.

**2. It checks the wiring.** On this schematic, the current version raises three alerts:

```
error    Z3 (SMBJ15A) is backwards: it conducts from VOUT_12V straight to SYS_GND
error    Z4 (SMBJ18A) is backwards: it conducts from VRECT straight to SYS_GND
warning  Possible: Z1 (SMF13A Z1) is backwards: it holds AC1 at about 0.7 V
         instead of clamping it only when the voltage is too high
```

**3. Claude opens the datasheets.** It compares all 40 pins of the wireless power chip with its datasheet, and the circuit around it with the chip maker's reference design.

**4. You get a list, worst first, with the fix for each:**

| | What is wrong | What would happen | What to do |
|---|---|---|---|
| **Critical** | Surge diode Z1 is in backwards | The receiver probably won't power up, and Z1 can overheat | Swap its two connections |
| **Critical, possible** | On Z3 and Z4, the pad numbers and the printed markings disagree | An assembly service could fit them backwards and short both supplies to ground | Connect the supply to pad 1 and ground to pad 2 |
| **High** | The capacitor across the coil is missing | The charging pad may not notice the cup warmer | Add about 3.3 nF, as in the chip maker's reference design |
| **High** | The heater switches on at full power, 12 W | The chip allows 2.5 W at power-up, so it may restart over and over | Switch the heater on slowly |

The full list has six more points. It also says what was fine (all 40 pins of the main chip) and what only a prototype can show (how well the coil is tuned).

**Was it right?** Claude was given the board as it was before the maker's own repair, and wasn't told that anything was wrong. It pointed at the same three diodes that the maker went on to turn round. On the repaired board, all three alerts are gone.

### A pet feeder with a battery

39 parts, also shared on GitHub. These are some of the alerts that the automatic checks raise in seconds, before Claude even starts to read:

```
error    Different nets touch each other: pad 1 [BATT_P] of J1
         and track [BATT_N] near (52.0, 34.0)
error    Tracks of different nets cross on one layer:
         [BATT_N] and [OD_GATE] near (17.0, 33.3)
error    Possible: the footprint of U1 is the mirror image of the
         Waveshare ESP32-C6-Zero: its two pin rows have changed places
error    Possible: U2 (TP4056) has other pin numbers than its datasheet:
         pin 7 is CE here and CHRG in the datasheet; pin 1 is CHRG here
         and TEMP in the datasheet ...
warning  Possible: LED_CHG1 (RED) is backwards
```

In plain words:

| What is wrong | What would happen | What to do |
|---|---|---|
| A battery track touches the other battery pin | The battery is shorted the moment you plug it in | Move the track away from the plug |
| Two tracks cross on the same layer | The battery's protection circuit is shorted as well | Move one of them |
| The processor module's footprint is mirrored | Every pin of the module meets the wrong wire | Exchange the two rows of pads |
| The charger's symbol has the wrong pin numbers | The charger can't work as drawn | Correct the symbol from the datasheet |

**Was it right?** The maker later fixed the two shorts, and on the repaired board both alerts are gone. The other two **weren't on the maker's list**: they are still in the repaired version.

## Better with every test

Three times, Claude used Gerber Gate to review ten boards it had never seen, without being told that anything was wrong. We had written the known mistakes down beforehand, in the makers' own words.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/progress-dark.svg">
  <img alt="Known mistakes found on boards it had never seen: 61 percent in the first test, 67 percent in the second, 71 percent in the third. The goal is 70 percent." src="docs/images/progress-light.svg">
</picture>

And it finds more than the makers did. In the latest test alone it reported **43 real problems that weren't on the makers' lists**.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/findings-dark.svg">
  <img alt="Of 306 findings, 280 were confirmed by hand, 25 could not be settled from the files, and 1 was false." src="docs/images/findings-light.svg">
</picture>

## Built on real boards, not on theory

Gerber Gate was developed and tested on **232 real KiCad boards** that people shared, from small sensor boards to motor controllers and flight electronics. Together they hold **24,632 parts and 100,340 pin connections**.

It also knows the pins and limits of **159 common parts** by heart, and looks up the rest in their datasheets.

## Tested 4,769 times before it reaches you

Before a new version goes out, **4,769 automated tests** in 375 files have to pass, and they all do. More than 560 of them were written for Gerber Gate: wrong circuits that it has to catch, and right ones that it has to leave alone. The others came with the open-source project it is built on.

After that, separate AI testers try to fool it with circuits of their own. In the latest round they built **578 new cases**, and almost everything they found was repaired before release.

## Standing on strong shoulders

Gerber Gate is built on [kicad-happy](https://github.com/aklofas/kicad-happy) by Andrew Klofas, an open-source project that reads KiCad files. Its author has tested it on thousands of real projects. These are kicad-happy's own published figures, for version 3.0.3, the one Gerber Gate started from:

| kicad-happy's own tests | |
|---|---:|
| Open-source KiCad projects | 6,130 |
| Schematic files analysed | 42,100 |
| Board files analysed | 21,224 |
| Gerber folders analysed | 6,067 |
| Radio interference (EMC) analyses | 42,100 |
| Circuit simulation (SPICE) runs | 42,100 |
| Parts read | 1,554,985 |
| Nets traced | 2,186,450 |
| Automatic comparisons with earlier results | 3,380,568, all passed |
| Guards against old bugs coming back | 176, all passed |
| Reported problems solved | 1,060 |

They make sure that the reading of a board stays steady from version to version. How it is done is described in [its validation report](https://github.com/aklofas/kicad-happy/blob/main/VALIDATION.md). On top of that, Gerber Gate adds its own checks, the figures for common parts, and the blind tests above.

## How it compares

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/compare-dark.svg">
  <img alt="What each tool looks at. Gerber Gate covers all seven points: wiring rules, datasheets, layout, schematic against board, EMC, open source, and a published test on unseen boards. KiCad's own checks cover wiring rules, layout, schematic against board and are open source. JLCPCB's DFM check covers the layout. Traceformer covers datasheets and has an open source KiCad plugin. PCBSignoff covers wiring, and datasheets and layout in its paid reviews." src="docs/images/compare-light.svg">
</picture>

| | Made for | What it costs |
|---|---|---|
| **Gerber Gate** | The whole design: will this board do its job? | Free. It runs in your own Claude plan, on as many boards as your plan allows |
| [KiCad's own checks](https://docs.kicad.org/9.0/en/) | Connections, distances and board rules | Free |
| [JLCPCB's DFM check](https://jlcpcb.com/blog/free-dfm-tool) | Can the factory make it? | Free |
| [Traceformer](https://traceformer.io/) | Schematics against datasheets | One free review a month, then from $20 a month |
| [PCBSignoff](https://pcbsignoff.com/) | AI review, and paid reviews by engineers | One free AI review a month; engineers' reviews from $99 |

They go well together. KiCad and your board maker check that the board can be **made**. Gerber Gate looks for the reasons why it wouldn't **work**.

## Why you'll want it next to KiCad

- **It explains itself.** Every finding says what is wrong, where, and what to do about it.
- **It's honest.** What it can't prove, it calls "possible". It never stamps your board "passed" or "failed".
- **It gets to the point.** On a typical board its automatic checks raise about a dozen alerts, so you read what matters.
- **It keeps its hands off your design.** It reads your files and never changes your board.
- **It knows more than wiring.** Datasheet limits, heat, fast signals and radio interference are part of the same check.
- **It's free and open.** MIT licence, for KiCad 5 to 10.

## Try it in two minutes

You need [Claude Code](https://code.claude.com), Python 3.10 or newer, and a KiCad project. Type these two lines in Claude Code, one after the other:

```
/plugin marketplace add jonathanmolla/gerber-gate
```

```
/plugin install gerber-gate@gerber-gate
```

It is tested on Windows and Linux, and macOS uses the same scripts. To get the newest checks later, run `claude plugin update gerber-gate@gerber-gate` in a terminal and start Claude Code again.

Then open your KiCad project folder in Claude Code and ask:

> Check my board before I order it.

If KiCad 8 or newer is installed, Gerber Gate runs KiCad's own design rule check too, on a copy.

## Good to know

A full review takes about seven minutes. Gerber Gate is your second pair of eyes before you order, and it works best together with KiCad's own checks and a prototype. How we tested it is written down openly in [the test results](docs/real-faults.md), and [the progress report](docs/progress.md) shows how far it has come.

Got a board with a story? Tell us what went wrong. Every real mistake makes the next check better.

Free under the MIT licence. See [LICENSE](LICENSE).

For developers: run the tests with `python run_tests.py`. The [working notes](docs/notes.md) explain how everything fits together.
