# Gerber Gate: progress report

*28 December 2026*

## In short

Gerber Gate is a free add-on ("skill") for Claude that checks a finished KiCad board before you order it. On thirty boards it had never seen, it found **two out of three mistakes that the makers later fixed themselves**, and 71 % in the latest test. Of its 306 findings, only one turned out to be false.

| | First test (26 Dec) | Second test (28 Dec) | Third test (28 Dec) | All |
|---|---|---|---|---|
| Boards | 10 | 10 | 10 | 30 |
| Known mistakes found | 11 of 18 (61 %) | 14 of 21 (67 %) | 12 of 17 (71 %) | **37 of 56 (66 %)** |
| Findings confirmed by hand | 104 of 118 | 76 of 87 | 100 of 101 | **280 of 306** |
| Findings that were false | 0 | 0 | 1 | **1** |

The rest of the findings could not be settled either way from the files and datasheets.

## How it works

1. **Scripts** read the board files and check them against fixed rules, in seconds to a few minutes and the same way every time.
2. **Claude** then reads the board part by part, opens the datasheets and follows the connections, like an experienced friend would.

Together they cover both the simple slips and the mistakes that need real understanding of a chip. Most of what the blind tests found came from Claude's review.

## What it found in the latest test

- **A pet feeder whose battery is shorted** by a track that touches its plug, ahead of the fuse. The review also found that the charger is not connected to the battery and that the processor module does not fit its footprint. Those two are still in the maker's repaired version.
- **An RFID reader that could not have read a tag:** the signal input is not connected to the antenna, and the printed coil has about a tenth of the inductance that it needs.
- **A USB hub that would never see the computer,** with a 3.3 V clock on a pin that takes 2.45 V at most.
- **A display of the wrong polarity** for its driver chip, so that no digit can light. Also still in the repaired version.
- **43 more real findings** that were not on our list of known mistakes.

From the test before: a smart ring whose motion sensor cannot work, a motor board that ties its own 5 V to your computer's USB port, and a game controller board with 3.3 V across eight signals.

## What has been built

- **Checks shaped by 307 real mistakes** that makers found and fixed in their own boards.
- **Datasheet figures for 159 common parts**, so that the scripts know their pins and limits.
- **Checks for the classic mistakes:** missing diodes on relays, reversed protection chips, too much voltage on a transistor's gate, processor pins that cannot do their job, and more.
- **Checks of the wiring on the board itself:** clock tracks that are too long, tracks that go round a protection chip, shorts in the copper as it is saved, and pads whose wiring differs from the schematic.
- **Checks added after the second blind test:** missing I2C pull-ups, crystals with the wrong capacitors, capacitors rated below what a surge lets through, battery plugs the wrong way round.
- **Checks added after the third blind test:** processor modules, chips and headers whose footprint is mirrored; part numbers that come in another package; displays that do not match their driver; clocks and resets outside a chip's limits; and what a module's own USB supply does to the rest of the board.
- **Standard questions for every review**, such as "what happens to each input when the board is off?"
- **Reports that get to the point:** about a dozen errors and warnings on a typical board.
- **More than 4,700 automatic tests**, all passing.
- **Installation in two lines**, as a Claude plugin, tested on Windows and Linux.
- **A fair way to measure.** The known mistakes are written down from the makers' own words before a board is downloaded, and the reviewer is not told that anything is wrong.

## What comes next

The goal is 70 to 80 % of the mistakes on unseen boards, and the latest test reached 71 %. Next:

1. **A fourth blind test** on new boards, now that the checks from the third one are in.
2. **High-speed boards**, then radio boards.

More detail: [test results](real-faults.md), [how the blind tests were done](study/review_test.md), [all fixes](fixes.md).
