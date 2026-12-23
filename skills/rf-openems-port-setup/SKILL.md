---
name: rf-openems-port-setup
description: "Plan and check 3-D field simulations for openEMS: ports, absorbing boundaries, mesh refinement and air margins for microstrip and coplanar lines, and check Touchstone (.s1p, .s2p, .sNp) results for passivity, reciprocity, band coverage and mesh convergence. Use whenever someone mentions openEMS, FDTD, EM simulation, S-parameters, Touchstone, antennas, RF traces, matching networks, 50 ohm lines, PML or ports, or shares an .sNp file, even just to ask if it looks right."
---

# RF simulation setup and result checks

A field solver returns smooth, believable curves for a wrong setup. The usual causes are a floating port, a reflecting wall or a coarse mesh, so check those before trusting the curve.

## Steps

1. Describe the line in `structure.toml`: `f_min`, `f_max` (Hz), `er`, `tand`, `h`, `w`, `t`, `length` (mm), `ports`, `z0`, and `gap` for a coplanar line.
2. Make the plan, then check it again after any hand edit:
   ```
   python "$HOME/.claude/pcb-tools/pcb.py" rf plan structure.toml -o plan.json
   python "$HOME/.claude/pcb-tools/pcb.py" rf check plan.json
   ```
3. Build the openEMS script from `plan.json`, using its mesh lines, boundaries, ports and end criterion as they are.
4. Run openEMS if it is installed. If it is not, stop here and say that no field simulation was done.
5. Export a Touchstone file, refine the mesh by about 1.5 times, run again, and compare:
   ```
   python "$HOME/.claude/pcb-tools/pcb.py" rf touchstone coarse.s2p --fmin 1e9 --fmax 6e9 --z0 50 --reference fine.s2p
   ```
   Add `--active` for a part with gain.

## Rules the plan must meet

| Item | Rule |
|---|---|
| Cells per wavelength at f_max | at least 15, in board and air (planned at 20) |
| Cells through the substrate | at least 4 |
| Mesh lines across the trace | at least 4, edges placed one third into the metal |
| Step between neighbouring cells | at most 2 times |
| Boundaries | PML_8 on open sides; a metal wall only for the ground plane |
| Ports | ground to trace, impedance equal to the design, measured at least 3 substrate heights from the feed |

Vias, bends and connectors need extra mesh lines at each edge and at least 4 across a via barrel. The planner covers straight lines only, so add those by hand and say so.

## Limits

The planner's output has not been run in openEMS on this computer. Treat the first real run as a trial: simulate a plain 50 ohm line and compare it with the `si` impedance result before using it on a new structure. Touchstone version 1 files only.

## Reading the result

Exit code 0 is a pass, 1 a failure, 2 undecided, 3 unusable input. Report 2, 3 and every NOT CHECKED line as open items, because the person will otherwise take silence for a pass.
