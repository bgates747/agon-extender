# Olimex bench checkout through check-in

## Mainboard file transfer default and current restriction

The standard runner uses schema 3 and P4-staged UART for fixture uploads
and report downloads. Until Smith lifts the UART-only restriction, all
mainboard file transfers use UART. Preflight rejects legacy and PARLIO
manifests. Use [offboard staging](AUTHORING.md#author-approved-offboard-sd-staging)
when Smith has approved a physical SD-card copy. Follow the bench stop
procedure if a required transfer cannot proceed.

## Temporary mainboard VDP flashing rule

Until Smith lifts this restriction, use only the FLASH utility for mainboard
VDP and VDPlet firmware changes on Olimex, including restoration. Preflight
requires `firmware.mainboard.method` to be `agon-flash`. Reuse an existing
verified receipt for unchanged firmware. When a new installed-image proof is
needed, prefer a qualified non-USB method. If the image or bench setup cannot
provide equivalent proof by that route, use the compact checksum procedure
below. Full binary readback over either USB programmer is prohibited. If the
required checksum is unavailable, stop and report the blocker.
If FLASH cannot perform the required change, follow the bench stop procedure.

For a new or adapted fixture, start with [Prepare an Olimex test job](AUTHORING.md).
For repeat runs, report locations and collection-only recovery, see
[Fixture report lifecycle](REPORT-LIFECYCLE.md). The two-run Nurples pilot
used one staged executable and replaced the validated host report on its
second invocation.

The scheduler
manages the FIFO and wakes each operator when their slot opens. The operator
owns all bench preparation, test execution, recovery, and check-in. The
scheduler follows this document, uses direct chat for coordination, and keeps
the live FIFO in the scheduler's writable workspace.

## 1. Reserve and check out

**SMITH GIVES THE OLIMEX SCHEDULING AGENT STANDING AUTHORIZATION TO UPDATE THE FIFO, ACKNOWLEDGE EVERY RESERVATION REQUEST, GRANT EXCLUSIVE BENCH ACCESS TO THE NEXT OPERATOR AS SOON AS THE BENCH IS FREE, AND SEND THE SLOT-OPEN NOTIFICATION. THE SCHEDULER IS AUTHORIZED TO RECORD CHECK-IN, RELEASE THE SLOT, AND WAKE THE NEXT OPERATOR. THESE ROUTINE ACTIONS REQUIRE NO FURTHER APPROVAL FROM SMITH.**

The project operator contacts the **Olimex scheduling agent** at Codex chat
ID `01a1be59-b9fe-7ca1-a5b5-bef1230421f4`. Use immediate chat delivery. The
operator sends only the request or check-in shown below for routine scheduling.
Use the sender's unique chat ID from the message metadata. Include that ID in
the message only if the scheduler cannot see it automatically.

The chat ID is the only detail the scheduler needs for a routine reservation.
The FIFO document holds the active operator's chat ID and the waiting chat
IDs in order. Keep the job description, firmware requirements, test plan,
estimated duration, and job authorization in the operator's chat.

| Message | Sender | Action |
| --- | --- | --- |
| 1. Request a slot | Operator | “Reserve a spot for me on the bench in the FIFO.” |
| 2. Confirm the reservation | Scheduler | Append the chat ID to the tail of the FIFO and reply “Added to the FIFO.” |
| 3. Open the slot | Scheduler | When the bench is free, mark the head of the FIFO active and send that chat “Your Olimex slot is open.” This gives the operator exclusive custody. |
| 4. Check in | Operator | “I’m done with my testing. You may release my reservation now.” On receipt from the active operator’s chat, the scheduler closes the slot and wakes the head of the FIFO if there is one. |

### Keep the active reservation stable across FIFO edits

With a commissioned runner that supports pause and resume, the scheduler
publishes a `grant_id` with each active reservation. That ID stays fixed
when the waiting list changes. Releasing a reservation clears its ID,
and opening a new one assigns a fresh ID even if the same operator returns.

For each state update, the scheduler reads the authoritative FIFO snapshot
and computes its SHA-256 on the host. Prepare the next JSON from that exact
snapshot, retaining unrelated scheduler fields and omitting `grant_id`.
Use the publisher to check the input digest and replace the state atomically.
A stale digest requires reading the current state and preparing the update
again. The publisher assigns or preserves the grant ID.

```bash
.venv/bin/python scripts/olimex_scheduler_state.py \
  --state "$FIFO" --expected-sha256 "$SNAPSHOT_SHA256" < "$NEXT_STATE_JSON"
```

Use `--new-grant` only for an actual new reservation that immediately
replaces an existing grant to the same operator. When commissioning the
publisher, switch the scheduler's state writes together and begin with the
next real slot opening. An earlier pause from a FIFO without grant IDs
continues to require manual reconciliation under the ordinary bench procedure.

### Check the commissioned operator files and Pi sender

Every Pi operator uses the maintained `pi_chat.py` sender for reservation,
check-in and authorized result return. The job packet supplies the operator's
actual chat UUID, evidence directory and the full commissioned checkout commit.
Use the command route for the operator's current session before requesting
a slot:

- **Full Access.** Run the commissioned commands normally. Omit
  `sandbox_permissions` from `exec_command`. This applies to readiness,
  the Pi sender, physical phases and Pi service launches.
- **Sandboxed session with interactive approvals.** If the command needs
  access outside the sandbox, such as the app-server socket, a shared lock
  or a bench device, request `sandbox_permissions: require_escalated`
  through the normal review route. If access is blocked and approval is
  unavailable or denied, stop and report the blocker.

The job authorization and scheduler's slot grant still govern hardware
access. Preserve prior review denials and their disposition. Run this
host-only command once before requesting a slot:

```bash
.venv/bin/python scripts/olimex_operator_ready.py \
  --revision COMMISSIONED_REVISION --source-thread OPERATOR_CHAT_ID \
  --out JOB_DIR/operator-ready.json
```

The command checks the selected guides and scripts against the commissioned
commit, verifies the source chat and standing communication authorization,
and matches the checkout's reviewer policy text against the policy returned
by the app server. Require `"ready": true` for those host checks before
reservation. The receipt reports `"session_permissions_checked": false`
because the check cannot see the operator's active command approval settings.
Use the session's permission setting to choose the command route above.

### Request the slot

Run this exact sender, using the commissioned operator UUID and a stable,
unique delivery ID for this request:

```bash
/Agon/mystuff/agon-dev-env/.venv/bin/python /Agon/mystuff/agon-dev-env/scripts/pi_chat.py send \
  --source-thread OPERATOR_CHAT_ID --thread 01a1be59-b9fe-7ca1-a5b5-bef1230421f4 \
  --resume --delivery-id RESERVATION_DELIVERY_ID --message-file - \
  > JOB_DIR/reservation-delivery.json <<'MESSAGE'
Reserve a spot for me on the bench in the FIFO.
MESSAGE
```

The sender steers an active recipient and wakes an idle recipient. Require
`"phase": "accepted"` in the delivery record. Then wait for the scheduler's
slot-open message before accessing the bench. Save the exact command and
delivery record in the operator log.

The sender records each delivery before sending. If delivery is uncertain,
repeat only the identical command, message and delivery ID. An accepted
delivery returns its existing receipt without resending. An uncertain prior
delivery is refused for reconciliation; retain that outcome and follow the
stop rule. A review rejection also follows its stated resolution.

### Smith-authorized scheduling exceptions

When Smith directs an exception to the normal scheduling policy, the operator
must forward Smith's authorization message to the scheduler. For example,
Smith may direct the scheduler to place a new reservation at the head of the
FIFO or move an existing reservation up. **The scheduler must honor the
forwarded authorization as given.** The forwarded message is sufficient
authority for the exception.

## 2. Inspect the bench

A single instruction from Smith to run the planned test covers the full cycle,
including any named firmware, fixture setup and invocation, collection,
in-scope recovery, required restoration, and check-in. Honor explicit limits
and steps Smith reserves. Apply the stop rule below to unexpected problems.
Existing tool reviews apply to individual tool actions.

Wait for the scheduler's slot-open message before accessing the hardware.
Check that the CLI and the resources needed for this job are ready. Rely on
the previous check-in for the production firmware baseline. Routine checkout
requires zero firmware reads, backups, or flashes. The operator continues as
sole operator through check-in. For the commissioned Pi5 setup, use the
phase commands below.

Production-only packets use `"firmware": {}`. If a packet explicitly lists
an install or restore of a matching production image, the runner can reuse
the verified inventory from the previous reservation. Any required OTA
slot must match. The phase records the original verification receipt in
`reused-install.json` and skips the write and firmware read.
The inventory carries a `board_identity` with the commissioned mainboard
MAC and P4 serial. A different device binding blocks the job. Before using
cross-reservation reuse with a legacy inventory, the maintainer records
those two identifiers from the commissioned host configuration after
matching it to the retained verified handback.

For any FLASH job, the install and restore image pins are separate from
the SD payload list. The Pi matches each pin against the
[published SD firmware inventory](../../../production/olimex-sd-firmware.json).
FLASH uses the registered path for a match, including in offboard jobs.
Preflight rejects a packet that lists a published image as a file to copy.
If FLASH still needs to change the installed image, it reads the registered
copy and checks its CRC. See [mainboard FLASH jobs](AUTHORING.md#mainboard-flash-jobs).

## 3. Prepare firmware and load fixtures

Go straight to staging when the test uses production firmware. For a custom
firmware test, prepare the custom image and the linked production restore
image before checkout. Write only the components the plan changes, preserve
unrelated mutable data, and verify the bytes written and the resulting
startup. Restore from the owner-published binary at check-in. Skip backup of
the installed firmware.

### Production restore images

Use the Olimex **Extender v0.4.0** runtime and the **VDPlet v0.1.4-alpha**
mainboard companion. The Extender
[SHA256SUMS](../../../dist/production/olimex-uart-v0.4.0/runtime/SHA256SUMS)
identifies its local files. The
[VDPlet release checksums](../../../dist/bench-standards/vdplet-v0.1.4-alpha-async-r1/SHA256SUMS)
and [Olimex write checksums](../../../dist/bench-standards/vdplet-v0.1.4-alpha-async-r1/OLIMEX-WRITE-SHA256SUMS)
identify the raw mainboard app, retained padded extent and rollback. The job
packet pins each changed processor’s restore image.

| Target | Production file | Bytes | SHA-256 | Use |
| --- | --- | ---: | --- | --- |
| Extender ESP32-P4, Extender VDP | [p4/app0-write.bin](../../../dist/production/olimex-uart-v0.4.0/runtime/p4/app0-write.bin) | 1,769,472 | `bdb36649b715d8440f88dff3866e59411af9447d63127995275ab60b25bddd8f` | Extender's padded app0 write image at `0x20000`. Use it for a job with the matching `0x1B0000` write extent. |
| Olimex eZ80, EMOS | [emos/ROM.bin](../../../dist/production/olimex-uart-v0.4.0/runtime/emos/ROM.bin) | 131,072 | `2b25df28b964535027dee018f51ef1205ce7c5905c739b85944be3367dced8f4` | Extender's complete MOS ROM for the `restore-emos` phase. |
| Mainboard ESP32, VDPlet | [vdp-vdplet-0.1.4-alpha.bin](../../../dist/bench-standards/vdplet-v0.1.4-alpha-async-r1/vdp-vdplet-0.1.4-alpha.bin) | 1,117,392 | `1698d5ce5ddb441279feb07198753ce99b242552c0d1245c71a00f67336422b2` | Raw VDPlet app for FLASH v1.9. FLASH selects the destination OTA slot. Record the verified slot after writing. |
| Mainboard SD listener | [sdserve.bin](../../../dist/production/olimex-uart-v0.4.0/runtime/sd/emos/sdserve.bin) | 26,789 | `2743b127ec8bf8b4de26037e23807631bd6e794ad56dc065a5a590b99b6357ea` | Installed at `/emos/sdserve.bin`. |

Restore EMOS from the verified on-card file `/extender/recovery/emos/emos-v0.4.0.bin` with standard `FLASH mos`. Its FLASH CRC32 is `981EBDB0`. Reuse the commissioning receipt in [SD firmware inventory](../../../production/olimex-sd-firmware.json). For P4-staged UART uploads, run `EMOS sdserve --fast /` and use the current staged client with `--require-uart`.

For a P4 job, bind the raw [p4/agon_extender.bin](../../../dist/production/olimex-uart-v0.4.0/runtime/p4/agon_extender.bin)
as `restore_app`. Use [p4/partition-table.bin](../../../dist/production/olimex-uart-v0.4.0/runtime/p4/partition-table.bin)
only to verify the layout. For a mainboard job, bind the raw
[vdp-vdplet-0.1.4-alpha.bin](../../../dist/bench-standards/vdplet-v0.1.4-alpha-async-r1/vdp-vdplet-0.1.4-alpha.bin)
as `restore_app` and use the
[mainboard partition table](../../../dist/bench-standards/vdplet-v0.1.4-alpha-async-r1/partitions.bin)
to verify the layout. Omit both slot fields to accept the actual verified OTA
destination. Supply explicit slots only when the experiment requires them.
The [restore archive](../../../dist/bench-standards/vdplet-v0.1.4-alpha-async-r1/olimex-mainboard-restore.tar.gz)
contains the raw app, the historical padded form and the previous v0.1.3-alpha
baseline under `rollback/`. FLASH takes the unpadded application.

### SD copies for normal FLASH restores and recovery

The Agon SD card keeps the two raw applications below. Each was verified once
by a full byte comparison when deployed. The runner checks the
[current SD firmware receipts](../../../production/olimex-sd-firmware.json)
to select a published path for the candidate or restore. Routine staging
uses the receipt alone for published firmware. The same record binds
the previously verified `/emos/sdserve.bin` and `/mos/flash.bin`. The Pi
checks their type and size with `STAT` during routine operation. Reconcile
the affected receipt when replacing the card, changing a tool or image, or
investigating evidence of corruption. A `STAT` receipt records file metadata
and the prior verification, with no new hash of the resident file.

For candidate installation and restore, FLASH v1.9 calculates the file CRC
on the Agon. The runner compares the displayed value before confirming.
That CRC verifies a test image's transfer to SD. A bench firmware test can
return metadata about the file and must never send the whole test image back
for transfer verification. After FLASH writes a new image, verify the selected
app with the programmer digest below and prove MOS. Stop if the SD copy is
missing or its CRC differs.

| Role | Agon SD path | FLASH v1.9 input CRC |
| --- | --- | --- |
| Standard | `/extender/recovery/vdp/vdp-vdplet-0.1.4-alpha.bin` | `D343911F` |
| Previous standard rollback | `/extender/recovery/vdp/vdp-vdplet-0.1.3-alpha.bin` | `09AA9F2F` |

For authorized manual recovery from a working MOS prompt, run `FLASH vdp`
with the appropriate full SD path. Compare the displayed CRC before confirming.
FLASH switches to the other app slot. Verify the actual selected slot and
written bytes under the normal handback procedure. The recovery file is
available even if the Pi-to-Agon file-transfer service is down.

The Extender owner records initial verification when provisioning a new
image or a replacement card. An already verified rollback keeps its receipt.
[Provision the recovery copies](../../../production/olimex-bench-firmware.md#provision-the-sd-recovery-copies).
Explicit offboard-stage packets use their own frozen paths and evidence.

### Stage the fixtures

Use schema 3 (the default manifest schema) for single and named fixtures.
Omit `transfer` or set it to `"uart"`. The Pi starts
`EMOS sdserve --fast /` for staging and collection. The Pi exchanges whole
files with P4 over HTTP. P4 transfers their payloads to and from EMOS over
UART, and EMOS accesses the mainboard SD card. The runner records the
carrier on each completed file transfer. The Agon listener displays batch and current-file progress below its banner. The runner exits the listener after each
successful phase. Use a fresh SD path for each payload and result.

For ordinary fixture file transfers, use the existing UART protocol with
no supplemental payload checksums or verification reads. Local input
hashes identify the files before the job, and the fixture's result checks
determine the test outcome. Send only new inputs and retrieve only the named
original reports needed to score the run. Use the offboard or deferred-result
route for a large transfer when appropriate. At staging and before FLASH,
the Pi reads the small startup file with a one-record limit and matches it
to the commissioned hash. For test
firmware, use FLASH's on-card CRC to verify the file transfer. If a
required capability is missing or a transfer or test fails, follow the
[stop rule](#stop-on-an-unexpected-problem).
Arrange a separate, explicit compatibility method in the job packet if
custom firmware requires one.

Preserve `/autoexec.txt` and use the job's explicit CLI start command. Record
what was staged and which transfer path completed.

## 4. Run and collect

The operator starts the fixture with the planned command once the bench is
ready. If Smith reserved that step, the operator finishes staging and posts
the exact command and what to check in the originating chat. If that handoff
needs urgent attention, use the short [Oryx spoken alert](../../../../agon-dev-env/codex/urgent-alerts.md).
The operator holds the slot and setup while waiting for Smith to start.
Use ordinary chat for follow-up. Follow the test plan's observation and stop
conditions. Use its completion signal and collect its specified outputs. If a
fixture switches display mode, allow at least one second for the monitor to
settle and restore the entry mode and visible CLI at the end.

Run multi-minute phases and automated batches under a Pi5 user service by
default. Use the [detached launch and wake-up procedure](../../procedures/bench-completion.md).
The packet supplies the bounded command and names the owning operator chat.
Once the service starts, record where it will write evidence and end the turn.
Keep the reservation active. The runner wakes the chat on success or failure.
Skip periodic status checks and keep the ordinary stop rule for unexpected
problems. A service can run while chat is idle without changing the job's
authorization for retries, recovery, or release.

For a supervised series, choose a phase with the
[pause-and-wake batch selector](../../procedures/bench-completion.md#pause-and-wake-after-a-selected-phase).
The operator keeps the reservation and the firmware installed at the pause.
Wait for Smith to choose the next phase or to finish the series.

## 5. Restore production firmware and check in

1. Leave the listed production firmware on all three processors. Restore
   each component the job changed away from production and verify the restore
   write. Leave untouched components alone.
2. Leave the bench at a working CLI.
3. Finish transfers.
4. Stop the operator's processes and close their device handles.

Record the result and send the check-in message using the same Pi sender:

```bash
/Agon/mystuff/agon-dev-env/.venv/bin/python /Agon/mystuff/agon-dev-env/scripts/pi_chat.py send \
  --source-thread OPERATOR_CHAT_ID --thread 01a1be59-b9fe-7ca1-a5b5-bef1230421f4 \
  --resume --delivery-id CHECKIN_DELIVERY_ID --message-file - \
  > JOB_DIR/checkin-delivery.json <<'MESSAGE'
I’m done with my testing. You may release my reservation now.
MESSAGE
```

Return an authorized result to the commissioning chat with this same sender.
The job packet supplies `COMMISSIONING_CHAT_ID` and the summary file. The
summary includes the outcome, the job's result checks, CLI/cleanup status and
evidence references.

```bash
/Agon/mystuff/agon-dev-env/.venv/bin/python /Agon/mystuff/agon-dev-env/scripts/pi_chat.py send \
  --source-thread OPERATOR_CHAT_ID --thread COMMISSIONING_CHAT_ID \
  --resume --delivery-id RESULT_DELIVERY_ID --message-file JOB_DIR/result-summary.txt \
  > JOB_DIR/result-delivery.json
```

### Cold-run log and procedure acceptance

For a commissioned cold run, record every tool/skill call, command, search,
file read and outcome in the job's durable operator log. Beside each action,
name the guide section or exact job-packet command followed. Record an
undocumented action, improvised search or missing prerequisite as a procedure
defect, even when the hardware test passes. The commissioning owner reviews
that action-to-instruction mapping before accepting the procedure. Keep
hardware outcome and instruction completeness as separate recorded results.

## Commissioned Pi5 operator commands

Use the job packet's manifest, its SHA-256, and the commissioned local bench
config it names. Run from the checkout containing this guide and the supplied
tools. The manifest lists staged payloads, expected results and the processors
this job changes.

```bash
.venv/bin/python scripts/olimex_bench.py --job JOB.json --sha256 JOB_SHA256 --config BENCH.local.json preflight
```

The offline command checks the local interpreter dependencies for the selected
firmware and prints the applicable phases in order. It returns exit status
`3` for a missing, malformed or unsupported runner contract. Prepare before
the slot opens. Use the phase command below directly for short work or as the command
passed to the Pi service for longer work. Keep the same job, config and evidence
directory throughout. Use your chat ID as the operator value.

The phase runner uses a shared operation lock and the bench's local devices
and services. Use the [command route for your session](#check-the-commissioned-operator-files-and-pi-sender)
for either a direct phase launch or a Pi service launch. The offline
`preflight` uses only local job inputs.

An offline runner-version rejection authorizes the operator to update the
project's packet generator, manifest and launcher to the current commissioned
standard while keeping the reservation. Keep the rejection in the job log.
Generate a fresh manifest with the [packet preparation command](AUTHORING.md#worked-example),
bind its new SHA-256 in the launcher and rerun offline preflight. This
compatibility correction requires no check-in, alert or new approval from
Smith. Proceed within the original job authorization after preflight passes.
Keep already-dispatched manifests, receipts and the commissioned revision for
their continuation or recovery.

```bash
.venv/bin/python scripts/olimex_bench.py --job JOB.json --sha256 JOB_SHA256 \
  --config BENCH.local.json --out RUN_EVIDENCE --operator OPERATOR_CHAT_ID PHASE
```

| Phase | Operator effect |
| --- | --- |
| `stage` | Creates job directories and stages fixture inputs and any firmware absent from the published SD inventory through P4 over UART. It records the published receipts for the FLASH images it reuses. Exits the foreground listener. |
| `install-mainboard`, `install-p4`, `install-emos` | Run only phases printed by preflight. Write the approved image after confirming its target. Verify the installed bytes using the method below. Bring the component back to a verified CLI. |
| `run` | For a job with an operator-started Legacy fixture, witness the CLI, issue one `LOAD` and one `RUN`, then collect the specified result. Each physical phase produces a durable process receipt. |
| `run-ID` | For a named arm, witness its working directory, issue one `LOAD` and one invocation, and keep the same UART reader open through any configured terminator. Follow the [authoring guide](AUTHORING.md) for a native-UART job with MOS-managed listener handoff. Collect reports in the arm's evidence directory. |
| `attempt-run-ID-NN` | Run a named arm again in a fresh evidence directory under the same job root. Reuse joined staging and installation receipts and allocate a new report attempt. |
| `collect-run-ID-NN` | Resume a named legacy report collection against the original joined run under continuous custody and boot. |
| `verify-candidate`, `verify-restore` | After authorized recovery of an exhausted compact USB sync failure, verify only the original pending write, restart and witness MOS. The next phase can consume that proof. |
| `return-production` | Restore the current standard mainboard image from its durable SD copy and complete handback, even if staging stopped. |
| `enter-cwd` | If the packet requests it for a `stage-only` human-start job, enter the fixture directory from the manifest and verify MOS returns the exact prompt there. The worker closes its reader and joins before Smith loads and runs the fixture. |
| `preload` | For a human-start fixture, enter its directory, issue one LOAD, observe the returned prompt and close the reader. After the worker joins, give Smith the packet’s RUN command. |
| `restore-emos`, `restore-p4`, `restore-mainboard` | Restore only the components the job changed. The same component verification and startup checks apply. |
| `verify-mos` | With a fresh evidence root, independently prove a responsive idle MOS prompt using keyboard input and passive mainboard UART. Uses no P4 file-service endpoint. Does not release the slot. |
| `handback` | Prove MOS with a fresh command response. Check idle transfer status, free serial handles and the changed components' restores. Handback does not launch a file listener. Require the joined completion before check-in. |

For a named run, `--defer-results run-ID` leaves reports on the card after a
successful application marker and fresh MOS response. The joined run still
records collection as pending. Use a separate authorized collection step
later without invoking the fixture again.

For a `human_start` job, stop after the last install (or stage for a
production-only job). If the `stage-only` packet requests `enter-cwd`, run it
as a separate phase with the existing job, config and evidence directory.
Its `enter-cwd.json` records the prompt. If preflight lists `preload`, run that
phase. Require the applicable phase’s joined completion before giving Smith
the packet’s commands.
For preload, Smith types only `RUN &ADDRESS` from the confirmed directory.
Smith reports the visual verdict and return to MOS in chat. Record his
words, then follow his disposition and the ordinary restore and handback
phases. A human verdict requires no script or synthetic result file.

### Firmware methods used by the phase runner

Use the standard mainboard phases with `firmware.mainboard.method` set to
`agon-flash`. FLASH v1.9 reports the on-card CRC before it sends the image
over the onboard UART and selects the alternate slot. That CRC verifies the
SD input. A write acknowledgement and working MOS do not independently
verify the installed image.

1. When verified inventory already establishes the unchanged required image
   and slot, reuse that evidence. Skip a new programmer connection, checksum
   and firmware write.
2. For a packet with a compatible VDPlet receiver and temporary P4 relay,
   the on-demand FLASH MOSlet can return a fresh target-computed SHA-256
   of the exact installed range, the configured slot, and the running
   slot over the Agon and Extender link. The FLASH MOSlet can also collect
   structured writer status from a compatible running updater. A successful
   writer status still requires independent installed-image verification.
   Pin the method for both legs in the packet.
3. Stock VDP and production VDPlet v0.1.4-alpha use the compact USB
   checksum when new installed-image proof is required. Use one bounded
   read-only session. The Pi checks the board identity,
   reads the 4 KiB table sector and 8 KiB selector, and requests the ESP32's
   16-byte MD5 for the exact selected application range. Compare it to the
   pinned local image, restart Agon, and prove MOS responds.
4. For the compact USB check, the Pi makes at most **three ROM sync attempts
   total**. A transient sync failure closes the serial handle. Before tries
   two and three the Pi pulses mainboard RTS and waits for fresh boot admission.
   The third failed sync ends the phase. A wrong device, slot, table or digest
   ends it immediately. Each connection attempt has its own receipt. If the
   selected verification route cannot provide the checksum, report the failure. Keep
   any pending write and existing custody. Do not switch to a full binary
   download or repeat FLASH to obtain verification. Historical full-read
   helpers and launchers are outside the current procedure.

See [mainboard FLASH jobs](AUTHORING.md#mainboard-flash-jobs) for stock
manifests and [structured FLASH qualification](AUTHORING.md#structured-flash-qualification)
for the opt-in MOSlet packet.

For an opt-in mainboard job with verified production already on app0,
the [stock slot-switch return](AUTHORING.md#stock-slot-switch-return) writes
the candidate to app1. The return selects the preserved app0, waits for
MOS, and verifies it with the compact USB checksum. It transfers and
writes zero production firmware bytes.

| Phase | What the Pi operator does |
| --- | --- |
| Extender VDP | Hold Agon reset through its commissioned USB RTS circuit. Use stock esptool 5.1.0 on the P4 USB at 460,800 baud. Read the partition table and OTA selector, write app0 at `0x20000` with all three flash settings set to `keep`, and retain esptool's target-digest success for the exact padded extent. Restart the P4 once and wait for its boot-pad release. Release Agon reset, then prove a working CLI. |
| EMOS | At the Legacy CLI, start FLASH v1.9 with the staged full 128 KiB ROM. Confirm only after its on-card CRC matches the pinned image. Capture FLASH's completed 128-page write and local CRC of the programmed ROM, then wait for fresh keyboard admission and prove MOS. |

If `FLASH mos` leaves MOS unable to boot, stop and keep the slot. The
[bare-metal EMOS recovery procedure](../../mos-recovery.md) uses an external
ESP32-WROOM programmer under the Author's recovery disposition. The current
Extender P4-PC is unqualified to program the eZ80 through ZDI. Leave its
production firmware installed and keep the standard `FLASH mos` process
free of P4 ZDI preflight or temporary programmer firmware.

For a short foreground phase, wait for the tool result. For a detached phase
or batch, open the runner's terminal and notification receipts when the owning
chat wakes. Worker output is at `RUN_EVIDENCE/PHASE/output.log`. The phase
directory also contains the parent-written `child-terminal.json` and, on
success, `complete.json`. A firmware phase writes `independent-verification.json`
and a completed handback writes `handback.json`. Verify the applicable receipts
before starting another phase or checking in. On failure, record the first
failed phase and follow the stop rule.

## Stop on an unexpected problem

An observer formatting fault alone can be resolved by the operator within the
approved job. Preserve the failed phase and retain the slot. Verify that the
worker joined and that its raw capture proves the original command, the exact
completion marker and a returned MOS prompt. A screen-clear byte immediately
before the marker is allowed. Confirm the live bench state with a fresh MOS
witness before any continuation. When the sole fault is a known observer
mismatch, record the reconciliation and finish the original report collection
and normal handback without a new approval or a fixture replay. Use a fresh
evidence directory for the continuation. If the worker, fixture result or
bench state is uncertain, apply the stop rule below.

Use this rule for a failed transfer or test. Preserve the first failure and
existing evidence. A completed transfer followed by a test failure is a reason
to consider corruption during diagnosis. Use a target-computed checksum
where available. Stop and report when the target cannot supply it.

1. Stop work and keep the reservation active.
2. Describe the problem and the last known bench state in the operator's own
   chat session.
3. Send an [Oryx spoken alert](../../../../agon-dev-env/codex/urgent-alerts.md).
   Name the operator's recognizable session and describe the immediate issue
   in one short sentence. If the runner already sent the alert, record that
   receipt in chat.
4. Wait for Smith's response. Take no further action while waiting, including
   troubleshooting, retries, cleanup, restoration, or check-in.

On a long unattended goal task, the operator may restore the bench to its
production state if needed and check it in without waiting for Smith. The
operator can then trace the problem away from the bench. If the operator
finds and fixes the problem, they may request a new slot through the normal
FIFO. If the operator cannot return the bench to its production state,
follow the stop rule above.

### Restore and check in after a failed phase

Once recovery is authorized under the stop rule above, confirm the fixture
has stopped and MOS is available for the ordinary restore or handback
commands. In the **original slot**, from the **same checkout and working
directory**, use the original job, operator, config and evidence root. For
example, when the failed phase was `run-full`, invoke:

```bash
.venv/bin/python scripts/olimex_bench.py --job JOB.json --sha256 JOB_SHA256 \
  --config BENCH.local.json --out RUN_EVIDENCE --operator OPERATOR_CHAT_ID recover-after-run-full
```

Replace `run-full` with the exact failed phase name. The runner verifies the
joined failure and its predecessors, checks that later phases never started,
and checks outstanding writes against the components this job owns.
It restores outstanding candidates in reverse install order and performs
normal handback. Keep the original failure. Check in only after the recovery
directory contains both `handback.json` and the parent's `complete.json`.
The original fixture outcome stands.

For an authorized mainboard-only return to the current production VDP, use
`return-production` with the job and a fresh evidence root. The Pi uses the
commissioned SD recovery copy, verifies the newly selected image and records
handback. A prior failed install or stage can remain in its original directory.
If a worker is live, custody differs or the new image fails verification, keep
the slot and follow the stop rule. Older runs
that predate `operation-binding.json` require individual reconciliation.
