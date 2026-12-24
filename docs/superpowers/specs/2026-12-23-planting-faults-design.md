# Design: planting power faults (Tasks 5 and 6)
Build exactly this. Where it differs from the plan or an earlier design, this file wins; each difference is marked **Change**.
Create `bench/plant.py`, `bench/copper.py`, `tests/test_bench_plant.py`. Modify `references/rules.md`.
`strip_cooling` is left out: no sealed board has a usable regulator.

## 1. What was tested
Throwaway scripts ran on the 7 visible boards. The hidden boards were not opened or measured.

| Assumption | Result |
|---|---|
| A supply's current can be forced through one strip even where it runs in pours | True on 3 of the 5 supplies with pours (not `servo-hub`, not `owl-driver` +5V). 13 strips passed on the documented rails of `buck-pi5`, `eez-dcp405plus` and `robot-motor-drv8874`, but 2 of those are closed loops (below) and must be retried |
| The strip's length is the length that was drawn | **False.** Pads and side copper shorten it: a 9.69 mm track on `owl-driver` has 5.44 mm of free copper; 4.55 mm on `edgy-b153` has 2.15 mm. That turned "harmful" into "borderline" |
| Copper near the end of a strip is still connected to the part | **False.** Many first attempts ended on a cut-off scrap. Choosing the ends *after* the cut fixed it: nearly every strip then worked first time |
| A bent strip is one simple path | **False.** 4 of 22 strips closed into a loop, which gives the current two ways |
| A wide strip is harmless | **False on its own.** On `eez-dcp405plus` the cut squeezed the current through a new 1.29 mm neck elsewhere (it was 2.64 mm) |
| Every unchanged supply loses under 1% | **False.** `pigarage` loses 1.40% and `servo-hub` 0.97%, so neither can hold a harmless case |
| KiCad's rule check notices | Mostly no. Of 21 saved strips with a report, 18 gave no new error, 1 gave `track_width` and 2 gave `starved_thermal` |
| Removing vias can be harmful | No. Only `edgy-b153` (1 via) and `eez-dcp405plus` (16) need vias at all |

Not tested: `drop_vias` end to end, the resized `narrow` cases on `edgy-b153` and `pigarage`, and the whole-board drop limit inside the planting loop.

## 2. How many cases to expect
Count of distinct cases that passed, or should pass once resized (marked *):

| Board | narrow | thin_path | neck_ground | drop_vias |
|---|---|---|---|---|
| servo-hub | H B | – | – | – |
| edgy-b153 | H* | – | – | – |
| buck-pi5 | – | H B h | – | – |
| eez-dcp405plus | H B h | load H B* h, source H B | – | h* |
| owl-driver | B h | – | 0 to 1 (B) | – |
| robot-motor-drv8874 | – | load H B h, source H* B | – | – |
| pigarage | H B, H* | – | – | – |

H harmful, B borderline, h harmless. Visible boards: **about 25** (10 H, 9 B, 6 h). By method: narrow 11, thin_path 13, drop_vias 1, neck_ground 0 to 1.
The three hidden boards are a guess from the same rate, 3.6 a board: about 11 more. **Estimate for all 10: about 36, plausible range 30 to 45.** This is below the 60 the plan needs.

**Cheapest honest way to more: add supplies, not strips.** Add documented supplies of 2 A or more on the same 10 boards. This leaves the hidden split unchanged, because the split depends only on family names. One extra supply (`/M2A` on `robot-motor-drv8874`, 4.5 A assumed) gave 5 strips, 2 of them loops to retry, so 3 to 5 cases. About 6 to 8 more supplies are needed. Count identical repeated channels (such as `OUT2` to `OUT4` on `owl-driver`) once only.
It changes the sealed list, so **the owner must agree and the list must be sealed again before the first score**. The other choice is to accept about 36 cases and say so in the results. Don't plant several strips at one place to reach 60.

## 3. Files and interface
`bench/copper.py` is the only file that imports `pcbnew`. It runs as a separate process, one per question, and never imports `pcbverify`. `bench/plant.py` chooses widths, calls `truth`, and builds the results.

```python
@dataclass(frozen=True)
class Fault:
    board: str; kind: str; strength: str; net: str
    refs: tuple; xy: tuple; detail: dict
class Skip(Exception): ...        # str(e) is the readable reason; e.code is its name from section 9
@dataclass(frozen=True)
class Ready:                      # one per board, reused for all its faults
    base: Base; pcb: Path; text: str; thick: dict; errors: set; unconnected: set
def ready(base, work, cli) -> Ready
def narrow(ready, rail, strength, site=0) -> tuple[str, Fault]
def thin_path(ready, rail, strength, end="load") -> tuple[str, Fault]      # end: "load" or "source"
def neck_ground(ready, rail, strength) -> tuple[str, Fault]
def drop_vias(ready, rail, strength, site=0) -> tuple[str, Fault]
def plant_all(ready) -> tuple[list[tuple[str, Fault]], list[dict]]         # cases, skips
```
- **Change:** functions take `Ready`, not `Base`. The caller must score "before" on `ready.text`, not on the downloaded file. Both sides are then refilled and saved by the same KiCad, so only the fault differs.
- `kind` is `narrow`, `thin_path`, `neck_ground` or `drop_vias`.
- `refs`: parts with a pad in the source or load list. For `neck_ground`, only the load part.
- `xy`: the point halfway along the free strip; for `drop_vias`, the middle of the removed vias.
- `detail` keys, all JSON values: `rail` (counted from 1), `site`, `layer`, `outer`, `thick`, `amps`, `volts`, `width`, `length_low`, `length_high`, `rise_long`, `rise_short`, `drop_strip`, `drop_total` (None unless harmless), `neck_before`, `neck_after`, `base_neck`, `line` (points of the strip), `added`, `removed` (item ids), `kicad_new` (new error types), `before_sha256`.
- A skip is `{board, rail, kind, site, strength, code, reason}`.

**`ready`:** copy the project with `kicad_cli.copy_project`, then run `drc(cli, pcb, parity=False, refill=True)` on the copy. Read the thickness of each layer from the stackup, else `copper_mm`, else `Skip`. Never write to the bench cache.
Using `kicad_cli` here is allowed: it only starts KiCad. `plant.py` must not import `copper`, `network`, `thermal`, `analyse` or `auto` from `pcbverify`.

**Rules for `pcbnew`, each learned from a failure:**
- Create `wx.App(False)` before loading. Without it, `LoadBoard` hung on `eez-dcp405plus`.
- Finish with `sys.stdout.flush()` then `os._exit(0)`. A normal exit hung.
- Remove items with `board.Delete(x)`. `board.Remove(x)` broke later calls ("SwigPyObject has no attribute").
- Load few boards per process, keep a reference to each, and pass `stdin=DEVNULL`. Give each process a 60 s limit; on a timeout, skip with `kicad_failed`.
- Keep the polygon in a variable while using its `Outline(0)`; otherwise the outline is freed and has length 0.
- It prints image-handler lines. Read the answer from a file, not from stdout.

## 4. Copper, connection and the only path
**Copper of a net on a layer** is the union of KiCad's own shapes: tracks, arcs, vias and pads through `TransformShapeToPolygon`, plus `GetFilledPolysList`, then `Simplify()`. A pad that ends mid-track, or a pour over a track, is therefore handled without special cases.

**`joined(net, A, B, shrink=0, without=())`:** shrink each layer's copper by `shrink / 2`. Each separate piece is a node. Vias and plated holes join the pieces they touch on their layers. An item touches a piece if its centre or one of about 16 points on its edge is inside. Answer whether any pad in A reaches any pad in B. `without` leaves items out.

- **Only path:** a track or via is on it when `joined` is true, but false with that item left out.
- **`neck(A, B)`:** the largest `shrink` with A still joined to B, by bisection from 0 to 12 mm in steps of 0.01. It is the width of the widest single way through. It measured 1.998 on a 2.0 mm track, 1.494 on 1.5 and 0.996 on 1.0.

## 5. Choosing the width
All widths are multiples of 0.01 mm from 0.10 to 10.16. For a free length L, current I, thickness and layer of the strip:

| Strength | Choose | Condition |
|---|---|---|
| harmful | widest | `track_rise(..., length=L)` ≥ 126 °C (1.2 × 105) |
| borderline | narrowest | `track_rise` for a long track ≤ 95 °C, and either the short rise ≥ 12 °C or the strip's own drop > 1.2% of `volts` |
| harmless | narrowest | long rise ≤ 8 °C, and the strip's own drop ≤ 0.8% of `volts` |

**Change:** these replace the plan's 5 °C, 60 °C and 1.3 × targets. The gaps to the real limits (10, 105) absorb small differences in length. If no width fits, skip.

**The label** is then checked on what KiCad really filled, with `strength` called twice:
```python
strength(rise=track_rise(I, w, t, outer), volts_left=V - I*R_high, volts_nominal=V, volts_min=...)
strength(rise=track_rise(I, w, t, outer, length_low), volts_left=V - I*R_low, volts_nominal=V, volts_min=...)
```
- `R_low = track_ohms(length_low, w, t)`: the strip alone. `R_high`: for harmless, the whole way from source to load (section 7); otherwise `track_ohms(length_high, w, t)`.
- Both answers must equal the strength asked for, or skip. Any `ValueError` from `truth` becomes a skip.
- `outer` and `t` come from the strip's own layer, never from the rail.
- No sealed rail has `volts_min`; leave it out then. Voltage alone can't make a case harmful.

## 6. The methods
### 6.1 `narrow`
1. List tracks on the only path and chain those that meet end to end on one layer (within 0.05 mm). Sort chains by length, longest first, then by smallest id. `site` picks one.
2. Measure the free copper: the chain minus all other copper of the net on that layer. Use the largest piece as L. Choose the width from this L, never from the drawn length.
3. Skip if the new width is more than 0.9 × the narrowest original width, so the change is always visible.
4. Set the width of every track in the chain. Refill, then run section 7.

**Change:** the 10 mm minimum is dropped. The length-aware rise already decides whether a short piece can be harmful, and L is measured. The smallest allowed L is 3 mm.

### 6.2 `thin_path`
A closed band without this net's copper is put around one end, crossed by one strip.
1. **Inner area.** Grow the pads of the chosen end by r and join them into one area. If the band would touch another pad of the net, take that pad inside, with every other pad of the net on the same part (so a part can't bridge the band). Repeat until nothing changes. If it reaches the other end, try the next ring.
2. **Rings,** in this fixed order of (band, r) in mm: (3, .3) (3, 1) (2, .3) (2, 1) (3, 2) (4, 1) (2, 2) (4, 2) (3, 3.5) (2, 3.5) (1.5, .3) (1.5, 1) (1, .3) (1, .8) (1.5, 2) (1, 1.5).
3. **Cut.** Subtract the band from the outline of this net's pours, on every layer. A pour left in several parts becomes several pours with the same settings. **Change:** don't use a rule area; it keeps out every net's pours and would cut ground too.
4. **Tracks and vias in the band.** Mark all of them for removal. If A and B are still joined, try the next ring. Then, widest first and by id, keep each one whose return doesn't join A to B. Delete the rest. Those kept count as obstacles for the strip.
5. **Refill and check the ring.** KiCad must report exactly one more unconnected item than before. Otherwise other pads were stranded: next ring.
6. **Strip.** Look on the outer layers, F.Cu first. Starts are every 0.5 mm along the inner edge. The strip goes straight out (harmless), or out to the middle of the band, along it and then out, with a wanted length of 10, 8, 12 or 6 mm in that order. Both ends overlap by max(0.3, w / 2).
   - The start must lie in copper that is now joined to A, the end in copper joined to B.
   - Keep 0.2 mm from everything of other nets and from kept tracks, and 0.3 mm from the board edge. Use the net class's clearance if larger.
   - Of the possible strips, try the middle one, then the first, then the rest in order, at most 6.
7. Add the strip as tracks, refill, then run section 7. If it fails, go to the next strip, then the next ring.

**Skip `thin_path` when the net has no pour that meets the ring.** On track-only nets it repeats `narrow` and would be a near-duplicate.

### 6.3 `neck_ground`
The same method on the return path, around the load part's ground pads, with `amps` as the current.
- **Ground pads:** pads of the load part on a net whose last name part is GND, PGND or GNDPWR. None: skip. This excludes the motor and MOSFET loads.
- **The other end** is every ground pad of a part that could carry the current back: connectors, chips, transistors, diodes, transformers and batteries (reference starting with J, P, CN, X, BT, U, IC, Q, D, T or K), except the load part. The inner area may take in only small passive parts. Otherwise current could return inside the ring and the fault would do nothing.
- Never put the ring at the source end: part of a buck converter's return goes through the input connector, so the strip would not carry the full current.
- This assumes the load returns through the connector that feeds it. Write that in `detail`.
- Expect very few cases. On `servo-hub`, `buck-pi5` and `pigarage` every ring tried met another connector or chip.

### 6.4 `drop_vias`
1. The supply must need vias: with all vias of the net left out, source and load are not joined. Otherwise skip.
2. Find a group: the vias joining the same two pieces of copper, whose removal together separates source from load. At least 2 vias. `site` orders groups by smallest id.
3. Keep only the via nearest the group's middle (ties: smallest id) and delete the rest. The path is never open.
4. Judge by voltage only, with `via_ohms(drill, depth, 0.018)`. `R_low` is the one via, and `R_high` is the whole way with that via. Only harmless is offered; borderline and harmful skip with `via_too_good`. A 0.3 mm via loses about 14 mV at 8 A.

## 7. Proof that the fault is real
Run on the saved file after `kicad_cli.drc(..., refill=True)`, in a new process. All must hold, or skip with the code shown.

| # | Check | Code |
|---|---|---|
| 1 | KiCad reports no more unconnected items than in `Ready` | `strands_copper` |
| 2 | With the strip deleted and pours refilled, KiCad reports more, and `joined(A, B)` is false: no way round on any layer, through any pour, track or pad | `parallel_path` |
| 3 | `joined(A, B)` is true with the strip | `cut_off` |
| 4 | Free strip = strip minus the net's other copper on that layer. Ignoring scraps under 5% of its area, it is one piece with **no holes** (a hole is a loop) | `not_one_strip` |
| 5 | `length_low` = the smaller of free area / w and the free centre line; `length_high` = the larger. They differ by at most 25% | `length_unclear` |
| 6 | `neck(A, B)` ≥ min(w, neck before) − 0.03, for every strength: the cut made no other narrow spot | `new_neck` |
| 7 | For harmful cases, the neck is also ≤ w + 0.03 | `not_narrowest` |
| 8 | No new KiCad error, except `track_width` naming the strip | `side_effect` |
| 9 | Both labels equal the strength asked for | `wrong_strength` |
| 10 | The result opens with `read_board` | `unreadable` |

For `drop_vias`, use checks 1 to 3 (with the last via as the strip), 6 without w, 8, 9 and 10.
None of this uses the app's power check. Checks 1 and 2 use KiCad's connectivity; the rest use KiCad's shapes.

**Whole-way resistance (harmless only).** `path_ohms(...)` in `copper.py`: a square grid of 0.2 mm on each layer, a cell is copper if its centre is, vias and pads are perfect joins, solved by conjugate gradients in NumPy. Multiply the result by 1.05 and add `via_ohms` of one via if the path needs vias. A 19.8 × 3 mm bar gave 3.25097 mΩ, equal to the formula. Real boards took 1 to 8 s. It must be written fresh, not copied from `pcbverify/copper.py`.
If the unchanged supply already loses more than 1%, skip all harmless cases with `base_drops_too_much`.

## 8. What the boards already contain
- Unconnected items and rule errors in `Ready` are the baseline. `pigarage` has 3 unconnected items, and five boards have rule errors. Only additions count.
- `base_neck` records the narrowest place before the change (0.30 mm on `buck-pi5` and 0.39 mm on `robot-motor-drv8874`, close to their pads). It is not a planted fault. Check 6 lets an old neck stay but not a new one.
- A finding about an old neck on the same net may name the right net. Task 7 rule 3 ("new") must reject it, so "before" has to be `ready.text`.

## 9. Repeatability, variety and skip codes
- No random numbers anywhere, so there are no seeds. All orders are given above, and ties go to the smallest id. No choice may depend on elapsed time; a time limit gives a skip, never another strip.
- KiCad gives new items random ids. After saving, replace each id that is not in `ready.text` by `uuid5(NAMESPACE_URL, f"{board}/{rail}/{kind}/{site}/{strength}/{n}")`, with n counting new items in file order. Two runs must give identical text.
- **`plant_all` order:** rails as listed; for each, `narrow` on at most 2 chains whose middles are at least 10 mm apart, `thin_path` at load then source, `neck_ground`, `drop_vias` on one group; for each, harmful, borderline, harmless. `thin_path` at one end must be at least 5 mm from the other end's strip of the same strength; otherwise skip with `duplicate`.
- **Other codes:** `no_thickness`, `no_only_path`, `parallel_path` (the reason contains "parallel"), `too_short`, `current_too_low`, `not_narrower`, `no_width`, `no_pour`, `no_ground_pad`, `ring_meets_other_end`, `ring_strands_pads`, `no_route`, `no_vias`, `via_too_good`, `kicad_failed`. For rings, report the most common reason and the number tried.

## 10. Numbers for references/rules.md
Add to the "Limits in the answer key" table, first cell in the form ``bench `plant.NAME` ``. The existing test counts exactly 11 `truth.` rows, so it still passes. All are labelled "Design choice".

| Name | Value | Why |
|---|---|---|
| `MIN_WIDTH` | 0.10 mm | The plan's limit; narrower isn't realistic |
| `HARMFUL_AIM`, `BORDER_AIM`, `BORDER_FLOOR`, `HARMLESS_AIM` | 126, 95, 12, 8 °C | Distance from the limits 105 and 10 |
| `DROP_AIM`, `DROP_CLEAR` | 0.8%, 1.2% | Distance from the 1% limit |
| `CLEAR`, `EDGE` | 0.2, 0.3 mm | Room around the strip |
| `NARROWER` | 0.9 | A visible change |
| `NECK_TOL` | 0.03 mm | Three steps of the measurement |
| `PLATING` | 0.018 mm | Thin assumed plating; a thinner wall loses more, so harmless is safe |
| `GRID`, `GRID_MARGIN` | 0.2 mm, 1.05 | Whole-way resistance |

## 11. Tests
Boards come from `tests/boards.py`. Tests that need KiCad skip with a message if it is missing.

**Widths, 35 µm, outside** (exact, ±0.005 mm; None means skip):

| A, L mm, V | harmful | borderline | harmless |
|---|---|---|---|
| 3, 40, 5 | 0.28 | 0.35 | 1.57 |
| 3, 10, 5 | 0.15 | 0.35 | 1.57 |
| 3, 3, 5 | None | None | 1.57 |
| 5, 10, 5 | 0.26 | 0.71 | 3.17 |
| 5, 6, 5 | 0.17 | None | 3.17 |
| 8, 10, 5 | 0.43 | 1.35 | 6.06 |
| 2, 10, 12 | None | 0.20 | 0.90 |
| 0.1, 40, 5 | None | None | 0.10 |

Inside, 3 A, 10 mm, 5 V: 0.17, None, 4.08. `track_ohms(10, 0.26, 0.035)` = 0.018945.

**Behaviour:**
- 2.0 mm track, 40 mm, 3 A: three cases, harmful narrower than borderline narrower than harmless. Only those widths (and ids) differ from `ready.text`.
- The same track with a pour of its net beside it, touching both pads: `Skip`, "parallel" in the reason. The same with the pour on B.Cu and two vias.
- 0.1 A: harmful skips. A 0.3 mm track asked for harmless at 3 A: `not_narrower`.
- A pad of the same net halfway along the track: L is the longer free part, not 40.
- Two pads in a 30 × 20 mm pour, 5 A, 5.0 V: `thin_path` gives all three. With the strip removed, KiCad reports exactly one more unconnected item. `neck` is within 0.03 of the width for harmful and borderline.
- The same pour on both layers with 10 vias: still one way through.
- A strip bent into a ring: `not_one_strip`. A resistor with both pads on the net across the band: both pads end on the same side.
- `neck` on tracks of 1.0 and 2.0 mm: within 0.01. `path_ohms` on a 20 × 3 mm bar, ends 0.2 mm: 3.251 mΩ ± 1%.
- `neck_ground`: works on two connectors in one ground pour; a load without a ground pad gives `no_ground_pad`; a chip beside the connector gives `ring_meets_other_end`.
- `drop_vias`: 4 parallel vias leave 1, harmless; 1 via skips; harmful skips with `via_too_good`.
- Two runs in separate processes give identical text and `Fault`. The downloaded files' bytes don't change.
- A stand-in `cli` that times out gives `kicad_failed`, and the other faults still run.
- `bench/plant.py` and `bench/copper.py` don't mention the five forbidden modules.

**On real visible boards:** `eez-dcp405plus` `narrow` harmful: length_low 29.05 ± 0.5 mm, width 0.50 ± 0.02, B.Cu. `buck-pi5` `thin_path` source: all three strengths. `owl-driver` rail 2: no `thin_path` (the pads are 5.1 mm apart). `pigarage` harmless: `base_drops_too_much`.

## 12. What the tester must attack
1. A second way for the current: another layer, an inner plane, a plated hole, a kept track touching the strip, or a part with two pads on the net.
2. Recompute length, width and labels of 10 cases from the saved text alone, without `copper.py`.
3. A "harmless" case with hot copper somewhere else, or a "borderline" one that is only borderline because the board already was.
4. `neck_ground` current that returns some other way.
5. Different results from different machine speed, order or repeated runs.
6. Hidden boards: no test, message or log may show their geometry. Only `plant_all` during Task 10 opens them.

## 13. Corrections to the plan
1. Task 7, place: long strips reach far from `xy` (31 mm on `eez-dcp405plus`). Measure the 5 mm from `detail["line"]`, not from one point.
2. Task 7, ground: almost everything names GND. For `neck_ground` the net name must not count as a match; require the load part or the 5 mm.
3. Task 7: "before" is `ready.text`. `analyse` must run on both sides with the same project files.
4. Task 8: save skips with code and reason, and `kicad_new`. Planting takes minutes per board, so save each finished case at once.
5. Task 10: "about 100 cases" and "fewer than 60: stop" can't be met with these boards. The owner chooses between more supplies and a smaller target (section 2).
6. Harmful strips have long-track rises of several hundred °C. That means "far over the limit". Never print it as a temperature.
7. Limit of the evidence: IPC-2221 ignores nearby copper, which cools a strip. All strengths depend on that formula, as the earlier design says.

## 14. Corrections after testing `narrow` (2026-12-23)
These win over the sections above.

1. **The strip must carry the whole current (6.1, 7 check 4).** "Use the largest piece" was wrong: it measured dead ends, and stretches that share the current with another way. A free piece counts only if the current has no way past any part of it: cutting straight across it, at any place along it, separates source from load. Other copper can touch a strip only partway across, so test between every two neighbouring contacts, not just the piece as a whole. Where only part of a piece passes, that part may count as a shorter strip. Use the longest that counts. None: skip with `not_one_strip`. This applies when choosing the length and again on the saved result, and both must find the same place.
2. **Parts can bridge a strip (4, 7 check 2).** If one part has pads of the net on both sides of the removed strip, skip with `parallel_path`. What is inside the part is unknown.
3. **The recorded line follows arcs.** No point of the strip's centre line may be more than 0.1 mm from `detail["line"]`.
4. **Whole-way resistance is never too low (7).** For straight bars 0.25 to 2.0 mm wide, at any position on the grid, the final value must be at least the formula's. Aim for at most 1.15 times it for widths of 0.5 mm and up. If both can't be met, being too high wins: that only loses harmless cases. Failures inside this step get their own code, `no_resistance`, not `wrong_strength`.
5. **Every check in section 7 has a test that fails when that check is removed.**
6. **Hidden boards:** skip reasons can hold lengths and widths, so nothing may print or log them for a hidden board.
7. **Nearby copper is not joined by the grid.** In the whole-way resistance, separate patches of copper inside one grid cell stay separate, so a gap narrower than a cell never becomes a short cut.
8. **Drawn copper counts.** Lines, arcs, rectangles, circles and polygons drawn on a copper layer with a net are copper of that net, as KiCad treats them. If a kind can't be measured, skip every fault on that net with `drawn_copper`; never leave it out silently.
9. **Only source and load pads are perfect joins.** In the whole-way resistance, any other pad is ordinary copper of its layer; plated holes and vias still join layers. This replaces "vias and pads are perfect joins" in section 7, which read 4% low on `servo-hub`.
10. **Drawn copper without a net** that touches the supply's copper could be a way round, so skip that net with `drawn_copper`. If it touches nothing of the net, ignore it.
