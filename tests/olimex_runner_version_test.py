"""Offline tests for job provenance, compatibility and local regeneration."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import olimex_batch as batch
import olimex_bench as bench


REVISION = "a" * 40
CURRENT = {"contract": bench.RUNNER_CONTRACT, "revision": REVISION}


class RunnerVersions(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "template.json"
        self.output = self.root / "job.json"
        self.device_evidence = self.root / "device"
        artifact = self.root / "test.bin"
        artifact.write_bytes(b"program")
        self.kit = {
            "schema": 3, "namespace": "version-test", "firmware": {}, "transfer": "uart",
            "preserve": dict.fromkeys(bench.PRESERVED, "e" * 64),
            "fixture": {
                "agon": {"path": str(artifact), "bytes": 7, "sha256": sha256(b"program").hexdigest()},
                "sd_program": "/test/demo/test.bin", "sd_result": "/test/demo/result.txt",
                "address": "040000", "seconds": 10, "success": "PASS", "failure": "FAIL",
            },
        }

    def create_source(self):
        self.source.write_text(json.dumps(self.kit))
        return sha256(self.source.read_bytes()).hexdigest()

    def prepare(self):
        argv = ["olimex_bench.py", "--job", str(self.source), "--write-job", str(self.output), "prepare-job"]
        stdout = StringIO()
        with (patch.object(sys, "argv", argv),
              patch.object(bench.olimex_operator_ready, "git", return_value=REVISION.encode()),
              patch.object(bench.olimex_operator_ready, "checkout_snapshot") as snapshot,
              redirect_stdout(stdout)):
            self.assertEqual(bench.main(), 0)
        snapshot.assert_called_once_with(REVISION)
        return json.loads(stdout.getvalue())

    def test_stale_template_regenerates_with_its_actual_producer_and_digest(self):
        self.kit["runner"] = {"contract": 0, "revision": "b" * 40}
        original = self.create_source()
        result = self.prepare()
        self.assertEqual(result["runner"], CURRENT)
        self.assertEqual(result["sha256"], sha256(self.output.read_bytes()).hexdigest())
        self.assertEqual(sha256(self.source.read_bytes()).hexdigest(), original)
        self.assertEqual(json.loads(self.output.read_text()), self.kit | {"runner": CURRENT})
        self.assertEqual(bench.preflight(json.loads(self.output.read_text())), ["stage", "run", "handback"])
        with self.assertRaises(FileExistsError):
            self.prepare()

    def test_regeneration_checks_current_standards_before_writing(self):
        self.kit["transfer"] = "parlio"
        self.create_source()
        with self.assertRaisesRegex(ValueError, "UART"):
            self.prepare()
        self.assertFalse(self.output.exists())

    def test_prepare_refuses_unpinned_checkout(self):
        self.create_source()
        with (patch.object(bench.olimex_operator_ready, "git", return_value=REVISION.encode()),
              patch.object(bench.olimex_operator_ready, "checkout_snapshot", side_effect=RuntimeError("checkout differs"))):
            with self.assertRaisesRegex(RuntimeError, "checkout differs"):
                bench.prepare_job(self.source, self.output)
        self.assertFalse(self.output.exists())

    def test_same_contract_allows_other_producer_revision(self):
        self.kit["runner"] = {**CURRENT, "revision": "b" * 40}
        self.assertEqual(bench.preflight(self.kit), ["stage", "run", "handback"])

    def test_unversioned_contract_is_rejected(self):
        with self.assertRaisesRegex(bench.RunnerVersionError, "missing generator record"):
            bench.preflight(self.kit)

    def test_unsupported_or_malformed_contract_and_revision(self):
        for contract, revision, reason in (
            (0, REVISION, "unsupported"), (999, REVISION, "unsupported"),
            (True, REVISION, "invalid"), ("1", REVISION, "invalid"),
            (None, REVISION, "invalid"), (1, "main", "invalid"), (1, None, "invalid"),
        ):
            with self.subTest(contract=contract, revision=revision):
                self.kit["runner"] = {"contract": contract, "revision": revision}
                with self.assertRaisesRegex(bench.RunnerVersionError, reason):
                    bench.preflight(self.kit)

    def test_ordinary_preflight_and_phase_reject_before_config_or_device(self):
        self.kit["runner"] = {**CURRENT, "contract": 0}
        digest = self.create_source()
        argv = ["olimex_bench.py", "--job", str(self.source), "--sha256", digest,
                "--config", str(self.root / "absent"), "--out", str(self.device_evidence)]
        with patch.object(bench.bench_process, "run") as dispatch:
            for phase in ("preflight", "stage", "worker-stage", "return-production"):
                with self.subTest(phase=phase), patch.object(sys, "argv", argv + [phase]):
                    with self.assertRaisesRegex(bench.RunnerVersionError, "Keep the reservation"):
                        bench.main()
            dispatch.assert_not_called()
        self.assertFalse(self.device_evidence.exists())

    def test_batch_preflight_and_run_reject_before_device_or_notification(self):
        digest = self.create_source()
        opts = ["--job", str(self.source), "--sha256", digest,
                "--operator", "12345678-1234-1234-1234-123456789abc",
                "--config", str(self.root / "absent"), "--out", str(self.device_evidence)]
        with patch.object(batch.subprocess, "run") as command:
            for action in ("preflight", "run"):
                with self.subTest(action=action), patch.object(sys, "argv", ["batch", action, *opts]):
                    with redirect_stderr(StringIO()) as error:
                        self.assertEqual(batch.main(), bench.RUNNER_VERSION_EXIT)
                    self.assertIn("Runner version rejected", error.getvalue())
            command.assert_not_called()
        self.assertFalse(self.device_evidence.exists())


if __name__ == "__main__":
    unittest.main()
