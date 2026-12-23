# Design: bench/truth.py and bench/boards.py (Task 3; Task 4 steps 1, 2 and 4)
Build exactly this. Where it differs from the briefs, this file wins; every difference is marked **Change**.
Create: `bench/__init__.py` (empty), `bench/truth.py`, `bench/boards.py`, `bench/boards.toml` (comment only, no boards yet), `tests/test_bench_truth.py`, `tests/test_bench_boards.py`. Modify: `references/rules.md`. Standard library only; NumPy isn't needed.
# Part 1: bench/truth.py
## 1.1 The FR-4 limit: 130 °C is supported
- **Main source:** Isola DE104 datasheet, <https://www.isola-group.com/wp-content/uploads/data-sheets/de104.pdf>, PDF page 2, last row of the properties table: "Relative Thermal Index (RTI) 130 °C UL 796". DE104 is an ordinary FR-4 (glass transition 135 °C). The text layer of the PDF was read.
- **Second source:** McDermott, *Long Term Thermal Reliability of Printed Circuit Board Materials*, <https://www.electronics.org/system/files/technical_resource/E38%26S25_02%20-%20Eva%20McDermott.pdf>, PDF page 3, table 1: three epoxy laminates, all with an electrical RTI of 130.
- **What it means:** a long-term rating, not the temperature at which a board fails at once. Some newer FR-4 is rated 150 °C ([iconnect007](https://iconnect007.com/article/104332/shengyi-technology-earns-ul-listing-for-fr4-with-rti-of-150c/104335/pcb)). 130 °C is right for a board whose laminate isn't stated.
## 1.2 Text to add to references/rules.md
Insert before `## High-speed links`. The first cell must **not** start with a backtick: `tests/test_rules.py` compares every row that does with the constants in `pcbverify`, and would fail. Don't change that test.
```markdown
## Limits in the answer key

Used by `bench/` to decide how harmful a planted fault is. The app never reads them.

| Name | Value | Basis | Source | Example |
|---|---|---|---|---|
| bench `truth.FR4_LIMIT` | `130.0` | Published | [Isola DE104][de104] p. 2: relative thermal index (UL 796) of an ordinary FR-4. A long-term rating; some FR-4 reaches 150 °C | In 25 °C air, copper may rise 105 °C |
| bench `truth.AIR` | `25.0` | Design goal | Room temperature, the condition the answer key states | |
| bench `truth.SMALL_RISE` | `10.0` | Design goal | Also the lowest rise on the original charts ([notes][ipc-range]) | 6 °C is harmless |
| bench `truth.SMALL_DROP` | `0.01` | Design goal | A third of the app's 3% goal | 3.3 V may lose 33 mV |
| bench `truth.TJ_MARGIN` | `25.0` | Design goal | Room for a warmer case or room | 125 °C maximum: 100 °C is harmless |
| bench `truth.MAX_AMPS` | `35.0` | Published | Range of the charts behind IPC-2221 ([notes][ipc-range], comment 1) | |
| bench `truth.MAX_WIDTH` | `10.16` | Published | Same: 0.4 inch | 0.4 × 25.4 |
| bench `truth.MIN_THICK` | `0.015` | Estimate | Charts start at 0.5 oz, 0.0175 mm ([notes][ipc-range]); lowered because finished 0.5 oz foil is often thinner | |
| bench `truth.MAX_THICK` | `0.105` | Published | Same: 3 oz | 3 × 0.035 |
| bench `truth.RHO` | `1.724e-05` | Published | As `copper.RHO_20C`, [HyperPhysics][hyper] | |
| bench `truth.K_CU` | `0.385` | Published | Copper, W/(mm·K), [HyperPhysics][hyper-k] | 385 W/(m·K) |
```
Add to the link list:
```markdown
[de104]: https://www.isola-group.com/wp-content/uploads/data-sheets/de104.pdf
[ipc-range]: https://circuitcalculator.com/wordpress/2006/01/31/pcb-trace-width-calculator/
[hyper-k]: https://hyperphysics.gsu.edu/hbase/Tables/thrcn.html
```
## 1.3 Functions
Units: mm, A, V, °C, W, Ω. The file must not contain the text `pcbverify`, even in a comment. Define the 11 constants above with those values, plus `MM2_PER_MIL2 = 0.0254 ** 2`.

| Function | Result | Accepted inputs |
|---|---|---|
| `track_ohms(length, width, thick)` | `RHO * length / (width * thick)` | length ≥ 0; width, thick > 0 |
| `track_rise(amps, width, thick, outer, length=None)` | see below | 0 ≤ amps ≤ 35; 0 < width ≤ 10.16; 0.015 ≤ thick ≤ 0.105; length None or > 0 |
| `width_for_rise(amps, rise, thick, outer)` | see below | 0 < amps ≤ 35; rise > 0; thick as above |
| `via_ohms(drill, depth, plating)` | `RHO * depth / (pi * plating * (drill - plating))` | all > 0 and plating < drill / 2 |
| `junction(watts, theta_ja, ambient=AIR)` | `ambient + watts * theta_ja` | watts ≥ 0; theta_ja > 0; any finite ambient |
| `strength(...)` | see 1.4 | see 1.4 |
- **Every input:** anything that isn't an `int` or `float`-like real number (`numbers.Real`), or is a `bool`, NaN or infinite, raises `ValueError`. So does a value outside the table. `outer` must be exactly `True` or `False`. The message names the argument and its value, for example `width must be above 0 and at most 10.16 mm, got 0`. Nothing is clamped, made positive or guessed.

`track_rise`, with k = 0.048 if outer, else 0.024:
1. `area = width * thick`; `rise = (amps / (k * (area / MM2_PER_MIL2) ** 0.725)) ** (1 / 0.44)`
2. If `length` is None or `amps` is 0, return `rise`: the value for a very long track.
3. `reach = area / amps * sqrt(K_CU * rise / RHO)`; `x = length / (2 * reach)`
4. Return `rise` if `x > 50` (avoids overflow), else `rise * (1 - 1 / cosh(x))`.

`width_for_rise` = `(amps / (k * rise ** 0.44)) ** (1 / 0.725) * MM2_PER_MIL2 / thick`, always for a long track. The result may exceed 10.16 mm; the caller compares it with the existing width.
- **Change: `length`.** IPC-2221 describes long tracks. A short narrow piece loses heat into the wide copper at its ends. With 3 A in 0.28 mm, the formula gives 136 °C of rise, but a 10 mm piece reaches only about 40 °C. Task 5 allows 10 mm pieces, so without this it would label mild faults "harmful" and count the app's correct answer as a miss. Step 3 is the standard result for a heated bar with cool ends. It uses cold copper and ends that don't warm, so it only lowers the IPC figure and never adds a harmful label.
- **Outside the charts.** Current, width and thickness outside the range are refused. A rise outside 10 to 100 °C is still returned, because labels need only the side of the limit. Never report such a rise as a real temperature: 296 °C means "far over", nothing more.
- **Vias.** `drill` is the drilled hole and plating grows inwards. Don't use `track_rise` for vias; a 1.6 mm barrel is cooled by the copper at both ends.
## 1.4 strength()
`strength(rise=None, volts_left=None, volts_min=None, volts_nominal=None, tj=None, tj_max=None) -> str`

There are three measures. A measure is used when its values are given:

| Measure | Values | Harmful | Harmless |
|---|---|---|---|
| Copper | `rise` | `AIR + rise > FR4_LIMIT` | `rise < SMALL_RISE` |
| Voltage | `volts_left`, `volts_nominal`, and `volts_min` if one is published | `volts_left < volts_min`; never without `volts_min` | `volts_nominal - volts_left <= SMALL_DROP * volts_nominal` |
| Chip | `tj`, `tj_max` | `tj > tj_max` | `tj <= tj_max - TJ_MARGIN` |
- **No published minimum voltage** (`volts_min=None`): none is made up. The voltage can't make a fault harmful, so temperature alone decides between harmful and borderline. A fault is still harmless only if the drop is 1% of `volts_nominal` or less; a larger drop with a harmless temperature is borderline.
- **When measures disagree, the worst wins:** any harmful gives `"harmful"`; otherwise all harmless gives `"harmless"`; otherwise `"borderline"`.

`ValueError` when: no measure is given; only part of a measure is given (name the missing value); `rise < 0`; `volts_nominal <= 0`; `volts_min <= 0`; `volts_min > volts_nominal`; `volts_left > volts_nominal`; any value is not a finite number. A negative `volts_left` is allowed: a large calculated drop can produce it, and it is harmful.

Exactly at a limit: a rise of 105 is borderline, 10 is borderline, `volts_left == volts_min` is not harmful, `tj == tj_max` is borderline, `tj == tj_max - 25` is harmless, a drop of exactly 1% is harmless. For the last two, a difference of one part in 10⁹ counts as equal, so float rounding can't move them. `volts_min == volts_nominal` is accepted: then any drop is harmful.
## 1.5 Test values
The brief's values are all correct (recalculated: 0.049257 Ω, 295.97 °C, 61.25 °C, 0.300 mm). Keep them and add these:

| Call | Expected | Tolerance |
|---|---|---|
| `track_ohms(25, 0.5, 0.07)` | 0.0123143 | 1e-6 |
| `track_rise(3, 1, 0.035, True)`, and `(3, 0.5, 0.07, True)` (same area) | 16.739 | 0.01 |
| `track_rise(1, 0.5, 0.035, False)` | 20.871 | 0.01 |
| `track_rise(3, 0.28, 0.035, True)` | 136.35 | 0.05 |
| the same with `length=10` / `20` / `40` / `10000` | 39.65 / 90.54 / 128.19 / 136.35 | 0.05 |
| `width_for_rise(3, 136.5, 0.035, True)` | 0.27981 | 1e-4 |
| `width_for_rise(1, 20, 0.035, False)` | 0.51310 | 1e-4 |
| `via_ohms(0.3, 1.6, 0.02)` | 0.00156790 | 1e-7 |
| `junction(0.85, 90)` | 101.5 | 1e-9 |

Also `track_rise(0, 1, 0.035, True, 10)` is exactly 0. By hand, the 136.35: 0.28 × 0.035 = 0.0098 mm² = 15.19 mil²; 15.19^0.725 = 7.19; 3 / (0.048 × 7.19) = 8.69; 8.69^(1/0.44) = 136. At 10 mm: reach = 0.0098 / 3 × √(0.385 × 136.35 / 1.724e-5) = 5.70 mm; x = 0.877; 1 − 1/cosh(x) = 0.291; 136.35 × 0.291 = 39.6.

`strength`: `(rise=105)` borderline; `(rise=105.1)` harmful; `(rise=5, volts_left=3.2, volts_min=3.0, volts_nominal=3.3)` borderline (drop 3%); `(rise=5, volts_left=3.29, volts_min=3.0, volts_nominal=3.3)` harmless; `(rise=5, tj=130, tj_max=125)` harmful; `(tj=100, tj_max=125)` harmless; `(tj=101.5, tj_max=125)` borderline. Test every `ValueError` above, including `"3"`, `True`, NaN and infinity.

Also test that each constant equals its value in `rules.md`: find rows whose first cell matches ``bench `truth.NAME` `` and compare `repr(value)`. There must be exactly 11.
# Part 2: bench/boards.py and boards.toml
## 2.1 A complete example (made up; use it in the tests)
```toml
# frozen = "<64 hex digits>"      # added once, before the first score; see 2.5
[[board]]
id = "demo-buck"
family = "demo-buck"
licence = "CERN-OHL-P-2.0"
commit = "0123456789abcdef0123456789abcdef01234567"
pcb = "demo/buck.kicad_pcb"
hidden = false
copper_mm = 0.035
copper_basis = "https://example.com/demo-manual.pdf p. 2"
[[board.files]]
path = "demo/buck.kicad_pcb"
url = "https://raw.githubusercontent.com/example/demo/0123456789abcdef0123456789abcdef01234567/hw/buck.kicad_pcb"
sha256 = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
[[board.rails]]
net = "+5V"
source = ["U1.3"]
load = ["J2.1"]
amps = 3.0
outer = true
volts = 5.0
volts_min = 4.75
volts_min_basis = "https://example.com/load.pdf p. 3"
basis = "https://example.com/demo-manual.pdf p. 4"
[[board.regulators]]
ref = "U2"
watts = 0.85
theta_ja = 90.0
tj_max = 125.0
basis = "https://example.com/ldo.pdf p. 5, table 6.4"
```
## 2.2 Fields
All are required unless marked optional. "Text" is a non-blank string. "Number" is an int or float, not a bool, finite, stored as `float`. Unknown keys are refused at every level, so a typo can't hide.

| Field | Type and rule |
|---|---|
| `id`, `family` | text matching `[a-z0-9][a-z0-9-]{0,39}`; `id` is unique. `family` is the design: all versions share one |
| `licence` | text |
| `commit` | 40 lowercase hex digits |
| `pcb` | one of the `path` values, ending in `.kicad_pcb` |
| `hidden` | true or false; must agree with 2.5 |
| `copper_mm`, `copper_basis` | optional, but both or neither. Number from 0.015 to 0.105, and a basis. **Change:** the brief allows boards that state a copper weight but have no stackup, and Task 5 needs that number |
| `files` | at least one. `path`: see 2.4. `url`: starts with `https://` and contains `commit`. `sha256`: 64 lowercase hex digits |
| `rails` | optional list. `net`: text. `source`, `load`: non-empty lists of pad names such as `"U1.3"` (part, dot, pad). `amps`: above 0, at most 35, flowing from `source` to `load`. `outer`: bool. `volts` above 0. `volts_min` (above 0, at most `volts`, so equal is accepted) and `volts_min_basis` are optional, but both or neither; with neither, the loaded rail has no such keys |
| `regulators` | optional list. `ref`: text. `watts`, `theta_ja` above 0. `tj_max` above 25. `theta_ja` is the datasheet value for the **smallest** copper area (Task 6 needs that one) |
| `basis`, `copper_basis`, `volts_min_basis` | a link, a space, then the place: matches `https://\S+ \S.*` |

A board needs at least one rail or one regulator. `Base` is a frozen dataclass with the fields in the brief's order, then `copper_mm=None, copper_basis=None`. `files`, `rails` and `regulators` are lists of plain dicts; missing optional lists become `[]`.
## 2.3 load(path, frozen=False) -> list[Base]
Reads UTF-8 with `tomllib`. No `board` key gives `[]`. Any fault raises `ValueError` and nothing is returned, because the hidden split depends on every entry. Messages start with ``board 'demo-buck': `` (or `board 3: ` counting from 1 when the id is missing or invalid):

| Fault | Message after the prefix |
|---|---|
| Missing key | `licence is missing` / `rails[1].basis is missing` (lists count from 1) |
| Unknown key | `unknown key 'licens'` |
| Only one of `volts_min` and `volts_min_basis` | `rails[1].volts_min_basis is missing (net '+5V')` |
| Wrong type or value | `<field> must be <rule>, got <value>` |
| Unsafe path | `files[1].path leaves the board's folder or is not a safe name: '../x'` |
| Repeated id; repeated path (ignoring case) | `this id is used twice`; `files[2].path is used twice: 'a.kicad_pcb'` |
| `pcb` not in files; no rail and no regulator | `pcb is not one of the files: 'x.kicad_pcb'`; `needs at least one rail or regulator` |
| Wrong side | `hidden must be true, by the rule in hidden()` (or `false`) |

Unknown top-level keys (anything but `board` and `frozen`): `boards.toml: unknown key 'x'`. The last check is `frozen`, in 2.5.
## 2.4 fetch(base) -> Path
- **Paths.** Split on `/`. Every part must match `[A-Za-z0-9_+()-][A-Za-z0-9_+() .-]*`, must not end in a dot or space, and its text before the first dot, upper-cased, must not be CON, PRN, AUX, NUL, COM1-9 or LPT1-9. Use `re.fullmatch`. This refuses `..`, `/x`, `C:/x`, `a\b`, `a//b`, hidden files and empty names. At most 120 characters.
- **Folder.** `CACHE = Path(tempfile.gettempdir(), "pcbverify-bench")`, a module constant that tests replace; create it if missing. A board's folder is `CACHE / f"{id}-{key}"`; `key` is the first 16 hex digits of the SHA-256 of the sorted lines `f"{path} {sha256}\n"`. New file versions therefore get a new folder and never mix with old ones.
- **For each file, in order:**
1. `dest = folder / path`. If `dest.resolve()` is not inside `folder.resolve()`, or `folder.resolve()` is not inside `CACHE.resolve()`, refuse. This catches links planted in the temp folder.
2. If `dest` exists, check its hash. Right: next file. Wrong: refuse. Never overwrite or delete it.
3. Otherwise download with `urlopen(url, timeout=60)` in 1 MB pieces, stopping above `MAX_BYTES = 100_000_000`. Write to a new file from `tempfile.mkstemp(dir=CACHE, prefix="part-")`, hashing as you go. Close it. Check the hash.
4. Create the parent folder, then `os.rename(part, dest)`. If that raises `FileExistsError` or `PermissionError` and `dest` now exists, another process finished first: check `dest`'s hash as in step 2. Use `os.rename`, not `os.replace`, so a file in use is never swapped on Windows.
5. In a `finally`, close and delete the part file if it still exists.

Return `folder / pcb`. A file with its real name is therefore always complete and checked; a stopped download leaves only an unused `part-` file, outside the board's folder. Nobody may write into the board's folder: Tasks 5 and 6 work on copies.
- **Errors.** Always `OSError`, always naming the board. Catch `OSError` and `http.client.HTTPException` (a cut-off download raises the second) and re-raise with `from`:
- `board 'demo-buck': could not download demo/buck.kicad_pcb from <url>: <reason>`. A download that stops short of the announced length is reported this way, not as a wrong hash: `read(n)` returns the short data without an error, so `_get` checks what is left (`r.length`)
- `board 'demo-buck': demo/buck.kicad_pcb does not match its recorded hash`
- `board 'demo-buck': <full path> was changed; delete it and run again`
- `board 'demo-buck': demo/buck.kicad_pcb is larger than 100 MB`
- `board 'demo-buck': demo/buck.kicad_pcb leaves the board's folder`

The caller catches `OSError` per board and carries on with the others.
## 2.5 Hidden boards
`hidden(families) -> set[str]`: remove repeats, sort by `hashlib.sha256(name.encode()).hexdigest()`, return the first `len(unique) // 3`. For `family-01` to `family-10` the answer is `{"family-08", "family-03", "family-05"}`.

`load` works the set out from all families and refuses a board whose `hidden` differs. So nobody can flip one flag, and one family can't be on both sides.

Renaming, adding or removing a family can still move others, and editing a load changes the answers. So the whole list is sealed:
- `fingerprint(bases) -> str`: SHA-256 hex of `json.dumps([asdict(b) for b in sorted(bases, key=lambda b: b.id)], sort_keys=True).encode()`.
- If the file has `frozen`, `load` compares it, always. Different: `boards.toml changed after it was frozen: it says <a>, the boards give <b>`.
- `load(path, frozen=True)` also refuses a file without it: `boards.toml is not frozen; add frozen = "<b>" before scoring`.

Whoever completes Task 4 step 4 adds that line above the first `[[board]]` and commits it. Someone could still edit the boards and the seal together, so **Task 8 must** use `load(path, frozen=True)` and save the fingerprint in every result line, in `hidden-runs.md` and in the results table. A later change then shows as a mismatch with saved results and in Git history. After freezing, a board whose download disappears stays listed and is reported as not finished. New boards start a new round.
## 2.6 Tests (no network: replace `boards.urlopen` and `boards.CACHE`)
- The example loads; whole numbers become floats. Each row of 2.3 has a test, including missing `licence`, `commit` and each `basis`; `nan`, `inf` and `true` as `amps`; and every unsafe path in 2.4.
- `fetch`: a good file is returned and a second call downloads nothing; wrong content, a changed saved file, a cut-off download (`IncompleteRead`) and a timeout each raise `OSError` with the id, and no file with the real name appears; after a failure the next call succeeds.
- Two at once: in the fake `urlopen`, write the correct `dest` before returning; `fetch` succeeds and leaves no `part-` file. The same with wrong content is refused.
- `hidden`: 10 names give 3 and the set above; 2 names give none; order and repeats don't matter. A flipped flag is refused.
- `frozen`: right passes; changing one `amps` is refused; `frozen=True` without the line is refused.
- The real `bench/boards.toml` loads.
# Part 3: What Tasks 5 to 7 must know
1. **Task 5, tracks:** call `strength` twice, once with the long-track rise and once with `length` set to the narrowed run. Both must give the wanted strength, or skip. At 3 A outside on 35 µm, a harmful run must be about 24 mm or longer. The brief's 40 mm test board passes. Turn any `ValueError` from `truth` into `Skip`.
2. **Task 5, voltage:** `volts_left = volts - amps × (resistance of every track and via on the only path)`. Use the layer of the actual track for `outer`; the rail's `outer` is only a hint for finding boards. Copper thickness comes from the stackup, else `copper_mm`, else skip.
3. **Task 5, vias:** judge by voltage only. One 0.3 mm via is about 1.6 mΩ, so 3 A loses 5 mV. Removing vias will almost never be harmful, and most such cases will be skipped. That is physically right.
4. **Task 6, cooling:** one smallest-copper theta-JA gives an upper bound on temperature. If it gives a harmful Tj, the part with its copper removed is harmful. If it gives a harmless Tj, any cut is harmless. A harmless cut on a regulator that would be harmful without copper can't be proven from this number, so skip it or amend Task 6.
5. **Limit of the evidence:** the app uses the same IPC-2221 formula, so for tracks this tests finding and reporting, not the formula itself. IPC-2221 also ignores nearby planes, which cool tracks. Real measurements must cover that.
