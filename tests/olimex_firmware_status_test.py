"""Offline proof and failure boundaries for the EMOS/P4 firmware relay."""
from hashlib import sha256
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


def snapshot(image, *, challenge=7, running=1, configured=1, address=0x150000, length=None):
    return (struct.pack("<BBBBQQ8I", 1, 1, running, configured, challenge, 24,
                        *status.GEOMETRY, address, 0, len(image) if length is None else length)
            + sha256(image).digest())


class FirmwareStatus(TestCase):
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
        with (patch.object(status, "load_tool"),
              patch.object(status, "read_status", return_value=struct.pack("<II", 3, 0)),
              patch.object(status.subprocess, "run") as keys):
            with self.assertRaisesRegex(RuntimeError, "pinned SD input"):
                status.structured_flash(target, "/proof.bin", "vdp", "/candidate.bin", b"new", begin)
        begin.assert_not_called()
        keys.assert_not_called()

    def test_mos_compares_written_crc_and_journals_before_reset(self):
        image = bytes(0x20000)
        expected = crc32(image)
        for wrong in (False, True):
            with self.subTest(wrong=wrong), TemporaryDirectory() as folder:
                target = MagicMock()
                target.out = Path(folder)
                target.keyboard.return_value = {"boot": 1}
                begin = MagicMock()
                replies = [struct.pack("<II", len(image), expected),
                           struct.pack("<IIB", len(image), expected ^ wrong, 0)]
                with (patch.object(status, "load_tool"), patch.object(status, "read_status", side_effect=replies),
                      patch.object(status.subprocess, "run"), patch.object(status, "wait_boot", return_value={}),
                      patch.object(status, "pulse") as reset):
                    if wrong:
                        with self.assertRaisesRegex(RuntimeError, "written MOS ROM CRC"):
                            status.flash_mos(target, "/proof.bin", "/rom.bin", image, begin)
                        reset.assert_not_called()
                    else:
                        def reset_after_journal(config):
                            self.assertTrue((target.out / "write-verified.json").is_file())
                        reset.side_effect = reset_after_journal
                        self.assertTrue(status.flash_mos(target, "/proof.bin", "/rom.bin", image, begin).is_file())
                        reset.assert_called_once()
                    self.assertTrue((target.out / "flash-status-terminal.json").exists())
                    begin.assert_called_once()

    def test_runtime_verify_has_no_rom_session_or_implicit_usb_fallback(self):
        with TemporaryDirectory() as folder:
            target = MagicMock()
            target.out = Path(folder)
            target.keyboard.return_value = {"boot": 2}
            target.offboard = {"verification_sha256": "pinned"}
            target.firmware_proof = {"tool_sd": "/proof.bin", "runtime": ["candidate"]}
            spec = {"candidate_app": {}, "candidate_slot": 1}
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
