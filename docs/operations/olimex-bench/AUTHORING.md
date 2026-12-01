# Prepare an Olimex test job

Use the default schema-3 P4-staged UART route for bench file transfers.
The [current Olimex restrictions](README.md) apply to all job preparation,
including the use of FLASH for mainboard firmware changes.

Create the fixture and check the job packet before asking for bench time.
The [Olimex bench procedure](README.md) governs physical checkout and handback.

The commissioning owner supplies the operator chat UUID, the full checkout
commit, a job-local evidence directory, the commissioning chat UUID, and the
exact phase commands alongside the job manifest. The operator follows the
guide's host-only readiness command and fixed Pi sender before reservation.
The initial dispatch names the durable operator log path before the operator
begins reading or executing commands. Precreate that directory and log. If
the app assigns the chat UUID only at creation, supply it in a follow-up while
the operator records its initial reading in that already-named log.
For a cold run, each logged action names its guide section or job command.
The owner records hardware outcome and instruction completeness separately
when reviewing the run.

1. Define the behavior under test, the expected result, the required
   processor and display mode, and what ends the run. State who invokes the
   test, what the operator may observe, and which firmware must be restored.
   Write expected results from the test contract before collecting outputs.
2. Follow the [appliance lifecycle](../../procedures/test-appliances.md) for
   mode changes, settling time and cleanup. Read the
   [bench constraints](../../qualification/bench-constraints.md) before
   preparing an eZ80 fixture. Use the [SD layout](../../sd-layout.md) for
   files and [test execution](../../procedures/test-execution.md) for staging,
   invocation and collection. Keep startup intact and give each fixture an
   explicit CLI invocation. For suites that require an unattended host
   supervisor, see [host process evidence](../../procedures/bench-completion.md).
3. Build the fixture with the toolchain maintained by its project. For an
   AgonDev C program, the example below shows the build and result contract.
   Use the project's matching MOS/VDP interfaces and retain the exact build
   inputs beside the artifact. The full Extender checkout's
   `docs/building.md` covers component firmware builds. When a job changes
   firmware, obtain candidate and production restore files from the component
   owner and follow the write extents in the bench procedure.
4. Assemble the job packet. Include the manifest and its SHA-256, the
   commissioned local bench config, the operator instructions, and an
   evidence directory for this run. Record the program load address from
   the executable's build contract. Pin each input file by path, byte count
   and SHA-256 for local artifact identity. Follow the bench procedure's
   [staging policy](README.md#stage-the-fixtures) for the actual transfer.
   For routine jobs omit `schema` or set it to `3`. Both `fixture` and named
   `fixtures` use P4-staged UART by default. Existing schema-3 jobs with
   `"transfer": "uart"` use the same route. Use schema 3 and UART while the
   restriction is in effect.
   Use a fresh SD namespace. For additional files, add an `inputs` array
   under `fixture`, with an `sd_path` and a pinned `source` for each file.
   Obtain the startup and listener hashes from the commissioned bench record.
   Reuse the resident listener and FLASH identity records for the current
   card. The runner checks file metadata during normal operation. If either
   tool was replaced or its identity is uncertain, reconcile the affected
   tool record before preparing another job.
   For a production-only job, use an empty `firmware` object.
   For a custom job, supply only the changed components:
   - For `emos`, provide `candidate_write` and `restore_write`, each a
     complete 128 KiB ROM.
   - For `mainboard`, use [the FLASH manifest](#mainboard-flash-jobs).
   - For `p4`, provide `offset`, `partition_bytes`,
     `write_bytes`, `partition_table`, and the `candidate_app`,
     `restore_app`, `candidate_write` and `restore_write` pins.
     The owner supplies the commissioned layout and write extent. Each
     write file contains its application padded to that extent with `0xff`.
5. Generate the versioned packet with `prepare-job`, then run offline
   `preflight` from the checkout root with the output and its SHA-256.
   The generator validates the template, checks its own checkout against
   the generating Git revision, and writes a new file with the `runner`
   record. The record contains the runner contract and full generating Git
   revision. Keep the original template as input to future generations.
   Confirm that it lists the expected phases. Preflight checks the current
   runner contract, transfer and mainboard FLASH restrictions, local inputs, and phase
   selection. Name each fixture input that needs staging and each original
   report to retrieve. For a long transfer, use the documented offboard or
   deferred path if it fits the job. Preserve the manifest hash with the job.
   For a job reserved for the Author to invoke, the packet
   supplies the exact command and uses the bench guide's staging boundary.

## Worked example

The [C fixture](example/src/main.c) writes one ASCII result file and prints a
completion marker at the Legacy CLI. It uses the active mode and changes no
display settings. The bench runner observes the marker and the return of the
prompt, then compares every result line in order. A real fixture replaces
the sample assertion with the behavior it is meant to check.

From the checkout root, build with the installed AgonDev toolchain:

```bash
make -C docs/operations/olimex-bench/example AGONDEV_TOOLCHAIN=/path/to/agondev
```

Without that override, the Makefile uses `agondev-config --prefix` from
the operator's PATH. Copy the resulting `bin/OLIMT2.bin` into the job
directory. Copy [job.example.json](example/job.example.json) to a job
template, fill in the local artifact path and the two commissioned SD
identity hashes, and replace the example artifact size and hash with
`wc -c` and `sha256sum` results. The example uses `040000` and places
the fixture and result under `/test/olimex-authoring`. Keep the result path
in the C source and the manifest in sync.

```bash
.venv/bin/python scripts/olimex_bench.py --job path/to/job.template.json \
  --write-job path/to/job.json prepare-job
.venv/bin/python scripts/olimex_bench.py --job path/to/job.json \
  --sha256 JOB_SHA256 --config BENCH.local.json preflight
```

Use the `sha256` returned by `prepare-job`. Run the same generation command
from project automation before handing its packet to the operator. Leave
generation of the `runner` record to the commissioned runner. Contract
compatibility is separate from the exact commissioned checkout used to execute
the packet. When a contract becomes incompatible, assign a new number and
remove the deprecated number from the runner's supported set.

The production-only example yields `stage`, `run` and `handback`.
The runner sends the program through P4 over UART. After the fixture
returns, it retrieves the result once through P4 over UART and checks the
expected output.

## Prepare a paired job with dynamic results

For offline preparation of a pilot that uses reusable SD output paths, see the
[attempt-bound report contract](REPORT-LIFECYCLE.md). Existing packets continue
to use the ordinary result flow below.

For a schema 3 job with several arms, replace the single `fixture` object
with an ordered `fixtures` array. Give each entry a distinct `id` such as
`full` or `ground` and an absolute `cwd` under `/test`. Keep the program,
inputs and reports inside that arm's directory. Use the same `agon`,
`sd_program`, `inputs`, `address`, `seconds`, `success` and `failure`
fields as a single fixture. Supply `results` as a list of absolute SD paths
for the generated reports in that directory in collection order. The runner
requires a nonempty result at each path. The job packet supplies its own
analysis of the report contents.

For an arm with native UART output that may outlast the application, include
`"uart_end": {"prefix": "PNT ", "line": "PNT end retained=128", "seconds": 30}`
with the fixture's actual diagnostic prefix, complete terminator line and
maximum wait after application return. Historical, explicitly admitted
PARLIO jobs use the pattern below. The current UART-only runner rejects it.
For timing firmware that shares USB
UART with MOS's printer mirror, an explicitly admitted `"transfer": "parlio"`
job supports a `listener_handoff` object with a
fresh `sd_path` under the arm's directory and a pinned `source` for this
two-line MOS batch, with CRLF line endings and the job's load address:

```text
RUN &040000
EMOS sdserve --fast --parallel /
```

Stage uploads the batch with the fixture. Run checks the CLI and loads the
program, disables the mirror, and submits one explicit `EXEC` of the batch.
MOS starts the listener after a successful RUN. The runner requires the
listener to come online within the application bound. It keeps its passive
reader open and requires the complete native terminator within the additional
UART window. Either signal can arrive first. The runner collects the reports
through that listener, exits it, verifies a fresh MOS prompt with the mirror,
and restores the entry directory.

Preflight prints `stage`, any shared firmware installs, one `run-ID` phase
per arm, any required restores, and `handback`. Run those phases in order.
Each arm's results and UART transcript are in `RUN_EVIDENCE/run-ID/results/`.
The transcript is named `vdp-usb.bin`. Generated reports retain their SD
filenames. The phase directory also holds the separate transfer receipts
and the parent process's completion record.

## Prepare a human-start job

Use schema 3, one named entry in `fixtures`, and the normal `firmware`,
`namespace` and `preserve` fields. Set top-level `human_start` to
`stage-only` if Smith will load and run the fixture, or `preload` if
Smith will run an already loaded fixture. Include the usual `id`, `cwd`,
`agon` file pin, `sd_program`, six-digit `address`, optional `inputs`,
and `"results": []`. Omit automatic RUN markers, time bounds, listener
handoff and UART terminators. In the packet give Smith the literal MOS
commands, including the working directory for assets. The human observation
and return to MOS belong in operator chat.

With `preload`, the operator's worker enters the named directory and
requires the LOAD echo and returned prompt. The receipt names the prompt,
program and address. For `stage-only`, the packet can call the optional
`enter-cwd` phase after preparation. Reuse the same manifest, config and
evidence directory. The phase enters the manifest's `cwd`, witnesses the
returned prompt, and joins. Smith then types the packet's LOAD and RUN
commands. The default `stage-only` preflight still lists the ordinary
preparation, restore, and handback phases.

## Check observer and flash dependencies

Use the actual worker interpreter and supply the commissioned config to
offline preflight. The runner uses standalone esptool 5.1.0 for P4 programming,
paired startup, and independent read-only mainboard verification after FLASH.
A manifest-only preflight without the config checks the packet and lists
phases. When an
existing adapter uses these operations, call `runtime_preflight(kit, config)`
from its own worker interpreter before it touches a device.

Pass each repeated `Bench.cli(label)` observation a distinct label such as
`before-restart` and `after-restart`. The default for a single observation is
`cli`. The observer accepts printable ASCII text or bytes for RUN markers.
A refused keyboard admission writes the status sample to
`keyboard-refused-*.json` in the phase directory.

An EMOS job stages the complete 128 KiB ROM. The Pi matches FLASH's on-card
CRC to the pinned ROM before confirmation. FLASH reads the programmed ROM
locally and checks that CRC after the write. Require the command-correlated
result, automatic restart and fresh MOS. For a P4 application job, esptool
reports the device-computed digest check of the pinned padded extent during
the write. Retain that result and the separate paired boot witness.

## Refresh the operator checkout

The [sparse paths](sparse-paths.txt) select these guides, the example,
the project reviewer configuration, and the commissioned runner and its local
dependencies. The reviewer configuration authorizes operators to return
routine result summaries and evidence references to the commissioning
Extender chat. The full Extender
checkout has the broader operation index and the historical references
linked from some of the guides.

Between jobs, fast-forward the sparse checkout from its configured local
Extender remote. Reapply the selection if the path list changed:

```bash
git pull --ff-only
git sparse-checkout set --no-cone --stdin < docs/operations/olimex-bench/sparse-paths.txt
```

Use the local interpreter and commissioned configuration recorded for that
host. The bench procedure links directly to the component owners' retained
restore files. The local Olimex v0.3.0 runtime is under
`dist/production/olimex-parlio-v0.3.0/runtime/`.

## Mainboard FLASH jobs

Plan the verification transport independently of the FLASH writer. Reuse
verified unchanged inventory, and prefer qualified non-USB installed-image
proof when the expected firmware and packet support it. Name the proof
for both candidate and production return. The standard stock runner uses
a compact USB checksum only when new image proof is required. Full binary
readback is prohibited. If there is no usable checksum path, stop and
report the missing proof.

Use schema 3 and named, automated fixtures with the default UART carrier.
The Pi starts `EMOS sdserve --fast /` and submits
whole files to the existing P4 staging worker. P4 exchanges checksum-free
UART records with the foreground EMOS listener. The Pi retrieves complete
reports from P4 after the fixture returns to MOS. The staged client rejects
parallel listener capabilities before submitting any file and records
the carrier in the completion receipt. Empty files use control records
only. Omit `listener_handoff`.

For a mainboard-only FLASH job, set these fields under `firmware.mainboard`.

| Field | Value |
| --- | --- |
| `method` | `agon-flash` |
| `candidate_app`, `restore_app` | Separate FLASH image selections. Each names the raw host binary with `path`, `bytes` and `sha256`. |
| `partition_table` | Commissioned raw partition table with `path`, `bytes` and `sha256` |
| `candidate_slot`, `restore_slot` | Omit both (or use two nulls) to verify the actual selected slot. A slot-specific experiment can pin distinct integers 0 and 1. |

Use the normal preflight and [current restore pins](README.md#production-restore-images).
Rebind any prepared packet with stale restore pins before staging and rerun
preflight. Preserve already-frozen execution evidence. The two host pins
select the images and supply the expected FLASH checksums. The runner stages
a firmware binary only when its byte count and SHA-256 lack a match in
the [published SD firmware inventory](../../../production/olimex-sd-firmware.json).
A published match uses the registered SD path for candidate or restore.
Preflight rejects duplicate firmware under fixture inputs. Separately, a
matching installed-image receipt and required slot allow the runner to skip
the FLASH phase and the new firmware checksum.

Run `install-mainboard`, the named arms in manifest order,
`restore-mainboard` and `handback`. If the test changed the selected image,
FLASH can restore the requested image directly from its registered SD path.

For an authorized overwrite, the Pi keeps the previous write journal, confirms
that its worker joined, and lets FLASH write the incoming image. The rule
applies to UART and offboard jobs. FLASH reads the SD input and reports its
CRC before confirmation. The runner verifies the incoming image and selected
slot afterward. The existing offboard replacement flag remains a compatibility
spelling for automatic slot discovery.

For a series, configure `report_lease_state` in the local bench config to
identify the scheduler's current grant. Keep the same operation lock. With
one verified candidate installed, repeat a named arm with `attempt-run-ID-01`
and a fresh suffix on each repeat. To change the guest or fixture manifest,
use a fresh evidence root, the project's existing `incremental_stage` receipt,
and the same held reservation. Stage the changed inputs. The install phase
records `reused-install.json` when the board, grant, companions, selected
slot and installed-image receipt agree. No programmer connection or FLASH
write occurs on that path. Finish the series with one production restore.
Use `return-production` to close a mainboard-only series after a failed arm.
For a new production-return packet whose fixture inputs have been retired,
version the template with `prepare-job --for-production-return`. The
generator validates the production FLASH pins independently of those fixture
inputs. Keep the original packet and evidence with the failed run.

For a fixture that uses the production baseline, set `"firmware": {}`.
Explicit production phases can also reuse the verified image across
reservations. Preflight still checks the packet pins. At execution the
runner compares them with the handback inventory and the retained proof,
and checks any required OTA slot. RUN and handback use that original proof.

For a stock FLASH leg, the Pi uses the commissioned FLASH v1.9 identity and
checks its SD metadata.
FLASH reads the candidate or restore file on the Agon SD card and prints its
CRC. The Pi compares that small report with the pinned image before sending
one `y`. The CRC verifies the test image's transfer to SD. The Pi requires
the checksum and reboot messages. After each write the Pi reads the partition
table and OTA selector at 115,200 baud, then asks the ESP32 for the MD5 of the
exact selected application range. The Pi compares that digest with the same
range of the SHA-256-pinned local image. The verification receipt records the
target digest and range. For a new handback adapter, validate the receipt with
`olimex_vdp_ota.require_image`; archived byte-readback receipts stay with their
original runs. The Pi closes the USB session, restarts Agon and proves MOS is
responsive before publishing the installed identity. The job covers those
reads and restarts. Stop and retain custody on the first unexpected failure
according to the bench procedure.

The UART staging supervisor allows 300 seconds of setup plus 60 seconds per
file and a transfer allowance at 8,000 B/s, rounded up per file. Treat this
as a watchdog. Set the Pi service runtime longer than the supervisor's bound
so it can preserve failure evidence and wake the operator.

### Structured FLASH qualification

For a named automated UART job with a compatible VDPlet receiver, pair the
on-demand FLASH MOSlet with the temporary P4 status relay. Supply the
temporary and production P4 pins in `firmware.p4`. Keep production EMOS
installed by omitting it from `firmware`. Use the retained
[FLASH proof kit](../../../dist/bench-standards/olimex-flashproof-r01/SHA256SUMS)
on the Pi and pin the tested 27,641-byte `flashproof.bin` under
`flashproof.tool` with its `path`, `bytes` and `sha256`.

The tested packet used `flashproof.runtime: ["candidate"]`,
`flashproof.vdp_status: ["restore"]`, and
`flashproof.compact_rollback: true`. Run `stage`, `install-p4`,
`install-mainboard`, the named fixture phases, `restore-mainboard`,
`restore-p4`, and `handback`. Preflight prints this order. Bind the
candidate and restore slots only if the experiment requires fixed destinations.

1. The Pi installs the controlled candidate using stock FLASH and checks
   the running image and slot through the MOSlet and P4 relay after boot.
2. For rollback, the MOSlet calculates the SD input CRC. The Pi confirms
   only after matching that CRC and the expected size. The MOSlet requires
   a tagged updater arm acknowledgement before it sends the firmware.
   The Pi retains the passive console and waits for a terminal record
   with the matching attempt ID, zero receiver error, expected slot, and
   reboot intent. See `restore-mainboard/flash-status-terminal.json`.
3. The Pi independently verifies the selected production v0.1.4-alpha app
   with one compact USB checksum, restores production P4 and proves fresh
   MOS. The production app remains the normal restore target.

The Pi allows 250 seconds from confirmation for arm, transfer, and terminal
publication. A missing or unsuccessful structured status stops the phase.
The temporary P4 relay and MOSlet are used only for packets that request them.
The ordinary bench path continues to use `/mos/flash.bin`.

### Stock slot-switch return

Use this opt-in on the standard two-slot layout with production VDPlet
already verified on app0 and the commissioned production P4 and EMOS.
The candidate must support the stock Agon FLASH alternate-slot switch.
The first install uses ordinary FLASH. The return preserves both apps.
For an active shared VDPlet candidate, run the project's shared-target
guard before staging and immediately before dispatching each candidate
phase.

Author a named automated schema 3 UART job. Pin only
`firmware.mainboard` with method `agon-flash`, `candidate_slot: 1`,
`restore_slot: 0`, and the current production VDPlet as `restore_app`.
Set the following fields and pin the exact selector MOSlet from the
[stock switch tool receipt](../../../production/olimex-stock-switch-r01.json):

```json
{
  "flashproof": {
    "stock_switch": true,
    "preserve_app0": true,
    "stack_window": 889,
    "tool": {
      "path": "/absolute/path/to/flashproof.bin",
      "bytes": 29769,
      "sha256": "efe971cc4fdd6c8056485ee06b89c76f089136a1c458fcf913c0eded38223c16"
    }
  }
}
```

The runner checks the app0 inventory and its existing verification
receipt. If production is on app1, use a separately authorized ordinary
FLASH install of the published production image to app0 before staging
this job. Omit this opt-in for ordinary installations and restores.

Stage the fixture, candidate, and MOSlet by UART. The runner does not
upload a production image. Run `install-mainboard` and the fixture
phases. Reuse the candidate across repeat invocations under the same
reservation. When finished, `restore-mainboard` binds the verified app1
install to the current reservation and runs the MOSlet's `script-switch`.
The VDP issues its stock restart. After an eight-second settling interval
and a fresh MOS command witness, the runner verifies app0 using the
compact checksum and confirms MOS again. `stock-switch-timing.json`
records restart, MOS response, and verified return times. The stack
sample covers MOSlet command preparation before switch dispatch.

Follow the bench stop procedure on failure. A joined transient USB sync
failure can use the authorized `verify-restore` phase to retry only
verification. If selection remains unconfirmed, keep the original
evidence. An authorized ordinary `return-production` job remains
available independently of this opt-in.

### Author-approved offboard SD staging

When Smith stages the card offboard for a named production or Agon Flash
job, first run preflight with `--write-offboard-plan DIR/manifest.json`.
Copy only the entries in `payloads`. The manifest lists firmware that
already exists on the card under `firmware_on_card`, with its registered
path and published receipt hash. Preflight rejects an offboard payload
that duplicates any published image.

Then use `--offboard-stage DIR MANIFEST_SHA256 RECEIPT_SHA256` on preflight
and on every phase. Keep the original job and SHA-256. The directory holds
`manifest.json` with the original job digest, exact staged-file paths and
byte/hash pins, absent result paths and preserved-file pins. It also holds
`verification.json` with the matching job digest, verified file and byte
counts, the absent result paths, confirmation of sync and confirmation that
the startup and listener pins matched. Agon Flash jobs also require the
installed FLASH v1.9 utility pin. The
operator binds these receipts after Smith confirms the verified card is back
in the bench.

The standard stage phase admits the offboard file receipt and records the companion identities. It sends no files. FLASH and its independent USB
verification follow the ordinary sequence. Each arm must print its normal
completion line and return to a fresh command-correlated MOS prompt. Capture
those witnesses and retain the reports on card for later authorized physical
collection. Handback uses a fresh MOS command witness, idle transfer status
and the strict new production restore receipt. This path never starts a P4
file listener or falls back to a P4 upload or download.


## Reuse fixture inputs across runs

Opt in on a named schema-3 UART job by adding an `incremental_stage`
object at the top level:

```json
{
  "root": "/test/my-project",
  "card_id": "c39c22f267a6416b8223a12fc8c43f57",
  "receipt": "/absolute/project/build/olimex/staging-receipt.json"
}
```

Choose a project-owned SD directory and generate your own 32-digit hexadecimal
card ID. Keep the receipt in the project's ignored build tree, at a stable
path shared by all task silos. Assemble each deployment's generated binaries
and copied assets in one ignored build directory. The host source paths
may vary across deployments. The runner compares SD paths, sizes and SHA-256
values. Give reports fresh paths and leave them out of the managed input set.
For a stable working directory, move or collect any earlier reports before
staging the next run.

From the operator checkout, initialize an empty receipt while the intended
SD card is mounted on the PC. Create the receipt's parent directory first.
The command writes a small identity file under the project directory:

```sh
.venv/bin/python scripts/olimex_sd_stage.py init --job JOB.json --mount MOUNT
```

With that receipt, ordinary `preflight` previews a JSON plan on stderr and
prints the usual phase list on stdout. The worker confirms the card identity
and path metadata, then records its exact plan as `incremental-plan.json`
in stage evidence. For occupied destinations, review the on-card conflict.
Only a previously receipted regular file can be replaced or removed.
Existing files can enter the receipt by explicitly importing them. Do not
remove an old report by adding it to the input inventory.

If the card is edited offboard, import the affected paths on the PC:

```sh
.venv/bin/python scripts/olimex_sd_stage.py import --job JOB.json --mount MOUNT SD_PATH ...
```

The PC hashes the listed files in place and removes receipts for listed paths
that are absent. If an operation is pending and its outcome is uncertain,
resolve any retained transfer journals under the normal bench disposition
before importing all of its affected paths. Without an available card, use
`invalidate --job JOB.json SD_PATH ...` to drop stale reuse claims. An
existing unreceipted destination must be imported or cleared by its owner
before a runner can write there. Relevant files include assets with same-size
changes. Routine stage checks use size and type metadata along with existing
receipts and the 33-byte card marker. They do not rehash files on the board or
read back the payloads.

## Run and observe without a file-service dependency

Use the same job and evidence root with `--defer-results run-ID` to execute
one named automated fixture and leave its reports on the card. This option
may follow ordinary staging. It requires a successful fixture marker and
a fresh MOS command response. The phase records the expected report paths
as pending collection. Use the authorized file or offboard collection
procedure later. A deferred phase cannot use a fixture batch that starts
its own listener.

Use `verify-mos` with a fresh evidence root for a standalone MOS check under
the existing slot. Run it when MOS is expected to be at the prompt. It uses
keyboard input and the passive mainboard UART, and records a fresh command
response. It sends no request to the P4 file-service endpoints. It supplies
MOS evidence only. Handback separately verifies idle transfer status,
closed serial handles and any required firmware restoration before check-in.

### Printer mirror during automated RUN

Set `"run_mirror": "off"` on each fixture that requires the VDP printer
mirror disabled, for example a FRAME timing arm. The runner witnesses MOS,
changes directory and loads with the mirror enabled, then issues VDU 3
immediately before RUN. The guest must close its frame session and send VDU 2
on its common exit path before printing the configured success or failure
line. The runner captures the exit line and prompt and challenges MOS before
collecting results. A guest that exits silently will time out. Existing jobs
that omit this field (or specify `"on"`) retain their mirrored RUN command
and completion checks. Human starts and listener handoffs own their existing
mirror lifecycle.
