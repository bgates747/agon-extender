# Compact firmware proof and FLASH status

This is the agreed mainboard wire and the Extender relay for offline
qualification. The [VDPlet contract](../../../../agon-vdplet/docs/tasks/VDPL-064/TASK.md)
defines the read-only `A1/20–22` snapshot and the `A1/23` opt-in terminal
report for the existing FLASH update stream. Extender accepted wire v1
from the reviewed draft SHA-256
`ed60381477336250311424bd3164ac2c8720d744883e070b4c28113cadd6f6f5`.

## EMOS to P4

On the Legacy interboard UART, use `17 00 F3 length` (hex), followed by
one record. The P4's Legacy console parser consumes this envelope and
returns no synthetic keystroke. Network readers retrieve the latest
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
| 4, MOS terminal | Written bytes u32, actual ROM CRC32 u32, status u8 (zero is success) |
| 5, runtime VDP proof | Exact 84-byte VDPL-064 snapshot |

The Pi reads the ready record before sending confirmation. The sender
publishes the terminal record before releasing the post-write reset.
The post-write MOS publisher must run entirely from RAM while the ROM
may be unavailable. EMOS owns admission and supplies that bounded
transmitter while the installed ROM is still callable.
The publisher never enables interrupts or changes UART pin ownership.
Digest and CRC fields describe firmware bytes. The relay adds no
transport checksum.
