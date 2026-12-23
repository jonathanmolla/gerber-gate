# PCB Verify

Checks any finished KiCad or Altium board, not only the owner's. Every limit needs an entry in `references/rules.md`.

## End of every session

Commit the session's work and push it to `origin` (private repo `jonathanmolla/pcb-verify`), without being asked again. If tests fail or work is unfinished, push it on a branch and say so in the commit message. Never force-push. Keep the repo private unless the owner says otherwise.

`charging-board/` is a private design. It stays on this computer and out of Git.

## Run the tests

Use KiCad's Python, because the desktop shortcut runs the app with it.

```powershell
& "$env:USERPROFILE\AppData\Local\Programs\KiCad\10.0\bin\python.exe" tests\run.py
```

It runs every test file, three at a time, with a 180 s limit each. Name files to run only those: `tests\run.py test_gates test_thermal`. `tests/run.py` sets the thread limit.

## Where things are

- This folder is the source. `~/.claude/pcb-tools` is the installed copy that the shortcut and the skills use.
- The current plan is in `docs/superpowers/specs/`.
