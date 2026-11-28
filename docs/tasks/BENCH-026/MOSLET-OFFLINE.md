# On-demand FLASH MOSlet offline qualification

The revised packet is ready for Smith's review. It uses the existing production
EMOS and a temporary P4 build. The MOSlet runs only when the runner loads and
invokes it. The first bench packet exercises VDP installation, runtime proof,
one smoke fixture and production restoration. A separate authorized MOS write
will be needed to exercise the written-ROM CRC on hardware.

## Exact packet

The Pi-local packet and receipts are in `agents/bench-026/runtime-proof-r02/`.
The manifest is `first-firmware-job.json`, SHA-256
`2e4830831761e8c1153e4793a6cc3be0630e821256c0d8013a825f584f2967c6`.
`packet-lock.json` identifies the operator checkout and local configuration.
The commissioned operator file check returned ready at
`6c0b46e910cd89f7830f95cabf66606a620412b1` and host-only preflight
printed `stage`, `install-p4`, `install-mainboard`, `run-smoke`,
`restore-mainboard`, `restore-p4` and `handback`.

| Part | Bound version and evidence |
| --- | --- |
| Production EMOS | Existing Eirene r06, ROM SHA-256 `9b90b5d94ec6888d85ef1fa1acf23a82b2e0eb1f179b75f549863fbd72343673`. The saved entry inventory and companion receipt agree. The packet has no EMOS firmware phases or startup changes. |
| FLASH MOSlet | Agon FLASH source `5fb746f5856dc51cc018aa1e6b8f9fa7cb4ff1a7`. The binary is 26,558 bytes, SHA-256 `fa03aa8d46f28783fe29ff704a826f35267d3b6a84c9cb1e2d223d59559b2c62`. The linker map places the written-ROM receipt formatter and UART0 writer in MOSlet RAM. |
| P4 | Build `port-008-upload-r07-b2026-11-28-21-30-41Z`, using the F6 relay source identified in the packet lock. The app is 1,769,248 bytes, SHA-256 `bb815876236ad9c9992d24f6d08500b733bce56146fc6123fbabad6dddde2119`. All 56 manifest entries matched, the linked app contains the endpoint and the partition table is byte-identical to production. Both P4 writes use the existing 1,769,472-byte extent. |
| Mainboard VDPlet | The previously built VDPL-064 candidate is 1,121,152 bytes, SHA-256 `4a4bc650e3a51b13f3d89df78dcb12292b0e236e0e05c93215e77b0ecc548480`. The saved entry receipt admitted production v0.1.4-alpha on app1. The packet expects candidate app0 and restores v0.1.4-alpha to app1 from its commissioned SD copy. |

The Pi runner passed 94 host tests. The FLASH C shim exercised the production
gateway calls, all 42 VDP snapshot words, VDP terminal handling, lease release
and the exact RAM-written serial receipt. The P4 C++ host check exercised valid
and malformed F6 proof records, including terminal padding. The passive capture
tests checked split, stale, truncated and duplicate lines, wrong extent,
failed or incorrect CRC, and saving the receipt and closing the reader before
the reset pulse. The compiled MOSlet uses the current production EMOS
gateway while it is callable. After a MOS write it reports the CRC directly
from RAM using the existing UART0 console output.

## Physical boundary

The later first run will stage the MOSlet, candidate app and smoke fixture
over UART. It will reuse the production VDP copy on the SD card. FLASH
installs the candidate and the Pi requests its running-slot and SHA-256 proof
through P4. The Pi will collect the short smoke report, then use the MOSlet's
structured VDP outcome during the first production return. That return uses
the approved compact USB checksum. P4 returns to the pinned production app
before normal handback.

The entry check was against saved host receipts. Extender stopped before
accessing the bench or SD card. No phase ran on Olimex, and the shared
operator checkout has not been advanced. The report-only pilot remains in
its separate packet.
