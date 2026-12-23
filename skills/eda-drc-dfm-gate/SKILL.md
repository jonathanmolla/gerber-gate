---
name: eda-drc-dfm-gate
description: "Final check before ordering a board: KiCad ERC and DRC, the chosen manufacturer's limits (JLCPCB, PCBWay, OSH Park, Eurocircuits or custom), voltage drop and temperature, then Gerber, drill, IPC-2581 and ODB++ export, with a ranked list and an explicit flag for risks that need a person, such as mains, lithium batteries, RF and multi-gigahertz links. Use whenever someone wants to order, release, export Gerbers, send a board to JLCPCB or another fab, asks \"is it ready?\", or mentions DRC, ERC, DFM, annular ring or clearance."
---

# Release gate

Ordering is the last cheap moment to find a mistake. This gate collects every check in one place, works on a private copy, and exports files only when nothing failed.

## Steps

If the board is not a `.kicad_pcb` (Altium, Eagle, PADS and others), convert it first, and tell the person that results apply to the converted copy:
```
python "$HOME/.claude/pcb-tools/pcb.py" import board.PcbDoc -o converted/board.kicad_pcb
```

1. Ask what the script cannot see: the highest voltage, batteries, radio parts, and safety or medical use. Pass the voltage with `--max-volts` and each risk with `--flag`. Without a voltage the result stays undecided.
2. Run it with a new output folder. `power.toml` holds the currents and limits, made with `pcb.py check init board.kicad_pcb`.
   ```
   python "$HOME/.claude/pcb-tools/pcb.py" gate board.kicad_pcb --out release-1 --limits power.toml --max-volts 12 --flag "battery on J1"
   ```
3. Report in this order: failures, NEEDS A PERSON, undecided, not checked, then passes in one line. Give the place and the fix for each.
4. After a fix, save in KiCad and run again with another new folder. Do not switch off a rule, add an exclusion or edit the exported files to get a pass.
5. Hand over. The person looks at the Gerbers, the mechanical fit, part orientation and the order settings. Do not upload or order for them, and do not call the board approved: `manifest.json` records that it is not.

## What NEEDS A PERSON means

The board may be fine, but these checks cannot show it, and the harm is serious. The result stays at exit code 2 even if everything else passes. Name the risk, why it matters, and who should look. Never remove a flag to get a clean result.

## Limits

- Limits come from the manufacturer given with `--maker`: JLCPCB (default), PCBWay, OSH Park, Eurocircuits, or a set the person saved in the app. The built-in ones were read from each site on 2026-12-22 and are in `pcbverify/makers.py`. Check the page again if they are more than a few months old. Ask which manufacturer they use if it is not clear.
- Risks are found by net and part names, so an unnamed one is missed. That is why step 1 matters.
- Solder mask bridges, slots and V-cuts are not checked.

## Reading the result

Exit code 0 is a pass, 1 a failure, 2 undecided, 3 unusable input. Report 2, 3 and every NOT CHECKED line as open items, because the person will otherwise take silence for a pass.
