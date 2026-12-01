"""Offline proof and failure boundaries for the EMOS/P4 firmware relay."""
from contextlib import contextmanager, nullcontext
from hashlib import md5, sha256
from io import BytesIO
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch
from zlib import crc32

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import olimex_firmware_status as status
import olimex_vdp_ota as ota
import olimex_bench as runner


def snapshot(image, *, challenge=7, running=1, configured=1, address=0x150000, length=None):
    return (struct.pack("<BBBBQQ8I", 1, 1, running, configured, challenge, 24,
                        *status.GEOMETRY, address, 0, len(image) if length is None else length)
            + sha256(image).digest())


class FirmwareStatus(TestCase):
    def test_stock_switch_uses_one_write_and_one_selection(self):
        production, candidate = b"stock production", b"stock candidate"
        with TemporaryDirectory() as folder:
            root = Path(folder)
            stage = root / "stage"
            stage.mkdir()

            def pin(name, data):
                path = root / name
                path.write_bytes(data)
                return {"path": str(path), "bytes": len(data), "sha256": sha256(data).hexdigest()}

            def running(image, slot):
                digest = md5(image, usedforsecurity=False).hexdigest()
                return {"slot": slot, "address": hex(status.SLOTS[slot]), "bytes": len(image),
                        "sha256": sha256(image).hexdigest(), "verification_method": ota.FLASH_DIGEST_METHOD,
                        "target_flash_md5": digest, "expected_flash_md5": digest}

            spec = {"method": "agon-flash", "candidate_slot": 1, "restore_slot": 0,
                    "candidate_app": pin("candidate.bin", candidate),
                    "restore_app": pin("production.bin", production),
                    "partition_table": pin("table.bin", b"pinned layout")}
            target = runner.Bench.__new__(runner.Bench)
            target.config = {"inventory": str(root / "inventory.json")}
            target.install_dir = "/extender/install/demo"
            target.out, target.offboard = stage, None
            target.kit = {"firmware": {"mainboard": spec}, "fixtures": [{
                "id": "demo", "sd_program": "/test/demo/app.bin", "results": ["/test/demo/report.txt"],
                "agon": pin("guest.bin", b"fixture"),
            }]}
            target.firmware_proof = {
                "stock_switch": True, "preserve_app0": True,
                "tool": pin("proof.bin", b"tool"), "tool_sd": f"{target.install_dir}/flashproof.bin",
            }
            target.stage_uart = MagicMock()
            target.validate_ports = target.idle = target.verify_mos = MagicMock()
            target.install_custody = MagicMock()
            target.install_custody.return_value = None
            entry_path = root / "production-proof.json"
            entry = running(production, 0) | {
                "component": "native_vdp", "verified_extent_bytes": len(production),
                "verified_extent_sha256": sha256(production).hexdigest(),
                "verification_receipt": str(entry_path), "boot_cli_ready": True,
            }
            runner.bench_process.record(entry_path, entry)
            target.update_inventory({"native_vdp": entry, "ready_claim": True,
                                     "components": {"native_vdp_sha256": entry["sha256"]}})
            custody = {"lease": {"grant_id": "first"}}
            operations = []

            def stock_write(_target, _spec, selection, image, _table, begin):
                self.assertEqual(selection, "candidate")
                begin()
                operations.append(("vdp", image, f"{target.install_dir}/candidate-vdp.bin", 1))
                return running(image, 1), 2

            def stock_return(_target, tool, slot, _table, image, begin, *, stack_window):
                self.assertEqual(tool, target.firmware_proof["tool_sd"])
                self.assertIsNone(stack_window)
                begin()
                operations.append(("vdp", image, None, slot))
                return running(image, 0), 3

            with (patch.object(runner, "check_inventory_board", return_value=True),
                  patch.object(ota, "verified_companions", return_value={}),
                  patch.object(ota, "card_image", return_value=None),
                  patch.object(ota, "cached_app", return_value=None),
                  patch.object(ota, "stage_proof") as upload_proof,
                  patch.object(ota, "require_staged_file"),
                  patch.object(ota, "replace", side_effect=stock_write) as legacy_write,
                  patch.object(ota, "switch_stock", side_effect=stock_return) as legacy_switch):
                provisional = runner.bench_process.read(target.config["inventory"])
                provisional["ready_claim"] = False
                provisional["native_vdp"]["custody"] = custody
                runner.preserved_app0_entry(provisional, target.config, spec, custody)
                with self.assertRaisesRegex(RuntimeError, "under this lease"):
                    runner.preserved_app0_entry(provisional, target.config, spec, {"lease": {"grant_id": "second"}})
                target.install_custody.return_value = custody
                target.stage()
                self.assertEqual(set(target.stage_uart.call_args.args[0]), {
                    "/test/demo/app.bin", f"{target.install_dir}/flashproof.bin",
                    f"{target.install_dir}/candidate-vdp.bin",
                })
                target.keyboard = MagicMock(side_effect=[{"boot": 2}, {"boot": 3}])
                target.out = root / "install-mainboard"
                target.out.mkdir()
                original = entry_path.read_bytes()
                entry_path.write_bytes(original + b"\n")
                with self.assertRaisesRegex(RuntimeError, "entry proof changed after staging"):
                    target.firmware_ota(spec, "candidate", root)
                self.assertEqual(operations, [])
                entry_path.write_bytes(original)
                for phase, selection in (("install-mainboard", "candidate"), ("restore-mainboard", "restore")):
                    target.out = root / phase
                    target.out.mkdir(exist_ok=True)
                    if selection == "restore":
                        target.install_custody.return_value = {"lease": {"grant_id": "other"}}
                        with self.assertRaisesRegex(RuntimeError, "current lease"):
                            target.firmware_ota(spec, selection, root)
                        target.install_custody.return_value = custody
                    target.firmware_ota(spec, selection, root)
                    current = runner.bench_process.read(target.config["inventory"])
                    wrong_leg = "restore" if selection == "candidate" else "candidate"
                    with self.assertRaisesRegex(RuntimeError, "Independent proof does not establish"):
                        ota.installed(current, spec, wrong_leg)
                self.assertEqual(operations, [
                    ("vdp", candidate, f"{target.install_dir}/candidate-vdp.bin", 1),
                    ("vdp", production, None, 0),
                ])
                upload_proof.assert_called_once_with(target, root, "candidate", spec["candidate_app"])
                legacy_write.assert_called_once()
                legacy_switch.assert_called_once()
            final = runner.bench_process.read(target.config["inventory"])
            self.assertIsNone(final["pending_operation"])
            self.assertEqual(final["native_vdp"]["slot"], 0)
            self.assertEqual(final["native_vdp"]["method"], "agon-flash-stock-select")

    def test_stock_switch_reports_stack_and_rejects_selector_error_even_with_restart(self):
        for output, error in (
            (b"FLASHSW1 0010 02DB\r\nrestart!\r\n", None),
            (b"FLASHSW1 0010 02DB\r\nesp_ota_set_boot_partition failed! err=0x1\r\nrestart!\r\n",
             "refused"),
            (b"FLASHSW1 0010 0001\r\nrestart!\r\n", "stack window"),
        ):
            with self.subTest(output=output), TemporaryDirectory() as folder:
                target = MagicMock()
                target.out = Path(folder)
                observer = MagicMock()
                observer.witness.return_value = b"/ *"
                begin = MagicMock()

                def exchange(_label, command, predicate, _seconds):
                    begin.assert_called_once()
                    self.assertEqual(command, "RUN &0B0000 script-switch")
                    return predicate(b"/ *" + command.encode("ascii") + b"\r\n" + output)

                observer.exchange.side_effect = exchange
                calls = []
                with (patch.object(ota, "open_passive_serial", return_value=nullcontext(MagicMock())),
                      patch.object(ota, "Observer", return_value=observer),
                      patch.object(ota.time, "sleep", side_effect=lambda _seconds: calls.append("settle")),
                      patch.object(ota, "mos_witness", side_effect=lambda *_args: calls.append("mos")),
                      patch.object(ota, "compact_verify",
                                   side_effect=lambda *_args: (calls.append("digest") or {"slot": 0}, 2)) as verify):
                    args = (target, "/tool.bin", 0, b"table", b"app", begin)
                    if error:
                        with self.assertRaisesRegex(RuntimeError, error):
                            ota.switch_stock(*args, stack_window=0x2EB)
                        verify.assert_not_called()
                        self.assertFalse((target.out / "stock-switch.json").exists())
                    else:
                        self.assertEqual(ota.switch_stock(*args, stack_window=0x2EB), ({"slot": 0}, 2))
                        self.assertEqual(calls, ["settle", "mos", "digest"])
                        verify.assert_called_once_with(target, 0, b"table", b"app")
                        receipt = runner.bench_process.read(target.out / "stock-switch.json")
                        self.assertEqual((receipt["stack_sample_used"], receipt["stack_sample_intact"]), (16, 731))

    def test_snapshot_binds_exact_image_geometry_slot_and_challenge(self):
        image = b"image"
        digest = sha256(image).hexdigest()
        answer = snapshot(image)
        self.assertEqual(status.verify_snapshot(answer, 7, None, len(image), digest)["slot"], 1)
        changed = (
            snapshot(image, challenge=6), snapshot(image, configured=0),
            snapshot(image, address=0x10000), snapshot(image, length=4),
            answer[:20] + bytes(4) + answer[24:], answer[:12] + bytes(8) + answer[20:],
        )
        for data in changed:
            with self.subTest(data=data), self.assertRaisesRegex(RuntimeError, "does not match"):
                status.verify_snapshot(data, 7, 1, len(image), digest)
        with self.assertRaisesRegex(RuntimeError, "SHA-256 differs"):
            status.verify_snapshot(snapshot(b"wrong"), 7, 1, len(image), digest)
        with self.assertRaisesRegex(RuntimeError, "selected slot"):
            status.verify_snapshot(answer, 7, 0, len(image), digest)

    def test_wait_skips_old_operation_and_requires_complete_packet(self):
        def record(operation, body):
            return {"record": (b"OF\x01\x01" + operation.to_bytes(8, "little") + body).hex()}
        target = MagicMock()
        target.get.side_effect = [record(1, b"12345678"), record(2, b"ABCDEFGH")]
        with patch.object(status.time, "sleep"):
            self.assertEqual(status.read_status(target, 2, 1, 1), b"ABCDEFGH")
        with self.assertRaisesRegex(RuntimeError, "Invalid P4"):
            status.decode_record(record(2, b"ab"))

    def test_bad_input_crc_never_confirms_or_starts_write(self):
        target = MagicMock()
        begin = MagicMock()
        with (patch.object(status, "load_tool", return_value=nullcontext()),
              patch.object(status, "read_status", return_value=struct.pack("<II", 3, 0)),
              patch.object(status.subprocess, "run") as keys):
            with self.assertRaisesRegex(RuntimeError, "pinned SD input"):
                status.structured_flash(target, "/proof.bin", "vdp", "/candidate.bin", b"new", begin)
        begin.assert_not_called()
        keys.assert_not_called()

    def test_vdp_terminal_wait_includes_transmission_before_moslet_deadline(self):
        target = MagicMock()
        observe = MagicMock()
        terminal = b"\x00\x00\x01\x01"
        wire = (b"OF\x01\x02" + (1).to_bytes(8, "little") + terminal).hex()
        target.get.side_effect = [{"record": ""}, {"record": wire}]
        with (patch.object(status.time, "monotonic", side_effect=[0, 1, 235]),
              patch.object(status.time, "sleep")):
            self.assertEqual(status.read_status(target, 1, 2, status.VDP_RESULT_SECONDS,
                                                observe=observe), terminal)
        self.assertEqual(observe.call_count, 2)

    def test_structured_vdp_captures_console_and_records_explicit_failure(self):
        image = b"candidate"
        with TemporaryDirectory() as folder:
            target = MagicMock()
            target.out = Path(folder)
            target.keyboard.return_value = {"boot": 1}
            observer = MagicMock()
            replies = [struct.pack("<II", len(image), crc32(image)), struct.pack("<HBB", 7, 255, 0)]
            with (patch.object(status, "load_tool", return_value=nullcontext(observer)) as load,
                  patch.object(status.secrets, "randbelow", return_value=0),
                  patch.object(status, "read_status", side_effect=replies) as p4,
                  patch.object(status.subprocess, "run") as keys):
                with self.assertRaisesRegex(RuntimeError, "slot selection and reboot intent"):
                    status.structured_flash(target, "/proof.bin", "vdp", "/candidate.bin", image, MagicMock())
                load.assert_called_once_with(target, "/proof.bin", "flash-status-tool",
                                             keep_console=True, keep_mirror=True)
                p4.assert_called_with(target, 1, 2, status.VDP_RESULT_SECONDS,
                                      observe=observer.discard_buffered_input)
                keys.assert_called_once()
            self.assertIn('"receiver_error": 7', (target.out / "flash-status-terminal.json").read_text())

    def test_mos_compares_written_crc_and_journals_before_reset(self):
        image = bytes(0x20000)
        expected = crc32(image)
        cases = {"success": (len(image), expected, 0), "bad crc": (len(image), expected ^ 1, 0),
                 "write failure": (len(image), expected, 2), "wrong extent": (len(image) - 1, expected, 0)}
        for case, (extent, actual, error) in cases.items():
            with self.subTest(case=case), TemporaryDirectory() as folder:
                target = MagicMock()
                target.out = Path(folder)
                target.keyboard.return_value = {"boot": 1}
                begin = MagicMock()
                reader = MagicMock(in_waiting=0)
                reader.read.side_effect = [b"noise\r\nFLASHMOS1 0000000000000001 ",
                                           f"{extent:08x} {actual:08x} {error:02x}\r\n".encode()]
                transcript = BytesIO()
                observer = status.Observer(reader, transcript, MagicMock())

                @contextmanager
                def console_capture():
                    with transcript:
                        yield observer

                with (patch.object(status, "load_tool", return_value=console_capture()) as load,
                      patch.object(status.secrets, "randbelow", return_value=0),
                      patch.object(status, "read_status",
                                   return_value=struct.pack("<II", len(image), expected)) as p4,
                      patch.object(status.subprocess, "run"), patch.object(status, "wait_boot", return_value={}),
                      patch.object(status, "pulse") as reset):
                    if case != "success":
                        with self.assertRaisesRegex(RuntimeError, "written MOS ROM CRC"):
                            status.flash_mos(target, "/proof.bin", "/rom.bin", image, begin)
                        reset.assert_not_called()
                    else:
                        def reset_after_journal(config):
                            self.assertTrue((target.out / "write-verified.json").is_file())
                            self.assertTrue(transcript.closed)
                        reset.side_effect = reset_after_journal
                        self.assertTrue(status.flash_mos(target, "/proof.bin", "/rom.bin", image, begin).is_file())
                        reset.assert_called_once()
                    load.assert_called_once_with(target, "/proof.bin", "flash-status-tool",
                                                 keep_console=True, keep_mirror=False)
                    p4.assert_called_once_with(target, 1, 3, 25)
                    self.assertTrue((target.out / "flash-status-terminal.json").exists())
                    begin.assert_called_once()

    def test_mos_drops_stale_partial_and_duplicate_console_receipts(self):
        stale = b"FLASHMOS1 0000000000000001 00020000 12345678 00\r\n"
        fresh = b"FLASHMOS1 0000000000000002 00020000 12345678 00\r\n"
        self.assertIsNone(status.mos_result(stale + fresh[:-1], 2))
        self.assertEqual(status.mos_result(stale + fresh, 2), (0x20000, 0x12345678, 0))
        with self.assertRaisesRegex(RuntimeError, "Duplicate"):
            status.mos_result(fresh + fresh, 2)

    def test_mos_missing_console_receipt_never_resets(self):
        image = bytes(0x20000)
        with TemporaryDirectory() as folder:
            target = MagicMock()
            target.out = Path(folder)
            target.keyboard.return_value = {"boot": 1}
            observer = MagicMock()
            observer.receive.side_effect = TimeoutError("Missing receipt")
            with (patch.object(status, "load_tool", return_value=nullcontext(observer)),
                  patch.object(status, "read_status", return_value=struct.pack("<II", len(image), crc32(image))),
                  patch.object(status.subprocess, "run"), patch.object(status, "pulse") as reset):
                with self.assertRaisesRegex(TimeoutError, "Missing receipt"):
                    status.flash_mos(target, "/proof.bin", "/rom.bin", image, MagicMock())
                reset.assert_not_called()
            self.assertFalse((target.out / "write-verified.json").exists())

    def test_runtime_verify_has_no_rom_session_or_implicit_usb_fallback(self):
        with TemporaryDirectory() as folder:
            target = MagicMock()
            target.out = Path(folder)
            target.keyboard.return_value = {"boot": 2}
            target.offboard = {"verification_sha256": "pinned"}
            target.firmware_proof = {"tool_sd": "/proof.bin", "runtime": ["candidate"]}
            spec = {"candidate_app": {"bytes": 4, "sha256": sha256(b"test").hexdigest()},
                    "candidate_slot": 1}
            proof = {"slot": 1, "verification_method": status.METHOD}
            with (patch.object(ota, "invoke_flash", return_value=1),
                  patch.object(ota, "reboot_pair"), patch.object(ota, "mos_witness"),
                  patch.object(status, "runtime_proof", return_value=proof) as runtime,
                  patch.object(ota, "app_digest") as usb, patch.object(ota, "pulse") as pulse):
                self.assertEqual(ota.replace(target, spec, "candidate", b"test", b"table", MagicMock()),
                                 (proof, 2))
                runtime.side_effect = TimeoutError("runtime")
                (target.out / "updater.json").unlink()
                with self.assertRaisesRegex(TimeoutError, "runtime"):
                    ota.replace(target, spec, "candidate", b"test", b"table", MagicMock())
                usb.assert_not_called()
                pulse.assert_not_called()

    def test_approved_legacy_rollback_uses_structured_update_and_one_compact_proof(self):
        with TemporaryDirectory() as folder:
            target = MagicMock()
            target.out = Path(folder)
            target.offboard = None
            target.firmware_proof = {"tool_sd": "/proof.bin", "runtime": ["candidate"],
                                     "vdp_status": ["restore"], "compact_rollback": True}
            spec = {"restore_app": {}, "restore_slot": 0}
            proof = {"slot": 0, "verification_method": ota.FLASH_DIGEST_METHOD}
            with (patch.object(ota, "check_updater"), patch.object(ota, "cached_app", return_value="/restore.bin"),
                  patch.object(ota, "invoke_flash") as stock, patch.object(ota, "reboot_pair"),
                  patch.object(ota, "mos_witness"), patch.object(ota.time, "sleep"),
                  patch.object(status, "structured_flash", return_value=(1, 0)) as structured,
                  patch.object(status, "runtime_proof") as runtime, patch.object(ota, "pulse"),
                  patch.object(ota, "wait_boot", return_value={"boot": 3}),
                  patch.object(ota, "app_digest", return_value=(2, proof)) as usb):
                original = MagicMock()
                self.assertEqual(ota.replace(target, spec, "restore", b"test", b"table", original), (proof, 3))
                structured.assert_called_once_with(target, "/proof.bin", "vdp", "/restore.bin", b"test", original)
                usb.assert_called_once_with(target, 0, b"table", b"test")
                stock.assert_not_called()
                runtime.assert_not_called()
