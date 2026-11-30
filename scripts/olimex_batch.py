#!/usr/bin/env python3
"""Run standard Olimex phases and wake the owning chat at the chosen boundary."""

import argparse
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from uuid import UUID

import bench_process as process
import olimex_bench as bench


SENDER_ROOT = bench.ROOT.parent / "agon-dev-env"


def read_job(args):
    raw = args.job.read_bytes()
    if sha256(raw).hexdigest() != args.sha256:
        raise ValueError("Job manifest differs from the named hash")
    kit = json.loads(raw)
    bench.require_runner_version(kit)
    return kit


def phase_command(args, phase):
    argv = bench.child_argv(args, phase)
    argv[-1] = phase
    return [*argv, "--operator", args.operator]


def default_plan(args, kit):
    result = subprocess.run(phase_command(args, "preflight"), check=True, stdout=subprocess.PIPE,
                            text=True)
    if result.stdout.splitlines() != bench.phases(kit):
        raise RuntimeError("Standard preflight did not return the expected phase plan")
    if args.enter_cwd and kit.get("human_start") != "stage-only":
        raise ValueError("--enter-cwd requires a stage-only packet")
    return bench.phases(kit, enter_cwd=args.enter_cwd)


def firmware_state(config):
    inventory = process.read(config["inventory"])
    bench.check_inventory_board(inventory, config)
    roles = {}
    for role, hash_field in bench.INVENTORY.values():
        receipt = inventory.get(role) or {}
        roles[role] = {
            "recorded_sha256": (inventory.get("components") or {}).get(hash_field),
            "receipt": receipt.get("verification_receipt"),
            "slot": receipt.get("slot"),
        }
    return {"board": inventory.get("board_identity"), "images": roles,
            "pending_operation": inventory.get("pending_operation")}


def context_for(args, kit, config):
    if process.read(args.config) != config:
        raise RuntimeError("Bench configuration changed during the launch")
    offboard = bench.offboard_proof(kit, args.sha256, args.offboard_stage) if args.offboard_stage else None
    binding = bench.operation_binding(args, config, offboard=offboard)
    revision = subprocess.check_output(["git", "-C", str(bench.ROOT), "rev-parse", "HEAD"],
                                       text=True).strip()
    supervised = getattr(args, "pause_after", None) is not None or args.resume_from is not None
    return {"operator": args.operator,
            "lease": bench.reports.lease(config["report_lease_state"], args.operator,
                                        require_grant=supervised),
            "revision": revision, "manifest_sha256": args.sha256, "binding": binding,
            "worker_inputs": bench.child_argv(args, "stage")[:-1]}


def effective_plan(order, completed, phases, pause, close, kit):
    fixture = (*bench.fixture_runs(kit), "preload", "enter-cwd")
    if close:
        if phases or any(phase not in completed for phase in order
                         if phase == "stage" or phase.startswith("install-")):
            raise ValueError("Closing requires completed stage and installs, and selects restore and handback")
        launch = [phase for phase in order
                  if phase not in completed and (phase.startswith("restore-") or phase == "handback")]
    else:
        launch = phases or [phase for phase in order if phase not in completed]
    if not launch or len(set(launch)) != len(launch):
        raise ValueError("Select one or more distinct unfinished phases")
    seen = set(completed)
    for phase in launch:
        base = bench.arm_phase(phase)
        repeat = base != phase
        if (phase in seen or base not in order or
                repeat and (base not in bench.fixture_runs(kit) or phase.endswith("-00"))):
            raise ValueError(f"Invalid or already completed phase {phase}")
        if (repeat or phase in fixture) and any(
                name.startswith("restore-") or name == "handback" for name in seen):
            raise ValueError("Fixture phases require the test series to remain open")
        required = order[:order.index(base)]
        for prior in required:
            if (repeat or close) and prior in fixture:
                continue
            if prior not in seen:
                raise ValueError(f"{phase} needs the completed {prior} phase")
        seen.add(phase)
    if pause is not None and pause not in launch:
        raise ValueError(f"Pause phase {pause!r} is absent from this launch plan")
    return launch


def resume_point(args, context, config):
    if args.resume_from is None:
        return 1, []
    root = args.out / "batch"
    point = args.resume_from.resolve()
    if (point.parent.parent != root or point.name != "pause.json"
            or not re.fullmatch(r"[0-9]{4,}", point.parent.name)):
        raise ValueError("Resume requires a pause.json from this evidence root")
    launch = process.read(point.parent / "launch.json")
    terminal = process.read(point.parent / "terminal.json")
    pause = process.read(point)
    if (terminal["state"] != "paused" or terminal["returncode"] != 0
            or launch["context"] != context or pause != terminal
            or point.parent.name != launch["segment"]
            or launch["pause_after"] != terminal["phase"]
            or terminal["completed"] != launch["previous"] + launch["execute"]
            or pause["firmware"] != firmware_state(config)):
        raise RuntimeError("Pause receipt, custody, bindings or firmware inventory changed")
    return int(point.parent.name) + 1, pause["completed"]


def launch_plan(args, kit, config, context):
    canonical = default_plan(args, kit)
    segment, completed = resume_point(args, context, config)
    folder = args.out / "batch" / f"{segment:04d}"
    if folder.exists():
        raise RuntimeError(f"Launch already recorded at {folder}; inspect it before taking further action")
    binding = context["binding"]
    for phase in completed:
        bench.verify_bound_phase(args, phase, args.operator, binding, code=0)
    # Any standard phase journal outside the pause history needs independent
    # reconciliation before continuing from that checkpoint.
    if args.out.exists():
        unexpected = [path.name for path in args.out.iterdir() if path.is_dir()
                      and path.name not in completed and
                      (path.name in canonical or (path / "supervisor-started.json").exists())]
        if unexpected:
            raise RuntimeError(f"Phase evidence already exists outside this checkpoint: {', '.join(unexpected)}")
    launch = effective_plan(canonical, completed, args.phase, args.pause_after, args.close_series, kit)
    end = launch.index(args.pause_after) + 1 if args.pause_after else len(launch)
    if any((args.out / phase).exists() for phase in launch):
        raise RuntimeError("A selected phase already has evidence; use the original receipts")
    remaining = launch[end:] + ([] if args.close_series else canonical)
    return folder, {"segment": folder.name, "context": context, "previous": completed,
                    "execute": launch[:end], "pause_after": args.pause_after,
                    "close_series": args.close_series,
                    "remaining": [phase for phase in dict.fromkeys(remaining)
                                  if phase not in completed + launch[:end]],
                    "delivery_id": "olimex-batch-" + sha256(str(folder).encode()).hexdigest()}


def execute(args, kit, config, folder, launch):
    completed = launch["previous"].copy()
    context = launch["context"]
    phase = None
    try:
        for phase in launch["execute"]:
            if context_for(args, kit, config) != context:
                raise RuntimeError("Scheduler custody or batch binding changed")
            print(f"Olimex phase {phase}", flush=True)
            command = phase_command(args, phase)
            outcome = subprocess.run(command)
            if outcome.returncode:
                raise RuntimeError(f"Phase supervisor exited with status {outcome.returncode}")
            bench.verify_bound_phase(args, phase, args.operator, context["binding"], code=0)
            completed.append(phase)
        if context_for(args, kit, config) != context:
            raise RuntimeError("Scheduler custody or batch binding changed before completion")
        state = "paused" if launch["pause_after"] else "completed"
        terminal = {"state": state, "returncode": 0, "phase": phase, "completed": completed,
                    "phase_terminal": str(args.out / phase / "child-terminal.json"),
                    "remaining": launch["remaining"], "firmware": firmware_state(config)}
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        terminal = {"state": "blocked", "returncode": 1, "phase": phase,
                    "completed": completed, "reason": str(error)}
        if phase is not None:
            terminal["phase_evidence"] = str(args.out / phase)
    if terminal["state"] == "paused":
        process.record(folder / "pause.json", terminal)
    process.record(folder / "terminal.json", terminal)
    return terminal


def wake(folder, launch, terminal):
    operator = launch["context"]["operator"]
    delivery = launch["delivery_id"]
    receipts = sorted(folder.glob("notification-*.json"))
    for path in receipts:
        saved = process.read(path)
        if saved["state"] == "accepted":
            return True
    # The canonical sender deduplicates accepted deliveries and refuses an
    # uncertain delivery ID. Keep the original destination and text on retry.
    description = {"paused": "paused after", "completed": "completed through",
                   "blocked": "blocked at"}[terminal["state"]]
    message = (f"The Olimex batch {description} {terminal['phase'] or 'launch'}. "
               f"Read {folder / 'terminal.json'} and verify the phase receipts.")
    if terminal["state"] == "paused":
        message += (f" The continuation checkpoint is {folder / 'pause.json'}. "
                    "Keep the reservation and wait for Smith to choose the next action.")
    elif terminal["state"] == "blocked":
        message += " Keep the reservation and follow the bench stop procedure."
    else:
        message += " Follow the packet's authorized handback and check-in procedure."
    argv = [str(SENDER_ROOT / ".venv/bin/python"), str(SENDER_ROOT / "scripts/pi_chat.py"),
            "send", "--source-thread", operator, "--thread", operator, "--delivery-id", delivery,
            "--resume", "--message-file", "-"]
    try:
        sent = subprocess.run(argv, input=message, text=True, capture_output=True, timeout=45)
        status = "unconfirmed"
        if sent.returncode == 0:
            try:
                accepted = json.loads(sent.stdout)
            except ValueError:
                accepted = {}
            if (isinstance(accepted, dict) and accepted.get("phase") == "accepted"
                    and accepted.get("delivery_id") == delivery and accepted.get("target") == operator):
                status = "accepted"
        receipt = {"state": status, "returncode": sent.returncode,
                   "stdout": sent.stdout, "stderr": sent.stderr}
    except (OSError, subprocess.TimeoutExpired) as error:
        receipt = {"state": "unconfirmed", "error": str(error)}
    process.record(folder / f"notification-{len(receipts) + 1:04d}.json",
                   {**receipt, "delivery_id": delivery, "operator": operator})
    return receipt["state"] == "accepted"


def run(args, *, preflight=False):
    kit = read_job(args)
    config = process.read(args.config)
    if not Path(config.get("report_lease_state", "")).is_absolute():
        raise ValueError("A batch requires the absolute scheduler state path")
    if preflight:
        if args.resume_from:
            context = context_for(args, kit, config)
            _, launch = launch_plan(args, kit, config, context)
        else:
            order = default_plan(args, kit)
            phases = effective_plan(order, [], args.phase, args.pause_after, args.close_series, kit)
            end = phases.index(args.pause_after) + 1 if args.pause_after else len(phases)
            launch = {"execute": phases[:end], "pause_after": args.pause_after}
        print(json.dumps(launch, indent=2))
        return 0
    root = args.out / "batch"
    root.mkdir(parents=True, exist_ok=True)
    with (root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        context = context_for(args, kit, config)
        folder, launch = launch_plan(args, kit, config, context)
        folder.mkdir()
        process.record(folder / "launch.json", launch)
        terminal = execute(args, kit, config, folder, launch)
        print(f"{terminal['state']} — {folder / 'terminal.json'}", flush=True)
        return terminal["returncode"] if wake(folder, launch, terminal) else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("preflight", "run"):
        command = commands.add_parser(action)
        command.add_argument("--job", type=Path, required=True)
        command.add_argument("--sha256", required=True)
        command.add_argument("--config", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
        command.add_argument("--operator", type=lambda value: str(UUID(value)), required=True)
        command.add_argument("--pause-after", metavar="PHASE", action="append")
        command.add_argument("--phase", action="append", help="Select an explicit phase or numbered repeat")
        command.add_argument("--resume-from", type=Path, metavar="PAUSE_JSON")
        command.add_argument("--close-series", action="store_true")
        command.add_argument("--enter-cwd", action="store_true")
        command.add_argument("--offboard-stage", nargs=3, metavar=("DIR", "MANIFEST_SHA256", "RECEIPT_SHA256"))
        command.add_argument("--replace-unverified-mainboard", action="store_true")
        command.add_argument("--reuse-stage", type=Path)
    notify = commands.add_parser("notify", help="Recover notification from an existing terminal receipt")
    notify.add_argument("segment", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "notify":
            folder = args.segment.resolve()
            with (folder.parent / "lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                if wake(folder, process.read(folder / "launch.json"), process.read(folder / "terminal.json")):
                    return 0
                return 2
        if args.pause_after and len(args.pause_after) != 1:
            parser.error("Select exactly one --pause-after phase per launch")
        args.pause_after = args.pause_after[0] if args.pause_after else None
        # Keep a stable argv for verifying standard phase evidence across segments.
        args.out = args.out.resolve()
        args.job = args.job.resolve()
        args.config = args.config.resolve()
        return run(args, preflight=args.action == "preflight")
    except bench.RunnerVersionError as error:
        print(error, file=sys.stderr)
        return bench.RUNNER_VERSION_EXIT
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Olimex batch stopped: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
