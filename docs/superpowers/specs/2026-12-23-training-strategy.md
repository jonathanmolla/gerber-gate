# How we improve PCB Verify from here

Written December 23, 2026. "Training" means: run the app on boards with known faults, find out why it missed one, fix that, and run it again. No AI model is trained yet.

## What I read

- Databricks, Generative AI Fundamentals: only the public course page. The lessons need a sign-up form with a name, work email and phone number.
- [Databricks agent docs](https://learn.microsoft.com/en-us/azure/databricks/agents/concepts/): the evaluate-and-iterate step.
- Anthropic: [evals for agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents), [multi-agent systems](https://www.anthropic.com/engineering/multi-agent-research-system), [long-running agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents), [course list](https://github.com/anthropics/courses).
- OpenAI: [evaluation best practices](https://developers.openai.com/api/docs/guides/evaluation-best-practices), [receipt inspection example](https://developers.openai.com/cookbook/examples/partners/eval_driven_system_design/receipt_inspection) (the last part only as a summary).

They are written for AI models. PCB Verify is a rule-based checker, so only the testing advice carries over. It gives the same answer every time, so repeated trials are not needed.

## The loop

1. Score the app.
2. Take the worst miss and find the stage that failed.
3. Fix that one thing, test first.
4. Score again. Keep the fix only if it catches more and adds no false alarm.
5. Move every case it now catches into the must-stay-caught set.

A practice scoring run of 21 boards took about a minute, so scoring after every change is cheap.

## Train one step at a time

Added December 23, 10:10 PM, after the first scores (not yet checked by the tester): with nothing filled in, the app caught 0 of 11 planted faults, and 8 were lost because it never recognised the supply.

A whole-board score only shows that something failed. So each step the app takes gets its own small test, and we work on the step that loses the most faults:

| Step | Its own test |
|---|---|
| Recognise the supply | Does it find the listed source, load and voltage on an unchanged board? |
| Know the current | Is its own estimate close to the listed current? |
| Connect the copper | Does it call the proven connections connected? |
| Work out the heat | Does it match the answer key's temperature? |
| Name the place | Is it within 5 mm of the planted fault? |

- The first two need no planted faults and no KiCad job, so any open board with a stated supply can be used. They start with the 8 supplies on our visible boards. Now it says nothing about 4 of them and crashes on a fifth.
- Rules for recognising supplies must be general. They are written on some boards and checked on others, so the app can't just learn our boards by heart. The 3 hidden boards stay out.
- The whole-board score still decides whether a fix is kept.
- In the normal run the app only estimates the current, so a warning at the right place counts as a success. It must not claim a certain failure from a guessed current.

## Quality rules

| Rule | Where it comes from |
|---|---|
| 20 to 50 cases are enough to start. We have 15 and expect about 36, so no more board searching before the first score. | Anthropic |
| Always score harmless changes and untouched boards too, or the app learns to raise alarms on everything. | Anthropic |
| A case nothing can pass is probably a broken case. Check the case before blaming the app (the 3 motor driver cases were ours). | Anthropic |
| Read each miss by hand before trusting the total. | Anthropic |
| Record the stage of each miss: read the board, recognise the supply, connect the copper, work out the heat, report the right place. | OpenAI |
| Weigh a missed fault and a false alarm separately. Proposed: one missed harmful fault counts as 10 false alarms. The owner decides. | OpenAI for the idea, the 10 is ours |
| One app change at a time, so the report can say what each was worth. The 3 hidden boards are used once, at the end. | Ours |

With this few cases, one extra catch is a hint and not proof. Reports give counts, never only a percentage.

## Efficiency rules

- At most two agents on code, on separate files, plus one that only reads (see below). Anthropic reports agents using about 4 times the tokens of a chat and multi-agent systems about 15 times, and calls most coding a poor fit for many agents.
- One list of known problems with a pass or fail each, one problem at a time, saved to Git after each.
- Ranking model: not before the simple fixes stop helping. About 36 cases are too few to train a model and test it fairly.

## Who does what

The owner decided this on December 24, 2026. The owner talks to the orchestrator, and the orchestrator directs the agents.

| Role | Does | Never does |
|---|---|---|
| Orchestrator (the main session) | Turns what the owner wants into jobs, gives each job to an agent, decides what comes next, reports to the owner | The work, the testing or the saving |
| Worker agent | Does one job: an app change, test first, or a search for part numbers and datasheet limits | Approves its own work |
| Tester agent | Tries to prove the work wrong: against the datasheet, on real boards, with new tests | Tests work that it did itself, repairs it |
| Saver agent | Runs the full tests, commits and pushes what the tester approved, updates the project log | Saves work that is not approved or whose tests fail, changes the work |

- Work goes from worker to tester to saver. If the tester finds a fault, the work goes back to the worker with the tester's report.
- While one job is being tested, the worker starts the next, on other files.
- At most two agents that run the app, its tests or KiCad at once. A third agent may run beside them if it only reads: datasheets, figures, lessons (owner, December 24). The laptop health guard can pause them all, and if memory runs short again the third one waits.
- Any change to this needs a reason and the owner's yes.

## Part information is required for a power verdict

The owner decided this on December 23, 2026.

- **What is required:** a value for every resistor, and a part number for every chip, transistor, fuse and coil on a supply's path. It may come from the board file, a BOM or typing.
- **How it is asked for:** the app reads the board file first, then lists only what is missing. A BOM fills it in one go.
- **Without it:** that supply gets no pass or fail, and the app names the parts it needs. All other checks still run.
- **What it is for:** the most current the circuit can deliver, from sense and limit resistors, fuse and coil ratings and the regulator's limit. That is compared with what the copper can carry.
- **What it can't give:** the exact current of a chip (its software decides) or of something plugged in. If nothing on the board limits the current, the app asks for that one number.
- **Needs building:** datasheet figures for many more parts. Only 15 chips or chip families are built in now.
- **Collected for the test boards too:** for each board we train on, the part numbers and datasheet limits on its supply paths, each with its source. They come only from the board's own files and the datasheets, never from the answer key. Scored as a third way of running the app, "with parts", beside "by itself" and "told the current".

## Every part is known before anything is checked

The owner decided this on December 24, 2026. It replaces the narrower rule above, which held back only the power verdict.

- **The rule:** no check runs until every fitted part is known. Resistors and capacitors need a value; every other part needs its part number, from the board, a parts list or typing.
- **Disagreement counts as unknown.** If the board says 4k7 and the parts list says 10k, the app asks which is right.
- **Not asked for:** sockets, switches, jumpers, test points, net ties, fiducials and heat sinks. No figure of theirs is used yet. The current that leaves through a socket is asked for separately.
- **Built:** December 24, in `parts.needed()` and `analyse.run()`. The scoring in `bench/` calls the power checks directly, so its scores don't include this rule yet.

## Learn from good boards first

The owner asked for this on December 24, 2026: planted faults test what the app can do, but it must first learn how high-quality boards are laid out, what belongs where and why, what shows that something is going wrong, and how to improve it. Every stage (basic, high speed, radio) starts with this study.

For each good board:

1. **What is where.** Where power comes in, converters, their coils and capacitors, the parts that draw most, connectors, sensitive parts, ground, layers.
2. **Why it is there.** The reason from the chip maker's layout guide, an application note, a standard or physics, with document and page. Where the board does something else than the guide, find out why.
3. **Measured, not described.** Distances, loop areas, copper width and vias per ampere, distance from each supply pin to its capacitor, unbroken ground under the parts that need it.
4. **What shows that it goes wrong.** For each lesson: what happens without it, the first thing that can be measured in the board file, and from what value it matters.
5. **What improves it.** The smallest change that cures it, for the app's advice.
6. **What the app says today.** Does it see this, miss it, or complain about something that is right?

From lesson to check:

- What good boards have in common is a hint, not a limit. A lesson becomes a check only with a published source or physics behind it, in `references/rules.md`.
- It must hold on boards that were not used to find it. The 3 hidden boards are never studied.
- Then a fault that breaks exactly this lesson is planted, to see whether the app catches it and leaves the good board alone.
- The lessons are kept in `references/good-boards.md`, because the app and later sessions know only what is written down.

Good boards means makers' own evaluation and reference boards, and finished open designs that were built and used. Popularity alone doesn't count.

## Learn from common and major mistakes

Decided by the owner on December 24, 2026. The app verifies, so it has to know what usually goes wrong and what does the most damage. In every stage, next to the good boards, we study both kinds of mistake. Each one becomes a check only with a source, a way to detect it from the board's files, a sourced limit, and a test on good boards for false alarms. The most severe, most common and most surely detectable come first.

## The app lists findings and gives no verdict

Decided by the owner on December 24, 2026. The app doesn't pass or fail a board. It says what could be fixed, where, how severe it is and why, and how to fix it. A problem that isn't proven is marked as possible, with what would confirm it. What could not be checked is listed too. Inside the program a check may keep its own verdict, for tests and scoring.

A finding that is strictly about one manufacturer's limits, such as JLCPCB's, isn't a fault, because another manufacturer may be able to make the board. It is shown apart and not counted in scores.

## Healthy boards

Real, finished boards that we keep as they are, listed in `bench/healthy.toml`. Every failure on one must be explained, and every pass must rest on known figures. They are not planted in, not hidden, and not part of the sealed scoring list.

A board that meets these criteria is added without asking the owner, who is told afterwards: a value or part number for every part, schematic and layout, a stackup in the file, a finished layout, and a licence that allows our use.

| Board | Parts known | Failures | Judged |
|---|---|---|---|
| `stm32h753-antmicro` (December 24) | 329 of 329 | 2, both JLCPCB limits: 0.10 mm via holes (limit 0.15) and pads 0.13 mm from the edge (limit 0.20) | Both true for JLCPCB. The board's own rules allow 0.10 mm holes, and its designer accepted the edge pads one by one |

What it showed:

- **A pass that nothing supported, fixed:** heating in ground passed although it was worked out from placeholder currents. Now it passes only if every current that returns through ground is known.
- **Then decided with real figures:** 20 kinds of part on this board got their currents from datasheets, each with its page in `references/rules.md`. With all of them at their highest at once, ground tracks warm by 0.3 °C and ground vias by 4.0 °C, against a limit of 20 °C. Both pass.
- **Open to question:** all parts at their highest at once ask for 3.5 A at the debug USB port, more than USB-C delivers at 5 V (3 A). So the 68 warnings about heating in its supply copper are an upper limit, not a finding. Next, cap each supply at what its source can deliver.
- **Two more faults in the app, fixed:** it demanded a capacitor at the STM32's battery pin, which ST only recommends, and it lost the voltage of a supply behind a measuring resistor.
- **Found by an independent check of the figures, fixed:** supply pins of one chip that share a net were not added, so an STM32 with VDD and VBAT together counted as 0.087 mA instead of 620. All 427 tests had passed. Also too low: the limit of a USB switch (typical taken for the most), a connector's rating (one contact instead of all), and four chips.
- **Worth asking the designer:** the resistor that sets the limit of the USB switch U13 (R82, 12.1 kΩ, typically 0.56 A) is outside the 1.94 to 6.8 kΩ in its datasheet.
- **Still wrong:** a 3 V coin cell holder that isn't fitted is treated as a 4.2 V lithium cell, because the net is called VBAT.

## No guesswork

A figure in a verdict comes from the board file, a datasheet, the user, or physics with a source. If one is missing, we look for it in outside sources until there is an answer (owner, December 24; the order of sources is in `CLAUDE.md`). Only for a user's own board, where the app can't search, is the answer "can't be decided" and what is needed.

"99.999% correct" can't be shown by testing: with no error at all, it would take about 300,000 independent cases to claim one error in 100,000 with 95% confidence. So we hold to something we can show: no wrong pass or fail in any case we have, the number of cases next to every score, and a stated uncertainty on every number.

When a supply is judged against its limit (decided by the orchestrator on December 24 after seven test rounds, for the owner to confirm):

- **Fail** only if the current that must flow is already over the limit and nothing about the circuit is in doubt.
- **Pass** only if the most that could flow is within it, all from known or typical figures.
- **Everything else** is "can't be decided", with both figures. A doubt is another way in for power, a regulator that isn't shown to be fed, an unknown module on the supply, or a pin whose role isn't certain.
- **The price:** some overloads that the app used to fail now read "can't be decided", such as eez with 100 mA typed on every part.

Figures the app still fills in by itself, to be replaced one at a time:

| Figure | What it uses now | What replaces it |
|---|---|---|
| Current of a chip without a datasheet figure | 5, 20 or 50 mA by pin count, or a rough figure for its family | Its datasheet, or typed |
| Current out of a connector | The limit of the switch before it or the rating of its contacts, where known (AP22615, JST SH); otherwise 100 mA, or 500 mA for USB | Typed, or the limit of the fuse, driver or regulator before it |
| Efficiency of a switching regulator | The lowest point of its datasheet curve, where known (TPS62A06); otherwise 90% | Its datasheet curve at that load |
| Reference voltage of a regulator | The common value that best fits the net's name | Its datasheet |
| Voltage of a battery net | 4.2 V | The cell's datasheet, or typed |
| Copper thickness without a stackup | 35 µm | Typed from the maker's stackup |
| Copper plated in vias | 20 µm | The manufacturer's figure |
| Air temperature | 25 °C | Asked for |
| Speed of a fast link | The usual speed of its kind | The slower of its two chips |
| Loss of the laminate without a figure | 0.02 | The laminate's datasheet |
| Radio band without a known chip | 2.4 GHz | The radio's datasheet |

The first, second, third and fifth already can't pass or fail a board. The others still can, so they come first: copper thickness, via plating, air temperature, reference voltage, then link speed, laminate and radio band with their own niches.

## Radio boards: what is required

The owner decided this on December 24, 2026. The part information step above serves power, fast signals and radio alike.

- **Radio chip data is required.** The part number of the radio, and from its datasheet the impedance its antenna pin expects. Without it the matching parts get no pass or fail, and the app names the missing part.
- **Antenna rules come from the exact part.** The part number of the module or antenna gives its clear area and where the antenna sits. Without the part or a published clear area, the app says so and asks. Today only Espressif modules have a rule.
- **Noise reaching the radio is checked.** New check: switching regulators, their coils, and fast tracks or clocks too close to the antenna, its feed line or the radio. Every distance needs a published source in `references/rules.md`; without one it can only ask for a look.
- **3D simulation is left out for now** (owner, December 24). We discuss it once everything else works.
- **Measurement can't be done by the app**, because the board doesn't exist yet. We compare our simulation with published measurements, and can read a user's own measurement file (Touchstone) once their board is built.

## Order

Changed December 24 by the owner: basic boards first (power and heat, no guesswork), then fast signals, then radio.

Basic boards, in this order: every part known (done); replace the filled-in figures above, with datasheet limits for the parts on the test boards; then steps 3 to 9 below.

Changed December 23, 11 PM, after [reading how the paid tools work](2026-12-23-paid-tools-study.md). They ask the user for supplies and currents. We work them out.

1. Done: dropped-track bug. With currents given, the app went from 9 to 13 of 15 faults caught, and from 2 false alarms to 0.
2. Done: supplies it doesn't recognise by itself. None of the 16 new faults is lost here now (12 before), but it still catches 0 of 16.
3. Now: weakest point of a supply, found without knowing the current.
4. Part information: collect it for the test boards, work out the most current each supply can deliver, and score "with parts".
5. "0.0 °C" passes on a supply it couldn't check.
6. Replant the cases (some strips stop 0.0001 mm short of their pad), have them tested, and take the official starting score on the old version (`7a8183c`) and the new one.
7. Heat formula, checked against measured boards.
8. Prove the fix: solve again with the suggested width.
9. Hidden-board exam and the report.
10. Fast signals: test boards, planted faults, score, fixes. Then radio the same way.
