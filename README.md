# Gerber Gate

**Find the mistake before you pay for the board.**

KiCad checks that your board matches your schematic. It doesn't know what your chips need. Gerber Gate does the part a friend with experience would do: it reads your finished design, compares it with how the parts really work, and tells you what to fix, in plain words, before you order.

It is a free skill for Claude. Ask it "check my board before I order it", and it does the rest.

## The kind of mistake it finds

All of these come from real boards that people had designed and shared:

- A power chip with **no ground at all**. Its only ground pin is the pad underneath, and the footprint didn't have one.
- A MOSFET placed **backwards**, so the battery was charged straight through it with no control.
- A battery charger whose heat pad was wired to **5 V instead of ground**.
- Five pull-up resistors with **both ends on the same net**, which joined the 3.3 V supply to the data lines.
- A connector wired in **reverse order**, so every plug-in module would get its power on the wrong pin.
- A smart ring whose motion sensor had its **data and clock lines on the wrong pins**. The maker hadn't noticed.
- A motor board that tied its own 5 V to **your computer's USB port**.
- A 3.3 V track running **straight across eight signals**: eight short circuits on one board.
- A board that could **hang after USB is unplugged**. The review worked out a stuck supply of about 2.6 V from the datasheets. The maker's own figure was 2.57 V.

## Watch it check a board

This is a real review, shortened. The board is a wireless cup warmer with 58 parts that its maker shared on GitHub.

**You ask:**

> Check my board before I order it.

**1. It reads the whole design.** Every part, every pin and every connection, in the schematic and on the board.

**2. It checks the wiring.** On this schematic, the current version raises three alerts:

```
error    Z3 (SMBJ15A) is backwards: it conducts from VOUT_12V straight to SYS_GND
error    Z4 (SMBJ18A) is backwards: it conducts from VRECT straight to SYS_GND
warning  Possible: Z1 (SMF13A Z1) is backwards: it holds AC1 at about 0.7 V
         instead of clamping it only when the voltage is too high
```

**3. Claude opens the datasheets.** It compares all 40 pins of the wireless power chip with its datasheet, and the circuit around it with the chip maker's reference design.

**4. You get a list, worst first, with the fix for each:**

| | What is wrong | What would happen | What to do |
|---|---|---|---|
| **Critical** | Surge diode Z1 is in backwards | The receiver probably won't power up, and Z1 can overheat | Swap its two connections |
| **Critical, possible** | On Z3 and Z4, the pad numbers and the printed markings disagree | An assembly service could fit them backwards and short both supplies to ground | Connect the supply to pad 1 and ground to pad 2 |
| **High** | The capacitor across the coil is missing | The charging pad may not notice the cup warmer | Add about 3.3 nF, as in the chip maker's reference design |
| **High** | The heater switches on at full power, 12 W | The chip allows 2.5 W at power-up, so it may restart over and over | Switch the heater on slowly |

The full list has six more points. It also says what was fine (all 40 pins of the main chip) and what only a prototype can show (how well the coil is tuned).

**Was it right?** Claude was given the board as it was before the maker's own repair, and wasn't told that anything was wrong. It pointed at the same three diodes that the maker went on to turn round. On the repaired board, all three alerts are gone.

## Built on real boards, not on theory

Its checks were developed and tested on **139 real KiCad boards** that people shared, from small sensor boards to motor controllers and flight electronics. Together they hold **16,770 parts and 68,236 pin connections**.

What sets it apart is what it learned from: **307 mistakes that makers found and fixed in their own boards**. They shaped the checks it runs today, and more than 4,700 automated tests make sure that what it has learned stays learned.

Then Claude used it to review twenty boards it had never seen, without being told that anything was wrong:

- it caught **nearly two out of three mistakes** that the makers themselves later fixed (25 of 39)
- it reported dozens of real ones that **no maker had listed**
- of its 205 findings, we confirmed 180 by hand, and **not one turned out to be false**

## Why you'll want it next to KiCad

- **It explains itself.** Every finding says what is wrong, where, and what to do about it.
- **It's honest.** What it can't prove, it calls "possible". It never stamps your board "passed" or "failed".
- **It gets to the point.** On a typical board its automatic checks raise about a dozen alerts, not hundreds.
- **It keeps its hands off your design.** It reads your files and never changes your board.
- **It's free and open.** MIT licence, for KiCad 5 to 10.

## Try it in two minutes

You need [Claude Code](https://code.claude.com), Python 3.10 or newer, and a KiCad project. There is nothing else to install.

macOS or Linux:

```
git clone https://github.com/jonathanmolla/gerber-gate
mkdir -p ~/.claude/skills
cp -r gerber-gate/skills/* ~/.claude/skills/
```

Windows (PowerShell):

```powershell
git clone https://github.com/jonathanmolla/gerber-gate
New-Item -ItemType Directory -Force $HOME\.claude\skills
Copy-Item gerber-gate\skills\* $HOME\.claude\skills -Recurse -Force
```

Then open your KiCad project folder in Claude Code and ask:

> Check my board before I order it.

If KiCad 8 or newer is installed, Gerber Gate runs KiCad's own design rule check too, on a copy.

## Good to know

A full review takes about seven minutes. Gerber Gate is your second pair of eyes before you order, and it works best together with KiCad's own checks and a prototype. How we tested it is written down openly in [the test results](docs/real-faults.md), and [the progress report](docs/progress.md) shows how far it has come.

Got a board with a story? Tell us what went wrong. Every real mistake makes the next check better.

Free under the MIT licence. See [LICENSE](LICENSE).

For developers: run the tests with `python run_tests.py`. The [working notes](docs/notes.md) explain how everything fits together.
