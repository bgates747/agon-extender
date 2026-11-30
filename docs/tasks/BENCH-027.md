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

Physical qualification requires separate authorization.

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
