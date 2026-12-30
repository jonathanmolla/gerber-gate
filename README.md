# Gerber Gate

**Find the mistake before you pay for the board.**

KiCad PCB design review with Claude: a free plugin that checks your schematic and board against the datasheets before you order.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/board-dark.svg">
  <img alt="A drawing of a circuit board with six mistakes marked: battery shorted by a track at the plug; MOSFET backwards, so it charges with no control; 3.3 V clock on a 2.45 V pin; processor module mirrored; chip without ground; display of the wrong type for its driver." src="docs/images/board-light.svg">
</picture>

*Six mistakes it caught on real boards, drawn here on one.*

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/numbers-dark.svg">
  <img alt="Gerber Gate and the open source engine it is built on, test figures together: 1.57 million parts read; 2.2 million connections traced; 3.38 million automatic checks passed; more than 6,300 KiCad projects; more than 42,200 schematics; more than 21,300 board layouts; more than 42,000 interference checks; more than 6,000 Gerber sets; more than 4,500 automated tests passing; more than 1,100 problems solved; 176 old bugs kept from returning." src="docs/images/numbers-light.svg">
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

## Help make it better

Did it miss a mistake, raise a false alarm, or do you have an idea for a new check? **[Open an issue](https://github.com/jonathanmolla/gerber-gate/issues/new)** and tell us. The most useful reports say which part or net it was about, and what you expected. Only attach board files that you're happy to make public.

⭐ **Did it save you a board?** Give it a star, so that other makers can find it too.

## How it works, in depth

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/steps-dark.svg">
  <img alt="Four steps. 1 Read: every part, pin, wire and track. 2 Check: fixed rules, the same result every time. 3 Think: Claude compares chips with their datasheets. 4 Report: worst first, with proof and a fix." src="docs/images/steps-light.svg">
</picture>

This part is for engineers. Jump to: [Pipeline](#the-pipeline) · [Netlist](#rebuilding-the-netlist) · [Copper](#rebuilding-the-copper) · [Pin sheets](#pin-sheets-datasheets-as-data) · [Mirrored footprints](#finding-a-mirrored-footprint) · [Heat and current](#heat-and-current) · [EMC](#emc) · [Claude's review](#claudes-review-and-the-evidence-gate) · [Findings](#anatomy-of-a-finding) · [Testing](#how-it-is-tested)

### The pipeline

```
.kicad_sch ──> analyze_schematic ──> schematic.json ──┐
                                                      ├──> cross_analysis   schematic against board
.kicad_pcb ──> analyze_pcb ────────> pcb.json ────────┤──> analyze_emc      40+ EMC rules
      └──> kicad-cli DRC, on a copy ─────┘            └──> analyze_thermal  junction temperatures
                                                                  │
datasheets, reference designs ──> Claude, chip by chip <──────────┘
                                        │
                                deep_review.json ──> evidence gate ──> report
```

Everything above Claude is plain Python. It uses no AI, so the result is repeatable: two runs on the same files give the same findings. Claude reads the JSON and the datasheets, never a screenshot. If KiCad 8 or newer is installed, its own design rule check runs on a temporary copy, once with the saved copper areas and, where KiCad supports it, once with refilled ones. That exposes a board whose saved copper is out of date.

### Rebuilding the netlist

KiCad's schematic file stores drawings, not connections. Gerber Gate rebuilds the connections itself:

- Every pin, wire end, label, junction and power symbol becomes a node with the key `(sheet, x, y)`. Coordinates are whole numbers in KiCad's own unit of 100 nm, so there are no rounding errors.
- A **union-find** structure merges nodes that are connected. A 5 mm grid index finds labels and junctions that sit in the middle of a wire, without testing every wire against every point.
- Labels, sheet pins and buses then join nets across sheets, following KiCad's own rules for which name wins.
- Points that lie within **0.01 mm** of each other but don't connect are reported as near misses. On screen, they look connected.

### Rebuilding the copper

The board gets the same treatment, by geometry. Pads, tracks, arcs, vias and filled areas on each layer are nodes, and copper closer than 0.005 mm counts as touching. A net that falls apart into several islands has an open connection. The pads' nets are then compared with the schematic, pin by pin.

### Pin sheets: datasheets as data

A pin sheet is one datasheet turned into rules a script can check. **159 parts** come with the plugin, and Claude can fill in more during a review. This is an excerpt for the TP4056 charger:

```json
{"part": "TP4056", "package": "SO(IC|P)-?8", "source": "NanJing Top Power TP4056",
 "pins": [
  {"number": "1", "name": "TEMP", "page": 2, "on": ["ground", "signal"], "volts": {"absolute": 10}},
  {"number": "2", "name": "PROG", "page": 2, "on": ["signal"],
   "needs": [{"part": "resistor", "to": "ground", "min": "1.2k"}]},
  {"number": "4", "name": "VCC", "page": 3, "volts": {"min": 4, "max": 8, "absolute": 8},
   "needs": [{"part": "capacitor", "to": "ground"}]}]}
```

Each entry names its datasheet page. A sheet without a source or page is refused.

| Rule | What it compares |
|---|---|
| **DT‑001** | Pin numbers of the symbol against the datasheet's table for this package |
| **DT‑002** | What a pin is on (ground, supply, signal, open) against what `on` allows. It looks through beads, fuses, net ties and closed jumpers |
| **DT‑003** | The net's voltage against the limits. Above `absolute` is an error, outside `min` to `max` a warning. It also handles limits relative to another pin, such as VDD + 0.3 V |
| **DT‑004** | Parts that `needs` asks for. Parallel capacitors are added up, and parallel resistors combined, before the value is compared |
| **DT‑005** | Boot pins at the wrong level. For reset pins, the RC time `t = C / Σ(1/R)` against the time the datasheet asks for |

For DT-003, a net's voltage comes only from its name, such as `+3V3`, or from your settings file. Estimates are left out on purpose: if the voltage isn't stated, the rule stays silent instead of guessing. A separate check calculates each regulator's output from its feedback divider, `Vout = Vref · (1 + Rtop / Rbottom)`, and reports it when it is more than 10 % away from what the net's name says.

### Finding a mirrored footprint

A mirrored footprint passes every design rule check, because its nets are all correct. Only the geometry is wrong. Gerber Gate stores the pin rows of **11 common processor modules** and works like this:

1. Match pins by **name**, not number. At least 8 pins, and 70 % of the names that occur only once, have to match.
2. Lay the real module over the footprint's pads with a **least-squares fit** that may turn and move it, but not mirror it.
3. If the worst pad is more than **1.3 mm** off (half a pin pitch), try again with the module mirrored, and with one row turned round.
4. If one of those fits, that is the mistake. The report says which.

The row distance is tried from 8 to 33 mm in steps of 0.1 mm, so a footprint with the wrong row spacing is found too. For ordinary chips, a simpler test adds up the angle from pad to pad: every chip counts counter-clockwise, so a clockwise footprint is mirrored.

### Heat and current

- **Junction temperature:** `Tj = Ta + P · RθJA · k`. The loss `P` comes from the regulator's voltages and estimated load, and `RθJA` from the package. The factor `k` runs from 1.0 down to 0.4 and depends on the thermal vias under the chip. Above the limit is an error, within 15 °C of it a warning.
- **Track width:** compared with IPC-2152 figures for 1 oz copper and a 10 °C rise, for example 0.5 mm for 1 A and 1.8 mm for 3 A.

These are estimates, not simulations.

### EMC

More than 40 rules in 18 categories, each with its threshold and source in the [rule reference](skills/emc/references/pcb-emc-rules.md). Some of the physics behind them:

| Check | Formula or limit |
|---|---|
| Radiation from a current loop | `E = K · f² · A · I / r`, with K = 2.632 · 10⁻¹⁴ above a ground plane |
| Harmonics of a switching converter | Trapezoid spectrum with corners at `1/(π·τ)` and `1/(π·tr)` |
| Resonance between two planes | `f = c / (2·√εr) · √((m/L)² + (n/W)²)` |
| Ground via spacing | λ/20 at the highest frequency; a warning at more than twice that |
| Skew in a differential pair | 25 ps for USB high speed, 5 ps for USB SuperSpeed, 20 ps for HDMI |
| Capacitor to chip | Warning above 5 mm, error above 8 mm |

They show where a board is likely to radiate. They don't replace a measurement in a test lab.

### Claude's review and the evidence gate

Rules only find what somebody wrote a rule for. So Claude goes through the board chip by chip, with the scripts' data and the datasheet side by side:

- the **reference circuit**, value by value, at every pin
- **unused pins**: open, grounded or pulled up, as the datasheet wants
- the **moment of start-up**: what each output does during reset and in the bootloader, and whether an outside resistor wins against the one inside the chip
- the **supply path**, from the plug to each regulator
- **abnormal cases**: battery reversed or nearly empty, one supply off, cable plugged in under power

Where a limit has to be calculated, Claude writes a small script and cites its result. *An example:* on one board it worked out that a supply would get stuck at about **2.6 V** after USB is unplugged, so the board could hang. The maker's own figure was **2.57 V**.

An AI can sound sure and be wrong, so these findings pass a **gate**, which is an ordinary script again:

1. Each finding must name a part, net or pin **and** a source: a datasheet quote or a calculation.
2. Every part, net and pin it names must exist in the design data.
3. The quote is looked up **on the cited page** of the datasheet PDF, when the PDF is there.
4. What fails goes into `quarantined`, with the reason. It is shown as unverified, never dropped in silence.

### Anatomy of a finding

Every script writes the same structure, so each claim can be traced. This is a real one, shortened:

```json
{
  "rule_id": "DT-001",
  "severity": "error",
  "confidence": "datasheet-backed",
  "evidence_source": "datasheet",
  "summary": "Possible: U2 (TP4056) has other pin numbers than its datasheet: pin 7 is CE here and CHRG in the datasheet; ...",
  "components": ["U2"],
  "nets": ["CHRG_L", "STDBY_L", "TEMP_NC", "VBUS"],
  "recommendation": "Compare the pin table of U2 once more, for exactly this package, and correct the symbol.",
  "datasheet_source": "NanJing Top Power TP4056, page 2"
}
```

- `severity` says how bad it would be: `error`, `warning` or `info`.
- `confidence` says how it is known: `deterministic`, `datasheet-backed` or `heuristic`.
- "Possible" in the text means that something outside the files could still explain it.

There is no "passed" or "failed" for the whole board. You get the findings and decide.

### How it is tested

- **Automated tests:** small circuits with a known mistake that has to be reported, and correct ones that have to stay silent.
- **Blind tests:** we take boards whose makers later fixed a mistake, and go back to the version **before** the fix. The mistakes are written down first, from the maker's own words. Claude then reviews the old version without being told that anything is wrong, and every finding is checked by hand.

The [test results](docs/real-faults.md) and the [method](docs/study/review_test.md) are open for anyone to read.

---

KiCad 5 to 10 · Tested on Windows and Linux · [MIT licence](LICENSE) · [Progress](docs/progress.md) · [For developers](docs/notes.md)

Update with `claude plugin update gerber-gate@gerber-gate`. Order a prototype first, as with any new board.
