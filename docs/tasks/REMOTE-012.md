# REMOTE-012 — Benchmark 512-byte SD writes in sdserve

Status is proposed. Review this task before implementation or bench scheduling.

The current P4-staged upload measured 43.24 seconds for 1,100,000 bytes, approximately 25.4 kB/s. Nurples found 512-byte reads efficient. This task tests whether the mainboard's foreground listener benefits from writing in the same units. The comparison holds UART1 framing, per-record acknowledgements, P4 firmware and resident EMOS constant. FatFs already buffers partial sectors, so count filesystem calls separately from physical sector writes.

## Work items

- [ ] **REMOTE-012-001 — Document the baseline.** Pin the production listener, EMOS, P4 firmware, SD card and staged UART client. Trace the original 240-byte mailbox and one-byte length field. Record the distinction between the 212-byte WRITE payload and FatFs's 512-byte sector. Use the [measured staged upload](REMOTE-009/STAGED-RESULTS.md) as historical context.
- [ ] **REMOTE-012-002 — Build a listener-only comparison.** Keep the baseline's direct writes and make a candidate that buffers incoming chunks in listener SRAM and flushes full 512-byte blocks plus the final partial block before successful FINISH. Preserve existing framing and acknowledgement cadence. Specify when acknowledged offsets represent buffered bytes and ensure buffered data cannot be activated unless FINISH writes, syncs and closes successfully. Account for cancellation, short writes, stale requests and interrupted uploads.
- [ ] **REMOTE-012-003 — Verify offline.** Test zero bytes, boundaries around 212 and 512 bytes, partial final blocks, and write/sync/close failures. Verify correct file content, receipt offsets and failure handling with a host filesystem shim. Report candidate code and SRAM deltas.
- [ ] **REMOTE-012-004 — Run matched Olimex uploads after approval.** Use the same pinned inputs on the same SD card and repeat the two arms in alternating order. Include a 1,100,000-byte comparison and a representative multi-megabyte file. Measure host-to-mainboard completion time, P4 worker time, listener write-call counts and time, and FINISH time. Report rates and elapsed-time differences with variation across runs. Compare output bytes on the PC if the card is collected offboard. Use terminal byte counts and status during the run, with no whole-file UART verification download. Restore the production listener at handback.
- [ ] **REMOTE-012-005 — Report the result.** Recommend adopting batching only if it gives a repeatable end-to-end improvement without weakening fault handling. Quantify the remaining transfer time. If the evidence points to per-record round trips, propose a separate transport experiment for review.

Scope covers upload behavior in the foreground listener and its benchmark. Changes to resident firmware, UART framing, read sizes, and production defaults are outside this task.
