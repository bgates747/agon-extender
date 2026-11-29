"""Project-local inventory and reconciliation for managed Olimex SD inputs."""

import argparse
from collections import Counter
from contextlib import contextmanager
import fcntl
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import tempfile

from bench_process import read, record
from sdcard import Client, path_payload


MARKER = ".olimex-card"
JOURNAL_SUFFIXES = (".p17part", ".p17meta", ".p17bak")
HASH = re.compile(r"[0-9a-f]{64}")
SAFE_PATH = re.compile(r"/[A-Za-z0-9_./-]+")


def digest(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def path_under(path, root):
    if (not SAFE_PATH.fullmatch(path) or path != str(PurePosixPath(path))
            or not path.startswith(root + "/") or len(path) > 112
            or any(suffix in path.lower() for suffix in JOURNAL_SUFFIXES)
            or PurePosixPath(path).name.lower() in (MARKER, "sdserve.bin")):
        raise ValueError(f"Invalid managed SD path: {path}")
    return Client.operation_path(path)


def pins_for(paths, root):
    pins = {}
    folded = set()
    for path, pin in sorted(paths.items()):
        path_under(path, root)
        if path.lower() in folded:
            raise ValueError(f"Case-insensitive SD path collision: {path}")
        folded.add(path.lower())
        size, checksum = pin["bytes"], pin["sha256"]
        if type(size) is not int or not 0 <= size <= 0xffffffff or not HASH.fullmatch(checksum):
            raise ValueError(f"Invalid managed file pin: {path}")
        pins[path] = {"bytes": size, "sha256": checksum}
    for path in folded:
        if any(str(parent) in folded for parent in PurePosixPath(path).parents):
            raise ValueError(f"File and directory path collision: {path}")
    return pins


class Inventory:
    def __init__(self, spec):
        if set(spec) != {"root", "card_id", "receipt"}:
            raise ValueError("Incremental staging requires root, card_id and receipt")
        self.root = Client.operation_path(spec["root"])
        if not SAFE_PATH.fullmatch(self.root) or not self.root.startswith("/test/"):
            raise ValueError("Managed root must be a project-owned directory under /test/")
        self.card_id = spec["card_id"]
        if not re.fullmatch(r"[0-9a-f]{32}", self.card_id):
            raise ValueError("card_id must be 32 lowercase hexadecimal digits")
        self.path = Path(spec["receipt"])
        if not self.path.is_absolute():
            raise ValueError("Use an absolute project-local receipt path")
        self.path = self.path.resolve()

    @property
    def marker(self):
        return self.root + "/" + MARKER

    @property
    def marker_bytes(self):
        return (self.card_id + "\n").encode("ascii")

    @contextmanager
    def lock(self):
        with self.path.with_suffix(self.path.suffix + ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield

    def load(self):
        state = read(self.path)
        if ((state["schema"], state["root"], state["card_id"]) != (1, self.root, self.card_id)
                or type(state["revision"]) is not int or state["revision"] < 0):
            raise ValueError("Receipt schema, card, root or revision differs")
        state["files"] = pins_for(state["files"], self.root)
        return state

    def save(self, state):
        state["revision"] += 1
        with tempfile.NamedTemporaryFile(mode="w", dir=self.path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(state, stream, sort_keys=True, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        try:
            temporary.replace(self.path)
            fd = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            temporary.unlink(missing_ok=True)

    def apply(self, state, op):
        require_snapshot(state, op)
        path, action = op["path"], op["action"]
        if action == "rename":
            del state["files"][op["source"]]
        if action == "delete":
            del state["files"][path]
        else:
            state["files"][path] = op["pin"]
        state["pending"] = None
        self.save(state)


def require_snapshot(state, op):
    path = op["source"] if op["action"] == "rename" else op["path"]
    if state["files"].get(path) != op.get("before"):
        raise RuntimeError(f"Inventory changed at {path}")
    if op["action"] == "rename" and op["path"] in state["files"]:
        raise RuntimeError(f"Rename target entered the inventory: {op['path']}")


def check_reserved(state, desired, reserved):
    managed = [PurePosixPath(path.lower()) for path in {*state["files"], *desired}]
    for remote in reserved:
        path = PurePosixPath(remote.lower())
        if any(path == item or path in item.parents or item in path.parents for item in managed):
            raise RuntimeError(f"Managed inputs conflict with a result or bench support file: {remote}")


def plan_for(state, desired, manifest):
    current = state["files"]
    spelling = {path.lower(): path for path in current}
    for path in desired:
        if path.lower() in spelling and spelling[path.lower()] != path:
            raise ValueError(f"Case-only change requires explicit offboard reconciliation: {path}")
    gone = {path: current[path] for path in current.keys() - desired.keys()}
    added = {path: desired[path] for path in desired.keys() - current.keys()}
    key = lambda pin: (pin["bytes"], pin["sha256"])
    old, new = Counter(map(key, gone.values())), Counter(map(key, added.values()))
    rename_sources = {key(pin): path for path, pin in gone.items() if old[key(pin)] == 1}
    renames, uploads, reuses = [], [], []
    for path, pin in desired.items():
        before = current.get(path)
        if before == pin:
            reuses.append({"action": "reuse", "path": path, "pin": pin})
        elif path in added and key(pin) in rename_sources and new[key(pin)] == 1:
            source = rename_sources[key(pin)]
            renames.append({"action": "rename", "path": path, "source": source,
                            "pin": pin, "before": gone.pop(source)})
        else:
            uploads.append({"action": "upload", "path": path, "pin": pin, "before": before})
    deletes = [{"action": "delete", "path": path, "before": pin}
               for path, pin in sorted(gone.items())]
    return {"manifest_sha256": manifest, "receipt_revision": state["revision"],
            "pending": state["pending"], "payload_bytes": sum(op["pin"]["bytes"] for op in uploads),
            "operations": [*reuses, *renames, *uploads, *deletes]}


def check_entry(stat, path, pin):
    entry = stat(path)
    if pin is None:
        if entry is not None:
            raise RuntimeError(f"Unmanaged destination or occupied path: {path}")
    elif entry is None or entry[0] != pin["bytes"] or entry[1] & 16:
        raise RuntimeError(f"Managed SD file differs from its receipt: {path}")


def check_journal(stat, path):
    for suffix in JOURNAL_SUFFIXES:
        check_entry(stat, path + suffix, None)


def check_plan(stat, plan):
    for op in plan["operations"]:
        path = op["path"]
        if op["action"] == "reuse":
            check_entry(stat, path, op["pin"])
        elif op["action"] == "rename":
            check_entry(stat, op["source"], op["before"])
            check_entry(stat, path, None)
            check_journal(stat, op["source"])
            check_journal(stat, path)
        else:
            check_entry(stat, path, op["before"])
            check_journal(stat, path)


def begin(inventory, state, op, proof, plan_sha):
    if state["pending"] is not None:
        raise RuntimeError("Another managed SD operation is pending")
    require_snapshot(state, op)
    state["pending"] = {"operation": op, "proof": str(proof.resolve()), "plan_sha256": plan_sha}
    inventory.save(state)


def finish(inventory, state, client, stat):
    pending = state["pending"]
    op = pending["operation"]
    path = op["path"]
    proof_path = Path(pending["proof"])
    proof = read(proof_path) if proof_path.is_file() else {}
    expected = proof
    if op["action"] == "upload":
        pin = op["pin"]
        expected = proof.get("incremental") if (
            proof.get("target") == path and proof.get("bytes") == pin["bytes"]
            and proof.get("source_sha256") == pin["sha256"] and proof.get("activated") is True
            and proof.get("payload_carrier") == "uart") else None
    if expected != pending:
        raise RuntimeError(f"Uncertain managed SD operation for {path}. Reconcile offboard before staging.")
    if op["action"] == "rename":
        check_entry(stat, op["source"], None)
    check_entry(stat, path, op.get("pin"))
    if op["action"] == "upload":
        for suffix in JOURNAL_SUFFIXES[:2]:
            check_entry(stat, path + suffix, None)
        backup = stat(path + ".p17bak")
        if backup is not None:
            if op["before"] is None:
                raise RuntimeError(f"Unexpected transfer backup: {path}")
            check_entry(stat, path + ".p17bak", op["before"])
            # The staged writer creates the backup. Drop it only after a
            # completed activation receipt, using the listener's recovery API.
            result = client.rpc(10, b"\x03" + path_payload(path))
            if result != b"\x01":
                raise RuntimeError(f"Unexpected installed state after retiring the backup: {path}")
            check_entry(stat, path + ".p17bak", None)
    inventory.apply(state, op)


def acknowledge(state):
    pending = state["pending"]
    record(Path(pending["proof"]), pending)


def verify_marker(inventory, data):
    if data != inventory.marker_bytes:
        raise RuntimeError(f"SD card identity differs from the project receipt: {inventory.marker}")


def offboard_file(mount, path):
    file = mount / path.lstrip("/")
    if file.resolve() != file:
        raise ValueError(f"Refusing symlink in offboard SD path: {path}")
    return file


def update_offboard(inventory, action, mount, paths):
    with inventory.lock():
        if action == "init":
            if inventory.path.exists() or paths:
                raise ValueError("Init requires a new receipt and no file paths")
            marker = offboard_file(mount, inventory.marker)
            marker.parent.mkdir(parents=True, exist_ok=True)
            # An interrupted init may leave this exact marker on the card.
            if not marker.exists():
                with marker.open("xb") as stream:
                    stream.write(inventory.marker_bytes)
                    stream.flush()
                    os.fsync(stream.fileno())
                fd = os.open(marker.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            verify_marker(inventory, marker.read_bytes())
            inventory.save({"schema": 1, "root": inventory.root, "card_id": inventory.card_id,
                            "revision": 0, "files": {}, "pending": None})
            return
        state = inventory.load()
        selected = {path_under(path, inventory.root) for path in paths}
        if not selected:
            raise ValueError("Name the affected managed paths explicitly")
        if state["pending"]:
            op = state["pending"]["operation"]
            affected = {op["path"], op.get("source", op["path"])}
            if action != "import" or not affected <= selected:
                raise RuntimeError("Import all paths in the pending operation from the mounted card")
        if action == "import":
            verify_marker(inventory, offboard_file(mount, inventory.marker).read_bytes())
        for path in selected:
            if action == "invalidate":
                state["files"].pop(path, None)
                continue
            for suffix in JOURNAL_SUFFIXES:
                if offboard_file(mount, path + suffix).exists():
                    raise RuntimeError(f"Reconcile transfer journal before importing: {path}")
            file = offboard_file(mount, path)
            if not file.exists():
                state["files"].pop(path, None)
            elif not file.is_file():
                raise ValueError(f"Expected a regular SD file: {path}")
            else:
                with file.open("rb") as stream:
                    checksum = file_digest(stream, "sha256").hexdigest()
                state["files"][path] = {"bytes": file.stat().st_size, "sha256": checksum}
        state["files"] = pins_for(state["files"], inventory.root)
        state["pending"] = None
        inventory.save(state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init", "import", "invalidate"))
    parser.add_argument("--job", type=Path, required=True)
    parser.add_argument("--mount", type=Path, help="Mounted AGONEX card for init/import")
    parser.add_argument("paths", nargs="*")
    args = parser.parse_intermixed_args()
    if args.action in ("init", "import") and not args.mount:
        parser.error("Init and import require --mount")
    mount = args.mount.resolve(strict=True) if args.mount else None
    if mount and not mount.is_mount():
        parser.error("--mount must be the mounted SD filesystem root")
    update_offboard(Inventory(read(args.job)["incremental_stage"]), args.action, mount, args.paths)


if __name__ == "__main__":
    main()
