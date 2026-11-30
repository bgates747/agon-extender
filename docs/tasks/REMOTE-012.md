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
