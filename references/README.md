# Reference boards

Where each rule and limit comes from is in [rules.md](rules.md).

Open-source boards with results published by someone else. The checker is tested against them, so a mistake in its physics shows up as a disagreement.

```powershell
$env:PYTHONPATH = "."; python tests/check_references.py
```

## Rules for adding a board

1. The board file is public, at a fixed commit, and its licence allows this use.
2. The result is published, with enough detail to repeat it: loads, contact points, temperature, copper thickness.
3. The result was produced independently of this project.
4. It is labelled by what it is: `measured` (an instrument on a real board) or `solver` (another program's calculation). The two are never mixed.
5. A board is not removed because we disagree with it.

## What is in it

| Board | Evidence | Result |
|---|---|---|
| Glasgow revC3, 6 rails, 61 pins | `solver`: HyperLynx PI | Every pin agrees within the stated uncertainty. The largest drop is 12.3 mV against 11.9 mV. |
| Kettle heater, one wide spiral | `solver`: its author's 2-D solver | 69.0 mΩ against 65.4 mΩ |

## Compared with lab measurements

These are real instruments on real boards. "Blind" means the prediction was written down before the measurement was looked at.

| Board | Measured by | Blind? | Result |
|---|---|---|---|
| Antmicro signal integrity test board, two lines with stubs left open | Network analyzer | Yes, first prediction | Reflection off by 0.070 and 0.108 on average, on a scale of 0 to 1. Strongest reflection predicted near 4.6 and 1.95 GHz, measured near 5 and 2 GHz. |
| Same lines, predicted with the stubs shorted | Network analyzer | Yes, second prediction | **Wrong:** off by 0.34 and 0.38. The parts that short the stubs are marked "do not populate". The app now respects that mark by itself, and gives 0.071 and 0.110. |
| Same board, two meandered lines | Network analyzer | Yes | Off by 0.14 and 0.16, and the measured dips near 4 GHz were not predicted. Which measurement belongs to which meander is not certain. The lab data also shows up to 0.5 dB of gain, which a passive line cannot have. |
| RF energy harvester patch antenna | Network analyzer | No | 2.43 GHz against 2.48 GHz |
| 19 FR-4 boards from published thermal tests (cited by KiTherm) | Thermocouples and similar | No | Temperature rise 14% low on average, 17% average error, 42% low at worst (TI AN-1520 multilayer) |

The older heat model was off by a factor of two on some of these boards, in both directions. It was replaced. Because the new one was adjusted while looking at the same 19 boards, those numbers are not a fair test of a new board.

No lab measurement of voltage drop, crosstalk or supply impedance has been found yet that comes with its board file. Those parts are only checked against formulas and other solvers.

## What it has caught

- Unpopulated parts were simulated as if fitted (Antmicro board).
- Heat was shared over a part's pads by area, which made power transistors read 75% too hot.
- The kettle heater first came out at 3.1 mΩ. Wide tracks drawn as many short pieces, as curves are, were being shorted together, so voltage drop was too low. Fixed, with three new tests in `tests/test_copper.py`.

## Looked at and left out

| Source | Why |
|---|---|
| manuelkasper/kxusbc2, 5 mΩ Kelvin measurement | The measured board belongs to the radio it plugs into, and its layout is not in the repository |
| jlcjak/fastest_kettle, 29.5 s boil time | A real measurement, but of boiling water, which this tool does not model |
| WayriCAD benchmarks | Formulas, not boards. The same kind of test is already in `tests/`. |
| leonahi/DUTchMate | Measures logic levels, not copper |
