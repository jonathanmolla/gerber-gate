# Gerber Gate

Checks finished KiCad boards and lists what could be fixed. It never designs or changes a board, and never passes or fails one.

Built on [kicad-happy](https://github.com/aklofas/kicad-happy) 3.0.3 (commit 84dd153), MIT licence, Copyright (c) 2025 Andrew Klofas. The licence is in `LICENSE`. Only its checking parts are here: `skills/kicad`, `skills/emc`, `skills/datasheets` and the tests that cover them. The parts for ordering, prices and SPICE are left out.

What changed since the import: `git log -- gerber-gate`, and `../docs/gerber-gate/fixes.md`.

Tests: `python gerber-gate/run_tests.py`. Our own are in `tests/`, the originals in `tools/tests/`.
