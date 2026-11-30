# BENCH-025-017 — Pause and wake after a selected phase

Smith can choose where a detached Olimex batch stops. The Pi5 launcher wakes
the owning agent after the chosen phase has finished and its worker has
joined. The operator keeps the bench reservation and the firmware installed
at that point while Smith reviews the result and decides what to run next.

**Status:** Frozen by Smith for implementation and offline testing.
Extender owns the shared launcher, notification integration, tests and bench
instructions. Stop before bench testing.

## Select the pause point

1. Add `--pause-after PHASE` to the maintained batch launcher. Before any
   device access, validate it against the exact phase IDs in the resolved
   launch plan and show where the batch will stop. Any phase in that plan is
   eligible, including staging, install, a named fixture attempt, restore
   or handback. Reject a missing, ambiguous or out-of-plan selection offline.
2. Use the existing standard phase runner for each phase through the selected
   one. For example, `--pause-after run-fuji` runs through Fuji's normal report
   collection, then stops before the next arm or restore. Selecting restore
   pauses with production already restored. Selecting handback still leaves
   scheduler check-in to the operator. A batch with no selector keeps its
   current sequence and wakes the owner at normal exit or on failure.
3. Run the selected batch under the existing detached Pi5 service. The agent
   records the service and evidence location in chat, then ends its turn
   while the batch runs. The service wakes the agent. Periodic polling, sleep
   loops and open command sessions are unnecessary. This is already in the
   [bench guide](../../operations/olimex-bench/README.md) for multi-minute
   phases and automated batches. The revised instructions will apply it
   explicitly to pause-enabled launches.

## Join, record and wake

1. The Pi5 launcher verifies the selected worker's wait result, that all
   registered worker groups have joined, and that the expected phase receipts
   are complete. It durably records the pause before exiting and before any
   subsequent phase can start. Bind the record to the operator, lease,
   manifest, configuration, runner revision and phase or attempt ID. Record
   the completed phases, the remaining plan, the terminal receipt and the
   firmware and slot known from existing evidence. Use no new firmware
   probe or payload transfer to create this record.
2. Reuse the [detached completion wrapper](../../procedures/bench-completion.md)
   to wake the owning chat after the launcher joins. Include the stopped
   phase, outcome and evidence path. Distinguish a requested pause from
   completed batch and failed or unresolved operation. An earlier failure,
   a failure at the selected phase, or missing join or completion evidence
   uses the existing failure alert and stop rule. The reservation stays held.
3. Bind the delivery ID to that launch and checkpoint. Retain the terminal
   and notification receipts. If delivery fails or its status is uncertain,
   the batch remains stopped and reporting can be recovered from the durable
   record. A notification retry uses the same delivery ID and starts no bench
   phase. An interrupted launcher or duplicate launch must never replay a
   completed phase silently.

## Continue under the same reservation

1. After waking, the operator reports the result and waits for Smith to
   choose the next action. The pause schedules no additional phase, firmware
   restore, or scheduler check-in.
2. For another arm or repeat, reassert the same reservation and custody and
   validate the relevant phase receipts. Reuse the verified stage and
   installed firmware where those receipts still apply. If the executable
   changed, stage only the changes through the standard incremental staging
   path. Record a fresh attempt and let the operator choose a new pause
   point. Unchanged, verified firmware costs zero FLASH writes and zero USB
   firmware reads. If custody or firmware provenance changed, use the
   applicable bench entry procedure before relying on a prior receipt.
3. When Smith finishes the series, the operator runs any remaining production
   restore and handback phases explicitly, then checks in after handback
   passes.

## Qualification

1. **Offline:** Use fake workers and a fake sender to exercise first, middle
   and last phase selection, including a numbered repeat, invalid selections
   and the default batch without a selector. Assert the exact dispatched
   phases, one wake-up after verified join and no restore or later phase
   after an earlier pause. Exercise a selected or earlier phase failure,
   timeout, an unjoined child, missing evidence, duplicate launch, uncertain
   delivery and recovery after interruption. Prove continuation under the
   same lease reuses stage and install evidence, that changed custody rejects
   reuse, and that explicit restore and handback still work.
2. **Olimex, after offline review and separate authorization:** Use a short
   fixture with a test image. Pause after its run and collection, verify
   wake-up and retained custody, repeat the fixture with zero additional
   firmware writes, firmware reads or unchanged payload uploads, and pause
   again. Verify that production restoration and check-in occur only after
   the operator explicitly closes the series. Retain the phase, service and
   notification receipts for review.

## Implementation and offline evidence

The candidate is based on commissioned runner `295d586e`. Extender owns
`scripts/olimex_batch.py` in the `codex/bench-025-pause-and-wake` worktree.
The detached launcher calls the standard phase supervisor, retains
numbered launch and terminal records, and uses the canonical Pi chat sender
directly. This keeps the pause state and delivery receipt together. The
existing detached completion wrapper remains available to ordinary phase
commands and existing launchers.

Resume consumes a joined `pause.json` from the same evidence root and
verifies ownership, scheduler grant, job/config/runner bindings, firmware
inventory and all preceding phase receipts. A failed or interrupted launch
requires the ordinary stop and recovery procedure. A notification retry
uses the same delivery ID and starts no phase. Explicit close can skip
unstarted arms after stage and the planned installs have completed.

Offline qualification passed all 226 regression tests and all 14 cases
from the prior workflow matrix. The 15 new launcher tests use real local
worker wait journals and a fake Pi sender. They cover pause boundaries, numbered repeats, explicit
restore and handback, timeout and failures, missing or unjoined receipts,
duplicate or interrupted launches, changed custody or firmware inventory,
uncertain delivery and default success/failure without a selector. The
retained P01 packet passed standard offline preflight with and without
the selector. The retained P03 packet passed preflight with a pause after
mainboard restoration.

## First physical checkpoint

Smith authorized the pilot and reserved the next decision after the first
fixture. The isolated candidate `b6bbd315` joined stage, mainboard install,
and `run-direct` in order. The fixture passed and the Pi collected and
validated the 20-byte report. The batch wrote its pause receipt and woke
the idle operator chat through the canonical Pi sender. The supervisor
exited zero.

The verified R32 test image remains on app1 under the same reservation.
The runner stopped before production restore and handback. The first local
evidence index is `agents/bench-025/pause-pilot-r01/pause-verified.json`.

Smith then authorized one repeat from the checkpoint. The next segment ran
only `attempt-run-direct-01`, reusing the joined stage and install receipts.
The repeat passed, collected a fresh 20-byte report under a new attempt token,
and delivered the second pause notification to the active operator chat.
R32 remains on app1 and custody is unchanged. Production restore and
handback await Smith's next decision. The local repeat evidence index is
`agents/bench-025/pause-pilot-r01/repeat-pause-verified.json`.

## Production return and scheduler finding

Smith authorized production restore and check-in from the second pause.
The batch preflight rejected the scheduler's revised FIFO fingerprint.
The scheduler's journal showed only the addition of a waiting operator,
and the active operator and firmware inventory matched the checkpoint.
The operator retained both pause records and reconciled the queue update
against the scheduler's journal and the old and new file digests. The
standard runner executed only the outstanding restore and handback.

FLASH restored VDPlet v0.1.4-alpha on app0. The compact USB target digest
verified the exact 1,117,392-byte application extent. The restore and
handback workers joined. MOS responded, the listener and transfers were
idle, and the serial ports were free. See
`agents/bench-025/pause-pilot-r01/close-verified.json` and
`agents/bench-025/pause-pilot-r01/checkin-delivery.json` for local evidence.

The pilot candidate bound the entire FIFO file, so a change to the waiting
list alone blocked automatic continuation.

### Scheduler grant fix

The candidate now binds the active operator and scheduler-issued grant ID.
The scheduler publisher preserves the ID across queue updates, clears it
on release, and issues a fresh one on each new grant. The batch and report
custody checks share that grant identity. Ordinary launches retain the
existing exact-snapshot check when using a legacy file. A legacy file has
no stable grant, so pause and resume require a scheduler-issued ID.

The shared checkout and guide were updated to `216ab825` after FSIM's
check-in. The scheduler adopted the publisher and cleared the dispatch
hold. The FIFO was empty, so grant IDs begin with the next real activation.

All 233 host regression tests and all 14 workflow cases passed. The new
tests cover queue edits across both pause/resume and live phase boundaries,
a change of operator, a release and new grant to the same operator, a grant
change during a phase, and missing grant metadata. The legacy unpaused
launch still passed. Tests used temporary scheduler files and simulated
bench workers. No physical qualification or rollout was performed.
