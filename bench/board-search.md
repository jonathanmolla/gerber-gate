# Base boards, batch one (2026-12-22)

4 boards qualify, all type a (2 A or more). No type b. Entries: below, not yet in `boards.toml`.
All four were read by `read_board` and passed through `kicad-cli pcb drc --severity-all` (exit 0).

`volts_min` in the entries was the searcher's own choice, not published. It must not be used; see the plan, "Changes after the first board search".
`hidden` is for this batch alone.

## 1. servo-hub: 8-channel servo power hub, TPS54821 buck 12 V to 5 V
- https://github.com/nomatin/Servo-Hub/tree/fe683d8ee9c738a352dba1a93eb883aeebd383ec
- Licence: MIT, `LICENSE`.
- 8 A, README line 9: "Maximum total servo current — 8 A (design limit)." https://github.com/nomatin/Servo-Hub/blob/fe683d8ee9c738a352dba1a93eb883aeebd383ec/README.md
- Copper: stackup in file, 0.035 mm.
- Rail +5V, L1.2 to J5.2. Only path: about 23.8 mm of 2.0 mm track on B.Cu, from the pour edge (x = 108.1) to the first J5 pad. Hand-computed from coordinates using the fill's bounding box, so check it. Just under the ~24 mm target.
- DRC: 0 errors, 20 warnings, 0 unconnected.
- Doubts: all eight J5.2 pads share one name, so the load is one lumped pad name while current really splits along the connector. README says to reconcile the IC1 footprint link and J2 mounting pads before fabrication, so it may not have been built.

## 2. edgy-b153: TPS54560 buck, 48 V to 5 V 5 A
- https://github.com/skunkforce/b153_DCDC_4.5V-60V_to_5V_5A_step-down_TPS54560/tree/ff5f23fe8e9c3f1663be80defd6c83593f682145
- Licence: MIT, `LICENSE`.
- 5 A, README line 2: "PoE-rectified (48V) to 5V 5A step down".
- Copper: stackup, 0.035 mm.
- Rail /step-down/5V (no pours on it), L1.2 to J1.10. Only path: 11.0 mm of 1.0 mm track. Too short for a harmful track fault.
- DRC: 11 errors, 25 warnings, 0 unconnected.
- Doubts: all 5 A leaves through one connector pin (J1.10). The capacitors hang on a separate 15.9 mm branch. TESTS.md is an empty template.

## 3. buck-pi5: analog 5 A buck for Raspberry Pi 5
- https://github.com/yassinechouk/buck-pi5/tree/8a51b8d31808726e6eee25258e0c8da2cfb3d496
- Licence: MIT, `LICENSE`.
- 5 A, README line 20: "Output current | 5 A continuous". 5.17 V, line 19.
- Copper: no stackup. docs/08_pcb_design.md line 206: "1.6 mm FR-4, outer copper 1 oz" (0.035 mm).
- Rail /VOUT, L101.2 to J701 A4/A9/B4/B9. Pours, no track run.
- DRC: 0 errors, 3 warnings, 0 unconnected.
- Doubts: results in the README are simulations; I found no sign it was built. VOUT also uses an inner plane, so `outer = true` is only a hint.

## 4. lqrx-buck: 2-phase interleaved buck, 24 V to 12 V (hidden in this batch)
- https://github.com/Natchpai/LQRx-InterleavedBuck/tree/56691cb97af76e9898dbdcd7eec4efdc7e95aa67
- Licence: CERN-OHL-S-2.0, `LICENSE`.
- 20 A, README line 23: "20 A total, 10 A per phase". 12 V, line 22.
- Copper: stackup, 0.035 mm outer, 0.0152 mm inner.
- Rail PWR_OUT, U102.2 and U104.2 (current-sensor outputs) to CN203.3/4 and CN204.3/4. Pours, no track run.
- DRC: 0 errors, 200 warnings (a round number, may be a report cap), 0 unconnected.
- Doubt: two sources share the 20 A; check the scorer handles that.

## Not yet qualified, worth a second look
- DIYSynthMNL/EuroBusboard (GPL-3.0, 6c23dd33628ec29702e7a661564383f10913eda8): ±12 V on 1.6 mm tracks, 158 to 263 mm, 35 um stackup. Ideal geometry, but the only current I found is a README remark, "peak transient current of 1 A across each rail". Schematic text not checked.
- axpaul/KinetiCoreDC (CERN-OHL-S): designer states 250 mA on the 3V3 MCP1703A (type b shape) and 2.6 A motor limit, but the committed board has no zone fills, and I did not open the MCP1703A datasheet for a smallest-copper theta-JA.

## Rejected
- LibreSolar mppt-2420-lc, mppt-2420-hpx, mppt-2420-hc, mppt-1210-hus, pwm-2420-lus: KiCad 5 format.
- LibreSolar bms-c1: current depends on parts fitted (README); manual not opened.
- Tinkerforge dc-v2, performance-dc, stepper, performance-stepper, silent-stepper-v2: KiCad 5 format.
- OLIMEX/DCDC-50-5-12: KiCad 5 format.
- SparkFun buck AP63357, AP3429A, MOSFET switch and buck, IoT BLDC driver: Eagle, no KiCad.
- SparkFun TC78H670FTG breakout: no track run over 20 mm on any supply.
- w4b-zero/ESP32_mini_8Port_WLED: long 2 mm 5 V tracks, but no current stated in README or schematic text.
- iloevera/hku-martians-prototype: currents stated, but no stackup and no copper statement found.
- shieldled/reference-board: board draws about 0.5 A; LDO load is a level shifter only.
- diminDDL/PiUPS: supply tracks mostly 0.25 mm; no current statement found in README.
- mikesmitty/power-manifold: no rail current found in the root README; per-module docs not checked.
- CrissCCL/UAV_PowerStage: no .kicad_pcb listed.
- Not examined beyond a listing or one search: Dominik-Workshop/dw3005t.

## Checked again on 2026-12-22

Currents, licences and stated copper were read again at each fixed commit and match. Straight-line distance from source to load: servo-hub 26.0 mm, edgy-b153 10.9 mm, buck-pi5 42.9 mm, lqrx-buck 10.4 mm.

## Entries

```toml
[[board]]
id = "servo-hub"
family = "servo-hub"
licence = "MIT"
commit = "fe683d8ee9c738a352dba1a93eb883aeebd383ec"
pcb = "board/servo_manager.kicad_pcb"
hidden = false
[[board.files]]
path = "board/servo_manager.kicad_pcb"
url = "https://raw.githubusercontent.com/nomatin/Servo-Hub/fe683d8ee9c738a352dba1a93eb883aeebd383ec/board/servo_manager.kicad_pcb"
sha256 = "0a2c56edad6f49a08e79fbd0508dcab58972964dc5fa68771297f0579cf97391"
[[board.files]]
path = "board/servo_manager.kicad_pro"
url = "https://raw.githubusercontent.com/nomatin/Servo-Hub/fe683d8ee9c738a352dba1a93eb883aeebd383ec/board/servo_manager.kicad_pro"
sha256 = "69d711cfc1be467cb71e8a89a989dfdae52e8c68072f778a5e588ee2b41e0694"
[[board.files]]
path = "board/servo_manager.kicad_sch"
url = "https://raw.githubusercontent.com/nomatin/Servo-Hub/fe683d8ee9c738a352dba1a93eb883aeebd383ec/board/servo_manager.kicad_sch"
sha256 = "c04abea3984b1a62d7c3afaf20b08782d1bb2cd758e71faf17246db4ed2ff955"
[[board.rails]]
net = "+5V"
source = ["L1.2"]
load = ["J5.2"]
amps = 8.0
outer = true
volts = 5.0
basis = "https://github.com/nomatin/Servo-Hub/blob/fe683d8ee9c738a352dba1a93eb883aeebd383ec/README.md line 9"
[[board]]
id = "edgy-b153"
family = "edgy-b153"
licence = "MIT"
commit = "ff5f23fe8e9c3f1663be80defd6c83593f682145"
pcb = "board/board.kicad_pcb"
hidden = false
[[board.files]]
path = "board/board.kicad_pcb"
url = "https://raw.githubusercontent.com/skunkforce/b153_DCDC_4.5V-60V_to_5V_5A_step-down_TPS54560/ff5f23fe8e9c3f1663be80defd6c83593f682145/board/board.kicad_pcb"
sha256 = "fc2cb76512de7f3ff9d8064b55c64fd9d7ebcdc1b9cc285400871ec2a7dd746d"
[[board.files]]
path = "board/board.kicad_pro"
url = "https://raw.githubusercontent.com/skunkforce/b153_DCDC_4.5V-60V_to_5V_5A_step-down_TPS54560/ff5f23fe8e9c3f1663be80defd6c83593f682145/board/board.kicad_pro"
sha256 = "2a237e5263d0c1b06cea99cbb07505d9bee18ea60cb3a44a7303d8ebe3cb480d"
[[board.files]]
path = "board/board.kicad_sch"
url = "https://raw.githubusercontent.com/skunkforce/b153_DCDC_4.5V-60V_to_5V_5A_step-down_TPS54560/ff5f23fe8e9c3f1663be80defd6c83593f682145/board/board.kicad_sch"
sha256 = "b0788b972cf42bf75ec4f017b46205e9d525909d3c7f8aa5405cea1882459305"
[[board.files]]
path = "board/step-down.kicad_sch"
url = "https://raw.githubusercontent.com/skunkforce/b153_DCDC_4.5V-60V_to_5V_5A_step-down_TPS54560/ff5f23fe8e9c3f1663be80defd6c83593f682145/board/step-down.kicad_sch"
sha256 = "83a5761c63b1f1093ef8ca0cf41e0be913441b078d6d4adc75db2350f9ac8eba"
[[board.rails]]
net = "/step-down/5V"
source = ["L1.2"]
load = ["J1.10"]
amps = 5.0
outer = true
volts = 5.0
basis = "https://github.com/skunkforce/b153_DCDC_4.5V-60V_to_5V_5A_step-down_TPS54560/blob/ff5f23fe8e9c3f1663be80defd6c83593f682145/README.md line 2"
[[board]]
id = "buck-pi5"
family = "buck-pi5"
licence = "MIT"
commit = "8a51b8d31808726e6eee25258e0c8da2cfb3d496"
pcb = "hardware/kicad/analog-buck-pi5.kicad_pcb"
hidden = false
copper_mm = 0.035
copper_basis = "https://github.com/yassinechouk/buck-pi5/blob/8a51b8d31808726e6eee25258e0c8da2cfb3d496/docs/08_pcb_design.md line 206"
[[board.files]]
path = "hardware/kicad/analog-buck-pi5.kicad_pcb"
url = "https://raw.githubusercontent.com/yassinechouk/buck-pi5/8a51b8d31808726e6eee25258e0c8da2cfb3d496/hardware/kicad/analog-buck-pi5.kicad_pcb"
sha256 = "49ce9e765f746cb132f71cacf840a915ad8261f4b315d1466c4ae006dd3c33cb"
[[board.files]]
path = "hardware/kicad/analog-buck-pi5.kicad_pro"
url = "https://raw.githubusercontent.com/yassinechouk/buck-pi5/8a51b8d31808726e6eee25258e0c8da2cfb3d496/hardware/kicad/analog-buck-pi5.kicad_pro"
sha256 = "37b787d56b596efdccb026844123200763f0ee1f3bf3a135cd213162202edec9"
[[board.files]]
path = "hardware/kicad/analog-buck-pi5.kicad_sch"
url = "https://raw.githubusercontent.com/yassinechouk/buck-pi5/8a51b8d31808726e6eee25258e0c8da2cfb3d496/hardware/kicad/analog-buck-pi5.kicad_sch"
sha256 = "a9f9e650d14fdb97ef4841a6f663c40104702589b55e33aec90702e8a0426649"
[[board.files]]
path = "hardware/kicad/bias_supply.kicad_sch"
url = "https://raw.githubusercontent.com/yassinechouk/buck-pi5/8a51b8d31808726e6eee25258e0c8da2cfb3d496/hardware/kicad/bias_supply.kicad_sch"
sha256 = "63186cb673af6ae2d70f0eb1cf04adb655aab15bacea202701287aeb6242b00b"
[[board.files]]
path = "hardware/kicad/control.kicad_sch"
url = "https://raw.githubusercontent.com/yassinechouk/buck-pi5/8a51b8d31808726e6eee25258e0c8da2cfb3d496/hardware/kicad/control.kicad_sch"
sha256 = "f12ab17a80f7a9acd838426fd5cc0d873dee0d4e52735ba1f6428f2d9f12e77e"
[[board.files]]
path = "hardware/kicad/gate_drive.kicad_sch"
url = "https://raw.githubusercontent.com/yassinechouk/buck-pi5/8a51b8d31808726e6eee25258e0c8da2cfb3d496/hardware/kicad/gate_drive.kicad_sch"
sha256 = "2e9d4c3eceb31fd7fc2f85af7e6c7082d4d4ed1b365f341e6a19aded902ba6d7"
[[board.files]]
path = "hardware/kicad/input_protection.kicad_sch"
url = "https://raw.githubusercontent.com/yassinechouk/buck-pi5/8a51b8d31808726e6eee25258e0c8da2cfb3d496/hardware/kicad/input_protection.kicad_sch"
sha256 = "d4d5ce4448f5733fa47269c5dad6c5766fcf6afe7fd691b1c3ecad8e385e4c47"
[[board.files]]
path = "hardware/kicad/output.kicad_sch"
url = "https://raw.githubusercontent.com/yassinechouk/buck-pi5/8a51b8d31808726e6eee25258e0c8da2cfb3d496/hardware/kicad/output.kicad_sch"
sha256 = "9c0c91fbb64ac9933a9938acf19eee8814517e5ee0d0f1d1cf434c3a328760ee"
[[board.files]]
path = "hardware/kicad/power_stage.kicad_sch"
url = "https://raw.githubusercontent.com/yassinechouk/buck-pi5/8a51b8d31808726e6eee25258e0c8da2cfb3d496/hardware/kicad/power_stage.kicad_sch"
sha256 = "e7e1cdfc90828cf9a99ca681190968666e5a3774d671399235f66063f42a7e17"
[[board.files]]
path = "hardware/kicad/protection.kicad_sch"
url = "https://raw.githubusercontent.com/yassinechouk/buck-pi5/8a51b8d31808726e6eee25258e0c8da2cfb3d496/hardware/kicad/protection.kicad_sch"
sha256 = "d78a2c5fbf91e01bcafa0d243d0c143b26876ee45ad9c2cbb6a0a56cd4371110"
[[board.rails]]
net = "/VOUT"
source = ["L101.2"]
load = ["J701.A4", "J701.A9", "J701.B4", "J701.B9"]
amps = 5.0
outer = true
volts = 5.17
basis = "https://github.com/yassinechouk/buck-pi5/blob/8a51b8d31808726e6eee25258e0c8da2cfb3d496/README.md line 20"
[[board]]
id = "lqrx-buck"
family = "lqrx-buck"
licence = "CERN-OHL-S-2.0"
commit = "56691cb97af76e9898dbdcd7eec4efdc7e95aa67"
pcb = "2Phase_SynchBuck.kicad_pcb"
hidden = true
[[board.files]]
path = "2Phase_SynchBuck.kicad_dru"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/2Phase_SynchBuck.kicad_dru"
sha256 = "a44b40aeddd60c84bc4ae5e56349af4d9bf0ebef78947ec953087c0ac3b2baad"
[[board.files]]
path = "2Phase_SynchBuck.kicad_pcb"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/2Phase_SynchBuck.kicad_pcb"
sha256 = "e2fe33d40bd7df815bab6303f36a34e5983414ebeccc1d0fb198986d4fe582c4"
[[board.files]]
path = "2Phase_SynchBuck.kicad_pro"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/2Phase_SynchBuck.kicad_pro"
sha256 = "1ae9a0061a1218b738fa54b012be399a8c3404193d8aeee49fa09709ce4dd793"
[[board.files]]
path = "2Phase_SynchBuck.kicad_sch"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/2Phase_SynchBuck.kicad_sch"
sha256 = "d2d7fe992e69848cf99ee9fb836fa7217a56600a9879e9c8a228261870d9e313"
[[board.files]]
path = "Block_diagram.kicad_sch"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/Block_diagram.kicad_sch"
sha256 = "120780f80e6998784bd5bc0fdad0f463373e37aa0c093e61d5f48185391b4b9b"
[[board.files]]
path = "Interface_interconnects.kicad_sch"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/Interface_interconnects.kicad_sch"
sha256 = "fbdabd7e80ff4513545f3f01d20d593d48a5e55190271f0c58ff71e645c938fd"
[[board.files]]
path = "MCU_IOs.kicad_sch"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/MCU_IOs.kicad_sch"
sha256 = "75c730016e8646f5b8cc927f64d3f3e126c0389bdbd211174b082defb6a681bf"
[[board.files]]
path = "MCU_power.kicad_sch"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/MCU_power.kicad_sch"
sha256 = "7932d123cc25da85f5b935cd1505ddb5605b873a71b30d4ed38745618650dc08"
[[board.files]]
path = "RevHistory.kicad_sch"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/RevHistory.kicad_sch"
sha256 = "216ba550d4f7331e4deb6699555b9e31aeff7f606c236d14ff09475c15dfc7cd"
[[board.files]]
path = "Top_hierarchical.kicad_sch"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/Top_hierarchical.kicad_sch"
sha256 = "2b55e0c10efbfe9fc4658c5f921b445ac7c3c0ced02d6fe42173efbcbd8ca4b8"
[[board.files]]
path = "analog_frontEnd.kicad_sch"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/analog_frontEnd.kicad_sch"
sha256 = "576a0cd1f73b71cdff3b629867c59efd4a68ab0476b3f2f3787d6cf85de27f3b"
[[board.files]]
path = "powerSupplies.kicad_sch"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/powerSupplies.kicad_sch"
sha256 = "d0224ef413e40c3113667007c811a643189736601688168063a43237270e4f84"
[[board.files]]
path = "power_connectors.kicad_sch"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/power_connectors.kicad_sch"
sha256 = "72d8398bb64f4b3070e5ed431a553568cea30ff5be7363951537dab45c71ba4c"
[[board.files]]
path = "power_state.kicad_sch"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/power_state.kicad_sch"
sha256 = "bc9ccdf08030a62243c517560e1654f689e81cdd03b15455562c3b5523183662"
[[board.files]]
path = "pwr_sequencing.kicad_sch"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/pwr_sequencing.kicad_sch"
sha256 = "37b1f2f6871f0c07ad51226c753b5d7e6e0cc24e6ac6bed6ea72aa1d62e59f34"
[[board.files]]
path = "user_LED.kicad_sch"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/user_LED.kicad_sch"
sha256 = "8e9eeae4e1c494392f4ca754a130340c6dd00f2e318c881328913bafca41386a"
[[board.files]]
path = "user_interface.kicad_sch"
url = "https://raw.githubusercontent.com/Natchpai/LQRx-InterleavedBuck/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/user_interface.kicad_sch"
sha256 = "927fba7aa4547a097dfb280e4bd640e6232697611beb32e5e63b3d4b500d815f"
[[board.rails]]
net = "/Top/Power Connectors/PWR_OUT"
source = ["U102.2", "U104.2"]
load = ["CN203.3", "CN203.4", "CN204.3", "CN204.4"]
amps = 20.0
outer = true
volts = 12.0
basis = "https://github.com/Natchpai/LQRx-InterleavedBuck/blob/56691cb97af76e9898dbdcd7eec4efdc7e95aa67/README.md line 23"
```
