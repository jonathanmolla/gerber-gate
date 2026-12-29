# Gerber Gate: progress report

*28 December 2026*

## In short

Gerber Gate is a free add-on ("skill") for Claude that checks a finished KiCad board before you order it. On twenty boards it had never seen, it found **nearly two out of three mistakes that the makers later fixed themselves**, and not one of its 205 findings turned out to be false.

| | First blind test (26 Dec) | Second blind test (28 Dec) | Both |
|---|---|---|---|
| Boards | 10 | 10 | 20 |
| Known mistakes found | 11 of 18 (61 %) | 14 of 21 (67 %) | **25 of 39 (64 %)** |
| Findings confirmed by hand | 104 of 118 | 76 of 87 | **180 of 205** |
| Findings that were false | 0 | 0 | **0** |

The rest of the findings could not be settled either way from the files and datasheets.

## How it works

1. **Scripts** read the board files and check them against fixed rules, in seconds to a few minutes and the same way every time.
2. **Claude** then reads the board part by part, opens the datasheets and follows the connections, like an experienced friend would.

Together they cover both the simple slips and the mistakes that need real understanding of a chip. Most of what the blind tests found came from Claude's review.

## What it found in the latest test

- **A smart ring** whose motion sensor cannot work, because its data and clock lines are on the wrong pins. The maker repaired two other mistakes that Gerber Gate also found, but this one is still in the repaired version.
- **A board that can hang after USB is unplugged.** The review worked out from datasheets that the supply would stick at about 2.6 V. The maker's own figure is 2.57 V.
- **A motor board that ties its own 5 V to your computer's USB port**, which can damage the port.
- **A synthesizer panel** with three knobs connected to nothing and switches whose positions never leave the board.
- **A game controller board** with 3.3 V running straight across eight signals: eight short circuits.
- **28 more real findings** that were not on our list of known mistakes.

## What has been built

- **Checks shaped by 307 real mistakes** that makers found and fixed in their own boards.
- **Datasheet figures for 153 common parts**, so that the scripts know their pins and limits.
- **Checks for the classic mistakes:** missing diodes on relays, reversed protection chips, too much voltage on a transistor's gate, processor pins that cannot do their job, and more.
- **Checks of the wiring on the board itself:** clock tracks that are too long, tracks that go round a protection chip, shorts in the copper as it is saved, and pads whose wiring differs from the schematic.
- **Checks added after the latest blind test:** missing I2C pull-ups, crystals with the wrong capacitors, capacitors rated below what a surge lets through, battery plugs the wrong way round.
- **Standard questions for every review**, such as "what happens to each input when the board is off?"
- **Reports that get to the point:** about a dozen errors and warnings on a typical board.
- **More than 4,700 automatic tests**, all passing.
- **A fair way to measure.** The known mistakes are written down from the makers' own words before a board is downloaded, and the reviewer is not told that anything is wrong.

## What comes next

The goal is 70 to 80 % of the mistakes on unseen boards. Everything the latest test pointed to has been built. Next:

1. **Another blind test on new boards**, to measure what the new checks add.
2. **Easy installation** as a Claude plugin.
3. **High-speed boards**, then radio boards.

More detail: [test results](real-faults.md), [how the blind tests were done](study/review_test.md), [all fixes](fixes.md).
