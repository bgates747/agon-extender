# REMOTE-010 — On-screen SD transfer progress

Show overall progress and current-file progress on the Agon while the
foreground `sdserve` listener runs. Use two fixed screen rows, with the
filename only, and keep the EMOS ROM and P4 firmware sizes unchanged.
The display code belongs in the SD-resident `/emos/sdserve.bin` EMOSlet.

## Proposed display

```text
Upload   3/8 files   1.25 / 4.00 MiB   31%
terrain.dat          256 / 512 KiB     50%
```

The first row counts completed files and bytes transferred across the batch.
The byte count includes progress on the current file. The second row shows
the current file's basename, its transferred and total bytes, and its percent
complete. Use `Download` for the reverse direction. Scale units consistently
within each row.

```text
Upload complete   8/8 files   4.00 MiB
Press Esc to exit listener
```

On success, replace the file row with the listener's standard Escape-to-exit
prompt. On failure, show `Upload stopped` or `Download stopped` on the first row,
retain the counts, and show the affected basename and a short error on the
second row. Keep detailed errors in the existing logs. Count an upload as
complete after activation and a download after the receiver confirms
completion. A byte count reaching 100% can precede that confirmation.

## Proposed implementation

1. Reuse the current file's known length and advancing offset from
   [the transfer protocol](../protocols/mainboard-sd.md). The initiating
   host supplies the batch file count and sum of byte lengths once, since
   the listener otherwise sees files individually. Sum the local upload
   sizes or use existing remote size metadata for downloads. Where the host
   lacks a total, show the available count and bytes without a batch percent.
2. Determine how to convey batch start and completion through the existing
   host-to-listener path. Keep metadata bounded and optional so existing
   clients can transfer files normally. Keep state in the EMOSlet and
   avoid adding traffic per block.
3. Position the cursor explicitly and overwrite the same two rows. Pad
   shorter updates to erase leftover characters. Fit the active text width
   without writing into the wrap column. Truncate a long basename before
   dropping the counts. Limit updates to a few per second and always
   display the terminal result. Return to the normal MOS prompt on exit.

## Verification and review boundary

After design approval, check a multi-file upload and download, a single
file, an empty file, an unknown batch total, a long name in a narrow mode,
and a failed transfer. Verify the two rows never scroll, the prompt returns
normally, and the progress counters agree with the transfer receipts.
Compare transfer time against the current listener and check linked EMOSlet
size and memory fit.

## Offline implementation

The runner's staged UART upload and report-collection paths send optional
display metadata through the existing direct SD RPC endpoint. The listener
advertises support with HELLO bit `0x0200`. Display operation `0x30`
carries a batch header, expected-file announcement, file confirmation or
stop notice. The host sends these between staged jobs. The listener updates
the byte counters from filesystem progress and never exchanges a display
record per block. A host confirmation comes after the staged receipt and,
for downloads, after the host has received the file. A listener that does
not advertise the capability uses the existing transfer flow.

The screen uses the bottom two text rows and leaves the wrap column unused.
It shortens the labels and filenames when space is tight. Success replaces
the file row with the existing `Escape returns to MOS.` prompt. An automated
job still exits the listener through its normal checkout sequence. Errors
seen by the listener render immediately. A host-side failure can update the
display if its RPC can still reach the listener.

- Listener source `e315473a42a943f3105d837f05d1472e5e5c086c` and host runner
  `7c40571a07358e2aa9e6bdd2e30cae3bc75b7184` are in separate local worktrees.
- Candidate `sdserve-v0.4.0-b2026-11-29-21-05-39Z.bin` is 26,719 bytes,
  592 bytes larger than the installed listener. The link leaves 2,398 bytes
  between the end of static storage and the end of the 32 KiB MOSlet slot.
  SHA-256 `810e466828bd9ab1a8a000ab75b475d022fb24ef37fe10972b01922d5fe4ae07`.
- The host runner passed 97 tests. The listener suite passed 64 tests with
  one expected fast-mode-only skip. Evidence is under
  `agents/remote010/offline-r01/`.

## Olimex deployment, November 29, 2026

The first worker stopped before launching the listener or writing to the SD
card because the CLI witness and listener launch used the same evidence label.
The authorized continuation used distinct labels and a fresh evidence
directory. It staged the new EMOSlet over UART, exited the old listener, and
used MOS to archive the previous file and select the new `/emos/sdserve.bin`.

The installed listener advertised the progress capability. Both directions
completed with accepted file-progress and completion records. The independent
UART readback exactly matched the installed 26,719-byte binary. The worker
joined and verified a responsive MOS prompt, idle transfers and released
serial handles. The prior listener is archived on the card under
`/agents/extender/backups/listener/remote010-r01/previous.bin`. Evidence is
under `agents/remote010/deploy-r01/continuation-r01/`.

## Progress position follow-up

After Smith reviewed the display, the listener was changed to query the text
cursor below its banner and anchor the two progress rows there. At the bottom
of the screen it makes room once, then redraws those rows in place. The
review build from listener commit `dbae94e` is 26,996 bytes with SHA-256
`f80f4b83e477c1b6d7fc0aaed44676822bdf0c3ef19549f3a117fbf26214fe88`.
It was installed and read back exactly. The repeated upload/download smoke
passed and the worker verified MOS and idle transfers. Evidence is under
`agents/remote010/anchor-r01/deploy-r01/`.

**Accepted for Olimex production on November 29.** Smith confirmed the revised
row placement visually. The live SD receipt and production companion bind the
exact build. No throughput comparison was made.
