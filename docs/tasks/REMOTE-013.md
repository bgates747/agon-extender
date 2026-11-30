# REMOTE-013 — Seed Olimex incremental staging from the existing SD card

Status is in closeout. Smith opened the offboard maintenance window and authorized project owners to clean up and stage their files. Extender coordinates one writer at a time.

## Outcome

Use one offboard maintenance window to register reusable game and fixture files already on the Olimex SD card. Subsequent tests should send only changed inputs over mainboard UART1. Each project owns its managed SD destinations and keeps the matching receipts in its ignored host build tree, shared across task silos.

## Work items

- [ ] **REMOTE-013-001 — Schedule one maintenance window.** Let Wolf finish staging the E1L1 demo and let the Author watch it. After Wolf's normal bench check-in, Extender coordinates with the scheduler to keep the bench unavailable while the card is out. The Author mounts the card on Oryx. Extender confirms the card identity and assigns one project owner at a time to work on it.
- [ ] **REMOTE-013-002 — Review destinations and ownership.** Each owner inventories its existing paths and chooses stable managed destinations. Reuse files in place where practical. Consolidate only where it improves future reuse. Share each destination and its matching receipt across the task silos that use it. Preserve shared firmware, startup and recovery files, reports, and anything of uncertain ownership. Refer uncertain paths to Extender.
- [ ] **REMOTE-013-003 — Initialize or import each project receipt.** With the card mounted on Oryx, use the commissioned [incremental staging tools](../operations/olimex-bench/AUTHORING.md) and the project's managed root, card ID and receipt template. Verify file sizes and SHA-256 on the PC against the intended host inputs. Initialize missing markers and receipts, or import verified paths into existing receipts. Reconcile affected receipts after offboard changes. Keep reports outside the managed input inventory. An owner may retire its own superseded directory only after verifying every retained copy and confirming it contains no other data to preserve.
- [ ] **REMOTE-013-004 — Qualify Wolf's reuse case.** Verify the 67-file E1L1 deployment at `/test/wolf-demo002-direct-r01` against Wolf's deployment inputs. Consolidate the verified files under `/test/wolf3dorig`, import them and verify the new destination before retiring the temporary copy. Offline preflight must show 67 reuses and zero payload bytes for an identical build. With only `wolf3d.bin` changed, it must show one upload and 66 reuses, with upload bytes equal to the executable size. Confirm the actual byte count on the next authorized changed-build transfer.
- [ ] **REMOTE-013-005 — Verify and close the maintenance window.** Each participating project records equivalent identical-build and one-file-change previews using its own file counts. Extender records what was imported, moved or retired, checks that protected paths were preserved, synchronizes the card and verifies the affected files and receipts. Leave the card mounted for the Author. Tell the scheduler when maintenance is finished and confirm normal bench readiness after the Author returns the card.

No new firmware or transport work is needed. Hash the files on Oryx and run comparisons on the host. The maintenance window needs no file transfers over mainboard UART1.

## Card returned — closeout status

Smith returned the card to Olimex. Offboard changes have ended. Six verified
project receipts cover 126 files: Wolf 67, Jukebox 29, Arcade 14, Panes 7,
M304/M305 6 and MOS 3. All six identical-build previews schedule zero upload
bytes. Wolf's single-executable preview schedules 338,276 payload bytes.
Confirm the actual byte count from the next authorized changed-build transfer.
The M304 BASIC fixture embeds its historical path and needs rebuilding before
a managed-root-only replay. Historical directories containing reports remain
intact. Extender requested final host dispositions from FSIM flight, Nurples
and HDMI coverage and notified the scheduler of the card return.
HDMI coverage confirmed zero current inputs. Preserve the rowload reports in
`/test/spare20a` and `/test/spare20b`.

All owner dispositions are accounted for. Nurples deferred provisioning
`/test/nurples`; its host receipt is uninitialized and its card inventory
is unknown. FSIM retained its existing revision 60 receipt listing six inputs
under `/test/fsim-managed/f17r01`. FSIM did not inspect the card or run the
previews during this window; the presence of `ctrlflt.txt` is unknown.
Neither project contributes to the 126 verified files. The scheduler cleared
the maintenance hold. Wolf's actual changed-build receipt remains pending.
