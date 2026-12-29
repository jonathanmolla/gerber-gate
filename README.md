# Gerber Gate

**Find the mistake before you pay for the board.**

A free Claude plugin that checks your finished KiCad board against how its parts really work.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/board-dark.svg">
  <img alt="A drawing of a circuit board with six mistakes marked: battery shorted by a track at the plug; MOSFET backwards, so it charges with no control; 3.3 V clock on a 2.45 V pin; processor module mirrored; chip without ground; display of the wrong type for its driver." src="docs/images/board-light.svg">
</picture>

*Six mistakes it caught on real boards, drawn here on one.*

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/numbers-dark.svg">
  <img alt="Gerber Gate and the open source engine it is built on, test figures together: 1.57 million parts read; 2.2 million connections traced; 3.38 million automatic checks passed; more than 6,300 KiCad projects; more than 42,200 schematics; more than 21,300 board layouts; more than 42,000 interference checks; more than 6,000 Gerber sets; more than 4,500 automated tests passing; 280 of 306 findings confirmed by hand; more than 1,100 problems solved; 176 old bugs kept from returning." src="docs/images/numbers-light.svg">
</picture>

### [👉 How does it do that? See how it works, in depth](#how-it-works-in-depth)

## Try it in two minutes

In [Claude Code](https://code.claude.com), with Python 3.10 or newer:

```
/plugin marketplace add jonathanmolla/gerber-gate
```

```
/plugin install gerber-gate@gerber-gate
```

Then open your KiCad project and ask:

> Check my board before I order it.

## What you get

A real pet feeder, checked by Gerber Gate:

| | It found | Without the fix |
|:---:|---|---|
| 🔴 | A track touches the battery plug | Battery shorted when you plug it in |
| 🔴 | Two tracks cross on one layer | Battery protection shorted |
| 🟠 | Processor module looks mirrored | Every pin on the wrong wire |
| 🟠 | Charger's pin numbers don't match its datasheet | Charger can't work as drawn |

🔴 certain  🟠 possible, worth checking

The maker later fixed the first two. The other two **weren't on the maker's list**.

<details>
<summary><b>See a full review, step by step</b></summary>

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

</details>

## How it compares

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/compare-dark.svg">
  <img alt="What each tool looks at. Gerber Gate covers all seven points: wiring rules, datasheets, layout, schematic against board, EMC, open source, and a published test on unseen boards. KiCad's own checks cover wiring rules, layout, schematic against board and are open source. JLCPCB's DFM check covers the layout. Traceformer covers datasheets and has an open source KiCad plugin. PCBSignoff covers wiring, and datasheets and layout in its paid reviews." src="docs/images/compare-light.svg">
</picture>

| Gerber Gate | [KiCad](https://docs.kicad.org/9.0/en/) | [JLCPCB DFM](https://jlcpcb.com/blog/free-dfm-tool) | [Traceformer](https://traceformer.io/) | [PCBSignoff](https://pcbsignoff.com/) |
|:---:|:---:|:---:|:---:|:---:|
| **Free**, in your Claude plan | Free | Free | 1 free a month, then from $20 a month | 1 free AI review a month, engineers from $99 |

## Why use it next to KiCad

- **Plain words.** What is wrong, where, and how to fix it.
- **Honest.** What it can't prove, it calls "possible".
- **Hands off.** It never changes your design.
- **Quick.** About seven minutes for a full review.

## How it works, in depth

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/steps-dark.svg">
  <img alt="Four steps. 1 Read: every part, pin, wire and track. 2 Check: fixed rules, the same result every time. 3 Think: Claude compares chips with their datasheets. 4 Report: worst first, with proof and a fix." src="docs/images/steps-light.svg">
</picture>

The idea: **scripts do the measuring, Claude does the judging.** Scripts never get tired or skip a pin. Claude can read a datasheet and understand what your board is for. Each does what it's good at.

### 1. Read

Scripts open your KiCad files directly and rebuild the whole circuit: which pin is on which net, through every sheet, label and wire. From the board they take each pad, track, via and copper area. Nothing is guessed from a picture, and nothing in your design is changed.

### 2. Check

Fixed rules then go over everything. The same board always gives the same alerts.

| Area | The kind of question it asks |
|---|---|
| **Pins** | Does the symbol have the same pin numbers as the datasheet? Is a ground pad missing? |
| **Power** | Does each supply have a source? Does a pin get more voltage than it takes? |
| **Direction** | Is a diode, transistor, battery plug or display the wrong way round? |
| **Start-up** | Is a boot or reset pin held at the wrong level when the power comes on? |
| **Layout** | Do tracks touch? Is a footprint mirrored? Is a capacitor too far from its chip? |
| **Heat and interference** | Which part gets too hot? Where can fast signals radiate? |

For **159 common parts**, the pins and limits are already stored, each with its source in the maker's datasheet.

### 3. Think

Rules only find what somebody wrote a rule for. So Claude goes through the board chip by chip:

- It opens the datasheet and compares **the maker's own circuit** with yours, part by part.
- It follows the power **from the plug to every chip**.
- It asks what happens **at start-up**, with a nearly empty battery, or when a cable is pulled out.
- Where a limit matters, it **calculates** instead of guessing.

*An example:* on one board it worked out that the supply would get stuck at about **2.6 V** after USB is unplugged, so the board could hang. The maker's own figure was **2.57 V**.

### 4. Report

A finding only counts with **proof**: the place on your board, and the datasheet line or calculation behind it. What can't be proven is marked "possible". You get one list, worst first, and for each point what is wrong, what would happen and how to fix it.

You won't get a "passed" stamp. No check can promise that, and you should know what only a prototype can show.

### How we know it works

We take boards whose makers later fixed a mistake, and go back to the version **before** the fix. Claude reviews that version without being told that anything is wrong. Then every finding is checked by hand. The [test results](docs/real-faults.md) are open for anyone to read.

---

KiCad 5 to 10 · Tested on Windows and Linux · [MIT licence](LICENSE) · [Progress](docs/progress.md) · [For developers](docs/notes.md)

Update with `claude plugin update gerber-gate@gerber-gate`. Order a prototype first, as with any new board.
