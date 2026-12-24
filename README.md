# pcbverify

Analyzes a finished KiCad or Altium board: the circuit around its known chips, layers, high-speed links, radio and antennas, power delivery, current flow, heat, and what the chosen manufacturer can make. It never changes your design.

Early version. Its results are engineering estimates and do not replace testing a prototype. [How far off it has been against lab measurements](references/README.md) is written down, including the misses.

## The app

`python pcb.py app` opens a window. Drop a board or a whole project folder on it and the analysis starts. **It checks nothing until every part is known:** a value for resistors and capacitors, a part number for the rest. It reads part numbers from the design's fields or from a parts list (BOM), which it finds by itself in the folder. You can also add a BOM or type the numbers in the app. Until then it lists what is missing, and where the board and the parts list disagree. It needs KiCad 10 and NumPy; KiCad's own Python has both. The app runs only on your computer: its server accepts connections from that computer alone and only with a key made at each start.

| Section | What it shows |
|---|---|
| Circuit and parts | What each chip is. For chips with built-in datasheet limits: supply voltage, required capacitors, charge current, regulator load and headroom. USB-C resistors. Schematic against layout, floating pins, the parts list |
| Layers | The stackup drawn to its proportions of copper, what each layer does, which plane lies under every signal, gaps that fast signals cross, supply planes without ground beside them, copper balance |
| High speed | Every pair, clock and memory line it recognises, followed through tracks, vias and series parts: impedance along the route, loss and reflection, eye diagram, the fastest rate the layout can carry, skew, crosstalk, missing return paths |
| Radio and antennas | Radios, feed lines and matching parts from chip to antenna, copper under antennas, patch and coil antennas, copper that could radiate by accident |
| Power delivery | How much current each supply can carry and what limits it, its impedance against a target, and how far chips are from their capacitors |
| Current flow | Which way current moves along each track, through each pour and up or down each via, from source to loads and back through ground, with the most crowded places |
| Heat map | Board temperature on both faces, and which parts cause it |
| Manufacturing | KiCad's rules plus the limits of JLCPCB, PCBWay, OSH Park, Eurocircuits, or your own |
| What it is based on | Every voltage, current and part it worked out, and whether it is known, an upper limit, an estimate or a placeholder |

Voltages, loads, regulators and radios are read from net names, pin names, part names and the BOM. A result that rests on an estimate can neither pass nor fail. Every limit is explained in [references/rules.md](references/rules.md), with its source and an example.

## Altium boards

A `.PcbDoc` is converted with KiCad's importer. The app then adds what the importer leaves behind, read from the Altium file itself:

- **Stackup:** copper and dielectric thickness, permittivity, and loss tangent where Altium has one. Factory default values are pointed out.
- **Design rules:** width, clearance, hole, ring, via and board-edge rules, for the whole board, nets or net classes. Rules with other conditions are listed as left behind.
- **Pours:** Altium's own copper is kept. Planes arrive empty, so KiCad fills them.
- **Counts:** parts, nets and vias are compared with the original.

Only the design's own rules, the manufacturer's limits and your limits can fail a converted board. Anything that the conversion could have caused is reported as undecided. The Altium schematic is not read, so ERC and the board-to-schematic comparison are not checked. Export manufacturing files from Altium, not from the converted copy.

Tried on four public Altium boards. No result has been compared with Altium's own rule check or Gerbers yet.

## Use the command line

The same analysis without a window:

```powershell
python pcb.py analyse "C:\path\to\board.kicad_pcb" --maker PCBWay --report report.html
```

The rest of this section is for checking against limits and loads you know yourself.

Needs Python 3.11 or later with numpy. ERC and DRC also need KiCad (tested with 10.0.3). Run these from this folder:

```powershell
python -m pcbverify init "C:\path\to\board.kicad_pcb"
```

This writes `board.pcbverify.toml` beside your board. Fill in your rails, load currents, limits and hot parts. Fill and save your zones in KiCad first, then:

```powershell
python -m pcbverify check "C:\path\to\board.kicad_pcb" --report report.html
```

| Exit code | Meaning |
|---|---|
| 0 | Everything that was checked passed |
| 1 | Something failed |
| 2 | Inconclusive: too close to the limit, or nothing could be proven |
| 3 | The board or setup file could not be read |

## What it checks

| Check | How | Limit you set |
|---|---|---|
| Voltage drop | Resistance of the real tracks, vias and pours, including the ground return | `max_drop_mv` |
| Current flow | Amps and A/mm² in each track and via, and the heating that causes (IPC-2221) | `max_copper_rise_c` |
| Board temperature | Heat spreading through the copper, cooled by air on both faces | `max_board_c` |
| Junction temperature | Board temperature plus the part's own thermal resistance | `max_tj_c` |
| Rules | KiCad ERC and DRC, hidden exclusions, rules switched off, out-of-date zones | Your KiCad rules |

When a track is too narrow, it works out a width, tries it on a private copy, and re-runs the checks and KiCad's DRC before suggesting it.

## Known limits

- **It does not prove that the circuit works.** It does not simulate the circuit, read firmware or know what the board is for. It compares known chips with datasheet limits. Those are built in for 15 chip families; for every other chip it says that its datasheet was not checked.

- Pours have no current limit yet. The peak density is shown for you to review.
- Each rail is one net with one source. Fuses, ferrites and jumpers between nets are not followed.
- Very large boards are slow. An 89 MB board took 8 minutes, and several of its supplies stayed undecided because their path could not be followed. Boards up to 5 MB took 12 to 51 seconds.
- Load currents are steady, and in the automatic analysis they are estimates from the kind of part. A BOM helps; a measured current is better.
- Links are found by net name. One with an unusual name is missed. Chip packages, connectors, cables and equalisation are not simulated, so the rate shown is what the layout alone allows.
- Impedance is worked out piece by piece from the cross-section. It is not a full 3-D field simulation, and via and connector shapes are approximations.
- Antenna results cover simple patches and coils. Other printed antennas are found, but their tuning is not predicted.
- Temperature assumes still air and no enclosure. It read 14% low on average against 19 published measurements, and 42% low in the worst case. Metal-core boards are not modelled.
- Through-hole barrels are treated as perfect conductors.

## Tests

```powershell
$env:PYTHONPATH = "."; python -m unittest discover -s tests
```

`tests/check_references.py` compares voltage drop with published results for open-source boards; see [references](references/README.md).

`tests/crosscheck_kicad.py` compares the board reader with KiCad's own export, pad by pad.

## Gates and skills

These work on any board, not one design. Boards from Altium, Eagle, PADS and others are converted first with `python pcb.py import board.PcbDoc -o converted/board.kicad_pcb`, which needs KiCad 10. Conversion was tried on five public files: four Altium boards worked; the Eagle board did not, because KiCad could not reopen its own result.

Six more checks after that, each with `--help`:

| Command | Checks |
|---|---|
| `python pcb.py app` | The app window |
| `python pcb.py analyse` | Every analyzer at once, without questions |
| `python pcb.py ir` | A small model of the board, changed only by typed patches |
| `python pcb.py spice` | ngspice runs against locked limits (uses the ngspice that comes with KiCad) |
| `python pcb.py si` | Impedance, skew, return paths, voltage drop |
| `python pcb.py rf` | openEMS plans and Touchstone results. It does not run openEMS |
| `python pcb.py bom` | Part facts against datasheets on disk (needs `pdftotext`) |
| `python pcb.py gate` | ERC, DRC, the chosen manufacturer's limits, exports, and risks that need a person |

Exit codes: 0 pass, 1 fail, 2 undecided, 3 input refused. Limits are locked on first use.
The matching assistant instructions are in `skills/`.

Tests of the gates: `python tests/run.py test_gates test_gates_tools`. The second needs KiCad.
