"""Incremental staging with an in-memory SD filesystem and real host receipts."""

from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from olimex_bench import Bench
from olimex_sd_stage import (
    Inventory, acknowledge, begin, check_plan, check_reserved, finish,
    pins_for, plan_for, update_offboard,
)


ROOT = "/test/mygame"
GAME = ROOT + "/game.bin"
ART = ROOT + "/old.art"
NEW_ART = ROOT + "/new.art"
RETIRED = ROOT + "/retired.dat"


def pin(data):
    return {"bytes": len(data), "sha256": sha256(data).hexdigest()}


class SD:
    def __init__(self, files):
        self.files = dict(files)
        self.state = {"boot": 55}
        self.url = "http://test.invalid"
        self.actions = []

    def stat(self, path):
        if path in self.files:
            return len(self.files[path]), 0

    def download(self, path, *, max_bytes):
        assert len(self.files[path]) <= max_bytes
        self.actions.append(("read-metadata", path))
        return self.files[path]

    def make_directory(self, path, *, parents):
        pass

    def move(self, source, destination):
        assert destination not in self.files
        self.actions.append(("rename", source, destination))
        self.files[destination] = self.files.pop(source)

    def remove(self, path):
        self.actions.append(("delete", path))
        del self.files[path]

    def rpc(self, command, data):
        assert command == 10 and data[0] == 3
        path = data[2:].decode()
        self.actions.append(("retire-backup", path))
        del self.files[path + ".p17bak"]
        return b"\x01"

    def put(self, label, operation, path, *, source, activate):
        assert operation == "put" and activate
        self.actions.append(("upload", path))
        if path in self.files:
            self.files[path + ".p17bak"] = self.files[path]
        self.files[path] = source.read_bytes()
        return {"id": 10, "bytes": len(self.files[path]), "payload_carrier": "uart"}


class IncrementalTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.base = Path(workspace.name)
        self.spec = {"root": ROOT, "card_id": "4" * 32, "receipt": str(self.base / "inventory.json")}
        self.inventory = Inventory(self.spec)
        self.mount = self.base / "card"
        self.mount.mkdir()
        update_offboard(self.inventory, "init", self.mount, [])
        self.state = self.inventory.load()

    def install_pins(self, files):
        self.state["files"] = {path: pin(data) for path, data in files.items()}
        self.inventory.save(self.state)

    def test_identical_asset_from_two_silos_uses_no_payload(self):
        self.install_pins({ART: b"art"})
        for silo in ("task-one", "task-two"):
            inputs = pins_for({ART: {**pin(b"art"), "path": f"{silo}/build/art"}}, ROOT)
            plan = plan_for(self.state, inputs, silo)
            self.assertEqual(plan["payload_bytes"], 0)
            self.assertEqual(plan["operations"][0]["action"], "reuse")

    def test_plan_ambiguity_and_unmanaged_collision(self):
        self.install_pins({ART: b"art", RETIRED: b"art"})
        plan = plan_for(self.state, {NEW_ART: pin(b"art")}, "manifest")
        self.assertEqual([o["action"] for o in plan["operations"]], ["upload", "delete", "delete"])
        sd = SD({ART: b"art", RETIRED: b"art", NEW_ART: b"unmanaged"})
        with self.assertRaisesRegex(RuntimeError, "Unmanaged destination"):
            check_plan(sd.stat, plan)
        self.assertEqual(sd.actions, [])

    def test_reject_unexpected_size_and_result_collision(self):
        self.install_pins({ART: b"art"})
        plan = plan_for(self.state, {ART: pin(b"art")}, "manifest")
        with self.assertRaisesRegex(RuntimeError, "differs from its receipt"):
            check_plan(SD({ART: b"edited"}).stat, plan)
        with self.assertRaisesRegex(RuntimeError, "conflict"):
            check_reserved(self.state, {}, [ART.upper()])
        with self.assertRaisesRegex(ValueError, "Invalid managed SD path"):
            pins_for({"/test/other/game": pin(b"art")}, ROOT)
        with self.assertRaisesRegex(ValueError, "collision"):
            pins_for({ART: pin(b"art"), ART[:-3] + "ART": pin(b"art")}, ROOT)

    def test_acknowledged_rename_reconciles_without_replay(self):
        self.install_pins({ART: b"art"})
        sd = SD({NEW_ART: b"art"})
        op, = plan_for(self.state, {NEW_ART: pin(b"art")}, "manifest")["operations"]
        begin(self.inventory, self.state, op, self.base / "rename.json", "plan")
        with self.assertRaisesRegex(RuntimeError, "Uncertain"):
            finish(self.inventory, self.inventory.load(), sd, sd.stat)
        acknowledge(self.state)
        reloaded = self.inventory.load()
        finish(self.inventory, reloaded, sd, sd.stat)
        self.assertEqual(self.inventory.load()["files"], {NEW_ART: pin(b"art")})
        self.assertEqual(sd.actions, [])

    def test_confirmed_upload_recovers_after_interrupted_inventory_update(self):
        self.install_pins({GAME: b"old"})
        plan = plan_for(self.state, {GAME: pin(b"new")}, "manifest")
        op, = plan["operations"]
        proof = self.base / "write-ack.json"
        begin(self.inventory, self.state, op, proof, "plan")
        from bench_process import record
        record(proof, {"incremental": self.state["pending"], "target": GAME, "bytes": 3,
                       "source_sha256": pin(b"new")["sha256"], "activated": True,
                       "payload_carrier": "uart"})
        sd = SD({GAME: b"new", GAME + ".p17bak": b"old"})
        finish(self.inventory, self.inventory.load(), sd, sd.stat)
        self.assertEqual(sd.actions, [("retire-backup", GAME)])
        self.assertEqual(self.inventory.load()["files"], {GAME: pin(b"new")})

    def test_import_reads_actual_bytes_and_rejects_wrong_card(self):
        asset = self.mount / ART[1:]
        asset.write_bytes(b"art")
        update_offboard(self.inventory, "import", self.mount, [ART])
        self.assertEqual(self.inventory.load()["files"], {ART: pin(b"art")})
        asset.write_bytes(b"ART")
        update_offboard(self.inventory, "import", self.mount, [ART])
        self.assertEqual(self.inventory.load()["files"], {ART: pin(b"ART")})
        (self.mount / self.inventory.marker[1:]).write_bytes(b"wrong")
        with self.assertRaisesRegex(RuntimeError, "identity differs"):
            update_offboard(self.inventory, "import", self.mount, [ART])
        update_offboard(self.inventory, "invalidate", None, [ART])
        self.assertEqual(self.inventory.load()["files"], {})

    def test_runner_mutates_only_managed_paths_and_second_run_is_zero_payload(self):
        old = {GAME: b"old", ART: b"art", RETIRED: b"retired"}
        self.install_pins(old)
        other = ROOT + "/my-save.bin"
        sd = SD({**old, other: b"save", self.inventory.marker: self.inventory.marker_bytes})
        wanted = {GAME: b"new", NEW_ART: b"art"}
        bench = Bench.__new__(Bench)
        bench.kit = {"incremental_stage": self.spec, "fixtures": [{
            "sd_program": GAME, "agon": pin(wanted[GAME]),
            "results": ["/test/results/fresh.bin"],
            "inputs": [{"sd_path": NEW_ART, "source": pin(wanted[NEW_ART])}],
        }]}
        bench.own = Mock()
        bench.staged_uart = sd.put

        @contextmanager
        def listener(label):
            yield sd

        @contextmanager
        def metadata(label, *, boot=None):
            if boot is not None:
                self.assertEqual(boot, sd.state["boot"])
            yield sd

        bench.uart_listener = listener
        bench.stage_metadata = metadata
        for attempt in ("first", "second"):
            bench.out = self.base / attempt
            bench.out.mkdir()
            bench.stage_uart(wanted, ["/test/results/fresh.bin"], lambda client, path: client.stat(path))
        self.assertEqual(sd.actions, [
            ("read-metadata", self.inventory.marker), ("rename", ART, NEW_ART),
            ("upload", GAME), ("retire-backup", GAME), ("delete", RETIRED),
            ("read-metadata", self.inventory.marker),
        ])
        self.assertEqual(sd.files[other], b"save")
        self.assertEqual(self.inventory.load()["files"], {p: pin(d) for p, d in wanted.items()})
