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

## Suggested by the owner on 2026-12-23

Leads only; each one still has to meet every requirement.

- **Power and heat (this stage):** EEZ BB3, 12V Automatic UPS, Driverino Shield, HealthyPi Move, BioAmp v1.5.
- **Fast signals (next stage):** Antmicro Jetson Nano and Jetson Orin baseboards, ULX3S, OrangeCrab, ButterStick, LUNA, GreatFET One, USB armory Mk II.
- **Radio (later):** HackRF One, LimeSDR, Ubertooth One, Hermes-Lite 2, mlab ISM01.
- **Reusable circuit blocks (later):** https://github.com/diodeinc/kicad

---

# Base boards, batch two (2026-12-23)

**5 boards qualify, all type a (2 A or more). No type b.** The need for 3 regulator boards is NOT met (0 of 3).
Entries: `boards-batch-2.toml`. It loads with `boards.load`; all 5 fetch, every rail pad is on its net, `read_board` reads each,
and `kicad-cli pcb drc --severity-all` ran (exit 0). Batch 1 + batch 2 = 9 boards, 9 type a, 0 type b.

Not one of these rails has a published `volts_min`, so none is given. `volts` for some is a choice within a published range (noted).
"Only path" lengths: my own script (remove one track segment, test whether source still reaches load). Re-check with the app.
`hidden` is for this batch alone.

## 1. eez-dcp405plus: 0-40 V, 5 A bench supply module
- https://github.com/eez-open/dib-dcp405plus/tree/c34088faa6cc9e86346644522f636c774a0ad2b4
- Licence: TAPR OHL 1.0, `LICENSE.TXT`.
- 5 A: README.md line 25, "Current regulation (CC) with 2-range (50 mA, 5 A)".
- volts 31.0 = 155 W (README line 23) / 5 A. Copper: stackup, 0.035 mm on all four layers.
- Rail PREG_OUT+, Q6.MB to Q12.2 (drain of the series pass MOSFET). Only path: 31.8 mm of 3.81 mm track on B.Cu.
- DRC: 7 errors, 231 warnings, 0 unconnected. Built: OSHWA certification HR000120 shown in README; README also says "WORK IN PROGRESS".
- Doubts: one DC_OUT zone has no fill (not on this rail; other DC_OUT zones are filled). That the whole 5 A flows Q6 to Q12 is my reading of
  the netlist, not a designer statement. The output side (POST_OUT+) was not used: my connectivity script could not trace it.

## 2. luxdmx-carrier: 5-port pixel LED controller carrier (hidden in this batch)
- https://github.com/tombueng/LuxDMX/tree/028282f25d863d6f256f862b366ffc2863447d3b
- Licence: Apache-2.0, `LICENSE`.
- 9.8 A: hardware-carrier/README.md line 23, "fused on the board, 9.8 A max". Line 160: "Any single output | 7.2 A | 9.8 A" (10 K / 20 K rise).
- Copper: no stackup. Line 18, "2 layers, 1 oz copper" (0.035 mm). volts 12 (line 23: "12 or 24 V").
- Rail V_PIX, F1.2 to Pixel5 terminal pin 1. No pours. Only path: 79.5 mm on B.Cu (70.8 mm at 4.6 mm, 8.7 mm at 4.8 mm).
- DRC: 0 errors, 101 warnings, 0 unconnected. Built: README line 7, "built and runs on the bench".
- Doubts: 9.8 A is the designer's 20 K-rise ampacity; in normal use it is about 2 A per port (line 165), so it is the board's rating, not a measured load.
  Choose 7.2 A to be stricter. F1 (blade fuse) is an alternative to the default polyfuse on the same nets. No schematic file in the folder.

## 3. owl-driver: Raspberry Pi 4-channel 12/24 V output driver
- https://github.com/geezacoleman/owl-driver-board/tree/2482433f0d014b8ebfd5afb48ae3b205414be58a
- Licence: MIT, `LICENSE`.
- OUT1 2 A: README.md line 16, "drive either 4x or 16x 2A outputs" (line 39: "each max. 2A"). +5V 3 A: line 44, "5.1V @ 3A continuous".
- Copper: stackup, 0.035 mm. volts 12 (12 or 24 V) and 5.1.
- OUT1, F2.2 to J4.1: only path 9.7 mm of 2.0 mm track on B.Cu (short). +5V, L1.2 to J9.1: pours, no only-path track.
- DRC: 10 errors, 47 warnings, 0 unconnected. Built: not established; README calls the 16-output variant an "Initial prototype".
- Doubts: "max. 2A" reads as a per-output limit; the +5V rail is the firmer of the two.

## 4. robot-motor-drv8874: dual DC motor driver
- https://github.com/shurik179/personal-robotics-motor-controller/tree/00e9bdef15e52560a34ad36d5936d131f9e80981
- Licence: Apache-2.0, `LICENSE`.
- 4.5 A: README.md line 13, "Current limit per channel: 4.5A continuous (with heatsinks)".
- Copper: stackup, 0.07 mm outer, 0.017 mm inner. volts 24 (line 11: "5-24v").
- Rail /M1A, U1.8 to J1.1. Pours carry it; no only-path track.
- DRC: 23 errors, 88 warnings, 0 unconnected. Built: not established.
- Doubts: the current needs heatsinks on the drivers and is also a current limit. No track fault possible on this rail.

## 5. pigarage: Raspberry Pi car HAT with a 5 A buck
- https://github.com/bryce-builds/PiGarage/tree/1ed5bd647d34bd6684ec37eff76df1c6d76e72b1
- Licence: CERN-OHL-S-2.0 for Hardware/, `LICENSE`.
- 5 A: README.md line 26, "Output Current | 5A continuous". 5.0 V, line 25.
- Copper: stackup, 0.035 mm.
- Rail +5V, L1.2 to J4.2. No pours. Only path: 55.6 mm on F.Cu (49.2 mm at 1.816 mm, 6.3 mm at 1.5 mm).
- DRC: 14 errors, 21 warnings, **3 unconnected**: J4 pad 4 (+5V, the Pi's second 5 V pin), J4 pad 17 (+3.3V), R5 pad 2 (+VBAT).
- Doubts: the board as committed is unfinished or defective (the unconnected pads), so only J4.2 is the load. Probably never built. Drop it if a clean board is wanted.

## Regulator search (the unmet requirement)

Usable theta-JA values found, ready for a board that has the part and a documented current:
- TI LM1117, SNOS412Q Table 9-2, p. 18, 0.0123 in² top copper: SOT-223 136 °C/W, TO-252 103 °C/W. https://www.ti.com/lit/ds/symlink/lm1117.pdf
- onsemi NCP1117, maximum ratings, "Minimum Size Pad": SOT-223 160, DPAK 67 °C/W. https://www.onsemi.com/pdf/datasheet/ncp1117-d.pdf

Rejected regulator candidates:
- ihsan-sa/hwde-boards PCB-0012 bb-ldo: 500 mA continuous stated, but the part is AMS1117 and I did not count its table (my recollection is that every row has large backside copper; NOT checked in the PDF). Worth a second look.
- blueacro/reefvolt-sensorbuddy: LM1117IMP-3.3, "(5V−3.3V) × 0.5A = 0.85W" in DESIGN.md, CERN-OHL-P, but the board has no tracks or fills.
- dvvansia/CubeSat-PDU-KiCad: LM2937 and LM1117 with a current budget, but no PCB layout.
- aronreid/ups-to-esp32: AP2114H, about 0.2 W; no smallest-copper theta-JA checked.
- 4Ballsz/lm1117-3v3-regulator: stated 500 mA and heat, but Altium, not KiCad.
- 3komma3volt/wled-controller: AP1117-33, no LDO current stated; no stackup or copper statement.
- Headspace PWM Control Circuit (MC7815 DPAK): no current for the regulator; no copper statement.
- kartben/hw-testing-rack bay-node (AP2114H) and power-hub (AP2112K): no LDO current stated.
- pyshrekek/ufluidics (AP7361C, 215 mA): no licence.
- toshok/tansi: no licence.

## Other rejected candidates
- jonathanrandall/four_motor_controller: "should provide ~12A" is an estimate and no motor voltage is stated (`volts` is required).
- NabilHassan11/BLDC_DRIVE_V1.0: "10–25A (design target)", a range; README recommends 2 oz, stackup says 1 oz.
- kartben power-hub VRACK (≤ 5 A): split across four 1.6 A eFuses, no single load.
- KitiliKisinguh PWM board (5 A): no stackup or copper statement.
- eez-open/psu-hw: KiCad 5 format. eez-open AUX-PS and BP3C: no stackup and no copper statement (AUX-PS +5V 10 W is worth a second look).
- Caped-Crussader/VENDETTAFC, baoqi-zhong/RoboMotor, other search hits not opened further: not examined.

## The owner's leads
- EEZ BB3: DCP405+ qualifies (above). DCP405, DCM220, DCM224, MCU, MUX14D are Eagle. AUX-PS, BP3C: no copper statement. MIO168plus: no stated supply current.
- 12V Automatic UPS: no repository found by that name.
- Driverino Shield (weirdgyn): GPL-3.0 on GitHub, README says CERN-OHL-P; no stated current, no stackup or copper statement.
- HealthyPi Move: wearable, MIT; rejected on README scope (no 2 A supply); regulators' currents not examined.
- BioAmp v1.5: KiCad 5 format.
- Antmicro Jetson Nano baseboard: only "use a 12V 2A DC supply", a supply advice, not a rail current. Orin baseboard: no current in README.
- ULX3S: README says "(1.5/2A)" switching regulators, the parts' rating. OrangeCrab r0.2.1: KiCad 5 format. ButterStick: no current in README.
- LUNA (cynthion-hardware): no current in README. GreatFET One and its neighbour boards: not examined beyond a file listing.
- USB armory Mk II: no current in README, no licence reported by GitHub.
- Hermes-Lite 2: no main-board .kicad_pcb in my listing; no licence reported by GitHub.
- diodeinc/kicad: .zen modules, no boards.

## 6. sbuck-5v3a: 12 V to 5 V converter (tenth board)
- https://github.com/ihsan-sa/hwde-boards/tree/9582524ea2f8d6e5bf05ee9e3a49f3cdc4f5f4d3/PCB-0008-B_sbuck-5v3a
- Licence: MIT. 3 A: brief/brief.md line 8, "3A continuous". Copper: stackup, 0.035 mm outer, 0.0152 mm inner.
- Rail +5V, L1.2 to J2.1: an F.Cu pour plus 52.7 mm of 2.055 mm track. The only-path length is not measured yet.
- DRC: 0 violations, 0 unconnected. Whether it was built is not established. Its entry still has to be written.
- SHA-256: .kicad_pcb `1a927edee0361cd1c7cda4a094aadfc01dcd4b4e6547708bed34f7feb65177ea`, .kicad_pro `074f41cf7770baf7fedea1a20445df71190bce4e3d3ab922a4ec9d98c5f35fa4`, .kicad_sch `c930c04ce2c496b656cc30fc69d65e50d0c00bdaf87515d4232c2b916494d0f2`, .kicad_dru `94389822352076845504214314454e02fd53452845b448fd7c5db80e168d3dc6`.

## Checked again on 2026-12-23

- Currents, licences and copper statements of boards 1 to 5 above were read again at each fixed commit. They match, and every supply pad is on its net. The stackups were not read again.
- PCB-0012 bb-ldo (AMS1117, 500 mA, 1 W): the author's notes list the maker's copper table, and its smallest row has 1000 mm2 of top copper or a full back plane. The datasheet itself was not opened. Rejected for the smallest-copper rule.
- luxdmx-carrier: 9.8 A is the designer's stated maximum, set by a 20 K rise in the copper. Use is about 2 A per port.
- pigarage: has 3 unconnected pads, including a +5 V pin.

**Result: 10 boards with 2 A or more, 0 of the 3 regulator boards. The list is not sealed.**

## Entries, batch two

```toml
# Batch 2 (2026-12-23). `hidden` is for this batch alone; recompute when merged.

[[board]]
id = "eez-dcp405plus"
family = "eez-dcp405plus"
licence = "TAPR-OHL-1.0"
commit = "c34088faa6cc9e86346644522f636c774a0ad2b4"
pcb = "KiCad/EEZ DIB DCP405plus.kicad_pcb"
hidden = false
[[board.files]]
path = "KiCad/EEZ DIB DCP405plus.kicad_pcb"
url = "https://raw.githubusercontent.com/eez-open/dib-dcp405plus/c34088faa6cc9e86346644522f636c774a0ad2b4/KiCad/EEZ%20DIB%20DCP405plus.kicad_pcb"
sha256 = "778d4507a1cf85dd2293dad0c6f2f8d39f870475c46152c92cadd244b7b7c814"
[[board.files]]
path = "KiCad/EEZ DIB DCP405plus.kicad_pro"
url = "https://raw.githubusercontent.com/eez-open/dib-dcp405plus/c34088faa6cc9e86346644522f636c774a0ad2b4/KiCad/EEZ%20DIB%20DCP405plus.kicad_pro"
sha256 = "7c9854834e82caf8ac3597b6d77b955d2e209c71aff7de6eb370216b857aeb0d"
[[board.files]]
path = "KiCad/EEZ DIB DCP405plus.kicad_sch"
url = "https://raw.githubusercontent.com/eez-open/dib-dcp405plus/c34088faa6cc9e86346644522f636c774a0ad2b4/KiCad/EEZ%20DIB%20DCP405plus.kicad_sch"
sha256 = "7eea8ef117a611cbcf5e289f0a9721139a6391342cd463dad8f9cc9b393f5b28"
[[board.files]]
path = "KiCad/Bias_power.kicad_sch"
url = "https://raw.githubusercontent.com/eez-open/dib-dcp405plus/c34088faa6cc9e86346644522f636c774a0ad2b4/KiCad/Bias_power.kicad_sch"
sha256 = "8b619dc26f4d597674c29118cba6840432407d4dabcc2a7917ff62f6029196b5"
[[board.files]]
path = "KiCad/CC_CV_OVP.kicad_sch"
url = "https://raw.githubusercontent.com/eez-open/dib-dcp405plus/c34088faa6cc9e86346644522f636c774a0ad2b4/KiCad/CC_CV_OVP.kicad_sch"
sha256 = "098f4758bf5926af7c53c8f2e1067f5d3a3501c3dba01a30619c0eeef3188c86"
[[board.files]]
path = "KiCad/DAC_Vref_IOEXP_Temp.kicad_sch"
url = "https://raw.githubusercontent.com/eez-open/dib-dcp405plus/c34088faa6cc9e86346644522f636c774a0ad2b4/KiCad/DAC_Vref_IOEXP_Temp.kicad_sch"
sha256 = "af14d70d9cad005cf620460c20019b70909c4bb7662a22819e2cc243aad9f9c0"
[[board.files]]
path = "KiCad/DIB_EEPROM_ADC_MCU.kicad_sch"
url = "https://raw.githubusercontent.com/eez-open/dib-dcp405plus/c34088faa6cc9e86346644522f636c774a0ad2b4/KiCad/DIB_EEPROM_ADC_MCU.kicad_sch"
sha256 = "69074b647c4f3cbd6d70ea519ddb02fefe473b4d54ba09ac2e4cbeef958befe1"
[[board.files]]
path = "KiCad/Post-regulator.kicad_sch"
url = "https://raw.githubusercontent.com/eez-open/dib-dcp405plus/c34088faa6cc9e86346644522f636c774a0ad2b4/KiCad/Post-regulator.kicad_sch"
sha256 = "74088f92d09136d78b86f799caeaae5eb93a370ff67fd902cafe043eec227172"
[[board.files]]
path = "KiCad/Power_pre-regulator.kicad_sch"
url = "https://raw.githubusercontent.com/eez-open/dib-dcp405plus/c34088faa6cc9e86346644522f636c774a0ad2b4/KiCad/Power_pre-regulator.kicad_sch"
sha256 = "7135672d0096a157240a23d74d68377063fb149b85ded387b2528461b97f39cc"
[[board.files]]
path = "KiCad/Rsense_protection_power_output.kicad_sch"
url = "https://raw.githubusercontent.com/eez-open/dib-dcp405plus/c34088faa6cc9e86346644522f636c774a0ad2b4/KiCad/Rsense_protection_power_output.kicad_sch"
sha256 = "92441ec0a584f1a7bb51884057006542aac86ce8033f12ffefad136d37b2ffc0"
[[board.rails]]
net = "PREG_OUT+"
source = ["Q6.MB"]
load = ["Q12.2"]
amps = 5.0
outer = true
volts = 31.0
basis = "https://github.com/eez-open/dib-dcp405plus/blob/c34088faa6cc9e86346644522f636c774a0ad2b4/README.md line 25"

[[board]]
id = "luxdmx-carrier"
family = "luxdmx-carrier"
licence = "Apache-2.0"
commit = "028282f25d863d6f256f862b366ffc2863447d3b"
pcb = "hardware-carrier/luxdmx-carrier.kicad_pcb"
hidden = true
copper_mm = 0.035
copper_basis = "https://github.com/tombueng/LuxDMX/blob/028282f25d863d6f256f862b366ffc2863447d3b/hardware-carrier/README.md line 18"
[[board.files]]
path = "hardware-carrier/luxdmx-carrier.kicad_pcb"
url = "https://raw.githubusercontent.com/tombueng/LuxDMX/028282f25d863d6f256f862b366ffc2863447d3b/hardware-carrier/luxdmx-carrier.kicad_pcb"
sha256 = "d6640a09732dd2fc5b1fb33c12258ca087a47464c54fd200289565001b5fb4ce"
[[board.files]]
path = "hardware-carrier/luxdmx-carrier.kicad_pro"
url = "https://raw.githubusercontent.com/tombueng/LuxDMX/028282f25d863d6f256f862b366ffc2863447d3b/hardware-carrier/luxdmx-carrier.kicad_pro"
sha256 = "a1f1235e9b2855edd1e6204c193729b6d251cfd34a2d8707a3cfee78cde5990a"
[[board.rails]]
net = "V_PIX"
source = ["F1.2"]
load = ["Pixel5:Vcc/Data/GND.1"]
amps = 9.8
outer = true
volts = 12.0
basis = "https://github.com/tombueng/LuxDMX/blob/028282f25d863d6f256f862b366ffc2863447d3b/hardware-carrier/README.md line 23"

[[board]]
id = "owl-driver"
family = "owl-driver"
licence = "MIT"
commit = "2482433f0d014b8ebfd5afb48ae3b205414be58a"
pcb = "pcb/owl-driver-board.kicad_pcb"
hidden = false
[[board.files]]
path = "pcb/owl-driver-board.kicad_pcb"
url = "https://raw.githubusercontent.com/geezacoleman/owl-driver-board/2482433f0d014b8ebfd5afb48ae3b205414be58a/pcb/owl-driver-board.kicad_pcb"
sha256 = "ebb1ea1e9659f66e51bf65c4f602397a5536d3565c14ea43f4c0115ec4496cd6"
[[board.files]]
path = "pcb/owl-driver-board.kicad_pro"
url = "https://raw.githubusercontent.com/geezacoleman/owl-driver-board/2482433f0d014b8ebfd5afb48ae3b205414be58a/pcb/owl-driver-board.kicad_pro"
sha256 = "b1e2ac3dbbf5385bcd60135d4d5b9d7c2b493bc70398882ce79a6b3ebf37d2bd"
[[board.files]]
path = "pcb/owl-driver-board.kicad_sch"
url = "https://raw.githubusercontent.com/geezacoleman/owl-driver-board/2482433f0d014b8ebfd5afb48ae3b205414be58a/pcb/owl-driver-board.kicad_sch"
sha256 = "caee7eb4a342755eeb707a74fc39d4215295b453ca6f65aa1919b1aa4acb65f6"
[[board.rails]]
net = "OUT1"
source = ["F2.2"]
load = ["J4.1"]
amps = 2.0
outer = true
volts = 12.0
basis = "https://github.com/geezacoleman/owl-driver-board/blob/2482433f0d014b8ebfd5afb48ae3b205414be58a/README.md line 16"
[[board.rails]]
net = "+5V"
source = ["L1.2"]
load = ["J9.1"]
amps = 3.0
outer = true
volts = 5.1
basis = "https://github.com/geezacoleman/owl-driver-board/blob/2482433f0d014b8ebfd5afb48ae3b205414be58a/README.md line 44"

[[board]]
id = "robot-motor-drv8874"
family = "robot-motor-drv8874"
licence = "Apache-2.0"
commit = "00e9bdef15e52560a34ad36d5936d131f9e80981"
pcb = "hardware/motor-driver/motor-driver.kicad_pcb"
hidden = false
[[board.files]]
path = "hardware/motor-driver/motor-driver.kicad_pcb"
url = "https://raw.githubusercontent.com/shurik179/personal-robotics-motor-controller/00e9bdef15e52560a34ad36d5936d131f9e80981/hardware/motor-driver/motor-driver.kicad_pcb"
sha256 = "64862b7990cfc813788fb58b5e2985addf16d6740cc874eca8144cfa147aa1c6"
[[board.files]]
path = "hardware/motor-driver/motor-driver.kicad_pro"
url = "https://raw.githubusercontent.com/shurik179/personal-robotics-motor-controller/00e9bdef15e52560a34ad36d5936d131f9e80981/hardware/motor-driver/motor-driver.kicad_pro"
sha256 = "8d4cc910cae7b2efa9e0d5345eae59d0eb45c3610f623e507a61a4afc5db282e"
[[board.files]]
path = "hardware/motor-driver/motor-driver.kicad_sch"
url = "https://raw.githubusercontent.com/shurik179/personal-robotics-motor-controller/00e9bdef15e52560a34ad36d5936d131f9e80981/hardware/motor-driver/motor-driver.kicad_sch"
sha256 = "13d8e253c08b5827c48c3bedac6cec619989776ea5b4e9028f8eb02ad60e3cdd"
[[board.rails]]
net = "/M1A"
source = ["U1.8"]
load = ["J1.1"]
amps = 4.5
outer = true
volts = 24.0
basis = "https://github.com/shurik179/personal-robotics-motor-controller/blob/00e9bdef15e52560a34ad36d5936d131f9e80981/README.md line 13"

[[board]]
id = "pigarage"
family = "pigarage"
licence = "CERN-OHL-S-2.0"
commit = "1ed5bd647d34bd6684ec37eff76df1c6d76e72b1"
pcb = "Hardware/PiGarage.kicad_pcb"
hidden = false
[[board.files]]
path = "Hardware/PiGarage.kicad_pcb"
url = "https://raw.githubusercontent.com/bryce-builds/PiGarage/1ed5bd647d34bd6684ec37eff76df1c6d76e72b1/Hardware/PiGarage.kicad_pcb"
sha256 = "f35edb2962987f929d901eef43a2fdb3427e954bb547ad2df3df968af09ef266"
[[board.files]]
path = "Hardware/PiGarage.kicad_pro"
url = "https://raw.githubusercontent.com/bryce-builds/PiGarage/1ed5bd647d34bd6684ec37eff76df1c6d76e72b1/Hardware/PiGarage.kicad_pro"
sha256 = "9764403de04f0f28028bf5c42bd7416238be580baf0c57382c9e770b95349cfb"
[[board.files]]
path = "Hardware/PiGarage.kicad_sch"
url = "https://raw.githubusercontent.com/bryce-builds/PiGarage/1ed5bd647d34bd6684ec37eff76df1c6d76e72b1/Hardware/PiGarage.kicad_sch"
sha256 = "6caafd0bc36f765890919aa8f3c789ea2488a959126871b5f4d7b3b8fabc1d4e"
[[board.rails]]
net = "+5V"
source = ["L1.2"]
load = ["J4.2"]
amps = 5.0
outer = true
volts = 5.0
basis = "https://github.com/bryce-builds/PiGarage/blob/1ed5bd647d34bd6684ec37eff76df1c6d76e72b1/README.md line 26"
```

---

# Base boards, batch three: what each relaxation would bring (2026-12-23)

Nothing here is approved. Tags: K = KiCad 5 (converted copy), C = 1 oz copper assumed, T = theta-JA borrowed from another maker.

## Totals

| Needs | Boards |
|---|---|
| none | 3: bb-buck, class-d-amp, bldc (all one author) |
| K alone | 0 |
| C alone | 3: hku, pwm-inductive, aux-ps |
| T alone | 2: bb-ldo, g0-sense (weak) |
| K and C | 7: mppt-2420-hc, pwm-2420-lus, olimex-dcdc50, tf-dc-v2, tf-perf-dc, tf-stepper, eez-psu-hw |

15 boards, 2 with a regulator (the target of 3 is not met).
**K is worth nothing without C**: none of the KiCad 5 files examined has a copper thickness, and no README or doc page I read states one.

## How it was checked
- K boards: copy upgraded with `kicad-cli pcb upgrade --force`; `read_board` reads it; segment, arc, pad, via and zone counts unchanged.
- All boards below pass `read_board`, have tracks and filled zones, and `kicad-cli pcb drc --severity-error` ran (exit 0).
  Downloads were board files only (no .kicad_pro), so error counts use default rules and mean little. Unconnected is 0 unless noted.
- Source and load pads come from the netlist by my reading. Path lengths are per-net totals, not only-path lengths.
- No SHA-256 hashes or toml entries yet.

## No relaxation needed

All three: https://github.com/ihsan-sa/hwde-boards at 9582524ea2f8d6e5bf05ee9e3a49f3cdc4f5f4d3, MIT (`LICENSE`), stackup in file, built: not established.
Same author as sbuck-5v3a, already found.

### bb-buck (`PCB-0010-A_bb-buck/kicad/`)
- +5V, L1.2 to J2.1. 2 A, 5 V. `brief/brief.md` line 4: "output 5 V at up to 2 A".
- 0.035 mm. F.Cu pour and 1.8 mm track (30.8 mm).
- Doubt: a second 12 V/24 V to 5 V buck beside sbuck-5v3a (different part and layout).

### class-d-amp (`PCB-0017-A_stereo-class-d-amp/kicad/`)
- +12V, J1.1 to U1.17, U1.18 (U1.31, U1.32 are on the same net). 4 A, 12 V.
  `reports/review-verify.md` line 35: "5 J1 GND return vias carrying 4 A".
- 0.07 mm. Tracks only, 0.88 mm, 93.7 mm in total.
- Doubts: 4 A is from a review note, not the brief; the same file says under 1 A rms through each link to a pin. It splits between two pin groups. Brief says "Do NOT order".

### bldc (`PCB-0018-A_bldc-motor-driver/kicad/`)
- /PHASE_A, Q401.1-3 and Q402.5 to TP401.1. 10 A RMS, VM 12-24 V.
  `brief/brief.md` line 20: "10 A RMS per phase continuous".
- 0.07 mm outer, 0.0152 mm inner. Pours.
- Doubts: the brief calls 10 A "the target"; the load pad is a test point (no motor connector on the net); no track fault possible on this rail.

## C alone

### hku (Mars rover power board)
- https://github.com/iloevera/hku-martians-prototype/tree/2f73f768bbc7ad605db96b335387cd120f004e78 ; `PCB v0.3.kicad_pcb`
- CERN-OHL-W-2.0, `LICENSE`.
- +5.1V, F2.2 to J2.2 and J2.4 (Raspberry Pi 5). 5 A, 5.1 V. README line 13: "5.1V @ 5A: On-board stabilized logic power".
- Copper: none stated. Pours. DRC 0 errors.
- Built: README has assembly warnings; no proof.
- Doubts: the buck is a plug-in module (U1). The 12 V 10.8 A rail feeds external modules and could be a second rail.

### pwm-inductive
- https://github.com/KitiliKisinguh/Headspace-Sampling-Device/tree/7145c0eba6863bfbc01d7f681b0494735134f950 ; `PWM Control Circuit/PWM Control Circuit.kicad_pcb`
- MIT, `LICENSE`.
- /Vsource, U1.3 to J2.1. 5 A, 12 V. Root `README.md` line 67: "Max current: 5A" (section "PWM Control for Inductive Loads", line 66: 12 V output).
- Copper: none stated. Tracks, 0.8 mm, about 42 mm over both layers. DRC 0 errors.
- Built: photo "PWM Controller V2" in that README section.
- Doubts: "Max current" may be a rating, not a load; matching the README section to this folder is my reading of the nets. 5 A on 0.8 mm is hot even before a fault.
  Its MC7815 has no stated load, so it is not a regulator case.

### aux-ps (EEZ BB3 auxiliary supply)
- https://github.com/eez-open/modular-psu/tree/c3d30a6210cdd23bfa65dfc6d33a673687253be2 ; `aux-ps/EDA files/KiCad/EEZ DIB AUX-PS.kicad_pcb`
- TAPR OHL 1.0, `LICENSE.TXT`.
- +5V, L1.2 to X1.5 and X1.6. 2 A (10 W at 5 V). `aux-ps/README.md` line 17: "+5 V, 10 W (optional 20 W)".
- Copper: none stated. Tracks, 1.52 and 0.61 mm on B.Cu.
- Built: not established.
- DRC: 24 errors, 0 unconnected. Doubt: the board may carry mains; only the low-voltage side is used.

## T alone (regulators)

Borrowed figure: TI LM1117, SNOS412Q Table 9-2: SOT-223 136 degC/W (figure supplied by the task and the batch two notes; PDF not reopened). AMS1117 has the same package and pin-out.
Both: hwde-boards, commit and licence as above, 0.035 mm stackup.

### bb-ldo (`PCB-0012-A_bb-ldo/kicad/`)
- +3V3, U1.2 and U1.4 (tab) to J2.1. AMS1117-3.3: 5 V in, 1.7 V across, 0.5 A, 0.85 W.
- `brief/brief.md` line 4: "output 3.3 V at up to 500 mA". Line 3: 5 V DC input.
- Pour only, no track on the output. Built: not established (assembly notes exist).
- Doubts: author's notes give 1.0 W at 5.25 V in. The board has a large copper area on purpose, so the smallest-copper figure will read far hotter than the author's estimate.

### g0-sense, weak (`PCB-0015-A_g0-sense/kicad/`)
- +3V3 from U1.2/U1.4. AMS1117-3.3: USB 5 V, 1.7 V across, 0.3 A, 0.51 W.
- `brief/brief.md` line 10: "from a fixed LDO, >= 300 mA".
- Tracks 0.5 mm and pours. Built: not established.
- Doubts: 300 mA is a required capability. A review note gives the worst real load as a 75 mA heater pulse (plus the MCU). I would not accept it.

## K and C

Copper: none stated for any. All convert with unchanged counts.

### mppt-2420-hc (LibreSolar)
- https://github.com/LibreSolar/mppt-2420-hc/tree/b1c11fee826d40b0465eae3dd58a15a336be2d7c ; `kicad/mppt-2420-hc.kicad_pcb`
- CERN-OHL-W-2.0, `LICENCE`.
- /LOAD+, Q7.3 to J3.1. 20 A, 12 or 24 V (battery 10-32 V). README line 23: "Load terminal: 20A".
- Pours. Converted: 1263 segments, 440 pads, 282 vias, 38 zones, unchanged.
- Built: README line 3, "Prototype built and tested".

### pwm-2420-lus (LibreSolar)
- https://github.com/LibreSolar/pwm-2420-lus/tree/06594caca0c56cba49cbdc12c59c440f6584c6d0 ; `kicad/pwm-2420-lus.kicad_pcb`
- CC-BY-SA-4.0, `LICENSE`.
- BAT+, J1.1 to J3.1. 20 A, 12/24 V. README line 21: "Up to 20A max. charge current".
- Pours. Converted: 1018 segments, 416 pads, unchanged.
- Built: not checked. Doubts: line 21 adds "depending on selected MOSFETs"; which connector is solar, load or battery is my reading of the nets.

### olimex-dcdc50
- https://github.com/OLIMEX/DCDC-50-5-12/tree/3c03dc40c82eb6aee148d6d877d2a573ea6b5e1b ; `HARDWARE/DCDC50-5-12-Rev.A1/DCDC-50-5-12_Rev_A1.kicad_pcb`
- README: hardware CERN OHL v2-S; `LICENSE` is GPL-3.0.
- /Vout, L1.2 to 5/12VDC_OUT2.1. 1.5 A, 5 V or 12 V, input 8-50 V. README Features: "Output voltage 5V/1.5A or 12V/1.5A".
- Tracks only (2.54, 1.78, 1.02 mm), no pour: good for track faults. Converted: 295 segments, 75 pads, unchanged.
- Built: a maker's product with a photo. Doubt: 1.5 A on 2.54 mm track leaves a lot of margin, so a fault must be severe to matter.

### tf-dc-v2 (Tinkerforge)
- https://github.com/Tinkerforge/dc-v2-bricklet/tree/b2d84a96b985b8dad787e543ca3eb923d54fcafd ; `hardware/dc-v2.kicad_pcb`
- CERN OHL 1.1, `hardware/LICENSE.txt`.
- Motor output Net-(P2-Pad1), U1.12-15 to P2.1. 3 A, up to 28 V. https://www.tinkerforge.com/en/doc/Hardware/Bricklets/DC_V2.html : "Continous: > 3A (depends on cooling)".
- Pour. Converted: 279 segments, 161 pads, unchanged. Built: sold module with a doc page.

### tf-perf-dc (Tinkerforge)
- https://github.com/Tinkerforge/performance-dc-bricklet/tree/39c4adc5dfd0da966420a26aaf59fc50ee40f5cd ; `hardware/performance-dc.kicad_pcb`
- CERN OHL 1.1, `hardware/LICENSE.txt`.
- Net-(C20-Pad2), Q3.S and Q4.D to P4.1. 10 A, up to 36 V. .../Bricklets/Performance_DC.html: "max. 36V and 10A (continuously)".
- Pour. Converted: 500 segments, 340 pads, unchanged.

### tf-stepper (Tinkerforge Stepper Brick)
- https://github.com/Tinkerforge/stepper-brick/tree/c445e8f2dad41519ad367d5bf589412ff2d95d46 ; `hardware/stepper.kicad_pcb`
- CERN OHL 1.1, `hardware/LICENSE.txt`.
- Net-(P2-Pad1), U3.25 to P2.1. 2.5 A, up to 38 V. .../Bricks/Stepper_Brick.html: "maximum current of 2.5A ... per phase".
- Tracks, 0.7 mm, about 55 mm on an inner layer (named VCC): good geometry. Converted: 2479 segments, 503 pads, unchanged.
- Doubt: "maximum" rating; with microstepping the current is a sine.
- Spare from the same maker: silent-stepper-brick at e0c2bb338b3ce1489faea83d6aef236389a70334 (1.6 A per phase, converts cleanly, rail not traced).

### eez-psu-hw (EEZ H24005, consolidated)
- https://github.com/eez-open/psu-hw/tree/eef089135b58d398419a0d1138970fe71320d6a7 ; `Consolidated/KiCad/EEZ PSU consolidated r5B13a.kicad_pcb`
- TAPR OHL 1.0, `LICENSE.TXT`.
- OUT+, Q4.S to X2.23-26. 5 A. Root README line 30: "multiple ranges, default: 0 - 500 mA / 0 - 5 A". Voltage: variable; not read.
- 3.8 mm track on B.Cu (140.8 mm in total) and 2 zones. Converted: 5476 segments, 1866 pads, unchanged; filled polygons 148 to 144.
- Built: not established. Doubts: 11 unconnected items; related to dcp405plus, already found (different board, same lineage); the pads of the 5 A path need checking.

## One design family or several
- LibreSolar mppt-2420-lc, -hc, -hpx and mppt-1210-hus: versions of one buck MPPT line. Count once (hc). All four other than pwm convert cleanly.
- pwm-2420-lus: different topology. Counted separately.
- Tinkerforge: dc-v2, performance-dc and stepper use different drivers and layouts. Counted as three, but one maker.
- ihsan-sa/hwde-boards: one author made bb-buck, class-d-amp, bldc, bb-ldo, g0-sense and the already-found sbuck-5v3a. Six of the answer key from one hand (and one tool flow) would bias the catch rate.

## Rejected
- LibreSolar mppt-2420-lc, -hpx, mppt-1210-hus: same family as mppt-2420-hc (they convert cleanly).
- Tinkerforge performance-stepper: no current found on its doc page.
- orangecrab-fpga r0.2.1: converts cleanly, but no current of 1 A or more stated.
- weirdgyn/Driverino-Shield (ef166bb6f3c1a2921b1a545a4c518e29c493e1b7): no current stated in README.
- eez-open BP3C: not rechecked.
- w4b-zero 8-port WLED: no current stated (batch one finding).
- jhns-de/WLED-PCB-V2, peacepenguin/esp32-argb-PCB, michd/esp32-wled-level-shifter: no current seen in README.
- RetiaLLC/Newsheen: KiCad sources private.
- IKGB105/LM317-Adjustable-PowerSupply: 500 mA "design target"; dissipation depends on a clip-on heatsink, so no smallest-copper theta-JA applies.
- yingchaotw/LM317SupplyModule: no current seen.
- hwde-boards PCB-0001 stm32-blinky, PCB-0020 esp32c3-node: LDO with no load current in the brief.
- Other hwde-boards folders: not examined (same author).
- acmo0/PedalBoard-Power-Supply-Diy, Itzmejayy/SRA: no rail current seen in README.

## Base boards, batch four: boards not made in KiCad (2026-12-23)

8 candidates: 4 Altium that the app converts as they are, 4 Eagle that it **cannot** convert without a repair. None approved.
Tags: C = copper thickness not stated by the design, 1 oz assumed. T not used (no theta-JA was looked up).
No toml entries or SHA-256 hashes yet.

### Totals

| | |
|---|---|
| Fully qualify (all requirements, converts unaided) | 2: eload (1.93 A), ahpr. buck12 also, with C |
| Qualify with a concern on the rail itself | 1: charger (5 V 2 A terminal does not match its net) |
| Eagle, conversion needs repair | 4: dcm220, rambo, ap63357, bigeasy |
| Linear regulator with heat workable | 2, both with a caveat: charger (TP4056), bigeasy (LM317L) |

So 3 boards are clean (eload, ahpr, buck12), 1 more Altium has a doubt, and all 4 Eagle boards depend on the owner accepting a repair step.

### The Eagle import fault (affects every Eagle board tried)
`pcbverify/gates/convert.py` refused dcm220, rambo, ap63357 and bigeasy: "KiCad converted a.brd but cannot open its own result".
(Not tried through the app: none other. Monster Moto is binary pre-XML Eagle and does not convert at all.)
- Cause: KiCad 10.0 writes some Eagle graphics on a layer named `UNDEFINED`, which it cannot read back.
- Repair used here (on a scratch copy): delete every item on layer `UNDEFINED`, then `kicad-cli pcb drc --refill-zones --save-board`.
  Scripts: `undef.py` in `%TEMP%\claude\s\842751786645\scratchpad\scout4\_scripts`.
- Removed items include some zones (dcm220 2, rambo 22; layer not copper, contents not checked). Compare with the original before trusting.
- bigeasy also needs its 49 through vias (Eagle extent 1-16) changed back from the "blind F.Cu-In1.Cu" that KiCad wrote.
- Counts for Eagle boards below are from the repaired files.

---

### 1. eload: DC electronic load, power board (Altium)
- https://github.com/WeymenKoo/DC-Electronic-Load/tree/7d32dd2dae4d9f02f138c37bc42f05c68a17022b
- File: https://raw.githubusercontent.com/WeymenKoo/DC-Electronic-Load/7d32dd2dae4d9f02f138c37bc42f05c68a17022b/hardware/power_board/Power%20Electronics.PcbDoc (4179456 bytes)
- Licence: CERN-OHL-S-2.0 for `hardware/`, `LICENSE`.
- 1.93 A: README, "measured to 1.93 A" and "**0 to 1.93 A**". Measured, not a guess. Below the preferred 2 A.
- Rail: load current path XF1.3/4 (`DUT Input`) → fuse → `NetQ1_2` (XF1.1/2 to Q1.2, Q2.2 drains) → `Source1`/`Source2` → R12-R15 → return. Pours.
- Copper: stackup carried over, 0.035 mm, 4 layers.
- Converted (app, unaided): 160 tracks, 115 pads, 27 nets, 292 vias, 31 pours. 0 unconnected. Netlist file in repo to check against.
- Concerns: DUT voltage is not fixed (it is a load), so `volts` has no single value. Two MOSFETs share, about 1 A each.

### 2. ahpr: Raspberry Pi HAT power board (Altium)
- https://github.com/bjornhbengtsson/AHPR-Electrical-Boards/tree/e2dcfd4fd348ed155f7a6cbf1bf86dd30fe004df
- File: https://raw.githubusercontent.com/bjornhbengtsson/AHPR-Electrical-Boards/e2dcfd4fd348ed155f7a6cbf1bf86dd30fe004df/AHPR_Power_Management_and_Controls_Board_Rev3/AHPR_Power_Management_and_Controls_Board_Rev3.PcbDoc (5730816 bytes)
- Licence: CERN-OHL-P-2.0, `LICENSE`.
- 3.6 A on +5V_ACT: board README, "The eFuse limits the actuator rail to about 3.6 A." 2.5 A on +5V to the Pi: same file line 242, "69 mV at 2.5 A".
  https://github.com/bjornhbengtsson/AHPR-Electrical-Boards/blob/e2dcfd4fd348ed155f7a6cbf1bf86dd30fe004df/AHPR_Power_Management_and_Controls_Board_Rev3/README.md
- Rails: +5V, U1.4/5 (Murata buck module) to J2.2/4; +5V_ACT, U12.5 (eFuse) to J13.2, J14.2. 5.0 V.
- Copper: README stackup, 1 oz outer, 0.5 oz inner (not carried over by the converter; enter it).
- Converted (app, unaided): 667 tracks, 253 pads, 40 nets, 167 vias, 36 pours. 0 unconnected.
- Concerns: **much of +5V_ACT and part of +5V arrive as drawn copper graphics with net names** (+5V_ACT has only 2 mm of track).
  `read_board` puts these in `drawn`, which the power checks do not read. Use +5V (145 mm of track, up to 2.5 mm) and check its path first.
- U2, U13 are TLV75533 LDOs, but no load current is stated for either, so no heat case.

### 3. buck12: 12 V to 5 V 2 A breakout (Altium) [C]
- https://github.com/ethanmpeterson/boards/tree/b220f8e1919d7dafb9000b797956049176052399
- File: https://raw.githubusercontent.com/ethanmpeterson/boards/b220f8e1919d7dafb9000b797956049176052399/Buck/Buck.PcbDoc (1262080 bytes)
- Licence: MIT, `LICENSE`.
- 2 A: README, "regulates 12V supply to a 5V 2A output". https://github.com/ethanmpeterson/boards/blob/b220f8e1919d7dafb9000b797956049176052399/README.md
- Rail VCC5V, L1.2 to J3.1 (TPS56339). Input VCC_BATT, J1.1 to U1.3, 12 V. Pour and tracks.
- Copper: converter reports the Altium stackup incomplete.
- Converted (app, unaided): 36 tracks, 40 pads, 8 nets, 10 vias, 9 pours. 0 unconnected.
- Concerns: tiny board (18 parts), short paths; J1/J3 are single-pin test jacks. "Example" circuit; built: not established.

### 4. charger: 4-cell 18650 charger with 5 V output (Altium) [C] [regulator]
- https://github.com/Abdul-Hakim88/4-Cell-Li-Ion-18650-Battery-Charger-and-Dual-Output-Power-Supply/tree/b48b764f2c0096049a479858c668a13fa004ec2a
- File: https://raw.githubusercontent.com/Abdul-Hakim88/4-Cell-Li-Ion-18650-Battery-Charger-and-Dual-Output-Power-Supply/b48b764f2c0096049a479858c668a13fa004ec2a/batteries/PCB1.PcbDoc (2494976 bytes)
- Licence: MIT, `LICENSE`.
- 2 A: README, "Output rail 1: 5V 2A — regulated, from buck converter". 500 mA: "4 independent CC/CV charging channels at 500mA per cell".
  https://github.com/Abdul-Hakim88/4-Cell-Li-Ion-18650-Battery-Charger-and-Dual-Output-Power-Supply/blob/b48b764f2c0096049a479858c668a13fa004ec2a/README.md
- Rail +5: VR1.4 (LM2576-5.0) / L1.2 to J2.2 and U1,U3,U5,U7 pins 4 and 8. 1.78 mm tracks, 532 mm in total.
- Regulator: TP4056 linear charger x4 (SOP-8), in 5 V, 500 mA each (PROG 2 kΩ). Output is the cell voltage: README says "3.7V" per cell,
  so (5 − 3.7) × 0.5 = 0.65 W nominal. It changes as the cell charges; the owner must accept a chosen cell voltage.
- Converted (app, unaided): 588 tracks, 206 pads, 58 nets, 46 vias, 31 pours. 2 unconnected GND items (as converted).
- Concerns: **the terminal whose value says "OUTPUT 5V 2A" (designator "OUTPUT 4.3V 2A") is on net BV2, not +5**; only J2 ("Regulated 5V",
  a bypass input per the README) is on +5. The design may be wrong there. Load pad for the 2 A is not certain. GND is on one layer pour.

### 5. dcm220: EEZ BB3 dual buck supply module (Eagle) [C] [repair]
- https://github.com/eez-open/modular-psu/tree/c3d30a6210cdd23bfa65dfc6d33a673687253be2
- File: https://raw.githubusercontent.com/eez-open/modular-psu/c3d30a6210cdd23bfa65dfc6d33a673687253be2/dcm220/Eagle%20files/EEZ%20DIB%20DCM220%20r2B8.brd (1703473 bytes)
- Licence: TAPR OHL 1.0, `LICENSE.TXT`.
- 4 A per output: dcm220/README.md, "Current regulation (CC), 0.3 – 4 A". 1-20 V, input "48 Vdc".
  https://github.com/eez-open/modular-psu/blob/c3d30a6210cdd23bfa65dfc6d33a673687253be2/dcm220/README.md
- Rails: VOUT_LC1+ (L3.2 to J2.1), VOUT_LC2+ (L5.2 to J4.1); DC+ input X1.1. Tracks to 3.81 mm plus pours.
- Copper: design rules hold 0.035 mm (Eagle's usual default).
- Converted (repaired): 1836 tracks, 710 pads, 170 nets, 446 vias, 42 pours. 4 unconnected: the second pads (1.1) of J2 and J4 and two GND;
  the original has 6 unrouted airwires.
- Concerns: README marks it RETIRED. Same author as eez-dcp405plus (batch 2), so this is that author's second board.

### 6. rambo: RAMBo 3D printer controller (Eagle) [C] [repair]
- https://github.com/ultimachine/RAMBo/tree/8701beaa8cfdfd1b838b0de039adca724b31e615
- File: https://raw.githubusercontent.com/ultimachine/RAMBo/8701beaa8cfdfd1b838b0de039adca724b31e615/board/RAMBo.brd (991981 bytes)
- Licence: CC BY-SA 3.0, `license.txt`.
- Product wiki https://reprap.org/wiki/Rambo : "Heated Bed, 15A 12-24V"; "Extruders and fans, 5A 12-24V".
- Rails: +12V2, F3.P$2 to X11.2/4/6/8 (extruder/fan outputs, 5 A); +12V3, F4.P$2 to X11.10 (bed, 15 A), fed X33.5 → N$16 → F4.
  The mapping of wiki rows to nets is my reading of fuses and connectors; check the schematic.
- Copper: design rules 0.07 mm on the first value, 0.035 mm on the rest (not confirmed by any document read).
- Converted (repaired): 3292 tracks, 1136 pads, 294 nets, 1078 vias, 570 pours, 4 layers. 1 unconnected (TX3).
- Concerns: wiki is not fixed to the commit or board revision; which revision the file is was not checked.

### 7. ap63357: SparkFun 5 V buck breakout (Eagle) [C] [repair]
- https://github.com/sparkfun/SparkFun_Buck_Regulator_AP63357DV-7/tree/2daeae4799b416ed27fc1dfa3123d6cc68747f38
- File: https://raw.githubusercontent.com/sparkfun/SparkFun_Buck_Regulator_AP63357DV-7/2daeae4799b416ed27fc1dfa3123d6cc68747f38/Hardware/Buck5V/SparkFun_Buck_Regulator_AP63357DV-7_Buck5V.brd (229074 bytes)
- Licence: CC BY-SA 4.0 for hardware, `LICENSE.md`.
- 3.5 A: docs/hardware_overview.md, "3.5A Continuous Output Current". Same file: "a maximum 3A load on the boards when using a heat sink".
  https://github.com/sparkfun/SparkFun_Buck_Regulator_AP63357DV-7/blob/2daeae4799b416ed27fc1dfa3123d6cc68747f38/docs/hardware_overview.md
  Use 3 A to be safe: 3.5 A is also the chip's rating.
- Rails: 5V, L1.P$2 to J1.4 / J2.5; VIN, J1.1 to U1.P$1 (3.8-32 V). Pours only on the power path.
- Converted (repaired): 35 tracks, 47 pads, 9 nets, 92 vias, 20 pours, 4 layers. 0 unconnected.
- Concerns: no track run to plant a thin-track fault on.

### 8. bigeasy: SparkFun Big Easy stepper driver (Eagle) [C] [repair x2] [regulator]
- https://github.com/sparkfun/Big_Easy_Driver/tree/675d8dfd5d6cec1a6da35859dd267557b04cf717
- File: https://raw.githubusercontent.com/sparkfun/Big_Easy_Driver/675d8dfd5d6cec1a6da35859dd267557b04cf717/Hardware/BigEasyDriver.brd (313029 bytes)
- Licence: CC BY-SA 3.0, README "License Information" (no separate licence file).
- 2 A: README, "driving bi-polar stepper motors at up to 2A/phase." This is phase current (COILA±, COILB± to JP5), **not** a V+ input current.
  https://github.com/sparkfun/Big_Easy_Driver/blob/675d8dfd5d6cec1a6da35859dd267557b04cf717/README.md
- Regulator: IC2 LM317L (SOT-89), V+ to 5V_ALT, 5 V default. Schematic notes: "For 35V V+ input"; "Voltage regulator can supply 100mA";
  "only 15mA of which the BED needs." (Hardware/BigEasyDriver.sch at the same commit.) Supply range on the sheet: "8V to 35V DC".
  15 mA is the board's own stated load: (35 − 5) × 0.015 = 0.45 W. 100 mA is what it offers: 3 W.
- Converted (repaired): 252 tracks, 134 pads, 34 nets, 49 vias, 21 pours, 4 layers. 1 unconnected (two COILA+ pours), down from 21 before the via repair.
- Concerns: two repairs to convert; the stated 2 A rail is pours only.

---

### Not chosen, usable if the owner wants
- madcowswe/ODriveHardware v3 (MIT, Altium, converts cleanly, 70 um stackup, 0 unconnected): the file is from the v3.4 era (tags v3.4, v3.4b; last
  change 2018-01). ODrive's current figures (40 A continuous with heatsink) are published for v3.6, so no current is stated for this file.
- LZH-ang/RT8110B_Synchronous_Buck (MIT, 12 V to 5 V 5 A): converts, but the power copper arrives as drawn graphics (17 polygons), which the power checks do not read.

### Rejected
- 4Ballsz/lm1117-3v3-regulator: ideal regulator case (5 V to 3.3 V, 500 mA), but no licence.
- sparkfun/Monster_Moto_Shield: binary old-Eagle file, KiCad cannot import it.
- Ultimaker/Ultimaker2: CC BY-NC (non-commercial).
- ultimachine/Einsy-Rambo: no licence file or statement seen.
- T3P3/Duet: not downloaded (older versions Eagle, CERN OHL; README says 0.6 was KiCad).
- tramzer/cubesat-pdu-altium: rails 0.5 A.
- CGainsWorks/emb-multirail-smps: KiCad despite its brief.
- QArsalan-EleEng/Low-Power-Voltage-Regulator-Prototypes: no PcbDoc.
- MarcosCarballoV/MB102_Upgrade: no LDO load stated.
- dw-debug/buck-converter, miyokokasey/Boost_Converter: 1 A only.
- uwrobotics/MarsRoverHardware (CC BY-SA 4.0, many Altium power boards): no current found in the two READMEs read; "10A" only in a file name.
- SparkFun breadboard supplies (LM317): no load current stated, only the part's 1.5 A maximum.
- LeHuman/HeatPress-PCB: 25 A is mains current of the whole machine.
- patsaoglou/RegulatedPowerSupply: not examined for a licence-to-current match; no regulator load current in README.

Quoted currents re-read at source for all but rambo (its wiki page was not re-read). ap63357: the 3 A also needs active cooling.
