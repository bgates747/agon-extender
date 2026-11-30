# REMOTE-012 — Benchmark 512-byte UART1 upload exchanges

Status is transport implementation in progress. The earlier disk batching comparison is historical evidence.

The current P4-staged upload measured 43.24 seconds for 1,100,000 bytes, approximately 25.4 kB/s. Nurples found 512-byte reads efficient. This task tests whether the mainboard's foreground listener benefits from writing in the same units. The comparison holds UART1 framing, per-record acknowledgements, P4 firmware and resident EMOS constant. FatFs already buffers partial sectors, so count filesystem calls separately from physical sector writes.

## Work items

- [ ] **REMOTE-012-001 — Document the baseline.** Pin the production listener, EMOS, P4 firmware, SD card and staged UART client. Trace the original 240-byte mailbox and one-byte length field. Record the distinction between the 212-byte WRITE payload and FatFs's 512-byte sector. Use the [measured staged upload](REMOTE-009/STAGED-RESULTS.md) as historical context.
- [x] **REMOTE-012-002 — Build a listener-only comparison.** Keep the baseline's direct writes and make a candidate that buffers incoming chunks in listener SRAM and flushes full 512-byte blocks plus the final partial block before successful FINISH. Preserve existing framing and acknowledgement cadence. Specify when acknowledged offsets represent buffered bytes and ensure buffered data cannot be activated unless FINISH writes, syncs and closes successfully. Account for cancellation, short writes, stale requests and interrupted uploads.
- [x] **REMOTE-012-003 — Verify offline.** Test zero bytes, boundaries around 212 and 512 bytes, partial final blocks, and write/sync/close failures. Verify correct file content, receipt offsets and failure handling with a host filesystem shim. Report candidate code and SRAM deltas.
- [ ] **REMOTE-012-004 — Run matched Olimex uploads after approval.** Use the same pinned inputs on the same SD card and repeat the two arms in alternating order. Include a 1,100,000-byte comparison and a representative multi-megabyte file. Measure host-to-mainboard completion time, P4 worker time, listener write-call counts and time, and FINISH time. Report rates and elapsed-time differences with variation across runs. Compare output bytes on the PC if the card is collected offboard. Use terminal byte counts and status during the run, with no whole-file UART verification download. Restore the production listener at handback.
- [ ] **REMOTE-012-005 — Report the result.** Recommend adopting batching only if it gives a repeatable end-to-end improvement without weakening fault handling. Quantify the remaining transfer time. If the evidence points to per-record round trips, propose a separate transport experiment for review.

Scope covers upload behavior in the foreground listener and its benchmark. Changes to resident firmware, UART framing, read sizes, and production defaults are outside this task.

## Offline result

The opt-in candidate is agon-emos commit `14e2640`, based on the commissioned
listener source `dbae94e`. The Pi5 AgonDev build produced a 27,319-byte
MOSlet, 323 bytes larger than the 26,996-byte production listener. The
link map shows 515 additional bytes of static BSS and 1,283 bytes remaining
above BSS within the 32 KiB slot. Candidate SHA-256 is
`0bcdab1f3756761fe9e106b78921173bf62e6d0b4305d17666f441019a705591`.
Build artifacts and compiler receipts are retained in the local experiment
record.

The host service suite passed 64 tests with batching disabled and 65 with
batching enabled. It checked exact output and acknowledged offsets across
sector boundaries, interrupted and cancelled uploads, and injected
filesystem failures. For a 1,100,000-byte upload using full UART records
where possible, the expected data-write call count drops from 5,189 to
2,149. The count excludes journal writes and sync. The WRITE reply count
stays at 5,189. Elapsed time on Olimex remains to be measured.

## First Olimex comparison

Production and batching each uploaded the same deterministic payload at
each size, with production first at 1.10 MB and batching first at 2.81 MB.
All four uploads activated with exact byte counts and zero reported errors.

| Payload | Production host time | Batch host time | Time saved | Production P4 mainboard time | Batch P4 mainboard time |
|---|---:|---:|---:|---:|---:|
| 2,810,000 bytes | 118.955 s | 114.832 s | 4.123 s (3.5%) | 112.778 s | 108.703 s |
| 1,100,000 bytes | 47.965 s | 46.453 s | 1.512 s (3.2%) | 45.463 s | 43.738 s |

P4 reported identical record counts within each pair. There was one
observation per arm and size. The run used staged completion receipts and
did not separately time individual filesystem calls or FINISH, or compare
the saved bytes offboard. The original production listener was restored
by renaming the original file back, then using it for the last upload.
MOS, idle transfers and closed ports passed handback. Local evidence is
in `agents/remote012/olimex-ab01/`. Retain the production default pending
repeat measurements. The slot remains held for the scheduled SD maintenance.

## Corrected transport contract

The P4 sends 512 payload bytes before waiting for one WRITE acknowledgement.
The eZ80 acknowledges the full block only after sdserve writes it. The final
partial block also takes one acknowledgement. This task measures the upload
direction. Existing downloads, UART framing for unrelated traffic, and
EMOS ownership remain in force.

- [x] **REMOTE-012-006 — Implement negotiated block upload.** Keep the private UART1 length byte. Send one logical fast WRITE as consecutive bounded fragments and collect one reply at the P4. EMOS assembles fragments only under an opted-in foreground listener, with bounds and fragment ordering checks. Stock peers retain the existing WRITE exchange. Keep fast mode checksum-free.
- [ ] **REMOTE-012-007 — Test the wire change.** Verify one reply per logical block, exact data and final tail, incompatible peer handling, truncated and out-of-order fragments, duplicate requests, and write/FINISH failure. Build and compare the matched P4, EMOS and listener set before qualifying on Olimex.

### Offline block-exchange results

The host integration test runs the P4 transfer engine and queue against
sdserve with the capability both enabled and disabled. It checks exact saved
bytes, unchanged downloads, and one reply per WRITE. For 1.10 MB it observes
2,149 WRITE replies with the capability and 5,189 without it. Both counts
exclude the four session and transaction control replies. The resident
gateway harness rejects incomplete and misordered fragments, then delivers
a complete 540-byte logical record once. The existing listener and parallel
file-policy regressions passed.

The production-derived Eirene r06 receiver is `a124920` and the foreground
listener is `fb64109` in agon-emos. The Eirene ROM links at 130,674 bytes
and passes the native startup, UART, keyboard, PARLIO and ownership checks.
The foreground MOSlet links at 27,215 bytes. These are offline candidates.
The earlier Olimex timings apply only to disk-write batching. A physical
test of the block protocol needs a matched P4, Eirene and listener packet
and the corresponding production return.

The native ESP-IDF P4-PC compile and build validation passed with the
ordinary console profile. The local output is under
`agents/remote012/p4-block-native/`, marked `UNVERSIONED-DO-NOT-DEPLOY`.
It proves the console code compiles for P4-PC. Commissioning still needs
a named P4 candidate with the production options and a matched Olimex run.

### Olimex block-exchange results

Both uploads activated with exact byte counts and zero P4 transfer errors.
The original host client rejected the completed 2.81 MB job because it
assumed 212-byte WRITE records. The fixed client records the listener's
negotiated upload size in the job journal. The continuation recovered the
original terminal P4 status, verified the SD file size, and released the
completed spool without resending the file. It then ran the previously
unrun 1.10 MB upload.

| Payload | Production P4 mainboard time | 512-byte P4 mainboard time | Time saved | Records, production → candidate |
|---|---:|---:|---:|---:|
| 2,810,000 bytes | 112.892 s | 82.969 s | 26.5% | 13,259 → 5,493 |
| 1,100,000 bytes | 45.570 s | 33.967 s | 25.5% | 5,193 → 2,153 |

The 2.81 MB candidate host wall time was not captured at completion.
The P4 timing survives in its original terminal status and excludes the
wait before recovery. The 1.10 MB host time was 36.465 s against 50.565 s
for production. Hardware verification used completion metadata and SD
file size for the recovered job. There was no offboard byte comparison.

The foreground listener exited and MOS responded. The candidate P4,
Eirene and listener remain selected under Extender custody for Smith's
review. Evidence is under `agents/remote012/hardware-block-r01/` and
`agents/remote012/hardware-block-r01-continuation/`. The tested runner fix
is `c678a6bb` on the isolated staging-client branch.

## Frozen RTS/CTS streaming follow-up

Smith approved implementation, offline ROM and stack checks, and Olimex
qualification after those checks pass. The hardware run must use the two
MOSlet-owned slots and preserve the acknowledged 512-byte fallback.

- [x] **REMOTE-012-008 — Bind two receive slots in the foreground MOSlet.**
  Reuse the listener's existing 540-byte receive area as the first slot and
  add one 540-byte slot in the same MOSlet. Each holds 512 file bytes and the
  28-byte logical WRITE header. Keep the replay cache separate. EMOS validates
  that both ranges lie wholly inside the executing listener's MOSlet memory
  and are disjoint. EMOS assembles directly into an available slot, publishes
  it only when complete, and passes its index to sdserve. The listener returns
  the slot only after its filesystem write ends. Keep the ordinary 240-byte
  EMOS mailbox for legacy traffic. Clear slot registration under the UART
  lock on listener exit, fault, owner change or reset before the slot can be
  reused. Check peak MOSlet stack and ROM fit. The current linked MOSlet would
  have 761 bytes above static storage after adding the slot, before new
  bookkeeping. The named Eirene candidate has 337 bytes of free ROM.
- [x] **REMOTE-012-009 — Stream over existing UART1 RTS/CTS.** Negotiate an
  explicit streaming capability before opening the file. The P4 console
  owner sends consecutive WRITE blocks at the current baud, with no
  per-block success response. EMOS backpressures P4 TX via its existing RTS
  connection to P4 CTS. Establish from the eZ80 driver and P4 transmitter
  how many bytes can still arrive after RTS stops the sender. Stop early
  enough to absorb those bytes in available slot space and the receive
  path, including when the stop falls inside a fragment. Resume only when
  sufficient space is available. If the current RTS owner can't guarantee
  this bound, report the concrete gap before choosing another design.
  Keep outbound error replies possible while inbound data is paused.
- [x] **REMOTE-012-010 — Preserve completion and error semantics.** Keep
  BEGIN confirmation. Validate transfer identity, order, offset and size on
  every block with the existing checksum-free framing. Drain both slots
  before FINISH succeeds. The terminal result confirms the exact count
  after the last write, sync and close. Keep ACTIVATE as a separate step.
  On the first malformed block, lost ownership or filesystem failure,
  fence further writes and report the failed or last written offset. Retain
  the unactivated stage for existing recovery. A missing terminal response
  must not trigger automatic resend or activation. Use the existing
  acknowledged path when either peer lacks the streaming capability.
- [ ] **REMOTE-012-011 — Qualify offline and on Olimex.** Verify slot
  handover, delayed SD writes, bytes in flight at each fragment boundary,
  bad sequence, early FINISH, cancellation, lost terminal response, and
  reset or listener exit with occupied slots. Check linked ROM and memory
  high-water marks. On Olimex compare the current acknowledged 512-byte path
  with streaming using the same 1.10 MB and 2.81 MB payloads and matched
  firmware options. Record P4-to-SD and host elapsed times, bytes, terminal
  status, and an UART1 capture that shows RTS pauses and sent bytes.
  Verify exact file content offboard if the card is available. Leave
  production promotion for review.

### Olimex RTS/CTS streaming results

The streaming candidate uses two receive slots owned by sdserve. EMOS
registers their span, assembles packets there and keeps its existing RTS
output paused while both slots are occupied. The standalone Eirene ROM is
130,727 bytes before padding, leaving 345 bytes. Linked checks passed.
The MOSlet leaves 2,185 bytes above static storage. The target compiler and
call-path audit account for 1,874 bytes, with another 192 allowed for
assembly, startup and IRQ use, leaving 119 bytes of modeled margin.
This is a static result. No runtime stack watermark was captured.

The P4/EMOS/listener candidate passed both physical UART-only uploads.
The staged receipts report exact payload lengths and zero transfer errors.

| Payload | Acknowledged 512-byte P4-to-SD | Streaming P4-to-SD | Time saved | Streaming rate |
|---|---:|---:|---:|---:|
| 2,810,000 bytes | 82.969 s | 61.778 s | 25.5% | 45.5 kB/s |
| 1,100,000 bytes | 33.967 s | 25.343 s | 25.4% | 43.4 kB/s |

The current host elapsed times were 67.836 s and 28.178 s respectively.
The 1.10 MB acknowledged host time was 36.465 s. Use P4 timing for the
2.81 MB comparison because its original host completion time was not captured.

Host tests covered exact output, acknowledged fallback, a lost data block,
and a filesystem write failure reported at FINISH without activation. The
resident harness exercised registration bounds, a partial/misordered fragment,
two occupied slots, pause/resume and reset revocation. The physical run used
terminal metadata and did not compare files offboard. The historical USB
logic analyzer did not enumerate, so no electrical RTS trace was captured
for this run.

MOS responded after the listener exited. The streaming candidate remains
installed and Extender retains Olimex custody for Smith's review. Evidence
is in `agents/remote012/hardware-stream-r01/` and the static accounting in
`agents/remote012/stream-stack/`.

## Production acceptance

Smith accepted the exact streaming stack as v0.4.0. The release selector pins
the tested P4, EMOS and MOSlet. The SD card's canonical recovery ROM is
`/extender/recovery/emos/emos-v0.4.0.bin`. The provisioning run moved the
existing FLASH-verified image on-card and compared the resulting file and
active listener byte for byte on the Pi. The production handback passed.

## Frozen resident ROM investigation

- **REMOTE-012-012** — Compare the exact production v0.3.0 and released v0.4.0
  Eirene link maps and eZ80 disassembly. Account for all 805 added bytes.
- **REMOTE-012-013** — Trace receiver and MOSlet ownership. Identify code that
  can move to foreground while EMOS continues receiving during SD writes.
  Quantify candidate regions from linked instructions, distinguish estimates
  from verified savings, and document what an optimization would have to pass.

The investigation is offline. The released images and bench remain available
to operators. Implementation of a different receiver is outside this audit.

### ROM audit results

Compared the raw Eirene images identified by production v0.3.0 and v0.4.0.
Their padded ROM SHA-256 values begin with `9b90b5d9` and `2b25df28`.
The linker placed both text sections at 0x220. Text grew by 805 bytes,
from 117,829 to 118,634. Read-only data (10,747 bytes) and initialized
data (802 bytes) had identical sizes. The raw images grew from 129,922 to
130,727 bytes. Static BSS grew by 14 bytes. There is no unexplained ROM delta.

| Linked function or group | v0.3.0 bytes | v0.4.0 bytes | Added ROM bytes |
| --- | ---: | ---: | ---: |
| SD packet receiver, including inlined fragment assembly | 132 | 651 | 519 |
| SD gateway, including registration and slot borrowing | 1,699 | 1,899 | 200 |
| Slot revocation helper | 0 | 55 | 55 |
| MOSlet context query | 0 | 14 | 14 |
| UART1 keyboard IRQ completion, including RTS hold | 17 | 30 | 13 |
| SD link reset | 50 | 54 | 4 |
| **Total growth** | | | **805** |

The two SD entry points account for 719 bytes (89.3%) of growth. The
object-level cross-check gives +778 for emos_sdlink.o, +14 for emos.o and
+13 for uart.o. ROM padding, the two payload buffers and the SD filesystem
account for zero bytes of the increase. Reproduce with the release maps and
`ez80-none-elf-nm -nS mos.elf`; use `ez80-none-elf-objdump -d mos.elf`
to inspect the following addresses in the v0.4.0 build.

**First optimization to prototype.** Keep the transport wire format and
change how EMOS computes the current slot address. The eZ80 compiler emits
a multiply-helper call for `slot * 540` inside the interrupt at 0x19e9f.
The address calculation from 0x19e8b to 0x19eac occupies 33 bytes.
Select the base or base-plus-540 directly and compare the linked output.
The multiply helper is shared; only the call site counts toward savings.

**Foreground relocation.** The release already verifies the logical record
in the MOSlet's service_request. The IRQ also classifies the version and
WRITE opcode before publishing. The compiled span 0x19f3d–0x19f5e
(exclusive end) is 33 bytes, including register housekeeping. Move this
classification to the MOSlet only with an explicit fragment-channel check:
the generic service dispatcher also accepts control commands. A forged
fragmented control record must never reach that dispatcher. Consume and
release rejected slots so a malformed record cannot leave RTS paused.
The two 33-byte spans are opportunities, not 66 bytes of proven savings.

**Larger change if needed.** Today a fragment has a sequence index but no
explicit final-fragment flag. EMOS reads the inner record length to decide
when a slot is ready, including for a short final file block. An explicit
end flag negotiated between P4 and the listener would let EMOS publish the
observed length and let foreground code alone compare it with the header.
The compiled range 0x19ed5–0x19f3d is 104 bytes including shared exit,
bounds and publication branches. Gross span size overstates recoverable ROM.
EMOS must still cap writes at 540 bytes, enforce sequence/slot ownership,
hold RTS when both slots are occupied, and revoke registration before
MOSlet memory is reused. Moving all reception to foreground would stall it
while FatFs writes. The current MOSlet has only 119 bytes of estimated
stack margin; adding a callback on the interrupted stack needs a new bound.

Test the first two ideas separately against the same linked image. Require
unchanged acknowledged-mode compatibility, a partial last block, dropped or
reordered fragments, rejection of fragmented control, both slots full, RTS
resume, reset/exit while paused, and filesystem failure propagation. Compare
ROM and peak stack before any proposed hardware comparison with the two
release payloads. No replacement image was built or deployed for this audit.
