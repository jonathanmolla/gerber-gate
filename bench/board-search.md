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
