"""Exercise the actual joined-worker and wake-up records with host-only doubles."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench_process as process
import olimex_batch as batch

OPERATOR = "12345678-1234-1234-1234-123456789abc"
FIXTURE = ("stage", "install-mainboard", "run-fuji", "run-rally", "restore-mainboard", "handback")
CHECKOUT = str(batch.bench.ROOT)


class BatchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.args = argparse.Namespace(
            job=self.root / "job.json", config=self.root / "config.json", out=self.root / "evidence",
            operator=OPERATOR, pause_after=None, phase=None, resume_from=None, close_series=False,
            enter_cwd=False, offboard_stage=None, replace_unverified_mainboard=False, reuse_stage=None)
        self.kit = {"firmware": {"mainboard": {}},
                    "fixtures": [{"id": "fuji"}, {"id": "rally"}],
                    "preserve": {batch.bench.SD_LISTENER: "fake"}}
        self.args.job.write_text(json.dumps(self.kit))
        self.args.sha256 = sha256(self.args.job.read_bytes()).hexdigest()
        self.config = {key: str(self.root / key) for key in
                       ("inventory", "reset_config", "report_lease_state")}
        self.args.config.write_text(json.dumps(self.config))
        Path(self.config["reset_config"]).write_text("{}")
        Path(self.config["report_lease_state"]).write_text(json.dumps({"active": OPERATOR}))
        self.installed("production", 1)
        self.phases = []
        self.sends = []
        self.fault = None
        self.send_fault = None
        self.use_close_worker = False
        self.real_run = subprocess.run
        control = patch.object(batch.subprocess, "run", side_effect=self.dispatch)
        control.start()
        self.addCleanup(control.stop)

    def installed(self, version, slot):
        Path(self.config["inventory"]).write_text(json.dumps({
            "components": {"native_vdp_sha256": version},
            "native_vdp": {"slot": slot, "verification_receipt": version + ".json"},
            "pending_operation": None,
        }))

    def dispatch(self, argv, **options):
        if "pi_chat.py" in argv[1]:
            folder = sorted(self.args.out.glob("batch/[0-9][0-9][0-9][0-9]"))[-1]
            self.assertTrue((folder / "terminal.json").is_file())
            self.sends.append((argv, options["input"]))
            if self.send_fault == "timeout":
                raise subprocess.TimeoutExpired(argv, 45)
            receipt = {"phase": "accepted", "delivery_id": argv[argv.index("--delivery-id") + 1],
                       "target": OPERATOR}
            if self.send_fault == "mismatch":
                receipt["target"] = "different chat"
            return subprocess.CompletedProcess(argv, int(self.send_fault == "failed"), json.dumps(receipt), "")
        if argv[0] == "git":
            self.assertIn(CHECKOUT, argv)
            return self.real_run(argv, **options)
        if argv[1] != str(Path(batch.bench.__file__)):
            return self.real_run(argv, **options)
        phase = argv[-3]
        if phase == "preflight":
            return subprocess.CompletedProcess(argv, 0, "\n".join(FIXTURE) + "\n", "")
        self.phases.append(phase)
        if phase == "install-mainboard":
            self.installed("candidate", 0)
        if phase == "restore-mainboard":
            self.installed("production", 1)
        folder = self.args.out / phase
        worker = batch.bench.child_argv(self.args, phase)
        if self.fault == (phase, "interrupted"):
            raise KeyboardInterrupt
        if self.fault == (phase, "timeout"):
            result = process.run([sys.executable, "-c", "import time; time.sleep(30)"], folder,
                                 0.05, grace=0.1, owner=OPERATOR, lease=f"chat:{OPERATOR}",
                                 phase=phase, next_action="Inspect.")
            return subprocess.CompletedProcess(argv, result)
        if self.fault == (phase, "exit"):
            return subprocess.CompletedProcess(argv, 7)
        # Produce real joined process journals, then attach the argv and
        # binding that the double stands in for.
        result = process.run([sys.executable, "-c", "pass"], folder, 5,
                             owner=OPERATOR, lease=f"chat:{OPERATOR}", phase=phase,
                             next_action="Inspect.")
        for name in ("supervisor-started.json", "child-started.json"):
            path = folder / name
            path.write_text(json.dumps({**process.read(path), "argv": worker}))
        if self.use_close_worker and phase in FIXTURE[-2:]:
            bench = batch.bench
            with (patch.object(sys, "argv", worker[1:]),
                  patch.object(bench, "preflight", return_value=list(FIXTURE)),
                  patch.object(bench, "runtime_preflight"),
                  patch.object(bench, "require_commissioned_policy"),
                  patch.object(bench, "commissioned_sd_tool"),
                  patch.object(bench, "report_base"),
                  patch.object(bench, "Bench") as target):
                self.assertEqual(bench.main(), 0)
                target.return_value.perform.assert_called_once_with(phase)
        else:
            process.record(folder / "operation-binding.json",
                           batch.bench.operation_binding(self.args, self.config))
        if self.fault == (phase, "unjoined"):
            path = folder / "child-terminal.json"
            path.write_text(json.dumps({**process.read(path), "group_terminal": False}))
        if self.fault == (phase, "receipt"):
            (folder / "complete.json").unlink()
        return subprocess.CompletedProcess(argv, result)

    def at(self, index, name):
        return self.args.out / "batch" / f"{index:04d}" / name

    def pause(self, phase, *, index=1):
        self.args.pause_after = phase
        self.assertEqual(batch.run(self.args), 0)
        self.args.resume_from = self.at(index, "pause.json")
        return process.read(self.args.resume_from)

    def test_default_full_batch_and_single_wake(self):
        self.assertEqual(batch.run(self.args), 0)
        self.assertEqual(self.phases, list(FIXTURE))
        self.assertEqual(len(self.sends), 1)
        self.assertIn("--resume", self.sends[0][0])
        self.assertIn("completed through handback", self.sends[0][1])
        self.assertIn("authorized handback and check-in", self.sends[0][1])
        self.assertFalse(self.at(1, "pause.json").exists())

    def test_first_middle_last_repeat_and_explicit_close(self):
        self.use_close_worker = True
        self.assertEqual(self.pause("stage")["completed"], ["stage"])
        receipt = self.pause("run-fuji", index=2)
        self.assertIn("paused after run-fuji", self.sends[-1][1])
        self.assertIn("wait for Smith", self.sends[-1][1])
        self.assertEqual(receipt["firmware"]["images"]["native_vdp"]["slot"], 0)
        self.assertEqual(self.phases, list(FIXTURE[:3]))
        self.args.phase = ["attempt-run-fuji-01"]
        self.pause("attempt-run-fuji-01", index=3)
        self.assertEqual(self.phases, [*FIXTURE[:3], "attempt-run-fuji-01"])
        self.args.phase = None
        self.args.close_series = True
        self.pause("restore-mainboard", index=4)
        self.assertEqual(process.read(self.args.resume_from)["remaining"], ["handback"])
        self.pause("handback", index=5)
        self.assertEqual(self.phases, [*FIXTURE[:3], "attempt-run-fuji-01", *FIXTURE[-2:]])
        self.assertEqual(len(self.sends), 5)
        self.assertEqual(Path(self.config["report_lease_state"]).read_text(), json.dumps({"active": OPERATOR}))

    def test_restore_and_handback_as_selected_boundaries(self):
        self.pause("restore-mainboard")
        self.assertEqual(self.phases, list(FIXTURE[:-1]))
        self.pause("handback", index=2)
        self.assertEqual(self.phases, list(FIXTURE))
        self.assertEqual(len(self.sends), 2)

    def test_invalid_plan_issues_no_phase_or_wake(self):
        self.args.pause_after = "run"
        with self.assertRaisesRegex(ValueError, "absent"):
            batch.run(self.args, preflight=True)
        self.args.pause_after = "run-rally"
        self.args.phase = ["stage", "install-mainboard", "run-rally"]
        with self.assertRaisesRegex(ValueError, "needs the completed run-fuji"):
            batch.run(self.args, preflight=True)
        self.assertEqual(self.phases, [])
        self.assertEqual(self.sends, [])
        self.assertFalse(self.args.out.exists())

    def test_earlier_phase_timeout_stops_and_wakes(self):
        self.args.pause_after = "run-fuji"
        self.fault = ("stage", "timeout")
        self.assertEqual(batch.run(self.args), 1)
        self.assertTrue(process.read(self.args.out / "stage/child-terminal.json")["timed_out"])
        self.assertEqual(self.phases, ["stage"])
        self.assertIn("blocked at stage", self.sends[0][1])
        self.assertFalse(self.at(1, "pause.json").exists())

    def test_selector_failure_stops_and_wakes(self):
        self.args.pause_after = "run-fuji"
        self.fault = ("run-fuji", "exit")
        self.assertEqual(batch.run(self.args), 1)
        self.assertEqual(self.phases, list(FIXTURE[:3]))
        self.assertIn("blocked at run-fuji", self.sends[0][1])
        self.assertFalse(self.at(1, "pause.json").exists())

    def test_default_failure_still_stops_and_wakes(self):
        self.fault = ("run-rally", "exit")
        self.assertEqual(batch.run(self.args), 1)
        self.assertEqual(self.phases, list(FIXTURE[:-2]))
        self.assertIn("blocked at run-rally", self.sends[0][1])

    def test_reported_success_with_unjoined_child_stops(self):
        self.args.pause_after = "stage"
        self.fault = ("stage", "unjoined")
        self.assertEqual(batch.run(self.args), 1)
        self.assertIn("not joined", process.read(self.at(1, "terminal.json"))["reason"])
        self.assertFalse(self.at(1, "pause.json").exists())

    def test_missing_receipt_stops_and_wakes(self):
        self.args.pause_after = "stage"
        self.fault = ("stage", "receipt")
        self.assertEqual(batch.run(self.args), 1)
        self.assertIn("complete.json", process.read(self.at(1, "terminal.json"))["reason"])
        self.assertEqual(len(self.sends), 1)

    def test_failed_delivery_reuses_identity_without_dispatching_again(self):
        self.args.pause_after = "stage"
        self.send_fault = "timeout"
        self.assertEqual(batch.run(self.args), 2)
        folder = self.at(1, "terminal.json").parent
        terminal = process.read(folder / "terminal.json")
        launch = process.read(folder / "launch.json")
        self.send_fault = "failed"
        self.assertFalse(batch.wake(folder, launch, terminal))
        self.send_fault = None
        self.assertTrue(batch.wake(folder, launch, terminal))
        self.assertTrue(batch.wake(folder, launch, terminal))
        self.assertEqual(len(self.sends), 3)
        self.assertEqual(self.sends, [self.sends[0]] * 3)
        self.assertEqual(self.phases, ["stage"])

    def test_wrong_sender_receipt_is_unconfirmed(self):
        self.args.pause_after = "stage"
        self.send_fault = "mismatch"
        self.assertEqual(batch.run(self.args), 2)
        self.assertEqual(process.read(self.at(1, "notification-0001.json"))["state"], "unconfirmed")

    def test_interrupted_or_duplicate_launch_cannot_replay(self):
        self.args.pause_after = "run-fuji"
        self.fault = ("install-mainboard", "interrupted")
        with self.assertRaises(KeyboardInterrupt):
            batch.run(self.args)
        self.assertFalse(self.at(1, "terminal.json").exists())
        with self.assertRaisesRegex(RuntimeError, "Launch already recorded"):
            batch.run(self.args)
        self.assertEqual(self.phases, list(FIXTURE[:2]))
        self.assertEqual(self.sends, [])

    def test_superseded_checkpoint_cannot_launch_again(self):
        self.pause("stage")
        old = self.args.resume_from
        self.pause("run-fuji", index=2)
        self.args.resume_from = old
        # Firmware changed because segment two installed the candidate.
        with self.assertRaisesRegex(RuntimeError, "changed|already recorded"):
            batch.run(self.args)
        self.assertEqual(self.phases, list(FIXTURE[:3]))

    def test_changed_custody_rejects_same_operator_after_new_grant(self):
        self.pause("stage")
        grant = Path(self.config["report_lease_state"])
        grant.write_text(json.dumps({"active": OPERATOR, "grant": 2}))
        with self.assertRaisesRegex(RuntimeError, "custody"):
            batch.run(self.args)
        self.assertEqual(self.phases, ["stage"])

    def test_changed_firmware_rejects_resume(self):
        self.pause("install-mainboard")
        self.installed("changed", 1)
        with self.assertRaisesRegex(RuntimeError, "firmware inventory changed"):
            batch.run(self.args)
        self.assertEqual(self.phases, list(FIXTURE[:2]))


if __name__ == "__main__":
    unittest.main()
