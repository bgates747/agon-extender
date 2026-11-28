# Olimex mainboard USB dependencies — November 28, 2026

The shared runner no longer downloads an installed firmware binary to verify
a FLASH write. It still enters ESP32 ROM download mode for the checksum,
listens to the mainboard console for several phases, and uses a USB control
line to reset Agon. A runtime checksum and slot query could remove ordinary
ROM entry on firmware that supports it. The Pi GPIO actuator could replace
USB reset after the wiring and reset-hold behavior are qualified. The
existing console provides distinct evidence and is worth retaining where
a job needs it.

## What was reviewed

The live sparse checkout was clean at
`660d73903d6b332f9c6ea8d8fe5857938b68d49f`. I screened its 45 materialized
paths, traced the entry points in the operator and authoring guides, and
followed linked reset, recovery, capture and legacy programming helpers in
the owner repository. I checked the separately pinned FLY-09 preload runner
at `55c8b83d549419f875bf0b4ac364a89003937074`. It adds a human-start phase
to the same checksum-only verification path. Recent Nurples and BENCH-026
records distinguish actual attempts from reachable code. The [older transfer
inventory](COVERAGE.md) and [USB ledger](USB-SERIAL.md) describe earlier
revisions with bulk reads. They remain historical evidence.

This review concerns the Pi5 connection to the **mainboard ESP32** through the
Agon USB-to-UART bridge. The Olimex Rev B design calls that bridge CH340T.
The P4's USB endpoint and an external WROOM ZDI programmer are separate.
Commands sent via the P4 and files moved over the interboard UART are also
separate. No target access, policy change, runner change or lease action was
performed for this review.

## Every mainboard USB use in the standard phases

| Use | What actually crosses the link | Can it be reasonably replaced? |
| --- | --- | --- |
| VDP install and restore, including an authorized restore through recover-after-run | After FLASH, esptool 5.1.0 enters the mainboard ESP32 ROM at 115,200 baud. The Pi sends SYNC and requests the MAC, loads a small RAM stub, reads 4,096 bytes of partition-table sector and 8,192 bytes of OTA selector, then receives a 16-byte MD5 calculated by the ESP32 over the exact application extent. The host computes its expected MD5 from the locally SHA-256-pinned image. The subsequent restart and fresh MOS witness are separate. | **Keep for unmodified stock builds today.** There is no commissioned stock runtime command that gives equivalent exact installed-image and slot proof. For cooperating builds, a small runtime query can replace the entire session, including the stub and ROM entry. See the proposed contract below. [Verifier](../../../scripts/olimex_vdp_ota.py#L282) · [ESP32 serial protocol](https://docs.espressif.com/projects/esptool/en/latest/esp32/advanced-topics/serial-protocol.html) |
| FLASH VDP confirmation and outcome | The ESP32's passive console returns command-correlated FLASH v1.9 banner, on-card input CRC, confirmation prompt, checksum result and reboot announcement. Pi sends commands, including the confirmation, via P4 keyboard HTTP and the interboard UART. The new application is written from eZ80 to VDP on the **onboard UART**. | **Keep for stock FLASH.** A future structured FLASH/updater interface can return these records over the interboard route. A human can see output on the monitor in an expressly human-operated procedure, but replacing the observer with a timer would lose the pre-write confirmation and CRC gate. [FLASH observer](../../../scripts/olimex_vdp_ota.py#L239) |
| FLASH MOS confirmation and outcome | Mainboard console returns the stored-file CRC, confirmation and FLASH's CRC of the written eZ80 ROM plus its restart announcement. The eZ80 writes its own ROM. No ROM image returns over mainboard USB. | **Keep for automated stock FLASH MOS.** An EMOS/FLASH change to emit a structured result to P4 or a durable command-correlated SD record could replace the observer. It must show the actual post-write ROM check, including when the update fails before reset. Human viewing is viable for manual jobs only. [MOS observer](../../../scripts/olimex_flash.py#L50) |
| Actual MOS readiness and handback | The Pi opens the joined-control passive reader, enables the VDP printer mirror, sends a fresh challenge through P4 keyboard and observes the response and returned prompt. Used by standalone `verify-mos`, post-flash verification and handback. The routine verification path does not upload any file over USB. | **Replaceable for a narrow idle-CLI check.** The existing listener start, small read, acknowledged EXIT and second invocation can prove command execution and reentry when MOS is independently known idle and the SD path works. Keep the passive witness for recovery where the SD path is suspect and for jobs that require exact command output. A P4 keyboard-ready flag proves admission only. [MOS witness](../../../scripts/olimex_vdp_ota.py#L329) · [Documented listener alternative](../../serial-monitor.md#observing-legacy-cli-and-application-text) |
| Fixture invocation, LOAD, CD, human preload and results | Mainboard console supplies command responses, prompts, pass/fail and optional native serial terminators. The host saves a local capture of the stream. Deferred and offboard staging still use the console for invocation. Normal result files go from Agon SD over interboard UART via P4. | **Replaceable per fixture.** A fresh, run-bound structured report returned through P4 can replace selected result markers where it supplies all required observations. It cannot establish the initial directory, successful LOAD or prompt by itself. Native timing traces, panic messages, boot logs and unmodified third-party programs need a capture path or a purpose-built equivalent. P4 screen text reads the P4-rendered screen and cannot substitute for Legacy mainboard output. [Fixture observer](../../../scripts/olimex_bench.py#L757) · [Capture protocol](../../serial-monitor.md) |
| Mainboard reset pulse and paired-reset hold | The Pi toggles mainboard bridge RTS through a joined-control serial opener. This asserts the same RST/EN net for eZ80 RESET and ESP32 EN. No serial payload is sent. The paired reboot holds Agon while the P4 resets via its separate USB link and reports pad release, then releases Agon. The digest path also pulses Agon after ROM entry. | **Keep USB RTS.** Smith removed the former Pi GPIO/transistor wiring on November 28, 2026. The mainboard's physical reset button remains available for attended resets. [Current USB reset](../../../scripts/reset_agon_usb.py#L44) · [Reset procedure](../../bench-reset.md) |
| Host preflight, port admission and evidence reads | esptool imports, version pins, udev/by-id identity, serial occupancy via `fuser`, and reads of previously saved verification records are Pi-local. Port admission generally still requires the mainboard device to be present. | **Keep.** Smith approved the existing checks on November 28, 2026. They open no serial port and send no data to the mainboard. [Port validation](../../../scripts/olimex_bench.py#L349) · [Runtime preflight](../../../scripts/olimex_bench.py#L1037) |

The serial opener itself is part of the reset story. Separate pyserial
DTR/RTS updates previously pulsed Agon when the user intended a passive
capture. Keep joined control-line handling on every remaining opener and
keep ROM sessions exclusive with passive capture. [Serial-open evidence
and procedure](../../serial-monitor.md#why-the-old-reader-reset-agon)

## Other routes and stale entry points

1. **The old direct USB writer still ships in the shared checkout.**
   The standard schema-3 dispatcher rejects it for mainboard jobs, but
   running `scripts/olimex_flash.py` directly reaches its standalone
   `program_mainboard` path. That path opens the mainboard ROM over USB,
   optionally reads a whole entry image, writes flash over USB, and reads
   the whole written extent back. It lacks the standard policy gate.
   It conflicts with FLASH-only writes and the current full-readback ban.
   The practical replacement is already deployed: use Agon FLASH from SD
   and the compact proof. Remove or fail-close the standalone entry point
   and dead dispatcher branch in a separate change. Keep historical
   receipts readable. [Policy gate](../../../scripts/olimex_bench.py#L189) ·
   [Legacy writer and standalone entry](../../../scripts/olimex_flash.py#L140)
2. **Old SHA/byte-proof adapters can still point to old runner revisions.**
   The current `app_readback` refuses before device access. Frozen older
   checkouts can still perform bulk reads, and older wrappers may require
   `readback.bin` or pin `4fc1ac7c`. Rebind those packets and migrate proof
   consumers to the digest receipt. Use an existing saved dump only as
   historical evidence. An unknown file or store that genuinely needs a
   backup cannot be reconstructed from a checksum. Stop if no approved
   export exists, rather than repurposing old hardware tooling. The
   [older caller inventory](COVERAGE.md) identifies the historic recovery
   and snapshot families.
3. **Optional passive capture tools share the console dependency.**
   The owner checkout's `serial_monitor.py` and targeted keyboard, UART,
   poll and visible-text capture tools use the joined-control reader.
   The sparse guide points to `serial_monitor.py` but the tool lives in
   the owner checkout. When the test measures native UART output or needs
   the crash trace, capture is the intended data. Use a bounded window
   and keep the original trace. The same output could be observed on a
   separately routed serial tap after qualification. Moving file results
   alone cannot reproduce it. [Monitor entry point](../../../scripts/serial_monitor.py) ·
   [Serial capture procedure](../../serial-monitor.md)
4. **P4 and external WROOM USB are different links.** P4 firmware install
   uses its own esptool target and USB port, and its reboot/pad-release
   reader uses that same P4 port. WROOM ZDI recovery reaches the eZ80 ROM
   through a separate programmer. The mainboard can still be held in reset
   through RTS while either board is serviced. Those reset-control actions
   do not send firmware over mainboard USB. [Paired reboot](../../../scripts/olimex_p4_app.py#L53) ·
   [EMOS recovery](../../mos-recovery.md)
5. **Legacy HEX and YMODEM are direct serial transfer capabilities.** The
   legacy VDP compatibility paths let a host send HEX records to eZ80
   memory or exchange YMODEM data and acknowledgements with Agon. The
   standard runner does not call either. For normal file staging and
   collection, the commissioned P4-staged UART client already replaces
   them. Treat an expressly needed memory debug transfer as a separate
   purpose. [Legacy transport description](../../architecture.md) ·
   [Source-level path trace](../PORT-003/command-consumption/README.md)
6. **Reset bridge and old recovery launchers can reach the same link.**
   The browser reset bridge executes its configured helper, so an RTS
   configuration inherits the same dependency as a CLI pulse. Current
   recovery guidance also retains passive console and read-only firmware
   proof where needed. Frozen captures, archived direct USB installers and
   unrelated consumer experiments are not independent current procedure.
   Unpublished custom jobs are outside this inventory. [Reset bridge](../../bench-reset.md#browser-button-through-the-bench-pi)

## Review decisions and options

**Item 1 accepted.** Use the runtime checksum and slot query for firmware we
control. Keep compact USB verification for unmodified stock only when fresh
proof is needed. Implementation is deferred. [Decision record](../BENCH-026.md#mainboard-usb-review-decisions)

**Item 2 accepted.** Plan structured FLASH VDP confirmation and outcome
through EMOS and P4 for builds and tools we control. Keep passive mainboard
USB observation for stock FLASH. Implementation is deferred.

**Item 3 accepted.** Plan structured FLASH MOS status through EMOS and P4
for tools we control. Capture the written-ROM CRC before reset, prove
fresh MOS after reboot, and keep passive USB for stock FLASH.
Implementation is deferred.

1. **Remove normal ROM entry for builds we control.** Add a read-only
   runtime query on the mainboard ESP32. The ESP32 computes a checksum from
   actual flash at the pinned offset and length. It returns the checksum,
   known layout, configured boot slot and separately the running slot.
   Tie the reply to a fresh challenge so a stale reply cannot stand in
   for the new boot. Carry it through the existing eZ80–VDP UART and an
   explicit EMOS-to-P4 result path, then from P4 to the Pi. Keep ordinary
   FLASH as the sole writer. Compare against the hash of the same host
   bytes, and keep command-correlated MOS evidence. A small SHA-256
   reply is sufficient. Check bounds and stop on mismatch or unavailable
   capability. The query has to exist in both the candidate and the
   production restore image to eliminate both ordinary USB sessions.
   [ESP-IDF running and boot partition APIs](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/system/ota.html)
2. **Reuse evidence from the verified OTA prototype.** The existing
   receiver demonstrated that the ESP32 can hash flash locally and report
   status without ROM entry. Its separate begin, verify and activate
   protocol is precedent, not a requirement for the minimal read-only
   query above. Its stock production return had no runtime slot/digest
   response. An updater CRC over received bytes, FLASH's pre-write
   checksum of the SD file, or the banner alone does not establish the
   actual installed range and running slot. For stock or unbootable
   firmware, retain the compact USB proof. If ROM cannot sync or supply
   the checksum and there is no qualified alternative, report that
   verification is blocked. [Verified OTA task](../BENCH-024.md) ·
   [Receiver and boot evidence contract](../../../../agon-vdplet/docs/tasks/VDPL-060/PROTOCOL.md)
3. **Recommission GPIO reset only if removing the USB dependency matters.**
   Keep the current paired startup ordering, including the hold until
   P4 pad release. That ordering has separate bench evidence. Removing
   ROM entry would also remove the need for the second pulse that exits
   the loader. It would not by itself replace ordinary reset or the
   console witness. [Paired-reset finding](../BENCH-022/FINDINGS.md)
4. **Leave the passive console in place where it carries evidence.** On the
   retained compact VDP cycle, the FLASH transcripts were 1,713 B and
   1,701 B. A fresh MOS witness was 52 B, the scanline console was 486 B,
   and its separate SD result was 63 B over P4-staged UART. These are
   saved evidence lengths, not wire overhead. There is little throughput
   benefit to replacing these short console records. Use the existing
   listener witness for limited idle-MOS checks when appropriate. Consider
   a receive-only UART tap with a compatible host capture interface if the
   physical USB bridge itself proves unreliable for console output.
   An explicit structured evidence relay could cover selected jobs.
   Preserve EMOS display ownership and native trace fidelity.
5. **Avoid optimizing the wrong part of esptool.** The pinned 5.1.0
   classic ESP32 ROM API can return MD5 without a stub. Its no-stub flash
   read path uses 64-byte blocks, so preserving the current metadata
   checks would require 192 reads and still require the same ROM sync.
   Changing to the CLI or PlatformIO would also retain ROM entry. Neither
   is a practical substitute for the runtime path. The earlier Nurples
   failure stopped at SYNC before table, selector or app data, so removing
   the full download fixes a different failure exposure.
   [Espressif ROM and stub protocol](https://docs.espressif.com/projects/esptool/en/latest/esp32/advanced-topics/serial-protocol.html)

**For review.** The routine full USB binary read is already prohibited.
The actionable gaps are the old executable bypass and the ordinary
mainboard flash verifier's need to enter ROM. Hardware and operating
procedure changes remain separate from this review.
