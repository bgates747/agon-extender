# Agon Extender TODO

This is the single authoritative unfinished-work index. Task files own detailed
subtasks, gates and evidence. Completed history remains in task records and the
development log. Ordering below replaces historical competing priority headings;
classification does not grant new execution or waive human acceptance.

## Agent development turnaround — approved first tranche

- [ ] **[BENCH-017 — Mainboard VDP text observation for robot operators](docs/tasks/BENCH-017.md)** — Preferred design for review: VDPlet tracks visible text from boot on the bench. The Pi runner reads it on demand over mainboard USB serial; eZ80 applications can control tracking and request the same snapshot through EMOS. Owns BENCH-006’s deferred Legacy S04.



- [ ] **[BENCH-013 — Shorten agent deploy–run–collect cycles](docs/tasks/BENCH-013.md)** — Listener adoption complete. Whole-file PSRAM upload prototype passes ten matched Legacy file proofs:1.1MB host44.63→14.35s,67.86% less time; exact incoming restoration passes. Exact tested pair is installed/readback-verified for working-trial review; fresh65537B parallel proof passes. Author reviewed and released the bench to Wolf; subsequent priorities remain. Central scheduling governs queued requests.

## Application networking — authorized framework preparation

- [ ] **[COMMS-002 — Matched UART1 versus parallel performance](docs/tasks/COMMS-002.md)** — Independent corpus/timer/measurement engine and collector pass sanitizer/source/actual CLI checks and stopped eZ80 link. Actual EMOS/P4/timer binding and matched bench run remain. Faster MOS↔VDP communication is the primary objective; separate from accuracy testing, no measured gain yet.

- [ ] **[COMMS-001 — Mixed-carrier communications accuracy and endurance](docs/tasks/COMMS-001.md)** — Protocol/oracle/five-attempt engine, durable host journal and real Pi peer pass sanitizer/socket/CLI checks and stopped eZ80 link. Mixed-leg EMOS/P4/VDU/MOS SD adapters and overnight qualification remain; fixed hardware filter has no reviewed suppression counter. No sniffers or target invocation.

- [ ] **[PARALLEL-001 — Reliable eight-bit parallel for Wolf](docs/tasks/PARALLEL-001.md)** — Active persistent goal: Extender owns pipe diagnosis/fixtures/fixes, Wolf owns the assigned consumer test. Oryx unavailable; prepare offline and share Olimex through normal fresh reservations with UART/VDPlet.


- [ ] **[NET-008 — ESP8266 bring-up and standalone-client groundwork](docs/tasks/NET-008.md)** — Corrected P4 internal1152000/full-load minute passes; external modem384000/full-minute CRC passes, higher-rate byte-loss location unresolved. Product restored and170 released; short wire captures now locate a1152000upload500-byte gap downstream of correct P4 TX; reverse short transfer passes. Exact original overrun contribution remains unisolated; C8 qualification/standalone client follow.
- [ ] **[NET-009 — Pi5-powered ESP8266 UART comparison](docs/tasks/NET-009.md)** — ESP-AT 2.3.0.0 passes 60 s downloads at 1,152,000 baud and regresses on upload. Replace the stacked jumpers with the soldered breakout and repeat the two failed upload checks on the same firmware.

- [ ] **[BENCH-019 — One Olimex bench procedure](docs/tasks/BENCH-019.md)** — Cold qualification and cutover complete. The independent FIFO scenarios are deferred to real jobs.

- [x] **[BENCH-020 — Audit canonical Olimex bench instructions](docs/tasks/BENCH-020.md)** — Curated cold run passed all three feature checks, verified production restoration and ordinary check-in. Current instruction entry points now resolve to one guide.

- [ ] **[NET-007 — Quiet Console8 Wi-Fi startup](docs/tasks/NET-007.md)** — Separate Connect-or-Skip utility passes manual C8 connection/DHCP/two-ping path; private automatic-connect option and host fault checks retained. Public license/version closure and broader physical cases remain. Radiotux sources stay unchanged.

- [ ] **[NET-003 — Generic application network messaging framework](docs/tasks/NET-003.md)** — Plan published before code; bounded core and stopped outbound TCP adapter pass host sanitizer/loopback and actual P4 object compilation. Author accepts outbound TCP to Pi; payload/EMOS envelope/app library and worker integration remain. No firmware deployment or production selection.

- [ ] **[NET-004 — Parallel application network carrier](docs/tasks/NET-004.md)** — Final consumer parallel attempt failed; explicit matched UART1 renderer passes while Extender continues independent parallel diagnosis. Plain and ordinary-graphics controls pass without reproducing the fault; guarded RFC25 control remains separate. Prepare during consumer bench use, then normal fresh checkout and full restoration; no implicit carrier fallback.

## EMOS foundation — migration

- [ ] **[EMOS-001 — Rebase EMOS onto Eirene with asynchronous UART and OTIRX](docs/tasks/EMOS-001.md)** — Corrected r02 installed/full-ROM verified;2913B ROM free. [Reused tests](docs/tasks/EMOS-001/TEST-REUSE-RESULTS-R01.md) pass nine host methods and three physical UART cases. [Full paired attempt](docs/tasks/EMOS-001/QUALIFICATION-RESULT-R01.md) passes14/25, blocked by the existing P4 HDMI mode8→20 deadline fault; raw-SD uninvoked. Healthy Legacy services restored for consumer use; FSIM now uses normal FIFO after the Author rescinded its earlier priority. Complete HDMI repair, a new full run, manual review and acceptance/promotion later. Prepare the [temporary counted receiver](docs/tasks/EMOS-001/RX006-RECEIVER-R01.md) for UART's separately selected finite sweep.

## Current corrective work — HDMI aspect

- [ ] **[HDMI-004 — Interactive mode preview](docs/tasks/HDMI-004.md)** — Build and stage the approved labelled pattern with a numeric mode menu; Author visual review pending.

- [ ] **[HDMI-003 — Diagnose and correct low-resolution HDMI aspect](docs/tasks/HDMI-003.md)** — Stock 640×240 row repetition restored in a host-tested matched renderer pair. Bounded hardware checks and Author visual confirmation govern handback; keep the full campaign stopped.

## Nurples rendering qualification

- [ ] **[RESEARCH-007 — Nurples rendering performance](docs/tasks/RESEARCH-007/NURPLES-PERFORMANCE-R01.md)** — [Full five-mode results](docs/tasks/RESEARCH-007/MULTIMODE-RESULTS-2026-10-13.md): 240/240 runs validate; mode20 indexed software/hardware Nurples queued cost falls52.91%/40.46% against optimized RGB888. Regressions and unmeasured mode136 queue scope are explicit. Final notification and deferred-collection cue correction remain; no production promotion. [Owning master task](docs/tasks/RESEARCH-007/MULTIMODE-QUALIFICATION-R01.md).

## Web console reset

- [ ] **[REMOTE-008 — P4 reset from web console](docs/tasks/REMOTE-008.md)** — Separate P4 reset button and exact-device bench bridge; implementation and Author review pending.

## Browser paste — accepted development, release closeout pending

- [ ] **[REMOTE-004 — Browser clipboard paste](docs/tasks/REMOTE-004.md)** — Browser paste and restored Reset Agon accepted after Author testing. Source, local tests and bounded P4 deployment evidence retained; broader validation and production promotion remain within the HDMI release boundary. Broader clipboard investigation remains deferred.

## Near-term bench reliability investigation

- [ ] **[BENCH-027 — Return to production VDPlet by selecting its OTA slot](docs/tasks/BENCH-027.md)** — Investigate keeping production on app0 and test candidates on app1. Measure the time saved by selecting the preserved production image at handback. Draft for review.

- [ ] **[BENCH-025 — Own fixture reports from invocation through SD cleanup](docs/tasks/BENCH-025.md)** — Two-run Nurples pilot passed and the standard runner is promoted. Item 006 remains open for the historical SD backlog inventory. Items 017 and 018 are approved for rollout at the next handoff.

- [ ] **[BENCH-022 — Audit recent Olimex runner reliability](docs/tasks/BENCH-022.md)** — Three shared runner corrections passed offline qualification. Pending real-job qualification. USB sync investigation deferred.

- [ ] **[REMOTE-009 — P4-staged fast mainboard transfers](docs/tasks/REMOTE-009.md)** — Bounded staged transfer and sequential-reader passes:1.1MB upload43.24s; new download43.57s versus250.92s matched control (5.759×), exact bytes and clean CLI/released custody. Faster listener accepted/installed with verified rollback, immutable archives and current tool selection. Paired production/version closeout and broader qualification remain; per-record UART replies remain explicit.
- [x] **[REMOTE-010 — On-screen SD transfer progress](docs/tasks/REMOTE-010.md)** — Accepted and commissioned on Olimex.
- [x] **[REMOTE-011 — Incremental SD staging for Olimex fixtures](docs/tasks/REMOTE-011.md)** — Qualified the incremental runner and corrected fixture on Olimex.
- [x] **[REMOTE-012 — Benchmark 512-byte UART1 upload exchanges](docs/tasks/REMOTE-012.md)** — Streaming accepted and released as v0.4.0. Resident ROM investigation complete.
- [ ] **[REMOTE-013 — Seed Olimex incremental staging from the existing SD card](docs/tasks/REMOTE-013.md)** — Maintenance window closed; all owner dispositions recorded. Confirm Wolf’s next changed-build transfer.

- [ ] **[BENCH-010 — Paired-reset admission and USB capture reliability](docs/tasks/BENCH-010.md)** — Host serial-open reset repaired. [FSIM recovery R03](docs/tasks/BENCH-010/FSIM-RECOVERY-R03.md) restores verified Legacy CLI/read/EXIT and returns clean custody; overlapping Author recovery prevents sole-agent causality. Broader admission/reset investigation and prior bounded R02 limits remain.

## Physical keyboard support — active

- [ ] **[INPUT-006 — Full F310 state through Console8 gameport UART1](docs/tasks/INPUT-006.md)** — Research only: reuse Extender wiring/F310 decoding; standalone one-way application driver through public MOS APIs, no MOS/VDP hacks. Investigate simple state/press counters, gameport filters/pin ownership, multiple controllers and removable EMOS footprint. Conversation retained; no code/build/wiring/hardware work selected.

- [ ] **[INPUT-005 — Application-owned controller routines and minimal EMOS transport](docs/tasks/INPUT-005.md)** — Offline extraction complete: 991 ROM bytes and 29 RAM bytes recovered; controller EMOS 126,826 /4,246 free. One public application include and mode20 viewer build; host/linked checks pass. Matched deployment/version selection, physical review and acceptance remain; hardware unchanged.

- [ ] **[DIAG-003 — Extract remaining EMOS diagnostics](docs/tasks/DIAG-003.md)** — Offline implementation complete: 2,947 ROM bytes recovered; text utility and ordinary/controller builds pass host/linked checks. Physical review/deployment identity and acceptance remain; installed hardware unchanged.


## Active board-build preparation

- [ ] **[SPRITE-001 — Nurples hardware-sprite trial](docs/tasks/SPRITE-001.md)** — Author reports beautiful output from the full684 memory remedy; the thin tear disappears when paused, and mainboard hardware sprites show no tear. Rollback reproduces ordinary Nurples's upper-playfield visibility defect. HDMI-002 now selects a480-line carrier on mode0 exit; Author confirms full upper text. ExCom SD admission, tearing and broader qualification remain open.

- [ ] **[HDMI-002 — HDMI video timings](docs/tasks/HDMI-002.md)** — Author confirms r19 transitions. Wide-clear fault still gates cursor/scaler/full qualification. R24 locates1452µs after DMAstart within1839µs refill; long channel admission/source-cache are not observed. Recovery and stablemode96 baseline are retained. R25 public32B PPA burst trial fails first96 selection at1745µs, including1673µs DMA-to-callback; failure and full recovery are retained. The R26 observer remains planned. Smith selected exact 320×240 pixel doubling. The P4 native-row candidate and matched load-test packet await review before reservation. Preserve guards, exact evidence and actual visual/production gates.

- [ ] **[BOARD-001 — Board-selectable P4 builds and compile-time pin profiles](docs/tasks/BOARD-001.md)** — Board profiles, shared pin consumers, ARM builds and validation pass for DevKit/PC. Web keyboard/video works; Author reports Nurples at 16–17 fps. The tested full-speed USB experiment bypasses the previous transaction-translation rejection, but serial now confirms failure of the keyboard's initial device-descriptor transfer. Try an alternative keyboard as the next hardware control. SD checks, electrical review and canonical qualification/acceptance remain.

## Manual Console8 Wi-Fi fixture

- [ ] **[NET-006 — Console8 Wi-Fi setup utility](docs/tasks/NET-006.md)** — Corrected manual C8 setup/BBS test accepted; exact component package retained. Public redistribution/license closure, utility version and release tag remain under N06-11.

- [ ] **[NET-005 — Interactive Wi-Fi BBS fixture](docs/tasks/NET-005.md)** — Pi BBS implemented and running; eight host TCP checks pass and the exact unchanged Radiotux terminal package is verified. Smith's manual Console8/ESP8266 AT, Wi-Fi and terminal review remains; no remote Console8 access or async/OTIRX changes.

## Networking prior-art review — awaiting review

- [ ] **[NET-002 — Agon networking prior art and Extender reuse](docs/tasks/NET-002.md)** — Review PerryZi/Zimodem, get/zget and related Agon tools against our networking capabilities; recommend reusable code/interfaces and bounded adaptations. Source review N02-01–05 complete; recommendations await Author review. Preserve the existing SD service; proposed AT compatibility is a separate decision.

## Transparent text — scope review

- [ ] **[TEXT-001 — Transparent text backgrounds](docs/tasks/TEXT-001.md)** — Prototype implemented; native pixel checks and P4 compile pass. Lenovo bespoke rainbow demo awaits Author visual acceptance; no hardware deployment.

## Do now — PLAN-001

- [ ] **[AUDIT-011 — Hardware fitness of upstream code reuse](docs/tasks/AUDIT-011.md)** — Proposed codebase audit: distinguish stock-visible behavior from hardware-specific implementations that fit mainboard but impose avoidable P4 costs. Start with VGA pixel ordering and indexed/PPA implications. Task prepared only; execution and renderer integration paused for Author discussion.

- [ ] **[AUDIT-010 — Implementation integrity and resource-lifecycle audit](docs/tasks/AUDIT-010.md)** — RP01–RP04 are accepted. The canonical paired installed-system suite passed both cases and all 17 required checks; manual Nurples ExCom mode switching/gameplay passed at 25–29 fps. RP05 is next. Nurples causality remains deferred until the complete audit/repair sequence ends, and LCD returns afterward as a separately reviewed delta.

- [ ] **[AUDIT-009 — Documentation accuracy and consolidation](docs/tasks/AUDIT-009.md)** — Current-handbook closeout complete through N25; broader historical inventory remains incomplete. [Closeout](docs/tasks/AUDIT-009/CLOSEOUT.md) identifies usable guides and remaining owners. No automatic archive-review or bench tranche; revisit unresolved records when current work depends on them.

- [ ] **[REMOTE-005](docs/tasks/REMOTE-005.md)** — R05-11: checksum-free P4r13/sdserve-v0.3.0 installed and independently verified; bounded new-service upload/download works, broader qualification/acceptance pending. Legacy bootstrap is closed. Earlier fast evidence remains frozen. Broader file-manager research, transaction migration, interactive sessions and R05-10 procedure refresh remain; production selection is unchanged.

- [ ] **[AUDIT-008 — EMOS ROM headroom and SD-loaded EMOSlets](docs/tasks/AUDIT-008.md)** — Delivered tranche closed out; further extraction and broader qualification parked. Revisit for measured ROM pressure or a concrete utility benefit, not routine splitting for its own sake.

- [ ] **[PLAN-001 — Timing closeout and next-work selection](docs/tasks/PLAN-001.md)**. T01 committed; T02 reconciliation prepared for review in [the disposition table](docs/tasks/PLAN-001/QUEUE-REVIEW.md). T03 source audit and mode-startup investigation delivered; inherited palette defect recorded, with upstream/Extender patches deferred for credits. Aginvadors optimization and further browser-performance experiments are deferred.

## Next-work candidates and remaining implementation

- [ ] **[PORT-008 — Eight-bit bidirectional ExExt transport](docs/tasks/PORT-008.md)** — Two-way SD transfers are qualified and released as [Olimex v0.3.0](production/README.md). Keep the [intermittent upload stall](docs/tasks/PORT-008/PARLIO-UPLOAD-STALL.md) open and capture the next failure before recovery. The [forward rate comparison](docs/tasks/PORT-008/TRANSFER-RATE-COMPARISON-RESULTS.md) measured 340.35 kB/s at 8192 bytes. The [VALID filter cost benchmark](docs/tasks/PORT-008/FILTER-COST-R01.md), broader async admission and P08-D02/warm-reset remain open.

- [ ] **[HW-004 — AgonLight2 to P4-PC hardware SPI harness experiment](docs/tasks/HW-004.md)** — Prepare separate PARLIO and SPI drawing directories, then stop for the wiring discussion.

- [ ] **[REMOTE-007 — Restore staged WebDAV file transfers](docs/tasks/REMOTE-007.md)** — Metadata requests succeed but file GET returns HTTP 500 on the current bench; checked foreground EMOS listener transfers work. Bounded reproduction, fault isolation, repair and Legacy/ExCom/file-manager validation planned; execution not started.

- [ ] **[HDMI-001 — Fixed 720p HDMI presentation for existing Agon modes](docs/tasks/HDMI-001.md)** — r03 startup, EMOS prompt modes0/3/8/20 and Author gameplay checks pass for Nurples and 320×240 Aginvadors/Rally. Excess sprite flicker remains open; passive timing records about19.2 complete updates/s versus60 DMA frames/s without an identified controlled game scene. Full mode coverage, fidelity/performance and promotion remain pending.
- [ ] **[BENCH-009 — Deterministic rendering load suite](docs/tasks/BENCH-009.md)** — Long r04 campaign paused. Supplemental five-mode static controls complete. Permanent resident selection and card collection pass; the separate bounded RGB888 report is complete. No full-campaign resumption selected.

- [ ] **[PPA-001 — Identify PPA rendering acceleration opportunities](docs/tasks/PPA-001.md)** — Deferred, not started; Author requests task recording only. Assess current clears, rectangular fills, bitmap/sprite compositing and transforms against IDF5.5.5 PPA capabilities, then rank source-linked opportunities and proposed comparisons. No implementation or bench work selected.

- [ ] **[RGB-001 — Direct RGB888 rendering experiment](docs/tasks/RGB-001.md)** — Original r01 measurements and gameplay failure retained. SCAN-001 copy-scroll remedy r02 passes Author Nurples review; Rally steering remains an unchanged separate issue. Broader firmware qualification/promotion remains pending. Aginvadors held-fire slowdown is an application bug. Caches, PPA and the long campaign stay deferred.

- [ ] **[SCAN-001 — Segmented HDMI scanout and transparent partial scrolling](docs/tasks/SCAN-001.md)** — S01–S05 complete. S06-R01 copy-scroll remedy built/flashed; 13 bounded cases pass, short Nurples returns to 60 updates/s and scrolling with 32 software sprites reaches 54–55 versus 26 before. Normal startup/configurations restored; Author passes Nurples, with Rally input still an unchanged separate issue. Production qualification/promotion and remaining S06 controls/mechanism gates stay open. Segmented DMA and dependent integration are explicitly deferred by the Author after this pass.

- [ ] **[QUAL-006 — Modern automated hardware-test control plane](docs/tasks/QUAL-006.md)** — Architecture and boot-scoped production diagnostic enablement accepted for qualification, bug reproduction and feature proofs; concrete transport/protocol contract remains before implementation. Generalize EMOS's existing finite safe-point admission so ordinary qualification can stage, launch, observe and finish correlated jobs without rewriting `/autoexec.txt`, rebooting per case, scraping stale prompt pixels, or guessing listener readiness. Retain boot-script launch only where startup, first admission, reset or recovery is the behavior under test. QUAL-005 remains authoritative until an accepted migration.

- [ ] **[DIAG-002 — Report Extender connection and P4 identity at EMOS startup](docs/tasks/DIAG-002.md)** — After AUDIT-010 and the separately reviewed sparse-checkout/workspace reduction, make EMOS report bounded Extender connection state and the installed P4 firmware/build identity at startup. Preserve usable Legacy boot when the P4 is absent and do not merge or automate the independent reset actions.

- [ ] **[FWBUG-013 — ExCom prompt cursor stops flashing at column zero](docs/tasks/FWBUG-013.md)** — Renewed Author report on r19. Exact installed EMOSv27 polls only at an empty CLI line; P4 treats that control traffic as drawing and prevents cursor idle restoration. Bounded parser repair and continuous-poll regression are active, combined with restoring the existing mode8 scaler selection under HDMI-002. Physical visual review remains required.

- [ ] **[REMOTE-006 — Independent browser-requested Extender reset](docs/tasks/REMOTE-006.md)** — Add a Reset Extender button beside Reset Agon while preserving two independent actions. Select an external P4 reset executor capable of recovering more than a responsive self-restart; define Legacy/ExCom and in-flight-service outcomes before implementation. Queued behind the active AUDIT-010 review/repair gate unless explicitly reprioritized.

- [ ] **[RESEARCH-006 — Mainboard VDP via Pico 2/Cowbell](docs/tasks/RESEARCH-006.md)** — Initial assessment recorded; investigate header-only serial transport versus digital VGA taps, fidelity and bandwidth. Research only; no implementation or bench work selected.

- [ ] **[TRS-80-003 — Shared P4 services and native-eZ80/MAME bridge](docs/tasks/TRS-80-003.md)** — Feasibility study first: coordinate detached MAME reuse, then native Agon execution with P4 device models, EMOS bridge and eight-bit parallel transport. Cross-project orientation recorded; common Ethernet boundary extracted for detached build evaluation; hybrid feasibility and image leases remain open.

- [ ] **[LCD-001 — Olimex MIPI LCD exploration](docs/tasks/LCD-001.md)** — Preserve the working experimental panel evidence and implementation. After AUDIT-010 reviews and fixes the pre-LCD baseline, redeploy LCD support as a separately reviewed delta and rerun geometry, late-mode, browser/service, performance and gameplay regressions.

- [ ] **[PORT-003](docs/tasks/PORT-003.md)** — Display backend works; wider command consumption and faithful coverage remain incomplete. Primary implementation owner for T03; retain accepted key-query/audio slices and all explicit command deferrals.

- [ ] **[AUDIT-007](docs/tasks/AUDIT-007.md)** — Parked by the Author: first graphics-backend review and mode-startup investigation delivered; exhaustive remainder deferred. Resume only on explicit Author direction; preserve existing finding owners and feature deferrals.


- [ ] **[QUAL-003](docs/tasks/QUAL-003.md)** — Many bounded results complete; correctness gaps and review gates remain; browser experiments parked. Separate retained correctness/exception work from dormant performance branches; no automatic new run.

- [ ] **[PORT-006](docs/tasks/PORT-006.md)** — Network service works; resilience/update-service scope incomplete. Browser keyboard was reintroduced. Keep remaining network obligations; browser input belongs to REMOTE-001, not a retired-service claim.

- [ ] **[QUAL-001](docs/tasks/QUAL-001.md)** — Matrix scaffold exists; four-mode reconciliation and validator integrity gates remain. Retain infrastructure work; partial records do not certify complete compatibility.

- [ ] **[REMED-001](docs/tasks/REMED-001.md)** — Some architecture promotions complete; broader conformance/replacement work incomplete. Reconcile only applicable remaining obligations; old global freeze wording is not evidence that accepted ExCom ceased to work.

- [ ] **[REMED-002](docs/tasks/REMED-002.md)** — Findings have mixed fixes, deferrals and outstanding validation. Retain finding IDs and owning-task gates; no blanket closure from successful gameplay.

- [ ] **[SETUP-005](docs/tasks/SETUP-005.md)** — Immediate ExCom/input decisions accepted; broader mode-integration questions remain. Resolve decisions only when selected scope depends on them; do not reopen settled keyboard choices.

- [ ] **[HW-002](docs/tasks/HW-002.md)** — Simplified wiring accepted within scope; USB schematic/as-built and endpoint review incomplete. Keep documentation obligations; remove the obsolete tomorrow/date framing from the queue.


## Review and closeout queue — no automatic new experiments

- [ ] **[BENCH-002](docs/tasks/BENCH-002.md)** — 30-Hz test deployment exists; later feedback and production/test split supersede initial awaiting-review wording. Review final disposition; production Nurples is single-vblank and the slower build is test-only.

- [ ] **[BENCH-004](docs/tasks/BENCH-004.md)** — Mailbox implementation/local tests complete; task still lacks an explicit Mac handshake receipt. Locate or obtain a peer round-trip only if needed; empty mailbox checks do not establish that gate.

- [ ] **[RESEARCH-001](docs/tasks/RESEARCH-001.md)** — Five source reviews complete; synthesis available. Accept/archive research separately from any proposed optimization; no new search or implementation.

- [ ] **[RESEARCH-002](docs/tasks/RESEARCH-002.md)** — Published-throughput research complete. Accept/archive findings; published link/codec rates are not measured application throughput.

- [ ] **[RESEARCH-003](docs/tasks/RESEARCH-003.md)** — Twelve standalone runs complete; 60-fps delivery unmet. Historical candidate-left-installed note is obsolete as a current bench description. Review bounded result; consult latest restoration authority rather than assume the old candidate is installed.

- [ ] **[BENCH-001](docs/tasks/BENCH-001.md)** — Bounded telemetry/driving work complete and frozen; human review/remaining game continuation separate. Close accepted scope after review; retain AgonArcade RALLY-22 ownership of further driving.

- [ ] **[REMOTE-002](docs/tasks/REMOTE-002.md)** — Host input implemented, tested and used; current task summary links the implementation commit and operating guide. Review remaining physical/human gates; no duplicate implementation required.

- [ ] **[REMED-003](docs/tasks/REMED-003.md)** — Identical filesystem probe passes hardware/raw image and fails directory backend; report prepared. Author reviews report; submitting to upstream requires explicit authorization.

- [ ] **[NET-001](docs/tasks/NET-001.md)** — Viewer takeover implemented; six connections/five handovers passed. Retain pending human browser acceptance; later use does not automatically establish every gate.

- [ ] **[QUAL-004](docs/tasks/QUAL-004.md)** — 77 static scene pairs matched, including [static teletext](docs/tasks/QUAL-004/teletext/RESULTS.md). [Sprite/scroll follow-up](docs/tasks/QUAL-004/sprite-scroll/RESULTS.md): stock INITIAL visual/exit control passed; mainboard OVERLAP/EDGES/HIDDEN passed repeat capture, HIDDEN also full oracle. Extender checks passed; three checkpoints match mainboard exactly, INITIAL has visual control only. [Packed expansion BM02](docs/tasks/QUAL-004/packed-expansion/RESULTS.md) passed; BM03 parked. Capture-interference investigation QUAL-004-CI01 and four Copper controls deferred; no claim of complete dynamic-sprite parity.



## Parked, blocked and unscheduled work

- [ ] **[RESEARCH-010 — Direct P4 access to the Agon SD card](docs/tasks/RESEARCH-010.md)** — Investigate exclusive card handoff for bench staging and collection through a switched SD socket interposer. Parked while the current SPI harness experiment proceeds.


- [ ] **[BENCH-008](docs/tasks/BENCH-008.md)** — Correct output but worse frame rate with replacement deltas; initial experiment complete. B08-06 cost investigation deferred until Author resumes; pre-experiment P4 firmware restored after the regression.

- [ ] **[RESEARCH-008 — P4 output through Pico 2/Cowbell](docs/tasks/RESEARCH-008.md)** — Independent external-output investigation, primarily for P4-DevKit. Assess indexed delivery, palette expansion, HSTX and transport costs only when selected. No dependency for P4-PC indexed HDMI work; no implementation or bench action authorized.

- [ ] **[RESEARCH-005](docs/tasks/RESEARCH-005.md)** — Deferred VGA pillarboxing, P4 VGA output and aspect-preserving output research; FabGL investigation and existing P4 VGA driver lead retained. No implementation or bench work scheduled.


- [ ] **[BENCH-007](docs/tasks/BENCH-007.md)** — Package/results committed; F01 mainboard panic, F02 Rally fixture discrepancy and B07-R01 procedure refresh remain. Retain these unscheduled follow-ups here; measurement implementation is complete, not another half-built package. Refresh the retained runner/startup procedure before reuse under current fixture rules.

- [ ] **[AUDIO-001](docs/tasks/AUDIO-001.md)** — SD feasibility measured; integrated parallel/audio stages not executed. Keep behind current porting priority; AF02 needs its own bounded contract.

- [ ] **[P4PC-001 — Ad hoc P4-PC setup and experimentation](docs/tasks/P4PC-001.md)** — Standalone ESP-IDF HDMI/audio experiments. Working 720p at near-60 Hz scanout renders circles at 12 fps; native 640×480 r12 renders about 30 fps but fails physical picture review. Paired capacity averages 31.77 fps scanout on / 34.02 off; drawing remains the main limit. r13 render-only RGB332 measures 3.786 ms drawing / 200 fps versus RGB888 13.758 ms / 66.667 fps, excluding scanout. Author confirms r13 fresh static bars also fail; usable native HDMI and 60-fps animation remain open.

- [ ] **[TRS-80-001](docs/tasks/TRS-80-001.md)** — Ecosystem survey/reference acquisition complete; architecture unselected. Retain future design work; no new implementation implied.

- [ ] **[HW-003](docs/tasks/HW-003.md)** — Alternate board desk assessment complete; collaborator specimen unresolved. Await exact hardware/variant and separate adaptation scope.

- [ ] **[PORT-005](docs/tasks/PORT-005.md)** — Native USB input works; broader keyboard parity/settings refinements deferred. Preserve working input and fix blocking regressions only; browser-specific follow-up remains separate.

- [ ] **[REMOTE-003](docs/tasks/REMOTE-003.md)** — Pi-backed browser reset accepted. Direct P4 reset wiring remains deferred.

- [ ] **[REMOTE-001](docs/tasks/REMOTE-001.md)** — Browser input/UI deployed; game/fullscreen follow-ups explicitly deferred. Preserve committed input/UI work; do not expand optimization or infer physical takeover acceptance.

- [ ] **[SETUP-006](docs/tasks/SETUP-006.md)** — Old full-circuit wiring target remains on hold/incomplete. Retain predecessor evidence; reconcile applicability when hardware design resumes.

- [ ] **[HW-001](docs/tasks/HW-001.md)** — Old full r02 circuit incomplete and unqualified. Do not treat simplified harness success as full r02 qualification; re-scope before resuming.

- [ ] **[PORT-004](docs/tasks/PORT-004.md)** — Audio command framing slice passed; actual synthesis/output deferred. Retain Wolf3D and wider audio obligations; framing success does not implement sound.

- [ ] **[PORT-007](docs/tasks/PORT-007.md)** — P4-local SD HTTP file/directory management r57 passes bounded hardware checks; Author acceptance/promotion pending. Broader storage remains required v1 work. Keep distinct from the accepted mainboard SD service; EMOS read access remains required.

- [ ] **[QUAL-002](docs/tasks/QUAL-002.md)** — Full-circuit electrical absence/power/reset qualification on hold. Requires applicable hardware design and separate physical contract.

- [ ] **[UPSTREAM-001](docs/tasks/UPSTREAM-001.md)** — Lifecycle correction A/B research not started. No upstream fixes imported into strict-compatible first-pass port by default.

- [ ] **[MODE-001](docs/tasks/MODE-001.md)** — Broader state-preserving transitions not implemented; bounded ExCom switching already exists. Retain future transition contracts without describing current ExCom as absent.

- [ ] **[MODE-002](docs/tasks/MODE-002.md)** — Post-beta automatic retry-protection evaluation not started. Require evidence and explicit scope before adding retry machinery.

- [ ] **[DIAG-001](docs/tasks/DIAG-001.md)** — General recoverable diagnostics/crash-record product work not started. Retain release requirement and evidence/privacy decisions; task-local capture is not the full feature.

- [ ] **[LINK-001](docs/tasks/LINK-001.md)** — Direct onboard-VDP/EDP link is optional deferred research. Not a prerequisite for existing keyboard/ExCom path.

- [ ] **[PORT-016](docs/tasks/PORT-016.md)** — MicroPython long-term feature; v1 placement undecided. No timing or input dependency; remain deferred.

- [ ] **[BENCH-003](docs/tasks/BENCH-003.md)** — Author stopped after first Legacy acquisition timeout; no FPS conclusion. Do not restart; BENCH-007 does not retroactively pass this different experiment.

- [ ] **[BENCH-005](docs/tasks/BENCH-005.md)** — Initial latency and later packing/mode investigations retained; further output experiments now parked. Retain unresolved Legacy acknowledgement/readout limits; no new browser-performance work.


## Governing limits

EMOS owns ordinary VDU routing and Extender activation/transports. Preserve
accepted Legacy/ExCom, input and mainboard SD capabilities. Official references
stay read-only. No Golem, upstream publication, new hardware qualification or
experimental push follows from queue cleanup.

[ADR-0020](docs/decisions/ADR-0020-web-output-30fps.md) remains unchanged. Its
scope versus later higher-rate client/experiment records must be reconciled
before future output qualification; do not assume that a current firmware cap
has been verified. See PLAN-001-N04 in the disposition table. Old experiment
headings no longer compete with the approved current sequence.

- [ ] **[RELEASE-001 — Combined native P4-PC v0.2.1 promotion](docs/tasks/RELEASE-001.md)** — Mode3 repair r19/v27 passes16 targeted transitions and complete native25/25 paired qualification; entry modes/Legacy CLI, cursor commands, raw-sector restoration, notification and cleanup verify. Actual Author visual retry/acceptance and successor bundle/version binding remain before production selection/tag. Accepted r16 bundle and failed r01/r02 evidence retained; EMOS/mainboard/startup unchanged.

## Deferred game-renderer experiments

- [ ] **[DBUF-001 — Double-buffered tile scrollers](docs/tasks/DBUF-001.md)** — Retain per-buffer incremental scrolling and hardware-sprite discussion for a future game-engine suite; full redraw excluded, implementation deferred.

## Pattern-based rendering qualification

- [ ] **[SCROLL-001 — Pattern-based scrolling qualification](docs/tasks/SCROLL-001.md)** — Mode lifecycle r03 compiles and Pi coordinator passes offline simulation; live adapter, double-buffered entry cleanup and physical validation remain. Bench reserved by another project; earlier startup modification needs separately authorized repair.

## Analog controller input

- [ ] **[INPUT-003 — Direct F310 USB input on P4-PC](docs/tasks/INPUT-003.md)** — Native F310 USB D-pad correction installed/full-readback verified;42 controller checks cover all raw hat combinations. Author up-left failure was a latched USB decoder error; exact rejected bytes were unavailable. Author physical control/D-pad retry accepted; exact bytes retained. Production promotion awaits canonical qualification and an agreed release version. Unexplained subsequent P4 restart is retained as an open coexistence incident. Unplug/coexistence/load, offline startup and production qualification remain; EMOS/mainboard/startup preserved.

- [ ] **[INPUT-002 — Deterministic controller traffic and latency attribution](docs/tasks/INPUT-002.md)** — P4r14 priority correction installed/full-readback verified;120Hz ACK median261.703→1.794ms and100% delivery.60/240Hz,Pi120Hz and keyboard/fast-SD coexistence pass. EMOS/application/display latency, Author review and justified timestamp probes remain; all sources stopped,CLI handed back.

- [ ] **[INPUT-001 — PC game controllers over Extender network input](docs/tasks/INPUT-001.md)** — Author reports corrected viewer-r03 working; experimental P4r14/EMOSv27/sdserve-v0.3.0 installed with independent readbacks. EMOS has270 ROM bytes free. UDP backlog corrected under INPUT-002; downstream latency,broader input/reset/coexistence and production acceptance remain. Mainboard VDP/startup preserved.
