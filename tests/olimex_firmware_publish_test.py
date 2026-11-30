"""Offline tests for the SD firmware receipt publisher."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import olimex_firmware_publish as publisher


def write(path, data):
    path.write_text(json.dumps(data) + "\n")
    return path


class FirmwarePublication(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.catalog = write(self.root / "inventory.json", {"schema": 1, "images": {},
                             "tools": {"/mos/flash.bin": {"sha256": "c" * 64}}})
        self.path = "/extender/recovery/vdp/bistromathics.bin"
        self.pin = {"bytes": 100, "sha256": "a" * 64, "path": "/missing/host.bin"}
        self.receipt = self.provisioning("first", self.path, self.pin)

    def provisioning(self, name, path, pin, *, nested=False, epoch=1795827251):
        run = self.root / name
        run.mkdir()
        sd = run / "sd" if nested else run
        sd.mkdir(exist_ok=True)
        argv = ["python", "provision.py", "worker"]
        write(run / "supervisor-started.json", {"phase": "provision-vdp-cache", "argv": argv})
        write(run / "child-started.json", {"pid": 123, "pgid": 123, "argv": argv,
                                           "boot": "archived", "start": "123"})
        write(run / "child-terminal.json", {"pid": 123, "returncode": 0, "live_group_members": [],
                                            "direct_child_joined": True, "group_terminal": True})
        write(run / "complete.json", {"state": "completed", "epoch": epoch, "proof": {"child_pid": 123}})
        write(sd / "handback.json", dict.fromkeys(("working_legacy_cli", "listener_offline",
              "staged_transfer_idle", "serial_handles_free"), True))
        return write(sd / (Path(path).stem + "-verified.json"), {
            "path": path, "bytes": pin["bytes"], "sha256": pin["sha256"], "method": publisher.METHOD})

    def test_publish_and_idempotence_preserve_other_catalog_fields(self):
        self.assertEqual(publisher.publish(self.catalog, self.pin, self.receipt)["status"], "published")
        snapshot = self.catalog.read_bytes()
        result = json.loads(snapshot)
        self.assertEqual(result["tools"], {"/mos/flash.bin": {"sha256": "c" * 64}})
        entry = result["images"][self.path]
        self.assertEqual(entry["sha256"], self.pin["sha256"])
        self.assertEqual(entry["receipt_sha256"], sha256(self.receipt.read_bytes()).hexdigest())
        self.assertEqual(entry["verified_on"], "2026-11-27")
        self.assertEqual(publisher.publish(self.catalog, self.pin, self.receipt)["status"], "already-published")
        self.assertEqual(self.catalog.read_bytes(), snapshot)

    def test_concurrent_publications_keep_both_entries(self):
        path = "/extender/recovery/emos/emos-release.bin"
        pin = {"bytes": 0x20000, "sha256": "b" * 64}
        receipt = self.provisioning("emos", path, pin, nested=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(publisher.publish, self.catalog, p, r)
                       for p, r in ((self.pin, self.receipt), (pin, receipt))]
            self.assertEqual([job.result()["status"] for job in futures], ["published", "published"])
        self.assertEqual(set(json.loads(self.catalog.read_bytes())["images"]), {self.path, path})

    def test_refuse_wrong_pin_unjoined_worker_and_bad_handback(self):
        snapshot = self.catalog.read_bytes()
        with self.assertRaisesRegex(ValueError, "differs from the release"):
            publisher.publish(self.catalog, dict(self.pin, sha256="b" * 64), self.receipt)
        terminal = self.receipt.parent / "child-terminal.json"
        joined = json.loads(terminal.read_bytes())
        write(terminal, dict(joined, returncode=1))
        with self.assertRaisesRegex(ValueError, "expected wait"):
            publisher.publish(self.catalog, self.pin, self.receipt)
        write(terminal, dict(joined, direct_child_joined=False))
        with self.assertRaisesRegex(ValueError, "was not joined"):
            publisher.publish(self.catalog, self.pin, self.receipt)
        write(terminal, joined)
        write(self.receipt.parent / "handback.json", {"working_legacy_cli": False})
        with self.assertRaisesRegex(ValueError, "working MOS"):
            publisher.publish(self.catalog, self.pin, self.receipt)
        self.assertEqual(self.catalog.read_bytes(), snapshot)

    def test_refuse_conflicting_name_pin_and_older_receipt(self):
        publisher.publish(self.catalog, self.pin, self.receipt)
        snapshot = self.catalog.read_bytes()
        for name, path, pin in (("same", self.path, dict(self.pin, sha256="b" * 64)),
                                ("case", self.path.replace("bistromathics", "Bistromathics"), self.pin)):
            receipt = self.provisioning(name, path, pin)
            with self.assertRaisesRegex(ValueError, "different name or release"):
                publisher.publish(self.catalog, pin, receipt)
        old = self.provisioning("old", self.path, self.pin, epoch=1795827241)
        old.write_text(old.read_text() + "\n")
        with self.assertRaisesRegex(ValueError, "predates"):
            publisher.publish(self.catalog, self.pin, old)
        self.assertEqual(self.catalog.read_bytes(), snapshot)

    def test_interrupted_commit_keeps_original_catalog_and_can_retry(self):
        snapshot = self.catalog.read_bytes()
        with patch.object(Path, "replace", side_effect=InterruptedError), self.assertRaises(InterruptedError):
            publisher.publish(self.catalog, self.pin, self.receipt)
        self.assertEqual(self.catalog.read_bytes(), snapshot)
        self.assertEqual(publisher.publish(self.catalog, self.pin, self.receipt)["status"], "published")

    def test_refuse_unverified_path_and_missing_completion(self):
        document = json.loads(self.receipt.read_bytes())
        for cases in ({"path": "/test/copy.bin"}, {"method": "metadata-only"}):
            write(self.receipt, document | cases)
            with self.assertRaises(ValueError):
                publisher.publish(self.catalog, self.pin, self.receipt)
        write(self.receipt, document)
        (self.receipt.parent / "complete.json").unlink()
        with self.assertRaises(FileNotFoundError):
            publisher.publish(self.catalog, self.pin, self.receipt)
        self.assertEqual(json.loads(self.catalog.read_bytes())["images"], {})

    def test_historical_receipt_requires_completed_exact_get(self):
        document = json.loads(self.receipt.read_bytes())
        del document["method"]
        write(self.receipt, dict(document, payload_carrier="uart"))
        transfer = self.receipt.with_name("bistromathics-verify.json")
        result = {"bytes": 100, "size": 100, "payload_carrier": "uart", "error": 0}
        last = {"operation": "get", "delivered": True, "remote": self.path, "result": result}
        write(transfer, {"last": dict(last, result=dict(result, bytes=99))})
        with self.assertRaisesRegex(ValueError, "completed UART GET"):
            publisher.publish(self.catalog, self.pin, self.receipt)
        self.assertEqual(json.loads(self.catalog.read_bytes())["images"], {})
        write(transfer, {"last": last})
        self.assertEqual(publisher.publish(self.catalog, self.pin, self.receipt)["status"], "published")
