# Olimex bench production firmware maintenance

Extender owns EMOS and the Extender VDP on the P4. VDPlet owns the mainboard
VDP. The owners supply the exact restore images and coordinate changes so that
ordinary operators can rely on the bench's production baseline at checkout.
The [operator procedure](../docs/operations/olimex-bench/README.md) lists the current artifacts.

1. Confirm the production build for each affected processor with its owner.
   The owner retains the binary at a durable location with its exact SHA-256,
   source revision, and write scope. Check that operators can fetch it using
   the same access they have for bench work.
2. Between test slots, establish the intended baseline under exclusive
   custody. Install the affected production images, verify the writes and
   startup, and record the resulting baseline.
3. Publish the current direct binary links and hashes in the bench procedure
   before the next ordinary slot opens.

The [current release](current.yaml) selects the qualified Olimex bundle and
the current mainboard companion. The [bundle manifest](bundles/olimex-uart-v0.4.0/bundle.yaml)
records the original qualification and immutable artifacts. The
[mainboard companion manifest](companions/olimex-mainboard-vdplet-v0.1.4-alpha.yaml)
records the mainboard application update, its physical smoke and the
retained v0.1.3-alpha rollback.

Keep an executing job's frozen pins. Before dispatching a prepared exception
job after a mainboard standard change, verify the current OTA slot at checkout, rebind the raw FLASH restore app
and slot to the new standard, and rerun preflight. Retained padded files
serve legacy records and expressly authorized recovery procedures. A deliberate
old-firmware comparison keeps its selected test image.

## Provision the SD recovery copies

Before handing back a new production selection or a replacement SD card,
the Extender owner ensures the standard and previous-standard raw images are
available under `/extender/recovery/vdp`. Upload each newly deployed image
and read it back once over P4-staged UART for a byte-for-byte comparison with
the pinned release on the Pi. Retain the joined handback and the image's
`*-verified.json` receipt.

The runner also accepts published alternate FLASH images from this inventory,
such as a stock Bistromathics comparison build once provisioned. Record raw
VDP applications under `/extender/recovery/vdp/` and EMOS ROMs under
`/extender/recovery/emos/`. A job identifies each image with its exact byte
count and SHA-256. The Pi uses the recorded SD path for both candidate and
restore selections. Offboard staging plans exclude published files as well.

Reuse existing receipts when the card and files are unchanged. A version
moved from standard to rollback keeps its original receipt. Routine jobs
use the published receipt to select the file and the utility's on-card CRC
only when FLASH is needed. Repeat
a full SD readback only for a documented reason such as a replaced card,
lost file, or evidence of corruption. Reconcile the affected receipt first.
For interrupted initial deployment, recover an existing verification receipt
if available. If the upload finished and the file is still unrecorded, document
that reason and use `--verify-existing SD_PATH` to complete that file's
initial verification.

Use the commissioned checkout, local bench config and its SHA-256, operator
chat ID, live scheduler-state path and a fresh output directory. Run the same
command first with `preflight` and then with `provision` under the granted slot
and normal joined process procedure.

```bash
.venv/bin/python scripts/olimex_vdp_cache.py \
  --config BENCH.local.json --config-sha256 CONFIG_SHA256 \
  --lease-state SCHEDULER_STATE --operator OPERATOR_CHAT_ID \
  --out EVIDENCE_DIR preflight
```

During `provision`, the tool verifies MOS on entry and handback and checks
that the transfer listener is stopped and ports are free. Apply the normal
bench stop procedure on failure. Provisioning prepares SD files. FLASH runs
only during an authorized installation or restore.

## Publish the completed SD receipt

After the worker has joined and handback is recorded, give the publisher
a JSON release pin with `bytes` and `sha256` from the release manifest
and the original `*-verified.json` from provisioning the current Olimex
card. VDP applications and EMOS ROMs use the same command.

```bash
.venv/bin/python scripts/olimex_firmware_publish.py \
  --release-pin RELEASE_PIN.json --receipt EVIDENCE_DIR/IMAGE-verified.json
```

The publisher compares the pin with the receipt, checks joined completion
and handback, and updates the [SD firmware inventory](olimex-sd-firmware.json).
It records the receipt's SD path and digest alongside the release pin and
keeps all other entries. Publishing the same receipt again leaves the catalog
unchanged. A path already assigned to different bytes requires a new
versioned path. To test publication with a separate catalog, pass
`--inventory COPY.json`.

The publisher reads only host records. It needs neither the firmware binary
nor the card. Review the catalog diff and publish it with the release
documentation. Refresh the commissioned checkout between reservations so
the runner can use the new entry.
