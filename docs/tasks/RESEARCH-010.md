# RESEARCH-010 — Direct P4 access to the Agon SD card

Investigate whether a switched SD socket interposer could let the ESP32-P4
stage inputs and retrieve reports directly from the Agon microSD card. EMOS
would hand over the card for each transfer session and resume ordinary local
file access afterward. This could avoid moving bulk file data through the eZ80
or removing the card by hand.

**Status:** Parked at Smith's direction on November 28, 2026. The
[current SPI harness experiment](HW-004.md) proceeds as planned. This entry
records a future investigation. Resume on Smith's direction.

## Work

- RESEARCH-010-001 [ ] Trace the AgonLight2 card signals and available P4
  hardware SPI resources. Assess a reversible interposer that connects the
  card to one controller at a time, defaults to the eZ80 for normal boot,
  and isolates bus drivers across reset and unequal power states.

- RESEARCH-010-002 [ ] Define the ownership handoff. EMOS closes files,
  flushes writes, waits for the card to become idle, and unmounts before
  the switch grants the card to the P4. The P4 mounts the card, performs
  file operations, flushes and unmounts, and returns ownership before EMOS
  remounts. Identify how both processors prevent stale filesystem state,
  simultaneous mounts, and access during an interrupted handoff.

- RESEARCH-010-003 [ ] Compare the interposer with manual offboard transfers
  and the current SPI payload design. Estimate staging and collection cost
  including both handoffs. Propose a spare-card test for ordinary staging,
  collection, reset during ownership, interrupted writes, and normal Agon
  boot without the P4. Return findings before building or wiring a prototype.

Permanent P4 ownership and a remote EMOS storage backend are outside this
investigation. The [current harness drawing](../../hardware/designs/light2-p4pc-harness-spi/wiring-diagram.svg)
shows the eZ80 as SPI controller and the P4 as peripheral. It does not expose
the mainboard card's PB4 select.

## References

- [Olimex AgonLight2 Rev B schematic](https://github.com/OLIMEX/AgonLight2/blob/b7f2a21c282813efd8cdf26573eb5126876432a8/HARDWARE/AgonLight2_Rev_B/AgonLight2_Rev_B.pdf)
- [ESP32-P4 SD SPI host driver](https://docs.espressif.com/projects/esp-idf/en/stable/esp32p4/api-reference/peripherals/sdspi_host.html)
- [FatFs application notes](https://elm-chan.org/fsw/ff/doc/appnote.html)
