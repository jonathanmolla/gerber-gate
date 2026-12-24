# PCB Verify: checklist

Written December 24, 2026, 2:05 PM. The plan and its reasons are in [the training strategy](../specs/2026-12-23-training-strategy.md). This list shows only what is done and what comes next, in the owner's order: basic boards, then high speed, then radio.

`[x]` done and pushed, `[~]` being worked on, `[ ]` not started. Something is ticked only after a tester approved it and the saver pushed it.

## Stage 1: basic boards (power and heat). We are here

### A. Know the parts

- [x] No check runs until every part on the board is known
- [x] Healthy reference board added: STM32H753, 329 of 329 parts known
- [x] Datasheet currents for 20 kinds of part 
- [~] Part figures for the first five test boards: 41 confirmed, 6 corrected, 9 still unsure; not in the app yet
- [~] Part figures for buck-pi5 and eez
- [~] Connector ratings still missing: robot-motor J4 and J5, pigarage J4, servo-hub J5

### B. Get the calculations right

- [x] Track pieces no longer dropped, supplies recognised without help
- [x] Currents of chips with several supply pins: fail only on current that must flow, pass only if the most that could flow fits. Approved after seven rejections
- [x] Copper heat in the right layer 
- [ ] STM32H753 shows 148.6 °C at its hottest point: traced to one converter chip, U21, worked out at 1.74 W because every part is counted at its peak at once, at the converter's worst efficiency, with the coil's loss inside the chip. Check and fix each of these
- [~] Heat vanishes when the board outline can't be read (edgy, pigarage): fixed, with the tester
- [~] Blind vias are given copper between every layer, so they read too cold; a copper layer missing from the stackup stops the heat check
- [~] Copper's resistance uses the hottest point of the whole board instead of its own layer
- [ ] Heat of thin tracks is blurred by the grid (edgy may be 55 to 61 °C, not 47), and a track's heat sits at its midpoint (servo-hub may be 50, not 69)
- [ ] A supply that couldn't be solved adds no heat, and the result doesn't say so; without a temperature, voltage drop assumes 45 °C and can still pass
- [ ] Cap each supply at what its source can deliver
- [ ] "0.0 °C" passes on a supply that wasn't checked
- [ ] Power entering through a resistor from an unnamed net counts too low
- [ ] Remove the last guesses that can pass or fail a board: copper thickness, via plating, air temperature, regulator reference voltage, battery voltage
- [ ] Heat formula checked against measured boards, error range redone: the data of the 19 measured boards behind the ±20% isn't in the project

### C. Learn from good boards

- [x] Five test boards, the STM32H753 and others studied: 28 lessons written
- [~] Lessons tested: 9 can become checks, 16 advice only, 3 dropped; two of the 9 still need a document
- [ ] Chip makers' own boards: check licence and files, add the ones that meet the criteria
- [ ] The 9 proven lessons become checks: transistor the right way round, fuse voltage, gate protection, surge protector voltage, 0.1 µF at motor drivers, regulator output capacitor, current per connector contact, sense tracks, short necks by physics
- [ ] Remove false complaints: capacitors on reference inputs, short necks judged as long tracks

### D. Prove it

- [ ] Test the planted faults and their labels
- [ ] Score again. Last score, not yet approved: 0 of 16 caught by itself, 15 of 16 when given the currents, 1 false alarm on 7 harmless boards
- [ ] Prove each fix by solving again with the suggested width
- [ ] Exam on the 3 hidden boards. It can be used only once, so it waits until the owner is back
- [ ] Report on this stage

## Stage 2: high speed. Not started

- [ ] Study good high-speed boards
- [ ] Choose test boards, plant faults, score
- [ ] Real link speeds from the chips' datasheets, laminate loss
- [ ] Length matching between lanes and in memory groups
- [ ] Fix, test, score again

## Stage 3: radio. Not started

- [ ] Study good radio boards
- [ ] Radio chip and antenna data from the exact parts
- [ ] Noise reaching the antenna or radio, every distance with a source
- [ ] Choose test boards, plant faults, score, fix, score again

## Finish

- [ ] Review of all changes together
- [ ] Update the copy that the desktop shortcut opens
- [ ] Final report: what worked, what failed, what each strategy was worth

Left out for now by the owner: 3D simulation, the new interface, the name.

## Order of work while the owner is away (from 2:05 PM, 8 hours)

Two agents at a time, and a third that only reads. When one job is with the tester, the next one starts.

1. Finish and test both repairs in B, then push them
2. Vanishing heat and the 148.6 °C
3. Test the 53 part figures and the 28 lessons
4. Parts for the last two boards, missing connector ratings
5. Cap the supplies, the "0.0 °C" passes, the last guesses
6. Proven lessons become checks
7. Test the labels and score again
8. If all of this is done: start the study of good high-speed boards
