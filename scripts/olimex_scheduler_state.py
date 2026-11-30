#!/usr/bin/env python3
"""Read Olimex custody and publish scheduler-owned snapshots with stable grant IDs."""

import argparse
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
from uuid import uuid4


GRANT_ID = re.compile(r"[0-9a-f]{32}")


def file_stamp(info):
    return [info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns]


def snapshot(path):
    path = Path(path)
    for _ in range(3):
        with path.open("rb") as stream:
            before = file_stamp(os.fstat(stream.fileno()))
            data = stream.read()
            after = file_stamp(os.fstat(stream.fileno()))
        if before == after == file_stamp(path.stat()):
            return json.loads(data), after, sha256(data).hexdigest()
    raise RuntimeError("Olimex scheduler state changed while reading custody")


def grant_id(state):
    grant = state.get("grant_id")
    if grant is not None and (not isinstance(grant, str) or not GRANT_ID.fullmatch(grant)):
        raise ValueError("Invalid Olimex scheduler grant ID")
    return grant


def lease(path, owner, *, require_grant=False):
    state, stamp, digest = snapshot(path)
    if not owner or state["active"] != owner:
        raise RuntimeError("Olimex scheduler custody differs from the operator")
    if grant := grant_id(state):
        return {"owner": owner, "grant_id": grant}
    if require_grant:
        raise RuntimeError("Olimex pause and resume require a scheduler-issued grant ID")
    return {"owner": owner, "file": stamp, "sha256": digest}


def publish(path, expected_sha256, updated, *, new_grant=False):
    """Replace a snapshot by compare-and-swap. Only the scheduler may call this."""
    path = Path(path)
    active, waiting = updated["active"], updated["waiting"]
    if (active is not None and (not isinstance(active, str) or not active)
            or not isinstance(waiting, list)
            or any(not isinstance(owner, str) or not owner for owner in waiting)
            or "grant_id" in updated
            or new_grant and active is None):
        raise ValueError("Supply the next scheduler state with active and waiting, leaving grant_id to the publisher")
    with path.with_name(f"{path.name}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current, _, digest = snapshot(path)
        if digest != expected_sha256:
            raise RuntimeError("Olimex scheduler snapshot changed; read it again before publishing")
        existing_grant = grant_id(current)
        if active is None:
            grant = None
        elif new_grant or active != current["active"]:
            grant = uuid4().hex
        else:
            grant = existing_grant
        result = {**updated, "grant_id": grant}
        with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
            tmp = Path(stream.name)
            try:
                json.dump(result, stream, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
                os.replace(tmp, path)
                fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            finally:
                tmp.unlink(missing_ok=True)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--expected-sha256", required=True, help="Digest of the snapshot used to prepare stdin")
    parser.add_argument("--new-grant", action="store_true", help="Start a new reservation for the same active operator")
    args = parser.parse_args()
    try:
        result = publish(args.state, args.expected_sha256, json.load(sys.stdin), new_grant=args.new_grant)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        parser.exit(1, f"Olimex scheduler state unchanged or publication unconfirmed: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
