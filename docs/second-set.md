# Second set: 27 new boards, 2026-12-25

None was used to build or tune Gerber Gate. Sources, commits and licences: `study/second_set.txt`. Get them with `study/fetch.py`, run `study/score.py`, count verdicts with `study/tally2.py`. The board files are not in this repository.

**The figures here are from before gaps 14, 18 to 24 and 26 were fixed. Now: 542 errors and warnings, 31 real, none known to be false (`fixes.md`).**

| Errors and warnings | Original kicad-happy | Gerber Gate |
|---|---|---|
| 27 boards | 1936 | 1079 (44% fewer) |
| without OpenFC-Lite, the noisiest | 1634 | 798 (51% fewer) |

Of the 1079: **29 real, 34 false, 1014 judgement (true or arguable, but harmless or repeated), 2 not settled.** Meanings as in `judged.md`.
The small rules were judged one by one. The 1014 were judged by group and not each measured. A false alarm may still hide among them.
Dropped findings were compared one by one for unrouted nets, capacitors and pull-ups: no real one was lost. The 625 dropped plane-gap and ground-via findings (GP-001, RP-001) were not checked one by one.

## Real

| Board | Finding | Evidence |
|---|---|---|
| sf-adc | net A0 is not fully connected | KiCad DRC: 1 unconnected |
| stm32dev | USB shield pads not joined to each other or to ground | KiCad DRC: 3 unconnected |
| pedal | STM32H7 BOOT0 connects to nothing | netlist: the label BOOT_FLASH exists once; KiCad ERC: pin not driven. ST's own text (AN4938 section 5.2) not read |
| espatx | TPS2116 has no capacitor on either input (2) | netlist; TI SLVSFG1A: 1 µF is enough in most cases, placed close to the device |
| echoguard | 8 EEPROMs without their own supply capacitor | nearest is 11 to 17 mm away on the 3 measured. No Microchip figure found |
| dmxio U1, gem D12 and U1, gnssclock U13, stmlora U2, sf-redboard U7 | no supply capacitor near | nearest: 21, 53, 13, 15, 21 and 16 mm. Datasheets not opened |
| diva, gnssclock, mitayi, orbit, rpmicro, openfc | no ESD part on the USB data lines | netlist: the lines go only to series resistors, test points, a second connector or the chip |
| gem | Q2 and Q4 (4 findings): schematic says AOSP21321, layout says AO4435 and IRF7416 | both files |

## False

| Rule | Count | Why |
|---|---|---|
| RS-001 | 7 | espatx, reflow, ups: signal names read as supplies, or fed through a part. KiCad ERC reports none |
| XV-001 | 6 | SparkFun logos reported as missing from the board |
| PU-001 | 5 | espatx U104 MODE is tied by a 0 Ω link; orbit and stm32dev BOOT0 go to a selector switch; sf-redboard IRQ has R14; tokay CE takes a timing capacitor (UMW AP1511 datasheet) |
| VM-001 | 4 | openfc: connectors taken for 10 V and 4.5 V chips |
| DC-002 | 4 | openfc U8, U13, U14 are connectors; solarmesh U10 is a diode |
| CK-003 | 4 | a clock blamed on the connector it is meant to reach (gap 14) |
| PM-002 | 3 | mitayi: half-hole edge pads, meant to be there |
| GP-005 | 1 | dmxio: the second ground is isolated on purpose |

Not settled: analog UC-003 (2). It uses the STM32G431's built-in USB-C resistors. Those work without power only if the DBCC pins (PA9, PA10) are wired to the CC pins, and here they are not. Whether the board starts from a C-to-C cable was not proven.

## Missed

- **openfc: a 1.0 mm +3.3V track runs through a 0.6 mm locating hole of the USB connector**, and pads of J15 and J28 overlap the two holes. KiCad DRC reports it (hole clearance 0.0 mm); measured in the file: the track covers the hole. At the time Gerber Gate had no such check. Fixed since, with the next line: gap 18 in `fixes.md`.
- Also only in KiCad's DRC: moco 40 pairs of holes 0.20 mm apart (own limit 0.25) and 18 thin pad rings; pedal 10 vias under its own ring limit; sf-dvi 58 vias and 10 hole clearances; sf-redboard a hole in the antenna keep-out.
- This set has no planted faults, so other misses are unknown.

## By board

| Board | All | Real | False | Judgement | Not settled |
|---|---|---|---|---|---|
| analog | 53 | 0 | 1 | 50 | 2 |
| diva | 19 | 1 | 0 | 18 | 0 |
| dmxio | 20 | 1 | 1 | 18 | 0 |
| doorbell | 37 | 0 | 0 | 37 | 0 |
| echoguard | 78 | 8 | 2 | 68 | 0 |
| espatx | 35 | 2 | 6 | 27 | 0 |
| gem | 25 | 6 | 0 | 19 | 0 |
| gnssclock | 24 | 2 | 0 | 22 | 0 |
| mitayi | 32 | 1 | 3 | 28 | 0 |
| moco | 62 | 0 | 0 | 62 | 0 |
| openfc | 281 | 1 | 7 | 273 | 0 |
| orbit | 14 | 1 | 2 | 11 | 0 |
| pedal | 18 | 1 | 0 | 17 | 0 |
| prismo | 15 | 0 | 0 | 15 | 0 |
| reflow | 21 | 0 | 1 | 20 | 0 |
| rpmicro | 46 | 1 | 0 | 45 | 0 |
| sf-adc | 18 | 1 | 1 | 16 | 0 |
| sf-diode | 28 | 0 | 1 | 27 | 0 |
| sf-dvi | 16 | 0 | 1 | 15 | 0 |
| sf-redboard | 95 | 1 | 2 | 92 | 0 |
| sf-rfid | 16 | 0 | 1 | 15 | 0 |
| sf-veml | 5 | 0 | 1 | 4 | 0 |
| solarmesh | 7 | 0 | 1 | 6 | 0 |
| stm32dev | 9 | 1 | 1 | 7 | 0 |
| stmlora | 36 | 1 | 0 | 35 | 0 |
| tokay | 42 | 0 | 1 | 41 | 0 |
| ups | 27 | 0 | 1 | 26 | 0 |

## Sources

Orbit's BOOT0 switch K3-1270L-F1 has its common contact at the end, not in the middle (circuit diagram in its datasheet, https://www.lcsc.com/datasheet/C145858.pdf), so that alarm was false, if pin 3 is that end. TPS2116: https://ti.com/lit/gpn/tps2116. AP1511B timing pin: search result for the UMW datasheet. STM32G431 USB-C pins: ST community answers and https://www.st.com/resource/en/application_note/an5225-usb-typec-and-power-delivery-technology-stmicroelectronics.pdf. All read from search results, not the full documents.
