---
name: bom-datasheet-grounder
description: "Accept a part only when its part number, pinout, absolute maximum ratings and thermal resistance are quoted from a datasheet on disk, and find part numbers that contradict their schematic values. Use whenever someone picks, swaps, checks or orders components, asks for a part number, pinout, package, rating, theta JA or SPICE/IBIS model, or wants a BOM reviewed, and before you state any such figure from memory."
---

# Parts backed by datasheets

Part numbers and ratings recalled from memory are often almost right, and that is the kind of error that reaches the assembled board. So a value counts only if the script finds it in the datasheet.

## Steps

If the board is not a `.kicad_pcb` (Altium, Eagle, PADS and others), convert it first, and tell the person that results apply to the converted copy:
```
python "$HOME/.claude/pcb-tools/pcb.py" import board.PcbDoc -o converted/board.kicad_pcb
```

1. Check the board's own part numbers. This finds missing ones and values that contradict them.
   ```
   python "$HOME/.claude/pcb-tools/pcb.py" bom check board.kicad_pcb
   ```
2. Download each datasheet from the maker or an authorised distributor, after asking the person if downloads need approval. Check the exact part: part numbers one digit apart are often different parts.
3. Find the facts and their pages:
   ```
   python "$HOME/.claude/pcb-tools/pcb.py" bom find part.pdf "Thermal Resistance"
   ```
4. Record them in `parts.toml`:
   ```toml
   [[part]]
   refs = ["U1"]
   mpn = "ABC1234-33XY"
   family = "ABC1234"             # as the datasheet prints it
   kind = "ic"                    # ic, passive, connector, other
   datasheet = "abc1234.pdf"
   pins = { "1" = "VDD", "2" = "GND" }   # every pad, read from the datasheet
   spice = "none"                 # a file, a link, or "none" after looking
   ibis = "none"
   [[part.fact]]
   name = "theta_ja"
   value = 113
   unit = "C/W"
   page = 6
   quote = "Thermal Resistance, SOT-23"
   ```
   An `ic` needs `abs_max_supply`, `theta_ja` and `max_tj`; a `passive` needs `rating`; a `connector` needs `current_rating`.
5. Accept the parts:
   ```
   python "$HOME/.claude/pcb-tools/pcb.py" bom check board.kicad_pcb --parts parts.toml
   ```

If the datasheet does not give a value, say so and leave the part unaccepted. Do not copy a value from a similar part. Theta JA depends on the test board, so record which one.

## Limits

The script proves that a number is printed beside the quote, not that it is the right row for this package. Read the row yourself. Scanned datasheets have no text to search. Stock, price and end-of-life status are not checked.

## Reading the result

Exit code 0 is a pass, 1 a failure, 2 undecided, 3 unusable input. Report 2, 3 and every NOT CHECKED line as open items, because the person will otherwise take silence for a pass.
