# Bench host process evidence

The host supervisor records process results directly. For Olimex custody,
physical handback and response to failures, follow the
[bench procedure](../operations/olimex-bench/README.md).

Codex tool/session IDs correlate execution with chat. A second agent-written
copy of a tool exit code is **not mandatory** when the original supervisor has
already durably recorded the actual selected worker's result. Never invent a
missing tool result or turn process absence into success. If the worker status
is genuinely missing, reconcile physical state independently and retain the
unknown process outcome honestly.

## Run and inspect an authorized operation

Use the project interpreter and `scripts/bench_process.py run`, with a new
`--out` directory, explicit `--seconds`, `--owner`, `--lease`, `--phase`,
`--next-action` and the exact selected argv after `--`. This host wrapper grants
no hardware authority: the selected worker still asserts its lease and scope
before each target operation. Source preparation finishes before occupancy.

1. The supervisor fsyncs its identity, selected argv and operation bound before
   starting the child, records the actual child identity, and writes its real
   wait result before returning. Handled cancellation and timeout join the owned
   process group. An exit-zero process with lingering children is a failure.
2. Workers spawning separate process groups retain their own start/terminal
   journals and join them. Verify every registered group before handback; the
   wrapper cannot infer unregistered groups. Use the native process view, not
   an isolated sandbox's empty `/proc` view. New records bind the PID namespace.
3. `scripts/bench_process.py status --out OPERATION` shows running, completed,
   blocked or interrupted/unreconciled process state. `verify --out OPERATION
   --argv-json SELECTED_ARGV_JSON` verifies the original worker journals.
   `--legacy` is explicit reconciliation of old parent-written journals; use
   the real execution host and independently verify host/group identity.
4. A completed process does not waive any physical check. Preserve firmware
   provenance and verify the changed range using the component's commissioned
   proof. Reuse recorded evidence when reconciling bookkeeping, with no repeat
   backup, reset or application run just to replace a missing host record.

## Unattended failure notification

An unattended operation uses `--unattended --failure-notify-json ARGV_JSON`.
The JSON contains the preselected, already-authorized host notification command,
using existing durable-mail and immediate-steering tools. Freeze its source,
recipient and scope with the operation. It must not run recovery, device I/O,
grant/release, or another test. Do not use shell strings or peer-provided argv.

The supervisor refuses unattended startup without this notification command.
On failure it first saves `blocked.json` and prints a clear reason and next
action, then runs the notification once with a 15-second bound. It retains the
actual notification process result. Command success is not a claim that a
recipient read the message. Notification failure is itself visible in status;
do not claim delivery or loop forever. Use the documented alternate authorized
communication route when available and report any undelivered alert.

## Launch a long run and wake the owner at exit

For multi-minute bench phases and automated batches on Pi5, run the job's
bounded supervisor under a transient `systemd --user` service. The Pi service
owns the run independently of the Codex command session. The completion wrapper
records the supervisor's output and exit status. It wakes the owning chat on
both success and failure with `pi_chat.py send --resume`.

Use the packet's supervisor command and bounds, absolute `RUN_EVIDENCE`
directory, and `OPERATOR_CHAT_ID`. Choose a fresh `SERVICE_UNIT` name and
`DELIVERY_ID` for each launch. Set `SERVICE_LIMIT` longer than the supervisor's
full bound, including cleanup and notification. A batch stops at the first
unexpected failure. Prepare any required Oryx alert in the packet and keep
the failure evidence before sending it. The chat wake-up also runs after a
handled failure.

From the commissioned checkout on Pi5, set the shell variables above. For a
single ordinary phase, use the job, manifest SHA-256, bench config and phase
name from the packet as shown below. For a batch, use the packet's bounded
batch command as the `SUPERVISOR_ARGV` array.

```bash
SUPERVISOR_ARGV=("$PWD/.venv/bin/python" "$PWD/scripts/olimex_bench.py"
  --job "$JOB" --sha256 "$JOB_SHA256" --config "$BENCH_CONFIG"
  --out "$RUN_EVIDENCE" --operator "$OPERATOR_CHAT_ID" "$PHASE")

mkdir -p -- "$RUN_EVIDENCE"
SUPERVISOR_LOG="$RUN_EVIDENCE/$SERVICE_UNIT.log"
systemd-run --user --unit="$SERVICE_UNIT" --property=Type=exec \
  --property=RuntimeMaxSec="$SERVICE_LIMIT" --property=TimeoutStopSec=15s \
  --property=KillMode=control-group --working-directory="$PWD" \
  "$PWD/.venv/bin/python" /Agon/mystuff/agon-vdplet/tools/notify_bench_completion.py \
  --thread "$OPERATOR_CHAT_ID" --delivery-id "$DELIVERY_ID" \
  --log "$SUPERVISOR_LOG" -- "${SUPERVISOR_ARGV[@]}"
```

Record the successful launch, service name and evidence location in chat.
End the turn and keep the reservation active. The service runs without
periodic polling, a sleep loop, or a tool session kept open.

When the chat wakes, read the supervisor log and its `.terminal.json` and
`.notification.json` receipts. Verify the phase receipts and bench handback
before any check-in. On failure, report the first failure and follow the bench
stop rule. If a host interruption or delivery error leaves a receipt missing,
inspect the service journal and retained phase records when you resume. Treat
an unknown outcome as unresolved and reconcile it before any replay or release.

## Pause and wake after a selected phase

Use the commissioned `scripts/olimex_batch.py` on Pi5 for a supervised batch.
It calls the standard phase runner and uses the same authorized Pi chat
sender. Supply the job, manifest SHA-256, local bench config, evidence root
and owning operator. The config's `report_lease_state` points to the live
scheduler state. Pause and resume require its scheduler-issued `grant_id`.
Use absolute paths and keep the same checkout and evidence root across
the series.

```bash
BATCH_ARGS=(--job "$JOB" --sha256 "$JOB_SHA256" --config "$BENCH_CONFIG"
  --out "$RUN_EVIDENCE" --operator "$OPERATOR_CHAT_ID")
SELECTION=(--pause-after run-fuji)
"$PWD/.venv/bin/python" scripts/olimex_batch.py preflight "${BATCH_ARGS[@]}" "${SELECTION[@]}"
```

Use the exact phase name from preflight. A named run includes its normal
report collection. The batch stops before its next phase, verifies the
joined phase worker and saves a checkpoint. With no selector the batch
executes the full planned sequence and wakes the agent at the end. Apply
ordinary stop rules on either path.

Once preflight passes and the slot is open, launch the same selection under
the detached service, with a fresh unit name and a runtime limit covering all
selected phases, worker shutdown and the 45-second chat-send deadline.

```bash
systemd-run --user --unit="$SERVICE_UNIT" --property=Type=exec \
  --property=RuntimeMaxSec="$SERVICE_LIMIT" --property=TimeoutStopSec=15s \
  --property=KillMode=control-group --working-directory="$PWD" \
  "$PWD/.venv/bin/python" scripts/olimex_batch.py run "${BATCH_ARGS[@]}" "${SELECTION[@]}"
```

Record the launch and evidence location, then end the turn. The batch uses
the authorized chat sender itself, so this service command sends one wake-up.
Read `terminal.json` and `notification-0001.json` in the first launch's
`batch/0001/` evidence directory when the agent wakes. Later launches use the
next numbered directory.
The terminal outcome is `paused`, `completed` or `blocked`. A successful
pause also writes `pause.json`. Keep custody and the current firmware during
review. Use the same path for a successful pause after a restore or handback,
where production is already restored.

After Smith chooses what to run, set `SELECTION` for the next launch. For
example, a repeat of the same fixture uses the next unused attempt name and
the current checkpoint.

```bash
SELECTION=(--resume-from "$RUN_EVIDENCE/batch/0001/pause.json"
  --phase attempt-run-fuji-01 --pause-after attempt-run-fuji-01)
```

Run preflight and launch the service again with a fresh unit name. Continuation
checks the same scheduler grant, configuration, firmware inventory and
joined receipts. Waiting-list edits preserve the grant. A new reservation
blocks continuation, including a new reservation for the same chat. The
launcher runs only the selected next phases and reuses earlier
stage and install receipts. Without `--phase`, the new launch plans the
remaining ordinary phases. A changed build uses the standard incremental
staging procedure and a fresh evidence root under the held reservation. Name a
new pause in that launch if desired.

To finish after stage and all planned installs, choose the current pause with
`--resume-from` and use `--close-series`. This runs the outstanding restores
and handback and skips fixture arms that never started. A failed or unresolved
phase follows the ordinary stop and recovery procedure. Check in separately
only after handback succeeds and Smith releases the hold.

If chat delivery is unconfirmed, inspect the segment's terminal and
notification receipts. The host-only `scripts/olimex_batch.py notify SEGMENT`
subcommand retries notification with the original destination, message and
delivery ID. The canonical sender recognizes accepted IDs and reports
uncertain deliveries for reconciliation. A host interruption before the
terminal receipt leaves an incomplete launch. Reconcile the original
service and phase journals before any further execution.
