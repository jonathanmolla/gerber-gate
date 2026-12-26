# Gerber Gate

A free Claude skill that checks finished KiCad boards and lists what could be fixed. It never designs or changes a board, and never passes or fails one.

- Each finding has a severity, and says "possible" when it is not proven.
- It reads the schematic and the board. When KiCad 8 or newer is installed, it also uses KiCad's own design rule check, on a copy.
- Manufacturer limits should count only when you import them. Two built-in limits are still shown (gap 22 in the list below).

Its results are engineering estimates and do not replace testing a prototype.

## Use it

The skills are `skills/kicad` (schematic and board), `skills/emc` (interference) and `skills/datasheets`. To run the board check alone:

```
python skills/kicad/scripts/analyze_pcb.py <project folder> --full --output result.json
```

## How good it is

On 27 finished boards by other people, it gives 691 errors and warnings, where the version it is built on gives 1936. By our own judging, 31 of the 691 are real problems, 26 are false alarms and 2 are not settled. The rest are remarks that depend on what the board is for. The latest three fixes came from these same boards, so expect somewhat more false alarms on yours.

- [What was fixed](docs/fixes.md)
- [Known gaps](docs/gaps.md)
- [Results on the 27 boards](docs/second-set.md)
- [Working notes](docs/notes.md)

## Tests

```
python run_tests.py
```

Our own tests are in `tests/`, the original ones in `tools/tests/`.

## Origin

Built on [kicad-happy](https://github.com/aklofas/kicad-happy) 3.0.3 (commit 84dd153), MIT licence, Copyright (c) 2025 Andrew Klofas. The licence is in [LICENSE](LICENSE). Only its checking parts are here; the parts for ordering, prices and SPICE are left out.
