# BENCH-026 — Eliminate redundant Olimex serial file transfers

Routine tests should spend their time running the fixture. The audit will show
which operations move whole files, why each needs the bytes, and where metadata
or an existing receipt can replace a transfer. It covers both the slow SD path
and the intermittent mainboard USB programmer path.

**Status:** the serial transfer audit, compact USB verification and structured
VDPlet rollback passed. The [findings](BENCH-026/FINDINGS.md) preserve the
original transfer costs. The [structured rollback result](BENCH-026/STRUCTURED-RESULT.md)
records the qualified MOSlet and temporary P4 combination.

## Scope and review boundary

- Audit the commissioned Olimex guide, authoring and recovery procedures, the
  sparse checkout, linked maintained tools, and the scripts those entry points
  actually call. Include active job-local launchers and adapters discoverable
  from current bench packets. Record file-by-file coverage, including helpers
  that move no file, and identify older routes that still appear in instructions
  or can be selected. Retained historical logs and old scripts supply evidence
  where they explain a current route or documented fallback.
- Trace both directions over Pi5-to-mainboard and Pi5-to-P4 USB serial, the
  P4-to-eZ80 UART carrier, and the Agon eZ80-to-mainboard-VDP UART used by
  FLASH. Trace HTTP and other legs where they explain where a UART payload
  goes. Distinguish file bytes from keyboard commands, serial observations,
  reset control, and protocol metadata. Include firmware writes, programmer
  reads and backups, SD staging and collection, installed-tool checks, and
  verification, recovery and restore paths.
- For every file transfer, name the caller, source, destination, physical
  carrier, byte count or bound, frequency, expected cost, why it exists, and
  what fails if it is removed. Decide whether to keep, reuse, reduce to
  metadata, or require a documented diagnostic or qualification reason. Mark
  uncertain costs and undocumented custom callers explicitly.
- Preserve the Author's current rule. A standard SD image gets a one-time
  byte comparison upon initial deployment with a published receipt. Routine
  jobs reuse it. A test-image SD transfer uses FLASH's on-card CRC and may
  send metadata back. Assess after-write verification independently so the
  audit can identify a small reply that retains the actual write proof.
- Use source, package dependencies and retained evidence only. The audit
  changes no bench procedure, hardware, file on the card, runner, firmware,
  or custody. Return findings and proposed changes for Smith to review.

## Work

- BENCH-026-001 [x] Freeze the exact live and published references and enumerate
  entry points across maintained procedures and current commissioning packets.

- BENCH-026-002 [x] Trace and justify the SD, native UART and USB serial
  payloads. Verify representative sizes and costs with saved records.

- BENCH-026-003 [x] Cross-check every route against procedure, implementation,
  and evidence. Evaluate compact verification for USB and expose duplicates,
  hidden polling or downloads, and paths that cannot yet be justified.

- BENCH-026-004 [x] Publish the coverage and transfer ledger, list decisions
  and recommended order, and identify gaps without changing the bench.

## Results

The audit covered all 45 paths in the live commissioned sparse checkout,
the published observer correction, linked maintained and fallback procedures,
and discoverable current or recently executed job-local launchers.
The [coverage inventory](BENCH-026/COVERAGE.md) records exact revisions,
the sweep window and the limits on unauditable private or archived variants.

- [USB serial](BENCH-026/USB-SERIAL.md) covers both programmers, console/reset
  traffic, incident reads and available flash digest proof.
- [SD UART](BENCH-026/SD-UART.md) covers input/output files, repeated reads
  of resident tools, exceptions and measured carrier costs.
- [Onboard Agon UART](BENCH-026/ONBOARD-UART.md) covers FLASH's actual app
  stream, local verification and measured comparisons.

The findings recommend replacing the routine mainboard USB application dump
with an ESP32-computed digest, preserving image range, actual boot selection
and fresh MOS evidence. This saves the bulk transfer and retains the ROM SYNC
dependency. A stock-compatible in-service proof would be a separate change.
The initial audit ended at findings. See the authorized implementation below.
The task contract was published at
`9313e48c39cc057ed6825a34c7268ef61e8b2a76`.

## Authorized implementation — November 27, 2026

Smith directed removal of unnecessary whole-file transfers from the standard
runner and bench procedures, across every UART path and both USB programming
links. Keep small programmer transactions that establish identity, layout,
selection or an independently verified write. Keep transfers needed to put new
bytes on a device, retrieve original results, commission a standard SD copy
once, or preserve otherwise unavailable evidence with a stated purpose.

- BENCH-026-005 [x] Replace ordinary full mainboard USB application readback with
  an ESP32-computed digest of the exact selected application range. Keep small
  layout and selector reads, exact host source pin, and fresh MOS after restart.
  Preserve existing admitted receipts and verification-only recovery. Keep full
  byte reads for explicit diagnostics. Never fall back to a dump automatically.
- BENCH-026-006 [x] Reuse commissioned SD tool identities and existing standard
  image receipts. Use metadata during normal phases, retain the small startup
  check, and keep FLASH's on-card CRC for candidate transfer verification.
- BENCH-026-007 [x] Remove redundant EMOS and P4 full-image verification transfers
  where actual written bytes can be checked locally with equivalent scope.
  Keep necessary writes, bounded metadata and required result collection.
- BENCH-026-008 [x] Align current procedures, commissioning and host-only tests.
  Record the proof retained in each route, review compatibility with existing
  evidence, and verify that success, mismatch and failure paths avoid bulk
  read fallback. Hardware qualification and live checkout changes require a
  coordinated operator window and a separate test disposition.


### Implemented and checked offline

The implementation contract was published at
`29d6fc761731369ed1fe8cc331a8bc4f08eb9870`. The
[bench procedure](../operations/olimex-bench/README.md),
[authoring guide](../operations/olimex-bench/AUTHORING.md) and
[SD firmware and tool receipts](../../production/olimex-sd-firmware.json)
describe the resulting duties and evidence.

| Phase | Bytes or proof now used | Bulk transfer removed |
| --- | --- | --- |
| Mainboard FLASH verification | The USB programmer keeps the board/slot checks, 12,288 B of layout and selector data and the ESP32's 16-byte digest for the exact installed range. | Mainboard application-sized read after each FLASH. |
| SD staging and collection | The Pi checks resident tool metadata against published identity receipts, reads bounded startup bytes at the relevant boundaries, and uploads only new fixture and firmware inputs. FLASH compares the candidate input CRC on the Agon. | Repeated SD listener and updater binary downloads. Existing verified standards can serve as candidate or restore without upload. |
| Extender P4 app verification | esptool's ESP32-P4-computed write digest for the padded extent, retained with the writer log and fresh MOS. An admitted retry checks the entry application by digest. | Separate full P4-app read after writing or to establish a pinned retry entry. |
| EMOS ROM verification | File size and FLASH's input CRC before confirmation. FLASH checks the actual written 128 KiB locally, then the Pi proves fresh MOS. | Generated SAVE/EXEC upload and full installed-ROM download. |

A matched VDPL-054 install and restore avoid 2,235,680 application bytes over
the mainboard USB link. An ordinary one-arm run avoids another 135,756 B of
repeated resident tool downloads over SD UART, excluding any avoided standard
image upload. These are payload counts from retained evidence. The revised
elapsed time has yet to be measured.

Host checks included the standard Olimex and bench test suites, exact
VDPL-054 baseline and candidate manifest preflight, and the retained v0.1.4-alpha
promotion manifest preflight. The compact mainboard proof also passed against
the original saved app1 candidate and app0 restore bytes, table and selector,
using their archived bytes to supply the simulated device response. The
current P4 writer parser accepted the retained INTEG-019 P4 write logs.
Existing raw and padded receipts remain readable. Frozen job adapters that
explicitly consume a raw dump keep their original revision. Future adapters
consume the compact receipt via the maintained verifier.

The programmer's initial ROM sync remains required. Full original reports,
first-deployment SD comparison and explicitly scoped diagnostics, backups
and recovery reads remain available. No durable production EMOS ROM copy on
the Agon SD card is currently commissioned. EMOS jobs still stage their
required ROM inputs. No new firmware build is needed for these runner changes.

- BENCH-026-009 [ ] Under a fresh lease, qualify the compact proofs using
  approved jobs for each affected component. Capture actual ESP32 replies,
  the P4 writer log, the FLASH MOS transcript and verified handback. Measure
  staging and verification separately. Refresh the shared checkout between
  operators after qualification. No bench session was used for the offline
  work.

### Mainboard qualification — November 27, 2026

Runner `38c1c37c973dc758a6f864bb095f2cc749a42a09` passed a complete
mainboard-only cycle with the VDPL-054 scanline fixture in a fresh namespace.
Agon Flash installed 1,118,336 bytes on app1 and restored production
VDPlet v0.1.4-alpha, 1,117,392 bytes, on app0. Both USB verifications matched
the ESP32's digest using the retained table and selector metadata. Neither
downloaded the application. The fixture passed and returned its 63-byte
report over UART. Handback proved fresh MOS, idle transfers and closed
serial handles. Local evidence is under
`agents/bench-026/compact-vdp-r01/evidence/`. The scheduler and the waiting
operator received the exact qualified mainboard runner and procedure before
check-in. The shared checkout stays pinned while P4 and EMOS write
qualification remains pending.

### Current mainboard USB audit — November 28, 2026

[Mainboard USB dependencies](BENCH-026/MAINBOARD-USB-REVIEW.md) inventories
the live checksum-only runner and its remaining USB uses, including legacy
entry points and replacement options. Findings are ready for Smith’s review.

### Mainboard USB review decisions

- **Item 1 — Installed VDP proof. Accepted November 28, 2026.** For VDP
  firmware we control, plan a read-only runtime query returning a fresh
  checksum over the exact installed flash range, the configured boot slot,
  and the running slot through EMOS and P4. Cover both candidate and
  production return builds. Keep Agon FLASH as the writer. For unmodified
  stock firmware, use the compact USB target checksum only when fresh proof
  is needed. Reuse verified receipts for unchanged firmware. Full USB
  binary readback remains prohibited. Implementation is deferred.

- **Item 2 — FLASH VDP status. Accepted November 28, 2026.** For builds
  and tools we control, plan command-correlated structured FLASH status
  through EMOS and P4. Preserve the on-card CRC and confirmation gate
  before the write, and the updater result and reboot announcement
  afterward. Item 1 remains the separate installed-image and running-slot
  proof. Keep passive mainboard USB observation for stock FLASH.
  Implementation is deferred.

- **Item 3 — FLASH MOS status. Amended November 28, 2026.** Preserve the
  pre-write input CRC and confirmation gate through the foreground
  MOSlet and P4. The RAM-linked FLASH writer reports the programmed ROM
  CRC over passive mainboard USB before the Pi resets Agon and proves
  fresh MOS. Keep the existing passive observer for stock FLASH.

- **Item 4 — MOS readiness and handback. Retained November 28, 2026.**
  Keep the current command-correlated passive USB witness. Older passive
  openers and prompt parsers caused stops, but the reviewed evidence does
  not attribute the recent handback failures to the current witness.
  Keyboard admission and an application still owning the console are
  distinct failures. Keep the SD listener witness as a diagnostic option
  when idle MOS is independently established.

- **Item 5 — Fixture observation. Accepted November 28, 2026.**
  Keep mainboard USB for command confirmation and native diagnostics.
  When a report proves the outcome of that exact run, use it for the
  pass/fail verdict without requiring a redundant console marker.
  Preserve command and MOS return evidence. Implementation is deferred.

- **Item 6 — Mainboard reset. Accepted November 28, 2026.**
  Keep the commissioned USB RTS pulse and paired-reset hold. The Pi GPIO17
  transistor was originally used for remote reset independent of the P4
  and was verified during DEMO-001. The current runner and the browser
  reset bridge both use RTS. Smith reported removing the redundant
  GPIO/transistor wiring on November 28. The commissioned reset path remains
  USB RTS. This review found no evidence linking the transistor circuit to
  the observed failures.

- **Item 7 — Host preflight, port admission and evidence reads. Retained
  November 28, 2026.** Keep the Pi-local tool version, USB adapter identity,
  port occupancy and saved receipt checks. They open no serial ports and
  send no data to the mainboard.

- BENCH-026-010 [x] Review the [implementation plan for items 1, 2, 3 and 5](BENCH-026/IMPLEMENTATION-PLAN.md).
  Smith approved offline work and a compact USB checksum for the first
  rollback to the current production image on November 28, 2026.

- BENCH-026-011 [x] Implement and check the runtime VDP proof offline,
  including VDPlet's receiver, the Extender relay and the Pi verifier.

- BENCH-026-012 [x] Implement and check structured FLASH VDP and MOS
  status offline, including the written-ROM CRC before reset.

- BENCH-026-013 [x] Implement and check report-based fixture verdicts
  offline, with attempt binding and compatible legacy observers.

- BENCH-026-014 [x] Reserve priority immediately after Nurples, keeping
  the remaining FIFO order. Prepare the exact candidate, rollback and test
  packet and stop for review before hardware access.

### On-demand MOSlet qualification

Smith approved an on-demand MOSlet, the unchanged production EMOS, and
passive USB capture of the actual written-ROM CRC before reset. The
amended contract is published at `9e1270ca1e06cee3aa59851eb3072d9a10f8f80b`.
The [relay contract](BENCH-026/RELAY.md) describes the reused production
gateway and the passive USB line. The first physical packet now has
no EMOS write phases. The original [offline qualification record](BENCH-026/OFFLINE-RESULTS.md)
retains the superseded firmware packet and the separate report-only pilot.
The scheduler opened Extender's priority slot after Nurples. Smith reported
a working EMOS prompt and remote keyboard after his manual SD work.

- BENCH-026-015 [x] Build and qualify the MOSlet, opt-in P4 endpoint,
  passive MOS CRC parser, and revised first packet offline. Stop for
  review before bench testing. The [offline qualification](BENCH-026/MOSLET-OFFLINE.md)
  pins the passed host checks and the exact packet awaiting review.

- BENCH-026-016 [x] Correct the FLASH unlock screen overrun and runner
  deadline, then qualify a rollback with a structured completion. The
  [rerun](BENCH-026/STRUCTURED-RESULT.md) proved the matching terminal record,
  compact production checksum on app1, restored P4 and responsive MOS.

- BENCH-026-017 [ ] Qualify the separately identified runtime-verifiable
  return image as a potential successor production restore target. See the
  [follow-up](BENCH-026/MOSLET-FOLLOWUP.md). Current production v0.1.4-alpha
  uses the approved compact checksum when newly written.

### Install a new VDP when the previous write is unverified

On November 28 Smith directed a fresh R32 install without resolving the old
R30 write. Add an explicit entry mode to the standard FLASH runner for a
mainboard-only job with independently verified SD staging. Preserve the
previous operation and its evidence. Use FLASH's input CRC and standard write
sequence, identify and verify the new image in whichever OTA slot FLASH
selects, and verify the production restore in the opposite slot. Keep the
old image out of the verification path. Nurples retains custody.

The maintained runner revision `e3d76324048ad1c348b9c19dd19557e3004c95c3`
passed 86 Olimex host checks and the exact R32 preflight. A read-only dry
run against the current inventory admitted all nine offboard-staged files.
Nurples received the runner pin and the `--replace-unverified-mainboard`
phase option. The first operator-ready check stopped on an edited reset
guide. A separate clean checkout at the same revision passed the
45-file revision check. Nurples installed R32 using FLASH v1.9. The ESP32
digest matched the 1,080,384-byte application on app0, MOS responded after
restart, and the install worker joined with code 0. Production return
remains pending the seven-arm run.
