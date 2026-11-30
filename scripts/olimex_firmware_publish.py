#!/usr/bin/env python3
"""Publish an existing Olimex SD verification receipt from the host."""

import argparse
from datetime import datetime
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from stat import S_IMODE
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import bench_process


INVENTORY = Path(__file__).resolve().parents[1] / "production/olimex-sd-firmware.json"
METHOD = "uart-readback-byte-compare"


def release_match(pin, receipt):
    if (type(pin.get("bytes")) is not int or pin["bytes"] <= 0
            or not isinstance(pin.get("sha256"), str)
            or not re.fullmatch("[a-f0-9]{64}", pin["sha256"])):
        raise ValueError("The release pin needs a positive byte count and a lowercase SHA-256")
    if type(receipt.get("bytes")) is not int or (
            receipt["bytes"], receipt.get("sha256")) != (pin["bytes"], pin["sha256"]):
        raise ValueError("The provisioning receipt differs from the release pin")


def completed_entry(pin, receipt_file):
    receipt_file = receipt_file.resolve(strict=True)
    raw = receipt_file.read_bytes()
    receipt = json.loads(raw)
    release_match(pin, receipt)
    path = receipt["path"]
    if not re.fullmatch(r"/extender/recovery/(?:vdp|emos)/[A-Za-z0-9_.-]+\.bin", path):
        raise ValueError("Expected a named .bin under /extender/recovery/vdp or /extender/recovery/emos")
    if path.startswith("/extender/recovery/emos/") and pin["bytes"] != 0x20000:
        raise ValueError("EMOS provisioning must verify the full 128 KiB ROM")

    handback = bench_process.read(receipt_file.parent / "handback.json")
    if not all(handback.get(key) is True for key in (
            "working_legacy_cli", "listener_offline", "staged_transfer_idle", "serial_handles_free")):
        raise ValueError("Provisioning handback must show working MOS, idle transfers and free ports")
    run = receipt_file.parent
    # The combined EMOS commissioning workflow keeps the SD receipts in a subdirectory.
    if not (run / "supervisor-started.json").is_file():
        run = run.parent
    supervisor = bench_process.read(run / "supervisor-started.json")
    joined = bench_process.verify_child(run, supervisor["argv"], historical=True)
    complete = bench_process.read(run / "complete.json")
    if (complete.get("state") != "completed"
            or complete.get("proof", {}).get("child_pid") != joined["child_pid"]):
        raise ValueError("Provisioning has no matching completed supervisor receipt")

    if receipt.get("method") != METHOD:
        # The original VDPlet cache verifier used a carrier field in the
        # compare receipt and a sibling journal for the completed GET.
        expected_name = Path(path).stem + "-verified.json"
        if (receipt.get("method") is not None or supervisor.get("phase") != "provision-vdp-cache"
                or not path.startswith("/extender/recovery/vdp/")
                or receipt.get("payload_carrier") != "uart" or receipt_file.name != expected_name):
            raise ValueError("Expected a completed initial UART byte-comparison receipt")
        transfer_file = receipt_file.with_name(Path(path).stem + "-verify.json")
        transfer = bench_process.read(transfer_file)["last"]
        result = transfer["result"]
        if (transfer.get("operation") != "get" or transfer.get("remote") != path
                or transfer.get("delivered") is not True or result.get("error") != 0
                or result.get("payload_carrier") != "uart"
                or result.get("bytes") != pin["bytes"] or result.get("size") != pin["bytes"]):
            raise ValueError("Historical verification has no matching completed UART GET")

    verified_epoch = complete["epoch"]
    verified_on = datetime.fromtimestamp(verified_epoch, ZoneInfo("America/New_York")).date().isoformat()
    return path, {"bytes": pin["bytes"], "sha256": pin["sha256"], "method": METHOD,
                  "verified_on": verified_on, "verified_epoch": verified_epoch,
                  "evidence_run": f"{run.parent.name}/{run.name}",
                  "receipt_sha256": sha256(raw).hexdigest()}


def publish(inventory, pin, receipt):
    path, entry = completed_entry(pin, receipt)
    with inventory.with_suffix(".lck").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        catalog = bench_process.read(inventory)
        if catalog.get("schema") != 1 or not isinstance(catalog.get("images"), dict):
            raise ValueError("Unknown Olimex SD firmware inventory format")
        images = catalog["images"]
        for name, previous in images.items():
            if name.casefold() != path.casefold():
                continue
            if name != path or any(previous.get(key) != entry[key] for key in ("bytes", "sha256")):
                raise ValueError(f"Published SD path already binds a different name or release: {name}")
            if all(previous.get(key) == entry[key] for key in ("method", "receipt_sha256")):
                return {"status": "already-published", "path": path}
            if (previous.get("verified_on", "") > entry["verified_on"]
                    or previous.get("verified_epoch", 0) > entry["verified_epoch"]):
                raise ValueError(f"Provisioning receipt predates the current publication: {path}")
            break
        images[path] = entry
        with TemporaryDirectory(dir=inventory.parent) as folder:
            temporary = Path(folder) / inventory.name
            bench_process.record(temporary, catalog)
            temporary.chmod(S_IMODE(inventory.stat().st_mode))
            temporary.replace(inventory)
        fd = os.open(inventory.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return {"status": "published", "path": path}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-pin", type=Path, required=True, help="JSON object with bytes and SHA-256")
    parser.add_argument("--receipt", type=Path, required=True, help="Completed provisioning verification JSON")
    parser.add_argument("--inventory", type=Path, default=INVENTORY, help="SD firmware inventory to update")
    args = parser.parse_args()
    try:
        result = publish(args.inventory.resolve(strict=True), bench_process.read(args.release_pin), args.receipt)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Publication refused: {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
