---
name: highspeed-si-pi-review
description: "Check a KiCad layout against numeric budgets: controlled impedance (single-ended and differential, from a field solver), pair and group skew, return-path gaps and plane splits under critical nets, ground vias at layer changes, and voltage drop. Use whenever someone mentions impedance, USB, Ethernet, HDMI, differential pairs, length matching, skew, plane splits, return current, IR drop, power planes, signal or power integrity, or asks \"is this routing OK?\" for a fast or high-current net."
---

# Signal and power integrity review

Judgements such as "looks fine" cannot be checked later, so each one here is a number against a budget set in advance.

## First look

With no budget yet, start with the automatic analysis. It finds the links by name, follows them through vias and series parts, and gives the eye, loss, crosstalk, fastest rate, supply impedance and radio checks:
```
python "$HOME/.claude/pcb-tools/pcb.py" analyse board.kicad_pcb --report report.html
```
Add `--bom parts.csv` if there is one. Its loads are estimates, and links with unusual names are missed, so say which ones it found. Use the steps below for limits that must hold.

## Steps

If the board is not a `.kicad_pcb` (Altium, Eagle, PADS and others), convert it first, and tell the person that results apply to the converted copy:
```
python "$HOME/.claude/pcb-tools/pcb.py" import board.PcbDoc -o converted/board.kicad_pcb
```

1. Get the budget from the interface standard, the datasheet or the person, and note the source as a comment. If nobody knows a number, leave that section out; it is then reported as NOT CHECKED.
   ```toml
   [[impedance]]
   nets = ["USB_D+", "USB_D-"]   # one net, or two for a pair
   ohms = 90
   tol_pct = 10
   [[skew]]
   nets = ["USB_D+", "USB_D-"]
   max_ps = 25
   [[return_path]]
   nets = ["USB_D+", "USB_D-"]
   reference = "GND"
   max_gap_mm = 0.5
   max_stitch_mm = 3
   [[drop]]
   setup = "power.toml"          # made with: pcb.py check init board.kicad_pcb
   ```
2. Run it:
   ```
   python "$HOME/.claude/pcb-tools/pcb.py" si board.kicad_pcb --budget budget.toml
   ```
3. For each failure, give the net, the place, the number, the budget and the change that would fix it. Short pieces at pads and connectors often miss the impedance. Report them with their length and let the person decide; do not drop them.
4. After a layout change, run it again on the saved board.

The first run writes a `.lock` file beside the limits. If a limit changes later, the script stops. That is deliberate: a limit relaxed to get a pass hides the fault. Fix the design instead. Only use `--accept-limits "reason"` when the person has agreed to that exact change in this conversation, and do not delete the lock or the run log.

## Limits

- The impedance solver is within 3% of published formulas and adds that to its uncertainty. The board's real permittivity and etching usually matter more, so ask the maker for controlled impedance on anything with a tolerance of 10% or less. JLCPCB offers it on four or more layers.
- The `si` command does not cover loss, crosstalk, eye diagrams or supply impedance; `analyse` estimates them for the layout alone. Neither includes chip packages, connectors or cables. For links above about 3 Gbit/s, say that a person and a full simulator are needed.

## Reading the result

Exit code 0 is a pass, 1 a failure, 2 undecided, 3 unusable input. Report 2, 3 and every NOT CHECKED line as open items, because the person will otherwise take silence for a pass.
