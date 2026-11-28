# Olimex USB audit implementation plan

Keep Agon FLASH as the writer. Controlled VDP builds will prove the new
application and selected slot while running. Controlled FLASH tools will
report write progress and outcome through EMOS and P4. A fixture can use
its own run-bound report for its verdict while the Pi still observes MOS
commands and native diagnostics. Smith approved this plan on November 28,
2026, for offline implementation and qualification. Physical testing stops
at the ready-to-run packet.

The Extender agent owns integration, the Pi runner, and eventual bench
qualification. The assignments below follow the component ownership
boundaries. The [audit and decisions](MAINBOARD-USB-REVIEW.md) describe
the current paths. The [bench procedure](../../operations/olimex-bench/README.md)
continues to govern operations until a qualified change is published.

## 1. Verify the new VDP image at runtime

**Owners.** VDPlet owns the read-only query on the mainboard ESP32 in
`agon-vdplet`, including a candidate and a proposed production return build.
Extender owns the eZ80 relay in `agon-emos`, the ESP32-P4 endpoint and the Pi
verifier in `agon-extender`.

The Pi sends one versioned, challenge-bound request to P4. P4 relays it over
the interboard UART to EMOS, which queries the mainboard ESP32 over the
onboard UART using the supported Legacy route. The ESP32 validates the
requested application extent against the running partition, computes SHA-256
over the installed flash bytes, and returns the challenge, VDP boot identity,
range, digest, configured boot slot and actual running slot. The Pi compares
the reply with the exact pinned host image and the job's slot expectation.
When FLASH chose the slot, record the slot from the fresh reply and require
the two reported slots to agree. No identification or backup of the
previous image is part of an authorized fresh install.

**Acceptance.** Offline, verify exact offset/length hashing, bounds, wrong
layout or range, corrupt image, configured/running slot disagreement, stale
boot or challenge, timeout and unsupported capability. On Olimex, verify
both the newly installed candidate and the production return across the
slot switch, and observe a fresh MOS prompt after each. The controlled path
must complete without ESP32 ROM entry or a flash image transfer to the Pi.
For unmodified stock, reuse unchanged receipts and use the existing compact
USB checksum only when a fresh receipt is needed. A failed runtime check
stops the phase with its evidence. It never triggers a second write or a
bulk read. The [earlier VDPlet receiver contract](../../../../agon-vdplet/docs/tasks/VDPL-060/PROTOCOL.md)
is precedent for local hashing and boot/slot reporting.

## 2. Report FLASH VDP confirmation and outcome

**Owners.** Extender owns the maintained Agon Flash utility fork, EMOS
status relay, P4 endpoint and Pi phase. VDPlet owns any mainboard updater
status needed to distinguish the receiver's outcome from the sender's
progress.

The eZ80 utility reports the input size and on-card CRC, then waits for
confirmation. The Pi checks the CRC against the pinned local input before
confirming the matching operation. The utility reports the actual VDP
updater outcome and reboot announcement through EMOS and P4. The Pi saves
that result and then obtains the separate post-boot image and slot proof
from item 1. FLASH continues sending the image directly from the eZ80 to
the mainboard ESP32 over the onboard UART.

**Acceptance.** Inject a wrong CRC, a missing or stale confirmation,
receiver failure, dropped terminal status and a missing reboot witness in
offline tests. Show that the runner does not confirm the wrong file or
repeat an uncertain write. On Olimex, complete candidate and production
return using structured status and item 1, with no console parsing required
for the FLASH verdict. Verify the existing passive observer still handles
stock FLASH. [Current FLASH VDP observer](../../../scripts/olimex_vdp_ota.py)

## 3. Report FLASH MOS write verification

**Owners.** Extender owns the FLASH utility in `agon-flash`, the EMOS relay
in `agon-emos`, the shared P4 status endpoint and the Pi runner. The eZ80
utility remains responsible for writing and checking the eZ80 ROM.

Reuse item 2's operation ID, CRC confirmation and status framing. The
utility reports the CRC of the actual programmed ROM over the pinned write
extent. P4 captures that record for the Pi before reset, and the Pi compares
it with the expected CRC. After the deliberate restart, the Pi independently
proves fresh MOS using the current readiness witness. Keep passive USB
observation when using stock FLASH.

**Acceptance.** Offline, cover a correct input followed by a bad ROM CRC,
failed ROM write, missing terminal status, or a stale status from another
operation. A reboot or a prompt alone cannot close a write receipt. On
Olimex, install and restore an identified EMOS build. Retain the pre-write
and actual post-write CRCs, their operation bindings, and a fresh command
response after each reboot. Measure the EMOS ROM and SRAM delta against the
pinned entry build and verify both fit. [Current FLASH MOS observer](../../../scripts/olimex_flash.py)

## 5. Score fixtures from their own reports

**Owners.** Extender owns generic job configuration, command and MOS
observations, collection and report admission. Each fixture owner owns its
report format and pass/fail rules. Use the BENCH-025 report lifecycle and
offboard import for attempt binding and archival. Nurples is the proposed
first fixture owner.

For a fixture that opts in, the Pi still witnesses the actual `CD`, `LOAD`,
`RUN` and return to MOS and retains native serial output where requested.
Use the fixture owner's validator on a report bound to that exact invocation
and its attempt ID, arm and expected format. The validator supplies the
verdict without a duplicate console pass/fail line. Keep the existing marker
path for fixtures whose report cannot prove their outcome. Deferred or
offboard collection leaves the verdict pending until the Pi admits the
report from that attempt. The import never replays the fixture.

**Acceptance.** A valid report without a console verdict can pass. A
report carrying a valid failure verdict fails. A missing, truncated,
wrong-arm or same-size stale report cannot pass. A console marker cannot
override a rejected report, and a valid report cannot erase an observed
crash, reset or command failure. Verify legacy markers, native diagnostic
terminators, and ordinary UART and offboard collection still work. Qualify
one short fixture through its usual command and collection paths with a
responsive MOS prompt after completion. [Current fixture runner](../../../scripts/olimex_bench.py)

## Sequence and qualification gates

1. **Freeze the approved plan.** Extender and the component owners pin the
   request/status contract,
   capability detection, time bounds, error handling and compatible builds
   before implementation. Reuse the supported EMOS routing and transport
   framing. The CRCs and digest above check firmware bytes.
2. **Qualify offline first.** Item 5 can proceed independently. Item 1 owns
   the proof consumed by item 2. Items 2 and 3 share the status relay and
   use separate VDP and MOS acceptance cases. Pin exact source revisions,
   builds, flash ranges, rollback images and host contracts. Check that one
   command yields one result, unsupported combinations fail cleanly, and
   observers and receipts remain compatible with existing jobs.
3. **Prepare a physical packet for review.** The current production VDP
   predates the runtime query. Smith authorizes the existing compact USB
   checksum for the first rollback to that exact production image. Pin
   the production image, the compact proof and a fresh MOS witness as an
   explicit rollback leg. Normal verification of controlled builds uses
   the runtime query. Qualify a full controlled round trip with both
   query-enabled images before adoption. Extender requests priority
   immediately after Nurples, preserving the remaining queue order.
   The reservation is for later testing. Report the offline evidence
   before using the bench.
