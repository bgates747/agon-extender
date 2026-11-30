# REMOTE-011 — Incremental SD staging for Olimex fixtures

Avoid sending the same game assets and fixture inputs on every test run.
The standard Pi runner will reconcile the desired inputs with each project's
own staging receipts. It will upload changed files, reuse known copies,
rename files on the card where possible, and remove retired managed inputs.

**Contract frozen.** Smith approved proceeding on November 29, 2026. The
offline tranche ends before bench access. Preflight previews the operation
manifest. Use SHA-256 on the Pi or offboard PC, with ordinary SD metadata on
Agon. No on-board checksum work or routine input readback is added.

## Scope

- Extender owns the receipt format, reconciliation planner, and shared runner
  integration. Each project owns its manifest, staging receipt, and managed
  SD paths. There is no centralized inventory of project files.
- Keep one project-local receipt per managed SD destination and card baseline.
  All task silos deploying to that destination use the same receipt. The
  local source path, task ID, and build directory are provenance only.
- Use the existing P4-staged UART upload and direct SD metadata, rename, and
  remove operations. The Agon listener performs SD mutations. Keep EMOS, P4,
  and mainboard firmware out of this change.
- Opt in for fixture inputs under a stable project-owned SD directory.
  Existing fresh-directory jobs continue to work. Keep report paths fresh
  and outside the managed input set. For games that require assets beside
  the executable, use a stable working directory and check report freshness
  separately before each run.

## Proposed reconciliation

The desired manifest identifies each managed path, exact byte count, and
SHA-256. The project-local receipt records the card or verified SD baseline,
the managed root, the last verified installed file pins, and any pending
operation. Bind the plan to the current manifest digest and receipt revision.
Normalize paths with the existing SD validation rules and reject
case-insensitive collisions before touching the card.

Compare destination path, byte count, and SHA-256 across task silos. If a
new silo supplies identical bytes at the same SD path, reuse the existing
verified copy. A new task directory, manifest digest, or host build directory
does not invalidate it. When a silo needs a new SD working directory, bind
the manifest to stable shared asset paths wherever the fixture permits.

### Assemble the deployment on the host

Collect the files intended for transfer in one Git-ignored build directory
per deployment, using the project's existing build output location. Pin
the assembled files in the manifest and use those files for staging.
Keep source, task documents, and reproducible inputs in Git. Keep generated
executables, packaged asset copies, and temporary transfer files in the
ignored build directory. Older packets may still point into several silos.
The runner applies the same destination and content comparison to both
layouts.

| Difference | Default action |
| --- | --- |
| Same path and content pin, with matching on-card type and size | Reuse the file. |
| New or changed content | Upload and activate through the existing staged UART route. |
| One retired path and one new path with the same content, with a free destination | Rename on the SD card and verify the source is absent and the destination has the expected type and size. |
| Ambiguous rename or occupied destination | Stage the new file before removing a retired managed name. Stop on an unmanaged destination collision. |
| Retired managed path | Delete only a previously receipted regular file inside the project's managed root. |

List the planned operations in preflight and in the run evidence. Verify
metadata for reused and renamed files. Put new inputs in place before
deleting retired inputs. Never derive a deletion from an SD directory scan
or remove a directory recursively. Keep saves, reports, manually added files,
and shared bench support files outside this reconciliation. A VDPlet-only
revision with identical fixture pins should send zero fixture payload bytes.

## Receipts, interruption, and offboard changes

1. Use the normal bench operation lock for the whole reconciliation. Check
   the project receipt revision before mutation. The runner records the
   intended operation before dispatch and publishes its updated receipt
   atomically after confirmed activation, rename, or deletion. Keep the
   operation record in the run evidence.
2. Keep completed operations when a run stops partway through. On a later
   authorized run, reuse those receipts and reconcile any pending operation
   from its exact worker result and current SD metadata. If a write outcome
   is uncertain, size alone cannot prove which bytes are present. Stop before
   fixture execution or deletion when the evidence is insufficient.
3. After an offboard change, import a path-scoped verification receipt
   produced on the PC or invalidate the affected entries. Imported receipts
   must bind the files to the same card or verified SD baseline. If the card
   or changes cannot be identified, invalidate the affected managed scope.
   Routine on-card size and type checks do not detect same-size edits.

## Implementation and qualification

- [x] **REMOTE-011-001 — Receipt schema and planner.** Define the
   project-local schema and add a host-only planner that prints
   uploads, reuses, renames and deletions, including estimated payload bytes.
- [x] **REMOTE-011-002 — Standard runner integration.** Connect the plan
   to the standard runner's prepare and stage phases. Keep
   existing transfer receipts and report freshness checks. Count only queued
   upload payload in the on-screen transfer batch total.
- [x] **REMOTE-011-003 — Receipt recovery and offboard changes.** Implement
   the pending-operation journal, interrupted-run reconciliation, and
   offboard verification receipt import and invalidation.
- [x] **REMOTE-011-004 — Cross-silo authoring guidance.** Document shared
   project-local receipt placement, stable SD asset paths, and the
   Git-ignored deployment build directory.
- [x] **REMOTE-011-005 — Offline checks.** Test unchanged assets with a new executable, a VDPlet-only change,
   add/change/remove, an unambiguous rename with zero upload, a rename
   collision, unexpected files, a stale receipt, and a stop between
   activation and receipt publication. Also test offboard receipt import
   and rejection of paths outside the managed root.
   Include two manifests from different task silos with different host
   directories and identical destination pins. The second plan must
   schedule zero fixture payload bytes.
- [x] **REMOTE-011-006 — Olimex qualification.** After offline review and
   bench authorization, qualify a short multi-file
   fixture on Olimex. Measure the first and repeat runs in bytes sent and
   elapsed staging time. Include a rename and deletion, and verify fresh
   reports and normal MOS handback.

## Decisions for review

| ID | State | Proposed decision |
| --- | --- | --- |
| REMOTE-011-D01 | Accepted | Use an explicit opt-in managed SD directory for each project. |
| REMOTE-011-D02 | Accepted | Keep one shared project-local receipt across task silos for each managed destination and card baseline. |
| REMOTE-011-D03 | Accepted | Use the existing preflight as the host-only preview. |


## Offline delivery

The optional `incremental_stage` field binds a project-local receipt and
stable SD root to a 33-byte card marker provisioned offboard. A PC can
initialize, import, and invalidate receipts with `scripts/olimex_sd_stage.py`.
The standard runner previews a plan in preflight and saves the exact
reconciliation plan at stage. Complete operations retain their ordinary
receipts, and an interrupted unproved write requires offboard reconciliation.
The runner keeps existing strict fresh-destination staging for jobs without
the option. See [the operator authoring guide](../operations/olimex-bench/AUTHORING.md#reuse-fixture-inputs-across-runs).

All 104 Olimex host checks passed. A simulated card run performed one rename,
one upload and one managed deletion, preserved an unmanaged save, then
reused all unchanged files. Two preflight runs from separate simulated task
silos produced plans with zero payload bytes. Host evidence is under
`agents/remote011/offline-r01/`.

## Olimex qualification

| Staging pass | Payload | Elapsed | Result |
| --- | ---: | ---: | --- |
| First deployment | 2,712 B | 20.30 s | Four fixture inputs uploaded |
| Repeat from a different task silo | 0 B | 3.72 s | Four inputs reused |
| Changed deployment | 14 B | 15.90 s | One upload, one rename, one managed deletion, one reuse |

The first fixture printed PASS but used a hard-coded report path. The
continuation fixed the maintained fixture source and used a pinned
in-place string replacement in the existing binary to qualify the exact
relative-path behavior. It reused both assets, uploaded only the 2,674-byte
corrected fixture, and collected the exact 20-byte result. Fresh MOS,
idle transfers and closed serial handles passed handback. Evidence is under
`agents/remote011/olimex-r01/`, including the original failed report
lookup and the corrected fixture's derivation and continuation receipts.

The runner and authoring guide are commissioned for project-local staging.
The rollout directs each project to use one project-local receipt across
its task silos and refresh queued packets before execution.
