"""Host checks for the standard runner's UART and ordinary FLASH paths."""

from hashlib import md5, sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, call, patch
import json
import struct
import sys
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import olimex_bench as bench
import olimex_vdp_cache as cache
import olimex_vdp_ota as ota
import sdcard


class UartOnly(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.runner = bench.Bench.__new__(bench.Bench)
        self.runner.out = Path(folder.name)
        self.runner.url = "http://offline"
        self.runner.kit = {"transfer": "uart", "preserve": {}}
        self.runner.idle = MagicMock()
        self.runner.keyboard = MagicMock(return_value={"boot": 1})
        self.runner.type_line = MagicMock()

    def test_refuses_parallel_start_and_listener_capabilities(self):
        with self.assertRaisesRegex(RuntimeError, "parallel listener"):
            self.runner.start_listener("stage", bench.PARALLEL_LISTENER)
        self.runner.type_line.assert_not_called()

    def test_commissioned_policy_rejects_legacy_transfer_or_mainboard_writer(self):
        for kit in ({"schema": 2, "firmware": {}}, {"transfer": "parlio", "firmware": {}},
                    {"firmware": {"mainboard": {"candidate_write": {}}}}):
            with self.subTest(kit=kit), self.assertRaisesRegex(ValueError, "Current Olimex"):
                bench.require_commissioned_policy(kit)
        bench.require_commissioned_policy({"firmware": {"mainboard": {"method": "agon-flash"}}})
        bench.require_commissioned_policy({"firmware": {"p4": {}}})

    def test_uart_phases_stage_bulk_in_both_directions_and_keep_metadata_separate(self):
        self.runner.start_listener = MagicMock()
        self.runner.validate_ports = MagicMock()
        self.runner.verify_mos = MagicMock()
        inventory = self.runner.out / "inventory.json"
        bench.bench_process.record(inventory, {})
        self.runner.config = {"inventory": inventory}
        self.runner.kit["firmware"] = {}
        staged_path = "/test/demo/app.bin"
        report = "/test/demo/result.bin"
        startup = b"startup"
        self.runner.kit["preserve"]["/autoexec.txt"] = sha256(startup).hexdigest()
        listener = bench.bench_process.read(bench.ROOT / "docs/olimex-firmware-standard.json")["listener"]
        self.runner.kit["preserve"][bench.SD_LISTENER] = listener["sha256"]

        def transfer(operation, remote, *, require_uart, **paths):
            self.assertTrue(require_uart)
            if operation == "put":
                data = paths["source"].read_bytes()
                self.assertTrue(paths["activate"])
            else:
                data = b"report"
                paths["destination"].write_bytes(data)
            return {"bytes": len(data), "id": 7, "payload_carrier": "uart"}

        with patch.object(bench, "Client") as client, patch.object(bench, "StagedClient") as worker:
            client.return_value.state = {"boot": 1}
            direct = client.return_value
            direct.download.return_value = startup
            direct.stat_entry.return_value = (listener["bytes"], 0)
            worker.return_value.begin.side_effect = transfer
            self.runner.stage_uart({staged_path: b"app"}, [report], lambda client, path: None)
            self.runner.collect_results({"results": [report]}, self.runner.out, True)
            self.runner.handback()
            self.assertEqual(self.runner.start_listener.call_args_list, [
                call("stage", bench.LISTENER), call("collect", bench.LISTENER),
            ])
            direct.upload.assert_not_called()
            direct.download.assert_called_once_with(bench.STARTUP, max_bytes=216)
            self.assertEqual(direct.stat_entry.call_args_list, [call(bench.SD_LISTENER)] * 2)
            self.assertEqual(direct.rpc.call_args_list, [call(11)] * 2)
            self.runner.verify_mos.assert_called_once_with("handback-mos")
            self.assertEqual([entry.args for entry in worker.return_value.begin.call_args_list], [
                ("put", staged_path), ("get", report),
            ])
        receipt = bench.bench_process.read(self.runner.out / "stage-file-00.receipt.json")
        self.assertEqual((receipt["payload_carrier"], receipt["activated"]), ("uart", True))
        self.assertEqual((self.runner.out / "result.bin").read_bytes(), b"report")

    def test_failed_uart_stage_keeps_evidence_and_never_tries_direct_upload(self):
        self.runner.start_listener = MagicMock()
        with patch.object(bench, "Client") as client, patch.object(bench, "StagedClient") as worker:
            client.return_value.state = {"boot": 1}
            worker.return_value.begin.side_effect = TimeoutError("P4 worker pending")
            with self.assertRaisesRegex(TimeoutError, "P4 worker pending"):
                self.runner.stage_uart({"/test/demo/app.bin": b"app", "/test/demo/next.bin": b"next"},
                                       [], lambda client, path: None)
            worker.return_value.begin.assert_called_once()
            worker.return_value.close.assert_called_once()
            client.return_value.upload.assert_not_called()
            client.return_value.rpc.assert_not_called()
        self.assertTrue((self.runner.out / "stage-file-00.bin").exists())
        self.assertFalse((self.runner.out / "stage-file-00.receipt.json").exists())

    def test_published_firmware_needs_no_sd_probe_or_upload(self):
        self.runner.uart_listener = MagicMock()
        self.runner.staged_uart = MagicMock(return_value={
            "payload_carrier": "uart", "bytes": 3, "id": 1,
        })
        cache = {"path": "/extender/recovery/vdp/production.bin", "receipt_sha256": "a" * 64}
        previous = {"path": "/extender/recovery/vdp/previous.bin", "receipt_sha256": "b" * 64}
        both = {"restore": cache, "candidate": previous}
        fixture = "/test/demo/app.bin"
        stat = MagicMock(return_value=None)
        with patch.object(bench, "Client") as client:
            client.return_value.state = {"boot": 1}
            self.runner.stage_uart({fixture: b"app"}, [], stat, firmware_cache=both)
            stat.assert_called_once_with(client.return_value, fixture)
        self.assertEqual(self.runner.staged_uart.call_args.args[1:], ("put", fixture))

    def test_emos_stage_uploads_only_the_custom_rom(self):
        path = self.runner.out / "custom.bin"
        path.write_bytes(b"custom")
        custom = {"path": str(path), "bytes": 6, "sha256": sha256(b"custom").hexdigest()}
        published = {"bytes": 0x20000, "sha256": "a" * 64}
        self.runner.kit.update(schema=3, fixtures=[], firmware={
            "emos": {"candidate_write": custom, "restore_write": published}})
        self.runner.install_dir = "/extender/install/demo"
        remote = "/extender/recovery/emos/production.bin"
        receipts = {remote: dict(published, method="uart-readback-byte-compare", receipt_sha256="b" * 64)}
        with (patch.object(ota, "cache_receipts", return_value=receipts),
              patch.object(self.runner, "stage_uart") as stage):
            self.runner.stage()
        self.assertEqual(stage.call_args.args[0], {"/extender/install/demo/candidate.bin": b"custom"})

    def test_batch_status_wraps_successful_p4_files_only(self):
        self.runner.uart_listener = MagicMock()
        uploads = {"/test/demo/a.bin": b"abc", "/test/demo/b.bin": b"de"}
        actions = []

        def staged(label, operation, path, **paths):
            actions.append(("put", path))
            return {"bytes": len(paths["source"].read_bytes()), "id": 1,
                    "payload_carrier": "uart"}

        def record_status(operation, payload):
            self.assertEqual(operation, sdcard.DISPLAY_OP)
            actions.append(("status", payload))

        self.runner.staged_uart = staged
        with patch.object(bench, "Client") as initial, patch.object(sdcard, "Client") as event:
            initial.return_value.state = {"features": sdcard.DISPLAY_CAPABILITY, "boot": 101}
            initial.return_value.url = self.runner.url
            initial.return_value.rpc.side_effect = record_status
            event.return_value.state = {"sequence": 0}
            event.return_value.rpc.side_effect = record_status
            self.runner.stage_uart(uploads, [], lambda client, path: None)
            self.assertEqual(event.return_value.state["boot"], 101)
            self.assertEqual(event.call_count, 4)
            self.assertEqual(event.return_value.lock.close.call_count, 4)
        expected = [("status", struct.pack("<BBHQ", 1, 0, 2, 5))]
        for path, data in uploads.items():
            expected.extend([("status", struct.pack("<BI", 2, len(data))+sdcard.path_payload(path)),
                             ("put", path), ("status", struct.pack("<BI", 3, len(data)))])
        self.assertEqual(actions, expected)

    def test_flash_tool_stat_does_not_fall_back_to_payload_read(self):
        self.runner.start_listener = MagicMock()
        with patch.object(bench, "Client") as client, patch.object(bench, "StagedClient") as staged:
            direct = client.return_value
            direct.stat_entry.return_value = (ota.FLASH_BYTES - 1, 0)
            with self.assertRaisesRegex(RuntimeError, "type or size changed"):
                ota.check_updater(self.runner)
            direct.download.assert_not_called()
            direct.rpc.assert_not_called()
            staged.assert_not_called()
            direct.stat_entry.return_value = (ota.FLASH_BYTES, 0)
            ota.check_updater(self.runner)
            self.assertEqual(bench.bench_process.read(self.runner.out / "updater.json")["method"], "sd-stat")
            direct.download.assert_not_called()
            staged.assert_not_called()

    def test_emos_updater_checks_full_rom_size_before_flash(self):
        self.runner.start_listener = MagicMock()
        rom = "/extender/install/demo/candidate.bin"
        with patch.object(bench, "Client") as client:
            direct = client.return_value
            direct.stat_entry.side_effect = [(ota.FLASH_BYTES, 0), (0x20000 - 1, 0)]
            with self.assertRaisesRegex(RuntimeError, "complete staged EMOS ROM"):
                ota.check_updater(self.runner, rom=rom)
            self.assertEqual(direct.stat_entry.call_args_list, [call(ota.FLASH_PATH), call(rom)])
            direct.download.assert_not_called()
            direct.rpc.assert_not_called()

    def test_startup_read_never_continues_into_a_large_file(self):
        client = bench.Client.__new__(bench.Client)
        client.rpc = MagicMock(return_value=struct.pack("<I", 1_100_000) + b"x" * 216)
        with self.assertRaisesRegex(bench.RemoteError, "bounded READ size"):
            client.download(bench.STARTUP, max_bytes=216)
        client.rpc.assert_called_once()

    def test_handback_retains_mos_evidence_if_transfer_status_is_unavailable(self):
        self.runner.kit["firmware"] = {}
        self.runner.verify_mos = MagicMock()
        self.runner.idle.side_effect = OSError("unavailable transfer status")
        self.runner.start_listener = MagicMock()
        with self.assertRaisesRegex(OSError, "unavailable transfer status"):
            self.runner.handback()
        self.runner.verify_mos.assert_called_once_with("handback-mos")
        self.runner.start_listener.assert_not_called()
        self.assertFalse((self.runner.out / "handback.json").exists())


class FlashPath(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.target = MagicMock()
        self.target.out = self.root
        self.target.offboard = None
        self.target.install_dir = "/extender/install/demo"
        self.target.config = {"mainboard_mac": "00:01:02:03:04:05"}
        self.target.c = {"ports": ["offline"]}
        self.target.keyboard.return_value = {"boot": 1}
        self.image = b"\xe9application"
        self.table = b"table"
        self.app = {"bytes": len(self.image), "sha256": sha256(self.image).hexdigest()}

    @staticmethod
    def selector(sequence):
        prefix = struct.pack("<I", sequence)
        row = struct.pack("<I20xII", sequence, 2, zlib.crc32(prefix, 0xFFFFFFFF))
        return row.ljust(0x2000, b"\xff")

    def test_full_usb_readback_is_refused_before_device_access(self):
        with patch.object(ota, "mainboard_rom") as loader:
            with self.assertRaisesRegex(RuntimeError, "Full USB application readback is disabled"):
                ota.app_readback(self.target, 1, self.table, self.image)
            loader.assert_not_called()

    def test_sync_retry_budget_and_reset_order(self):
        from esptool.util import FatalError

        for failures in range(4):
            with (self.subTest(failures=failures), TemporaryDirectory() as folder,
                  patch.object(ota, "mainboard_rom") as loader, patch.object(ota, "pulse") as reset,
                  patch.object(ota, "wait_boot", return_value={"boot": 2}),
                  patch.object(ota, "invoke_flash") as writer):
                self.target.out = Path(folder)
                rom = loader.return_value.return_value
                def closed_before_reset(config):
                    self.assertEqual(rom._port.close.call_count, reset.call_count)
                reset.side_effect = closed_before_reset
                rom.connect.side_effect = [FatalError("download mode detected but no sync reply")] * failures + [None]
                rom.read_mac.return_value = tuple(range(6))
                stub = rom.run_stub.return_value
                stub.read_flash.side_effect = [self.table.ljust(4096, bytes([255])), self.selector(2)]
                stub.flash_md5sum.return_value = md5(self.image, usedforsecurity=False).hexdigest()
                if failures == 3:
                    with self.assertRaisesRegex(RuntimeError, "three attempts"):
                        ota.app_digest(self.target, 1, self.table, self.image)
                    rom.run_stub.assert_not_called()
                else:
                    ota.app_digest(self.target, 1, self.table, self.image)
                    stub.flash_md5sum.assert_called_once()
                total = min(3, failures + 1)
                self.assertEqual(rom.connect.call_count, total)
                self.assertEqual(rom._port.close.call_count, total)
                self.assertEqual(reset.call_count, min(2, failures))
                self.assertEqual(len(list(Path(folder).glob("usb-sync-*.json"))), total)
                writer.assert_not_called()

    def test_compact_verification_never_reads_application_bytes(self):
        expected = md5(self.image, usedforsecurity=False).hexdigest()
        for fault, error in (
            ("wrong MAC", "MAC differs"),
            ("wrong table", "partition table differs"),
            ("wrong slot", "selected app0, expected app1"),
            ("wrong digest", "flash digest differs"),
            ("short digest", "flash digest differs"),
            ("read failure", "short UART reply"),
            (None, None),
        ):
            with (self.subTest(fault=fault), TemporaryDirectory() as folder,
                  patch.object(ota, "mainboard_rom") as loader):
                self.target.out = Path(folder)
                rom = loader.return_value.return_value
                rom.read_mac.return_value = (1, 1, 2, 3, 4, 5) if fault == "wrong MAC" else tuple(range(6))
                stub = rom.run_stub.return_value
                table = b"wrong" if fault == "wrong table" else self.table
                selector = self.selector(1 if fault == "wrong slot" else 2)
                stub.read_flash.side_effect = [table.ljust(0x1000, b"\xff"), selector]
                stub.flash_md5sum.return_value = {
                    "wrong digest": "a" * 32, "short digest": "a" * 31,
                }.get(fault, expected)
                if fault == "read failure":
                    stub.flash_md5sum.side_effect = TimeoutError(error)
                if error:
                    with self.assertRaisesRegex((RuntimeError, TimeoutError), error):
                        ota.app_digest(self.target, 1, self.table, self.image)
                    self.assertFalse((self.target.out / "selected-image.json").exists())
                    if fault in ("wrong digest", "short digest"):
                        mismatch = bench.bench_process.read(self.target.out / "app-digest-mismatch.json")
                        self.assertEqual(mismatch["target_flash_md5"], stub.flash_md5sum.return_value)
                else:
                    boot, proof = ota.app_digest(self.target, 1, self.table, self.image)
                    self.assertEqual(boot, 1)
                    self.assertEqual(bench.bench_process.read(self.target.out / "selected-image.json"), proof)
                    self.assertEqual((proof["slot"], proof["address"], proof["bytes"]),
                                     (1, hex(ota.SLOTS[1]), len(self.image)))
                    self.assertEqual(proof["verification_method"], ota.FLASH_DIGEST_METHOD)
                    self.assertEqual(proof["expected_flash_md5"], expected)
                    self.assertEqual(proof["target_flash_md5"], expected)
                    self.assertEqual(proof["sha256"], self.app["sha256"])
                self.assertFalse((self.target.out / "readback.bin").exists())
                reads = [call(0x8000, 0x1000), call(ota.SELECTOR, 0x2000)]
                read_count = {"wrong MAC": 0, "wrong table": 1}.get(fault, 2)
                self.assertEqual(stub.read_flash.call_args_list, reads[:read_count])
                if fault in ("wrong MAC", "wrong table", "wrong slot"):
                    stub.flash_md5sum.assert_not_called()
                else:
                    stub.flash_md5sum.assert_called_once_with(ota.SLOTS[1], len(self.image))
                rom._port.close.assert_called_once()

    def test_recovery_digest_uses_only_the_confirmed_slots_extent(self):
        images = {0: b"production", 1: b"candidate app"}
        for slot in images:
            with (self.subTest(slot=slot), TemporaryDirectory() as folder,
                  patch.object(ota, "mainboard_rom") as loader):
                self.target.out = Path(folder)
                rom = loader.return_value.return_value
                rom.read_mac.return_value = tuple(range(6))
                stub = rom.run_stub.return_value
                stub.read_flash.side_effect = [self.table.ljust(0x1000, b"\xff"), self.selector(slot + 1)]
                stub.flash_md5sum.return_value = md5(images[slot], usedforsecurity=False).hexdigest()
                _, proof = ota.selected_app_digest(self.target, self.table, images)
                self.assertEqual(proof["slot"], slot)
                stub.flash_md5sum.assert_called_once_with(ota.SLOTS[slot], len(images[slot]))
                self.assertEqual(stub.read_flash.call_args_list, [call(0x8000, 0x1000), call(ota.SELECTOR, 0x2000)])

    def test_compact_receipt_is_bound_to_pinned_local_bytes_and_exact_extent(self):
        source = self.root / "pinned.bin"
        source.write_bytes(self.image)
        spec = {"candidate_app": self.app | {"path": str(source)}, "candidate_slot": 1}
        expected = md5(self.image, usedforsecurity=False).hexdigest()
        entry = {
            "component": "native_vdp", "slot": 1, "address": hex(ota.SLOTS[1]),
            **self.app, "boot_cli_ready": True, "verified_extent_bytes": self.app["bytes"],
            "verified_extent_sha256": self.app["sha256"], "verification_method": ota.FLASH_DIGEST_METHOD,
            "target_flash_md5": expected, "expected_flash_md5": expected,
        }
        ota.require_image(entry, spec, "candidate")
        for change in (
            {"verified_extent_bytes": len(self.image) + 1},
            {"readback": "unexpected.bin"},
            {"target_flash_md5": "a" * 32, "expected_flash_md5": "a" * 32},
        ):
            with self.assertRaisesRegex(RuntimeError, "Independent digest proof"):
                ota.require_image(entry | change, spec, "candidate")
        with self.assertRaisesRegex(RuntimeError, "Unknown flash digest proof method"):
            ota.require_image(entry | {"verification_method": None}, spec, "candidate")
        source.write_bytes(b"A" + self.image[1:])
        with self.assertRaisesRegex(RuntimeError, "Independent digest proof"):
            ota.require_image(entry, spec, "candidate")

    def test_entry_proof_refuses_wrong_slot_or_image(self):
        spec = {"restore_app": self.app, "restore_slot": 1}
        entry = {"component": "native_vdp", "slot": 1, "address": hex(ota.SLOTS[1]),
                 **self.app, "boot_cli_ready": True, "verified_extent_bytes": self.app["bytes"],
                 "verified_extent_sha256": self.app["sha256"]}
        ota.require_image(entry, spec, "restore")
        for change in ({"slot": 0}, {"sha256": "other"}):
            with self.assertRaisesRegex(RuntimeError, "Independent proof"):
                ota.installed({"native_vdp": entry | change}, spec, "restore")

    def test_prior_padded_entry_requires_exact_prefix_padding_and_slot(self):
        spec = {"restore_app": self.app, "restore_slot": 1}
        raw = self.image
        padded = raw + b"\xff" * 16
        path = self.root / "readback.bin"
        path.write_bytes(padded)
        receipt = {"component": "native_vdp", "slot": 1, "address": hex(ota.SLOTS[1]),
                   **self.app, "boot_cli_ready": True, "verified_extent_bytes": len(padded),
                   "verified_extent_sha256": sha256(padded).hexdigest(), "readback": str(path)}
        ota.require_image(receipt, spec, "restore", allow_padded=True)
        with self.assertRaisesRegex(RuntimeError, "extent proof"):
            ota.require_image(receipt, spec, "restore")
        for data in (b"A" + padded[1:], padded[:-1] + b"A"):
            path.write_bytes(data)
            forged = receipt | {"verified_extent_sha256": sha256(data).hexdigest()}
            with self.assertRaisesRegex(RuntimeError, "extent proof"):
                ota.require_image(forged, spec, "restore", allow_padded=True)
        with self.assertRaisesRegex(RuntimeError, "app1"):
            ota.require_image(receipt | {"slot": 0}, spec, "restore", allow_padded=True)

    def test_offboard_flash_uses_frozen_updater_proof_and_selected_digest(self):
        self.target.offboard = {"verification_sha256": "b" * 64}
        installed = {"verification_method": ota.FLASH_DIGEST_METHOD}
        with (patch.object(ota, "check_updater") as fetch,
              patch.object(ota, "invoke_flash", return_value=1),
              patch.object(ota, "reboot_pair"), patch.object(ota, "mos_witness"),
              patch.object(ota, "app_digest", return_value=(2, installed)) as digest,
              patch.object(ota, "pulse"), patch.object(ota, "wait_boot", return_value={"boot": 3})):
            answer = ota.replace(self.target, {"candidate_app": self.app, "candidate_slot": 0},
                                 "candidate", self.image, self.table, MagicMock())
        fetch.assert_not_called()
        digest.assert_called_once()
        self.assertEqual(answer, (installed, 3))
        self.assertEqual(bench.bench_process.read(self.root / "updater.json")["offboard_verification_sha256"],
                         "b" * 64)

    def test_offboard_flash_uses_recognized_card_path(self):
        path = "/extender/recovery/vdp/published.bin"
        receipt = dict(self.app, method="uart-readback-byte-compare", receipt_sha256="a" * 64)
        self.target.offboard = {"verification_sha256": "b" * 64}
        with (patch.object(ota, "cache_receipts", return_value={path: receipt}),
              patch.object(ota, "invoke_flash", return_value=1) as flash,
              patch.object(ota, "reboot_pair"), patch.object(ota, "mos_witness"),
              patch.object(ota, "compact_verify")):
            ota.replace(self.target, {"candidate_app": self.app, "candidate_slot": None},
                        "candidate", self.image, self.table, MagicMock())
        self.assertEqual(flash.call_args.kwargs["cached_path"], path)

    def test_failed_read_prevents_reset_and_post_read_mos(self):
        with (patch.object(ota, "check_updater"), patch.object(ota, "invoke_flash", return_value=1),
              patch.object(ota, "reboot_pair"), patch.object(ota, "mos_witness") as mos,
              patch.object(ota, "app_digest", side_effect=TimeoutError("ROM sync")) as digest,
              patch.object(ota, "app_readback") as readback,
              patch.object(ota, "pulse") as reset):
            with self.assertRaisesRegex(TimeoutError, "ROM sync"):
                ota.replace(self.target, {"candidate_app": self.app, "candidate_slot": 0},
                            "candidate", self.image, self.table, MagicMock())
            digest.assert_called_once()
            readback.assert_not_called()
            reset.assert_not_called()
            mos.assert_called_once_with(self.target, "after-flash-mos")

    def test_confirmation_and_reboot_are_required(self):
        for fault in ("missing-prompt", "missing-reboot", None):
            with (self.subTest(fault=fault), TemporaryDirectory() as folder,
                patch.object(ota, "open_passive_serial"),
                patch.object(ota, "Observer") as observer_type,
                patch.object(ota.subprocess, "run") as keyboard,
                patch.object(ota.time, "sleep"),
            ):
                self.target.out = Path(folder)
                observer = observer_type.return_value
                observer.witness.return_value = b"/ *"
                journal = MagicMock()

                expected_crc = zlib.crc32(self.image)

                def exchange(_label, command, predicate, _seconds):
                    capture = b"/ *" + command.encode() + b"\r\n\x0c" + ota.FLASH_BANNER + b"\r\n"
                    capture += f"VDP CRC 0x{expected_crc:08X}\r\n".encode()
                    if fault != "missing-prompt":
                        capture += ota.FLASH_PROMPT + b"\r\n\r\n"
                    if not predicate(capture):
                        raise TimeoutError("prompt")

                def receive(_label, _buffer, predicate, _seconds):
                    capture = b"checksum ok!\r\n"
                    if fault != "missing-reboot":
                        capture += ota.REBOOT_NOTICE
                    if not predicate(capture):
                        raise TimeoutError("reboot")

                observer.exchange.side_effect = exchange
                observer.receive.side_effect = receive
                if fault:
                    with self.assertRaises(TimeoutError):
                        ota.invoke_flash(self.target, "candidate", self.app, journal, expected_crc=expected_crc)
                else:
                    self.assertEqual(ota.invoke_flash(self.target, "candidate", self.app, journal,
                                                      expected_crc=expected_crc), 1)
                issued = fault != "missing-prompt"
                self.assertEqual(journal.call_count, int(issued))
                self.assertEqual(keyboard.call_count, int(issued))
                if issued:
                    self.assertEqual(keyboard.call_args.args[0][-2:], ["type", "y"])
                self.assertEqual((Path(folder) / "ota-reboot-announced.json").exists(), fault is None)

    def test_candidate_and_restore_require_the_card_crc_before_confirming(self):
        crc = zlib.crc32(self.image)
        for selection, observed in (("candidate", None), ("candidate", crc ^ 1), ("restore", crc)):
            cached = "/extender/recovery/vdp/production.bin" if selection == "restore" else None
            path = cached or ota.staging_path(self.target, selection)
            with (self.subTest(selection=selection, observed=observed), TemporaryDirectory() as folder,
                  patch.object(ota, "open_passive_serial"), patch.object(ota, "Observer") as observer_type,
                  patch.object(ota.subprocess, "run") as keyboard, patch.object(ota.time, "sleep")):
                self.target.out = Path(folder)
                observer = observer_type.return_value
                observer.witness.return_value = b"/ *"
                begin = MagicMock()

                def exchange(_label, command, predicate, _seconds):
                    self.assertEqual(command, f"flash vdp {path}")
                    data = f"/ *{command}\r\n".encode() + ota.FLASH_BANNER + b"\r\n"
                    if observed is not None:
                        data += f"VDP CRC 0x{observed:08X}\r\n".encode()
                    self.assertTrue(predicate(data + ota.FLASH_PROMPT))

                observer.exchange.side_effect = exchange
                if observed == crc:
                    ota.invoke_flash(self.target, selection, self.app, begin,
                                     cached_path=cached, expected_crc=crc)
                    self.assertEqual(bench.bench_process.read(self.target.out / "flash-sd-input.json")["path"], path)
                    begin.assert_called_once()
                    keyboard.assert_called_once()
                else:
                    with self.assertRaisesRegex(RuntimeError, "on-card CRC"):
                        ota.invoke_flash(self.target, selection, self.app, begin,
                                         cached_path=cached, expected_crc=crc)
                    begin.assert_not_called()
                    keyboard.assert_not_called()


class RecoveryCard(TestCase):
    def test_only_initial_deployment_reads_the_full_file(self):
        with TemporaryDirectory() as folder, patch.object(cache, "Client") as client:
            local = Path(folder)
            source = local / "app.bin"
            source.write_bytes(b"new firmware")
            old = "/extender/recovery/vdp/old.bin"
            new = "/extender/recovery/vdp/new.bin"
            old_pin = {"bytes": 11, "sha256": "a" * 64}
            new_pin = {"path": str(source), "bytes": 12, "sha256": sha256(source.read_bytes()).hexdigest()}
            receipts = {old: old_pin | {"method": "uart-readback-byte-compare", "receipt_sha256": "b" * 64}}
            images = {old: old_pin, new: new_pin}
            target = MagicMock()
            target.out = local
            client.return_value.stat_entry.side_effect = [(11, 0), cache.RemoteError(
                "missing", status=6, detail=b"\x04")]

            def transfer(label, mode, path, **args):
                self.assertEqual(path, new)
                if mode == "get":
                    args["destination"].write_bytes(source.read_bytes())

            target.staged_uart.side_effect = transfer
            cache.provision(target, images, receipts)
            self.assertEqual([entry.args[1] for entry in target.staged_uart.call_args_list], ["put", "get"])
            self.assertTrue((local / "old-present.json").exists())
            verified = bench.bench_process.read(local / "new-verified.json")
            self.assertEqual(verified["sha256"], new_pin["sha256"])

            target.out = local / "repeat"
            target.out.mkdir()
            target.staged_uart.reset_mock()
            client.return_value.stat_entry.side_effect = [(11, 0), (12, 0)]
            receipts[new] = verified | {"receipt_sha256": "c" * 64}
            cache.provision(target, images, receipts)
            target.staged_uart.assert_not_called()
            self.assertTrue((target.out / "new-present.json").exists())
            with self.assertRaisesRegex(ValueError, "unrecorded"):
                cache.provision(target, images, receipts, verify_existing=new)


class OffboardStage(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.report = "/test/demo/result.bin"
        self.app = {"bytes": 1, "sha256": sha256(b"A").hexdigest()}
        self.job = {"id": "demo", "cwd": "/test/demo", "sd_program": "/test/demo/app.bin", "agon": self.app,
                    "results": [self.report], "address": "040000", "success": "REPORT SAVED",
                    "failure": "FAIL", "seconds": 10}
        self.kit = {"transfer": "uart", "namespace": "demo", "preserve": {"/autoexec.txt": "a" * 64},
                    "runner": {"contract": bench.RUNNER_CONTRACT, "revision": "a" * 40},
                    "firmware": {"mainboard": {"method": "agon-flash", "candidate_app": self.app,
                                               "restore_app": self.app}},
                    "fixtures": [self.job]}
        self.job_sha = "123"
        self.manifest = {"job_sha256": self.job_sha, "preserve": self.kit["preserve"],
                         "expected_absent": [self.report],
                         "payloads": {path: self.app for path in (self.job["sd_program"],
                                      "/extender/install/demo/candidate-vdp.bin",
                                      "/extender/install/demo/restore-vdp.bin")}}
        self.verified = {"job_sha256": self.job_sha, "files_verified": 3, "bytes_verified": 3,
                         "preservation_verified": ["/autoexec.txt", ota.FLASH_PATH],
                         "expected_results_absent": [self.report], "writes_synced": True}

    def write_proof(self):
        paths = []
        for name, data in (("manifest.json", self.manifest), ("verification.json", self.verified)):
            payload = json.dumps(data).encode()
            (self.root / name).write_bytes(payload)
            paths.append(sha256(payload).hexdigest())
        return [str(self.root), *paths]

    def test_offboard_proof_requires_pinned_files_and_fresh_reports(self):
        option = self.write_proof()
        self.assertEqual(bench.offboard_proof(self.kit, self.job_sha, option)["files"], 3)
        (self.root / "verification.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "changed"):
            bench.offboard_proof(self.kit, self.job_sha, option)
        for field, value in (("expected_results_absent", []), ("files_verified", 0),
                             ("bytes_verified", 99), ("writes_synced", False)):
            with self.subTest(field=field), patch.dict(self.verified, {field: value}):
                with self.assertRaisesRegex(ValueError, "fresh reports"):
                    bench.offboard_proof(self.kit, self.job_sha, self.write_proof())
        self.manifest["payloads"].pop(self.job["sd_program"])
        with self.assertRaisesRegex(ValueError, "commissioned files"):
            bench.offboard_proof(self.kit, self.job_sha, self.write_proof())

    def test_offboard_excludes_published_install_and_restore(self):
        published = "/extender/recovery/vdp/bistromathics.bin"
        receipts = {published: dict(self.app, method="uart-readback-byte-compare", receipt_sha256="a" * 64)}
        custom = {"bytes": 1, "sha256": sha256(b"B").hexdigest()}
        spec = self.kit["firmware"]["mainboard"]
        self.job["agon"] = custom
        with patch.object(ota, "cache_receipts", return_value=receipts):
            self.assertEqual(ota.cached_app(spec, "candidate"), published)
            self.manifest = bench.offboard_manifest(self.kit, self.job_sha)
            self.assertEqual(self.manifest["payloads"], {self.job["sd_program"]: custom})
            self.assertEqual(set(self.manifest["firmware_on_card"]), {"candidate", "restore"})
            self.verified.update(files_verified=1, bytes_verified=1)
            proof = bench.offboard_proof(self.kit, self.job_sha, self.write_proof())
            self.assertEqual(proof["firmware_on_card"]["restore"]["path"], published)
            with patch.dict(receipts[published], receipt_sha256="b" * 64):
                with self.assertRaisesRegex(ValueError, "commissioned files"):
                    bench.offboard_proof(self.kit, self.job_sha, self.write_proof())
            self.verified.update(files_verified=2, bytes_verified=2)
            self.manifest["payloads"]["/extender/install/demo/restore-vdp.bin"] = self.app
            with self.assertRaisesRegex(ValueError, "already exists at " + published):
                bench.offboard_proof(self.kit, self.job_sha, self.write_proof())

            spec["candidate_app"] = custom
            plan = bench.offboard_manifest(self.kit, self.job_sha)
            self.assertEqual(plan["payloads"]["/extender/install/demo/candidate-vdp.bin"], custom)
            self.assertEqual(set(plan["firmware_on_card"]), {"restore"})
            spec.update(candidate_app=self.app, restore_app=custom)
            plan = bench.offboard_manifest(self.kit, self.job_sha)
            self.assertEqual(plan["payloads"]["/extender/install/demo/restore-vdp.bin"], custom)
            self.assertEqual(set(plan["firmware_on_card"]), {"candidate"})
            self.job["agon"] = self.app
            with self.assertRaisesRegex(ValueError, "already exists at " + published):
                bench.offboard_manifest(self.kit, self.job_sha)

    def test_regular_preflight_refuses_published_firmware_as_fixture_input(self):
        source = self.root / "program.bin"
        source.write_bytes(b"A")
        self.job["agon"] = dict(self.app, path=str(source))
        self.kit["firmware"] = {}
        path = "/extender/recovery/vdp/published.bin"
        receipts = {path: dict(self.app, method="uart-readback-byte-compare", receipt_sha256="a" * 64)}
        with patch.object(ota, "cache_receipts", return_value=receipts):
            with self.assertRaisesRegex(ValueError, f"already exists at {path}"):
                bench.preflight(self.kit)

    def test_legacy_offboard_replacement_option_selects_automatic_slots(self):
        spec = self.kit["firmware"]["mainboard"]
        spec.update(candidate_slot=0, restore_slot=1)
        job = self.root / "job.json"
        job.write_text(json.dumps(self.kit))
        digest = sha256(job.read_bytes()).hexdigest()
        self.manifest["job_sha256"] = self.verified["job_sha256"] = digest
        argv = ["runner", "--job", str(job), "--sha256", digest,
                "--offboard-stage", *self.write_proof(), "--replace-unverified-mainboard", "preflight"]
        loaded = {}
        def manifest(kit):
            loaded.update(kit)
            return bench.phases(kit)
        with (patch.object(sys, "argv", argv), patch.object(bench, "preflight", side_effect=manifest),
              patch.object(bench.Bench, "get", side_effect=AssertionError("device access"))):
            self.assertEqual(bench.main(), 0)
        declared = loaded["firmware"]["mainboard"]
        self.assertEqual((declared["candidate_slot"], declared["restore_slot"]), (None, None))

    def test_production_job_can_admit_offboard_pins(self):
        self.kit["firmware"] = {}
        self.kit["fixtures"][0]["agon"] = self.app | {"path": str(self.root / "app.bin")}
        (self.root / "app.bin").write_bytes(b"A")
        self.manifest["payloads"] = {self.job["sd_program"]: self.app}
        self.verified.update(files_verified=1, bytes_verified=1, preservation_verified=["/autoexec.txt"])
        proof = bench.offboard_proof(self.kit, self.job_sha, self.write_proof())
        runner = bench.Bench.__new__(bench.Bench)
        runner.kit, runner.out, runner.offboard = self.kit, self.root, proof
        runner.stage_uart = MagicMock()
        runner.stage()
        self.assertEqual(bench.bench_process.read(self.root / "offboard-stage.json"), proof)
        runner.stage_uart.assert_not_called()

    def test_replace_pending_flash_without_reading_old_image(self):
        runner = bench.Bench.__new__(bench.Bench)
        runner.kit = self.kit
        runner.out = self.root / "stage"
        runner.out.mkdir()
        runner.offboard = {"verification_sha256": "a" * 64}
        runner.config = {"inventory": self.root / "inventory.json"}
        runner.validate_ports = runner.idle = MagicMock()
        spec = self.kit["firmware"]["mainboard"]
        for role, data in (("candidate", b"\xe9new"), ("restore", b"\xe9production"),
                           ("partition_table", b"table")):
            path = self.root / role
            path.write_bytes(data)
            field = role if role == "partition_table" else f"{role}_app"
            spec[field] = {"path": str(path), "bytes": len(data), "sha256": sha256(data).hexdigest()}
        spec.update(candidate_slot=None, restore_slot=None)
        self.job["agon"] = spec["candidate_app"]

        prior = self.root / "old-operation"
        prior.mkdir()
        argv = ["old", "install-mainboard"]
        bench.bench_process.record(prior / "supervisor-started.json", {"argv": argv})
        identity = bench.bench_process.identity(1)
        bench.bench_process.record(prior / "child-started.json", dict(identity, pid=2**30, pgid=2**30, argv=argv))
        bench.bench_process.record(prior / "child-terminal.json", {"pid": 2**30, "returncode": 1,
            "direct_child_joined": True, "group_terminal": True, "live_group_members": []})
        pending = {"component": "native_vdp", "method": "agon-flash-v1.9", "operation": str(prior)}
        inventory = {"pending_operation": pending, "native_vdp": {}, "components": {}}
        for role, field in ota.COMPANIONS.items():
            proof = self.root / f"{role}.json"
            entry = {"sha256": role, "boot_cli_ready": True, "verification_receipt": str(proof)}
            bench.bench_process.record(proof, entry)
            inventory[role], inventory["components"][field] = entry, role
        runner.update_inventory(inventory)

        def replace(target, spec, selection, image, table, begin):
            slot = 0 if selection == "candidate" else 1
            self.assertIsNone(spec[f"{selection}_slot"])
            begin()
            journal = bench.bench_process.read(target.config["inventory"])["pending_operation"]
            if selection == "candidate":
                self.assertEqual(journal["supersedes"], pending["operation"])
            digest = md5(image, usedforsecurity=False).hexdigest()
            return {"slot": slot, "address": hex(ota.SLOTS[slot]), "sha256": sha256(image).hexdigest(),
                    "bytes": len(image), "verification_method": ota.FLASH_DIGEST_METHOD,
                    "target_flash_md5": digest, "expected_flash_md5": digest,
                    "partition_table_sha256": "table", "ota_selector_sha256": "selector"}, 7

        with patch.object(ota, "replace", side_effect=replace) as flash:
            runner.stage()
            entry = bench.bench_process.read(runner.out / "flash-entry.json")
            self.assertEqual(entry["supersedes"], pending)
            runner.out = self.root / "install-mainboard"
            runner.out.mkdir()
            runner.update_inventory(inventory | {"pending_operation": pending | {"operation": "changed"}})
            with self.assertRaisesRegex(RuntimeError, "changed after staging"):
                runner.firmware_ota(spec, "candidate", self.root)
            flash.assert_not_called()
            runner.update_inventory(inventory)
            runner.firmware_ota(spec, "candidate", self.root)
            runner.out = self.root / "restore-mainboard"
            runner.out.mkdir()
            runner.firmware_ota(spec, "restore", self.root)
            self.assertEqual(flash.call_count, 2)
        installed = bench.bench_process.read(runner.config["inventory"])
        self.assertIsNone(installed["pending_operation"])
        self.assertEqual(ota.installed(installed, spec, "restore")["slot"], 1)

    def test_ordinary_named_run_can_defer_collection_and_join_same_phase(self):
        self.kit["firmware"] = {}
        runner = bench.Bench.__new__(bench.Bench)
        runner.kit, runner.out, runner.offboard = self.kit, self.root, None
        runner.c = {"ports": ["offline"]}
        runner.validate_ports = runner.keyboard = runner.type_line = MagicMock()
        runner.idle = MagicMock()
        runner.collect_results = MagicMock()
        with patch.object(bench, "open_passive_serial"), patch.object(bench, "Observer") as observer:
            serial = observer.return_value
            serial.change_directory.side_effect = [b"/test/demo *", b"/ *"]
            serial.witness.side_effect = [b"/ *", b"/test/demo *"]
            runner.invoke("run-demo", defer_results=True)
            serial.run.assert_called_once()
            serial.witness.assert_called_with("post-run-witness")
        runner.collect_results.assert_not_called()
        runner.idle.assert_not_called()
        record = bench.bench_process.read(self.root / "deferred-results.json")
        self.assertEqual(record["collection"], "pending-collection")
        self.assertEqual(record["reports"], [self.report])

    def test_named_run_proves_mos_and_leaves_report_on_card(self):
        runner = bench.Bench.__new__(bench.Bench)
        runner.kit, runner.out, runner.config = self.kit, self.root, {"inventory": self.root / "inventory.json"}
        runner.offboard = {"verification_sha256": "a" * 64}
        runner.c = {"ports": ["offline"]}
        runner.validate_ports = runner.idle = runner.keyboard = runner.type_line = MagicMock()
        runner.collect_results = MagicMock()
        bench.bench_process.record(runner.config["inventory"], {})
        with (patch.object(bench, "open_passive_serial"), patch.object(ota, "installed"),
              patch.object(bench, "Observer") as observer):
            serial = observer.return_value
            serial.change_directory.side_effect = [b"/test/demo *", b"/ *"]
            serial.witness.side_effect = [b"/ *", b"/test/demo *"]
            runner.invoke("run-demo")
            serial.run.assert_called_once()
            serial.witness.assert_called_with("post-run-witness")
        runner.collect_results.assert_not_called()
        record = bench.bench_process.read(self.root / "offboard-results.json")
        self.assertEqual(record["collection"], "pending-physical-collection")
        self.assertEqual(record["reports"], [self.report])
        with self.assertRaisesRegex(RuntimeError, "does not admit"):
            runner.start_listener("collect", bench.LISTENER)
