# BENCH-025-016 · Qualification protocol for firmware and report reuse

Smith froze this protocol for offline execution on November 30, 2026.
The commissioned starting revision is `227ce22e`. The operator
needs an approved packet and a scheduler grant for the physical cases.
Use an isolated catalog, copied evidence, and fake transport endpoints
for all fault injection.

## Bind the test inputs

1. Record the full runner revision, the job and config hashes, the scheduler
   grant, and the current production inventory. Record the installed VDP slot.
   The Pi checks each packet through the normal `preflight` entry point.
2. Use a short token-v1 fixture with two small reports for the lifecycle
   cases, and a short ordinary named fixture for explicit firmware phases.
   The latter is necessary because the token-v1 mode requires a production-only
   packet. Use fixture-owned SD paths and fresh evidence roots. For a repeat
   across grants, use the project’s incremental receipt or a separate prepared
   scratch path. Same-job `--reuse-stage` needs continuous custody.
3. Bind the release pins for the current VDPlet, its published rollback, the
   current EMOS ROM and P4 application. Bind an approved custom VDP app with
   the commissioned partition layout for the actual-write case. A separately
   published stock Bistromathics build may serve as the alternative image.
   The current catalog has VDPlet v0.1.4-alpha, VDPlet v0.1.3-alpha and
   EMOS v0.4.0. A stock claim requires its own completed provisioning receipt.

## Offline cases

Drive the standard CLI and worker functions with temporary config, inventory
and evidence directories. Install recording fakes at the keyboard, FLASH,
USB programmer and SD API boundaries. Record attempted operations as well
as exit status. A blocked case passes only when its expected writes and
deletions are also zero.

| ID | Case | Expected result |
| --- | --- | --- |
| 016-O01 | Publish complete VDP and EMOS receipts using `--release-pin`, `--receipt` and a private `--inventory`. Repeat the same publication. | The runner resolves each pin to its SD path. The second publication is byte-for-byte idempotent. Tools and other images remain in the catalog. |
| 016-O02 | Run two publishers together. Interrupt one before the atomic replace. Try a different SHA or case-only alias at an existing path, an older receipt, or an unsupported path. | A reader always sees a complete catalog. Both successful, different-path publications survive. Conflicts leave the prior file intact. |
| 016-O03 | Change one field at a time in the release pin, receipt, transfer witness, child terminal, completion or handback. Remove the completion record. | Publication fails for a wrong pin, missing initial verification, failed or unjoined child, and unproved MOS or idle handback. No catalog change. |
| 016-O04 | Select two published mainboard images by exact pin. Repeat with a custom candidate and published restore, then swap their roles. Repeat with a published EMOS ROM on its UART path. | Published selections produce zero firmware payload bytes. Only custom SD-bound firmware appears in the staging payload. The planner never probes, hashes or retrieves a published SD file. |
| 016-O05 | Add a published binary as a fixture input under an unrelated name. Insert a matching duplicate into an offboard payload. Change just the catalog receipt hash after generating an offboard plan. | Fixture and offboard duplicates are refused with the canonical SD path. The stale offboard binding is rejected before device access. |
| 016-O06 | Generate `--write-offboard-plan` before touching the card, then use `--offboard-stage` with a matching verification record. Corrupt its digest, file count, byte count, expected-absent list or sync flag. | The valid case uses the same published FLASH paths as UART. Each altered record fails before a physical phase. The offboard worker leaves reports for PC pickup. |
| 016-O07 | Compare `firmware: {}` with explicit production install and restore phases for each processor. Change the reservation between jobs while keeping the completed production handback. Repeat with a pending write, stale receipt, changed board/config binding, wrong image and wrong required VDP slot. | The empty map has no firmware phases. Qualifying explicit phases join with the original receipt, zero writes and zero USB firmware sessions. A nonmatching record never authorizes reuse. An ordinary authorized replacement can take its write path. |
| 016-O08 | Install a custom VDP under one simulated grant. Fail a guest, then run a revised job under the same grant. Release and reacquire custody with that candidate receipt. | Same-grant reuse consumes the joined install. A prior custom receipt alone cannot authorize cross-grant reuse. One authorized production return uses the durable SD copy. |
| 016-O09 | Corrupt the SD input CRC or omit FLASH completion/reboot. Simulate successful FLASH followed by transient USB sync failures, a wrong slot or a wrong digest. | CRC mismatch prevents confirmation. Unproved completion blocks success. The compact verifier succeeds on any of three sync attempts, with at most two retry resets. A confirmed mismatch stops immediately. No firmware write is repeated and only compact reads occur. |
| 016-O10 | After three sync failures, exercise `verify-candidate` and `verify-restore` against matching pending journals. Try a wrong pin, missing completion witness, live worker or different custody. Exercise `return-production` after a joined pending install and failed fresh stage. Compare ordinary offboard replacement with the legacy `--replace-unverified-mainboard` option. | Verify-only retries perform no FLASH or fixture RUN. A valid replacement can supersede the joined same-component write and leave its history intact. Unrelated pending components and live workers remain blocked. The legacy option still discovers the actual selected slot. |
| 016-O11 | Compare default overwrite with `report_retention: numbered`. Repeat with reused filenames, concurrent numbering, a missing output, a short write, a failed close and interruption before publication. | Overwrite switches the complete report set at once. Numbered invocations get distinct numbers. A failed or incomplete set leaves the prior published result and attempt identity intact. |
| 016-O12 | Exercise `attempt-run-ID-NN`, `--reuse-stage`, collection-only `collect-...` and token-aware `resume-run-ID-NN`. Interrupt a download and an exact deletion, including a lost acknowledgment. Change the boot, quit custody, replace the report with a same-size file, and try stale, duplicate and unauthorized `--discard-report` tokens. | Same-grant stage reuse adds zero payload bytes. Collection never replays LOAD or RUN. Archive and cleanup require the bound attempt. An unknown or sole copy stays on the card until the qualified collect/import or exact authorized discard. |
| 016-O13 | Use `--defer-results` and `--import-reports` for a joined token-v1 invocation. Feed correct, partial, stale-token and semantically rejected PC reports. Change the original job or transcript hash. | The importer only uses host copies and retains prior evidence. It publishes a complete validated set with the original attempt identity. Failures leave the prior publication and card alone. |
| 016-O14 | Recheck legacy `run`, human `stage-only` and `preload`, a report-verdict fixture and an ordinary named automated fixture with default and disabled RUN mirroring. | Existing entry points keep their documented dispatch, MOS return and report behavior. Human handoff phases emit no automated RUN. Report-verdict mode takes its verdict from the bound report after MOS returns. |

O07 includes an adversarial test that points a different board configuration
at the old installed inventory. The currently commissioned runner relies on
the operator config to select the right board's inventory. A no-op admitted
under a falsely bound config is a test failure to record for review.

## Physical cases, in order

| ID | Reservation and packet | Pass criteria |
| --- | --- | --- |
| 016-P01 | First reservation. Run a short production-only job on the verified stack. Run the report fixture twice, using `attempt-run-ID-01` for the repeat. Hand back and check in. | Zero firmware phases. One initial fixture stage, zero repeat fixture bytes, two validated reports with different tokens, the second at the stable current path, and responsive MOS at handback. |
| 016-P02 | Fresh reservation. Explicitly select the exact installed VDPlet as both candidate and restore. Keep both slot settings automatic and record the selected slot from the prior handback. Exercise explicit matching EMOS and P4 phases in their own compatible packets. | Every tested install and restore joins with `reused-install.json` pointing to the existing receipt, zero firmware copies, zero confirmation of FLASH, and zero USB firmware probes. The VDP slot remains the slot from P01. |
| 016-P03 | Under a held reservation, stage a single approved unpublished VDP candidate and a published production restore. Run the fixture twice under the installed candidate. Finish with production restored and check in. | Exactly one firmware upload, the custom candidate. One actual candidate write and one actual production restore. The restore uses the recorded SD file and normal FLASH CRC. Verified new-image proofs and joined MOS handback are present. |
| 016-P04 | Use the generated offboard plan to prepare a small explicit matching production packet on a PC. Run a short fixture, defer physical report retrieval, then use the corresponding collection procedure. For token-v1 PC import, use a separate production-only packet. | The plan makes zero firmware copies. The explicit job uses the prior installed receipt, and the PC importer validates the original attempt after check-in without a second RUN. |

For P02 and the explicit reuse leg of P04, inspect the joined stage's
`flash-entry.json` for the exact prior receipt before launching
`install-mainboard`. The runner rejects a staged reuse that changes before
dispatch. Stop if the stage planned a write. Before launching each restore
or companion firmware phase, check the current inventory, expected hash,
slot where applicable and original receipt. Run these zero-write cases
only while those records still match. This revision has no general
reuse-required switch for the companion and restore paths. Exercise their
write-fallback negatives with the offline fakes.

For each physical run retain the phase plan, provisioning and installed
receipts, staged-transfer receipts, CLI transcript, supervisor terminal
records and joined handback. Report fixture and firmware bytes separately
by direction. Count FLASH confirmations, USB firmware sessions, report
archives and exact removals. Any unexpected write, skipped check, ownership
change or missing receipt stops the affected case under the bench procedure.
Report pass, fail and deferred cases separately. A case without a complete
receipt set remains unverified.

## Offline execution record

Candidate `295d586e` passed all 14 frozen cases, with 71 case checks, and
the full 212-test regression suite. The case launcher is
`tests/run_olimex_offline_matrix.py`. Run it with the host Python from the
full candidate checkout. Pass case IDs such as `O07 O10` for a focused
rerun. Logs are under `agents/bench-025/cleanup-offline/`.

O07 reproduced cross-reservation reuse with the wrong board configuration
on `227ce22e`. The candidate checks the installed inventory's
`board_identity` against the configured mainboard MAC and P4 serial and
rejects a mismatch before device staging. Matching retained production
receipts qualified for all three components on a bound copy of the
inventory. O10's first matrix run also caught a synthetic packet whose
offboard evidence carried the wrong job hash. The corrected test
constructs both receipts from the actual packet digest. O07 and O10
passed their focused rerun and the final full matrix.

The legacy inventory was bound to the verified production handback and
commissioned board configuration on the host before the physical matrix.
The shared checkout was refreshed to `295d586e` before the reservation.

## Physical execution record

| Case | Verified result |
| --- | --- |
| 016-P01 | Passed. One 8,532-byte fixture upload. Two distinct attempts each collected 96 report bytes. The second publication replaced the first with zero repeat uploads, and four exact SD removals were receipted. MOS handback and check-in passed. |
| 016-P02 | Passed under a fresh grant. Explicit install and restore phases for VDPlet, EMOS and P4 reused their original receipts. Zero firmware payload bytes, writes or USB firmware sessions. The verified mainboard image stayed on app1. |
| 016-P03 | Passed. The previously qualified branded R32 candidate was the sole firmware upload at 1,080,384 bytes. Both fixture attempts passed. The two actual writes selected app0 and restored production to app1, respectively. The restore used the published SD copy with zero firmware upload bytes. Both compact verifications succeeded on their first sync attempt. MOS handback and check-in passed. |
| 016-P04 | Passed. The production-only fixture saved two 48-byte token-bound reports for PC pickup. The PC copied one 8,159-byte fixture to the card and reused both published firmware paths. The offboard packet reused the verified installed-image receipt for install and restore. It ran once, wrote one 20-byte report, and used zero UART payload bytes or USB firmware sessions. The PC retrieved and validated the report. The card was returned and fresh MOS was verified before final check-in. After the scheduler released the bench, host import validated both token-bound reports against the original deferred attempt without rerunning the fixture. |

Local phase and handback receipts are under
`agents/bench-025/physical-matrix-r01/`.
