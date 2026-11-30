# Light 2 to P4-PC SPI harness drawing

The [SPI planning drawing](wiring-diagram.svg) shows the candidate leads from
the existing Agon breadboard to P4-PC EXT1. Within each bank, the leads
keep the same physical top-to-bottom order at both ends. The
[hardware SPI task](../../../docs/tasks/HW-004.md) records the remap. The
[PARLIO drawing](../light2-p4pc-parlio/README.md) records the existing harness.

## Reading the drawing

- Use board-side pin numbers. The P4-PC EXT1 columns start with pins 1 and 2
  at the top (LAN/HDMI end) and end with pins 19 and 20 at the bottom (USB-A
  end). Each connected P4 contact and its lead match the original
  Agon-to-breadboard jumper colour. Open contacts are neutral.
- The Agon columns run from high to low pin numbers. Each Agon pin colour
  identifies its jumper to the breadboard. Open circles mark the terminals
  where an onward lead starts. UART directions are named at each endpoint.
  Agon pin 25 is PB2/SS (schematic `GPIO_CS`) and pin 28 is `CLKOUT`.
- The four UART leads (PC0–PC3) keep their 15 kΩ pull-ups. These hold RX
  at idle and CTS inactive while the far-end driver is high impedance.
  READY_N (PD4) keeps its 10 kΩ pull-up so an open-drain release means
  not ready. Move the 10 kΩ pull-up from PD7 to PB5 (P4_CS_N) to keep
  the SPI peripheral deselected until the eZ80 drives select.
  All six pull-ups use Agon pin 34 (+3.3 V). Remove the spare pulls on
  PC4–PC7 and PD5.
- SCK and MOSI are driven by the eZ80 during transfers. Shared MISO already
  has a pull-up on the AgonLight2 Rev B through RM1. The breadboard adds
  no pulls on these three signals.

## Candidate lead assignments

| Agon GPIO header contact | Signal at P4 | P4-PC EXT1 contact | Breadboard-to-P4 lead |
| ---: | --- | ---: | --- |
| 33 / GND | Ground | 3 | Black |
| 32 / PB7 | MOSI | 8 / GPIO14 | Brown |
| 31 / PB3 | SCK | 9 / GPIO15 | Purple |
| 26 / PB5 | P4_CS_N | 10 / GPIO16 | Yellow |
| 27 / PB6 | MISO | 11 / GPIO17 | White |
| 19 / PC2 / UART RTS | UART CTS | 13 / GPIO19 | Orange |
| 20 / PC3 / UART CTS | UART RTS | 14 / GPIO20 | Purple |
| 17 / PC0 / UART TX | UART RX | 15 / GPIO32 | Yellow |
| 18 / PC1 / UART RX | UART TX | 16 / GPIO33 | Grey |
| 13 / PD4 | READY_N | 19 / GPIO47 | Blue |

EXT1 pin 12 (GPIO18) is now a local connection to U1 for `MISO_ARM_N`.
It has no onward lead to the Agon.

Reuse the breadboard landings for PB3, PB6 and PB7 if they are already present.
They carry the same signals as UEXT 9, 7 and 8 respectively. UART CTS, UART RTS
and ground stay at their existing P4 contacts. UART RX moves from GPIO17 to
GPIO32 and UART TX from GPIO18 to GPIO33. The candidate P4 firmware must use
these UART and SPI assignments. The Agon terminals and the separate positive
supply rails stay as drawn.

The isolation blocks show where each SPI signal needs protection. The MISO
gate must release the shared microSD data line when the P4 is deselected,
unpowered or reset. READY_N needs isolated open-drain operation. The detail
panel includes a P4-side CS pull-up after the isolation stage. The removed
PD5 10 kΩ resistor can be reused here. Keep the P4 GPIO20 and GPIO32 sensing
links open. GPIO47 belongs to the P4's LDO4 I/O bank. The P4 must enable and
retain LDO4 at 3.3 V for READY_N even if its own SD card is absent. Rev C routes
GPIO47 to EXT1 pin 19, and the P4-PC profile uses GPIO39–44 for its four-bit
SDMMC interface. The exact isolation circuit, compatible firmware pin map
and bench continuity remain to be verified before powering the candidate.

### MISO gate detail

The separate U1 panel shows the SN74LV125AN with the notch up, viewed from
the component side. P4 EXT1 pin 11 feeds U1 pin 2 through `P4_MISO`.
U1 pin 3 goes to Agon GPIO1 pin 27 through `AGON_SD_MISO`. The proposed
supply is P4 EXT1 pin 1, with a 100 nF bypass capacitor across U1 power
and common ground. Unused channels 3 and 4 are disabled and their data
inputs are tied to ground.

U1 channel 2 passes `P4_CS_IN_N` from after the CS isolator to
`MISO_OE_N` when GPIO18 drives `MISO_ARM_N` low. All three signals have
10 kΩ pull-ups to the P4 3.3 V rail. R1 disables channel 2 when GPIO18
releases during reset. R2 disables channel 1 while the channel 2 output
is high impedance. R3 holds chip select inactive when the CS isolator
releases its output. GPIO18 is in the same I/O bank as GPIO16 and does
not depend on LDO4. U1's Ioff specification applies when the P4 rail is off.

The candidate firmware must keep GPIO18 released or high until SPI is
configured and armed. Qualify this behavior for the bench reset paths and
both power-up orders before use.
[TI pinout and supply recommendations](https://www.ti.com/lit/ds/symlink/sn74lv125a.pdf) ·
[P4 GPIO reset states](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32p4/schematic-checklist-esp32p4.html#gpio).

## Sources and regeneration

The [legacy SVG](../light2-harness-r01/legacy-evidence/wiring-diagram.svg)
supplies the Agon jumper colours. Agon GPIO1 pin names follow the Olimex
AgonLight2 Rev B schematic. P4-PC labels and orientation follow the
Olimex Rev C schematic and top silkscreen indexed in the
[manufacturer reference record](../../../docs/hardware/esp32-p4-pc/README.md).

From the repository root, regenerate the SVG with

```bash
.venv/bin/python hardware/designs/light2-p4pc-harness-spi/export_diagram.py
```
