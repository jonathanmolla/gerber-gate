# Teaching PCB Verify to find real faults

Status: approved by the owner on 2026-12-22. Steps 0 and 1 are planned in `../plans/2026-12-22-answer-key-power-heat.md`.

"Owner" marks what the owner decided. "My call" marks a proposal the owner can change.

## Why

The app's concept is right, but its ability is lacking (owner). On 2026-12-22 it ran on four KiCad demo boards. Three gave results, and every failure came from KiCad's own rules or the manufacturer's limits. The physics checks failed nothing.

Part of that is deliberate. In automatic mode, `analyse.power()` turns every power or heat failure that has a number into "inconclusive", because it compares against design goals and estimated loads. The caution is honest, but it means these checks can't fail a board on a number, however bad the number is.

**Success (my reading):** the app catches costly mistakes that KiCad misses, puts them at the top, and doesn't cry wolf.

## Goals

1. An answer key: boards whose faults are known.
2. A score that shows what the app catches, misses and wrongly flags.
3. Better checks for power and heat, then fast signals, then wrong or missing parts (owner's order).
4. A small learned model that ranks findings by how much they matter.

**Not in this plan:** fine-tuning a language model, designing or repairing boards, radio, new Altium work, and new screens.

**This has failed if:**
- the score rises because limits were loosened or checks were fitted to the test boards;
- the learned model can turn a failure into a pass;
- the owner has to fill in specifications again.

## Approaches considered

| | Trade-off |
|---|---|
| A. Score and improve the checks | Cheapest and easiest to explain. Real faults can still be buried under minor ones. |
| **B. A, plus a small ranking model (owner's choice)** | Also fixes the noise. Needs a few hundred scored findings, and can't find a fault that no check raises. |
| C. Fine-tune a language model | Could find new kinds of fault. Needs thousands of examples and a rented graphics card. Revisit once B shows what is still missed. |

## The answer key

| Source | First target (my call) | Strength | Weakness |
|---|---|---|---|
| Planted faults | 10 boards, about 100 power and heat cases | The answer is certain | Artificial |
| Real mistakes | 15 across all three fault types | Best evidence | Slow to collect |
| Lab measurements | Those already in `references/`, plus the owner's meter readings | Tests the physics itself | Scarce |

**Planted faults.** A script changes one thing on a copy of a good board and records what, where and how badly.

| Round | Faults |
|---|---|
| 1. Power and heat | Supply track narrowed, vias removed from a supply path, ground pour split or necked, regulator's cooling copper removed |
| 2. Fast signals | Slot in the plane under a pair, pair lengths mismatched, wrong width for the impedance, return vias removed, long stub |
| 3. Parts | Capacitor missing or too small, wrong charge or feedback resistor, supply outside the chip's range, USB-C resistors missing or shared |

- Each fault comes in three strengths: harmless, borderline and harmful. Harmless versions test for false alarms.
- What counts as harmful comes from a published limit or a formula with stated loads, worked out separately from the check being tested. Otherwise the app would be marking its own work.
- The app sees only what a user would upload: the board and its parts list. It never sees the loads or the answer.
- Each changed board must still open in KiCad. KiCad's own rule check runs before and after, so we can count the faults KiCad misses.

**Which boards (added after approval, 2026-12-22).** A survey found that only 1 of 17 KiCad demo boards has a supply whose current a datasheet backs. Small boards also can't hold a harmful power fault: at 0.35 A, a 0.1 mm track warms by about 6 °C. The power and heat boards are therefore chosen from open-source designs with documented currents, and at least 6 of the 10 carry 2 A or more.

**Real mistakes.** A case needs the board before the fix, the board after it, and the designer's own statement of what was wrong. A changed file alone is not proof.

**Every board** is stored as a link, fixed commit, file hash and licence, as `references/cases.toml` already does. Board files are downloaded, not copied into the repo.

**Hidden boards.** About a third of the board designs are set aside before any scoring. All versions of a design stay on the same side. The hidden set runs only at the end of a round, and every run is logged.

## The score

A finding matches a fault when it is the right kind, names the affected net or part or lies within 5 mm of it (my call), and was not already there on the unchanged board.

| Result | Meaning |
|---|---|
| Caught | A matching finding that fails the board |
| Flagged | A matching "inconclusive" finding |
| Missed | No matching finding |
| Wrongly passed | The check for that fault says "pass". The worst result |

Targets for harmful faults on the hidden boards (my call, reviewed after the first baseline):

- none wrongly passed;
- at least 80% caught or flagged within the top five findings;
- harmless changes cause no new failure in at least 95% of cases.

Good boards may contain real faults, so findings on unchanged boards are not counted as false alarms automatically. The top five on each board are checked by hand, and unclear ones are left out of the score.

Results are always reported per fault type with the number of cases. About 100 planted faults show clear gaps, not precise percentages.

## Improving the checks

Each session: read the short score table, pick the most costly group of misses, find the cause, write a failing test, fix the check, then score again.

The first fix to try is the "inconclusive" problem. A power result may fail a board when both are true:

1. The limit is published, such as the chip's minimum supply voltage, not a design goal such as "3% drop".
2. It fails across the whole plausible range of load current, not only at one estimate.

Everything else stays inconclusive. This keeps the existing rule that estimates can't fail a board. Any new limit goes into `references/rules.md` with its source.

## The ranking model

- **Job:** order the findings. It can't change a verdict, hide a finding or make a board pass.
- **Starts when:** there are at least 300 labelled findings from at least 15 board designs (my call). Until then, a simple written order is used.
- **Kind:** logistic regression written with NumPy, which the app already needs (my call). It trains on the laptop, and its reasons can be read.
- **Learns from:** the kind of check, how far past the limit, how certain the inputs are, how much current or speed is involved, and how often that finding repeats.
- **Ships only if** it beats the written order on boards it has not seen. If it doesn't, the written order stays.

## Limits we work within

- **Laptop:** no NVIDIA card and 16 GB of memory. Two of the four demo boards took about 90 seconds and two hit the 100-second limit, with all four running at once. The scorer therefore runs only the analyzers a case needs, skips unchanged results, and can resume after a stop. Large batches run while the owner is away.
- **Claude Pro allowance:** scripts do the bulk work and print a short table plus the worst misses. No teams of agents.
- **Python and NumPy only**, as now.

## Order of work

| Step | Done when |
|---|---|
| 0. Repairs | Circuit simulation works on KiCad's Python, the tests set their own thread limit, and all tests pass on that Python |
| 1. Answer key and score, power and heat | About 100 cases on 10 boards have a first score, saved before any check is changed |
| 2. Improve power and heat | Targets met on the hidden boards, or the reason they can't be is written down |
| 3. Fast signals: cases, score, improve | Same |
| 4. Parts: cases, score, improve | Same |
| 5. Ranking model | It beats the written order, or is left out |

Each step is useful by itself, so stopping early still leaves a better app. After each step passes its tests, the installed copy is updated so the desktop shortcut gets the improvement, and the work is pushed to GitHub.

**Why step 0 exists:** two of the six tests in `test_gates_tools.py` fail on KiCad's Python and pass on another one. That Python ignores the path setting used to start the simulator, so circuit simulation doesn't start there. The original project has the same bug.

## Left to the builder

File layout inside a new `bench/` folder, the case file format, which open-source boards to use, and how results are stored.

## Would help, but not required

One meter reading from the owner's charging board: while it charges, the voltage between U2's battery output and the battery connector, and the charge current.
