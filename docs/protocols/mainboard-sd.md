# Mainboard SD service wire contract

Checked protocol major1 and checksum-free fast major2, maintained for
the EMOS-owned gateway, P4 service and foreground `sdserve` application/EMOSlet.
The [operating guide](../mainboard-sd.md) owns invocation and installed identities.
Olimex v0.3.0 uses major2 UART records for the control path alongside the
[staged PARLIO payload paths](mainboard-sd-staged.md). Major2 changes checksum semantics
while preserving the existing packet offsets and resident gateway ABI.
The Author's standing policy forbids operational major1 traffic without an
explicit request; its checked implementation remains compatibility code.
Record contract revisions before changing wire behavior. Artifact lifecycle and
qualification apply to exact combinations, not every implementation of major 1.

## Actors and ownership

1. The developer host initiates operations through P4 Ethernet HTTP. P4 owns a
   single outstanding request and a retained last result. Its HTTP handler only
   copies bounded messages into the service queue; it never writes UART.
2. The existing P4 console process is the sole UART1 owner. It multiplexes the
   service with stock keyboard traffic at whole-packet boundaries, prioritizing
   pending keyboard events. RTS/CTS remains enabled at 1152000 8N1.
3. EMOS owns the resident gateway service, `ext.sdlink`, behind the existing
   gateway ABI. It admits the foreground ordinary application or supported
   `ext.sdlink` MOSlet caller only in Legacy with Extender
   keyboard selected and healthy. It does not select ExCom, disable input or
   expose UART registers/interrupt vectors. It resets application admission on
   application entry/exit, transport fault and explicit close.
4. The `sdserve` eZ80 application/EMOSlet owns file operations in foreground context.
   EMOS does not run a filesystem server in its ISR. A running game does not
   simultaneously run this foreground listener.
5. P4-local SD and onboard VDP are not endpoints; this service neither updates
   nor requires a file-transfer handler in onboard VDP.

## Packet layout

All integers are unsigned little endian. Maximum record length 240 bytes;
header 20 bytes, payload 0..220 bytes. No native C structure packing on wire.

| Offset | Width | Meaning |
| --- | --- | --- |
| 0 | 2 | ASCII SD |
| 2 | 1 | Protocol major: 1 checked; 2 checksum-free fast |
| 3 | 1 | Kind: 1 request, 2 response, 3 service presence |
| 4 | 4 | Nonzero session ID chosen by host; presence uses application boot ID |
| 8 | 4 | Request sequence; starts at 1, strictly increases, no wrap within session |
| 12 | 1 | Operation |
| 13 | 1 | Status; zero in requests |
| 14 | 2 | Payload length |
| 16 | 4 | Major1: CRC32/ISO-HDLC of header0..15 plus payload; major2: reserved zero |
| 20 | variable | Payload |

In major1, CRC starts FFFFFFFF, reflected polynomial EDB88320, final XOR FFFFFFFF. Empty
payloads remain CRC protected. Validate full length/magic/version/kind before
queueing or interpreting an operation. CRC is corruption detection, not sender
authentication. The service is deliberately launched on this development LAN;
it is not an Internet-facing file server.

Major2 encoders write zero at16..19 and never compute a packet CRC; decoders
check framing, bounds, version, identity and reserved zeros. Payload corruption
is not detected by a checksum. The20-byte envelope is retained because installed
EMOS gateways admit records of20..240bytes. Removing its reserved four bytes
would require a separate resident firmware change; none is introduced here.

EMOS -> P4: private owned envelope `23,0,F6,length,record`. P4 -> EMOS:
`8D,length,record`. F6/8D are local Extender service selectors, never sent to
stock onboard VDP. Existing F7 console control, 81 keyboard, 88 settings and
8C/QTG diagnostics retain their meanings. No file bytes become keyboard events.
An incomplete envelope has a 250ms total assembly deadline. No interleaving
inside a record; a full 240-byte return record takes about 2.1ms on this UART.

### Experimental 512-byte UART1 upload

The foreground fast listener probes sdlink operation 11 and advertises
HELLO capability `0x0400` only when the resident gateway accepts it. An
updated P4 staged-upload worker uses that bit to select 512 file bytes per
logical WRITE. The worker uses the ordinary 212-byte limit with older
listeners. The direct host client and download path keep their current limits.

The P4 console owner sends a logical WRITE longer than 240 bytes as consecutive
`8D` envelopes. Each has a one-byte envelope length followed by `FE`, a
zero-based fragment index, and up to 238 bytes of the logical record. The
logical WRITE still has its existing 20-byte SD header, transfer ID and offset.
An index-zero fragment starts or restarts EMOS assembly. EMOS publishes only
a complete ordered WRITE to sdserve. The listener sends one ordinary reply
after the file write for the whole logical request. Retry retains the same
session and sequence, so the existing reply cache prevents a second write.
FINISH still syncs and closes the file before activation. Fast mode remains
checksum-free.

EMOS admission/copy must be bounded, including pointer/capacity checks in
the permitted caller region. Current `emos_sdlink.c` bounds complete buffers to
`0x040000 <= address < 0x0B8000`, including the MOSlet region, with containment
checks for their lengths. This is the resident SD service's supported MOSlet
exception, not admission of external `.emo` providers. See the
[EMOS utility contract](https://github.com/bgates747/agon-emos/blob/main/docs/emos-utilities.md)
and [deployment evidence](../tasks/AUDIT-008/HARDWARE.md).
The receive ISR stores at most one admitted record;
the foreground copies it under a bounded interrupt lock. Record/file semantics
belong in the application; valid keyboard packets never wait for filesystem I/O.
Oversized/unowned frames are consumed by declared length, not scanned as keys.
Malformed service records cannot acquire filesystem access. Transport framing
loss follows explicit fault/re-admission, not silent byte-stream continuation.

## Gateway and local lifecycle

Existing 66-byte EMOS gateway request, ABI 1.0, operation SERVICE=2 and reserved
provider `ext.sdlink`. The first input byte selects OPEN=0, RECEIVE=1, SEND=2,
CLOSE=3. SEND carries one complete record after the selector. RECEIVE copies a
whole record to the caller's bounded output; outputLength=0 means no message.
OPEN/CLOSE have no payload. Reject unsupported combinations before UART access.
This extends an owned Core service; transient modules cannot take over UART1.

Presence messages announce an active application and refresh its lease once a
second; absence for five seconds makes P4 report offline. Boot identity changes
invalidate pending/cached results. Requests while offline are not transmitted.
Presence/session IDs describe incarnation, not a reset guarantee or security key.
CLOSE/normal exit marks the service unavailable. P4 reset requires fresh service
presence and session handshake; it must not discard physical keyboard admission
without following the existing keyboard lifecycle.

## Host request lifecycle

1. GET `/sd/status` returns online/pending state, boot ID and the protocol from
   the listener's presence (0 before discovery,1 checked,2 fast). The host
   selects its carrier before HELLO. CLI `--fast` refuses major1 before sending
   any record, without a fallback to checked traffic.
2. POST `/sd/rpc` submits one binary request (Content-Length required, <=240).
   Return HTTP 202 while pending, HTTP 200 with the binary completed response,
   409 for another outstanding/conflicting request, 400 for malformed input and
   503 while the agent is offline. The handler does not block waiting for SD.
3. The host repeats the identical POST to poll/retry. P4 retains the completed
   response until the next accepted request. Same session/sequence with different
   bytes is a conflict. Retransmission never silently advances a file offset.
4. The application also caches its last request identity and response. Repeated
   requests return that response; stale or skipped sequences are rejected.
   A new session begins with HELLO while no transfer needs recovery. Host loss
   does not grant a new caller permission to discard a pending staged write.
5. Single outstanding request is the credit limit. At most one whole record is
   queued per direction; no unlimited network or interrupt backlog. The host
   deadline is bounded and reports uncertain completion explicitly; it does not
   report a timeout as proof that an operation did not execute.

## File operations and persistence

Operations: HELLO=1, STAT=2, LIST=3, READ=4, BEGIN_WRITE=5, WRITE=6,
FINISH_WRITE=7, ACTIVATE=8, CANCEL=9, RECOVER=10, EXIT=11.
The following payload layouts are frozen. `path` is a one-byte byte-count
followed by 1..120 ASCII bytes; `u16`/`u32` have the endian convention above.
No implicit terminator or structure padding is transmitted.

Staged target paths are at most 112 bytes, leaving eight bytes for `.p17part`
and `.p17meta` within the general 120-byte READ path limit. Reject longer write
or recovery targets before creating any sibling files.

| Operation | Request payload | Successful response payload |
| --- | --- | --- |
| HELLO | empty | boot:u32, max-data:u16, features:u16 |
| STAT | path | size:u32, attributes:u8 |
| LIST | cursor:u32, path | next-cursor:u32, eof:u8, optionally attributes:u8,size:u32,name-length:u8,name |
| READ | offset:u32, count:u16 (<=216), path | total-size:u32, actual data (0..count bytes) |
| BEGIN_WRITE | transfer:u32, length:u32, expected-crc-or-fast-zero:u32, path | transfer:u32, next-offset:u32 |
| WRITE | transfer:u32, offset:u32, data (1..212 bytes) | transfer:u32, next-offset:u32 |
| FINISH_WRITE | transfer:u32 | size:u32, crc-or-fast-zero:u32 |
| ACTIVATE | transfer:u32 | empty |
| CANCEL | transfer:u32 | empty |
| RECOVER | action:u8, path | state:u8 |
| EXIT | empty | empty, then close service and return to caller |

HELLO features bit0 read, bit1 staged write, bit2 listing, bit3 recovery.
Bit4 (0x10) means the listener was started with `--fast`. Earlier installed
sdserve v0.2.0 retained major1 packet CRCs and omitted only whole-file rereads;
its evidence stays historical. Prepared bit6 (0x40), together with bit4 and
major2, identifies corrected fast operation with no CRC work. The new host
requires all three before a fast BEGIN. Checked major1 semantics are unchanged.

LIST
returns at most one entry, advances a zero-based filesystem enumeration cursor,
and skips dot entries; a concurrent directory change invalidates a stable-list
assumption. Names too long for a record return an error, not a truncated path.
READ count=0 returns size without file data. Presence has empty payload;
operation 0 online, operation 1 closing. Status codes: 0 OK, 1 bad request,
2 unsupported, 3 busy, 4 stale session, 5 sequence conflict, 6 filesystem error,
7 integrity failure, 8 recovery required. Error payload optionally carries one
byte underlying FatFS result; otherwise it is empty. Sequence validation errors
do not advance the expected sequence. Other accepted operations, including
filesystem failures, do advance and are cached. Major1 CRC-invalid and major2
structurally invalid records are dropped. The listener rejects a wrong major
for its startup mode before interpreting an operation.
Status 4 is exclusively a stale session. An invalid/inactive transfer ID within
the current session returns bad request (1), advancing and caching normally;
it must not be confused with a session rejection that did not execute.

Paths use bounded ASCII byte strings, resolved to absolute MOS paths;
reject embedded NUL, traversal and overlength rather than truncating. The
application has an explicitly configured root. Avoid interpretation as MOS
commands. Paths and hashes are data; no arbitrary host shell execution endpoint.

READ includes explicit offset/count and returns actual bytes with EOF/size.
LIST is paginated with an explicit cursor. BEGIN_WRITE includes transfer ID,
target path, expected length and CRC32; it creates a new staged sibling without
truncating the current target. WRITE includes transfer ID and exact next offset.
Check filesystem return codes and byte counts. ACK of WRITE means accepted into
the open staged file, not power-failure durability.

FINISH_WRITE requires the complete declared byte count and syncs/closes with
checked results. Normally it then rereads the stage and verifies length/CRC.
With corrected fast major2, it returns the declared size and zero without
computing a digest. Earlier major1 fast bytes echoed an unmeasured CRC.
The internal state is finished, not necessarily verified. ACTIVATE is separate and preserves
a recoverable old target. For target T, siblings are T.p17part (staged data),
T.p17meta (fixed metadata) and T.p17bak (previous target). BEGIN rejects any
pre-existing sibling rather than overwriting a prior transaction. Metadata is
magic SDT1, transfer:u32, expected-size:u32, expected-crc:u32, metadata-crc:u32;
the last CRC covers its first 16 bytes. Write/sync/close metadata before data
admission. Its immutable expected identity is used for post-restart recovery.
These sidecar suffixes are reserved and cannot themselves be client targets.

Fast major2 uses20-byte SDT2 metadata: magic, transfer ID, declared size, then
eight reserved zero bytes. BEGIN and MOVE require former CRC fields to be zero;
no endpoint calculates a replacement checksum. Fast recovery does not evaluate
old SDT1 metadata: it reports invalid metadata and preserves files for explicit
checked recovery or direct card inspection. Checked recovery preserves SDT2.

ACTIVATE requires this session's active, finished transfer; FINISH has already
closed the stage and performed the normal-mode stage digest. ACTIVATE does not
repeat that stage digest. It checks sibling state, moves an existing target to
backup, then renames the stage to target. Normal mode verifies the activated
target's size/CRC; fast mode skips that target digest. It then removes metadata,
retaining the backup for explicit recovery cleanup. Filesystem failures return
the corresponding error; invalid sibling state returns RECOVERY_REQUIRED.
Inspect retained files after failure rather than assuming a rename completed.

The listener does not close other MOS users' handles or provide global open-file
locking. Do not replace an executing file or an open EXEC/autoexec batch. There
is no automatic execution or deletion of the previous version.

RECOVER action 0 inspects (state bits: target=1, part=2, metadata=4, backup=8;
metadata-invalid=16), action 1 restores backup only when the target is absent,
action 2 explicitly abandons a stage/metadata when no transfer is active and
either the target is present or valid metadata exists with both target and
backup absent, and action 3 removes a previous backup only after the current
target can be opened/read and the host explicitly requests cleanup. Never remove
an existing target as a side effect of recovery. Invalid/ambiguous metadata
reports recovery required and preserves files. The absent-target action-2 case
allows an interrupted first upload to be discarded and retried; it never removes
a target or backup. Missing target plus valid backup
is recoverable even if power failed before the new target rename. If a new
target exists alongside metadata, compare its identity before retiring metadata;
never infer success just from filename presence. This is a recoverable scheme,
not a guarantee against physical media failure. FAT rename is not assumed atomic
against power failure. Do not delete the only good copy or report ACTIVE on an
uncertain close/rename. Cancellation cleans only the identified stage; recovery
never follows an unvalidated pointer/path from a damaged record.

Service responses identify bad input, unsupported operation, busy, stale session,
sequence conflict, file error, integrity failure and recovery-required distinctly.
Include the underlying MOS/FatFS error where available. No raw POSIX success
assumptions for MOS handles: use the documented API and filesystem result values.

## Bootstrap, bounds and acceptance

An initial service binary and possibly updated EMOS must reach the SD before
network servicing exists. Inspect installed supported loaders before proposing
a single commissioning card transfer. Typed commands cannot create a nonexistent
loader. Do not patch resident addresses to avoid the ownership contract.

Resident steady state includes one 240-byte EMOS receive mailbox and a 244-byte
transmit buffer. The listener uses bounded parser storage and I/O chunks; P4
retains one pending/result pair in addition to ordinary firmware queues. The
current resident and listener layouts have separate ROM/RAM bounds. Use the
[EMOS contract](https://github.com/bgates747/agon-emos/blob/main/docs/emos-v1-contract.md)
and [build guide](../building.md), and recheck guards for each candidate rather
than applying an old firmware's spare-byte measurement to a new build.

Host fixtures must cover arbitrary binary starts, empty files, >64KiB transfers,
lost ACKs, duplicate/conflicting requests, truncation, bad CRC, stale sessions,
disk errors and interrupted activation. Physical qualification checks readback,
keyboard coexistence and ten unattended cycles in the retained normal-mode
qualification. Fast-mode checks require their own declared scope. Graphics and
timing offload do not belong to this gate. A hung eZ80 cannot service requests;
the independent [reset bridge](../bench-reset.md) is a separate authorized
operation, not a wire-protocol recovery or proof of transaction completion.
Preserve uncertain-transfer evidence and distinguish P4 reset from Agon reset.

References: official MOS API.md filesystem/UART sections; EMOS
src/emos_keyboard.c, src/emos.c and docs/emos-v1-contract.md; P4
console_hardware.inc/console_stream.hpp and wired_network_service.cpp. Listener
file semantics are implemented by agon-emos projects/sdserve/src/service.c; host
verification is in scripts/sdcard.py. The operating guide links exact retained
builds and acceptance limits. Frozen procedures require review before reuse.

## Corrected checksum-free fast upload (development installation)

The listener selects fast mode for its whole foreground invocation. The host
`put --fast` skips its independent stage and activated-target READ comparisons,
and reports activation without verification, never a verified SHA256. Major2
performs no packet, file, metadata, MOVE-descriptor or recovery CRC calculation.
Exact write counts, sync/close errors, sequence/replay, path/root/self protection,
staging and backups remain. Fast recovery action2 compares declared size when
the stage is absent, without proving equal contents. Action3 checks target
open/size/one-byte-read/close results before explicit backup removal, without
reading the entire file. Other modes' metadata is preserved, not reinterpreted.
Old clients/listeners are incompatible with major2; new host CLI `--fast`
refuses a legacy peer before sending HELLO.

This can accept corruption that full readback catches. It does not promise
power-atomic replacement. A fast listener also uses major2 for downloads,
directory operations, presence and errors. Earlier physical timing evidence
belongs only to the [original fast implementation](../tasks/REMOTE-005/FAST-TRANSFER.md);
it does not qualify or measure the corrected path.

## Development directory extension (not deployed)

The locally tested listener advertises HELLO capability bit 0x20. Hosts must
require that bit before using operations 12–14; current installed v0.2.0 does
not advertise it. Existing framing and operations 1–11 are unchanged.

1. MKDIR (12): one length-prefixed path using the existing path encoding.
2. REMOVE (13): mode byte followed by one length-prefixed path. Mode 0 deletes
   one file or empty directory; mode 1 validates mutation guards without changing
   storage. A recursive client must preflight before descending into children.
3. MOVE (14): total length u16, offset u16, descriptor CRC32 (major1) or reserved
   zero (major2) u32, then at most
   184 descriptor bytes. Descriptor: class 6 u8, options 0 u8, source length u16,
   destination length u16, reserved 0 u16, then exact source and destination
   bytes. Each path is at most 120 bytes; descriptor at most 248 bytes. Reply:
   next offset u16 and completion u8. Only the complete validated descriptor
   executes a rename. No overwrite is supported.

The listener enforces case-insensitive export containment, root/journal/live
utility protection and rejects mutations during staged file transactions. Another
operation or new session discards partial move assembly. Exact duplicate records
use existing reply replay, including the final rename acknowledgement. Host
recursion is bounded, reports completed entries and has no all-tree atomicity.
See [local results](../tasks/REMOTE-005/A07-RESULTS.md) for qualification limits.
