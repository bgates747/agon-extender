# BENCH-027 — Return to production VDPlet by selecting its OTA slot

Investigate keeping the approved production VDPlet image on app0 and using
app1 for temporary Olimex firmware. At handback, the runner would select
the preserved app0 and reboot without rewriting the production application.
Measure the time saved and identify a recovery path for candidates that
cannot answer a slot-selection request. Smith approved offline implementation.

Extender owns the bench workflow, inventory, timing comparison and its
Agon FLASH fork. The VDPlet owner supplies the running VDP updater and
ESP32 boot semantics. At this stage, Smith authorized offline investigation
and documentation through the review point, before code changes or bench work.

## Starting point

The existing [Olimex procedure](../operations/olimex-bench/README.md#production-restore-images)
uses `FLASH VDP` to write an app image from SD to the inactive OTA slot
and select it for boot. If app0 is active, installing a candidate selects
app1. The next ordinary FLASH write then targets app0. The [stock-table
VDPlet task](../../../agon-vdplet/docs/tasks/VDPL-056/TASK.md) records the
compatible layout and its separate executable-store region. The current
runner verifies selected slot and image identity after a write. Its
ordinary restore rewrites production from its durable copy on the card.

The existing FLASH fork and [BENCH-024 verified OTA work](BENCH-024.md#ownership-and-starting-point)
already separate staging an application from activating it. The fork's
`vdp-activate` uses a verified write receipt tied to the running VDP boot,
so that private command is unsuitable for returning to an app0 preserved
across a candidate boot. The retained upstream VDP source also has a
switch-to-other-slot operation that writes OTA selection metadata and
reboots. Check whether the exact bench builds retained this operation and
whether their error and reboot behavior can support the runner's handback.

The BENCH-025 pause pilot recorded **78.7 seconds** from restore supervisor
start to worker join for one 1,117,392-byte production image on Olimex.
That observation includes FLASH, restart, verification and MOS response.
Handback ran separately. Use it as a historical reference for the matched
timing comparison. The local source records are the pilot's
`restore-mainboard/supervisor-started.json` and `child-terminal.json`.

## Investigation checklist

- BENCH-027-001 [ ] Pin the current Agon FLASH utility, stock and controlled
  VDP updater builds, partition table and standard runner. Trace which
  actor chooses the write destination, updates OTA selection and decides
  which application actually boots. Record any first-boot confirmation
  or rollback behavior that could change that decision. Identify which flash
  regions an install and a selection-only operation would change.

- BENCH-027-002 [ ] Compare existing supported selection commands with a
  small explicit command in the Agon FLASH utility and controlled VDP
  updater. For a command issued on the eZ80 MOS CLI, trace the request
  through the onboard MOS-to-VDP UART0 to the running mainboard ESP32 and
  back. Identify which stock and custom candidates could serve the command,
  what the Pi runner can observe through existing paths, and which
  components would need changes. Keep normal FLASH writes within the
  current bench policy. Record any other approach as a proposal for Smith's
  decision before changing that policy.

- BENCH-027-003 [ ] Design the operating sequence for production app0 and
  candidate app1. Cover the one-time provisioning of a verified app0,
  the first candidate install, repeats using the installed candidate, and
  replacing a candidate while app1 is active. Show how the runner gets
  back to app0 before the next ordinary FLASH write and how it prevents
  candidate writes from touching the reserved production slot. Include
  updating production itself and following the ordinary verified restore
  path when the preserved copy is unknown, missing or invalid.

- BENCH-027-004 [ ] Propose the proof and bookkeeping for selection-only
  handback. Keep a board-bound receipt for the production app0 image and
  invalidate it when an operation may have changed that extent. The Pi
  records requested slot, confirmed running slot, fresh MOS response,
  and the image evidence used for handback. Prefer the qualified onboard
  runtime proof where available. For stock, retain the current compact
  USB verification when needed. Keep normal handback free of whole-app
  readbacks and repeat transfers of production firmware. Preserve both the
  stock partition table and the VDPlet store, including the FLY-16 contents.

- BENCH-027-005 [ ] Document failure and recovery cases. Cover a candidate
  that crashes before it can answer, a selector update interrupted by power
  loss, a reboot into the wrong slot, missing or mismatched production proof,
  and a stock candidate without the selection command. Identify what the
  Pi runner can determine from each receipt, when the operator retains
  custody, and which existing recovery path remains usable. Timed fixture
  execution, EMOS, P4, startup and unrelated SD data stay outside this design.

- BENCH-027-006 [ ] Specify a matched comparison on the same Olimex board
  and firmware pair after separate bench authorization. Time from restore
  request to verified MOS and then to completed handback. Show FLASH write,
  selector update, reboot, proof, and transfer time separately. Count image
  bytes sent, application writes, and USB operations. Test two consecutive
  candidate installs with production returned between them. Require that
  app0 remains byte-identical through both cycles, that app1 is the only
  candidate application destination, and that the stock table and VDPlet
  store are preserved.

- BENCH-027-007 [ ] Return a recommendation with the supported route,
  component owners, measured or estimated savings with the basis identified,
  compatibility and recovery limits, and a bounded implementation and
  qualification plan. Stop for review before commissioning changes.

- BENCH-027-008 [ ] Trace interactive prompts, validation, writer results
  and exit status for scripted VDP and EMOS flashing in stock FLASH, the
  existing fork and the bench runner. Propose an explicit noninteractive
  path. The Pi runner supplies intent, the expected image identity and the
  target. FLASH validates before writing and exits with a machine-readable
  failure and nonzero status for an input mismatch or other detected error
  where MOS can observe an exit. Determine how the runner obtains the
  terminal result when a successful update resets the processor or a
  failure prevents a normal return. Interactive prompts can remain in the
  human-invoked path. Keep the distinction between input validation, write
  result and post-reboot identity.

- BENCH-027-009 [ ] Compare utility-controlled and Pi-controlled reset for
  slot selection and VDP and EMOS writes. Smith prefers the runner to issue
  the reset through the mainboard USB programmer. Specify the success
  receipt needed before a commissioned RTS pulse, the flash-safe failure
  behavior, and which VDP receiver changes are needed to defer reboot.
  Require fresh boot and MOS proof after the pulse.

## Decisions for review

| ID | Decision | Initial position |
| --- | --- | --- |
| BENCH-027-D01 | Which component should expose selection, and how should the runner prove the result? | Prefer an existing supported operation if one qualifies. Otherwise evaluate a selection-only command using the existing MOS-to-VDP path and a fresh boot witness. |
| BENCH-027-D02 | Which candidate builds should use this workflow? | Begin with controlled builds that can select app0 and have a credible recovery route. Keep stock or incompatible builds on the ordinary restore workflow until qualified. |
| BENCH-027-D03 | How should production app0 be updated or reprovisioned? | Treat production updates as explicit maintenance. Establish a new board-bound app0 receipt before resuming ordinary candidate installs. |
| BENCH-027-D04 | How should externally scripted VDP and EMOS flashes report their outcome? | A distinct noninteractive entry point accepts the runner's intent and pinned identity. A mismatch aborts before writing. The caller gets the first detected error and a definitive result before any reset that prevents a normal exit. |
| BENCH-027-D05 | Who resets after writing or selecting? | Prefer the Pi runner after it has durably recorded a successful result. Use the commissioned RTS reset of the eZ80 and mainboard VDP. The existing stock VDP switch reboots the ESP32 internally. Defer that reboot only through a receiver path designed for host-controlled reset. |

## Offline findings

### The retained builds already include the alternate-slot command

The upstream Bistromathics v2.16.0 tag resolves to
`c7ac293d2aa81ddfa693390549bcd909069c8fc3`. The released VDPlet source
archive, R32 export and private FLY-16 export contain that exact updater
source, SHA-256
`abd2b681282afb9cab1b6f0ea493202e32d65bf7f0041726bcd81b3246f0714a`.
The Agon MOS VDU route passes the request to the mainboard VDP. Its updater
dispatcher routes subcommand 2 to `switchFirmware`. After unlock the ESP32
selects the slot alternate to the running partition, writes the OTA
selection metadata, and calls `esp_restart()`. The switch sends no app
payload and issues no app, partition-table or VDPlet-store write. It
prints an error if selection fails and still calls `esp_restart()`.
That behavior can verify neither the expected target identity nor success
before a host-controlled reboot.

| Exact retained image | App SHA-256 | Offline evidence |
| --- | --- | --- |
| Production VDPlet v0.1.4-alpha | `1698d5ce5ddb441279feb07198753ce99b242552c0d1245c71a00f67336422b2` | Published app and ELF hashes match the release manifest. Published linker map retains the slot-switch helper and updater dispatcher. |
| Bistromathics v2.16.0 published binary | `b807beef35823b13a0a056f11b7464cd1b1c6356dce0e4098b78ebe059ded35f` | Retained release digest matches. The raw app's updater dispatch through the case-2 call is byte-identical to the symbolized Olimex stock build. The switch helper has the same control flow and diagnostic references, with adjusted call displacements. |
| Bistromathics Olimex stock comparison build | `02c59b882d5d4289dd373e85020e6554dbe7193a222e60861338d8064a36910f` | Retained linked dispatcher calls the slot switch. Disassembly identifies the ESP32 running-slot query, alternate-slot query, boot selection and restart calls. |
| R32 used in the BENCH-025 pilot | `85a8f7ffe06ea0874626c52247a4171e46c03381e4f828a5b47f311272e9595e` | Exact app digest, retained export and linked updater symbols. |
| Private FLY-16 trace image | `ff5deab3bda3072bf6d1ac618c63dc977fb9fc650cfc3c706d3abe959fddbf5e` | Exact app digest, retained export and linked updater symbols. This is also the last host-recorded verified Olimex app at investigation time. |
| VDPL-064 controlled candidate and proposed return | `4a4bc650e3a51b13f3d89df78dcb12292b0e236e0e05c93215e77b0ecc548480`, `edf8abcb2685703fe52efd79ad79d321fc20bc7c9339466bee26d27dfc8f144c` | Both exact apps retain the old switch in source and linked symbols. Their structured write path publishes status before the receiver's existing automatic reboot. |

This establishes the compiled capability for the listed artifacts. A live
slot switch and handback remain unqualified for those exact images. The
private [BENCH-024 route](BENCH-024.md#qualified-fallback-operation) proved
that a controlled receiver can separate activation from restart, using a
write receipt that applies within the running boot. That receipt
restriction still prevents its existing fork command from reselecting a
preserved production slot after booting the candidate.

### Scripted FLASH and reset

The commissioned stock FLASH v1.9 SD binary is pinned at SHA-256
`480b476703b798cf8d93294cac42d77cad93f7747003b061520b86685c75eb57`.
The structured fork reviewed here is commit
`295a929328f81a55e99bbdf7a6b48fb46495efc5`.
Stock FLASH v1.9 computes the input CRC. Its `-f` flag suppresses the
display and confirmation, with no argument for the caller's expected CRC.
Ordinary bench FLASH has the Pi compare the displayed CRC with its pinned
local artifact and inject `y`. The fork's structured `record` command
still uses that input handshake. Its structured VDP writer reports a
receiver verdict and slot, and its structured EMOS writer reports the
written ROM CRC and status from RAM. These are building blocks for a
noninteractive entry point. An unqualified `-f` invocation would lose
the expected-input comparison.

For scripted use, the Pi should journal the operation, then invoke FLASH
with an expected image length and input CRC derived on the Pi from the
already SHA-256-pinned artifact. The eZ80 utility compares the on-card
input before dispatch or erase. For EMOS it also validates the buffered
ROM it will write. A rejected input can emit a structured error and
return nonzero to the working MOS. The running VDP receiver must report
the actual write or selection result. After EMOS erase begins, a
detectable failure should emit the RAM-resident terminal record and
stop. The Pi fails the operation even if the old MOS can no longer
receive an exit status. Missing or mismatched status blocks the reset
and handback and preserves the original outcome for recovery.

The reset changes material behavior. Stock MOS FLASH jumps to `RST 0`
after writing, and the stock VDP writer and switch reboot only the ESP32
from inside the receiver. The Pi's [commissioned RTS pulse](../bench-reset.md#host-reset-command)
resets both the eZ80 and mainboard VDP through the USB serial adapter,
leaving the P4 running. It uses control lines without entering the
programmer session or moving image bytes. The [structured EMOS path](../operations/olimex-bench/AUTHORING.md#structured-flash-qualification)
already keeps the writer in RAM while the Pi captures the written-ROM CRC
over passive serial and then pulses RTS. Extend the same ordering to a
controlled VDP request that acknowledges successful selection and waits
for the Pi. The stock switch cannot honor that ordering because reboot
is inside the receiver. Keep the interactive and ordinary stock routes
available for compatibility. A shared reset alone does not change the
selected app or recover a candidate that cannot service the command.

Recommended implementation for review is a small scripted entry point
in the existing FLASH fork and a controlled VDP option for explicit slot
selection and terminal acknowledgment without auto-reset. Reuse the MOS
writer's existing RAM receipt and RTS restart sequence. Keep proof of
input, result and actual boot separate, and qualify the preserved app0
path before the runner admits it.

The next section records the approved offline contract. The pilot below
records the subsequent authorization for the physical test.

## Frozen offline implementation contract

Smith approved the existing FLASH fork, explicit noninteractive validation,
and Pi-controlled RTS reset. Extender owns FLASH and the standard runner.
VDPlet owns the mainboard receiver and its offline qualification. Use
isolated source checkouts. Stop before deployment, live reset, or bench
testing. The stock commands and production EMOS stay available unchanged.

- BENCH-027-010 [x] Add explicit scripted FLASH entry points. Pass the operation
  ID, component, SD path, exact expected length, input CRC32 and target app
  slot for VDP. Compare size and CRC before arming, sending or erasing.
  Keep the first detected failure. Use the existing P4 status record or
  RAM UART0 ROM receipt, and return nonzero when MOS can receive an exit.
  Stop the writer after the EMOS terminal receipt and leave reset to the Pi.

- BENCH-027-011 [x] Qualify host-controlled VDP operations against the existing
  Legacy updater namespace. Use an argument-free capability probe before
  sending argument-bearing commands. A controlled receiver validates an
  explicit inactive target for a write and waits for RTS after selection.
  A selection-only request verifies the exact pinned app0 SHA-256 on the
  ESP32 before setting boot metadata, and waits for RTS. Failure or missing
  receipts leave the Pi at the existing stop boundary.

- BENCH-027-012 [x] Add opt-in runner support. Record intent, accept only the
  correlated terminal result for the requested action, close capture ports,
  then pulse the commissioned RTS and prove fresh MOS and the intended
  VDP image when applicable. In a preserved-app0 series require a verified
  app0 production entry and explicit app1 candidate target. Restore by
  selection, with no second app write or restore payload. Leave ordinary
  replacement on the existing path. A preserved series requires a controlled
  app0 and a controlled candidate. A receiver without the capability exits
  before sending or selecting; provisioning is outside this offline scope.

### Receiver wire contract

Reuse the Legacy `17 00 A1` updater prefix (hex), the VDPL-064 callback
record format, and little-endian integers. Leave legacy subcommands
unchanged. `24` takes no arguments and returns kind `B5`, tag zero and
value `0x0101` for this contract. `25` takes a nonzero `u16` tag, target
slot `u8` and byte count `u32`. It arms the next ordinary `01` stream
after unlock, requiring the requested target to be the inactive app
and agreeing with configured/running geometry and exact stream length.
`B6` acknowledges the arm with value zero, `C6` rejects it. Existing
`B4/C4` reports the terminal outcome on that same tag. For this arm
`B4` means the configured slot is confirmed and the receiver is waiting
for external reset. It does not self-reboot. Keep old arm `23` behavior.

`26` takes a nonzero `u16` tag, target slot `u8`, byte count `u32` and
32 SHA-256 bytes in digest order. Verify the inactive target's range before
changing the selector, check the configured slot afterward, and reply
`B7` with the selected slot or `C7` with a nonzero error, on the same
tag. The receiver performs no application write and does not reboot on
either outcome. Bound hashing and frame ingress. The eZ80 adapts the
result to existing P4 record kind 2 with error `u16`, slot `u8`, and
reboot flag zero. The Pi uses an independent post-reset proof.

## Offline implementation result

| Owner | Exact revision | Offline result |
| --- | --- | --- |
| Extender, FLASH fork | `d97b9c1e5e1d8fc74910f1c0d609212becceedcb` | AgonDev built the MOSlet at `0x0b0000`. Native protocol, five verified OTA cases, and sanitized scripted-command checks passed. The command checks exercised wrong CRC, header and length, missing or short files, and an unsupported receiver before dispatching a write. |
| Extender, bench runner | `ad58dbcde61f871d8ec49a6730373746953e385a` | 198 Olimex tests passed, including correlated status, CRC failure, wrong slot, unexpected reboot, missing reply, and the preserved-app0 staging and selection flow. |
| VDPlet, mainboard ESP32 | `3e487d8a8c141a0627b660200004de7f8f9435fb` | Both exact images linked. Sanitized receiver tests completed two modeled app1 installs and app0 returns and checked preservation of app0, error handling, and legacy reboot behavior. See VDPlet qualification `e29c536b1077f02ab88ea562dcfa84bee0d3b624`. |

The 29,716-byte `flashproof.bin` is pinned at SHA-256
`fb439e25c48c8003b5dd8ec918a2b7d5c1b67d310f511f25ac787d7fc1311341`.
The map places static data through `0x0b7c52` and the stack top at
`0x0b8000`, a 942-byte gap. This is a link-time measurement. The MOSlet's
peak stack use and the physical RTS boot boundary remain to be measured.

Both controlled VDP apps are 1,123,808 bytes. The app1 candidate digest is
`3b31099917c8af903a4efa95a49b62f9c2b2dda1f6e37097eed27628e46ccc14`.
The proposed app0 return digest is
`503555491d65c4007d61cd14465bf188a163411d3366849b869ecaee84f0599f`.
Both retain the published partition table. The on-demand FLASH MOSlet
uses the existing EMOS services and P4 relay.

The exact offline packet `c4f448aca8d14ef57cee5c57a7760ea14c8c932b0eb2bb029b64c006bb308a5a`
passed board-bound preflight against a simulated app0 handback. The plan
was `stage`, `install-mainboard`, `run-direct`, `restore-mainboard`, and
`handback`. A missing ready claim, reversed slots, and a missing runtime
proof leg were rejected. A legacy VDP packet and the scripted EMOS-only
packet also passed offline. Private packet, pins and test logs are in the
local `agents/bench-027/offline-r01` evidence directory.

Before live testing, provision the exact controlled return image in app0
and record its verified handback. Provide the compatible P4 relay for the
preserved-app0 series. The approved production VDPlet release and shared
checkout retain their current selection. The timing comparison and live
recovery cases remain open.

## Authorized Olimex pilot

Smith authorized this pilot with a stop at the first failed phase and the
reservation held for review. Verify or provision the exact controlled
return image on app0. Install the candidate on app1 and select app0 without
an application write. Repeat both operations using the same staged inputs.
Require fresh MOS, selected slot and running-image proof after each reset.

Use the v0.4.0-derived temporary P4 relay and bind FLASH to the exact
installed v0.4.0 EMOS ROM and matching link map. Keep EMOS installed.
Record selector, MOS and independent proof times using the Pi monotonic
clock. Instrument the FLASH MOSlet's write and selection commands with a
stack fill and record the observed high-water mark at the correlated
terminal result. The sample covers command entry through result preparation.
CRT startup, subsequent cleanup and the separate image proof are outside
that measurement. Keep the qualification evidence and actual grant in
the local `agents/bench-027/pilot-r01` record.

Pilot r01 stopped before the first mainboard FLASH. The temporary P4
relay installation passed its target digest and MOS check. The first
fixture file copied successfully with the relay installed. The P4 then
reported `error=4, remote=5, filesystem=0` while staging `flashproof.bin`
over UART and retained its transfer state. The worker joined and the
Olimex grant remains active. The last verified mainboard image is
production VDPlet v0.1.4-alpha on app1, and EMOS v0.4.0 is intact.
The controlled app0 installation, both cycles, and the measurements
remain pending.

Smith returned to MOS with Escape and verified a directory listing. At his
direction, continuation r01 matched and discarded only the original P4
PUT, confirmed idle state and a fresh MOS response, and reused the staged
fixture. The single retry of `flashproof.bin` failed with `error=4,
remote=8, filesystem=0`. The retry PUT and its evidence were retained.
No later phase started. The workers joined and the original Olimex grant
remains active for review.

### Transfer failure diagnosis

The retained P4 status for the original PUT counted 62 records and
confirmed zero bytes. That count is HELLO, BEGIN, 59 streamed writes and
FINISH. The listener returned `SD_SEQUENCE` (5) at FINISH. The P4 counts
streamed writes when handed to UART and uses the listener's FINISH offset
as the confirmed byte count on error. The sequence conflict arose before
the listener wrote any payload. The available receipts do not identify the
missing or rejected UART fragment.

The retry counted just two records and confirmed zero bytes. Its pair of
HELLO and BEGIN reached the listener and BEGIN returned
`SD_RECOVERY_REQUIRED` (8), before any payload was sent. Accepted BEGIN
opens the mainboard SD `.p17meta` and `.p17part` files. Exiting the listener
leaves an interrupted transaction on the card, and discarding the P4 PUT
clears only the P4's own staging. The retry therefore encountered the
same destination's interrupted transaction. `filesystem=0` means the
listener reported a protocol status rather than a FatFS error. The exact
card-side files are still to be inspected.

On approval, use `SD_RECOVER` inspect for that exact destination and
abandon only a matching unfinished transaction. The supported direct
fast UART upload waits for each write acknowledgement and can be used
for this 29,716-byte file without repeat readback. Retain the successful
fixture receipt. The retry job remains preserved under the original grant.

### Shared VDPlet target hold

The provisional VDPlet test image pinned at `c031172b` has SHA-256
`19074207c7d416899a7c4260bcd0b966214de4d9a84885ad918370030e501284`.
The exact export and linked map retain the stock alternate-slot switch
with immediate receiver restart. They lack the `A1/20–22` running-image
proof and `A1/24–26` host-controlled update and selection interfaces.
The pilot needs those interfaces on the shared test image before it can
exercise a selection-only return followed by Pi-controlled RTS. The
isolated runner at `c9317537` accepts the same pinned app in both slots.
All 200 host tests passed, including rejection of proof from the other
slot when its digest matches. Bind the physical packet once the shared
image provides the receiver commands.
The existing pair and the paused run are retained evidence. Production
VDPlet recovery remains covered by the commissioned bench procedure.

### Same-path UART repeat

After Smith brought the bench back up with its wiring intact, the P4
reported idle under a new boot. Smith authorized one transfer only. The
isolated replace-all runner resolved the original path's card transaction
and streamed all 29,716 bytes of `flashproof.bin` to that same path over
UART in 512-byte blocks. P4 measured 5.831 seconds for the mainboard stage
and the host measured 6.328 seconds for the upload session. The worker
joined, the listener exited and fresh MOS responded. Retain the evidence
in `agents/bench-027/pilot-r01/replace-all-transfer-r01`. The existing
Olimex grant remains active and the firmware pilot remains paused.

### Stock VDP updater route

Smith directed the runner and FLASH to work with the existing VDP updater.
This supersedes the receiver extension as a prerequisite for the physical
pilot. Keep the verified production image in app0. Admit a candidate write
only with app0 recorded as running, then use the ordinary FLASH install,
which targets app1. Once verified app1 is running, the FLASH MOSlet requests
the stock alternate-slot switch. The running ESP32 selects app0 and restarts
itself. The Pi verifies the resulting slot and image with the commissioned
compact USB check. Use the same staged candidate for both cycles.

- BENCH-027-013 [x] Add the stock switch command to the FLASH MOSlet and
  qualify the runner's staged app0 and app1 checks, timing and receipts
  offline. Preserve the compact digest and MOS verification gates. The
  selected application supplies its ordinary restart. The separate
  selector MOSlet stack sample covers command preparation until dispatch.

The isolated offline runner is `96fea58a` and the FLASH fork is
`b7214fb`. Contract 1 admits the stock route with
`flashproof.stock_switch: true` and `flashproof.preserve_app0: true`.
It requires the current production image in app0 and files the candidate
and selector MOSlet staging receipts under the same job. An app1 proof
from the current install and reservation is required to send the switch.
The ESP32 chooses the opposite slot and restarts. The runner records
time to the restart message and time to compact slot and image proof
with a fresh MOS prompt. The compact verifier can retry a joined ROM
sync failure without dispatching the selector again. The separate
commissioned `return-production` route remains available for an
authorized recovery that writes the current production image.

The FLASH MOSlet links at 29,769 bytes with an 889-byte stack window.
The stack sample stops before switch dispatch. Actual stack use and
rollback time remain physical measurements. All 202 Olimex host tests
passed, including a switch refusal followed by the stock restart message,
an invalid stack sample and changed custody. The exact provisional VDPL
packet passed the shared-target check and passed preflight against a
synthetic production app0 receipt. The same production digest on app1
was refused. Keep the checked fixture manifest beside the packet and
run the VDPlet checker with the frozen candidate path and digest before
normal preflight/staging and before queued dispatch. This is a host
guard for active shared-target tests.

The exact packet and logs are retained in the ignored stock-switch
offline qualification directory. No live phase ran. The physical
inventory still records production on app1. The pilot needs one
ordinary stock FLASH install of the published production image into
app0 before the two candidate cycles.

### Shared VDPlet preflight and dispatch

- BENCH-027-014 [x] Bind the saved reviewed manifest and frozen candidate
  job to a project pilot command. Invoke the published VDPlet host check
  before normal preflight and again in the queued worker immediately before
  staging, installing, or running the shared candidate. Exercise both
  entry points offline with a current pin and a stale pin. Keep production
  return and recovery on their existing entry points.

Use [the stock-switch pilot command](BENCH-027/stock-switch-pilot.py) for
the candidate phases. With the exact isolated runner, reviewed manifest,
and frozen job selected, run `preflight` first. Queue the same command
with `stage`, `install-mainboard`, or `run-direct` as its final argument.
Each queued invocation independently runs the live shared-target check
before starting the phase runner. The wrapper takes the app digest and
local path from the verified job. The bench runner still owns inventory
checks, custody, and phase evidence.

```sh
.venv/bin/python docs/tasks/BENCH-027/stock-switch-pilot.py \
  --runner "$runner" --job "$job" --sha256 "$job_sha256" \
  --reviewed-manifest "$reviewed_manifest" --config "$config" \
  --out "$evidence" --operator "$operator" preflight
```

Nine offline checks passed. The exact job ran normal preflight with a
synthetic production app0 receipt. A recording stand-in confirmed the
runner arguments for each queued phase. A stale qualification revision
blocked all four entry points even with identical app bytes. A wrong
job digest also stopped before invocation. The local qualification
directory contains `guarded-pilot-checks.log`.

### Finish the stock boot before reading the selector

- BENCH-027-015 [x] Record the stock switch failure and move compact USB
  verification after a normal-boot settling interval and a fresh MOS
  command witness. Keep the confirmed-selector requirement. Recover the
  stopped run with one normal boot, compact identification of the selected
  pinned app, and one stock switch only if it rolled back to app1. Reuse
  the staged selector MOSlet and retain the reservation.

The first physical run verified production app0 and candidate app1. On
return, the stock updater announced restart in 1.82 seconds. Its selector
MOSlet sample used 99 of the 889 linked stack bytes. The compact verifier
then read a CRC-valid app0 OTA record in `PENDING_VERIFY` and stopped
before hashing the app. The mainboard needed one ordinary RTS reset to
return to a working MOS prompt.

The isolated correction waits eight seconds after the restart message and
requires a fresh command-correlated MOS witness before opening the USB
programmer. The production banner prints to the Legacy display. MOS supplies
the automated readiness check, and the confirmed selector and compact
digest supply the exact identity. All 203 host tests passed, including
boot-witness ordering and selection of the correct checksum range.

The recovery identified the candidate on app1 after the normal reset.
One stock switch with the corrected runner returned to verified
production VDPlet v0.1.4-alpha on app0. The restart message arrived in
1.82 seconds, fresh MOS responded in 12.83 seconds, and compact proof and
the final MOS witness completed in 29.49 seconds. The sample again used
99 of 889 MOSlet stack bytes. Recovery reused the staged selector MOSlet
and wrote no firmware. The worker joined, the pending selector was
reconciled, and the reservation stayed held for review.

Smith authorized the second cycle under the same grant. The continuation
used the unchanged trial pins and the joined staging receipts, with zero
UART staging payload bytes. It installed and verified the candidate on
app1, then returned to production app0 with one stock switch. The restart
message arrived in 1.67 seconds, MOS responded in 12.73 seconds, and compact
proof and the final MOS witness completed in 29.70 seconds. The stack
sample again used 99 of 889 bytes. Both phase workers joined and inventory
records confirmed production app0 with no pending operation. Extender
still holds the reservation for Smith's review. The earlier pilot P4 build
remains installed and handback is pending.

### Commissioned stock slot-switch return

- BENCH-027-016 [x] Verify the opt-in on production P4, publish the tested
  selector MOSlet and the scoped runner update, and complete the production
  handback.

Smith authorized one production-stack cycle before commissioning. Extender
restored the exact production P4 application, including erased padding
through the prior pilot write extent. Production EMOS remained in use.
The cycle reused the staged payloads with zero UART staging bytes, verified
the candidate on app1, and returned to verified production VDPlet on app0
through the stock switch. The restart message arrived in 1.82 seconds,
fresh MOS responded in 12.93 seconds, and compact proof plus the final
MOS witness completed in 29.46 seconds. The selector sample used 99 of
889 bytes again. The handback verified working MOS, idle transfers, and
free serial handles with all three production applications recorded.

The stock route is commissioned on `codex/olimex-bench-curated` at
`7ae804f40becc2160416ba7d3f2361bfdcb92269`. It passed 197 host tests and
the exact packet preflight from the refreshed sparse checkout. The
FLASH fork publishes the tested source at `b7214fb` on
`codex/olimex-stock-switch-r01`. The immutable host tool receipt and
the stock slot-switch authoring section in the curated checkout own the
operator pins. The production firmware release remains v0.4.0 with its
existing VDPlet companion.
