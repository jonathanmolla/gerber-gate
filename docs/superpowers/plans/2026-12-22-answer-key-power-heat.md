# Answer Key and First Score (Power and Heat) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Repair the two known problems, then build an answer key of boards with known power and heat faults and save the app's first honest score.

**Architecture:** A new `bench/` package plants faults in copies of good boards, works out how harmful each one is with its own formulas, runs the app's power analyzers, and matches findings to faults. It only reads from `pcbverify`; the app never imports `bench`.

**Tech Stack:** Python 3.11 (KiCad 10's own), NumPy, `unittest`, `kicad-cli`.

**Spec:** `docs/superpowers/specs/2026-12-22-find-real-faults-design.md`. This plan covers steps 0 and 1. Steps 2 to 5 get their own plans, because the first score decides what they contain.

## Global Constraints

- Python and NumPy only. All tests pass on KiCad's Python.
- The app sees only the board and its parts list, never the loads or the answer.
- `bench/truth.py` must not import `pcbverify`.
- Every board: link, fixed commit, SHA-256, licence. Board files are downloaded, never committed.
- About a third of the board designs are hidden. Every hidden run is logged.
- No limit is loosened and no check is changed in this plan, except the simulator start-up.
- No AI attribution in commits or files. `charging-board/` stays out of Git.
- At most 3 solver processes at once (16 GB laptop).

## What the survey showed (2026-12-22)

- 1 of 17 KiCad demo boards has a supply whose current the app can back with a datasheet, so demos can't be the main source.
- A 0.1 mm, 35 µm outer track warms by about 6 °C at 0.35 A, 61 °C at 1 A and 296 °C at 2 A (IPC-2221). Harmful track faults need boards that carry about 2 A or more.

## Changes after the first board search (2026-12-22)

The first search found 4 qualifying boards, listed in `bench/board-search.md`. Three of the four carry the supply in pours, so narrowing existing tracks alone would plant almost nothing.

1. **New fault, `thin_path` (Task 6).** In a private copy, keep the supply's pours out of a corridor between source and load, so that the current must take one narrow strip. This is the real mistake of sending a large current through a thin piece of copper. The strip's width and length are chosen and judged with `truth.track_rise(..., length=...)` as in Task 5. It is matched like a track fault. `neck_ground` uses the same method on the return path.
2. **`volts_min` becomes optional (Task 4).** Either `volts_min` and `volts_min_basis` are both given, or neither. No board gets a minimum voltage that nobody published. Without one, a fault is judged by temperature only.
3. **Still needed:** 6 more boards, including at least 3 with a linear regulator whose theta-JA is published for the smallest copper area.

## Owner's decisions (2026-12-23)

- **Go on without regulator boards.** Overheating regulators are not scored. Every score must say so.
- **Accept about 36 cases** instead of 60 or more. The "fewer than 60: stop" rule no longer applies. Every score must give the number of cases by strength and method, and say that ground faults are barely tested.
- Tasks 5 and 6 are built from `docs/superpowers/specs/2026-12-23-planting-faults-design.md`, which wins over the text below. `strip_cooling` is left out.

- **Relaxed rules for a second round of boards.** Dropped: the current KiCad format and the quotas. Allowed with a label, and scored separately: 1 oz copper assumed, and a theta-JA from another maker's part in the same package. Boards from Altium, Eagle and other software are allowed. Kept: a stated current, an open licence, a fixed version, different designs and a hidden set.
- **Second round so far:** bb-buck, hku, pwm-inductive, aux-ps, bb-ldo, mppt-2420-hc, pwm-2420-lus, olimex-dcdc50, tf-dc-v2, tf-perf-dc and tf-stepper from `bench/board-search.md`. It gets its own file, hidden split and seal; the first ten boards don't change.
- **Paused on 2026-12-23.** Task 5a (`bench/copper.py`, `bench/plant.py` with `narrow`) is coded but not yet tested independently.

## Review Focus

1. A narrowed track has a parallel path through a pour, so the "fault" does nothing: it must not be planted (Task 5).
2. A board that can't hold a harmful version: skipped with the reason, never forced to an unrealistic width (Task 5).
3. A run is stopped halfway or a case times out: it resumes, and unfinished cases are shown separately, never counted as caught or missed (Task 8).
4. A finding that was already on the unchanged board: earns no credit (Task 7).
5. A download is missing or has changed: that board is refused by name and the others still run (Task 4).

## Files

| File | Job |
|---|---|
| `bench/truth.py` | Formulas that decide how harmful a fault is |
| `bench/boards.py`, `bench/boards.toml` | Base boards, their documented loads, fetching |
| `bench/plant.py` | Makes one faulty copy |
| `bench/score.py` | Matches findings to a fault |
| `bench/run.py` | Command line, saved results, table |
| `bench/real.toml` | Real mistakes, before and after |
| `tests/run.py` | Runs every test file, three at a time |

---

### Task 1: Make circuit simulation start on KiCad's Python

**Files:** Modify `pcbverify/gates/spice.py` (`simulate`). Test: `tests/test_gates_tools.py`.

- [ ] **Step 1: Write the failing test** in `Ngspice`. It also covers a deck folder that holds a file named like a Python module:

```python
def test_worker_ignores_files_beside_the_deck(self):
    with tempfile.TemporaryDirectory() as d:
        Path(d, "json.py").write_text("raise SystemExit('ran')")
        p = Path(d, "x.cir")
        p.write_text("title\nV1 in 0 DC 10\nR1 in out 1k\nR2 out 0 3k\n.op\n.end\n")
        checks = [self.one("op", "v(out)", min=7.499, max=7.501)]
        res, out, _ = spice.simulate(p, checks, 30)
    self.assertEqual([c.verdict for c in out + spice.judge_all(res, checks)], [PASS])
```

- [ ] **Step 2: Run `test_gates_tools.py` on KiCad's Python.** Expected: this test, `test_known_answers` and `test_failures_name_the_net_or_the_model` fail.
- [ ] **Step 3: Replace the child command.** KiCad's Python ignores `PYTHONPATH`, so pass the project root as an argument, and drop `PYTHONPATH` from `env`:

```python
[sys.executable, "-E", "-P", "-X", "utf8", "-c",
 "import sys; sys.path.insert(0, sys.argv[1]); from pcbverify.gates.spice import worker; worker()", root]
```

Remove the unused `--worker` branch at the end of the file.

- [ ] **Step 4: Run the file again on both Pythons.** Expected: 7 tests, OK.
- [ ] **Step 5: Commit** "Start the circuit simulator without relying on PYTHONPATH".

### Task 2: Tests that set their own thread limit

**Files:** Create `tests/run.py`. Modify `tests/boards.py`, `tests/test_analyse.py`, `tests/test_gates.py`, `CLAUDE.md`.

**Produces:** `python tests/run.py [name ...]`, exit code 0 only if every chosen file passes.

- [ ] **Step 1:** Set `os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")` at the top of `tests/boards.py`, and import `boards` before NumPy in the two test files.
- [ ] **Step 2:** Write `tests/run.py`: one child process per `test_*.py`, 3 at a time, 180 s limit each, one line per file (name, seconds, result), and the full output of any file that fails. A timeout counts as a failure.
- [ ] **Step 3:** Run it with `OPENBLAS_NUM_THREADS` unset. Expected: 9 files OK, 133 tests, in about a minute.
- [ ] **Step 4:** Put the new command in `CLAUDE.md` and commit.
- [ ] **Step 5:** Copy `pcb.py` and `pcbverify/` to `~/.claude/pcb-tools`, confirm the folders match, and run one simulation from there.

### Task 3: Decide how harmful a fault is

> Tasks 3 and 4 are designed in detail in `../specs/2026-12-22-truth-and-boards-design.md`. Where it differs from this plan, the design wins. Its Part 3 also binds Tasks 5 to 8.

**Files:** Create `bench/__init__.py`, `bench/truth.py`. Modify `references/rules.md`. Test: `tests/test_bench_truth.py`.

**Produces** (mm, A, V, °C, W):
- `track_ohms(length, width, thick) -> float`, `track_rise(amps, width, thick, outer: bool) -> float`
- `width_for_rise(amps, rise, thick, outer) -> float`
- `via_ohms(drill, depth, plating) -> float`
- `junction(watts, theta_ja, ambient=25.0) -> float`
- `strength(rise=None, volts_left=None, volts_min=None, volts_nominal=None, tj=None, tj_max=None) -> str`: `"harmless"`, `"borderline"` or `"harmful"`

| Strength | Rule |
|---|---|
| Harmful | Copper above 130 °C in 25 °C air, or the chip's voltage below its datasheet minimum, or Tj above its datasheet maximum |
| Harmless | Copper rise under 10 °C, and drop 1% or less of the supply, and Tj at least 25 °C below its maximum, for whichever apply |
| Borderline | Anything else |

- [ ] **Step 1:** Find a published source for 130 °C as the operating limit of ordinary FR-4 and add it to `references/rules.md`. If the source gives another number, use that number.
- [ ] **Step 2: Write failing tests** with hand-worked values:

```python
self.assertAlmostEqual(track_ohms(100, 1, 0.035), 0.04926, places=4)
self.assertAlmostEqual(track_rise(2, 0.1, 0.035, True), 296, delta=3)
self.assertAlmostEqual(track_rise(1, 0.1, 0.035, True), 61, delta=1)
self.assertAlmostEqual(width_for_rise(2, track_rise(2, 0.3, 0.035, True), 0.035, True), 0.3, places=3)
self.assertEqual(strength(rise=6), "harmless")
self.assertEqual(strength(rise=61), "borderline")
self.assertEqual(strength(rise=296), "harmful")
self.assertEqual(strength(volts_left=2.9, volts_min=3.0, volts_nominal=3.3), "harmful")
self.assertNotIn("pcbverify", Path(truth.__file__).read_text(encoding="utf-8"))
```

- [ ] **Step 3:** Implement, run, commit. IPC-2221: `I = k ΔT^0.44 A^0.725`, A in square mils, k = 0.048 outside and 0.024 inside. Copper: 1.724e-5 Ω·mm.

### Task 4: Choose the base boards

**Files:** Create `bench/boards.py`, `bench/boards.toml`. Test: `tests/test_bench_boards.py`.

**Produces:**
- `Base` dataclass: `id, family, licence, commit, files, pcb, rails, regulators, hidden`
- `files`: list of `{path, url, sha256}`. `rails`: list of `{net, source, load, amps, outer, volts, volts_min, basis}`. `regulators`: list of `{ref, watts, theta_ja, tj_max, basis}`. `basis` is a link and page.
- `load(path) -> list[Base]`, `fetch(base) -> Path` (the board file), raising `OSError` that names the board
- `hidden(families: list[str]) -> set[str]`: the third of the families whose SHA-256 of the name sorts first, rounded down

- [ ] **Step 1: Write failing tests:** a changed file is refused by name; a missing `licence`, `commit` or `basis` is refused; paths that leave the board's folder are refused; two boards of one family are always on the same side; `len(hidden(10 names)) == 3`.
- [ ] **Step 2:** Implement and pass. Files go to the `pcbverify-bench` folder in the system temp directory. Reuse the download-and-hash approach in `tests/check_references.py`.
- [ ] **Step 3: Find 10 boards** and enter them. Each needs an open licence, a KiCad file that opens in KiCad 10, a stackup or stated copper weight, and a designer or datasheet statement of its current. At least 6 must carry 2 A or more on one supply (motor drivers, buck converters, chargers, LED drivers) and at least 3 must have a linear regulator with a published theta-JA. At least 8 different families.
- [ ] **Step 4:** Fix which boards are hidden now, before any score exists. Record it in `boards.toml`.
- [ ] **Step 5:** Fetch all 10, open each with `read_board`, and commit.

**Stop and tell the owner** if fewer than 10 boards qualify. Don't lower the criteria.

### Task 5: Plant track and via faults

**Files:** Create `bench/plant.py`. Test: `tests/test_bench_plant.py`.

**Produces:**
- `Fault` dataclass: `board, kind, strength, net, refs: tuple, xy: tuple, detail: dict`
- `Skip(Exception)`, carrying a readable reason
- `only_path(board, net, source, load) -> list[Track]`: tracks whose removal separates source from load
- `narrow(base, rail, strength) -> tuple[str, Fault]`, `drop_vias(base, rail, strength) -> tuple[str, Fault]`; the `str` is the new board text

Rules: narrow only a run of at least 10 mm from `only_path`. Width comes from `width_for_rise`, aiming at a rise of 5 °C (harmless), 60 °C (borderline) and 1.3 × the harmful limit, rounded to 0.01 mm. Skip if that is under 0.1 mm or not narrower than the original. After planting, `strength()` on the actual result must equal the requested strength, or skip.

- [ ] **Step 1: Write failing tests** on boards made with `tests/boards.py`:
  - one 40 mm track at 3 A: the harmful version is narrower than the borderline one, and both are at least 0.1 mm
  - the same track beside a pour of the same net: raises `Skip`, with "parallel" in the reason
  - 0.1 A on the same track: harmful raises `Skip`
  - only the chosen widths differ between the old and new text
  - removing vias leaves at least one, so the path is never open
- [ ] **Step 2:** Implement with `sexpr.splice`; tracks already carry `width_span`. Use a union-find over tracks, vias, pads and fills for `only_path`.
- [ ] **Step 3: Check with KiCad:** on one real base board, deleting a track from `only_path` must add an unconnected item to `kicad_cli.drc`. Run, then commit.

### Task 6: Plant ground and cooling faults

**Files:** Modify `bench/plant.py`. Test: `tests/test_bench_plant.py`.

**Produces:** `neck_ground(base, rail, strength)` and `strip_cooling(base, regulator, strength)`, both returning `tuple[str, Fault]`.

- `neck_ground` adds a rule area that keeps pours out, leaving a bridge whose width is chosen as in Task 5. It applies only where the pour is the only return path; otherwise `Skip`.
- `strip_cooling` adds the same kind of area around the regulator's tab. Harmful means Tj from the datasheet's smallest-copper theta-JA is above `tj_max`. Harmless removes only copper more than 15 mm from the part.
- Pours are refilled with `kicad_cli.drc(cli, pcb, refill=True)` on a private copy made by `copy_project`.

- [ ] **Step 1: Write failing tests:** the filled copper between the two sides is no wider than the bridge; the original file's bytes don't change; a regulator without a published theta-JA raises `Skip`; the result still loads with `read_board`.
- [ ] **Step 2:** Implement, run, commit.

### Task 7: Match findings to a fault

**Files:** Create `bench/score.py`. Modify `pcbverify/analyse.py`. Test: `tests/test_bench_score.py`.

**Produces:**
- `analyse.power_only(board, bom=None, ambient=25.0) -> list[Check]`: the existing power, heat, power-delivery and layer checks, moved out of `run()` and called by it, with no change in results
- `order(checks) -> list[Check]`: the simple written order. Failures first, then inconclusive; within each, furthest past the limit first; findings without a number last
- `match(fault, before, after) -> list[Check]`
- `result(fault, before, after) -> str`: `"caught"`, `"flagged"`, `"missed"` or `"wrongly passed"`
- `place(fault, before, after) -> int | None`: position of the first match in `order(after)`

A finding matches when all three hold:
1. **Right kind.** Track and via faults: suites `power`, `current`. Ground: `power`, `current`, `layers`. Cooling: `thermal`.
2. **Right place.** It names the net or a part in `refs`, or lies within 5 mm of `xy`.
3. **New.** Absent before, or a worse verdict than before, or its value is at least 10% worse.

"Wrongly passed" means nothing matched, and a check of the right kind and place says PASS.

- [ ] **Step 1: Write failing tests,** one per result, plus: the same finding before and after is "missed"; the right net with the wrong kind is "missed"; a finding 6 mm away that names nothing is "missed" and one 4 mm away matches.
- [ ] **Step 2:** Implement `score.py`, then move the code for `power_only`. Run `tests/run.py`: every existing test still passes.
- [ ] **Step 3:** Commit.

### Task 8: Run, resume and report

**Files:** Create `bench/run.py`, `bench/hidden-runs.md`. Test: `tests/test_bench_run.py`.

**Produces:** `python -m bench.run plant|score|table [--board ID] [--jobs 2] [--hidden "reason"]`

- One JSON line per case, keyed by a hash of the board text, the parts list and the `pcbverify` source. A repeated key is not run again.
- Limit of 120 s per case. A case that runs out of time or crashes is saved as `"not finished"` with the reason.
- KiCad's rule check runs before and after each planted fault; a case records whether KiCad reported anything new.
- Hidden boards are left out unless `--hidden` gives a reason, which is added to `bench/hidden-runs.md` with the date and commit.
- The table has one row per fault kind and strength: cases, caught, flagged, missed, wrongly passed, not finished, in the top five, also seen by KiCad. Below it: skipped cases with reasons, and the five worst misses. It stays under 60 lines.
- Harmless cases are reported as "new failures", not as caught or missed.

- [ ] **Step 1: Write failing tests** with a stand-in analyzer: a second run does no work; a run stopped after 2 of 4 cases finishes the other 2; a timeout appears as "not finished" and in no other column; a hidden board never appears without `--hidden`; the table fits in 60 lines with 200 cases.
- [ ] **Step 2:** Implement, run, commit.

### Task 9: Collect real mistakes

**Files:** Create `bench/real.toml`. Modify `bench/run.py`. Test: `tests/test_bench_run.py`.

**Produces:** entries with `id, licence, before, after, fault, statement`, where `before` and `after` have the same form as `Base.files`, and `statement` is a link to the designer saying what was wrong.

- [ ] **Step 1: Write a failing test:** an entry without `statement` is refused, and a real mistake counts as caught only if the matching finding is on `before` and gone or better on `after`.
- [ ] **Step 2:** Find 5 power or heat mistakes in open-source boards. The spec's 15 cover all three fault types; the other 10 belong to later plans.
- [ ] **Step 3:** Commit. If fewer than 5 meet the rule, record how many were found and carry on.

### Task 10: The first score

**Files:** Create `bench/results/2026-12-baseline.md`.

- [ ] **Step 1:** Plant every kind and strength on all 10 boards. Expected: about 100 cases. **If fewer than 60 can be planted, stop and tell the owner** which boards or faults fell short.
- [ ] **Step 2:** Open 10 planted boards, at least two of each kind, and confirm by eye that the fault is what the record says.
- [ ] **Step 3:** Score the visible boards in the background, two at a time.
- [ ] **Step 4:** Check the top five findings on each unchanged visible board by hand: right, wrong or unclear. Save the reasons.
- [ ] **Step 5:** Run the hidden boards once, with the reason "first baseline". Look only at the totals.
- [ ] **Step 6:** Save the table, commit and push. Change no check before this is pushed.

**Done when** the owner has a table showing what the app catches, misses, wrongly passes and wrongly flags for power and heat, and the next plan can be written from it.
