# How the paid tools work, and what we do differently

Written December 23, 2026, from public pages, papers and one thesis. Nobody's software was opened up or copied. Vendor pages are marketing, so claims are marked as claims.

## Do they learn?

Mostly not. Where the method is described, their accuracy comes from three things:

1. **Physics solvers** for voltage drop, heat and fields.
2. **Fixed rules.** Siemens lists [over 90 for its layout checker](https://www.siemens.com/en-gb/products/pcb/hyperlynx/electrical-design-rule-check/). An older version's list has 10 for power, 18 for emissions and 45 for signals.
3. **Part libraries.** Siemens looks up each [manufacturer part number in models built from datasheets](https://www.siemens.com/en-us/products/pcb/hyperlynx/schematic-analysis/). An article from 2019 gives over 6 million parts.

What is learned sits on top:

- Siemens fits a quick stand-in model to a number of real simulations, then [searches that instead](https://www.siemens.com/en-us/products/pcb/hyperlynx/advanced-solvers/design-space-exploration/). Its example finds near-best values within 25 simulations out of 82,500 combinations. This tunes a design. It does not find faults.
- Siemens' [newer AI features](https://blogs.sw.siemens.com/electronic-systems-design/2026/08/06/from-optimization-to-ai-the-evolution-of-intelligent-pcb-analysis/) are described as a chat helper and help reading results.
- [DRCY](https://arxiv.org/html/2603.15672) uses language models to compare schematics with datasheets. Several runs vote, and a finding seen only once is checked again.

## What they still leave to the user

| Job | What we found |
|---|---|
| Recognise supplies | [Altium's power analyser](https://www.altium.com/documentation/altium-designer/analyzing-pcb/pi-analysis/power-analyzer-keysight/quickstart-guide) goes by power symbols, names, part prefixes and keywords. |
| Currents and limits | Typed in, in Altium and in [Ansys SIwave](https://www.padtinc.com/2020/04/14/making-sense-of-dc-ir-results-in-ansys-siwave/). |
| Decide if it matters | Siemens: the tool flags, the designer decides. |
| Show how accurate it is | No accuracy figures on the vendor pages we read, or in the DRCY paper. One vendor told of [16 hits on a board, of which 4 were real defects](https://www.electronicdesign.com/technologies/eda/article/55417978/e-sharp-ab-ai-design-review-why-generative-models-alone-cant-check-a-schematic). |

The one independent comparison we could read is a [Chalmers thesis](https://odr.chalmers.se/items/d3ff527d-0978-47eb-8317-fa53997633fa) with SIwave: simulated crosstalk was within about 5% of the measurement at the near end and about 21% at the far end. Its voltage drops and temperatures were only simulated.

## What we build that they don't show

In order. Each one is scored before the next starts.

1. **Work out the supplies from the circuit itself.** A coil followed by capacitors is a converter's output whatever the net is called. KiCad boards also store each pin's role (power input, power output), which our app ignores today. Every supply is shown with the evidence for it.
2. **Find the weakest point without asking for a current.** Work out what each stretch of copper can carry, and point at the place that carries far less than the rest of the path or than the fuse, coil or regulator allows. This should let the app flag a pinched supply with nothing typed in, where it now scores 0 of 15.
3. **Prove the fix.** Apply the suggested width in the model, solve again and show the result after the fix.
4. **Better heat.** Our track formula (IPC-2221) is [known to be too cautious](https://resources.altium.com/p/ipc-2221-vs-2152-truth-about-pcb-trace-current-ratings) near copper planes. For the thesis' 0.25 mm track at 5 A it gives a rise of about 525 °C, where their simulation peaks at 182 °C. For its 2 mm and 10 mm tracks ours is the lower one. We need measured boards to settle it. Also let copper resistance rise with temperature, as [Cadence does](https://www.cadence.com/en_US/home/resources/datasheets/celsius-powerdc-solver-ds.html).
5. **Publish our score.** Faults found, false alarms and what could not be checked, for every release. We found no vendor that does.
6. **Say what is covered.** Each check is shown as covered, partly covered or blind for this board.

Borrowed, because they work: accept a warning with a written reason, ask for confirmation of anything found only once, and a list of rules to compare ours with.

## A 3D field solver

Feasible for small pieces, not for whole boards on a laptop.

- **How Siemens does it:** its rule checker [finds the spots that need 3D](https://www.siemens.com/en-us/products/pcb/hyperlynx/advanced-solvers/full-wave-solver/) (vias, connectors, capacitors in the line), cuts them out, solves them and joins the results to simple models of the plain track between them.
- **What free tools do:** [Antmicro's flow](https://antmicro.com/blog/2025/07/recent-improvements-to-antmicros-signal-integrity-simulation-flow), [RFsim](https://forum.kicad.info/t/rfsim-kicad-10-plugin-that-simulates-the-s-parameters-of-an-rf-structure-directly-in-the-pcb-editor-with-the-openems-fdtd-solver-or-the-emerge-fem-solver/72204) and [kicad2ems](https://forum.kicad.info/t/kicad2ems-direct-layout-to-electromagnetic-simulation-tool/72007) already pass board pieces to a free solver. None of their pages describes choosing the spots, joining the pieces and giving a verdict, and none gives run times or error figures.
- **Our gap to fill:** choose the spots automatically, cut, set mesh and ports, solve, join, and give a verdict with its uncertainty.
- **Cost:** twice as fine a grid takes over 8 times as long (Antmicro). Expect minutes to hours per piece, so it must be optional.
- **Before starting:** power and heat finished, fast signals scored, one small trial (a single via) compared with published measurements, and the solver's licence checked.

## Not settled

- The size and rules of the paid part libraries. We can't match millions of parts, so structure and pin roles come first, then datasheet values for common parts.
- How Siemens and Cadence recognise supplies. Their public pages don't say.
- Not readable: a Cadence page on learned models, and the Chalmers 2025 thesis that reports temperatures matching measurements.
