# Gerber Gate: progress report

*28 December 2026*

## In short

Gerber Gate is a free add-on ("skill") for Claude that checks a finished KiCad board before you order it. On boards it had never seen, it found **about two thirds of the mistakes that the makers later fixed themselves**, and nothing it reported turned out to be false. The goal is 70 to 80 %. We are close, but not there yet.

| | First blind test (26 Dec) | Second blind test (28 Dec) | Both |
|---|---|---|---|
| Boards | 10 | 10 | 20 |
| Known mistakes found | 11 of 18 (61 %) | 14 of 21 (67 %) | **25 of 39 (64 %)** |
| Findings that were false | 0 of 118 | 0 of 87 | **0 of 205** |
| Findings we could not settle | 14 | 11 | 25 |

One board in the second test held only written notes and no circuit. Without it that test gives 11 of 18 (61 %), and both together 22 of 36 (61 %).

## How it works

1. **Scripts** read the board files and check them against fixed rules. They are quick and always give the same answer.
2. **Claude** then reads the board part by part, opens the datasheets and follows the connections. This finds what no fixed rule can.

Claude's review does most of the finding. The scripts alone find 18 % of the mistakes on unseen boards (64 of 352 over all fair tests), and that figure has not risen with the many checks we added.

## What has been done

- **Fewer false alarms.** Built on the open-source checker kicad-happy, with about a quarter of its warnings on the same 27 boards. A typical board now gets 13 errors and warnings from the scripts.
- **76 weak spots found up to today, most of them fixed.** The fixes have their own tests, and independent testers tried to break many of them.
- **Datasheet figures built in** for 153 common parts, so that the scripts know their pins and limits.
- **New checks** for common mistakes: missing diodes on relays, reversed protection chips, too much voltage on a transistor's gate, processor pins that cannot do their job, and more.
- **4,710 automatic tests**, all passing on the current version.
- **A fair way to measure.** The mistakes are written down from the makers' own words and saved before a board is downloaded. The reviewer is not told that anything is known to be wrong.

## What it can find: real examples from this week

- **A smart ring** whose motion sensor cannot work: its data and clock lines are on the wrong pins. The maker repaired two other mistakes that we also found, but this one is still in the repaired version.
- **A board that can hang after USB is unplugged.** The review worked out from datasheets that the supply would stick at about 2.6 V. The maker's own figure is 2.57 V.
- **A motor board that ties its own 5 V to your computer's USB port**, which can damage the port.
- **A synthesizer panel** with three knobs connected to nothing and switches whose positions never leave the board.
- **A game controller board** with 3.3 V running straight across eight signals: eight short circuits.

## What it still misses

- **Where tracks run.** Clock tracks that are too long, or tracks that can bypass a protection chip.
- **Shorts in outdated copper areas.** The skill asks KiCad to refresh the copper before checking, which hides a short in the version you may send to the factory. This was found today and is first on the list.
- **What happens when the board is off**, for example when a signal still drives an unpowered chip.
- **Simple rules not yet in the scripts:** missing I2C pull-ups on two boards, a crystal with the wrong capacitors, a capacitor rated for too little voltage.
- **Consistency.** Two of the ten reviews caught none of the known mistakes on their board.

## How far to trust the numbers

- 39 mistakes on 20 boards is still a small sample. The true figure could be anywhere from about 50 to 75 %.
- The rise from 61 to 67 % is too small to call an improvement.
- The findings were judged by the same Claude session that builds the skill. The wiring was checked on the board files, but not every datasheet figure was looked up again.
- One review takes about 6 minutes and roughly 200,000 tokens.

## What comes next

1. Fix the twelve gaps from this test (77 to 88 in [gaps.md](gaps.md)), starting with the outdated copper.
2. Add fixed questions to Claude's review, such as "what happens to each input when the board is off?"
3. Test again on new boards.
4. When regular boards reach 70 to 80 %: high-speed boards, then radio boards.

More detail: [test results](real-faults.md), [the blind tests](study/review_test.md), [all fixes](fixes.md).
