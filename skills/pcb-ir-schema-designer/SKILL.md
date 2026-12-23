---
name: pcb-ir-schema-designer
description: "Describe a KiCad board as a small, diffable JSON model and change it only through typed patches: net classes, stackup, keepouts, reference planes, pin connections, footprints. Rejects floating pins, footprint and symbol mismatches, and stackups without permittivity, loss tangent or copper thickness. Use whenever someone wants to plan, propose, review or compare a schematic or layout change, set up a stackup or net classes, or asks what is connected to what, even if they never say \"IR\". Use it before suggesting raw coordinates or editing a .kicad_pcb by hand."
---

# PCB model and typed patches

Raw board files are thousands of coordinates, so a small slip in them is invisible. The model holds only the decisions that matter, and each change is one that can be checked and compared.

## Steps

If the board is not a `.kicad_pcb` (Altium, Eagle, PADS and others), convert it first, and tell the person that results apply to the converted copy:
```
python "$HOME/.claude/pcb-tools/pcb.py" import board.PcbDoc -o converted/board.kicad_pcb
```

1. Read the board. This never changes it.
   ```
   python "$HOME/.claude/pcb-tools/pcb.py" ir read board.kicad_pcb -o board.ir.json
   ```
2. Fix or report what the check finds before planning anything on top of it.
3. Write a patch. Copy `base` from the last output, so a patch for an older model cannot be applied by mistake.
   ```json
   {"base": "<sha256>", "why": "USB needs 90 ohm", "ops": [
     {"op": "set_net_class", "name": "USB", "fields": {"track_width": 0.2, "diff_pair_gap": 0.15, "impedance_ohm": 90, "reference_layer": "In1.Cu"}},
     {"op": "assign_net_class", "class": "USB", "nets": ["USB_D+", "USB_D-"]}]}
   ```
4. Apply it. A patch that adds a fault is rejected whole and nothing is written.
   ```
   python "$HOME/.claude/pcb-tools/pcb.py" ir apply board.ir.json patch.json -o new.ir.json
   ```
5. Show the printed differences to the person. They make the change in KiCad; then read the board again and confirm that the model matches.

## Operations

| op | fields |
|---|---|
| `set_net_class` | `name`, `fields`: track_width, clearance, via_diameter, via_drill, diff_pair_width, diff_pair_gap (mm), impedance_ohm, reference_layer |
| `assign_net_class` | `class`, `nets` |
| `set_stackup_layer` | `layer`, `fields`: thickness (mm), epsilon_r, loss_tangent, material |
| `set_reference_plane` | `layer`, `net` (must be poured there) |
| `add_keepout` | `name`, `layers`, `polygon`, `forbid` |
| `connect_pin` | `pin` such as `U1.4`, `net` |
| `disconnect_pin` | `pin`, `no_connect` true or false |
| `set_footprint` | `ref`, `footprint`, `pads` (every pad number) |

Take stackup values from the board maker's table. If a value is unknown, ask or leave the check failing; an invented permittivity makes every later impedance result wrong.

## Limits

The patch changes the model, not the KiCad file. It does not move parts or route tracks. Net classes assigned by name pattern in KiCad are not read, only direct assignments.

## Reading the result

Exit code 0 is a pass, 1 a failure, 2 undecided, 3 unusable input. Report 2, 3 and every NOT CHECKED line as open items, because the person will otherwise take silence for a pass.
