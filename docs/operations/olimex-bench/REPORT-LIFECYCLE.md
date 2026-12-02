# Attempt-bound fixture reports

Each arm writes its declared reports to fixed filenames on the SD card.
The Pi gives every invocation an attempt ID, checks those paths for vacancies,
and archives the report bytes and verdict before cleanup. The operator can
resume interrupted collection without invoking the workload again.

## Repeat runs and result retention

Automated fixtures default to `"report_retention": "overwrite"`. Set the
fixture field to `"numbered"` to reserve one host number per invocation.
`current/` exposes the complete validated overwrite set. Numbered sets live
under `runs/NNNN/results/`. For incremental staging, the Pi stores reports
beside the project's receipt. For other packets the runner asks Git which
project build tree is ignored, preferring `build/olimex/reports/` and then
`.build/olimex/reports/`. Nurples uses `.build/olimex/reports/` across task
silos. For packets kept inside a nested ignored build tree, the runner can
also use that tree. If the project has no matching rule, the runner creates
a local ignore file in `build/olimex/reports/` for generated results.
Packets outside Git keep their existing `bench-reports/` location.

For the publication from a particular run, follow `results` in its
`published.json`. Previous receipts continue to point to their original paths.
The fixture keeps its own output filenames. Each invocation gets a fresh
attempt receipt, even if the guest binary and input inventory match.

Pass `--overwrite-reports` on an automated UART `run-ID` or
`attempt-run-ID-NN` to replace the selected fixture's existing declared SD
report files before RUN. This works after a crash or reboot and requires no
previous report token or success marker. The runner leaves other files and
directories alone. Omit the switch to keep unidentified files or the last
SD copy for collection. The existing `--discard-report ATTEMPT` also
works for paths listed by that attempt.

An offboard workspace requires fresh evidence that its declared output
paths are vacant. To retain two sets on the card
before pickup, give a relative-path fixture separate working directories.
After collection the Pi publishes the complete set with one directory-link
switch. Ordinary successful runs clear their archived card outputs.

Use `collect-run-ID-01` for a joined ordinary run whose collection remains
pending, with the original evidence root and the same scheduler and boot
witnesses. Complete copies with matching receipts are reused. After an
explicit repeated invocation use `collect-attempt-run-ID-NN-01`. Token-aware
fixtures use the resume and PC import commands below. A collection retry keeps
the original attempt and number and skips staging and invocation.

## Author a packet

Use a normal schema-3 named job with production EMOS, P4 and mainboard
firmware and mirrored MOS command output. Declare a `report_lifecycle` object:

| Field | Value |
| --- | --- |
| `project`, `fixture` | Lowercase names with letters, digits and hyphens. Start with a letter and use at most 24 characters each. |
| `mode` | `token-v1` for new producers. `legacy` for a reviewed single-writer fixture with an unchanged existing report format. |
| `firmware` | `native_vdp_sha256`, `p4_app_sha256`, and `emos_rom_sha256` from the approved installed images. The local inventory must point to matching boot-ready verification receipts. |
| `verdict` | Optional `report` with `token-v1` and top-level `"transfer": "uart"`. The pinned validators decide the verdict after checking the exact attempt. The runner still proves command execution, boot continuity and MOS return. |

Each arm's working directory is `/test/<project>/<fixture>/<arm>`. List each
absolute result path in the existing `results` array. The result must be in
that directory, have an ASCII 8.3 basename, and fit the 120-byte path and
32 MiB staged-read limits. Names are checked case-insensitively on FAT.
Programs and staged inputs use the usual 112-byte upload path limit. Put
`report_validator` in each arm. It uses the same `path`, `bytes` and
`sha256` fields as the executable pin.

The job-local validator takes four arguments in order: the archived local
file, the local `report-run.json`, the absolute SD path and the attempt ID.
It emits one JSON object with boolean `accepted` and a nonempty string
`reason`, then exits zero. Return a rejected verdict for semantic failures
such as a clipped timing row. Treat exit failures, timeouts or malformed
verdicts as validation infrastructure failures. The Pi preserves the bytes
and leaves the SD copy in place. Keep the validator local and read-only.
It can use the command-correlated serial lines in `report-run.json` to
compare workload counters with the decoded payload.

## Fixture protocol

The runner sends `RUN &<address> <attempt>` in `token-v1` mode. The token
is 16 lowercase hexadecimal characters. Reject a missing or invalid token
before the workload. After timing has ended, create each report at its
declared path with `FA_CREATE_NEW | FA_WRITE`. Begin the report with ASCII
`OLXR1 <attempt>` and one LF, then write the format's payload. Parse the
original payload after the 23-byte envelope.

Emit exactly one status line per output before the fixture's existing final
success marker or failure line:

```text
OLXR1 <attempt> <basename> <expected> <actual> <stage> <error> <close-error>
```

Byte counts are decimal and include the envelope. Stages are `saved`,
`open`, `write`, `short`, and `close`. The two error fields carry raw
MOS FatFS result codes in decimal. The helper returns `saved` only when
the entire count was written and close returned zero. A workload failure
can still save a report. Emit the workload verdict independently for existing
jobs. With `"verdict": "report"`, the payload supplies the verdict and the
`success` console marker is optional. Keep the save status and the configured
`failure` prefix for command or fixture errors. Deferred collection records
the returned command and leaves the verdict pending until validation.
A failed write or close leaves the SD copy for disposition.

The [AgonDev fixture example](../../../examples/olimex-report/README.md)
shows the writer, the small ADL wrapper that preserves the MOS write status,
and a host validator. The helper makes no changes to the MOS image.

Legacy mode passes no argument and requires one successful, command-correlated
invocation, the fresh-path check and uninterrupted custody and boot continuity.
Its save status is unreported. Record which provenance mode the job uses.
Continue to use existing instructions for human-start jobs and native UART
listener-handoff fixtures.

## Operate and recover

Use the ordinary supervisor, startup and checkout procedure. The commissioned
local config must name the scheduler's authoritative absolute state path as
`report_lease_state`. With the scheduler's `grant_id` present, the runner binds
the active operator and grant ID to the job. Queue edits preserve both.
With a legacy scheduler snapshot, the runner binds the exact file revision
and requires reconciliation after a rewrite. Apply the same operation lock
across stage, run, collection and cleanup.

Use a new Pi evidence root for each new attempt. For a repeat of the exact
packet with continuous custody, firmware and both boot identities, pass
`--reuse-stage /absolute/original-evidence-root` to every phase. The original
stage must have joined successfully and contain the original upload receipts.
The runner matches the recorded uploads to the local pins and verifies the
destination file type and size with metadata only. Use the ordinary stop rule
if the known custody or data changed. No payload readback or repeat upload is
part of reuse.

After an authorized, joined failure during collection or cleanup, keep the
same job, config, evidence root, operator and any original reuse argument.
Use `resume-run-<arm>-01`, then the next two-digit number for a subsequent
approved recovery. The resume requires the original command-correlated MOS
return and attempt journal. It issues no `LOAD` or `RUN`. It does not
admit a different operator, a live worker, a started successor, an unknown
online listener, or a changed baseline. An already retained P4 transfer is
resumed by its own journal. A changed boot can permit archival of a tokened
report under the same lease and firmware when the transfer is recoverable.
The runner leaves the SD copy in place after a boot change. A lost staged
job that the P4 cannot reconcile remains a blocker for the operator to review.

The evidence root records the original supervisor result, attempt and
command-correlated output. Each `report-NN` directory contains the archived
file, local SHA-256, transfer receipt, validation verdict and, when applicable,
exact delete intent and completion. A rejected report can be cleaned only
when its exact identity, bytes and rejection reason are durably recorded.
If a delete acknowledgement is lost, recovery can confirm the file is absent.
If it is still present, the approved resume fetches that one report for
comparison before attempting removal. Other transfers remain checksum-free
and have no readbacks. Stale or unidentified files remain on SD. Use the
ordinary handback procedure after verification.

## Import reports copied on a PC

For an approved PC collection, pass `--defer-results` to the normal named
token-v1 `run-ID` command. The runner still records one invocation, its
save and close messages, and its return to MOS. A successful workload can
proceed to normal handback with its report collection pending. If live
collection already failed after a joined run, the importer can also use
that run's retained witness. Follow the bench stop and handback procedures
for the physical state.

Copy the declared reports into a separate local directory, with the exact
basenames for one arm. Use the copy directory as the input to the importer.
Keep the original job, config, evidence root and any original
`--reuse-stage` argument. Run from the original runner checkout on the
Pi. The importer uses the joined process receipts and can run after
check-in or a Pi restart.

```bash
.venv/bin/python scripts/olimex_bench.py --job JOB.json --sha256 JOB_SHA256 \
  --config BENCH.local.json --out ORIGINAL_RUN_EVIDENCE \
  --import-reports LOCAL_PC_COPY_DIR import-run-ID-01
```

The importer checks the original MOS transcript and matches each report's
attempt token and saved length before calling the pinned validator. It
archives each readable input and records individual verdicts under
`import-run-ID-01/`, with workload and report verdicts in
`import-summary.json`. It exits zero only if the original workload passed
and all reports were accepted. Use a new two-digit suffix for corrected
copies. The original receipts and earlier imports remain available. An
import performs no CLI, file-service, mount, deletion or lease action.
Legacy reports without an attempt token remain subject to their existing
collection and continuity rules.
