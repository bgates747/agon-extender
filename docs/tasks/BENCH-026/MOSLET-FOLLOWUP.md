# Verify a VDP update after reboot without the USB programmer

The first on-demand FLASH MOSlet run proved the new candidate on app0 by
runtime SHA-256 and passed the smoke fixture. The production rollback's
input CRC reached the Pi. Its completion record did not. The compact USB
fallback stopped at ESP32 ROM sync. A later manual reset restored video,
the EMOS prompt and remote keys. The durable fix needs a production return
image the Pi can verify while it is running, plus enough evidence to
locate a lost updater result.

## Evidence from the first run

- The candidate's pinned SHA-256 is
  `4a4bc650e3a51b13f3d89df78dcb12292b0e236e0e05c93215e77b0ecc548480`.
  Its exact binary and generated boot routine include
  `Custom BENCH-026 Candidate` after the VDPlet version line. The
  production v0.1.4-alpha binary has no such line. The screenshot after
  the manual reset therefore distinguishes the released boot banner
  from this candidate. The currently running slot and full image digest
  remain unverified.
- VDPlet independently verified the production application SHA-256
  `1698d5ce5ddb441279feb07198753ce99b242552c0d1245c71a00f67336422b2`
  and both print calls in the linked boot routine. The owner confirmed
  compliance with the current banner requirement. The complete production
  banner is `Agon Platform VDP Version 2.16.0 Bistromathics` followed by
  `VDPlet Version 0.1.4-alpha`. The controlled return app adds
  `Custom BENCH-026 Return` as its third line.
- The P4 still exposed the rollback's pre-write CRC record after the
  fresh runtime probe. It exposed no matching rollback completion or
  later runtime proof. The probe on screen returned the utility's generic
  `Invalid parameter` and MOS returned to its prompt. The current
  production image predates this runtime query.
- The retained host evidence is under
  `agents/bench-026/runtime-proof-r02/physical-r01/`. The original error
  is in `evidence/restore-mainboard/output.log`, the ROM sync failure is
  in `recovery-r01/worker/output.log`, and the watched command, P4
  replies and screenshot are in the watched validation evidence.

## Proposed changes and acceptance

1. **VDPlet owns the published mainboard identity.** Preserve the upstream
   Bistromathics first line. Bind the public VDPlet version and any distinct
   candidate or production build identifier to the exact binary hash in
   the release manifest. Verify all banner lines from the actual build
   and a witnessed boot. The current released v0.1.4-alpha passed the
   owner's offline banner review. Include a short revision identifier
   on the identity line for each rebuilt candidate or return so the
   labels distinguish revisions as well as roles.
2. **VDPlet owns the runtime proof on the ESP32.** Use the retained
   VDPL-064 query-capable return build as the qualification candidate for
   a successor production restore target. Check the running and
   configured slots and digest of the exact pinned extent after FLASH
   and reboot. Qualify the controlled candidate and return on opposite
   slots without USB ROM entry. Any production promotion uses a separately
   identified release and the ordinary acceptance process.
3. **Extender owns the FLASH MOSlet, P4 relay and Pi runner.** Distinguish
   the MOSlet's capability refusal, updater arm acknowledgement, ESP32
   completion, relay publication and post-boot proof. Save compact
   attempt-bound status and the first error. Exercise missing, stale and
   explicit failure replies offline. Use this evidence to locate the
   missing terminal record before changing which step reports success.
   The current FLASH unlock check reads ten screen cells into a nine-byte
   array. Correct that bounds error and test the unlock path before the
   next bench build. The original capture does not establish that this
   caused the lost completion.
4. **Extender owns post-boot recovery.** For a query-capable image,
   use exact live digest, configured/running slot agreement and a fresh
   MOS witness to reconcile an uncertain write without repeating FLASH.
   Preserve a missing terminal record as a qualification failure even
   when independent post-boot evidence verifies the installed image.
   Retain the compact USB checksum path for unmodified stock when required.
   The production EMOS ROM stays in place. Full application readback is
   outside this design.

This follow-up is a draft for review. The original stopped run remains
under Extender custody.
