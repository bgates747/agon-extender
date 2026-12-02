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
| REMOTE-011-D01 | Superseded | The initial pilot used opt-in managed staging. The rollout requires all Olimex projects to use managed staging. See REMOTE-011-007. |
| REMOTE-011-D02 | Accepted | Keep one shared project-local receipt across task silos for each managed destination and card baseline. |
| REMOTE-011-D03 | Accepted | Use the existing preflight as the host-only preview. |
| REMOTE-011-D04 | Accepted | Allow multiple stores per project when they reduce UART traffic for the testing regime. Keep version history on the Pi5 in Git and the task silos. |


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
The rollout directs task silos to share the receipt for each managed store
and refresh queued packets before execution.

## Managed staging is standard for every project

Smith clarified on November 30, 2026 that every project using the Olimex SD
card is to use managed staging. Each project owns its stable SD paths and
one Pi5 receipt for each store on the card. New tasks, fresh run directories
and test revisions inherit that bookkeeping. The commissioned runner still accepts
packets with no managed staging binding. The next rollout closes that gap.

- [ ] **REMOTE-011-007 — Apply the managed staging requirement across projects.**
  Bind new and regenerated project jobs to the project's receipt. Reconcile
  known staged files from completed receipts or offboard import. Update the
  ledger when a write, rename or removal succeeds, including operations in
  fresh run directories. Use a valid receipt for the identified card to
  skip unchanged files without per-file `STAT`. Use targeted metadata to
  resolve unknown destinations and interrupted transactions. Keep shared
  firmware in the published firmware inventory and fixture reports in their
  project-local report lifecycle. Migrate existing project bindings before
  enforcing the requirement in preflight.

### When to use multiple stores

Use stable stores for current testing needs. A project can have several
non-overlapping stores when that avoids UART transfers or repeated
presence checks. For example, two jobs can keep active A/B working sets in
separate stores and reuse either set under its own receipt. One batch can
instead use separate arm directories within one store. Each job selects
one store. Keep old revisions and test history in Git and Pi5 task silos.
Use preflight's planned upload bytes to compare layouts. Use valid Pi5
receipts so unchanged files need neither uploads nor per-file `STAT`.

## Mandatory staging rollout

Smith directed implementation and offline qualification on November 30,
2026. Prepare the rollout in an isolated operator checkout. The shared
checkout and physical card stay on the commissioned revision during offline
work.

- [x] **REMOTE-011-008 — Enforce the project binding.** New project jobs
  must carry a project-local managed staging receipt. Fail preparation,
  preflight and new stage dispatch for packets that omit it. Use the same
  requirement for a PC-staged project. Preserve the existing read-only
  verification, report collection, and safe production handback paths for
  historical evidence. A legacy packet cannot start a new stage through
  a continuation command.
- [x] **REMOTE-011-009 — Reuse from the Pi5 receipt.** After the card
  identity and receipt are established, perform zero per-file `STAT`
  calls for unchanged managed inputs. Keep targeted checks for changed
  paths, unmanaged collisions and outstanding transactions. Preserve
  verified operations and update the receipt after confirmed mutations.
- [ ] **REMOTE-011-010 — Migrate existing jobs.** Find active and queued
  jobs and project authoring entry points. Reuse established project
  roots and receipts. Generate replacement packets without rewriting
  frozen packets or historical journals. Keep hard-coded fixture paths
  bound in place when ownership permits. Record projects that still
  need their card marker or a verified import. Never infer on-card
  presence or hashes from an unverified host manifest.
- [x] **REMOTE-011-011 — Qualify offline.** Exercise missing binding
  refusal, stale packet and recovery behavior, unchanged and changed
  plans, card mismatch, pending transactions, and PC-staged imports.
  Preflight migrated packets against the exact replacement checkout.
  Record any outstanding project dependencies before promotion.

### Offline review

The isolated runner changes at `9e303bb06d115e92a6cae892ab46ed23fc996c22`
passed 202 host tests and all 14 bench runner regression cases.
The policy update at `9f9a206d` adds guidance for multiple stores.
Contract 1 packets with an existing managed binding retain their hashes
and remain usable. `prepare-job --project-staging` adds the binding in a
new packet. Historical recovery and report collection use their original
evidence. An unmanaged packet cannot start staging or a new fixture run.

The card marker fences reuse. Unchanged inputs produce neither uploads
nor per-file `STAT`. The commissioned listener and FLASH tool use their
Pi5 provisioning receipts. Metadata for unknown destinations, changed
paths, reports and interrupted transactions remains targeted. The planner
retires files only in directories where the packet declares inputs, so a
job cannot delete the sibling directories of another task in the project.

| Project | Offline disposition |
| --- | --- |
| Arcade | Four existing managed Rally packets passed. The two combined cadence arms now use their existing SD directories as stable paths. Arcade independently reproduced 16 reuses and zero payload bytes against receipt revision 792. A same-size module change planned one 11,906-byte upload and 15 reuses. The draft checked zero unchanged paths with `STAT`. |
| FSIM | All three existing managed mapped-flight packets passed. Their plan keeps the seven recorded files outside the current fixture directory. |
| Wolf | Regenerated the checkpoint packet for the current listener and the existing receipt. Preflight plans 67 reuses and zero uploads, renames or deletions. |
| Nurples | Regenerated the Earth packet with the existing project template. The offboard plan passed. Normal staging correctly requires initialization and import of the card receipt. |
| Extender | Prepared the authoring example under the established project root. The offboard plan passed. The card receipt is still uninitialized. |
| Panes, M304/M305, Jukebox and MOS RX-006 | Existing receipts loaded with no pending operations. Retain their project bindings. |
| Pi5 and Oryx managers | The shared template is ready. There were no fixture inputs to import. |

Kept completed and historical packet bytes intact. Projects must
confirm any relocation of an embedded SD path before regenerating an
older fixture for live use. The migration results, hashes and preflight
logs are under `agents/remote011/managed-stage-rollout/`. The shared
checkout remains at `7ae804f4`. Smith requested review before deployment.
