---
name: spice-sim-debug
description: "Run ngspice without a window on operating point, DC, AC and transient decks, turn convergence and stability problems into messages that name the net, and judge results against locked limits. Use whenever someone mentions SPICE, ngspice, simulation, convergence, \"timestep too small\", \"singular matrix\", loop stability, phase margin, ripple, start-up or settling, or wants a regulator, filter, charger or amplifier circuit checked before it is built."
---

# SPICE simulation and debugging

A simulation that runs is not one that passes, and a patch is not a fix until the same limits have been met again. This workflow keeps those apart.

## Steps

1. Write down the limits before the first run, from the datasheet or the person, in `limits.toml`:
   ```toml
   [[check]]
   name = "Output at full load"
   analysis = "op"        # op, dc, ac or tran; the deck must contain it
   expr = "v(out)"
   take = "final"         # final, min, max, pp, at, phase_margin
   min = 3.2
   max = 3.4
   unit = "V"
   ```
2. Run it. The deck needs its own `.op`, `.ac` or `.tran` line and no `.control` block.
   ```
   python "$HOME/.claude/pcb-tools/pcb.py" spice run deck.cir --limits limits.toml
   ```
3. If it fails, read the net or model named, form one explanation, change one thing in the circuit, and run again.
4. Before saying it works, confirm that the deck on disk is the one that passed:
   ```
   python "$HOME/.claude/pcb-tools/pcb.py" spice status deck.cir --limits limits.toml
   ```

The first run writes a `.lock` file beside the limits. If a limit changes later, the script stops. That is deliberate: a limit relaxed to get a pass hides the fault. Fix the design instead. Only use `--accept-limits "reason"` when the person has agreed to that exact change in this conversation, and do not delete the lock or the run log.

## Reading failures

- **No DC path at a net**: find the missing connection first. A large resistor to ground is right only if the real circuit leaks there.
- **Step too small near a net**: look for zero rise times, ideal switches or a loop with no resistance. Loosening `reltol` or adding `cshunt` hides it, so say so if you do it.
- **Model missing**: get the maker's model. Do not write a stand-in from memory; if a generic part is used, say that the result is only as good as that part.
- **Phase margin**: `expr` must be the loop gain, with the loop broken and the sign set so that it starts near 0 degrees.

## Limits

Results are for ideal parts at the stated values unless the deck includes tolerance, temperature and parasitics. Say which of these it left out.

## Reading the result

Exit code 0 is a pass, 1 a failure, 2 undecided, 3 unusable input. Report 2, 3 and every NOT CHECKED line as open items, because the person will otherwise take silence for a pass.
