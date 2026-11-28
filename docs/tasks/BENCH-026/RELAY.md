# Compact firmware proof and FLASH status

This is the agreed mainboard wire and the Extender relay for offline
qualification. The [VDPlet contract](../../../../agon-vdplet/docs/tasks/VDPL-064/TASK.md)
defines the read-only `A1/20–22` snapshot and the `A1/23` opt-in terminal
report for the existing FLASH update stream. Extender accepted wire v1
from the reviewed draft SHA-256
`ed60381477336250311424bd3164ac2c8720d744883e070b4c28113cadd6f6f5`.

## Foreground MOSlet to P4

The Pi loads the SD utility at `0B0000` and runs it on demand. The MOSlet
checks the exact production Eirene r06 identity and Legacy routing before
registering its temporary VDP callback or using `ext.sdlink`. It acquires
the existing foreground gateway, sends its records, and releases the
gateway and callback on exit. Production EMOS supplies the ordinary
`17 00 F6 length` envelope over the Legacy interboard UART. P4 recognizes
`OF` records in its existing F6 handler and passes ordinary SD records
through the existing SD service. Network readers retrieve the latest
complete record with `GET /diagnostics/firmware-status`, which returns a
JSON object with a hex string in `record`. An empty string means no record.
This read-only endpoint does not send bytes to EMOS, open a listener or
change routing. A Pi operation holds the ordinary lease and bench lock.

Records begin with ASCII `OF`, version 1, one kind byte and an eight-byte
nonzero operation challenge in little-endian order. Remaining integers are
little-endian. An operation uses a fresh challenge and the Pi checks it
on every response. The P4 stores only the latest complete record.

| Kind | Body after challenge |
| --- | --- |
| 1, VDP input ready | File bytes u32, on-card CRC32 u32 |
| 2, VDP terminal | Receiver error u16 (zero is success), selected slot u8, reboot intended u8 |
| 3, MOS input ready | File bytes u32, on-card CRC32 u32 |
| 5, runtime VDP proof | Exact 84-byte VDPL-064 snapshot |

The EMOS F6 service requires at least 20 bytes. The MOSlet pads the
16-byte VDP terminal record with four zero bytes; P4 validates the
padding and exposes the original 16 bytes. The Pi reads the ready record
before sending confirmation. The VDPlet receiver sends the terminal
result to the MOSlet before the VDPlet reboot countdown.
Digest and CRC fields describe firmware bytes. The relay adds no
transport checksum.

## MOS write receipt over passive USB

The MOSlet releases its gateway before the eZ80 writer starts. After
programming, the RAM-linked FLASH writer calculates the CRC32 across the
written ROM and emits a line using the existing UART0 console output.
The Pi already has the mainboard USB serial bridge open for passive
capture. It expects `FLASHMOS1 <operation> <bytes> <crc32> <status>` on its
own CRLF-terminated line. The lower-case hexadecimal fields have widths
16, 8, 8 and 2 respectively. A zero status identifies a successful ROM
CRC comparison. A nonzero status is a failure and the CRC field may then
be diagnostic. The Pi requires a fresh matching operation, the full
128 KiB extent and the expected CRC, journals the receipt, closes the
reader, then triggers the ordinary RTS reset and verifies fresh MOS.
The written ROM stays on the eZ80. A bad or absent receipt stops before
reset.

## First physical packet, held for review

The first packet names the particular firmware legs that support this relay.
The ordinary runner still uses the existing method for jobs without a
`flashproof` section. That section pins the SD utility using the usual
`path`, `bytes` and `sha256` fields under `tool`. Its `runtime`,
`vdp_status` and `mos_status` lists name the supported `candidate` and
`restore` legs. Omitted status legs use the existing passive FLASH
observer. Both VDP legs require runtime proof unless the job explicitly
sets `compact_rollback: true` and pins the current production return.
Missing or incorrect evidence on a selected leg stops the phase.

1. Stage the MOSlet, candidate VDP image and fixture over UART. Use the
   commissioned on-card production VDP image for the return. Install the
   opt-in P4 build. The packet leaves the production EMOS ROM installed.
2. Install the new VDPlet with the stock FLASH observer because entry VDPlet
   v0.1.4-alpha does not emit structured updater status. Query the new VDP
   through the runtime relay and prove fresh MOS. Run one short MOS fixture
   that writes a small report, then collect the report over the usual UART.
3. While the new VDPlet is running, use structured FLASH VDP status to
   restore pinned production VDPlet v0.1.4-alpha. Use the approved compact
   USB checksum on this leg and prove fresh MOS after restart.
4. Restore production P4 and perform normal handback. The MOS write-CRC
   path is exercised offline and will need a separately authorized
   physical MOS write to qualify it.

A second controlled VDPlet artifact is available for a later round trip
without the USB checksum. The report-based verdict has a separate, production
firmware pilot. These are candidate tests awaiting Smith's review.
