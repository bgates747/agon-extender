# BENCH-025-018 — Version job packets at generation

The standard runner will record which revision prepared each job packet and
check the packet's runner contract at preflight. A version rejection is an
offline compatibility error. The operator can correct it under the existing
Olimex reservation and continue the authorized job after preflight passes.

## Packet and preflight contract

1. Extender owns the standard packet preparation command and compatibility
   policy. The command validates a project manifest using the commissioned
   runner, records its full Git revision and current runner contract in
   `runner`, then writes a new manifest and reports its SHA-256. Keep the
   prepared output and exact launch command with the job.
2. The packet's runner contract is independent of its manifest schema and
   generating commit. Contract 1 is the first supported version. The runner
   rejects missing, malformed, deprecated and newer unsupported contracts
   with an actionable error. Compatible source revisions may share the
   same contract. The operator-readiness check still pins the commissioned
   execution checkout independently.
3. Apply the version gate to ordinary preflight, the batch launcher and
   executable job phases before any device action. Keep the existing rules
   for pinned job bytes and phase receipts. A standalone MOS diagnostic and
   host-only import of reports from a retained run keep their existing
   evidence contracts. A frozen job already in progress retains its original
   manifest and commissioned runner for continuation or recovery.

## Operator authority and evidence

A version rejection detected before device work grants the operator standing
authority to update the project's packet generator, manifest and launcher to
the commissioned standard. Keep the reservation and correct the issue
without a check-in, an alert to Smith or a new approval request. Preserve the
rejection in the local job log. Regenerate into a fresh output, pin the new
SHA-256, and rerun offline preflight before dispatch. Continue within the
original job authorization once preflight passes.

This authority covers compatibility work. Changes to the test's scope,
firmware selection or bench actions outside the existing authorization use
the ordinary procedure. Preserve already-dispatched packets, their receipts
and the runner revision that produced them.

## Qualification

Test preparation and preflight using temporary files and simulated workers.
Cover a current packet, a valid producer on the same contract, and missing,
old, future and malformed versions. Verify both ordinary and batch paths
block device dispatch, a stale template can be regenerated without
overwriting existing evidence, and current packets retain the same phase
plans. Check that a version failure has no check-in, sender or device action.
Keep the changes in the candidate checkout pending promotion.

## Offline result

The isolated candidate `216ab825` passed 241 regression tests and all
14 prior workflow cases. Both runner CLIs signal a version rejection with
exit status `3` before configuration, dispatch or notification. The
retained P01 packet was rejected as unversioned, regenerated at that exact
Git revision into a temporary file, and passed ordinary and batch
preflight. A P03 production-return template with a retired fixture path
was prepared using the existing production FLASH pins. The retained
packets and receipts were untouched during qualification.

## Commissioned handoff

After FSIM checked in, the shared checkout and curated branch advanced to
`216ab825`. Operator readiness passed after refreshing the sparse paths.
The shared runner rejected unversioned and contract-0 packets with exit
status `3`. It regenerated the retained job at contract 1 and both
ordinary and batch preflight accepted it. The scheduler adopted the
publisher for its next real activation. The FIFO was empty at handoff.
Local evidence is indexed by
`agents/bench-025/runner-rollout-r01/shared-verification.json`.
