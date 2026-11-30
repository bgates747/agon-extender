# REMOTE-012 — Benchmark 512-byte SD writes in sdserve

Status is offline candidate built and tested. Matched Olimex measurements remain pending.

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
