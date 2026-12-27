# Gerber Gate

A free Claude skill that checks any finished KiCad board, not only the owner's. Read `docs/notes.md` first: it has the agreed workflow, the owner's rules and the order of work.

## A missing figure is never a reason to stop

Do not stop at "not known", "can't find it" or "not checked" because the first try failed. Work the answer out from outside sources, and keep going until there is one:

1. The maker's datasheet for the exact part number, then its application notes, reference designs and evaluation board manuals.
2. Another copy or an earlier version of the same document, or the datasheet of a part that its maker says is the same die.
3. The board's own documents: schematic notes, README, user guide, test reports.
4. A limit worked out from known figures, such as the most that a fuse, regulator or port can pass.

Every figure keeps its source (document, table, page). Never fill a gap with an invented number. If a source gives only a typical value or a limit, use it as that and say so.

## End of every session

Commit the session's work and push it to `origin` (private repo `jonathanmolla/gerber-gate`), without being asked again. If tests fail or work is unfinished, push it on a branch and say so in the commit message. Never force-push. Keep the repo private unless the owner says otherwise.

`charging-board/` is a private design. It stays on this computer and out of Git.

## Run the tests

```powershell
python run_tests.py
```

It runs every test file, three processes at a time. Give parts of file names to run only those: `python run_tests.py kicad_drc repeats`.

## Where things are

- The skill: `skills/`. Our tests: `tests/`. The tests that came with kicad-happy: `tools/tests/`.
- Notes, gaps, fixes and results: `docs/`.
- The app that was here before is dropped. Its last full version is commit d402166.
