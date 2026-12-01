#!/usr/bin/env python3
"""Run a shared-target pilot phase only after the VDPL compatibility check."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys


VDPLET = Path(__file__).resolve().parents[4] / "agon-vdplet"


def run_phase(args):
    raw = args.job.read_bytes()
    if sha256(raw).hexdigest() != args.sha256:
        raise ValueError("pilot job differs from its frozen SHA-256")
    app = json.loads(raw)["firmware"]["mainboard"]["candidate_app"]
    guard = [str(VDPLET / ".venv/bin/python"), str(VDPLET / "tools/check_dev_target.py"),
             "--pinned-manifest", str(args.reviewed_manifest), "--job-app-sha256", app["sha256"]]
    if "path" in app:
        guard.extend(("--app", app["path"]))

    runner = [sys.executable, str(args.runner), "--job", str(args.job), "--sha256", args.sha256,
              "--config", str(args.config)]
    if args.out is not None:
        runner.extend(("--out", str(args.out)))
    if args.operator is not None:
        runner.extend(("--operator", args.operator))

    result = subprocess.run(guard)
    if result.returncode:
        return result.returncode
    return subprocess.run([*runner, args.phase]).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runner", type=Path, required=True)
    parser.add_argument("--job", type=Path, required=True)
    parser.add_argument("--sha256", required=True, help="frozen bench job SHA-256")
    parser.add_argument("--reviewed-manifest", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--operator")
    parser.add_argument("phase", choices=("preflight", "stage", "install-mainboard", "run-direct"))
    try:
        return run_phase(parser.parse_args())
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"STOP — shared-target pilot could not start. {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
