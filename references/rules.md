# Where every rule comes from

Each limit the app uses, what it rests on, and one example worked by hand. The app itself does not show sources; this file is the answer when someone asks "why 5 mm?".

Checked on 2026-12-22. `tests/test_rules.py` fails when a limit in the code is missing here or has another value, so the two cannot drift apart.

**What the basis means**

| Basis | Meaning | May it fail a board? |
|---|---|---|
| Published | A standard, a datasheet or a manufacturer's guide states it | Yes |
| Formula | Follows from physics; the source for the formula is given | Yes |
| Design goal | A common aim, but a choice. Another engineer may choose differently | No, it can only ask you to look |
| Estimate | Used because the design does not say. No source gives it as a limit | No. A result that rests on it is "not checked" |
| Internal | How finely the software looks, not a rule about boards | No |

## Limits in the code

| Name | Value | Basis | Source | Example |
|---|---|---|---|---|
| `pdn.ESL` | `{'1206': 1e-09, '1210': 1e-09}` | Published | [AMD UG483][ug483] p. 19-20: 0.5 nH for 0603 and 0805, 1 nH for 1210. 1206 is treated like 1210 | 100 nF with 0.5 nH resonates at 1 / (2π√(LC)) = 22.5 MHz |
| `pdn.RIPPLE` | `0.05` | Design goal | [AMD UG483][ug483] p. 14 and [AMD UG863][ug863] define target impedance as ripple × voltage / current step; [Intel AN 750][an750] used 5% in its example | 3.3 V, 5%: 165 mV |
| `pdn.STEP` | `0.5` | Design goal | Same sources; AN 750 used 50% | A 355 mA chip switches 178 mA, so the target is 165 mV / 178 mA = 0.93 Ω |
| `pdn.DROP` | `0.03` | Design goal | No standard sets it. What a chip really needs is its supply range, which is checked separately | 3.3 V falls 99 mV to 3.2 V, still above the 3.0 V an ESP32-S3 needs |
| `pdn.RISE` | `20.0` | Design goal | IPC-2221 gives the current for a rise you choose. [Altium's guide][altium-ipc] uses 20 °C | See `checks.IPC_SPREAD` |
| `pdn.TOP` | `50000000.0` | Estimate | Above some tens of MHz the package and die decide ([AMD UG483][ug483] p. 15-20), and their data is not in a layout | The plot stops at 50 MHz |
| `auto.EFFICIENCY` | `0.9` | Estimate | [TI SLVA477][slva477] p. 2 suggests 90% when the curve is not known | 1 W out, 0.11 W of heat |
| `supplies.CLUES` | `{'output': 3.0, 'name': 2.0, 'driver': 2.0, 'power out': 1.5, 'volts': 1.5, 'pins': 1.0, 'caps': 1.0, 'fed': 1.0, 'feeds': 1.0, 'connector': 1.0, 'copper': 0.5, 'signal': -1.0}` | Internal | Our choice: points for each sign that a net is a supply. They decide what is looked at, and never fail a board | Supply pins of two chips (1) and a capacitor to ground (1): 2, a supply |
| `supplies.ENOUGH` | `2.0` | Internal | Our choice: only a clear name or the output of a regulator is enough alone | A capacitor alone (1) is a filter |
| `supplies.SURE` | `4.0` | Internal | Our choice: from here the app says "sure" instead of "likely" | Output of a regulator (3) with capacitors (1) |
| `parts.WEAKER` | `0.863` | Formula | 0.95 / 1.10 = 4.75 V / 5.50 V, rounded down: a supply under this share of another one's voltage, both nominal and known, stays below it even if it is 10% high and the other 5% low, so it is no second way into it. A diode between them only makes it harder | USB 2.0 allowed 5 V ± 5%, 4.75 to 5.25 V at a high-powered port ([USB 2.0][usb20] 7.2.2, p. 175). The change for USB-C made it 5 V -5% +10%, 4.75 to 5.50 V ([USB 3.1 change notice][usb-vbus] p. 1-2). Other supplies are taken to be no worse |
| `parts.OPEN_FEED` | `10.0` | Estimate | Our choice: a smaller resistor beside a port may join it to another supply, so the limit of its switch is not used as a limit, and a regulator behind which it sits does not fail | 5 V over 10 Ω is 0.5 A, as much as a USB port takes |
| `parts.BYPASS` | `5.0` | Published | mm between a motor driver's supply pin and its small capacitor. [TI SLVA959B][slva959] p. 20: less than 0.5 cm, on the same side, with no via between. Measured from pad centre to pad centre. It is advice, so distance alone never fails | 100 nF at 2 mm passes, at 9 mm it asks you to look |
| `parts.DERATED` | `0.5` | Published | The share of its value that a ceramic capacitor may have left under voltage and heat: [TPS7A20 datasheet][tps7a20] p. 27 says to expect a loss of up to 50% as a rule of thumb. Used only where a regulator's datasheet states what must be left | 4.7 µF may have 2.35 µF left, enough for 2.2 µF |
| `protect.USB_MOST` | `5.5` | Published | V, the most on VBUS without a chip that asks for more: 5 V +10% ([USB 3.1 change notice][usb-vbus] p. 1-2) | A 12 V gate behind a USB port passes |
| `supplies.SENSE` | `0.5` | Estimate | Our choice: a larger resistor is not taken for a part that measures or joins a supply | At 1 A, 0.5 Ω already loses 0.5 V |
| `supplies.LEAST_COIL` | `1e-07` | Estimate | Our choice: coils of converters are larger than this, coils of radio matching smaller | 0.47 µH in a 2 MHz converter, 10 nH at an antenna |
| `analyse.MOST_RAILS` | `16` | Internal | Our choice, to keep a run short. Supplies beyond it are solved too if their current is known; the others are listed as not judged | |
| `analyse.BOARD_LIMIT` | `85.0` | Design goal | The top of the industrial range many parts are sold for. Your parts may allow more or less | |
| `analyse.COPPER_RISE` | `20.0` | Design goal | As `pdn.RISE` | |
| `highspeed.OPEN_EYE` | `0.5` | Design goal | No common figure: every receiver has its own mask | |
| `highspeed.VIA_NEAR` | `5.08` | Published | [TI SPRAAR7][spraar7]: a ground via within 200 mil of a signal via | 200 × 0.0254 = 5.08 mm |
| `layers.SAME` | `0.1` | Published | [JLCPCB][jlc]: thickness tolerance ±10% from 1.0 mm up, so smaller differences are no contradiction | 1.6 mm may be 1.44 to 1.76 mm |
| `layers.HOLE` | `1.3` | Internal | A 0.8 mm via with 0.25 mm clearance opens 1.3 mm in a plane; that is no split | 0.8 + 2 × 0.25 |
| `layers.CLEAR` | `0.5` | Internal | Clearance a plane keeps around the signal's own via | |
| `layers.STEP` | `0.3` | Internal | Distance between looks along a track | |
| `checks.IPC_SPREAD` | `0.3` | Estimate | Spread of the IPC-2221 fit. The formula: I = k ΔT^0.44 A^0.725, k = 0.048 outside, 0.024 inside, A in square mils ([DigiKey][digikey-ipc]) | 1 mm × 35 µm outside, 20 °C: A = 54.3 mil², I = 0.048 × 3.74 × 18.1 = 3.2 A |
| `checks.MODEL` | `0.2` | Estimate | Our own error against 19 measured boards, see [README](README.md) | |
| `checks.BOARD_LIMIT` | `85.0` | Design goal | As `analyse.BOARD_LIMIT`. Only shown, never decides: when the copper temperature is not known, a voltage drop is given for copper this hot. It then never passes, because real copper can be hotter, and fails only if it breaks with copper as cold as it can be | 85 °C: 26% more resistance than at 20 °C |
| `checks.COARSE` | `1.4` | Internal | Second grid, used to measure the solver's own error | |
| `copper.RHO_20C` | `1.724e-05` | Published | Annealed copper in Ω·mm, 1.724 × 10⁻⁸ Ω·m, as listed by [HyperPhysics][hyper] | 100 mm × 1 mm × 35 µm: 49 mΩ |
| `copper.TCR` | `0.00393` | Published | Annealed copper, CRC Handbook as listed by [HyperPhysics][hyper] | 60 °C above 20 °C: 24% more resistance |
| `copper.MAX_CELLS` | `700000` | Internal | Memory limit | |
| `kicad.CHAIN` | `0.01` | Published | Two ends of a board outline at most this far apart (mm) are joined: KiCad's own [`DEFAULT_CHAINING_EPSILON_MM`][kicad-chain], "the max dist between 2 end points to see them connected". A wider gap leaves the outline open, and then no temperature is judged | Ends 0.009 mm apart are joined, 0.011 mm apart are not |
| `network.ROUGH` | `1.3` | Estimate | Extra loss of rough foil at some GHz. Depends on the foil, which a board file does not state | |
| `network.TAND` | `0.02` | Estimate | Ordinary FR-4, used only when the stackup gives no loss tangent | |

## Limits in the answer key

Used by `bench/` to decide how harmful a planted fault is. The app never reads them.

- **Harmful:** the copper gets hotter than the FR-4 limit, the voltage falls below the published minimum, or a chip goes over its maximum temperature.
- **Harmless:** the rise is under 10 °C, the drop is 1% of the supply or less, and a chip stays at least 25 °C under its maximum, for whichever apply.
- **Borderline:** everything in between.
- **No published minimum voltage:** none is made up. Only temperature can then make a fault harmful; a drop over 1% still stops it from being harmless.

| Name | Value | Basis | Source | Example |
|---|---|---|---|---|
| bench `truth.FR4_LIMIT` | `130.0` | Published | [Isola DE104][de104] p. 2: relative thermal index (UL 796) of an ordinary FR-4. A long-term rating; some FR-4 reaches 150 °C | In 25 °C air, copper may rise 105 °C |
| bench `truth.AIR` | `25.0` | Design goal | Room temperature, the condition the answer key states | |
| bench `truth.SMALL_RISE` | `10.0` | Design goal | Also the lowest rise on the original charts ([notes][ipc-range]) | 6 °C is harmless |
| bench `truth.SMALL_DROP` | `0.01` | Design goal | A third of the app's 3% goal | 3.3 V may lose 33 mV |
| bench `truth.TJ_MARGIN` | `25.0` | Design goal | Room for a warmer case or room | 125 °C maximum: 100 °C is harmless |
| bench `truth.MAX_AMPS` | `35.0` | Published | Range of the charts behind IPC-2221 ([notes][ipc-range], comment 1) | |
| bench `truth.MAX_WIDTH` | `10.16` | Published | Same: 0.4 inch | 0.4 × 25.4 |
| bench `truth.MIN_THICK` | `0.015` | Estimate | Charts start at 0.5 oz, 0.0175 mm ([notes][ipc-range]); lowered because finished 0.5 oz foil is often thinner | |
| bench `truth.MAX_THICK` | `0.105` | Published | Same: 3 oz | 3 × 0.035 |
| bench `truth.RHO` | `1.724e-05` | Published | As `copper.RHO_20C`, [HyperPhysics][hyper] | |
| bench `truth.K_CU` | `0.385` | Published | Copper, W/(mm·K), [HyperPhysics][hyper-k] | 385 W/(m·K) |
| bench `plant.MIN_WIDTH` | `0.1` | Design goal | Design choice: narrower isn't realistic | |
| bench `plant.MIN_LENGTH` | `3.0` | Design goal | Design choice: a shorter piece has no clear length of its own | |
| bench `plant.HARMFUL_AIM` | `126.0` | Design goal | Design choice: 1.2 × the 105 °C limit, so small differences in length don't change the label | |
| bench `plant.BORDER_AIM` | `95.0` | Design goal | Design choice: distance below the 105 °C limit | |
| bench `plant.BORDER_FLOOR` | `12.0` | Design goal | Design choice: distance above the 10 °C limit | |
| bench `plant.HARMLESS_AIM` | `8.0` | Design goal | Design choice: distance below the 10 °C limit | |
| bench `plant.DROP_AIM` | `0.008` | Design goal | Design choice: distance below the 1% drop limit | 5 V may lose 40 mV |
| bench `plant.DROP_CLEAR` | `0.012` | Design goal | Design choice: distance above the 1% drop limit | |
| bench `plant.NARROWER` | `0.9` | Design goal | Design choice: the change must be visible | |
| bench `plant.SPREAD` | `1.25` | Design goal | Design choice: the free area and the free centre line must give about the same length | |
| bench `plant.NECK_TOL` | `0.03` | Internal | Design choice: three steps of the neck measurement | |
| bench `plant.PLATING` | `0.018` | Estimate | Design choice: thin assumed via plating; a thinner wall loses more, so harmless stays safe | |
| bench `plant.GRID` | `0.2` | Internal | Design choice: grid for the whole-way resistance; each link counts only the copper between its two cells | |
| bench `plant.GRID_MARGIN` | `1.05` | Internal | Design choice: the whole-way resistance is taken on the high side | |
| bench `plant.TIME_LIMIT` | `60.0` | Internal | Design choice: one measurement that takes longer is given up | |
| bench `plant.CLEAR` | `0.2` | Design goal | Design choice: room around an added strip; the net class's clearance if that is larger | |
| bench `plant.EDGE` | `0.3` | Design goal | Design choice: room between an added strip and the edge of the board | |
| bench `plant.CHAINS_APART` | `10.0` | Design goal | Design choice: two narrowed chains this far apart (mm) are two cases | |
| bench `plant.STRIPS_APART` | `5.0` | Design goal | Design choice: a strip at one end closer (mm) than this to the other end's repeats it | |
| bench `score.NEAR` | `5.0` | Design goal | Design choice: a finding this close to the planted strip is about it | 4 mm away counts, 6 mm does not |
| bench `score.WORSE` | `0.1` | Design goal | Design choice: a finding the unchanged board had must be this much worse | 90 °C must reach 99 °C |
| bench `score.SAME` | `1.0` | Design goal | Design choice: two heating findings whose ends lie this close are about the same copper |  |
| bench `score.CURRENT_OFF` | `2.0` | Design goal | Design choice: heating goes as about the current to the power 2.3, so at half the current a borderline strip (95 °C) passes the app's 20 °C | 5 A listed: under 2.5 A or over 10 A is wrong |
| bench `run.TIME_LIMIT` | `120` | Design goal | Design choice: seconds for one analysis |  |
| bench `run.AMBIENT` | `25` | Design goal | Design choice: the answer key's air temperature |  |
| bench `run.RISE` | `20` | Design goal | Design choice: the app's own design goal for copper heating |  |
| bench `run.DROP_LIMIT` | `0.05` | Design goal | Design choice: the drop a `told` load allows. No base board publishes one | 5 V: 250 mV |
| bench `copper.ERR` | `1000` | Internal | Design choice: circles are drawn to within 1000 nm | |
| bench `copper.JOIN` | `0.05` | Internal | Design choice: track ends this close (mm) are one chain | |
| bench `copper.STEP` | `0.01` | Internal | Design choice: step (mm) along a strip's centre line | |
| bench `copper.SCRAP` | `0.05` | Design goal | Design choice: free pieces under this share of the free area are ignored | |
| bench `copper.NECK_MAX` | `12.0` | Internal | Design choice: widest neck (mm) looked for, above `truth.MAX_WIDTH` | |
| bench `copper.NECK_STEP` | `0.01` | Internal | Design choice: step (mm) of the neck measurement | |
| bench `copper.SIDES` | `16` | Internal | Design choice: points looked at on the edge of a pad or via | |
| bench `copper.TOUCH` | `0.001` | Internal | Design choice: copper this close (mm) to a strip, or a drawing without a net this close to the net, touches it | |
| bench `copper.ARC_STEP` | `0.2` | Internal | Design choice: step (mm) of the recorded line along an arc | No chord of 0.2 mm is more than 0.1 mm from its arc |
| bench `copper.FINE` | `16` | Internal | Design choice: sample lines per grid cell of the whole-way resistance; the copper is thinned by half a sample, so it is never read as wider and a gap is never bridged | |
| bench `copper.NEAR` | `12.0` | Internal | Design choice: copper further than this (mm) from a ring is not looked at when routing across it | |
| bench `copper.STARTS` | `0.5` | Internal | Design choice: step (mm) between the places a strip may start on the inner edge of a ring | |
| bench `copper.OVERLAP` | `0.45` | Internal | Design choice: a strip reaches at least this far (mm) into the copper at each end, and half its width | |
| bench `copper.INSIDE` | `0.05` | Internal | Design choice: least distance (mm) from the end of a strip to the edge of the copper it joins, so that no program can read the joint as open | |
| bench `copper.SIDE_GAP` | `0.1` | Internal | Design choice: room (mm) between a strip that follows a ring and both its edges | |
| bench `copper.BEND` | `0.02` | Internal | Design choice: corners of a strip that change it less than this (mm) are left out | |
| bench `copper.TRIES` | `6` | Internal | Design choice: strips tried for one ring | |

## High-speed links

Impedance and tolerance, and the mismatch allowed inside a pair. A mismatch in mils is converted at 6.5 to 7 ps per mm.

| Link | Impedance | Mismatch | Basis | Source |
|---|---|---|---|---|
| USB 3 | 90 Ω ±15% | 1 ps | Published | [TI SLLA414][slla414] p. 4 for the impedance, [TI SPRACP4][spracp4] for 1 ps |
| PCI Express | 85 Ω ±15% | 1 ps | Published | [TI SPRACP4][spracp4]: 72.5 to 97.5 Ω. Older designs aim for 100 Ω |
| SATA | 100 Ω ±15% | 1 ps | Published | [TI SPRAAR7][spraar7]: 85 to 115 Ω, 5 mil |
| HDMI | 100 Ω ±15% | 44 ps | Published | [TI SLLA414][slla414] p. 4: 0.15 of a bit; 0.15 / 3.4 Gbit/s = 44 ps |
| DisplayPort | 100 Ω ±10% | 20 ps | Published | [TI SLLA414][slla414] p. 4. TI recommends about 1 ps. An older [NXP note][an10798] allows ±20% |
| MIPI | 100 Ω ±15% | 13 ps | Published | [TI SPRACP4][spracp4]: 1/50 of a bit; 667 ps / 50 = 13 ps |
| SGMII | 100 Ω ±15% | 2 ps | Published | [TI SPRACP4][spracp4] p. 28: 85 to 115 Ω |
| Ethernet | 100 Ω ±10% | 3.4 ps | Published | [TI SNLA387][snla387]: 20 mil for gigabit |
| USB 2 | 90 Ω ±15% | 8.5 ps | Published | [TI SLLA414][slla414] p. 3 for the impedance, [TI SPRAAR7][spraar7] for 50 mil |
| LVDS | 100 Ω ±10% | none | Design goal | 100 Ω is the usual termination. No tolerance was found, so it never fails |
| 10G Ethernet | 100 Ω ±10% | none | Design goal | No open source found for the tolerance, so it never fails |
| DDR clock or strobe | 100 Ω ±10% | none | Design goal | [TI SPRABI1][sprabi1] asks for 50 Ω single lines and no tolerance; the pair figure is an aim, so it never fails |
| CAN | 120 Ω, shown only | none | Published | [TI SLLA270][slla270]: it describes the cable, so the board is not judged by it |
| RS-485 | 120 Ω, shown only | none | Published | [TI SLLA272][slla272]: as CAN |
| Quad SPI, DDR data, SD or eMMC, RGMII, Fast clock | 50 Ω | none | Design goal | An aim for short single lines. The speeds are estimates from the net's name, so these never fail on impedance |

- **Reflection, 15 dB for links of 1 Gbit/s and more.** Published: [TI SPRACP4][spracp4] p. 29. Only asks you to look. 15 dB is 10^(-15/10) = 3% of the power.
- **Crosstalk, 5% of the swing.** Published goal: [TI SPRACP4][spracp4] p. 29 asks for less than -25 dB, which is 5.6%. Estimated with 1 / (1 + (D/H)²), from H. Johnson, *High-Speed Digital Design*, 1993, p. 192, times the share of the bit it can act in. Tracks 0.6 mm apart, 0.2 mm over the plane: 1 / (1 + 9) = 10% at most.
- **Stub.** Formula: an open branch absorbs where it is a quarter wave long. 10 mm at εr 3.2: 299.8 / (4 × 10 × 1.79) = 4.2 GHz.

## Layers and return paths

All of these only ask you to look.

- **Fast signals beside a solid ground plane, not a power plane, not across a split.** Published: [TI SPRAAR7][spraar7] p. 6-8, [TI SLLA414][slla414] p. 6-8. If a split cannot be avoided, both describe stitching capacitors.
- **Every supply plane next to a ground plane.** Published: [AMD UG483][ug483] p. 31-32.
- **Capacitance of a plane pair.** Formula: ε0 εr / d. 0.1 mm of εr 4.0 gives 8.854 × 4.0 / 0.1 / 10 = 35 pF per cm², and UG483 states 35 pF per cm² for 4 mil.
- **Same build from both sides, even copper.** Published: [Eurocircuits][warp] asks for a symmetrical build and copper spread as evenly as possible. It quotes IPC-6012: at most 0.75% bow and twist with surface-mount parts, 1.5% otherwise. Neither gives a limit for the difference in copper, so the app shows the number and does not judge it.

## Power and capacitors

- **No distance in mm for a decoupling capacitor.** The first version said 4 mm. That had no source and was removed. [AMD UG483][ug483] p. 35-36 puts the useful radius of a 100 nF capacitor at about λ/40 of its resonance, which is centimetres. [Raspberry Pi][hw2040] p. 8 and [ST AN4488][an4488] p. 9 say "close" without a number. The app now works out the inductance of the path and compares it with what the capacitor has by itself.
- **Inductance of a path over a plane.** Formula: µ0 × length × height / effective width. 10 mm at 0.2 mm height, 0.5 mm wide: 4π×10⁻⁷ × 0.01 × 0.2 / 0.9 × 1.2 = 3.4 nH.
- **100 nF at each supply pin.** Published for ESP32, STM32 and RP2040 in their hardware guides. Only for these can a missing capacitor fail.
- **Input capacitor of a switching regulator as close as possible.** Published: [TI SLYT614][slyt614], [TI SNVA021][snva021]. Neither gives a distance, so the app shows the loop and does not judge it.
- **Track and pour heating, voltage drop.** Formula: Ohm's law with copper at 1.724 × 10⁻⁸ Ωm ([HyperPhysics][hyper]). 100 mm × 1 mm × 35 µm: 49 mΩ, so 1 A drops 49 mV.
- **Heating and voltage drop at the copper's own temperature.** Formula: R = R₂₀ (1 + 0.00393 (T - 20)), with T where the copper is, on its layer. The heat uses the model's own figure; the drop uses the top of its range, plus the most that uneven heat can add by moving current: s² / (1 - s) √(P R). 20 °C to 60 °C over a net: s = 0.07, so 0.6% at most for a net with one load. Ground, which all loads share, uses the hottest copper on the board.
- **Heat of a supply that was not solved.** No upper limit is made up for it: a narrow neck can be hotter than its pads. Neither temperature nor voltage drop passes, unless every way into the supply is a part that is not fitted. A test point, connector or jumper on it counts as a way in, open or not.
- **Heat that falls off the board.** More than 1 part in 100,000, which is what the heat solver itself rounds off, means that the outline is wrong or incomplete, and no temperature is judged.
- **Heat into still air.** Formula: Nu = 0.54 Ra^¼ and 0.15 Ra^⅓ for the upper face, 0.27 Ra^¼ for the lower ([overview][nusselt]). [TI AN-2020][an2020] p. 9-11 describes the same balance for boards.

## Radio

- **50 Ω feed.** Published: [Espressif's layout guide][esp-layout]. Within 10% is a design goal.
- **Copper under a module's antenna.** Published for Espressif modules: the antenna needs free space around it ([layout guide][esp-layout]). Only for these can it fail, and only from 10% covered.
- **Ground vias along a line within λ/20, lines shorter than λ/20 ignored, 1 dB loss.** Design goals. λ/20 is a rule of thumb, so it only asks you to look. At 2.44 GHz and εr 4.3, λ = 59 mm and λ/20 = 3 mm.
- **Harmonics, measured emissions.** Not judged. Only a test lab can.
- **Frequencies up to at least 1 GHz.** Published: [47 CFR 15.33(b)(1)][fcc], for clocks of 1.705 to 108 MHz.
- **openEMS set-up.** Published: [openEMS mesh guide][openems]: neighbouring cells differ by 1.5 at most, cells no larger than λ/10 (the app uses λ/20).

## Chips and regulators

"At most" is the absolute limit of the supply pins. The real current is lower, so a layout that carries it is safe.

| Part | Supply | Current | Also checked | Source |
|---|---|---|---|---|
| ESP32-S3 | 3.0-3.6 V | 355 mA peak (module) | Supply of 500 mA or more | [datasheet][s3] p. 64-66, [WROOM-1][wroom] p. 27-28 |
| ESP32-C6 | 3.0-3.6 V | 354 mA peak | Supply of 500 mA or more | [datasheet][c6] p. 55, 67 |
| ESP32-C3 | 3.0-3.6 V | 335 mA peak | | [datasheet][c3] p. 57 |
| ESP32 | 2.3-3.6 V | 500 mA, the supply it asks for | Supply of 500 mA or more | [datasheet][esp32] p. 19, 51 |
| STM32F405/407 | 1.8-3.6 V | at most 240 mA; VREF+ 1.98 mA, worked out; VBAT 0.011 mA | VREF+: 3 ADCs x 0.5 mA + 2 DACs x 0.24 mA. The 240 mA covers VDD and VDDA, and VREF+ and VBAT come on top. The sheet has no limit for VDDA alone, so there the whole 240 mA counts | [datasheet][f405] Rev 12 p. 81, 93, 136, 142 |
| STM32F103x8/B | 2.0-3.6 V | at most 150 mA; VREF+ 0.44 mA, worked out; VBAT 0.0022 mA | VREF+: 2 ADCs x 0.22 mA. The 150 mA covers VDD and VDDA, with no limit for VDDA alone, so there the whole counts. VREF+ and VBAT come on top | [datasheet][f103] p. 37, 44, 74 |
| STM32F103 | 2.0-3.6 V | at most 150 mA | Other sizes have more ADCs and their own sheets, so VREF+ and VBAT have no figure here | [datasheet][f103] p. 37 |
| STM32G071 | 1.7-3.6 V | at most 100 mA; VBAT 0.00225 mA typical | VDD and VDDA are one pin, and the 100 mA covers only that. VBAT and VREF+ come on top. VREF+ 4 mA: the most its own reference buffer can deliver | [datasheet][g071] p. 55-56, 65, 98 |
| STM32H743 | 1.62-3.6 V | at most 620 mA in all, 100 mA into VDDA, VDD33USB or VDD50USB; VBAT 0.087 mA | The 620 mA covers VDD, VDDA and VDD33USB (note 1 of Table 12). VDD50USB, VREF+ and VBAT come on top. VREF+ 4 mA, as for the STM32H753 | [datasheet][h743] Rev 11 p. 104, 114, 174 |
| STM32H753 | 1.62-3.6 V | at most 620 mA in all, 100 mA into VDDA, VDD33USB or VDD50USB; VBAT 0.087 mA | The 620 mA covers VDD, VDDA and VDD33USB (note 1 of Table 11). VDD50USB, VREF+ and VBAT come on top. VREF+ 4 mA: the most its own reference buffer, made to feed that pin, can deliver | [datasheet][h753] p. 104, 114, 174 |
| LAN8742A | 3.0-3.6 V | 139 mA typical, with the transformer; the maker gives no maximum | The highest row of all modes, counted on each of its supplies | [datasheet][lan8742] p. 103-105 |
| FT4232H | 3.0-3.6 V | VREGIN 150 mA, VPHY and VPLL 60 mA, VCCIO 53 mA worked out | 150 mA is the most its regulator gives; the core typically takes 70 mA. VCCIO: 32 pins x 15 pF x 3.63 V x 30 MHz, its fastest rate. A steady load on an output is not in it | [datasheet][ft4232] v2.6 p. 25-26 |
| TXU0304 | 1.08-5.5 V | at most 68 mA per supply, worked out | 4 channels x (16 + 15 pF) x 5.5 V x 100 MHz, its fastest rate of 200 Mbit/s with a 15 pF load. The 16 pF is typical. A steady load on an output is not in it | [datasheet][txu0304] p. 1, 16 |
| TCAN3414 | 3.0-3.6 V | 60 mA peak, driving a 50 Ω bus | A shorted bus takes 130 mA | [datasheet][tcan3414] p. 4-5 |
| FUSB303B | 2.85-5.5 V | VDD 0.727 mA, VBUS_DET 0.304 mA, both worked out | 15 µA + 2 x 356 µA from the CC pins; 22 V / 72.4 kΩ | [datasheet][fusb303b] p. 7-9 |
| AP22615 | 3.0-5.5 V | limit = 6800 V / RLIM, typical | RLIM 1.94-6.8 kΩ. The most it lets through is counted 25% higher, and at least 250 mA: at 1.94 kΩ the sheet gives 4.2 A at most, and at 6.8 kΩ it gives 0.75 A at least for 1 A typical, but no maximum | [datasheet][ap22615] p. 1, 3-5 |
| IS25LP01GJ | 2.7-3.6 V | 72 mA peak, chip erase | | [datasheet][is25lp01gj] p. 169-170 |
| 93LC66B | 2.5-5.5 V | 2 mA peak, writing | | [datasheet][93lc66] p. 1, 3 |
| AT24CS01 | 1.7-5.5 V | 3 mA peak, writing | | [datasheet][at24cs01] p. 5 |
| INA187 | 2.7-12 V | 1.2 mA, and 0.028 mA into each input | 1.2 mA is with its inputs at -2 V; 0.65 mA at 2.5 V | [datasheet][ina187] p. 3-5 |
| INA228 | 2.7-5.5 V | 1.1 mA, and 0.107 mA into VBUS, worked out | 85 V / 0.8 MΩ | [datasheet][ina228] p. 5-6 |
| TS3A4751 | 1.65-3.6 V | 0.00075 mA (0.75 µA) | | [datasheet][ts3a4751] p. 7 |
| 74LVC06A | 1.65-5.5 V | at most 54 mA, worked out | 6 inputs x 5 mA when held 0.6 V below the supply, plus 6 x 7.2 pF x 5.5 V x 100 MHz. The 7.2 pF is the typical figure of the 3.3 V row, used at 5.5 V. At rest 40 µA. Read in the automotive version's sheet | [datasheet][lvc06] p. 5-6 |
| IIS2MDC | 1.71-3.6 V | 1.13 mA typical | | [datasheet][iis2mdc] p. 10 |
| LSM6DSO32 | 1.71-3.6 V | 0.55 mA typical | | [datasheet][lsm6dso32] p. 28 |
| LPS25HB | 1.7-3.6 V | 0.625 mA typical, worked out | 25 µA at 1 reading a second x 25, its fastest | [datasheet][lps25hb] p. 10 |
| VEML7700 | 2.5-3.6 V | 0.045 mA typical | | [datasheet][veml7700] p. 2 |
| TMP108 | 1.4-3.6 V | 0.082 mA typical | At the fastest bus clock | [datasheet][tmp108] p. 4 |
| TPS62A06 | 2.5-5.5 V | set by its load | Efficiency 0.83 for outputs of 1.8 V or more: the lowest point from 1 mA to 6 A at 1.8 V out, for 2.5 to 5 V in. At 3.3 V out the current passes the 15 mΩ switch longer and the 10 mΩ one shorter, so that loss grows by less than 1.5 times while the output power grows 1.8 times. Lower outputs reach 67%, and the A version is worse at a light load, so neither uses it | [datasheet][tps62a06] p. 4, 12 |
| RP2040 | 1.62-3.63 V | not given | | [datasheet][rp2040] p. 599 |
| ATmega328P | up to 5.5 V | at most 200 mA | | [datasheet][m328] p. 2 |
| MCP73833/4 | 3.75-6 V | 1000 V / R | R 1-20 kΩ, input 1 µF, output 1 µF up to 250 mA, 4.7 µF above | [datasheet][mcp73833] p. 4, 11, 17 |
| MCP73831/2 | 3.75-6 V | 1000 V / R | R 2-67 kΩ, 4.7 µF on both sides | [datasheet][mcp73831] p. 3, 11, 15 |
| TPS7A20 | 1.6-6 V | 300 mA out | 0.145 V dropout, 1 µF on both sides; at the output at most 200 µF and at most 0.1 Ω in series | [datasheet][tps7a20] p. 5 |
| LM1117 | up to 15 V | 800 mA out | 1.2 V dropout, 10 µF at the output, tantalum, with 0.3 to 22 Ω in series, which ceramic capacitors do not have | [datasheet][lm1117] p. 15 |
| AP2112 | 2.5-6 V | 600 mA out | 0.4 V dropout, 1 µF on both sides: its example circuit and "Stable with 1.0 µF", no minimum, so it only asks you to look | [datasheet][ap2112] |
| XC6206 | 1.8-6 V | not used | 1 µF at the output, from the example circuit ([sheet of the XC6206P332MR][xc6206p], p. 2), so it only asks you to look | [Torex datasheet][xc6206] p. 4 |
| NCP718 | 2.5-24 V | not used | 1 µF or more at the output, needed for stability | [datasheet][ncp718] p. 2, 3, 6 |
| TLV1117LV | 2-5.5 V | not used | 1 µF at the output, required for stability, ceramic; p. 14: no electrolytic one | [datasheet][tlv1117lv] p. 4, 13, 14 |
| TPS7B69 | 4-40 V | not used | 2.2 µF at the output, counted as what is left under voltage; at most 100 µF and at most 2 Ω in series | [datasheet][tps7b69] p. 4, 10 |
| DRV8874 | 4.5-37 V | not used | 0.1 µF, ceramic, from VM to ground, besides the large one | [datasheet][drv8874] p. 4, 10 |

Example: a MCP73833 with 12.7 kΩ charges at 1000 / 12.7 = 79 mA.

- **The least and the most a supply gives.** The most adds up every figure, each chip once; a pass needs the most within the limit. The least adds up only known currents of parts whose supplies all lie behind this one, and nothing if there is a second way in: another regulator, battery or power output, a connector whose current is not typed in, or a chip or module that is not in the library and has no current typed in, on the supply itself or behind a part in series (also a relay, an open jumper or less than 10 Ω). A connector on the very net that a regulator makes is taken for an outlet unless its name, pin or net says that it is an input, and a failure then names it. A supply under 0.863 of the voltage (`parts.WEAKER`) behind a diode or another part in series is none, nor is a test point, a pin whose whole name is that of a sense, feedback, enable or power-good pin, or a net with nothing but one chip, its capacitors, resistors to ground and test points. In doubt it is one. A resistor of 10 Ω or more to another net brings in at most the voltage difference over it, with the highest voltage on the board where that net's is unknown; it counts only if taking it off brings the least within the limit. Nothing is sure either behind a regulator whose own input does not lead back to a connector, battery or power output, such as one behind an open jumper. Through a converter it is scaled by the voltages, if both are known, without the loss. A load fails a regulator only if the least is over its limit. Between the two it is open.
- **What a connector can pass at most.** A connector's real current depends on what is plugged in. If a switch with a current limit makes that supply, the limit counts, plus the highest supply voltage over each resistor from there to anything but ground. Capacitors, clamp diodes and resistors to ground, test points and pins that take current by the datasheet add nothing. Any other part might feed it too: then the larger of the limit and 500 mA is only an estimate, and nothing passes on it. Without a switch it is the rating of its contacts, times the number of contacts on that supply. A layout that carries it is safe.

| Connector | Limit | Source |
|---|---|---|
| JST SH | 1000 mA per contact, with AWG 28 wire | [JST SH][jst-sh] p. 1 |

| Transistor | Kind | Gate to source, at most | Pads known | Source |
|---|---|---|---|---|
| AO4407A | P-channel | 25 V | S 1-3, G 4, D 5-8 | [datasheet][ao4407a] p. 1 |
| AO4407C | P-channel | 25 V | S 1-3, G 4, D 5-8 | Datasheet Rev 1.0, linked on [this page][ao4407c], p. 1 |
| AO3400A | N-channel | 12 V | G 1, S 2, D 3 | [datasheet][ao3400a] p. 1 |
| AO3401A | P-channel | 12 V | G 1, S 2, D 3 | [datasheet][ao3401a] p. 1 |
| AGM60P85AP | P-channel | 20 V | | Datasheet VER2.65, linked on [this page][agm60p85ap], Table 1, p. 1 |
| DMP4015SK3 | P-channel | 25 V | | [datasheet][dmp4015] p. 1-2 |

| Zener diode | Highest voltage | Source |
|---|---|---|
| BZX84C12 | 12.7 V | [datasheet][bzx84] p. 2 |
| BZT585B13T | 13.26 V | [datasheet][bzt585] p. 2 |
| MM1Z12 | 12.7 V | [datasheet][mm1z] p. 2 |

- **Transistor against a reversed supply.** Published: [TI SLVA139][slva139] p. 2: its body diode points the way the current normally flows. P-channel in the supply: drain at the input. N-channel in the ground wire: drain at the connector. It passes or fails only if one side reaches a recognised input (a jack, USB, battery or power connector, or a connector on a net named as an input) and nothing on the other side, up to the first converter or regulator, could bring power in: no connector of any kind, battery, test point, hole, pad or jumper, fitted or not. A name can make a side a possible input, but never rules one out. It fails only if the pad numbers are in the table, and nothing in series may already block. A link around the transistor, or a diode that conducts the wrong way, means that it does not protect. A gate that a chip, transistor or connector drives makes it a load switch, which this rule does not cover. A symbol that calls the pads otherwise than the datasheet is a fault by itself.
- **Gate voltage of that transistor.** Published: [onsemi AND90146][and90146] p. 2: a Zener diode clamps the gate if the voltage is too high for it. Formula: input × R(gate to source) / (R(gate to source) + R(gate to ground)). 36 V over 1 MΩ and 100 kΩ: 32.7 V. A Zener diode counts with its highest voltage, and only with a resistor in the gate's path. A voltage in a net's name is not the highest one, so it can fail a gate but not pass it.
- **Capacitance at a regulator's output.** Published in each datasheet above. The sum of all fitted capacitors on the net and behind resistors too small to matter. A figure from an example circuit never fails a board. Electrolytic and tantalum capacitors are told by footprint and value; if neither says, a capacitor counts as ceramic and the result says so.

- **USB-C, 5.1 kΩ ±20% from each CC pin to ground.** Published: [ST AN5225][an5225] p. 10, 19. 4.08 to 6.12 kΩ passes.

## Manufacturers

Limits in `makers.py` were read from each manufacturer's own page on the date noted there. A page can change, so compare before ordering.

[usb20]: https://www.pjrc.com/tmp/usb20.pdf
[usb-vbus]: https://xdevs.com/doc/Standards/USB%203.1/usb_31_030215/ECNs/USB%203.1%20ECN%20VBUS%20Max%20Limit.pdf
[ug483]: https://www.xilinx.com/support/documentation/user_guides/ug483_7Series_PCB.pdf
[ug863]: https://docs.amd.com/r/en-US/ug863-versal-pcb-design/Target-Impedance
[an750]: https://www.intel.com/content/www/us/en/docs/programmable/683155/current/calculating-ztarget.html
[altium-ipc]: https://resources.altium.com/p/ipc-2221-calculator-pcb-trace-current-and-heating
[slva477]: https://www.ti.com/lit/pdf/slva477
[spraar7]: https://www.ti.com/lit/pdf/spraar7
[spracp4]: https://www.ti.com/lit/pdf/spracp4
[slla414]: https://www.ti.com/lit/pdf/slla414
[slla270]: https://www.ti.com/lit/pdf/slla270
[slla272]: https://www.ti.com/lit/pdf/slla272
[sprabi1]: https://www.ti.com/lit/pdf/sprabi1
[snla387]: https://www.ti.com/lit/pdf/snla387
[slyt614]: https://www.ti.com/lit/pdf/slyt614
[snva021]: https://www.ti.com/lit/pdf/snva021
[an2020]: https://www.ti.com/lit/pdf/snva419
[an10798]: https://www.nxp.com/docs/en/application-note/AN10798.pdf
[an4488]: https://www.st.com/resource/en/application_note/an4488-getting-started-with-stm32f4xxxx-mcu-hardware-development-stmicroelectronics.pdf
[an5225]: https://www.st.com/resource/en/application_note/an5225-introduction-to-usb-typec-power-delivery-for-stm32-mcus-and-mpus-stmicroelectronics.pdf
[hw2040]: https://pip-assets.raspberrypi.com/categories/814-rp2040/documents/RP-008279-DS-2-hardware-design-with-rp2040.pdf
[rp2040]: https://pip-assets.raspberrypi.com/categories/814-rp2040/documents/RP-008371-DS-3-rp2040-datasheet.pdf
[jlc]: https://jlcpcb.com/capabilities/pcb-capabilities
[warp]: https://www.eurocircuits.com/warp-twist/
[digikey-ipc]: https://www.digikey.com/en/resources/conversion-calculators/conversion-calculator-pcb-trace-width
[hyper]: https://hyperphysics.gsu.edu/hbase/Tables/rstiv.html
[nusselt]: https://en.wikipedia.org/wiki/Nusselt_number
[fcc]: https://www.law.cornell.edu/cfr/text/47/15.33
[openems]: https://docs.openems.de/en/latest/concepts/mesh.html
[s3]: https://documentation.espressif.com/esp32-s3_datasheet_en.pdf
[c6]: https://documentation.espressif.com/esp32-c6_datasheet_en.pdf
[wroom]: https://documentation.espressif.com/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf
[esp-layout]: https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32s3/pcb-layout-design.html
[c3]: https://www.espressif.com/sites/default/files/documentation/esp32-c3_datasheet_en.pdf
[esp32]: https://www.espressif.com/sites/default/files/documentation/esp32_datasheet_en.pdf
[f405]: https://www.st.com/resource/en/datasheet/stm32f405rg.pdf
[f103]: https://www.st.com/resource/en/datasheet/stm32f103c8.pdf
[g071]: https://www.st.com/resource/en/datasheet/stm32g071cb.pdf
[h743]: https://www.st.com/resource/en/datasheet/stm32h743zi.pdf
[h753]: https://www.st.com/resource/en/datasheet/stm32h753vi.pdf
[lan8742]: https://ww1.microchip.com/downloads/aemDocuments/documents/OTH/ProductDocuments/DataSheets/DS_LAN8742_00001989A.pdf
[ft4232]: https://store.comet.bg/download-file.php?id=19470
[txu0304]: https://www.ti.com/lit/ds/symlink/txu0304.pdf
[tcan3414]: https://www.ti.com/lit/ds/symlink/tcan3414.pdf
[fusb303b]: https://www.onsemi.com/pdf/datasheet/fusb303b-d.pdf
[ap22615]: https://diodes.com/datasheet/download/AP22815_615.pdf
[is25lp01gj]: https://www.issi.com/WW/pdf/25LP-WP01GJ.pdf
[93lc66]: https://ww1.microchip.com/downloads/en/DeviceDoc/21795C.pdf
[at24cs01]: https://ww1.microchip.com/downloads/en/devicedoc/Atmel-8815-SEEPROM-AT24CS01-02-Datasheet.pdf
[ina187]: https://www.ti.com/lit/ds/symlink/ina187.pdf
[ina228]: https://www.ti.com/lit/ds/symlink/ina228-q1.pdf
[ts3a4751]: https://www.ti.com/lit/ds/symlink/ts3a4751.pdf
[lvc06]: https://static.datasheets.com/doc/12547625-nxp-74lvc06abq-q100x-ds.pdf
[iis2mdc]: https://www.st.com/resource/en/datasheet/iis2mdc.pdf
[lsm6dso32]: https://www.st.com/resource/en/datasheet/lsm6dso32.pdf
[lps25hb]: https://www.st.com/resource/en/datasheet/lps25hb.pdf
[veml7700]: https://www.vishay.com/docs/84286/veml7700.pdf
[tmp108]: https://www.ti.com/lit/ds/symlink/tmp108.pdf
[tps62a06]: https://www.ti.com/lit/ds/symlink/tps62a06.pdf
[jst-sh]: https://www.jst-mfg.com/product/pdf/eng/eSH.pdf
[m328]: https://ww1.microchip.com/downloads/en/DeviceDoc/Atmel-7810-Automotive-Microcontrollers-ATmega328P_Datasheet.pdf
[mcp73833]: https://ww1.microchip.com/downloads/en/DeviceDoc/22005b.pdf
[mcp73831]: https://ww1.microchip.com/downloads/en/DeviceDoc/20001984g.pdf
[tps7a20]: https://www.ti.com/lit/gpn/TPS7A20
[lm1117]: https://www.ti.com/lit/gpn/lm1117
[ap2112]: https://www.diodes.com/assets/Datasheets/AP2112.pdf
[kicad-chain]: https://github.com/KiCad/kicad-source-mirror/blob/10.0/pcbnew/board.h
[de104]: https://www.isola-group.com/wp-content/uploads/data-sheets/de104.pdf
[ipc-range]: https://circuitcalculator.com/wordpress/2006/01/31/pcb-trace-width-calculator/
[hyper-k]: https://hyperphysics.gsu.edu/hbase/Tables/thrcn.html
[slva959]: https://www.ti.com/lit/pdf/slva959
[slva139]: https://www.ti.com/lit/pdf/slva139
[and90146]: https://www.onsemi.com/pub/collateral/and90146-d.pdf
[xc6206]: https://www.mikrocontroller.net/attachment/361364/XC6206.pdf
[xc6206p]: https://www.lcsc.com/product-detail/C5148692.html
[ncp718]: https://www.onsemi.com/download/data-sheet/pdf/ncp718-d.pdf
[tlv1117lv]: https://www.ti.com/lit/ds/symlink/tlv1117lv.pdf
[tps7b69]: https://www.ti.com/lit/ds/symlink/tps7b69-q1.pdf
[drv8874]: https://www.ti.com/lit/ds/symlink/drv8874.pdf
[ao4407a]: https://www.aosmd.com/sites/default/files/res/datasheets/AO4407A.pdf
[ao4407c]: https://jlcpcb.com/partdetail/C469397
[ao3400a]: https://www.aosmd.com/sites/default/files/res/datasheets/AO3400A.pdf
[ao3401a]: https://www.aosmd.com/sites/default/files/res/datasheets/AO3401A.pdf
[agm60p85ap]: https://jlcpcb.com/partdetail/C17701049
[dmp4015]: https://www.diodes.com/assets/Datasheets/DMP4015SK3.pdf
[bzx84]: https://www.diodes.com/assets/Datasheets/ds18001.pdf
[bzt585]: https://www.diodes.com/assets/Datasheets/BZT585BxVxT.pdf
[mm1z]: https://mm.digikey.com/Volume0/opasdata/d220001/medias/docus/6778/5399_MM1Z18%20SOD-123.PDF
