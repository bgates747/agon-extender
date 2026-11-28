# Offline qualification for the Olimex USB audit follow-up

This records the original R01 offline packet. Smith subsequently chose the
[on-demand MOSlet](RELAY.md) for the firmware packet. The report-only pilot
remains separate.

Both packets passed host-only preflight. The first exercises runtime VDP
proof and structured FLASH status, with compact USB reserved for the
approved first restoration of VDPlet v0.1.4-alpha. The second exercises
the report-only verdict on the current firmware. Extender holds the
priority reservation and stopped before physical testing.

## Pinned sources and evidence

| Part | Pinned identity and offline result |
| --- | --- |
| Mainboard VDPlet | VDPL-064 wire commit `9e6bffc2df3c145d9463f31a934663bfb270b563`. Both 1,121,152-byte apps built. The host shim tested the exact compiled receiver, stock probe silence and unarmed updates, digest offsets and lengths, stale replies, configured/running slots, and failure or successful selection before the terminal report. Qualification manifest SHA-256 `fdcb67e20f59c092169618d6e2deb87622ef8b91d2a4defd464bb69c5af2974d`. |
| EMOS | `717a777de91667cc89675be6edd6e1449fc9e613` on production Eirene r06 source. The final linked image uses 130,733 bytes, 811 more than production's 129,922, leaving 339 bytes in flash. Static SRAM is unchanged at 4,292 bytes. The RAM transmitter is 114 bytes, within the FLASH utility's 128-byte buffer. The native startup, route, UART, callback and build checks passed. |
| FLASH utility | Firmware source `38652b985261eabd939a7147b6d43f9584650368`. The linked 26,489-byte utility uses the same writer. Its host shim checked all 42 snapshot words, stale arm tags, receiver failure, stock probe silence and MOS status encoding. |
| P4 | `76cf606a827a754f52074c3e2cb4a887b6e223d5`, the production P4-PC composition plus the opted-in proof mailbox. The native build linked the endpoint; its partition table matches production. The initiating shell exited during post-processing. The child finished packaging. Extender independently matched all 56 files to the final manifest and verified that the linked image contains the endpoint. No parent return code was retained for that build. |
| Pi firmware runner | `31c5692e01c0a9cfee8f80da436c19053d1dc472`. All 92 standard Olimex host checks passed, including ordered ROM CRC capture and reset, stale/mismatched proofs, and the single compact legacy rollback. |
| Report runner | `f0d91f3a2abc77931eec8563a052a3b20207ef10` on the BENCH-025 lifecycle branch. All 30 report checks passed. The report-only sample built and the fixture requires a token-matched save even when the console emits no PASS line. The pilot uses UART and keeps the existing command and MOS witnesses. |

The two exact job files and their preflight, readiness and build evidence
are retained in the ignored `agents/bench-026/runtime-proof-r01/` record.
The firmware packet SHA-256 is
`353a7aec4b6d16c26c863dfda52954297441ccbdd1cd00cfea562579a305e2ba`.
The report-only packet SHA-256 is
`b5adc10809a40d5c39e56b05a01b3f53f9988f3b9eaca5cfd282fc274230024b`.
The recorded entry is verified production v0.1.4-alpha on app1, so the
firmware packet pins app0 for the candidate and app1 for the return.
The [relay contract](RELAY.md#first-physical-packet-held-for-review) lists
the phases. The runners remain in separate isolated checkouts for review.

## Why EMOS changed

The current EMOS already delivers the VDPlet query replies to the utility's
keyboard vector. The candidate adds a small EMOS-owned gateway to relay
typed records live to P4. It also supplies the RAM transmitter before FLASH
MOS starts. The utility computes the CRC after programming the ROM, with
interrupts disabled. At that point it cannot call code from the removed ROM
to report the result. It emits the terminal record from RAM and waits for
the Pi to capture it before reset.

The EMOS ROM is required for this implementation of the live relay.
Runtime VDP verification could use the current EMOS by collecting a small
status record from SD after the utility returns. The report-only pilot
already uses current EMOS. Pre-reset structured FLASH MOS status needs a
ROM-independent sender with an EMOS-admitted route. A new resident EMOS
service is one implementation. The stock passive FLASH observation
already works without that service.
