# BENCH-025 — Own fixture reports from invocation through SD cleanup

Keep each fixture's SD workspace reusable and move attempt history to the Pi.
The runner should be able to prove which attempt produced a report, recover
collection without replaying the fixture, and remove an owned SD copy only
after the Pi has safely recorded it. Smith approved the plan on November 27,
2026, with the revised D03 cleanup rule below.
Extender owns the shared design and runner. Nurples owns its pilot fixture.
The two-run hardware pilot passed on November 30. Historical SD backlog
review remains open under item 006. The shared checkout commissions items
017 and 018 at `216ab825`.

## Starting evidence

The Nurples Earth direct retry reported `561 skipped / 5105 VBlanks` and
`EARTH AB FAILED`. Nurples reports that the on-card `POSE.BIN` instead held
`525 / 5069` and a clipped row 4. The retained inspection of
`/test/earth-pose-r01/direct/POSE.BIN` independently records the expected
27,297 bytes and the validator's rejection, “VBlank interval not exactly
representable.” The path and length therefore cannot associate the file with
the retry. Keep the mismatch distinct from the cause of the fixture failure.
The Nurples evidence index is
`earth-pose-r01/bench-parlio-20261127-r01/inspect-direct-report/finding.json`
under that project's ignored build records. The coordinated evidence return is
`2026-11-27_15-29-18_nurples_fixture-report-lifecycle-plan`.

The [shared runner](../../scripts/olimex_bench.py) checks for fresh paths
during stage and collects named reports as part of the run phase. A stage
receipt cannot establish that a reusable output is vacant immediately before
a later invocation. Build on the [bench procedure](../operations/olimex-bench/README.md),
[fixture authoring guide](../operations/olimex-bench/AUTHORING.md), and
[SD layout](../sd-layout.md).

## Proposed contract

### Paths, attempt identity and fixture writes

- The Pi runner binds a distinct attempt ID to the manifest, fixture build,
  actual firmware receipt, arm, exact SD paths and reservation. It journals
  that binding before dispatch. Each project/fixture uses a reusable scratch
  location with one fixed slot per declared output. Pi evidence directories
  remain unique per attempt. The runner rejects aliases, FAT case collisions,
  report/input overlaps and paths outside the approved output namespace.
- The runner can reuse a program or shared asset when a completed stage
  receipt binds the host content and exact SD path and custody history
  supports reuse. If reuse is uncertain, handle it through the normal staging
  and stop rules. Neither reuse nor report collection adds blanket input
  rereads, transfer CRCs or substitute digests. Use the job's admitted carrier,
  with required two-way PARLIO on the normal production stack.
- Under the existing operation lock and lease, the runner obtains a fresh
  metadata-only absence check just before each explicit invocation, after any
  reset or stage. It establishes idle SD writers, then preserves exclusive
  operator control through dispatch and collection. A collision blocks
  launch. The runner may archive the existing bytes as stale or unassigned
  evidence under the appropriate disposition. It cannot assign them to the
  new attempt or claim ownership from a basename or matching length.
- A new fixture receives the attempt ID through a qualified invocation
  argument, echoes it in a versioned status record, and includes it in a
  small versioned report header or envelope. The fixture writes outside its
  timed workload. An opt-in helper exclusively creates the declared path,
  checks each write's status and byte count, checks close, and emits the
  attempt, filename, total expected/actual bytes, failure stage and original
  error where the target API exposes one. Keep the first I/O error and any
  close error. The helper cannot report saved after a short write or failed
  close. Confirm support and footprint of the public MOS/FatFS
  `FA_CREATE_NEW`, `ffs_fwrite` and `ffs_fclose` route against both selected
  builds and the fixture SDK. A plain buffered `fwrite` return is insufficient.
- The fixture owns workload and timing status. A failed workload or invalid
  trace may still produce a diagnostic report. The runner's generic
  validation binds serial and report identity, path and lengths. The fixture
  owner supplies the format decoder and semantic assertions, including
  serial-versus-report totals for Nurples. Keep the app verdict, I/O status,
  validation and cleanup separately visible.

### Collection, durability and recovery

| State | Required evidence and action |
| --- | --- |
| Saved | The fixture reports a matched attempt and successful close. A missing or incomplete witness remains unknown or failed, even if SD metadata shows a file. |
| Collected | The Pi archives each transferred report once, with length and local SHA-256, the attempt binding, terminal or failure transcript, serial totals where available and transfer receipt. Use temporary local files, file sync, atomic publication and directory sync before marking the archive durable. |
| Validated | The Pi records the result of identity, shape and fixture-specific checks. Keep rejected bytes with the reason. Do not turn an archived or cleaned report into a test pass. |
| Cleaned | Under the same custody and writer fence, the Pi reopens the durable archive record, confirms exact file and attempt ownership, journals delete intent and uses exact-file removal through the admitted SD service. Record the acknowledgement or a safe subsequent presence check. |

The runner requires a durable archive and recorded verdict before cleanup.
It may automatically remove a semantically rejected report when it can
conclusively bind that exact SD file to the attempt and has durably archived
both its bytes and rejection reason on the Pi. Retain stale, unidentified or
otherwise uncertain SD copies pending disposition. Lost retrieval, incomplete
Pi archival, uncertain ownership, or uncertain custody leave the SD copy
intact. Preserve report and runner failure evidence independently.

Resume collection and cleanup as explicit actions on the original attempt
under valid custody, the operation lock and the appropriate stop-rule
disposition. Require a joined previous worker and a proved quiescent fixture.
Neither action issues `LOAD` or `RUN`. After interrupted deletion, the
runner can record a proved absent file as already removed if the durable
archive and delete intent match. If still present, retry exact removal only
when continuity proves the path still names the archived object. A gap in
custody, a reset with uncertain writes, or an intervening writer blocks
speculative deletion. Reconciliation may inspect the exact report under the
normal recovery authority. Reuse the durable archive when available, avoiding
a second download on the healthy path.

Operator display should answer where each file went. For example, after an
illustrative pilot attempt, the runner could show:

| Arm and attempt | Agon SD | Pi evidence | Status |
| --- | --- | --- | --- |
| Direct 003 | `/test/nurples/earth-pose/direct/POSE.BIN` | `<attempt-003>/run-direct/report-00/POSE.BIN` and lifecycle receipts | Saved, collected, validated, cleaned |
| Sync 004 | `/test/nurples/earth-pose/sync/POSE.BIN` | `<attempt-004>/run-sync/report-00/POSE.BIN` and archived rejection reason | Saved and collected, timing rejected, exact owned SD copy cleaned |
| Sync 005 | `/test/nurples/earth-pose/sync/POSE.BIN` | `<attempt-005>/run-sync/report-collision.json` | Launch blocked. Unidentified SD copy retained pending disposition |

### Compatibility and existing SD backlog

Keep existing manifests and human-start jobs on their commissioned behavior
until migrated explicitly. A fixed-name older fixture can opt into absence
check and archive management only after its single invocation and sole writer
are proved. Its record must say that provenance is based on controlled
invocation and path freshness. A missing receipt or ambiguous retry blocks
automatic attribution and cleanup. New fixtures can adopt token correlation
without changing existing application-specific report semantics.

Inventory the historical backlog separately and read-only, using path, size,
owner, current references, and evidence or recovery purpose. Produce a reviewed
keep/delete list with exact paths and separate approval for removal. Protect
`/autoexec.txt`, EMOS and its listener, firmware and recovery files, other
owners' data, current evidence, and `/test/earth-ab-vl1/control`. Nurples'
current pose binaries still load that historical directory's assets. Unknown
ownership or references mean keep. Compare metadata-only inventory through
the ordinary bench route with inventory from a card Smith mounts on Oryx.
Any Oryx cleanup is a separate, approved operation with an identified mount and
exact reviewed file list. Neither route includes recursive deletion.

## Proposed deliverables and acceptance

- BENCH-025-001 [x] Pin the offline manifest and fixture contract under the accepted
  decisions below. Compare the public MOS API and SDK in the selected
  firmware revisions. Record the command transport,
  supported path and size limits, exact deletion primitive, archive durability
  and lease/lock behavior.

- BENCH-025-002 [x] Add opt-in lifecycle support at the runner's ordinary
  entry points. Cover the supported result sets and failure paths offline.
  Tests must prove that a stale same-size report and case-folded collision
  block dispatch, a reused filename cannot override a token mismatch, a
  second owner or live worker blocks recovery, and an unchanged confirmed
  asset needs no fresh transfer. Prove exact cleanup of a conclusively owned
  rejected report only after durable archival of bytes and reason. Prove
  retention of an unidentified or uncertain report regardless of its size.

- BENCH-025-003 [x] Check the reusable fixture writer against selected EMOS/MOS
  sources, the linked eZ80 example and host fault injection. Verify create
  collision, short write, failed close, exact recorded
  counts and error codes, and no report-file work inside the timed loop.
  Replay the historical POSE mismatch and an invalid timing trace as
  distinct negative cases. Prove legacy fixtures and ordinary human-start
  flows keep their expected behavior.

- BENCH-025-004 [x] Exercise recoverable loss of the link before and during
  retrieval, Pi interruption before archive publication, and interruption
  before and after the delete reaches SD. Include partial multi-output
  collection, reset and a changed path after interrupted cleanup.
  Assert that the first evidence survives, the runner never replays a
  workload to collect a file, and deletion stays blocked until each file
  has a durable archive, verdict and still-confirmed ownership.

- BENCH-025-007 [x] Add a host-only import of PC-copied token-v1 reports
  from a local directory. Bind the import to the original manifest, joined
  RUN, attempt ID, witnessed save/close and report lengths. Archive and
  validate the copied bytes with the original pinned validator. Provide a
  way to intentionally defer collection before dispatch. Keep failed inputs
  and separate the workload and report verdicts. The importer never opens a
  bench service, mounts or writes the card, cleans files, or replays RUN.
  Verify the procedure and failure cases offline, then stop for Smith's
  review before the pilot or shared deployment.

- BENCH-025-005 [x] Pin the Nurples-owned fixture and run a separately approved
  pilot on a bounded fixture and reused workspace. Verify live argument
  delivery, report save and close, and exact-file cleanup through the
  deployed SD service. Compare fresh attempts with retained
  records, verify serial/report identity and totals, and record SD occupancy,
  transfer count and elapsed time for staging, target workload, collection
  and cleanup. Prove normal CLI and handback. Review the pilot before
  adopting the contract in the shared sparse checkout and authored examples.

- BENCH-025-006 [ ] Present the read-only backlog inventory and exact
  keep/delete proposal for separate approval. Report bytes by owner and
  disposition. Any approved cleanup produces per-file removal receipts and
  preserves the pilot, active assets and recovery records.

## Accepted decisions

Smith accepted the draft identified by SHA-256
`9d7af0eb7c67f245c568b97eb905de86807cdb88a91e1260cbd82333100a5213`
with a change to D03.

| ID | Decision |
| --- | --- |
| D01 | Use stable runner-owned fixture directories under `/test/<project>/<fixture>/<arm>`. Keep attempt IDs on the Pi and in new reports. |
| D02 | Use a short runner-supplied argument and an in-band token in new reports, verified against a versioned serial record. Qualify the argument delivery and encoding before pinning the pilot. |
| D03 | Allow exact-file cleanup after durable archival when ownership of the exact attempt and file is conclusive. This includes semantically rejected reports when the archive contains their bytes and rejection reason. Retain stale, unidentified or uncertain copies pending disposition. |
| D04 | Pilot with Nurples, then review opt-in shared adoption. Review the historical backlog separately. Ordinary bench inventory and an Oryx-mounted card are possible access routes for that later review. |

The current `POSE.BIN` remains subject to Smith's explicit leave-in-place
direction. The sync test remains on hold. The approved plan does not select
a live pilot, authorize historical cleanup or transfer bench custody.

## Offline results

The [packet contract](../operations/olimex-bench/REPORT-LIFECYCLE.md) and
[AgonDev example](../../examples/olimex-report/README.md) document the normal
stage and run entry points, repeat-stage reuse, collection-only recovery and
per-report evidence. The initial implementation covers automated schema-3
packets with mirrored MOS output and verified production firmware. The
native UART listener-handoff path and human-start jobs retain their current
interfaces. Rollout to the shared checkout follows pilot review.

| Check | Evidence |
| --- | --- |
| Firmware and ABI | Reviewed `Run`, executable parameters and public FatFS calls against the official MOS docs, upstream MOS v3.0.2 `8336409351ee5314e02801a7b72a4f1bb5282519` and EMOS Eirene r06 `abefa2f943eb3089c08d85bf39e48ebb4938f4bd`. Both source handlers expose A as FRESULT and BC as the count for 83h. The AgonDev wrapper discards A, so the example uses a small ADL wrapper. The linked wrapper and caller disassembly agree on the stack arguments and return register. |
| Local built example | AgonDev Clang 15.0.7 built an 8,443-byte MOS ADL executable at `040000h`, SHA-256 `09ea71ffdd38e9a64a07b0c6d61e1edc5f50a4f7e91eb1db3a7fa705dd22ca64`. The linker map reports 54 bytes of BSS for the complete example. The local packet SHA-256 `ca1e003d1d01d5768b3fd0bce1af3ccbf76b0189e824e7c2536d1094a09a3076` passed the normal offline preflight. |
| Fault injection | The host C harness checked five writer outcomes. The Python report tests exercised stale same-size files, FAT case collisions, target and owner binding, joined failure handling, same-packet stage reuse, short or failed saves, lost retrieval, interrupted durable archival, both sides of lost unlink acknowledgement, a replaced same-size file, reset and partial multi-output recovery. The existing runner, supervisor and transfer regressions also passed. |
| Retained Earth evidence | Local replay independently reproduced the 27,297-byte file's 525 skipped / 5,069 VBlanks versus 561 / 5,105 on the retry's serial log. The existing Nurples decoder separately rejected the archived trace with “VBlank interval not exactly representable.” The actual SD was outside this tranche. |

Build logs, executable, map, disassembly, test logs and the pinned offline
example packet are retained under the project's ignored
`agents/bench-025/offline/` directory.

## PC report import review — November 27

The offline extension follows the approved scope at
`822f3b525ee2dfc5ab7637c45002ab243d4ad720`. The named token-v1 run can
defer report collection while retaining the original command-correlated
MOS evidence. The host importer can also use a joined failed run with
a complete RUN witness. It binds the original packet, attempt, transcript
and declared report paths, stores each PC copy in a fresh import directory
and runs the pinned validator. It records workload and report verdicts
independently, leaves prior evidence intact and makes no bench calls. See
the [operator commands](../operations/olimex-bench/REPORT-LIFECYCLE.md).

Offline verification passed 29 report lifecycle, 54 runner, 13 staged client
and 14 supervisor tests. The existing offline example passed preflight.
PC import tests cover two reports after a prior host boot, stale tokens,
missing and truncated reports, a fixture-validator rejection, correct
reimport in a new directory, a failed workload, changed serial evidence
and a worker that had not joined. Logs are under `agents/bench-025/offline`.

Stop here for Smith's review. No card, physical slot or pilot was used.
The lifecycle candidate predates the shared P4-staged UART and offboard
staging changes. Reconcile those paths before commissioning the pilot.
Reports without the token-v1 witness retain their existing manual
validation procedure.

## Report retention on repeated runs — review draft, November 30

**BENCH-025-007 — Default overwrite and optional numbering.** Proposed
fixture field: `"report_retention": "overwrite" | "numbered"`. Omission
selects overwrite. Upon adoption this replaces opt-in retention for automated
fixtures with declared report paths, including existing manifests. Each
invocation still has its own ID and small receipt. This amendment concerns
generated reports only; the project's staged-input inventory and historical
backlog have separate ownership. The earlier pilot and explicit hold on
the historical POSE.BIN remain in force.

| Operation | Runner behavior |
| --- | --- |
| Fresh invocation or deliberate rerun | Allocate a new run ID. Under the operation lock, check all declared output paths before changing any. Clear prior, conclusively owned outputs eligible for replacement and confirm all declared paths are absent immediately before dispatch. This also supports fixtures that append or require a new file. Record the dispatch and accept only outputs attributable to this invocation. If the fixture produces nothing, record a missing report; the prior host copy retains its original run ID. |
| Collection-only retry, including PC import | Resume the original run ID, manifest, output list, validation evidence and any reserved number. Skip staging, pre-run deletion and RUN. Resume missing collection steps, validate the complete output set and reuse already verified copies. An already published attempt is idempotent. A failed or partial retry preserves the previous valid publication and recoverable card files. |
| Prior report's only copy is still on the card | Identify the affected run and exact paths before dispatch. Offer collection/import against the original run first. Resume the rerun once a durable copy and verdict exist. The operator may explicitly discard a known run's only copy; record that decision and the paths before removal. Default overwrite alone does not grant that disposition. Preserve unidentified files pending an ownership decision. |
| Multiple runs before physical pickup | Host numbering alone cannot preserve two same-name files on the card. For fixtures that write relative paths, an explicitly configured separate on-card working directory per attempt can retain each set. For a fixture with fixed absolute paths, collect or explicitly dispose of the previous set before reuse. |

**Host publication.** In overwrite mode the runner collects into temporary
host storage, validates the full declared set, then atomically publishes the
set at the fixture's stable result location. For a multi-file set use a
single atomic switch of the current generation so consumers cannot see
mixed attempts. Release the superseded payload after that switch. Keep a
small per-run receipt with fixture identity, paths, byte counts, validation
and collection outcome. Earlier accepted D03 still governs archival of a
rejected result and its reason. A failed run never publishes an older report
as its own.

In numbered mode the runner reserves one host directory such as `runs/0007/`
for the invocation, under the project's lock. All its output files retain
their fixture-defined names. Concurrent invocations reserve distinct numbers;
an interrupted attempt may leave a gap. A retry uses the reserved directory.
Neither policy requires a guest filename change or an input payload transfer.

**BENCH-025-008 — Offline acceptance before pilot.** Exercise omitted policy,
explicit overwrite and numbered mode. Run twice with identical filenames.
Verify successful replacement, then simulate a second run producing nothing:
its collection must fail even when the previous valid host file has the
expected size. Cover partial multi-report writes, interrupted publication,
concurrent numbering, a collection-only retry after host restart, and deferred
PC pickup. Check that an uncollected sole copy blocks automatic replacement,
explicit discard is receipted, and FAT case-folded input/output collisions
and undeclared paths cannot be deleted. Confirm identical staged inputs
schedule zero payload bytes. Stop for review before implementation.

## Firmware lifetime and replacement during a test series

- **BENCH-025-009 — Reuse a verified installation within a reservation.**
  Bind the receipt to the board, installed image, selected slot and continuous
  custody. Give each fixture invocation a fresh attempt. A guest or manifest
  revision reuses that receipt while installation continuity holds. Stage only
  changed inputs. A guest failure ends its attempt; the operator may diagnose
  or rerun under the same installation. Collection-only retries keep the
  original attempt. Restore production once at series close. Test a failed
  control, corrected executable and comparison under one candidate install.
- **BENCH-025-010 — Remove outgoing-image proof from standard overwrites.**
  Audit the maintained operator guides, standard phase runner, firmware
  backends and recovery entry points for every supported processor. For an
  authorized install or production restore, allow a known, unknown or
  previously unverified outgoing image. Outgoing identity, its digest, its
  successful install receipt and a resolved earlier write journal must never
  be prerequisites to replacing that same component. Record supersession
  while retaining earlier evidence. Apply this as the ordinary default for
  UART and offboard staging; require no exceptional flag or separate job.
  Keep exclusive device access, joined prior workers, correct incoming image
  and destination, unchanged companions, and verification of the newly
  installed image and actual slot before handback. Keep unrelated pending
  operations visible. A restore from the durable standard SD copy must work
  even if the current job stopped before staging. Check existing-image
  identity only when claiming reuse or when preservation or diagnosis is
  explicitly requested.
- **BENCH-025-011 — Exercise replacement and restoration offline.** Cover a
  missing prior receipt, unknown prior identity, a joined failed same-device
  FLASH followed by a failed stage in a new job (Rally), unchanged firmware
  across guest revisions, and failed verification of the new write. Prove
  no outgoing image read or checksum, no repeated payload staging for the
  on-card restore, preservation of prior failure journals and no successful
  handback after failed new-image verification. Document exact supported
  operator actions in the standard guide.

- **BENCH-025-012 — Retry transient USB ROM sync failures during compact
  post-write verification.** If esptool cannot synchronize with the mainboard
  ESP32 before reading the selector or obtaining the target-computed digest,
  allow two retries after the initial attempt (three attempts total). Stop if the third attempt fails.
  Apply the same rule to candidate installation, production restoration and
  verification-only recovery. After each retryable failure, close the failed
  serial session, perform one commissioned mainboard RTS reset under the
  existing operation lock, then retry the compact selector and exact-range
  digest check against the same pinned image. Stop retrying on the first
  match and complete the usual restart and fresh MOS witness. A confirmed
  wrong slot or digest is a verification failure and stops immediately.
  Each attempt gets a separate receipt. Preserve the original FLASH receipt.
  Retries issue no firmware writes, full-image downloads or fixture runs.
  Budget the outer supervisor deadline for all three bounded attempts and
  their resets. Report the last error and attempt count on exhaustion.
  Offline tests must cover first-attempt success, success on the third
  attempt, three sync failures, and an immediate digest or slot mismatch.
  Assert the exact reset and attempt counts and zero additional FLASH calls.

- **BENCH-025-013 — Reuse verified production firmware across reservations.**
  Use the shared installed-image inventory at the next reservation. A
  production-only job runs on the verified baseline. If a packet explicitly
  includes a firmware phase for the exact production image already installed,
  the Pi reuses its verification receipt when the inventory shows a completed
  handback, the component has no unresolved write, and any requested slot
  matches. Apply this to mainboard VDP, P4 and EMOS installs and restores.
  Record the reused receipt in the phase evidence for RUN and handback.
  Skip staging the mainboard candidate when its existing proof qualifies.
  Check offline that a prior reservation's matching production receipt
  causes zero writes and zero new firmware reads, and that a pending
  operation, changed pin or different required slot cannot qualify. Keep
  custom candidate reuse scoped to the existing held reservation.
  Offline qualification passed 197 tests. The retained app1 VDPlet, EMOS
  and P4 receipts each qualified against the current production pins.

- **BENCH-025-014 — Separate FLASH image selection from SD staging.**
  Use the explicit candidate and restore image pins to select FLASH inputs.
  Match each pin's exact bytes and SHA-256 against the published SD firmware
  inventory. For a provisioned image, use its registered card path on both
  UART and offboard jobs. Include only unprovisioned firmware in the SD
  staging payload. Reject an attempt to copy published firmware as a
  fixture input or as part of an offboard payload, and name the registered
  path in the error. Keep the existing installed-image check independent.
  If the selected image and required slot already match a current verified
  receipt, skip the write and checksum. Otherwise FLASH uses the registered
  or newly staged image as appropriate. Verify both selections, mixed
  custom and published packets, duplicate refusal, and receipt matching
  offline. A variant such as stock Bistromathics only qualifies for SD
  reuse after its provisioning receipt is published.
  Smith clarified that routine reuse is decided from host bookkeeping.
  Staging must not inspect, hash or retrieve a published firmware file on
  the card to re-establish its identity. Retain FLASH's ordinary CRC when
  a write is needed.
  Candidate `ce9ed3fe` passed 199 offline tests. A separate preflight with
  the retained VDPlet v0.1.4-alpha release pins put both firmware selections
  in `firmware_on_card` and produced a fixture-only payload. A duplicate
  firmware input was rejected with its registered path. The shared checkout
  stayed pinned during the active Nurples reservation.

- **BENCH-025-015 — Publish SD firmware receipts from the host.**
  Provide one publisher for VDP applications and EMOS ROMs. Accept a
  release image pin and its completed provisioning receipt, verify the
  receipt against the release and the joined handback, and publish the
  card path, size, SHA-256, method and evidence reference to the shared
  SD firmware inventory. Treat an identical publication as a no-op.
  Preserve unrelated entries and reject a conflicting pin for an
  existing path. Validate and update the catalog on the host. Test against
  retained receipts and an isolated catalog without accessing the bench.
  Implemented at `227ce22e`. The publisher reproduced all three retained SD
  entries in an isolated catalog and treated each original entry as already
  published. The runner recognized the reproduced entries. The offline
  runner suite passed 203 tests. The production catalog was untouched.

- **[BENCH-025-016 — Qualify the complete runner workflow](BENCH-025/TEST-PROTOCOL.md).**
  The review protocol covers firmware publishing, SD payload selection,
  cross-reservation reuse, recovery, and report lifecycle. It uses isolated
  host fault injection and separately scoped Olimex cases. The shared
  checkout was refreshed to `227ce22e` after the Nurples check-in.
  Operator readiness passed. The exact production pilot and an explicit
  matching-firmware packet passed offline preflight. The runner recognized
  all three retained receipts published from the shared checkout into an
  isolated catalog. The exact revision passed all 203 offline suite tests.
  Smith froze the protocol. All 14 offline cases and 212 regression tests
  passed on candidate `295d586e` after the fix for wrong-board reuse and
  a focused rerun. The protocol records the board binding needed for the
  legacy inventory before the physical cases. Smith then authorized the
  binding and physical suite. The new inventory binding used the retained
  verified handback, and all four physical cases passed at `295d586e`.
  Production was returned to app1 and the scheduler confirmed check-in.

- **[BENCH-025-017 — Pause and wake after a selected phase](BENCH-025/PAUSE-AND-WAKE-PLAN.md).**
  Let the operator stop a detached batch at any planned phase boundary and
  wake the owning agent after the worker joins. Keep the reservation and the
  firmware reached at that boundary while Smith decides what to run next.
  Extender owns the launcher, notification integration and bench guidance.
  The pilot proved pause, wake and repeat. It also exposed the FIFO
  fingerprint issue. The grant ID fix passed offline. The scheduler
  adopted the new publisher for the next real reservation.

- **[BENCH-025-018 — Version job packets at generation](BENCH-025/RUNNER-VERSIONING.md).**
  Record the generating runner's source revision and packet contract.
  Preflight rejects unsupported versions before device work. Operators
  have standing authority to bring stale packets and project scripts into
  compliance while retaining their reservations. The commissioned checkout
  rejected stale packets and accepted a regenerated packet.

- **BENCH-025-019 — Replace all staged inputs and reset a failed upload.**
  Give ordinary UART staging an explicit `--replace-all` option when
  preparing a job. Upload the packet's inputs to their existing SD paths.
  Resolve each input's interrupted card transaction, including its partial
  file and journal. Adopt a recorded failed PUT when supplied, clear that
  P4 job, exit its listener if it is still running, and reopen the listener
  for card recovery and staging. Reuse the listener's existing recovery and
  activation commands. Leave saved reports under their current lifecycle
  policy. Test replacement, retry after failure, and an unrelated live P4
  job offline before using the option on Olimex.

  Offline candidate `ed930ed1` passed 197 Olimex tests. The exact
  BENCH-027 retained PUT passed preflight as a contract-2 replace-all
  packet. The commissioned contract-1 runner rejected it. A same-path
  single-file hardware run then passed after the bench had restarted. It
  exercised card transaction recovery and the streaming replacement.
  The matching live P4 discard is still qualified offline only. The
  shared checkout has not been updated.

## Implementation freeze

Smith approved items 007–012 for implementation and offline testing. The
qualification and subsequent promotion are recorded below.

## Nurples pilot packet — November 30

Preparation for BENCH-025-005 passed offline. Nurples supplied the direct
Earth City tile fixture and its standalone validator. The exact schema-3
UART packet at `.build/olimex/deployments/bench025-offline-r01/extender-pilot/job.json`
in Nurples passed the candidate runner's preflight with the pilot config.
The planned phases are `stage`, `run-direct` and `handback`.

| Pilot input | Bytes | SHA-256 or Git revision |
| --- | ---: | --- |
| Runner | | `2cc394ab0b425fe46adef2b8ee608ea7a335e03e` |
| Job | | `e2c55dbea8eda9649285021341216e319c498f2676219259789d6e9f5bc9d81b` |
| NTILE.bin | 8,949 | `9b73155a4a2e8e4d3c98b0502af6aa9a7d755538d832d17a348915aabea3b634` |
| validate_report.py | 1,839 | `dc78ed5a89708f7f0076b044b6cd621ea2f777a2ec9f62f1eede86e298f365af` |

The packet uses the production v0.4.0 EMOS, P4 and foreground listener
with mainboard VDPlet v0.1.4-alpha. The Pi checked the release bytes and
the runner accepted the recorded installed firmware receipts. The packet
binds the Nurples operator to the scheduler's custody check at execution.

The fixture writes one 73-byte token-bound `TILERPT.BIN` under
`/test/nurples/bench025/direct`. The host specimen passed the runner and
owner validator with 128 cells, 79 occupied and a GID sum of 5,238. Changed
row data, a wrong total, a truncated file and a stale token were each
rejected. The private receipts are under `agents/bench-025/nurples-pilot-r01/`.

### Physical result

Nurples ran both invocations on production under one reservation with the
exact packet above. Stage uploaded the 8,949-byte executable once over UART.
The repeat used the same joined stage with zero fixture upload bytes.

| Invocation | Attempt token | Report collected | End-to-end run phase |
| --- | --- | ---: | ---: |
| First | `ea8401fc8d83bd14` | 73 bytes | 17.05 s |
| Repeat | `0bbc7c267c3ef9c5` | 73 bytes | 16.98 s |

Both invocations passed the pinned validator, reported the expected map
totals, and confirmed SD save and close. Each collection removed the owned
SD report. The stable host publication switched to the repeat's token and
digest and retired the first published payload. The first attempt's receipts
remain available. The elapsed times include runner setup, invocation,
collection and cleanup. Staging took 4.28 s and handback took 3.32 s.
The joined handback confirmed a responsive MOS prompt, an idle transfer
service and free serial ports. Nurples checked in. The independent receipt
review is `agents/bench-025/nurples-pilot-r01/physical-review.json`.

The pilot exposed a host path issue. The candidate published under
`build/olimex/reports/`, which Git lists as untracked in Nurples.
The promoted runner selects the project's ignored build directory.
On the exact Nurples packet, the shared checkout selected
`.build/olimex/reports/`. Incremental packets keep publishing beside their
project-local receipt. All 195 offline tests passed. The shared checkout
passed operator readiness and configured preflight. A comparison of 197
original pilot files and link targets confirmed their preservation.
See the [operator guide](../operations/olimex-bench/REPORT-LIFECYCLE.md)
for path selection and recovery.
