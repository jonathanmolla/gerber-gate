# PCB Verify

Checks any finished KiCad or Altium board, not only the owner's. Every limit needs an entry in `references/rules.md`.

## A missing figure is never a reason to stop

Do not stop at "not known", "can't find it" or "not checked" because the first try failed. Work the answer out from outside sources, and keep going until there is one:

1. The maker's datasheet for the exact part number, then its application notes, reference designs and evaluation board manuals.
2. Another copy or an earlier version of the same document, or the datasheet of a part that its maker says is the same die.
3. The board's own documents: schematic notes, README, user guide, test reports.
4. A limit worked out from known figures, such as the most that a fuse, regulator or port can pass.

Every figure keeps its source (document, table, page). Never fill a gap with an invented number. If a source gives only a typical value or a limit, use it as that and say so.

## End of every session

Commit the session's work and push it to `origin` (private repo `jonathanmolla/pcb-verify`), without being asked again. If tests fail or work is unfinished, push it on a branch and say so in the commit message. Never force-push. Keep the repo private unless the owner says otherwise.

`charging-board/` is a private design. It stays on this computer and out of Git.

## Run the tests

Use KiCad's Python, because the desktop shortcut runs the app with it.

```powershell
& "$env:USERPROFILE\AppData\Local\Programs\KiCad\10.0\bin\python.exe" tests\run.py
```

It runs every test file, three at a time, with a 180 s limit each. Name files to run only those: `tests\run.py test_gates test_thermal`. `tests/run.py` sets the thread limit.

## Training runs

```powershell
& "$env:USERPROFILE\AppData\Local\Programs\KiCad\10.0\bin\python.exe" -m bench.run score --board pigarage
```

`plant` comes first, once per board; `table` shows the score. A run checks two boards at once when memory allows. Its first line must say "Solver: direct (SciPy)". If it says "step by step", install SciPy as described in `docs/superpowers/plans/2026-12-25-speed.md`: the results are the same, but it takes about three times as long.

## Where things are

- This folder is the source. `~/.claude/pcb-tools` is the installed copy that the shortcut and the skills use.
- The current plan is in `docs/superpowers/specs/`.
