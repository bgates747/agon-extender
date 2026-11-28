# Missing structured FLASH completion

The exact FLASH MOSlet binary used in the failed rollback corrupts the
eZ80's saved frame pointer in its updater unlock check. A corrupted
pointer can let FLASH send the image and then prevent it from reporting
the result. The first run did not capture the value that was written or
the later execution path. Fix the confirmed defect before the next run
and record enough progress to distinguish a missing VDP reply from a
failed relay.

## Offline findings

1. **The tenth screen read overwrites the saved IX register.** In
   `agon-flash/src/main.c`, `vdp_ota_present` allocates a nine-byte
   array and runs the loop ten times. The linked instructions in the
   pinned 26,558-byte MOSlet place the array at `IX-9` and write offsets
   `IX-9` through `IX+0`. The toolchain frame setup saves the caller's
   IX at offset zero. The helper then restores the overwritten value.
   The caller `update_vdp` uses that register for stack locals before
   sending the image and to recover its stack on return. Its caller
   publishes the terminal result only after that return. The defect
   was inherited from stock FLASH source. The observed stock success
   does not settle what the saved frame pointer contained in either run.
2. **The two deadlines start at different events.** The Pi waits
   125 seconds from confirmation. The MOSlet can wait another 110
   seconds for an ESP32 terminal packet after it has sent the stream.
   Any transfer taking over 15 seconds can make the MOSlet's diagnostic
   timeout arrive after the Pi's deadline. In the later successful
   stock cycle, about 24 seconds elapsed from write intent to the console
   checksum and reboot witness for each image. This is an end-to-end
   interval. The exact structured transfer duration is unknown.
3. **The saved result stops at the input CRC.** The Pi saw the matching
   pre-write CRC and sent confirmation. Later the P4 still exposed the
   same pre-write record. The production banner after manual reset
   supports a completed write. The logs do not identify whether the
   ESP32 sent its `B4` or `C4`, whether the MOSlet handled it, or whether
   the P4 received a terminal record. The candidate-to-production
   return had no passive console capture after confirmation. The
   existing eight runner status tests and the retained MOSlet and P4
   host shims passed. They exercise tagged replies and record padding
   after the sender is already running. They never execute the full
   screen-based unlock and write path.

The retained disassembly and byte checks are under
`agents/bench-026/runtime-proof-r02/structured-result-investigation-r01/`.
The raw image SHA-256 is
`fa03aa8d46f28783fe29ff704a826f35267d3b6a84c9cb1e2d223d59559b2c62`.
The linked check records the frame helper at `0xB5673`, the instruction
that computes the array's address at `0xB1F8F`, the ten-iteration limit
at `0xB1FC5`, the write at `0xB1FF0`, and the restore of IX at `0xB2021`.

## Proposed fix

1. **Extender, FLASH MOSlet.** Send the existing unlock command on the
   controlled path, then require the tagged `A1/23` acknowledgement
   before sending the image. The VDPlet receiver already refuses to arm
   while locked and binds the acknowledgement to the exact expected
   incoming size. This removes the screen read from that path. For
   the legacy path in the utility source, bound the screen loop to the
   nine array elements. Keep the commissioned stock FLASH binary as the
   fallback for firmware that lacks the structured protocol.
2. **Extender, Pi and MOSlet.** Bound the confirmation-to-send phase
   and the terminal wait coherently. Retain the attempt ID, the arm
   result, the point where the sender returned, and the terminal result
   or relay error. Use a bounded passive console capture for the
   qualification run as an independent witness of the checksum and
   reboot. An explicit receiver error or missing structured result must
   remain visible in the run record.
3. **Test the complete command path.** Offline, test that failed unlock
   or refused arm prevents the write, that a terminal packet received
   during or after the stream produces one matching P4 record, and
   that lost replies stop with a useful stage description. Check the
   linked build for the corrected legacy bounds. Then on Olimex,
   exercise a single controlled candidate-to-production restore and
   require both the structured result and the commissioned independent
   installed-image proof. Restore P4 and verify MOS. Keep production
   EMOS unchanged. Keep the reservation through review of the result.

The scheduler assigned Extender the priority position immediately after
FSIM. Smith approved the FLASH and runner fixes on November 28, 2026, with
a draft upstream PR limited to the legacy bounds fix. Run one structured
rollback qualification after FSIM checks in. Leave production EMOS
installed. Retain the reservation until Smith reviews the result.

## Qualification result, 2026-11-28

One complete run passed with Pi runner `d4b29c10` and FLASH fork
`295a929`. The runner verified the candidate's installed app0 image by
runtime SHA-256 and collected a passing MOSlet smoke report. The corrected
FLASH MOSlet armed the updater and delivered the matching structured
completion to the Pi through the P4 relay 19.5 seconds after the runner
recorded write intent. The report named app1, indicated reboot, and returned
receiver error zero. The passive console also captured the updater's arm
acknowledgement and checksum success. The two fixes were tested together.

The compact USB selector and target MD5 check matched all 1,117,392 bytes
of production VDPlet v0.1.4-alpha on app1. Production P4 was restored and
verified. Production EMOS was untouched. The joined worker left a working
MOS prompt, idle transfers, and free serial ports. It reused both firmware
files on the card and staged 29,141 bytes of MOSlet and fixture data over
UART. The reservation remains active for Smith's review.

The run evidence is under
`agents/bench-026/runtime-proof-r02/structured-retry-r01/evidence/`.
The [upstream PR](https://github.com/AgonPlatform/agon-flash/pull/4)
contains the legacy bounds correction alone and is ready for review.
Smith approved publishing the [FLASH fork correction](https://github.com/bgates747/agon-flash/commit/295a929328f81a55e99bbdf7a6b48fb46495efc5)
and promoting the corrected runner and instructions to the shared checkout.
