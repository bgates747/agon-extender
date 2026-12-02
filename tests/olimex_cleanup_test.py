"""Offline runner regressions for repeated runs, production return and report publication."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench_process
import olimex_bench as runner
import olimex_vdp_ota as ota
from olimex_publication import OVERWRITE_REPORTS, ReportSet
from sdcard import RemoteError


class Card(dict):
    def stat_entry(self, path):
        if path not in self:
            raise RemoteError("Absent", status=6, detail=bytes([4]))
        return len(self[path]), 32

    def remove_file(self, path):
        del self[path]


class ReportLocation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name).resolve()
        subprocess.run(["git", "init", "-q", self.project], check=True)

    def location(self, job, kit=None):
        return runner.report_base(SimpleNamespace(job=self.project / job), kit or {})

    def test_project_layouts(self):
        cases = [
            ("/build/", "docs/tasks/one/job.json", "build/olimex/reports"),
            ("/.build/", "docs/tasks/two/job.json", ".build/olimex/reports"),
            ("/tools/owner/build/", "tools/owner/build/task/job.json", "tools/owner/build/olimex/reports"),
            ("/.emulator/", ".emulator/olimex-build/job.json", ".emulator/olimex-build/reports"),
        ]
        for rule, job, result in cases:
            with self.subTest(rule=rule):
                (self.project / ".gitignore").write_text(rule + "\n")
                self.assertEqual(self.location(job), self.project / result)
                self.assertFalse((self.project / result).exists())

    def test_nurples_layout_leaves_prior_publication_intact(self):
        (self.project / ".gitignore").write_text("/.build/\n")
        old = ReportSet(self.project / "build/olimex/reports", "board", {"cwd": "/test/p", "results": []})
        (old.root / "current").symlink_to("set-prior")
        receipt = old.root / "set-prior.json"
        receipt.write_bytes(b"pilot receipt\n")
        selected = self.location(".build/olimex/deployments/repeat/job.json")
        self.assertEqual(selected, self.project / ".build/olimex/reports")
        self.assertEqual(receipt.read_bytes(), b"pilot receipt\n")
        self.assertEqual((old.root / "current").readlink(), Path("set-prior"))

    def test_receipt_location_and_unconfigured_project(self):
        receipt = self.project / "custom/cache/card.json"
        self.assertEqual(self.location("job.json", {"incremental_stage": {"receipt": str(receipt)}}),
                         receipt.parent / "reports")
        base = self.location("job.json")
        self.assertEqual(base, self.project / "build/olimex/reports")
        probe = base / "archive.bin"
        probe.write_bytes(b"report")
        subprocess.run(["git", "-C", self.project, "check-ignore", "-q", "--", probe], check=True)
        self.assertEqual(self.location("job.json"), base)


class Publication(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.paths = ["/test/fixture/frame.bin", "/test/fixture/timing.txt"]
        self.job = {"cwd": "/test/fixture", "results": self.paths}
        self.card = Card()
        self.store = ReportSet(self.root, "board", self.job)

    def prepare(self, name, discard=None, *, fence="lease"):
        origin = self.root / name
        origin.mkdir()
        return self.store.prepare(origin, name, fence, self.card, discard)

    def produce(self, attempt, *, payload=b"new"):
        origin = Path(attempt["origin"])
        bench_process.record(origin / "workload.json", {"token": attempt["token"], "outcome": "passed"})
        files = {p: origin / Path(p).name for p in self.paths}
        for p, local in files.items():
            self.card[p] = payload
            local.write_bytes(payload)
        return files

    def test_overwrite_set_failure_restart_and_idempotence(self):
        initial = self.prepare("first")
        first = self.produce(initial)
        current = self.store.publish(initial, first)
        self.store.clean_collected(self.card, initial)
        self.assertEqual(self.card, {})
        # A new process sees the published set while the next invocation is incomplete.
        self.store = ReportSet(self.root, "board", dict(self.job, report_retention="overwrite"))
        next_run = self.prepare("next")
        with self.assertRaisesRegex(ValueError, "Incomplete report set"):
            self.store.publish(next_run, {})
        files = self.produce(next_run, payload=b"second")
        with self.assertRaisesRegex(ValueError, "Incomplete report set"):
            self.store.publish(next_run, {self.paths[0]: files[self.paths[0]]})
        self.assertEqual((current / "frame.bin").read_bytes(), b"new")
        # Interrupt the pointer switch. The next publication reuses the prepared generation.
        import os
        replace = os.replace
        def interrupt(src, dst):
            if Path(dst) == current:
                raise InterruptedError
            replace(src, dst)
        with patch("olimex_publication.os.replace", interrupt), self.assertRaises(InterruptedError):
            self.store.publish(next_run, files)
        self.assertEqual((current / "timing.txt").read_bytes(), b"new")
        self.assertEqual(self.store.publish(next_run, files), current)
        self.assertEqual(self.store.publish(next_run, files), current)
        self.assertEqual((current / "timing.txt").read_bytes(), b"second")
        self.assertFalse((current.parent / ("set-" + initial["token"])).exists())

    def test_only_copy_and_unknown_paths(self):
        first = self.prepare("first")
        self.produce(first)
        with self.assertRaisesRegex(RuntimeError, first["token"]):
            self.prepare("blocked")
        self.card["/test/fixture/keep.bin"] = b"keep"
        second = self.prepare("discarded", discard=first["token"])
        self.assertEqual(set(self.card), {"/test/fixture/keep.bin"})
        receipt = bench_process.read(Path(second["origin"]) / "replace-reports.json")
        self.assertEqual(receipt["discard"], first["token"])
        self.card[self.paths[1]] = b"unexpected"
        with self.assertRaisesRegex(RuntimeError, "Unidentified"):
            self.prepare("stranger")
        self.assertIn(self.paths[1], self.card)

    def test_explicit_overwrite_accepts_outputs_left_by_crash_and_reboot(self):
        first = self.prepare("first")
        self.card[self.paths[0]] = b"partial"
        with self.assertRaisesRegex(RuntimeError, "Unidentified"):
            self.prepare("blocked", fence="rebooted")
        retry = self.prepare("retry", discard=OVERWRITE_REPORTS, fence="rebooted")
        self.assertEqual(self.card, {})
        self.assertNotEqual(retry["token"], first["token"])
        receipt = bench_process.read(Path(retry["origin"]) / "replace-reports.json")
        self.assertEqual(receipt, {"original": first["token"], "paths": self.paths[:1],
                                   "discard": OVERWRITE_REPORTS})

        self.card[self.paths[0]] = b"another partial"
        self.prepare("retry-by-token", discard=retry["token"], fence="rebooted-again")
        self.assertEqual(self.card, {})

    def test_explicit_overwrite_is_limited_to_declared_files(self):
        other = "/test/fixture/keep.bin"
        self.card.update({self.paths[0]: b"old", self.paths[1]: b"directory", other: b"keep"})
        normal_stat = self.card.stat_entry
        self.card.stat_entry = lambda path: (0, 16) if path == self.paths[1] else normal_stat(path)
        with self.assertRaisesRegex(RuntimeError, "path is a directory"):
            self.prepare("directory", discard=OVERWRITE_REPORTS)
        self.assertEqual(set(self.card), {*self.paths, other})
        self.card.stat_entry = normal_stat

        next_run = self.prepare("replace-without-prior-state", discard=OVERWRITE_REPORTS)
        self.assertEqual(self.card, {other: b"keep"})
        receipt = bench_process.read(Path(next_run["origin"]) / "replace-reports.json")
        self.assertIsNone(receipt["original"])
        self.assertEqual(receipt["paths"], self.paths)

    def test_collection_only_publishes_once_without_running_guest(self):
        arm = dict(self.job, id="direct")
        first = self.prepare("run-direct")
        source = self.produce(first)
        origin = Path(first["origin"])
        phase = self.root / "collect-run-direct-01"
        phase.mkdir()
        target = runner.Bench.__new__(runner.Bench)
        target.config = {"operation_lock": self.root / "bench.lock"}
        target.out, target.job_sha256 = phase, first["manifest"]
        target.publication = MagicMock(return_value=self.store)
        target.report_fence = MagicMock(return_value=first["fence"])
        target.invoke = MagicMock(side_effect=AssertionError("guest replay"))
        def download(job, output, named, *, original):
            self.assertEqual(original, origin)
            for report, path in source.items():
                (output / Path(report).name).write_bytes(path.read_bytes())
        target.collect_results = MagicMock(side_effect=download)
        target.perform(phase.name, collect=(origin, arm))
        target.out = self.root / "collect-run-direct-02"
        target.out.mkdir()
        target.perform(target.out.name, collect=(origin, arm))
        self.assertEqual(bench_process.read(target.out / "collection-reused.json")["token"], first["token"])
        target.collect_results.assert_called_once()
        target.invoke.assert_not_called()

    def test_numbered_concurrent_reservations(self):
        self.store = ReportSet(self.root, "board", dict(self.job, report_retention="numbered"))
        with ThreadPoolExecutor(max_workers=4) as pool:
            attempts = list(pool.map(self.prepare, ["a", "b", "c", "d"]))
        self.assertEqual(sorted(a["number"] for a in attempts), [1, 2, 3, 4])
        latest = max(attempts, key=lambda a: a["number"])
        files = self.produce(latest)
        self.assertEqual(self.store.publish(latest, files).parent.name, "0004")


class Firmware(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.spec = {"method": "agon-flash", "candidate_slot": 0, "restore_slot": 1}
        for name in ("candidate_app", "restore_app", "partition_table"):
            path = self.root / name
            data = name.encode()
            path.write_bytes(data)
            self.spec[name] = {"path": str(path), "bytes": len(data), "sha256": sha256(data).hexdigest()}
        self.b = runner.Bench.__new__(runner.Bench)
        self.b.config = {"inventory": self.root / "inventory", "operation_lock": self.root / "lock",
                         "report_lease_state": self.root / "lease", "mainboard_mac": "board",
                         "p4": {"serial": "extender"}}
        self.b.config["report_lease_state"].write_text('{"active":"arcade"}')
        self.b.operator = "arcade"
        self.b.kit = {"firmware": {"mainboard": self.spec}}
        self.b.out = self.root / "return-production"
        self.b.out.mkdir()
        self.b.validate_ports = self.b.idle = self.b.handback = MagicMock()
        self.b.offboard = None
        self.inventory = {"components": {}, "native_vdp": {},
                          "board_identity": {"mainboard_mac": "board", "p4_serial": "extender"}}
        for role, key in ota.COMPANIONS.items():
            proof = self.root / role
            entry = {"sha256": role, "verification_receipt": str(proof), "boot_cli_ready": True}
            bench_process.record(proof, entry)
            self.inventory[role] = entry
            self.inventory["components"][key] = role

    def journal(self, path, code):
        argv = ["operator", path.name]
        bench_process.record(path / "supervisor-started.json", {"argv": argv})
        identity = bench_process.identity(1)
        bench_process.record(path / "child-started.json", dict(identity, argv=argv, pid=2**30, pgid=2**30))
        bench_process.record(path / "child-terminal.json", {"pid": 2**30, "returncode": code,
                             "direct_child_joined": True, "group_terminal": True, "live_group_members": []})

    def replace(self, target, spec, selection, image, table, begin):
        begin()
        return {"slot": 1 if selection == "restore" else 0,
                "address": hex(ota.SLOTS[1 if selection == "restore" else 0]),
                "sha256": sha256(image).hexdigest(), "bytes": len(image)}, 2

    def test_rally_pending_without_successful_stage_return_from_card(self):
        old = self.root / "r02" / "install-mainboard"
        old.mkdir(parents=True)
        self.journal(old, 1)
        stage = self.root / "r03" / "stage"
        stage.mkdir(parents=True)
        self.journal(stage, 1)
        pending = {"component": "native_vdp", "operation": str(old), "selection": "candidate"}
        self.inventory["pending_operation"] = pending
        self.b.update_inventory(self.inventory)
        with (patch.object(ota, "production_path", return_value="/extender/recovery/vdp/standard.bin"),
              patch.object(ota, "require_cache_receipt") as cache, patch.object(ota, "stage_proof") as stage_check,
              patch.object(ota, "installed", side_effect=AssertionError("outgoing proof")),
              patch.object(ota, "replace", side_effect=self.replace) as writer):
            self.b.perform("return-production")
            writer.assert_called_once()
            stage_check.assert_not_called()
            cache.assert_called_once()
        new = bench_process.read(self.b.config["inventory"])
        self.assertIsNone(new["pending_operation"])
        self.assertEqual(new["native_vdp"]["status"], "verified-standard")
        self.assertEqual(bench_process.read(self.b.out / "inventory-before.json")["pending_operation"], pending)
        self.assertEqual(bench_process.read(old / "child-terminal.json")["returncode"], 1)
        self.assertEqual(bench_process.read(stage / "child-terminal.json")["returncode"], 1)
        self.b.handback.assert_called()

    def test_failed_new_digest_blocks_handback(self):
        self.b.update_inventory(self.inventory)
        def mismatch(target, spec, selection, image, table, begin):
            begin()
            raise RuntimeError("wrong digest")
        self.b.handback = MagicMock()
        with (patch.object(ota, "production_path"), patch.object(ota, "require_cache_receipt"),
              patch.object(ota, "replace", side_effect=mismatch), self.assertRaisesRegex(RuntimeError, "wrong digest")):
            self.b.perform("return-production")
        self.b.handback.assert_not_called()
        self.assertEqual(bench_process.read(self.b.config["inventory"])["pending_operation"]["selection"], "restore")

    def test_standard_mainboard_reuses_prior_handback_for_install_and_restore(self):
        spec = dict(self.spec, candidate_app=self.spec["restore_app"], candidate_slot=None)
        self.b.kit["firmware"]["mainboard"] = spec
        pin = spec["restore_app"]
        path = self.root / "previous-reservation.json"
        record = {"component": "native_vdp", "sha256": pin["sha256"], "bytes": pin["bytes"],
                  "verified_extent_bytes": pin["bytes"], "verified_extent_sha256": pin["sha256"],
                  "boot_cli_ready": True, "status": "verified-standard", "slot": 1,
                  "address": hex(ota.SLOTS[1]), "verification_receipt": str(path),
                  "partition_table_sha256": sha256(b"partition_table".ljust(4096, b"\xff")).hexdigest()}
        self.inventory.update(native_vdp=record, ready_claim=True)
        self.inventory["components"]["native_vdp_sha256"] = pin["sha256"]
        bench_process.record(path, record)
        self.b.update_inventory(self.inventory)
        (self.root / "docs").mkdir()
        bench_process.record(self.root / "docs/olimex-firmware-standard.json", {"vdp": pin})
        (self.root / "stage").mkdir()
        with (patch.object(runner, "ROOT", self.root),
              patch.object(ota, "replace") as writer, patch.object(ota, "compact_verify") as usb):
            self.assertEqual(self.b.reusable_install(self.inventory, spec), str(path))
            self.assertIsNone(self.b.reusable_install(self.inventory, dict(spec, candidate_slot=0)))
            self.assertIsNone(self.b.reusable_install(dict(self.inventory, pending_operation={"component": "native_vdp"}), spec))
            self.assertIsNone(self.b.reusable_install(dict(self.inventory, ready_claim=False), spec))
            self.assertIsNone(self.b.reusable_install(self.inventory, self.spec))
            self.b.out = self.root / "stage"
            self.b.install_dir = "/extender/install/test"
            self.b.kit.update(schema=3, transfer="uart", fixtures=[])
            with (patch.object(ota, "cached_app", return_value=None),
                  patch.object(self.b, "stage_uart") as stage_uart):
                self.b.stage()
                self.assertEqual(stage_uart.call_args.args[0], {
                    ota.staging_path(self.b, "restore"): b"restore_app"})
            self.assertEqual(bench_process.read(self.b.out / "flash-entry.json")["reuse"], str(path))
            self.b.out = self.root / "install-mainboard"
            self.b.out.mkdir()
            self.b.firmware("mainboard", "candidate")
            self.assertEqual(bench_process.read(self.b.out / "reused-install.json")["verification_receipt"], str(path))
            self.b.out = self.root / "restore-mainboard"
            self.b.out.mkdir()
            self.b.firmware("mainboard", "restore")
            restore = self.b.out
            self.b.out = self.root / "handback"
            self.b.out.mkdir()
            self.b.verify_mos = self.b.keyboard = MagicMock(return_value={})
            runner.Bench.handback(self.b, {"mainboard": restore})
            self.assertEqual(bench_process.read(self.b.out / "handback.json")["production_mainboard_slot"], 1)
            writer.assert_not_called()
            usb.assert_not_called()

    def test_production_p4_and_emos_reuse_prior_handback(self):
        (self.root / "docs").mkdir()
        with patch.object(runner, "ROOT", self.root):
            for component in ("emos", "p4"):
                with self.subTest(component=component):
                    role, field = runner.INVENTORY[component]
                    pin = self.spec["restore_app"]
                    proof = self.root / f"{component}-old-proof.json"
                    record = {"component": role, "sha256": pin["sha256"], "bytes": pin["bytes"],
                              "verified_extent_sha256": pin["sha256"], "verified_extent_bytes": pin["bytes"],
                              "boot_cli_ready": True, "status": "verified-standard", "verification_receipt": str(proof)}
                    bench_process.record(proof, record)
                    self.inventory.update({role: record, "ready_claim": True})
                    self.inventory["components"][field] = pin["sha256"]
                    self.b.update_inventory(self.inventory)
                    spec = {f"{selection}_write": pin for selection in ("candidate", "restore")}
                    spec["partition_table"] = self.spec["partition_table"]
                    release = pin if component == "emos" else {
                        "application_pin": pin, "write_pin": pin, "partition_table_pin": spec["partition_table"]}
                    (self.root / "docs/olimex-firmware-standard.json").write_text(json.dumps({component: release}))
                    self.b.kit["firmware"] = {component: spec}
                    with (patch.object(runner, "flash_mos") as mos, patch("olimex_p4_app.replace") as p4):
                        for selection in ("candidate", "restore"):
                            self.b.out = self.root / f"{component}-{selection}"
                            self.b.out.mkdir()
                            self.b.firmware(component, selection)
                            self.assertEqual(bench_process.read(self.b.out / "reused-install.json")["verification_receipt"], str(proof))
                        mos.assert_not_called()
                        p4.assert_not_called()
                    bench = self.b
                    bench.validate_ports.assert_not_called()
                    proof.write_text(json.dumps(dict(record, boot_cli_ready=False)))
                    self.assertIsNone(bench.production_receipt(self.inventory, component, spec, "restore"))

    def test_cross_grant_inventory_from_another_board_is_refused(self):
        pin = self.spec["restore_app"]
        proof = self.root / "emos-proof.json"
        record = {"component": "emos", "sha256": pin["sha256"], "bytes": pin["bytes"],
                  "verified_extent_sha256": pin["sha256"], "verified_extent_bytes": pin["bytes"],
                  "boot_cli_ready": True, "status": "verified-standard", "verification_receipt": str(proof)}
        bench_process.record(proof, record)
        self.inventory.update(emos=record, ready_claim=True)
        self.inventory["components"]["emos_rom_sha256"] = pin["sha256"]
        (self.root / "docs").mkdir()
        bench_process.record(self.root / "docs/olimex-firmware-standard.json", {"emos": pin})
        with patch.object(runner, "ROOT", self.root):
            self.assertIsNone(self.b.production_receipt(
                dict(self.inventory, board_identity=None), "emos", {"restore_write": pin}, "restore"))
            self.b.update_inventory(self.inventory)
            self.b.stage = MagicMock(side_effect=AssertionError("device staging"))
            for changes in ({"mainboard_mac": "different-board"}, {"p4": {"serial": "different-P4"}}):
                with self.subTest(changes=changes), patch.dict(self.b.config, changes):
                    with self.assertRaisesRegex(RuntimeError, "different board"):
                        self.b.production_receipt(self.inventory, "emos", {"restore_write": pin}, "restore")
                    with self.assertRaisesRegex(RuntimeError, "different board"):
                        self.b.perform("stage")
            self.b.stage.assert_not_called()

    def test_same_candidate_after_guest_failure_and_revised_packet(self):
        self.b.out = self.root / "install-mainboard"
        self.b.out.mkdir()
        (self.root / "stage").mkdir()
        bench_process.record(self.root / "stage/flash-entry.json", {"companions": ota.companion_pins(self.inventory)})
        self.b.update_inventory(self.inventory)
        with patch.object(ota, "stage_proof"), patch.object(ota, "replace", side_effect=self.replace) as writes:
            self.b.firmware_ota(self.spec, "candidate", self.root)
            self.journal(self.b.out, 0)
            failed = self.root / "run-control"
            failed.mkdir()
            self.journal(failed, 1)
            inventory = bench_process.read(self.b.config["inventory"])
            proof = self.b.reusable_install(inventory, self.spec)
            self.assertTrue(proof)
            revised = self.root / "new-packet"
            (revised / "stage").mkdir(parents=True)
            bench_process.record(revised / "stage/flash-entry.json", {
                "reuse": proof, "companions": ota.companion_pins(inventory)})
            self.b.out = revised / "install-mainboard"
            self.b.out.mkdir()
            self.b.firmware_ota(self.spec, "candidate", revised)
            self.assertEqual(bench_process.read(self.b.out / "reused-install.json")["verification_receipt"], proof)
            writes.assert_called_once()
            # Reacquiring a slot as the same person cannot reuse the former grant.
            self.b.config["report_lease_state"].write_text('{"active":"arcade"}')
            self.assertIsNone(self.b.reusable_install(inventory, self.spec))

    def test_verification_only_preserves_write_and_requires_bound_sync_failure(self):
        old = self.root / "install-mainboard"
        old.mkdir()
        self.journal(old, 1)
        (self.root / "stage").mkdir()
        bench_process.record(self.root / "stage/flash-entry.json", {"companions": ota.companion_pins(self.inventory)})
        self.inventory["pending_operation"] = {
            "component": "native_vdp", "selection": "candidate", "operation": str(old),
            "method": "agon-flash-v1.9", "slot": 0, "write_sha256": self.spec["candidate_app"]["sha256"]}
        self.b.update_inventory(self.inventory)
        bench_process.record(old / "ota-reboot-announced.json", {"checksum_ok": True, "reboot_announced": True})
        bench_process.record(old / "after-flash-mos.json", {"prompt": "/ *"})
        self.b.out = self.root / "verify-candidate"
        self.b.out.mkdir()
        with (patch.object(ota, "replace") as write, patch.object(ota, "stage_proof"),
              patch.object(ota, "compact_verify") as verify):
            with self.assertRaisesRegex(RuntimeError, "transient sync failure"):
                self.b.perform("verify-candidate")
            verify.assert_not_called()
            bench_process.record(old / "usb-sync-03.json", {"connected": False, "attempt": 3, "retryable": True})
            # A separate verify request uses a fresh supervisor directory.
            self.b.out = self.root / "next-verify-candidate"
            self.b.out.mkdir()
            image = (self.root / "candidate_app").read_bytes()
            verify.return_value = self.replace(None, self.spec, "candidate", image, None, lambda: None)
            self.b.perform("verify-candidate")
            verify.assert_called_once()
            write.assert_not_called()
        self.assertIsNone(bench_process.read(self.b.config["inventory"])["pending_operation"])
        self.assertEqual(bench_process.read(old / "child-terminal.json")["returncode"], 1)

    def test_verification_only_restore_rejects_wrong_pin_then_joins_without_flash(self):
        old = self.root / "restore-mainboard"
        old.mkdir()
        self.journal(old, 1)
        (self.root / "stage").mkdir()
        bench_process.record(self.root / "stage/flash-entry.json", {"companions": ota.companion_pins(self.inventory)})
        pending = {"component": "native_vdp", "selection": "restore", "operation": str(old),
                   "method": "agon-flash-v1.9", "slot": 1, "write_sha256": "wrong"}
        self.inventory["pending_operation"] = pending
        self.b.update_inventory(self.inventory)
        bench_process.record(old / "usb-sync-03.json", {"connected": False, "attempt": 3, "retryable": True})
        bench_process.record(old / "ota-reboot-announced.json", {"checksum_ok": True, "reboot_announced": True})
        self.b.out = self.root / "verify-restore"
        self.b.out.mkdir()
        with (patch.object(ota, "stage_proof"), patch.object(ota, "replace") as writer,
              patch.object(ota, "compact_verify") as usb):
            with self.assertRaisesRegex(RuntimeError, "same pending write"):
                self.b.perform("verify-restore")
            pending["write_sha256"] = self.spec["restore_app"]["sha256"]
            self.b.update_inventory(self.inventory)
            self.b.out = self.root / "retry-proof"
            self.b.out.mkdir()
            with self.assertRaises(FileNotFoundError):
                self.b.perform("verify-restore")
            usb.assert_not_called()
            bench_process.record(old / "after-flash-mos.json", {"prompt": "/ *"})
            self.b.out = self.root / "confirmed-proof"
            self.b.out.mkdir()
            image = (self.root / "restore_app").read_bytes()
            usb.return_value = self.replace(None, self.spec, "restore", image, None, lambda: None)
            self.b.perform("verify-restore")
            usb.assert_called_once()
            writer.assert_not_called()
        self.assertIsNone(bench_process.read(self.b.config["inventory"])["pending_operation"])
