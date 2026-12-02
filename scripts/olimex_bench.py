#!/usr/bin/env python3
"""Explicit Olimex operator phases. Run preflight offline and obtain custody first."""

import argparse
from contextlib import contextmanager, nullcontext
from copy import deepcopy
import fcntl
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path, PurePosixPath
import re
import struct
import subprocess
import sys
import time
from urllib.request import urlopen

import bench_process
import olimex_p4_app
import olimex_sd_stage as incremental
import olimex_vdp_ota
import olimex_firmware_status as firmware_status
import olimex_operator_ready
import olimex_reports as reports
from olimex_publication import OVERWRITE_REPORTS, ReportSet
from olimex_cli import LIMIT, Observer, completion_markers, marker_bytes, report_run_result
from olimex_flash import check_extent, flash_application, flash_mos, mainboard_programmer, mainboard_rom
from passive_serial import open_passive_serial
from reset_agon import status
from reset_agon_usb import identity
from sdcard import Client, DISPLAY_CAPABILITY, RemoteError, TransferDisplay
from sdcard_staged import Client as StagedClient, QUOTA


ROOT = Path(__file__).resolve().parents[1]
COMPONENTS = ("mainboard", "p4", "emos")
INVENTORY = {
    "mainboard": ("native_vdp", "native_vdp_sha256"),
    "p4": ("p4", "p4_app_sha256"),
    "emos": ("emos", "emos_rom_sha256"),
}
STARTUP = "/autoexec.txt"
SD_LISTENER = "/emos/sdserve.bin"
PRESERVED = (STARTUP, SD_LISTENER)
LISTENER = "EMOS sdserve --fast /"
PARALLEL_LISTENER = "EMOS sdserve --fast --parallel /"
DEFAULT_SCHEMA = 3
# Keep a contract supported while packets generated on it retain their meaning.
RUNNER_CONTRACT = 1
SUPPORTED_RUNNER_CONTRACTS = {1}
RUNNER_VERSION_EXIT = 3


class RunnerVersionError(ValueError):
    def __init__(self, reason):
        super().__init__(
            f"Runner version rejected: {reason}. Keep the reservation, update the project scripts, "
            "regenerate with prepare-job from the commissioned runner and rerun offline preflight."
        )


def require_runner_version(kit):
    if not isinstance(kit, dict) or "runner" not in kit:
        raise RunnerVersionError("missing generator record")
    runner = kit["runner"]
    if (not isinstance(runner, dict) or set(runner) != {"contract", "revision"}
            or type(runner["contract"]) is not int or not isinstance(runner["revision"], str)
            or not re.fullmatch(r"[0-9a-f]{40}", runner["revision"])):
        raise RunnerVersionError("invalid generator contract or Git revision")
    if runner["contract"] not in SUPPORTED_RUNNER_CONTRACTS:
        supported = ", ".join(map(str, sorted(SUPPORTED_RUNNER_CONTRACTS)))
        raise RunnerVersionError(f"unsupported contract {runner['contract']} (accepted: {supported})")


def validate_production_return(kit):
    if kit.get("flashproof", {}).get("stock_switch"):
        raise ValueError("Scripted FLASH return requires the original job and its stage evidence")
    ota = olimex_vdp_ota.spec_for(kit)
    if not ota or set(kit["firmware"]) != {"mainboard"}:
        raise ValueError("Standalone production return requires a mainboard-only FLASH packet")
    olimex_vdp_ota.validate(ota, pinned, production_return=True)


def prepare_job(source, destination, *, production_return=False):
    kit = bench_process.read(source)
    revision = olimex_operator_ready.git("rev-parse", "HEAD").decode().strip()
    olimex_operator_ready.checkout_snapshot(revision)
    kit["runner"] = {"contract": RUNNER_CONTRACT, "revision": revision}
    require_commissioned_policy(kit)
    if production_return:
        validate_production_return(deepcopy(kit))
    else:
        preflight(deepcopy(kit))
    bench_process.record(destination, kit)
    return {"job": str(destination), "sha256": sha256(destination.read_bytes()).hexdigest(),
            "runner": kit["runner"]}


def pinned(specification):
    data = Path(specification["path"]).read_bytes()
    verify_pin(data, specification)
    return data


def verify_pin(data, specification):
    if (len(data) != specification["bytes"]
            or sha256(data).hexdigest() != specification["sha256"]):
        raise ValueError(f"Pin mismatch for {specification['path']}")


def commissioned_sd_tool(remote, expected):
    state = bench_process.read(ROOT / "production/olimex-sd-firmware.json")
    receipt = state.get("tools", {}).get(remote)
    if state["schema"] != 1 or not receipt or receipt["sha256"] != expected:
        raise RuntimeError(f"No commissioned SD tool byte verification for {remote}")
    return receipt


def sd_path(path, roots):
    if (not re.fullmatch(r"/[A-Za-z0-9_./-]+", path)
            or str(PurePosixPath(path)) != path
            or ".." in PurePosixPath(path).parts
            or not any(path.startswith(root + "/") for root in roots)):
        raise ValueError(f"Invalid bench SD path: {path!r}")
    return path


def phases(kit, *, enter_cwd=False):
    components = firmware_order(kit)
    invocation = list(fixture_runs(kit))
    if "human_start" in kit:
        invocation = ["preload"] if kit["human_start"] == "preload" else []
        if enter_cwd and kit["human_start"] == "stage-only":
            invocation = ["enter-cwd"]
    return (["stage"] + [f"install-{name}" for name in components] + invocation
            + [f"restore-{name}" for name in reversed(components)] + ["handback"])


def firmware_order(kit):
    order = ("p4", "emos", "mainboard") if "flashproof" in kit else COMPONENTS
    return [name for name in order if name in kit["firmware"]]


def fixture_runs(kit):
    if "fixtures" in kit:
        return {f"run-{job['id']}": job for job in kit["fixtures"]}
    return {"run": kit["fixture"]}


RUN_PHASE = r"run-[a-z][a-z0-9-]{0,23}"
ATTEMPT_PHASE = rf"(?:{RUN_PHASE}|attempt-{RUN_PHASE}-[0-9]{{2}})"


def arm_phase(phase):
    repeat = re.fullmatch(rf"attempt-({RUN_PHASE})-[0-9]{{2}}", phase)
    return repeat[1] if repeat else phase


def fixture_results(job):
    if "results" in job:
        return job["results"]
    return [job["sd_result"]]


def validate_targets(payloads, results):
    names = [path.lower() for path in (*payloads, *results)]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate fixture or result path")
    targets = {PurePosixPath(name) for name in names}
    if any(len(path) > 120 for path in results) or any(
            part.endswith(".") for path in targets for part in path.parts):
        raise ValueError("Fixture inputs or results contain an unsupported FAT path")
    if any(targets.intersection(p.parents) for p in targets):
        raise ValueError("A fixture file also names a required directory")


def fixture_inputs(job):
    payloads = {job["sd_program"]: job["agon"]}
    inputs = list(job.get("inputs", []))
    if "listener_handoff" in job:
        inputs.append(job["listener_handoff"])
    for item in inputs:
        path = sd_path(item["sd_path"], ("/test",))
        if path in payloads:
            raise ValueError(f"Duplicate fixture or result path: {path}")
        payloads[path] = item["source"]
    validate_targets(payloads, fixture_results(job))
    for path, spec in payloads.items():
        if len(path) > 112 or not 0 <= spec["bytes"] <= QUOTA:
            raise ValueError(f"Fixture exceeds the staged upload bounds: {path}")
    return payloads


def listener_batch(job):
    return f"RUN &{job['address']}\r\n{PARALLEL_LISTENER}\r\n".encode("ascii")


def validate_fixture(job, schema, *, named, manual=False, report_verdict=False):
    sd_path(job["sd_program"], ("/test",))
    if "run_mirror" in job:
        if job["run_mirror"] not in ("on", "off"):
            raise ValueError("run_mirror must be on or off")
        if manual or "listener_handoff" in job:
            raise ValueError("run_mirror applies to automated RUN with fixture completion markers")
    if job.get("report_retention", "overwrite") not in ("numbered", "overwrite"):
        raise ValueError("Unknown report_retention policy")
    if named:
        if "sd_result" in job or "expected_agon" in job or "p4_probe" in job:
            raise ValueError("Named fixtures use dynamic result files")
        if not isinstance(job["results"], list) or (not manual and not job["results"]):
            raise ValueError("Named fixtures require at least one result file")
        if any(PurePosixPath(path).name.lower() == "vdp-usb.bin" for path in job["results"]):
            raise ValueError("A result file uses the reserved UART transcript name")
        cwd = PurePosixPath(sd_path(job["cwd"], ("/test",)))
        if any(PurePosixPath(path).parent != cwd
               for path in [job["sd_program"], *job["results"]]):
            raise ValueError("The program and reports must be in the named fixture directory")
        if "uart_end" in job:
            end = job["uart_end"]
            if (not re.fullmatch(r"[ -~]{1,64}", end["prefix"])
                    or not re.fullmatch(r"[ -~]{1,120}", end["line"])
                    or not end["line"].startswith(end["prefix"])
                    or not 0 < end["seconds"] <= 120):
                raise ValueError("Invalid deferred UART terminator or time bound")
        if "listener_handoff" in job and "uart_end" not in job:
            raise ValueError("Listener handoff requires a native UART terminator")
    elif {"results", "cwd", "uart_end", "listener_handoff"} & job.keys():
        raise ValueError("Directory, deferred UART and dynamic results require named fixtures")
    results = fixture_results(job)
    for path in results:
        sd_path(path, ("/test",))
    if job["sd_program"] in results or not re.fullmatch(r"[0-9A-Fa-f]{6}", job["address"]):
        raise ValueError("Invalid fixture address or result path")
    if manual:
        if job["results"] or {"success", "failure", "seconds", "uart_end", "listener_handoff"} & job.keys():
            raise ValueError("Human-start jobs use the operator's chat verdict and an empty results list")
    else:
        if not 0 < job["seconds"] <= 1800:
            raise ValueError("Invalid fixture time bound")
        if report_verdict:
            marker_bytes(job["failure"])
        else:
            completion_markers(job["success"], job["failure"])
    if schema in (2, 3):
        inputs = fixture_inputs(job)
        if named and any(cwd not in PurePosixPath(path).parents for path in inputs):
            raise ValueError("Fixture inputs must be under the named fixture directory")
    else:
        if "inputs" in job:
            raise ValueError("Multiple fixture inputs require the parallel job schema")
        inputs = {job["sd_program"]: job["agon"]}
    batch_path = job.get("listener_handoff", {}).get("sd_path")
    for path, item in inputs.items():
        data = pinned(item)
        if path == batch_path and data != listener_batch(job):
            raise ValueError("The listener handoff batch must contain only the pinned RUN and listener commands")
    if "p4_probe" in job:
        pinned(job["p4_probe"])
    return [*inputs, *results]


def uart_transfer(kit):
    return kit.get("schema", DEFAULT_SCHEMA) == 3 and kit.get("transfer", "uart") == "uart"


def require_commissioned_policy(kit):
    if not uart_transfer(kit):
        raise ValueError("Current Olimex jobs require schema 3 and UART file transfers")
    if "mainboard" in kit["firmware"] and not olimex_vdp_ota.spec_for(kit):
        raise ValueError('Current Olimex mainboard jobs require method "agon-flash"')


def uart_upload_seconds(size):
    # Conservative watchdog, based on the retained staged path's ~25 kB/s.
    return 60 + ceil(size / 8000)


def standard_emos_path(pin):
    if path := olimex_vdp_ota.card_image(pin, "emos"):
        return path
    standard = bench_process.read(ROOT / "docs/olimex-firmware-standard.json")["emos"]
    if (pin["bytes"], pin["sha256"]) == (standard["bytes"], standard["sha256"]):
        path = standard["sd_restore"]
        olimex_vdp_ota.require_cache_receipt(path, pin)
        return path
    return None


def stage_seconds(kit):
    if not uart_transfer(kit):
        return 300
    files = [spec for job in fixture_runs(kit).values() for spec in fixture_inputs(job).values()]
    if proof := kit.get("flashproof"):
        files.append(proof["tool"])
    if ota := olimex_vdp_ota.spec_for(kit):
        selections = ("candidate",) if kit.get("flashproof", {}).get("preserve_app0") else ("candidate", "restore")
        files.extend(ota[f"{selection}_app"] for selection in selections
                     if not olimex_vdp_ota.cached_app(ota, selection))
    seconds = 300
    if emos := kit["firmware"].get("emos"):
        files.extend(emos[f"{selection}_write"] for selection in ("candidate", "restore")
                     if not standard_emos_path(emos[f"{selection}_write"]))
    return seconds + sum(uart_upload_seconds(spec["bytes"]) for spec in files)


def preflight(kit):
    require_runner_version(kit)
    schema = kit.get("schema", DEFAULT_SCHEMA)
    if schema not in (1, 2, 3) or set(kit["firmware"]) - set(COMPONENTS):
        raise ValueError("Unsupported bench job or component")
    named = "fixtures" in kit
    if named:
        jobs = kit["fixtures"]
        if ("fixture" in kit or schema != 3 or not isinstance(jobs, list) or not jobs
                or any(not re.fullmatch(r"[a-z][a-z0-9-]{0,23}", job["id"]) for job in jobs)
                or len(fixture_runs(kit)) != len(jobs)):
            raise ValueError("Expected uniquely named fixtures in a schema 3 job")
    else:
        jobs = [kit["fixture"]]
    manual = "human_start" in kit
    if manual and (kit["human_start"] not in ("stage-only", "preload") or not named or len(jobs) != 1):
        raise ValueError("Human start requires stage-only or preload and exactly one named fixture")
    report_verdict = kit.get("report_lifecycle", {}).get("verdict") == "report"
    targets = [path for job in jobs for path in validate_fixture(
        job, schema, named=named, manual=manual, report_verdict=report_verdict)]
    for job in jobs:
        reject_published_payloads(fixture_inputs(job))
    if "transfer" in kit and (schema != 3 or kit["transfer"] not in ("uart", "parlio")):
        raise ValueError('Schema 3 accepts "uart" or "parlio" as the transfer carrier')
    if uart_transfer(kit) and any("listener_handoff" in job for job in jobs):
        raise ValueError('Listener handoff requires explicitly selecting "parlio"')
    if named:
        directories = [PurePosixPath(job["cwd"].lower()) for job in jobs]
        if len(set(directories)) != len(jobs) or any(
                set(directories).intersection(path.parents) for path in directories):
            raise ValueError("Named fixtures require separate working directories")
        validate_targets(targets, [])
    if set(kit["preserve"]) != set(PRESERVED):
        raise ValueError("Expected startup and foreground listener identity pins")
    if any(not re.fullmatch(r"[a-f0-9]{64}", digest) for digest in kit["preserve"].values()):
        raise ValueError("Startup and listener pins must be SHA-256 digests")
    if not re.fullmatch(r"[a-z0-9-]{1,36}", kit["namespace"]):
        raise ValueError("Invalid fixture namespace")
    ota = olimex_vdp_ota.spec_for(kit)
    if "flashproof" in kit:
        cfg = kit["flashproof"]
        if (not named or manual or not uart_transfer(kit)
                or set(cfg) - {"tool", "runtime", "vdp_status", "mos_status", "compact_rollback",
                               "preserve_app0", "stack_window", "stock_switch"}
                or not set(cfg) & {"runtime", "vdp_status", "mos_status", "stock_switch"}
                or (set(cfg) & {"runtime", "vdp_status"} and not ota)
                or ("mos_status" in cfg and "emos" not in kit["firmware"])):
            raise ValueError("FLASH proof requires a named automated UART firmware job")
        for setting in ("runtime", "vdp_status", "mos_status"):
            if setting not in cfg:
                continue
            legs = cfg[setting]
            if (not isinstance(legs, list) or not legs or len(legs) > 2
                    or any(leg not in ("candidate", "restore") for leg in legs) or len(set(legs)) != len(legs)):
                raise ValueError(f"Invalid FLASH proof phases for {setting}")
        for setting in ("preserve_app0", "stock_switch"):
            if setting in cfg and cfg[setting] is not True:
                raise ValueError(f"{setting} must be true when supplied")
        if cfg.get("stock_switch") and (not cfg.get("preserve_app0") or set(cfg) & {
                "runtime", "vdp_status", "mos_status", "compact_rollback"}):
            raise ValueError("Stock slot selection requires preserved app0 and compact verification")
        if cfg.get("preserve_app0") and (
                not cfg.get("stock_switch")
                or set(kit["firmware"]) != {"mainboard"}
                or not ota or (ota.get("candidate_slot"), ota.get("restore_slot")) != (1, 0)):
            raise ValueError("Preserved production requires mainboard FLASH from app0 to app1")
        if cfg.get("stock_switch"):
            olimex_vdp_ota.production_path(ota["restore_app"])
        if "stack_window" in cfg and (not cfg.get("preserve_app0")
                or type(cfg["stack_window"]) is not int or not 0 < cfg["stack_window"] <= 0x8000):
            raise ValueError("Stack watermark requires the linked stack window for preserved app0")
        if ota and not cfg.get("stock_switch"):
            runtime = set(cfg.get("runtime", []))
            if runtime != {"candidate", "restore"}:
                production = bench_process.read(ROOT / "docs/olimex-firmware-standard.json")["vdp"]
                restore = ota["restore_app"]
                if (runtime != {"candidate"} or cfg.get("compact_rollback") is not True
                        or (restore["bytes"], restore["sha256"]) !=
                           (production["bytes"], production["sha256"])):
                    raise ValueError("A controlled VDP job needs runtime proof or the explicit production rollback")
            elif "compact_rollback" in cfg:
                raise ValueError("A runtime-verified restore does not need the compact USB rollback")
        elif "compact_rollback" in cfg:
            raise ValueError("Compact VDP rollback requires a VDP FLASH job")
        if not 0 < len(pinned(cfg["tool"])) <= 0x8000:
            raise ValueError("FLASH proof utility does not fit MOSlet RAM")
        reject_published_payloads({"FLASH proof tool": cfg["tool"]})
    if ota:
        if (set(kit["firmware"]) != {"mainboard"} and "flashproof" not in kit
                or not named or manual or not uart_transfer(kit)):
            raise ValueError("Agon Flash requires an automated named schema-3 mainboard-only job with UART staging")
        olimex_vdp_ota.validate(ota, pinned)
    if "report_lifecycle" in kit:
        reports.validate(kit, pinned)
    for component, spec in kit["firmware"].items():
        if spec is ota:
            continue
        for selection in ("candidate", "restore"):
            image = pinned(spec[f"{selection}_write"])
            if component == "emos":
                if len(image) != 0x20000:
                    raise ValueError("EMOS requires a complete 128 KiB ROM")
            else:
                check_extent(component, spec, image)
                app = pinned(spec[f"{selection}_app"])
                if not image.startswith(app) or any(byte != 255 for byte in image[len(app):]):
                    raise ValueError("Application image and padded write extent differ")
        if component != "emos":
            pinned(spec["partition_table"])
    if "incremental_stage" in kit:
        if not named or not uart_transfer(kit):
            raise ValueError("Incremental staging requires named schema-3 UART fixtures")
        incremental_inventory(kit)
    return phases(kit)


def incremental_inventory(kit):
    inventory = incremental.Inventory(kit["incremental_stage"])
    inputs = {path: pin for job in kit["fixtures"] for path, pin in fixture_inputs(job).items()}
    return inventory, incremental.pins_for(inputs, inventory.root)


def reject_published_payloads(payloads):
    receipts = olimex_vdp_ota.cache_receipts()
    for destination, pin in payloads.items():
        if path := olimex_vdp_ota.card_image(pin, receipts=receipts):
            raise ValueError(f"Firmware payload {destination} already exists at {path}. "
                             "Remove the copy and select the image in the firmware phase.")


def offboard_manifest(kit, job_sha):
    if "flashproof" in kit:
        raise ValueError("Offboard FLASH proof packets do not yet bind relay firmware and the utility")
    spec = olimex_vdp_ota.spec_for(kit)
    if not uart_transfer(kit) or "fixtures" not in kit or (kit["firmware"] and spec is None):
        raise ValueError("Offboard staging requires a named UART job using production or Agon Flash")
    payloads = {path: pin for job in fixture_runs(kit).values()
                for path, pin in fixture_inputs(job).items()}
    reject_published_payloads(payloads)
    on_card = {}
    if spec:
        for selection in ("candidate", "restore"):
            pin = spec[f"{selection}_app"]
            if path := olimex_vdp_ota.cached_app(spec, selection):
                on_card[selection] = olimex_vdp_ota.cache_binding(path, pin)
            else:
                payloads[f"/extender/install/{kit['namespace']}/{selection}-vdp.bin"] = pin
    pins = {path: {key: pin[key] for key in ("bytes", "sha256")} for path, pin in payloads.items()}
    reports = [path for job in fixture_runs(kit).values() for path in fixture_results(job)]
    return {"job_sha256": job_sha, "payloads": pins, "expected_absent": reports,
            "preserve": kit["preserve"], **({"firmware_on_card": on_card} if on_card else {})}


def offboard_proof(kit, job_sha, option):
    expected = offboard_manifest(kit, job_sha)
    directory, manifest_sha, verification_sha = option
    paths = [Path(directory).resolve() / name for name in ("manifest.json", "verification.json")]
    documents = []
    for path, digest in zip(paths, (manifest_sha, verification_sha), strict=True):
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError(f"Offboard staging evidence changed: {path}")
        documents.append(json.loads(raw))
    manifest, verified = documents
    reject_published_payloads(manifest["payloads"])
    if (any(manifest.get(key) != value for key, value in expected.items())
            or manifest.get("firmware_on_card") != expected.get("firmware_on_card")):
        raise ValueError("Offboard staging manifest differs from the commissioned files")
    pins, reports = expected["payloads"], expected["expected_absent"]
    preserved = list(kit["preserve"])
    if olimex_vdp_ota.spec_for(kit):
        preserved.append(olimex_vdp_ota.FLASH_PATH)
    if (verified["job_sha256"] != job_sha or verified["files_verified"] != len(pins)
            or verified["bytes_verified"] != sum(pin["bytes"] for pin in pins.values())
            or verified["expected_results_absent"] != reports or verified["writes_synced"] is not True
            or sorted(verified["preservation_verified"]) != sorted(preserved)):
        raise ValueError("Offboard staging receipt does not establish synced files and fresh reports")
    return {"manifest": str(paths[0]), "manifest_sha256": manifest_sha,
            "verification": str(paths[1]), "verification_sha256": verification_sha,
            "job_sha256": job_sha, "files": len(pins), "bytes": verified["bytes_verified"],
            **({"firmware_on_card": expected["firmware_on_card"]} if "firmware_on_card" in expected else {})}


def replaceable_pending(inventory, role):
    pending = inventory.get("pending_operation")
    if not pending:
        return None
    if pending["component"] != role:
        raise RuntimeError(f"Unreconciled firmware operation on {pending['component']}")
    if not pending.get("operation"):
        raise RuntimeError("Unreconciled firmware operation lacks its worker journal")
    folder = Path(pending["operation"])
    # A recovery may have recorded its intent in a component subdirectory.
    if not (folder / "supervisor-started.json").exists() and folder.parent.name.startswith("recover-after-"):
        folder = folder.parent
    supervisor = bench_process.read(folder / "supervisor-started.json")
    terminal = bench_process.read(folder / "child-terminal.json")
    bench_process.verify_child(folder, supervisor["argv"], expected_returncode=terminal["returncode"],
                               allow_interruption=True, historical=True)
    return pending


def firmware_board(config):
    mac = config.get("mainboard_mac")
    serial = config.get("p4", {}).get("serial")
    if mac and serial:
        return {"mainboard_mac": mac.lower(), "p4_serial": serial}
    return None


def check_inventory_board(inventory, config):
    recorded = inventory.get("board_identity")
    if recorded is not None and recorded != firmware_board(config):
        raise RuntimeError("Firmware inventory belongs to a different board configuration")
    return recorded is not None


def preserved_app0_entry(inventory, config, spec, custody=None):
    same_lease = custody is not None and inventory.get("native_vdp", {}).get("custody") == custody
    if not check_inventory_board(inventory, config) or not (inventory.get("ready_claim") or same_lease):
        raise RuntimeError("Preserved production requires board-bound verified app0 under this lease or a ready handback")
    proof = olimex_vdp_ota.installed(inventory, spec, "restore")
    path = Path(proof["verification_receipt"])
    return {"receipt": str(path), "receipt_sha256": reports.digest(path),
            "sha256": proof["sha256"], "slot": proof["slot"]}


class Bench:
    reports = None
    report_base = None
    discard = None
    reuse_stage = None

    def __init__(self, config, kit, out):
        self.config = config
        self.kit = kit
        self.out = out
        self.url = config["url"].rstrip("/")
        self.reset_config = bench_process.read(config["reset_config"])
        self.c = {"ports": [self.reset_config["stable_port"], config["p4"]["port"]]}
        self.install_dir = "/extender/install/" + kit["namespace"]
        self.lock = None
        self.offboard = None
        self.firmware_proof = ({**kit["flashproof"], "tool_sd": f"{self.install_dir}/flashproof.bin"}
                               if "flashproof" in kit else None)

    def own(self):
        if self.lock is None or self.lock.closed:
            raise RuntimeError("The operator phase lock is not held")

    def get(self, route):
        with urlopen(self.url + route, timeout=3) as reply:
            return json.load(reply)

    def keyboard(self):
        actual = status(self.url)
        # The endpoint retains the previous session ID after cancellation.
        required = {"ready", "physical_neutral", "pending", "held", "session", "reason"}
        if (not required.issubset(actual) or not actual["ready"] or not actual["physical_neutral"]
                or actual["pending"] or actual["held"] or (actual["session"] and actual["reason"] != 1)):
            path = self.out / f"keyboard-refused-{time.time_ns()}.json"
            bench_process.record(path, actual)
            raise RuntimeError(f"Keyboard is not admitted and idle. Status saved in {path}")
        return actual

    def idle(self):
        service = self.get("/sd/status")
        if service["online"] or service.get("pending") or self.get("/sd/fast")["phase"] != 0:
            raise RuntimeError("A transfer or foreground listener is active")

    def ports_free(self, *ports):
        for port in ports or self.c["ports"]:
            Path(port).resolve(strict=True)
            check = subprocess.run(["fuser", port], capture_output=True, text=True, timeout=5)
            if check.returncode != 1 or check.stderr:
                raise RuntimeError(f"Serial port is occupied or could not be checked: {port}")

    def validate_ports(self):
        identity(self.reset_config)
        port = Path(self.config["p4"]["port"])
        if port.parent != Path("/dev/serial/by-id"):
            raise ValueError("P4 needs a stable serial endpoint")
        report = subprocess.check_output(
            ["udevadm", "info", "--query=property", "--name", str(port.resolve(strict=True))],
            text=True, timeout=5)
        if "ID_SERIAL_SHORT=" + self.config["p4"]["serial"] not in report.splitlines():
            raise RuntimeError("P4 USB identity differs from commissioning")
        self.ports_free()

    def type_line(self, label, command):
        self.own()
        self.keyboard()
        bench_process.record(self.out / f"dispatch-{label}.json",
                             {"command": command, "epoch": time.time()})
        subprocess.run([sys.executable, str(ROOT / "scripts/keyboard.py"),
                        "--url", self.url, "--state", str(self.out / f"keys-{label}.json"),
                        "type", command, "--enter"], check=True, timeout=42)

    def start_listener(self, label, command):
        if getattr(self, "offboard", None):
            raise RuntimeError("Offboard staging does not admit a P4 file listener")
        if uart_transfer(self.kit) and "--parallel" in command.split():
            raise RuntimeError("UART-only jobs cannot launch a parallel listener")
        self.idle()
        self.type_line(label, command)
        deadline = time.monotonic() + 25
        while not self.get("/sd/status")["online"]:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Foreground listener did not start during {label}")
            time.sleep(0.2)

    def listener(self, label, command, operation):
        self.start_listener(label, command)
        client = Client(self.url, self.out / f"sd-{label}.json", timeout=12)
        try:
            client.connect(require_fast=True)
            self.check_sd_preservation(client, label)
            operation(client)
            client.rpc(11)
            self.idle()
            self.keyboard()
        finally:
            client.lock.close()

    def staged_uart(self, label, operation, remote, **paths):
        timeout = uart_upload_seconds(paths["source"].stat().st_size) if operation == "put" else 300
        staged = StagedClient(self.url, self.out / f"{label}.json", timeout=timeout)
        try:
            return staged.begin(operation, remote, require_uart=True, **paths)
        finally:
            staged.close()

    @contextmanager
    def uart_listener(self, label, command=LISTENER, *, check_startup=True):
        self.start_listener(label, command)
        client = Client(self.url, self.out / f"sd-{label}-preserve.json", timeout=12)
        try:
            client.connect(require_fast=True)
            self.check_sd_preservation(client, label, check_startup=check_startup)
            yield client
        finally:
            client.lock.close()
        # A failed body retains the listener and transfer evidence for the
        # ordinary stop procedure. Successful staged jobs need a fresh EXIT.
        self.exit_staged_listener(label)

    def check_sd_tool(self, client, remote, expected):
        receipt = commissioned_sd_tool(remote, expected)
        size, attributes = client.stat_entry(remote)
        if size != receipt["bytes"] or attributes & 0x10:
            raise RuntimeError(f"Commissioned SD tool type or size changed: {remote}")
        return {"path": remote, "bytes": size, "commissioned_sha256": expected,
                "prior_receipt_sha256": receipt["receipt_sha256"], "method": "sd-stat"}

    def check_sd_preservation(self, client, label, *, check_startup=True):
        pins = self.kit["preserve"]
        if check_startup and STARTUP in pins:
            # Treat startup as executable input. Check its exact bytes without
            # allowing a changed file to turn into an unbounded download.
            startup = client.download(STARTUP, max_bytes=216)
            if sha256(startup).hexdigest() != pins[STARTUP]:
                raise RuntimeError(f"Preserved bytes changed: {STARTUP}")
            bench_process.record(self.out / f"startup-{label}.json", {
                "path": STARTUP, "bytes": len(startup), "sha256": pins[STARTUP],
            })
        if SD_LISTENER in pins:
            proof = self.check_sd_tool(client, SD_LISTENER, pins[SD_LISTENER])
            bench_process.record(self.out / f"listener-{label}.json", proof)

    def verify_mos(self, label="mos"):
        identity(self.reset_config)
        port = self.c["ports"][0]
        self.ports_free(port)
        olimex_vdp_ota.mos_witness(self, label)
        self.ports_free(port)

    def cli(self, label="cli"):
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", label):
            raise ValueError("Invalid CLI observation label")
        self.idle()
        self.verify_mos(label)
        self.idle()

    def stage(self, *, include_emos=True):
        schema = self.kit.get("schema", DEFAULT_SCHEMA)
        jobs = fixture_runs(self.kit).values()
        if schema in (2, 3):
            sources = {path: spec for job in jobs for path, spec in fixture_inputs(job).items()}
        else:
            job = self.kit["fixture"]
            sources = {job["sd_program"]: job["agon"]}
        payloads = {destination: pinned(spec) for destination, spec in sources.items()}
        if mode := getattr(self, "firmware_proof", None):
            payloads[mode["tool_sd"]] = pinned(mode["tool"])
        firmware_cache = {}
        if include_emos and "emos" in self.kit["firmware"]:
            emos = self.kit["firmware"]["emos"]
            for selection in ("candidate", "restore"):
                pin = emos[f"{selection}_write"]
                if standard_emos_path(pin) is None:
                    payloads[f"{self.install_dir}/{selection}.bin"] = pinned(pin)

        if ota := olimex_vdp_ota.spec_for(self.kit):
            inventory = bench_process.read(self.config["inventory"])
            entry = {"supersedes": replaceable_pending(inventory, "native_vdp"),
                     "companions": olimex_vdp_ota.verified_companions(inventory)}
            preserve_app0 = (getattr(self, "firmware_proof", None) or {}).get("preserve_app0")
            if preserve_app0:
                entry["preserved_app0"] = preserved_app0_entry(inventory, self.config, ota, self.install_custody())
            elif reuse := self.reusable_install(inventory, ota):
                entry["reuse"] = reuse
            bench_process.record(self.out / "flash-entry.json", entry)
            if not self.offboard:
                for selection in ("candidate",) if preserve_app0 else ("candidate", "restore"):
                    if selection == "candidate" and entry.get("reuse"):
                        continue
                    app = ota[f"{selection}_app"]
                    if path := olimex_vdp_ota.cached_app(ota, selection):
                        firmware_cache[selection] = olimex_vdp_ota.cache_binding(path, app)
                        bench_process.record(self.out / f"flash-{selection}-cache.json", firmware_cache[selection])
                    else:
                        payloads[olimex_vdp_ota.staging_path(self, selection)] = pinned(app)
        if getattr(self, "offboard", None):
            bench_process.record(self.out / "offboard-stage.json", self.offboard)
            return

        def existing(client, remote):
            try:
                return client.stat_entry(remote)
            except RemoteError as error:
                if error.status == 6 and error.detail in (b"\x04", b"\x05"):
                    return None
                raise

        if schema in (2, 3):
            results = [path for job in jobs for path in fixture_results(job)]
            if uart_transfer(self.kit):
                self.stage_uart(payloads, results, existing, firmware_cache=firmware_cache)
            else:
                self.stage_parallel(payloads, results, existing)
            return

        def transfer(client):
            directories = {str(PurePosixPath(remote).parent) for remote in payloads}
            directories.add(str(PurePosixPath(job["sd_result"]).parent))
            for remote in sorted(directories):
                client.make_directory(remote, parents=True)
            present = set()
            for remote, payload in payloads.items():
                if existing(client, remote) is not None:
                    if client.download(remote) != payload:
                        raise RuntimeError(f"Staging conflict at {remote}")
                    present.add(remote)
            if existing(client, job["sd_result"]) is not None:
                prior = client.download(job["sd_result"])
                with (self.out / "prior-result.txt").open("xb") as saved:
                    saved.write(prior)
                    saved.flush()
                    os.fsync(saved.fileno())
                client.remove(job["sd_result"])
            for remote, payload in payloads.items():
                if remote not in present:
                    client.upload(remote, payload, activate=True, fast=True)
                if client.download(remote) != payload:
                    raise RuntimeError(f"Independent SD readback differs: {remote}")
                print(f"Verified {remote} {sha256(payload).hexdigest()}", flush=True)

        self.listener("stage", LISTENER, transfer)

    @contextmanager
    def stage_metadata(self, label, *, boot=None):
        client = Client(self.url, self.out / f"{label}.json", timeout=12)
        try:
            if boot is not None and not client.state["sequence"]:
                client.state["boot"] = boot
            client.connect(require_fast=True)
            yield client
        finally:
            client.lock.close()

    def stage_uart(self, payloads, result_paths, existing, *, firmware_cache=None):
        managed = "incremental_stage" in self.kit
        if managed:
            self.own()
            inventory, desired = incremental_inventory(self.kit)
        else:
            inventory, desired = None, {}
        with inventory.lock() if inventory else nullcontext():
            with self.uart_listener("stage"):
                self.stage_uart_files(payloads, result_paths, existing, firmware_cache, inventory, desired)

    def stage_uart_files(self, payloads, result_paths, existing, firmware_cache, inventory, desired):
        targets = [*payloads, *result_paths]
        with self.stage_metadata("sd-stage-metadata") as client:
            uploads = dict(payloads)
            managed_uploads = {}
            deletes = []
            if inventory:
                state = inventory.load()
                boot = client.state["boot"]
                stat = lambda path: existing(client, path)
                incremental.verify_marker(inventory, client.download(inventory.marker, max_bytes=33))
                reserved = [*result_paths, *(path for path in payloads if path not in desired),
                            *(item["path"] for item in (firmware_cache or {}).values())]
                incremental.check_reserved(state, desired, reserved)
                if state["pending"]:
                    incremental.finish(inventory, state, client, stat)
                plan = incremental.plan_for(state, desired, getattr(
                    self, "job_sha256", None) or incremental.digest(self.kit))
                bench_process.record(self.out / "incremental-plan.json", plan)
                plan_sha = incremental.digest(plan)
                incremental.check_plan(stat, plan)
                uploads = {path: payload for path, payload in payloads.items() if path not in desired}
                for op in plan["operations"]:
                    if op["action"] == "upload":
                        managed_uploads[op["path"]] = op
                        uploads[op["path"]] = payloads[op["path"]]
                    elif op["action"] == "delete":
                        deletes.append(op)

            if self.reuse_stage:
                for path, payload in payloads.items():
                    metadata = existing(client, path)
                    if metadata is None or metadata[0] != len(payload) or metadata[1] & 16:
                        raise RuntimeError(f"Previously staged input differs: {path}")
                uploads.clear()
            fresh_inputs = () if self.reuse_stage else [p for p in payloads if p not in desired]
            fresh_results = () if self.report_base and "human_start" not in self.kit else result_paths
            for path in (*fresh_inputs, *fresh_results):
                if existing(client, path) is not None:
                    raise RuntimeError(f"UART staging requires a fresh target: {path}")
            for directory in sorted({str(PurePosixPath(path).parent) for path in targets}):
                client.make_directory(directory, parents=True)

            if inventory:
                for i, op in enumerate(plan["operations"]):
                    if op["action"] != "rename":
                        continue
                    self.stage_sd_mutation(inventory, state, op, plan_sha, client, stat, f"rename-{i}")

            display = TransferDisplay(client, self.out / "sd-stage-display", download=False,
                                      count=len(uploads), total=sum(map(len, uploads.values())))

        with display:
            for number, (path, payload) in enumerate(uploads.items()):
                label = f"stage-file-{number:02d}"
                source = self.out / f"{label}.bin"
                with source.open("xb") as stream:
                    stream.write(payload)
                display.start_file(path, len(payload))
                op = managed_uploads.get(path)
                if op:
                    incremental.begin(inventory, state, op, self.out / f"{label}.receipt.json", plan_sha)
                result = self.staged_uart(label, "put", path, source=source, activate=True)
                if result["bytes"] != len(payload) or result["payload_carrier"] != "uart":
                    raise RuntimeError(f"Staged receipt differs from the planned UART upload: {path}")
                bench_process.record(self.out / f"{label}.receipt.json", {
                    "target": path, "payload_carrier": result["payload_carrier"], "activated": True,
                    "bytes": result["bytes"], "id": result["id"],
                    "source_sha256": sha256(payload).hexdigest(), "result": result,
                    **({"incremental": state["pending"]} if op else {}),
                })
                display.finish_file(result["bytes"])
                if op:
                    with self.stage_metadata(f"{label}-verify", boot=boot) as client:
                        incremental.finish(inventory, state, client, lambda path: existing(client, path))

        if deletes:
            with self.stage_metadata("sd-stage-retire", boot=boot) as client:
                for i, op in enumerate(deletes):
                    self.stage_sd_mutation(inventory, state, op, plan_sha, client,
                                           lambda path: existing(client, path), f"delete-{i}")

    def stage_sd_mutation(self, inventory, state, op, plan_sha, client, stat, label):
        incremental.check_plan(stat, {"operations": [op]})
        incremental.begin(inventory, state, op, self.out / f"{label}.applied.json", plan_sha)
        if op["action"] == "rename":
            client.move(op["source"], op["path"])
        else:
            client.remove(op["path"])
        incremental.acknowledge(state)
        incremental.finish(inventory, state, client, stat)

    def stage_parallel(self, payloads, result_paths, existing, *, require_uart=False):
        both = self.kit.get("schema", DEFAULT_SCHEMA) == 3
        if not require_uart:
            capabilities = self.get("/sd/fast")
            if capabilities.get("parallel_required_supported") is not True:
                raise RuntimeError("P4 does not support required parallel uploads")
            if both and capabilities.get("parallel_get_required_supported") is not True:
                raise RuntimeError("P4 does not support required parallel downloads")
        self.start_listener("stage", LISTENER if require_uart else PARALLEL_LISTENER)
        targets = [*payloads, *result_paths]
        client = Client(self.url, self.out / "sd-stage-metadata.json", timeout=12)
        try:
            client.connect(require_fast=True)
            hello = client.rpc(1)
            required = 0x180 if both else 0x80
            caps = struct.unpack_from("<H", hello, 6)[0] if len(hello) == 8 else None
            if require_uart and (caps is None or caps & 0x180):
                raise RuntimeError("The foreground listener is not UART-only")
            if not require_uart and (caps is None or caps & required != required):
                raise RuntimeError("The foreground listener lacks the required parallel capabilities")
            for directory in sorted({str(PurePosixPath(path).parent) for path in targets}):
                if self.reuse_stage is None:
                    client.make_directory(directory, parents=True)
            for path in targets:
                remote = existing(client, path)
                if self.reuse_stage is not None and path in payloads:
                    if remote is None or remote[1] & 16 or remote[0] != len(payloads[path]):
                        raise RuntimeError(f"Previously staged file is missing or differs in size: {path}")
                elif remote is not None:
                    raise RuntimeError(f"Staging requires a fresh target: {path}")
        finally:
            client.lock.close()

        uploads = payloads.items() if self.reuse_stage is None else ()
        carrier = {"require_uart": True} if require_uart else {"require_parallel": True}
        for number, (path, payload) in enumerate(uploads):
            prefix = self.out / f"stage-file-{number:02d}"
            source = prefix.with_suffix(".bin")
            with source.open("xb") as stream:
                stream.write(payload)
            staged = StagedClient(self.url, prefix.with_suffix(".json"))
            try:
                result = staged.begin("put", path, source=source, activate=True, **carrier)
                bench_process.record(prefix.with_suffix(".receipt.json"),
                                     {"target": path, "result": result})
            finally:
                staged.close()

        self.exit_staged_listener("stage")

    def exit_staged_listener(self, label):
        # A staged job establishes its own listener session. Never issue EXIT
        # from the direct client used before staging.
        client = Client(self.url, self.out / f"sd-{label}-exit.json", timeout=12)
        try:
            client.connect(require_fast=True)
            client.rpc(11)
            self.idle()
            self.keyboard()
        finally:
            client.lock.close()

    def update_inventory(self, inventory):
        target = Path(self.config["inventory"])
        temporary = target.with_name(f".{target.name}.{time.time_ns()}.tmp")
        bench_process.record(temporary, inventory)
        temporary.replace(target)

    def firmware(self, component, selection, *, retry=False, job_root=None):
        if component == "mainboard" and (ota := olimex_vdp_ota.spec_for(self.kit)):
            if retry:
                raise RuntimeError("The Agon Flash backend does not retry firmware writes")
            self.firmware_ota(ota, selection, job_root or self.out.parent)
            return
        spec = self.kit["firmware"][component]
        inventory = bench_process.read(self.config["inventory"])
        if not retry and (receipt := self.production_receipt(inventory, component, spec, selection)):
            self.record_firmware_reuse(receipt)
            return
        self.validate_ports()
        self.idle()
        before = self.keyboard()
        image = pinned(spec[f"{selection}_write"])
        original = spec.get(f"{selection}_app", spec[f"{selection}_write"])
        role, hash_field = INVENTORY[component]
        inventory = bench_process.read(self.config["inventory"])
        pending = replaceable_pending(inventory, role)
        if retry:
            original_attempt = self.out.parent / f"install-{component}"
            if (not pending or pending["component"] != role or
                    pending["selection"] != "candidate" or
                    Path(pending["operation"]).resolve() != original_attempt.resolve() or
                    pending["write_sha256"] != sha256(image).hexdigest()):
                raise RuntimeError(f"The firmware record does not bind the original {component} failure")

        bench_process.record(self.out / "inventory-before.json", inventory)

        def begin():
            inventory["pending_operation"] = {
                "component": role, "selection": selection, "operation": str(self.out),
                "write_sha256": sha256(image).hexdigest(), "recorded_epoch": time.time(),
            }
            if pending:
                inventory["pending_operation"]["supersedes"] = pending["operation"]
            inventory["ready_claim"] = False
            self.update_inventory(inventory)

        if component == "emos":
            cached_rom = standard_emos_path(spec[f"{selection}_write"])
            sd_rom = cached_rom or f"{self.install_dir}/{selection}.bin"
            mode = getattr(self, "firmware_proof", None)
            if mode and selection in mode.get("mos_status", []):
                root = job_root or self.out.parent
                olimex_vdp_ota.require_staged_file(root, mode["tool_sd"], mode["tool"])
                result = firmware_status.flash_mos(self, mode["tool_sd"], sd_rom, image, begin)
            else:
                olimex_vdp_ota.check_updater(self, rom=None if cached_rom else sd_rom)
                result = flash_mos(self, sd_rom, image, begin)
        else:
            table = pinned(spec["partition_table"])
            if component == "p4":
                result = olimex_p4_app.replace(self, spec, image, table, before["boot"],
                                              begin)
            else:
                result = flash_application(
                    component, self.c["ports"][0],
                    self.config["mainboard_mac"], spec, image, table, self.out, begin)
                if result.read_bytes() != image:
                    raise RuntimeError("Independent mainboard application readback differs")
                bench_process.record(self.out / "write-verified.json", {
                    "bytes": len(image), "write_sha256": sha256(image).hexdigest(),
                })
                olimex_p4_app.reboot_pair(self, before["boot"])
            self.cli("after-flash-mos")
            self.validate_ports()

        if component in ("p4", "emos"):
            proof = bench_process.read(result)
            evidence = {"verification_method": proof["method"], "verification_evidence": str(result.resolve())}
        else:
            evidence = {"readback": str(result)}

        receipt = {
            **evidence,
            "component": role, "selection": selection, "sha256": original["sha256"],
            "verified_extent_sha256": sha256(image).hexdigest(),
            "verified_extent_bytes": len(image), "bytes": original["bytes"],
            "boot_cli_ready": True, "verified_epoch": time.time(),
            "status": "verified-standard" if selection == "restore" else "verified-exception",
            "custody": self.install_custody(),
        }
        receipt["verification_receipt"] = str(self.out / "independent-verification.json")
        bench_process.record(receipt["verification_receipt"], receipt)
        inventory["components"][hash_field] = original["sha256"]
        inventory[role] = dict(receipt, prior=inventory.get(role))
        inventory["pending_operation"] = None
        inventory["recorded_epoch"] = time.time()
        inventory["source"] = "Olimex operator verified write and CLI"
        self.update_inventory(inventory)

    def install_custody(self):
        path = self.config.get("report_lease_state")
        owner = getattr(self, "operator", None)
        if path and owner:
            return {"lease": reports.lease(path, owner), "mainboard": self.config["mainboard_mac"]}

    def production_receipt(self, inventory, component, spec, selection):
        bound = check_inventory_board(inventory, self.config)
        if inventory.get("pending_operation"):
            return None
        role, field = INVENTORY[component]
        entry = inventory.get(role, {})
        handed_back = bound and inventory.get("ready_claim") is True and entry.get("status") == "verified-standard"
        custody = entry.get("custody")
        if not handed_back and (component == "mainboard" or not custody or custody != self.install_custody()):
            return None
        standard = bench_process.read(ROOT / "docs/olimex-firmware-standard.json")
        if component == "mainboard":
            pin = spec[f"{selection}_app"]
            release = standard["vdp"]
            if (pin["sha256"] != entry.get("sha256")
                    or spec[f"{selection}_slot"] not in (None, entry.get("slot"))):
                return None
            if ((pin["bytes"], pin["sha256"]) != (release["bytes"], release["sha256"])
                    and not olimex_vdp_ota.card_image(pin, "vdp")):
                return None
            try:
                proof = olimex_vdp_ota.installed(inventory, spec, selection)
            except (OSError, KeyError, ValueError, RuntimeError):
                return None
            table = pinned(spec["partition_table"]).ljust(0x1000, b"\xff")
            if proof.get("partition_table_sha256") == sha256(table).hexdigest():
                return proof["verification_receipt"]
            return None

        release = standard[component]
        write = spec[f"{selection}_write"]
        pin = spec.get(f"{selection}_app", write)
        if component == "p4":
            if (spec["partition_table"]["sha256"] != release["partition_table_pin"]["sha256"]
                    or write["sha256"] != release["write_pin"]["sha256"]):
                return None
            release = release["application_pin"]
        if pin["sha256"] != inventory["components"].get(field):
            return None
        if ((pin["bytes"], pin["sha256"]) != (release["bytes"], release["sha256"])
                and (component != "emos" or not olimex_vdp_ota.card_image(pin, "emos"))):
            return None
        try:
            proof = bench_process.read(entry["verification_receipt"])
        except (OSError, KeyError, ValueError):
            return None
        required = {"component": role, "sha256": pin["sha256"], "bytes": pin["bytes"],
                    "verified_extent_sha256": write["sha256"], "verified_extent_bytes": write["bytes"],
                    "boot_cli_ready": True}
        if not all(entry.get(key) == proof.get(key) == value for key, value in required.items()):
            return None
        path = Path(entry["verification_receipt"])
        if not handed_back:
            if proof.get("custody") != custody:
                return None
            parent = path.parent
            supervisor = bench_process.read(parent / "supervisor-started.json")
            bench_process.verify_child(parent, supervisor["argv"])
        return str(path)

    def record_firmware_reuse(self, receipt):
        bench_process.record(self.out / "reused-install.json", {"verification_receipt": receipt})

    def reusable_install(self, inventory, spec, selection="candidate"):
        if path := self.production_receipt(inventory, "mainboard", spec, selection):
            if all(self.production_receipt(inventory, component, partner, "candidate")
                   for component, partner in self.kit["firmware"].items() if component != "mainboard"):
                return path
        entry = inventory.get("native_vdp") or {}
        custody = self.install_custody()
        if (not custody or inventory.get("pending_operation") or entry.get("custody") != custody
                or entry.get("sha256") != spec[f"{selection}_app"]["sha256"]
                or spec[f"{selection}_slot"] not in (None, entry.get("slot"))):
            return None
        proof = olimex_vdp_ota.installed(inventory, spec, selection)
        if (proof.get("custody") != custody or
                proof.get("companions") != olimex_vdp_ota.companion_pins(inventory)):
            return None
        path = Path(proof["verification_receipt"])
        parent = path.parent
        supervisor = bench_process.read(parent / "supervisor-started.json")
        bench_process.verify_child(parent, supervisor["argv"])
        return str(path)

    def firmware_ota(self, spec, selection, root, *, verify_only=False):
        inventory = bench_process.read(self.config["inventory"])
        check_inventory_board(inventory, self.config)
        companions = olimex_vdp_ota.verified_companions(inventory)
        stage = root / "stage" / "flash-entry.json"
        durable = selection == "restore" and getattr(self, "production_return", False)
        entry = bench_process.read(stage) if not durable else {"companions": companions}
        mode = getattr(self, "firmware_proof", None) or {}
        stock_switch = mode.get("stock_switch")
        preserved_selection = mode.get("preserve_app0") and selection == "restore"
        if stock_switch and durable:
            raise RuntimeError("Scripted FLASH requires the original staged job")
        if mode.get("preserve_app0") and not verify_only:
            if selection == "candidate":
                if preserved_app0_entry(inventory, self.config, spec, self.install_custody()) != entry.get("preserved_app0"):
                    raise RuntimeError("Preserved app0 entry proof changed after staging")
            else:
                original = entry["preserved_app0"]
                proof = olimex_vdp_ota.installed(inventory, spec, "candidate")
                if stock_switch:
                    custody = self.install_custody()
                    path = Path(proof["verification_receipt"]).resolve()
                    installed_here = path in {
                        (root / phase / "independent-verification.json").resolve()
                        for phase in ("install-mainboard", "verify-candidate")
                    }
                    if not custody or proof.get("custody") != custody or not installed_here:
                        raise RuntimeError("Stock switch needs this job's verified app1 under its current lease")
                if (original["slot"] != 0 or original["sha256"] != spec["restore_app"]["sha256"]
                        or reports.digest(Path(original["receipt"])) != original["receipt_sha256"]):
                    raise RuntimeError("Preserved app0 identity differs from staged proof")
        if not verify_only and selection == "candidate" and entry.get("supersedes") != inventory.get("pending_operation"):
            raise RuntimeError("Pending firmware operation changed after staging")
        pending = replaceable_pending(inventory, "native_vdp")
        if not verify_only and selection == "candidate" and entry.get("reuse"):
            if self.reusable_install(inventory, spec) != entry["reuse"]:
                raise RuntimeError("Installation changed after staging for reuse")
            self.record_firmware_reuse(entry["reuse"])
            return
        if not verify_only and selection == "restore":
            if path := self.production_receipt(inventory, "mainboard", spec, selection):
                self.record_firmware_reuse(path)
                return
            if olimex_vdp_ota.card_image(spec["restore_app"], "vdp"):
                if path := self.reusable_install(inventory, spec, "restore"):
                    self.record_firmware_reuse(path)
                    return
        expected_companions = dict(entry["companions"])
        if mode := getattr(self, "firmware_proof", None):
            for role, field in olimex_vdp_ota.COMPANIONS.items():
                if partner := self.kit["firmware"].get(role):
                    pin = partner["candidate_app"] if role == "p4" else partner["candidate_write"]
                    expected_companions[field] = pin["sha256"]
            if (selection in mode.get("runtime", []) or selection in mode.get("vdp_status", [])
                    or (stock_switch and preserved_selection and not verify_only)):
                olimex_vdp_ota.require_staged_file(root, mode["tool_sd"], mode["tool"])
        if expected_companions != companions:
            raise RuntimeError("The production P4 or EMOS identity changed after staging")
        app = spec[f"{selection}_app"]
        image = pinned(app)
        table = pinned(spec["partition_table"])
        slot = spec[f"{selection}_slot"]
        if durable:
            path = olimex_vdp_ota.production_path(app)
            olimex_vdp_ota.require_cache_receipt(path, app)
        elif not preserved_selection:
            olimex_vdp_ota.stage_proof(self, root, selection, app)
        self.validate_ports()
        self.idle()
        bench_process.record(self.out / "inventory-before.json", inventory)

        def begin():
            if bench_process.read(self.config["inventory"]) != inventory:
                raise RuntimeError("Firmware inventory changed before FLASH confirmation")
            inventory["pending_operation"] = {
                "component": "native_vdp", "selection": selection, "operation": str(self.out),
                "write_sha256": app["sha256"], "method": method, "slot": slot,
                "recorded_epoch": time.time(),
            }
            if pending:
                inventory["pending_operation"]["supersedes"] = pending["operation"]
            inventory["ready_claim"] = False
            self.update_inventory(inventory)

        method = "agon-flash-stock-select" if preserved_selection else "agon-flash-v1.9"
        if verify_only:
            original = root / ("install-mainboard" if selection == "candidate" else "restore-mainboard")
            failed_sync = original / "usb-sync-03.json"
            if not failed_sync.exists() or bench_process.read(failed_sync).get("retryable") is not True:
                raise RuntimeError("Verification-only retry requires a recorded transient sync failure")
            if (not pending or Path(pending["operation"]).resolve() != original.resolve()
                    or pending["selection"] != selection or pending["write_sha256"] != app["sha256"]
                    or pending["slot"] != slot or pending["method"] != method):
                action = "selection" if method == "agon-flash-stock-select" else "write"
                raise RuntimeError(f"Verification retry requires the same pending {action}, slot and incoming image")
            if method == "agon-flash-stock-select":
                if bench_process.read(original / "stock-switch.json")["restart_at"] is None:
                    raise RuntimeError("Original stock selector restart is missing")
            elif (bench_process.read(original / "ota-reboot-announced.json") !=
                  {"checksum_ok": True, "reboot_announced": True} or
                  not bench_process.read(original / "after-flash-mos.json").get("prompt")):
                raise RuntimeError("Original FLASH completion or MOS return is missing")
            selected, boot = olimex_vdp_ota.compact_verify(self, slot, table, image)
        elif preserved_selection and stock_switch:
            selected, boot = olimex_vdp_ota.switch_stock(
                self, mode["tool_sd"], slot, table, image, begin, stack_window=mode.get("stack_window"))
        else:
            selected, boot = olimex_vdp_ota.replace(self, spec, selection, image, table, begin)
        nonce = selected.get("runtime_boot_nonce")
        if nonce and (inventory.get("native_vdp") or {}).get("runtime_boot_nonce") == nonce:
            raise RuntimeError("New VDP firmware proof repeats the previous VDP boot nonce")
        slot = selected["slot"]
        if bench_process.read(self.config["inventory"]) != inventory:
            raise RuntimeError("Firmware inventory changed during FLASH verification")
        receipt_path = self.out / "independent-verification.json"
        receipt = {
            **selected,
            "component": "native_vdp", "selection": selection, "method": method,
            "verified_extent_sha256": app["sha256"], "verified_extent_bytes": app["bytes"],
            "boot_cli_ready": True, "mos_boot": boot,
            "companions": companions, "verified_epoch": time.time(),
            "verification_receipt": str(receipt_path.resolve()),
            "status": "verified-standard" if selection == "restore" else "verified-exception",
            "custody": self.install_custody(),
        }
        olimex_vdp_ota.require_image(receipt, spec, selection)
        bench_process.record(receipt_path, receipt)
        inventory["components"]["native_vdp_sha256"] = app["sha256"]
        inventory["native_vdp"] = dict(receipt, prior=inventory.get("native_vdp"))
        inventory["pending_operation"] = None
        inventory["recorded_epoch"] = time.time()
        inventory["source"] = "Olimex Agon Flash with independent selected-image and MOS verification"
        inventory["next_preparation"] = f"Mainboard verified on app{slot}. Confirm slot before any slot-specific job."
        self.update_inventory(inventory)

    def invoke(self, phase="run", *, defer_results=False):
        if "incremental_stage" in self.kit:
            inventory, desired = incremental_inventory(self.kit)
            state = inventory.load()
            if state["pending"] or state["files"] != desired:
                raise RuntimeError("Managed inputs changed after staging. Use a fresh stage before invocation.")
        preload = phase == "preload"
        enter_cwd = phase == "enter-cwd"
        human_phase = {"preload": "preload", "enter-cwd": "stage-only"}.get(phase)
        if human_phase != self.kit.get("human_start"):
            raise ValueError("Smith owns fixture invocation for this job")
        job = self.kit["fixtures"][0] if human_phase else fixture_runs(self.kit)[phase]
        named = "fixtures" in self.kit
        if ota := olimex_vdp_ota.spec_for(self.kit):
            inventory = bench_process.read(self.config["inventory"])
            folder = self.out.parent / "install-mainboard"
            if (self.out.parent / "verify-candidate" / "complete.json").is_file():
                folder = self.out.parent / "verify-candidate"
            reuse = folder / "reused-install.json"
            receipt = folder / "independent-verification.json"
            if reuse.exists():
                receipt = Path(bench_process.read(reuse)["verification_receipt"])
                if self.reusable_install(inventory, ota) != str(receipt):
                    raise RuntimeError("The reused install no longer matches the verified firmware inventory")
            olimex_vdp_ota.installed(inventory, ota, "candidate", receipt_path=receipt)
        handoff = job.get("listener_handoff")
        offboard = getattr(self, "offboard", None)
        leave_reports = bool(offboard or defer_results)
        if defer_results and (not named or human_phase or handoff):
            raise ValueError("Deferred results require a named automated fixture without listener handoff")
        output_dir = self.out / "results" if named else self.out
        if named:
            output_dir.mkdir()
        transcript_file = "vdp-usb.bin" if named else "mainboard-serial.bin"
        self.validate_ports()
        if not leave_reports:
            self.idle()
        self.keyboard()
        publication = None
        if self.report_base and not human_phase and uart_transfer(self.kit):
            publisher = self.publication(job)
            context = nullcontext(None) if offboard else self.uart_listener("report-paths", check_startup=False)
            with context as client:
                publication = publisher.prepare(self.out, self.job_sha256, self.report_fence(), client,
                                                self.discard, offboard=offboard["verification_sha256"] if offboard else None)
        attempt = None
        if self.reports:
            stage = bench_process.read(self.out.parent / "stage/report-stage.json")
            attempt = self.reports.prepare(phase, job, stage, token=publication["token"] if publication else None)
        with open_passive_serial(self.c["ports"][0], timeout=0.2) as reader:
            with (output_dir / transcript_file).open("xb") as transcript:
                observer = Observer(reader, transcript, self.type_line)
                self.type_line("mirror-on", "VDU 2")
                prompt = observer.witness()
                if named:
                    if not prompt.startswith(b"/"):
                        raise RuntimeError("The Legacy prompt does not show the entry directory")
                    entry = prompt[:-2].decode("ascii")
                    if (not re.fullmatch(r"/[A-Za-z0-9_./-]*", entry)
                            or str(PurePosixPath(entry)) != entry
                            or ".." in PurePosixPath(entry).parts):
                        raise RuntimeError("The Legacy prompt cannot be used to restore its directory")
                    prompt = observer.change_directory("enter-cwd", job["cwd"], prompt)
                if enter_cwd:
                    observer.mirror_off(prompt)
                    bench_process.record(self.out / "enter-cwd.json", {
                        "cwd": job["cwd"], "prompt": prompt.decode("ascii"),
                        "entry_directory": entry,
                    })
                    return
                observer.quiet_load(f"LOAD {job['sd_program']} &{job['address']}", prompt)
                if preload:
                    observer.mirror_off(prompt)
                    bench_process.record(self.out / "preload.json", {
                        "sd_program": job["sd_program"], "address": job["address"],
                        "prompt": prompt.decode("ascii"), "entry_directory": entry,
                    })
                    return
                if handoff:
                    observer.mirror_off(prompt, "mirror-off-run")
                    self.idle()
                    status = observer.run_to_listener(handoff["sd_path"], job["seconds"], job["uart_end"],
                                                      lambda: self.get("/sd/status"))
                    bench_process.record(self.out / "run-witness.json", {
                        "listener": status, "uart_end": job["uart_end"]["line"],
                    })
                    self.collect_results(job, output_dir, named, listener_online=True)
                    self.type_line("mirror-resume", "VDU 2")
                    returned = observer.witness("post-run-witness")
                    if returned.lower() != prompt.lower():
                        raise RuntimeError("MOS returned to a different directory after the fixture")
                    prompt = returned
                elif attempt:
                    if self.reports.fence() != attempt["fence"]:
                        raise RuntimeError("Custody or boot changed before RUN")
                    argument = " " + attempt["token"] if attempt["mode"] == "token-v1" else ""
                    command = f"RUN &{job['address']}{argument}"
                    transcript_start = transcript.tell()
                    report_verdict = self.reports.config.get("verdict") == "report"
                    success = None if report_verdict else job["success"]
                    witness = observer.run_report(command, prompt, success, job["failure"], job["seconds"])
                    if report_verdict and self.reports.fence() != attempt["fence"]:
                        raise RuntimeError("Custody or boot changed during RUN")
                    transcript.flush()
                    os.fsync(transcript.fileno())
                    path = output_dir / transcript_file
                    witness.update(transcript_bytes=path.stat().st_size, transcript_start=transcript_start,
                                   transcript_sha256=reports.digest(path),
                                   token=attempt["token"], command=command, prompt=prompt.decode("ascii"))
                    reports.publish(self.out / "report-run.json", witness)
                else:
                    if publication and publication["fence"] != self.report_fence():
                        raise RuntimeError("Reservation or boot changed before fixture dispatch")
                    observer.run(f"RUN &{job['address']}", prompt, job["success"].encode(),
                                 job["failure"].encode(), job["seconds"], uart_end=job.get("uart_end"),
                                 mirror_off=job.get("run_mirror") == "off")
                if leave_reports and not attempt:
                    returned = observer.witness("post-run-witness")
                    if returned.lower() != prompt.lower():
                        raise RuntimeError("MOS returned to a different directory after the fixture")
                    receipt = "offboard-results.json" if offboard else "deferred-results.json"
                    bench_process.record(self.out / receipt, {
                        "success_line": job["success"], "post_run_prompt": returned.decode("ascii"),
                        "reports": fixture_results(job),
                        "collection": "pending-physical-collection" if offboard else "pending-collection",
                    })
                if named:
                    prompt = observer.change_directory("restore-cwd", entry, prompt)
                observer.mirror_off(prompt)

        if publication:
            if publication["fence"] != self.report_fence():
                raise RuntimeError("Reservation or boot changed during the fixture")
            reports.publish(self.out / "workload.json", {"token": publication["token"],
                            "outcome": witness["outcome"] if attempt else "passed"})
        if attempt and defer_results:
            reports.publish(self.out / "reports-pending.json", {
                "attempt": attempt["token"], "paths": attempt["paths"], "collection": "pending-pc-copy",
            })
            if witness["outcome"] == "failed":
                raise RuntimeError("Fixture failed; report collection is pending")
        elif attempt:
            self.finish_reports(self.out, job, attempt, witness)
        elif not handoff and not leave_reports:
            self.collect_results(job, output_dir, named)
            if publication:
                self.publish_ordinary(self.out, job, output_dir)
                with self.uart_listener("report-cleanup", check_startup=False) as client:
                    self.publication(job).clean_collected(client, publication)

    def report_fence(self):
        custody = self.install_custody()
        if custody:
            fence = dict(custody, agon_boot=status(self.url)["boot"])
            if not self.offboard:
                fence["p4_boot"] = self.get("/sd/fast")["boot"]
            return fence

    def publication(self, job):
        if "results" not in job:
            job = dict(job, cwd=str(PurePosixPath(job["sd_program"]).parent), results=fixture_results(job))
        board = self.config["mainboard_mac"] + self.kit.get("incremental_stage", {}).get("card_id", "")
        return ReportSet(self.report_base, board, job)

    def publish_ordinary(self, origin, job, files_dir):
        attempt = bench_process.read(origin / "publication-attempt.json")
        if (attempt["manifest"] != self.job_sha256 or bench_process.read(origin / "workload.json")
                != {"outcome": "passed", "token": attempt["token"]}):
            raise RuntimeError("Report collection requires the original successful RUN")
        self.publication(job).publish(attempt, {path: files_dir / (PurePosixPath(path).name if "results" in job else "result.txt")
                                               for path in fixture_results(job)})

    def finish_reports(self, origin, job, attempt, witness):
        valid = self.reports.collect(origin, job, attempt, witness)
        if self.report_base and valid and witness["outcome"] != "failed":
            publication = bench_process.read(origin / "publication-attempt.json")
            self.publication(job).publish(publication, {
                path: origin / f"report-{i:02d}" / PurePosixPath(path).name
                for i, path in enumerate(job["results"])})
        if witness["outcome"] == "failed" or not valid:
            raise RuntimeError("Fixture or report failed; see the attempt and per-report receipts")

    def collect_results(self, job, output_dir, named, *, listener_online=False, original=None):
        result_path = self.out / "result.txt"
        def check_result():
            if result_path.read_bytes().decode("ascii").splitlines() != job["expected_agon"]:
                raise RuntimeError("Agon fixture result differs")

        if uart_transfer(self.kit):
            if listener_online:
                raise RuntimeError("UART results need a fresh UART-only listener")

            with self.uart_listener("collect", check_startup=False) as client:
                paths = fixture_results(job)
                sizes = {}
                if client.state.get("features", 0) & DISPLAY_CAPABILITY:
                    for path in paths:
                        size, attributes = client.stat_entry(path)
                        if attributes & 0x10:
                            raise RuntimeError(f"Fixture result is a directory: {path}")
                        sizes[path] = size
                display = TransferDisplay(client, self.out / "sd-collect-display", download=True,
                                          count=len(paths), total=sum(sizes.values()))
                with display:
                    for number, path in enumerate(paths, start=1):
                        channel = f"sd-collect-{number:02d}" if named else "sd-collect"
                        destination = output_dir / PurePosixPath(path).name if named else result_path
                        if original:
                            prior = [original, *sorted(original.parent.glob(f"collect-{original.name}-*"))]
                            for folder in prior:
                                receipt = folder / f"{channel}.receipt.json"
                                source = (folder / "results" if folder == original else folder) / destination.name
                                if folder == self.out or not receipt.is_file() or not source.is_file():
                                    continue
                                saved = bench_process.read(receipt)
                                if (saved["target"] == path and saved.get("sha256") == reports.digest(source)
                                        and saved["bytes"] == source.stat().st_size and saved["bytes"] > 0):
                                    os.link(source, destination)
                                    bench_process.record(self.out / receipt.name, saved)
                                    break
                            if destination.exists():
                                continue
                        display.start_file(path, sizes.get(path))
                        result = self.staged_uart(channel, "get", path, destination=destination)
                        bench_process.record(self.out / f"{channel}.receipt.json", {**result, "target": path, "sha256": reports.digest(destination)})
                        display.finish_file(result["bytes"])
                        if named and not result["bytes"]:
                            raise RuntimeError(f"Fixture produced an empty report: {path}")
                if not named:
                    check_result()
        elif self.kit.get("schema", DEFAULT_SCHEMA) == 3:
            if not listener_online:
                self.start_listener("collect", PARALLEL_LISTENER)
            for number, path in enumerate(fixture_results(job), start=1):
                channel = f"sd-collect-{number:02d}" if named else "sd-collect"
                destination = output_dir / PurePosixPath(path).name if named else result_path
                staged = StagedClient(self.url, self.out / f"{channel}.json")
                try:
                    receipt = staged.begin("get", path, destination=destination,
                                           require_parallel=True)
                    bench_process.record(self.out / f"{channel}.receipt.json", receipt)
                finally:
                    staged.close()
                if named and destination.stat().st_size == 0:
                    raise RuntimeError(f"Fixture produced an empty report: {path}")
            if not named:
                check_result()
            self.exit_staged_listener("collect")
        else:
            def collect(client):
                result_path.write_bytes(client.download(job["sd_result"]))
                check_result()

            self.listener("collect", LISTENER, collect)
        if "p4_probe" in job:
            probe = self.out / "p4-probe.py"
            probe.write_bytes(pinned(job["p4_probe"]))
            with (self.out / "p4-result.txt").open("xb") as log:
                subprocess.run([sys.executable, str(probe), self.url], stdout=log,
                               stderr=subprocess.STDOUT, check=True, timeout=20)
            if (self.out / "p4-result.txt").read_text().splitlines() != job["expected_p4"]:
                raise RuntimeError("P4 fixture result differs")

    def handback(self, restores=None):
        if self.kit.get("flashproof", {}).get("preserve_app0"):
            standard = bench_process.read(ROOT / "docs/olimex-firmware-standard.json")["vdp"]
            if self.kit["firmware"]["mainboard"]["restore_app"]["sha256"] != standard["sha256"]:
                raise RuntimeError("The preserved trial image is outside the current production handback")
        if restores is None:
            restores = {c: self.out.parent / f"restore-{c}" for c in self.kit["firmware"]}
        verified_restore = self.out.parent / "verify-restore"
        if (verified_restore / "complete.json").is_file() and "mainboard" in restores:
            restores["mainboard"] = verified_restore
        self.verify_mos("handback-mos")
        self.idle()
        self.validate_ports()
        inventory = bench_process.read(self.config["inventory"])
        check_inventory_board(inventory, self.config)
        if inventory.get("pending_operation"):
            raise RuntimeError("Firmware is still pending reconciliation")
        ota = olimex_vdp_ota.spec_for(self.kit)
        production_slot = None
        for component, spec in self.kit["firmware"].items():
            folder = restores.get(component)
            receipt = folder / "independent-verification.json" if folder is not None else None
            if folder is not None and (reuse := folder / "reused-install.json").is_file():
                receipt = Path(bench_process.read(reuse)["verification_receipt"])
                role, _ = INVENTORY[component]
                if receipt != Path(inventory[role]["verification_receipt"]):
                    raise RuntimeError(f"Reused production verification changed for {role}")
            if spec is ota:
                verified = olimex_vdp_ota.installed(inventory, ota, "restore", receipt_path=receipt)
                production_slot = verified["slot"]
                continue
            role, hash_field = INVENTORY[component]
            expected = spec.get("restore_app", spec["restore_write"])["sha256"]
            if inventory["components"][hash_field] != expected:
                raise RuntimeError(f"Inventory differs from production for {role}")
            if component not in restores:
                continue
            receipt = bench_process.read(receipt)
            if (receipt["sha256"] != expected or not receipt["boot_cli_ready"]
                    or receipt["verified_extent_sha256"] != spec["restore_write"]["sha256"]):
                raise RuntimeError(f"Missing verified production restore for {role}")
        bench_process.record(self.out / "handback.json", {
            "working_legacy_cli": True, "keyboard": self.keyboard(),
            "listener_offline": True, "staged_transfer_idle": True, "serial_handles_free": True,
            "production_restores": list(restores),
            **({"production_mainboard_slot": production_slot} if ota else {}),
        })
        if self.kit["firmware"]:
            inventory["ready_claim"] = True
            if board := firmware_board(self.config):
                inventory["board_identity"] = board
            inventory["recorded_epoch"] = time.time()
            self.update_inventory(inventory)

    def recover(self, args, failed, owner, binding):
        root = self.out.parent
        history = recovery_history(args, self.kit, failed, owner, binding)
        inventory = bench_process.read(self.config["inventory"])
        pending = inventory.get("pending_operation")
        if pending and pending["component"] not in {INVENTORY[c][0] for c in self.kit["firmware"]}:
            raise RuntimeError("Unreconciled firmware operation on another component")
        if pending:
            if not pending.get("operation"):
                raise RuntimeError("Unreconciled firmware operation lacks its worker journal")
            replaceable_pending(inventory, pending["component"])
        changed, restores = [], {}
        for component in reversed(firmware_order(self.kit)):
            spec = self.kit["firmware"][component]
            role, field = INVENTORY[component]
            operation = next((phase for phase in reversed(history)
                              if phase in (f"install-{component}", f"retry-{component}",
                                           f"restore-{component}")), None)
            if (pending and pending["component"] == role or
                    operation and not operation.startswith("restore-") or
                    failed in (f"install-{component}", f"retry-{component}", f"restore-{component}")):
                changed.append(component)
            elif operation:
                restores[component] = root / operation
        bench_process.record(self.out / "plan.json", {"failed": failed, "restore": changed,
                                                     "completed": history})
        for component in changed:
            folder = self.out / f"restore-{component}"
            folder.mkdir()
            restore = Bench(self.config, self.kit, folder)
            restore.lock = self.lock
            restore.offboard = getattr(self, "offboard", None)
            if (component == "mainboard" and olimex_vdp_ota.spec_for(self.kit)
                    and not (restore.firmware_proof or {}).get("stock_switch")):
                restore.production_return = True
                restore.firmware_proof = None
                spec = self.kit["firmware"][component]
                # FLASH selects its alternate. Bind handback to the actual verified slot.
                spec["restore_slot"] = None
                restore.firmware(component, "restore", job_root=root)
            else:
                restore.firmware(component, "restore", job_root=root)
            restores[component] = folder
        self.handback(restores)

    def perform(self, phase, *, recovery=None, resume_reports=None, defer_results=False, collect=None):
        path = Path(self.config["operation_lock"])
        with path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.lock = lock
            if phase != "verify-mos" and "inventory" in self.config:
                check_inventory_board(bench_process.read(self.config["inventory"]), self.config)
            if self.reports:
                self.reports.custody()
            if phase == "return-production":
                self.production_return = True
                self.firmware_proof = None
                spec = self.kit["firmware"]["mainboard"]
                spec["restore_slot"] = None
                self.firmware_ota(spec, "restore", self.out.parent)
                self.handback({"mainboard": self.out})
            elif phase in ("verify-candidate", "verify-restore"):
                self.firmware_ota(self.kit["firmware"]["mainboard"], phase.split("-")[1],
                                  self.out.parent, verify_only=True)
            elif collect:
                origin, job = collect
                attempt = bench_process.read(origin / "publication-attempt.json")
                publisher = self.publication(job)
                if (origin / "published.json").exists():
                    published = bench_process.read(origin / "published.json")
                    if published["token"] != attempt["token"] or attempt["manifest"] != self.job_sha256:
                        raise RuntimeError("Published attempt identity differs")
                    bench_process.record(self.out / "collection-reused.json", published)
                    return
                owner = bench_process.read(publisher.state)
                if (self.job_sha256 != attempt["manifest"] or owner["token"] != attempt["token"]
                        or bench_process.read(origin / "workload.json") != {"token": attempt["token"], "outcome": "passed"}):
                    raise RuntimeError("The original report owner or workload differs")
                if not owner.get("archives"):
                    if not attempt["fence"] or attempt["fence"] != self.report_fence():
                        raise RuntimeError("Legacy collection needs continuous custody and boot")
                    self.collect_results(job, self.out, True, original=origin)
                    self.publish_ordinary(origin, job, self.out)
            elif resume_reports is not None:
                origin, job, attempt, witness = resume_reports
                self.validate_ports()
                self.finish_reports(origin, job, attempt, witness)
            elif recovery is not None:
                self.recover(*recovery)
            elif phase == "verify-mos":
                self.verify_mos()
            elif any(self.out.parent.glob("recover-after-*")):
                raise RuntimeError("Recovery has started in this evidence directory")
            elif phase == "stage":
                self.validate_ports()
                if self.reports:
                    fence = self.reports.fence()
                    if self.reuse_stage and fence != self.reuse_stage["fence"]:
                        raise RuntimeError("Stage reuse requires uninterrupted custody, firmware and boots")
                self.stage()
                if self.reports:
                    if self.reports.fence() != fence:
                        raise RuntimeError("Custody or boot changed during staging")
                    reports.publish(self.out / "report-stage.json", {
                        "binding": self.reports.binding, "fence": fence,
                        "reused_from": self.reuse_stage["source"] if self.reuse_stage else None,
                    })
            elif phase in ("preload", "enter-cwd") or phase in fixture_runs(self.kit):
                if defer_results:
                    self.invoke(phase, defer_results=True)
                else:
                    self.invoke(phase)
            elif phase == "handback":
                self.handback()
            else:
                operation, component = phase.split("-", 1)
                selection = "restore" if operation == "restore" else "candidate"
                self.firmware(component, selection, retry=operation == "retry")


def child_argv(args, phase, *, defer_results=False):
    argv = [sys.executable, str(Path(__file__).resolve()), "--job", str(args.job),
            "--sha256", args.sha256, "--config", str(args.config), "--out", str(args.out)]
    if getattr(args, "reuse_stage", None):
        argv.extend(("--reuse-stage", str(args.reuse_stage)))
    if getattr(args, "discard_report", None) and phase.startswith(("run-", "attempt-run-")):
        argv.extend(("--discard-report", args.discard_report))
    if option := getattr(args, "offboard_stage", None):
        argv.extend(("--offboard-stage", *option))
    if getattr(args, "replace_unverified_mainboard", False):
        argv.append("--replace-unverified-mainboard")
    if getattr(args, "close_series", False) and (phase.startswith("restore-") or phase == "handback"):
        argv.append("--close-series")
    if defer_results:
        argv.append("--defer-results")
    return [*argv, f"worker-{phase}"]


def prior_argv(args, kit, phase, supervisor):
    original = argparse.Namespace(**vars(args))
    observed = supervisor["argv"]
    original.close_series = "--close-series" in observed
    original.discard_report = None
    if "--discard-report" in observed and arm_phase(phase).startswith("run-"):
        position = observed.index("--discard-report") + 1
        if (position >= len(observed) or observed[position] != OVERWRITE_REPORTS
                and not re.fullmatch(reports.TOKEN, observed[position])):
            raise RuntimeError("Invalid report disposition in original supervisor receipt")
        original.discard_report = observed[position]
    allow_defer = arm_phase(phase).startswith("run-")
    if kit and allow_defer:
        job = fixture_runs(kit).get(arm_phase(phase))
        allow_defer = job is not None and "listener_handoff" not in job
    return child_argv(original, phase, defer_results=allow_defer and "--defer-results" in observed)


def verify_phase_argv(phase, expected, recorded):
    path_options = {"--job", "--config", "--out", "--reuse-stage", "--offboard-stage"}
    if len(recorded) != len(expected):
        raise RuntimeError(f"Original argument count differs for {phase}: "
                           f"recorded {len(recorded)}, requested {len(expected)}")
    for index, (requested, original) in enumerate(zip(expected, recorded, strict=True)):
        if requested == original:
            continue
        option = expected[index - 1] if index >= 3 else None
        if option in path_options:
            try:
                if Path(requested).samefile(original):
                    continue
            except OSError:
                pass
            raise RuntimeError(f"Original {option} file identity differs for {phase}: "
                               f"recorded {original!r}, requested {requested!r}")
        label = option if option and option.startswith("--") else f"argument {index + 1}"
        raise RuntimeError(f"Original {label} differs for {phase}: "
                           f"recorded {original!r}, requested {requested!r}")


def verify_phase_supervisor(args, phase, supervisor, owner, binding, *, kit=None):
    for field, expected in (("operator", owner), ("lease", f"chat:{owner}"), ("phase", phase)):
        recorded = supervisor["owner" if field == "operator" else field]
        if recorded != expected:
            raise RuntimeError(f"Original {field} differs for {phase}: "
                               f"recorded {recorded!r}, requested {expected!r}")
    argv = supervisor["argv"]
    verify_phase_argv(phase, prior_argv(args, kit, phase, supervisor), argv)
    recorded_binding = bench_process.read(args.out / phase / "operation-binding.json")
    # Older receipts bind the parsed configuration in the operation digest.
    if "config_sha256" in recorded_binding:
        original_sha = recorded_binding.pop("config_sha256")
        current_sha = sha256(args.config.read_bytes()).hexdigest()
        if original_sha != current_sha:
            raise RuntimeError(f"Original --config bytes differ for {phase}: "
                               f"recorded SHA-256 {original_sha}, requested {current_sha}")
    if recorded_binding != binding:
        raise RuntimeError(f"Original operation binding differs for {phase}: "
                           f"recorded {recorded_binding}, requested {binding}")
    # Keep the exact command when comparing the supervisor with its own child.
    return argv


def runtime_preflight(kit, config):
    # reboot_pair uses the runner interpreter even for a mainboard-only job.
    if {"mainboard", "p4"}.intersection(kit["firmware"]):
        from esptool import __version__
        from esptool.reset import HardReset
        if __version__ != "5.1.0" or not callable(HardReset):
            raise RuntimeError(f"{sys.executable} needs stock esptool 5.1.0 for the paired restart")
    if olimex_vdp_ota.spec_for(kit):
        mainboard_rom()
    elif "mainboard" in kit["firmware"]:
        mainboard_programmer()
    if "report_lifecycle" in kit and not Path(config["report_lease_state"]).is_absolute():
        raise ValueError("Report lifecycle requires the absolute scheduler state path")


def verify_bound_phase(args, phase, owner, binding, *, code=None, historical=False):
    folder = args.out / phase
    supervisor = bench_process.read(folder / "supervisor-started.json")
    argv = verify_phase_supervisor(args, phase, supervisor, owner, binding)
    result = bench_process.read(folder / "child-terminal.json")["returncode"]
    if code is not None and result != code:
        raise RuntimeError(f"Unexpected exit for {phase}: {result}")
    if result:
        failure = bench_process.read(folder / "blocked.json")
        if (failure["owner"], failure["lease"], failure["phase"]) != (owner, f"chat:{owner}", phase):
            raise RuntimeError(f"Unbound failure receipt for {phase}")
    elif bench_process.read(folder / "complete.json")["state"] != "completed":
        raise RuntimeError(f"Missing successful completion for {phase}")
    bench_process.verify_child(folder, argv, expected_returncode=result,
                               allow_interruption=bool(result), historical=historical)
    return result


def report_resume_names(args, run):
    name = re.compile(rf"resume-{re.escape(run)}-[0-9]{{2}}")
    names = sorted(path.name for path in args.out.iterdir() if name.fullmatch(path.name))
    if names != [f"resume-{run}-{index:02d}" for index in range(1, len(names) + 1)]:
        raise RuntimeError(f"Unexpected or out-of-order report resume for {run}")
    return names


def verify_report_run(args, run, owner, binding, *, successful):
    code = verify_bound_phase(args, run, owner, binding)
    resumes = report_resume_names(args, run)
    for index, name in enumerate(resumes):
        if code == 0 and (index or not (args.out / run / "reports-pending.json").is_file()):
            raise RuntimeError(f"Unexpected report resume after completion: {name}")
        code = verify_bound_phase(args, name, owner, binding)
    if successful and code:
        raise RuntimeError(f"No completed report collection for {run}")
    return resumes


def report_resume(args, phase, run, order, kit, owner, binding):
    if any((args.out / later).exists() for later in order[order.index(arm_phase(run)) + 1:]):
        raise RuntimeError("A successor phase already started")
    if any(args.out.glob("recover-after-*")):
        raise RuntimeError("Bench recovery has already started")
    if (verify_bound_phase(args, run, owner, binding) == 0 and
            not (args.out / run / "reports-pending.json").is_file()):
        raise RuntimeError("The original report phase already completed")
    resumes = report_resume_names(args, run)
    if not resumes or resumes[-1] != phase:
        raise RuntimeError("Use the next numbered report resume")
    for prior in resumes[:-1]:
        if verify_bound_phase(args, prior, owner, binding) == 0:
            raise RuntimeError("The report collection already completed")
    return original_report_run(args, run, kit, binding)


def original_report_run(args, run, kit, binding):
    origin = args.out / run
    attempt = bench_process.read(origin / "report-attempt.json")
    witness = bench_process.read(origin / "report-run.json")
    job = fixture_runs(kit)[arm_phase(run)]
    config = kit["report_lifecycle"]
    mode = config["mode"]
    success = "returned" if config.get("verdict") == "report" else "passed"
    argument = f" {attempt['token']}" if mode == "token-v1" else ""
    command = f"RUN &{job['address']}{argument}"
    if (attempt["phase"] != arm_phase(run) or attempt["mode"] != mode or attempt["binding"] != binding
            or attempt["program"] != job["sd_program"] or attempt["fixture"] != job["agon"]["sha256"]
            or attempt["paths"] != job["results"]
            or not re.fullmatch(reports.TOKEN, attempt["token"]) or witness["token"] != attempt["token"]
            or witness["command"] != command or witness["outcome"] not in (success, "failed")
            or bench_process.read(origin / "dispatch-run.json")["command"] != command):
        raise RuntimeError("The original RUN and report attempt do not agree")
    return origin, job, attempt, witness


def operation_binding(args, config, *, offboard=None):
    binding = {"cwd": str(Path.cwd()), "job_sha256": args.sha256, "config": config,
               "reset_config_sha256": sha256(Path(config["reset_config"]).read_bytes()).hexdigest()}
    if offboard:
        binding["offboard_stage"] = offboard
    if getattr(args, "replace_unverified_mainboard", False):
        binding["replace_unverified_mainboard"] = True
    return {"sha256": sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest()}


def report_base(args, kit):
    if spec := kit.get("incremental_stage"):
        return Path(spec["receipt"]).resolve().parent / "reports"
    folder = args.job.resolve().parent
    project = next((p for p in (folder, *folder.parents) if (p / ".git").exists()), None)
    if project is None:
        return folder / "bench-reports"

    # Prefer a project-wide destination even when the job lives in a task silo.
    # Some projects keep their build tree under a component or emulator folder.
    roots = [project / "build", project / ".build"]
    for path in (folder, *folder.parents):
        if path == project:
            break
        if path.name in ("build", ".build") or path.name.endswith("-build"):
            roots.append(path)
    for root in dict.fromkeys(roots):
        base = root / "reports" if root.name.endswith("-build") else root / "olimex/reports"
        ignored = subprocess.run(["git", "-C", str(project), "check-ignore", "-q", "--",
                                  str(base.relative_to(project)) + "/"])
        if ignored.returncode == 0:
            return base
        if ignored.returncode != 1:
            ignored.check_returncode()

    # Keep older projects without a build ignore rule usable. Scope the
    # ignore file to generated reports; the rest of their build stays visible.
    base = project / "build/olimex/reports"
    base.mkdir(parents=True, exist_ok=True)
    try:
        with (base / ".gitignore").open("x") as stream:
            stream.write("*\n")
    except FileExistsError:
        pass
    return base


def import_reports(args, phase, run, kit, config):
    job = fixture_runs(kit).get(arm_phase(run))
    if not job or kit.get("report_lifecycle", {}).get("mode") != "token-v1":
        raise ValueError("PC report import requires the original named token-v1 job")
    source = args.import_reports.resolve(strict=True)
    if not source.is_dir():
        raise ValueError("Use a local directory of reports copied from the SD card")
    binding = operation_binding(args, config)
    origin = args.out / run
    owner = bench_process.read(origin / "supervisor-started.json")["owner"]
    if args.operator is not None and args.operator != owner:
        raise RuntimeError("Operator differs from the original run")
    with (args.out / f".import-{run}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        code = verify_bound_phase(args, run, owner, binding, historical=True)
        origin, job, attempt, witness = original_report_run(args, run, kit, binding)
        if code == 0 and bench_process.read(origin / "reports-pending.json") != {
            "attempt": attempt["token"], "paths": attempt["paths"], "collection": "pending-pc-copy",
        }:
            raise RuntimeError("The original run did not defer report collection")
        transcript_size = witness["transcript_bytes"]
        # The prefix includes the setup exchanges and their buffered input.
        if type(transcript_size) is not int or not 0 < transcript_size <= 16 * LIMIT:
            raise RuntimeError("Invalid original RUN transcript size")
        with (origin / "results/vdp-usb.bin").open("rb") as stream:
            transcript = stream.read(transcript_size)
        if len(transcript) != transcript_size or sha256(transcript).hexdigest() != witness["transcript_sha256"]:
            raise RuntimeError("Original RUN transcript differs")
        prompt = f"{job['cwd']} *".encode("ascii")
        if kit["report_lifecycle"].get("verdict") == "report":
            success, failure = None, marker_bytes(job["failure"])
        else:
            success, failure = completion_markers(job["success"], job["failure"])
        start = witness.get("transcript_start", 0)
        if type(start) is not int or not 0 <= start < transcript_size:
            raise RuntimeError("Invalid original RUN transcript start")
        observed = report_run_result(transcript[start:], witness["command"], prompt, success, failure)
        if observed != {key: witness[key] for key in ("outcome", "output")}:
            raise RuntimeError("Original RUN witness differs from its UART capture")
        # Imports have separate, immutable evidence from the physical run or recovery.
        output = args.out / phase
        if (output / "import-summary.json").exists():
            summary = bench_process.read(output / "import-summary.json")
            if summary["attempt"] != attempt["token"] or summary["job_sha256"] != args.sha256:
                raise RuntimeError("PC import attempt differs")
            return 0 if summary["passed"] else 1
        output.mkdir()
        reports.sync_directory(args.out)
        results = reports.import_pc_reports(source, output, origin, job, attempt, witness)
        accepted = all(result["accepted"] for result in results)
        passed = accepted and witness["outcome"] != "failed"
        if passed and (origin / "publication-attempt.json").exists():
            board = config["mainboard_mac"] + kit.get("incremental_stage", {}).get("card_id", "")
            ReportSet(report_base(args, kit), board, job).publish(
                bench_process.read(origin / "publication-attempt.json"),
                {path: output / f"report-{i:02d}" / PurePosixPath(path).name
                 for i, path in enumerate(job["results"])})
        reports.publish(output / "import-summary.json", {
            "job_sha256": args.sha256, "attempt": attempt["token"], "run": run,
            "run_exit": code, "workload": witness["outcome"], "reports_accepted": accepted,
            "passed": passed, "results": results, "sd_cleanup": "not-performed",
        })
        print(f"{run} {attempt['token']}: workload={witness['outcome']}, "
              f"reports={'accepted' if accepted else 'rejected'}; {output / 'import-summary.json'}")
        return 0 if passed else 1


def stage_reuse(args, kit, owner, binding):
    source = args.reuse_stage
    if (source.resolve() == args.out.resolve() or not source.is_absolute()
            or not (source / "stage/report-stage.json").is_file()):
        raise ValueError("Reuse requires the absolute evidence root of an earlier stage")
    original = argparse.Namespace(**vars(args))
    original.out, original.reuse_stage = source, None
    verify_bound_phase(original, "stage", owner, binding, code=0)
    stage = bench_process.read(source / "stage/report-stage.json")
    if stage["binding"] != binding or stage["reused_from"] is not None:
        raise RuntimeError("Reuse must refer to the original matching upload receipts")
    payloads = {path: item for job in fixture_runs(kit).values() for path, item in fixture_inputs(job).items()}
    for number, (path, item) in enumerate(payloads.items()):
        prefix = source / f"stage/stage-file-{number:02d}"
        receipt = bench_process.read(prefix.with_suffix(".receipt.json"))
        if kit.get("transfer") == "uart" and receipt["result"].get("payload_carrier") != (
                "uart" if item["bytes"] else "empty-control"):
            raise RuntimeError(f"Original upload did not prove the UART carrier for {path}")
        if (receipt["target"] != path or receipt["result"]["size"] != item["bytes"]
                or receipt["result"]["bytes"] != item["bytes"] or receipt["result"]["error"] != 0
                or reports.digest(prefix.with_suffix(".bin")) != item["sha256"]):
            raise RuntimeError(f"No matching completed upload and host input for {path}")
    return {"source": str(source), "fence": stage["fence"]}


def recovery_history(args, kit, failed, owner, binding):
    order = phases(kit, enter_cwd=(args.out / "enter-cwd").is_dir())
    planned = failed.replace("retry-", "install-", 1) if failed.startswith("retry-") else failed
    completed = []
    expected = {f"recover-after-{failed}"}

    def verify(phase, *, fault=False):
        folder = args.out / phase
        supervisor = bench_process.read(folder / "supervisor-started.json")
        argv = verify_phase_supervisor(args, phase, supervisor, owner, binding, kit=kit)
        code = 0
        if fault:
            blocked = bench_process.read(folder / "blocked.json")
            code = bench_process.read(folder / "child-terminal.json")["returncode"]
            if (type(code) is not int or code == 0 or blocked["phase"] != phase or blocked["owner"] != owner
                    or blocked["lease"] != supervisor["lease"]):
                raise RuntimeError(f"No matching first fault for {phase}")
        elif bench_process.read(folder / "complete.json")["state"] != "completed":
            raise RuntimeError(f"Missing successful completion for {phase}")
        bench_process.verify_child(folder, argv, expected_returncode=code, allow_interruption=fault)
        expected.add(phase)

    for prior in order[:order.index(planned)]:
        if "report_lifecycle" in kit and prior in fixture_runs(kit):
            expected.update(verify_report_run(args, prior, owner, binding, successful=True))
            expected.add(prior)
            completed.append(prior)
            continue
        if prior in ("install-mainboard", "install-p4"):
            retry = prior.replace("install-", "retry-")
            if (args.out / retry).exists():
                verify(prior, fault=True)
                prior = retry
        verify(prior)
        completed.append(prior)
    if failed != planned:
        verify(planned, fault=True)
    verify(failed, fault=True)
    if "report_lifecycle" in kit and failed in fixture_runs(kit):
        expected.update(verify_report_run(args, failed, owner, binding, successful=False))
    known = set(order) | {"retry-mainboard", "retry-p4"}
    for folder in args.out.iterdir():
        if folder.name not in expected and (folder.name in known or folder.name.startswith("recover-after-")
                                             or (folder / "supervisor-started.json").is_file()):
            raise RuntimeError(f"Unexpected phase evidence: {folder.name}")
    return completed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--sha256", help="Exact prepared manifest SHA-256 for every phase except prepare-job")
    parser.add_argument("--write-job", type=Path, metavar="OUTPUT",
                        help="Write a fresh versioned manifest in prepare-job")
    parser.add_argument("--for-production-return", action="store_true",
                        help="Prepare a FLASH production return without requiring retired fixture artifacts")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--offboard-stage", nargs=3, metavar=("DIR", "MANIFEST_SHA256", "RECEIPT_SHA256"),
                        help="Use pinned physical SD staging evidence and retain reports on card")
    parser.add_argument("--write-offboard-plan", type=Path, metavar="MANIFEST",
                        help="Write the exact offboard staging manifest during offline preflight")
    parser.add_argument("--replace-unverified-mainboard", action="store_true",
                        help="Replace a pending Agon FLASH using a verified offboard mainboard-only job")
    parser.add_argument("--defer-results", action="store_true",
                        help="For this named run, prove MOS return and leave the reports on card")
    parser.add_argument("--operator", help="The chat holding the open slot")
    parser.add_argument("--reuse-stage", type=Path, help="Original upload evidence root for a lifecycle job")
    parser.add_argument("--import-reports", type=Path, metavar="PC_COPY_DIR",
                        help="Validate local PC-copied reports with import-run-ID-NN")
    overwrite = parser.add_mutually_exclusive_group()
    overwrite.add_argument("--overwrite-reports", action="store_const", const=OVERWRITE_REPORTS,
                           dest="discard_report", help="Replace existing declared SD reports before RUN")
    overwrite.add_argument("--discard-report", metavar="ATTEMPT",
                           help="Discard the named attempt’s SD reports on rerun")
    parser.add_argument("--close-series", action="store_true",
                        help="Restore or hand back while skipping only fixture phases that never started")
    parser.add_argument("phase")
    args = parser.parse_args()
    if args.phase == "prepare-job":
        if not args.write_job or args.sha256:
            parser.error("prepare-job takes --job TEMPLATE and --write-job OUTPUT")
        print(json.dumps(prepare_job(args.job, args.write_job, production_return=args.for_production_return)))
        return 0
    if not args.sha256 or args.write_job or args.for_production_return:
        parser.error("Supply --sha256 for execution; --write-job and --for-production-return are for prepare-job")
    if args.write_offboard_plan and (args.phase != "preflight" or args.offboard_stage):
        parser.error("--write-offboard-plan requires offline preflight before any offboard copy")
    raw = args.job.read_bytes()
    if sha256(raw).hexdigest() != args.sha256:
        raise ValueError("Job manifest differs from the named hash")
    kit = json.loads(raw)
    phase = args.phase.removeprefix("worker-")
    if args.close_series and not (phase.startswith("restore-") or phase == "handback"):
        parser.error("--close-series applies only to restore and handback")
    import_phase = re.fullmatch(rf"import-({ATTEMPT_PHASE})-(0[1-9]|[1-9][0-9])", args.phase)
    if phase != "verify-mos" and not (import_phase or args.import_reports):
        require_runner_version(kit)
    config_bytes = args.config.read_bytes() if args.config else None
    config = json.loads(config_bytes) if config_bytes is not None else None
    if import_phase or args.import_reports:
        if not (import_phase and args.import_reports and args.config and args.out) or args.defer_results:
            parser.error("PC report import needs --import-reports, --config, --out and import-run-ID-NN")
        reports.validate(kit, pinned)
        for job in kit["fixtures"]:
            validate_targets(fixture_inputs(job), fixture_results(job))
            for path in job["results"]:
                sd_path(path, (job["cwd"],))
        return import_reports(args, args.phase, import_phase[1], kit, config)
    order = []
    if phase != "verify-mos":
        require_commissioned_policy(kit)
        if phase == "return-production":
            validate_production_return(kit)
        else:
            order = preflight(kit)
    if (args.offboard_stage or args.write_offboard_plan) and "incremental_stage" in kit:
        parser.error("Import offboard changes to the project receipt before running incremental staging")
    offboard = offboard_proof(kit, args.sha256, args.offboard_stage) if args.offboard_stage else None
    if args.replace_unverified_mainboard:
        spec = olimex_vdp_ota.spec_for(kit)
        if not offboard or not spec or set(kit["firmware"]) != {"mainboard"} or phase == "verify-mos":
            parser.error("--replace-unverified-mainboard requires an offboard mainboard-only Agon FLASH job")
        # The existing manifest stays pinned to the physical staging receipt.
        # FLASH picks the alternate slot and the new digest discovers it.
        spec.update(candidate_slot=None, restore_slot=None)
    if phase != "verify-mos" and not offboard:
        commissioned_sd_tool(SD_LISTENER, kit["preserve"][SD_LISTENER])
        ota = olimex_vdp_ota.spec_for(kit)
        if ota or "emos" in kit["firmware"]:
            commissioned_sd_tool(olimex_vdp_ota.FLASH_PATH, olimex_vdp_ota.FLASH_SHA)
        if ota:
            if kit.get("flashproof", {}).get("preserve_app0"):
                selections = ("candidate",)
            else:
                selections = ("restore",) if phase == "return-production" else ("candidate", "restore")
            for selection in selections:
                if path := olimex_vdp_ota.cached_app(ota, selection):
                    olimex_vdp_ota.require_cache_receipt(path, ota[f"{selection}_app"])
    if config is not None and phase != "verify-mos":
        runtime_preflight(kit, config)
    if args.defer_results and "report_lifecycle" in kit and (kit["report_lifecycle"]["mode"] != "token-v1"
                               or arm_phase(phase) not in fixture_runs(kit)):
        parser.error("--defer-results requires a named token-v1 report run")
    if args.phase == "preflight":
        inventory = bench_process.read(config["inventory"]) if config else {}
        if config:
            check_inventory_board(inventory, config)
            if kit.get("flashproof", {}).get("preserve_app0"):
                custody = None
                if args.operator and (state := config.get("report_lease_state")):
                    custody = {"lease": reports.lease(state, args.operator), "mainboard": config["mainboard_mac"]}
                preserved_app0_entry(inventory, config, olimex_vdp_ota.spec_for(kit), custody)
        if pending := inventory.get("pending_operation"):
            role = pending.get("component")
            if role in {INVENTORY[c][0] for c in kit["firmware"]}:
                replaceable_pending({"pending_operation": pending}, role)
                print(f"Next write to {role} supersedes the joined intent. "
                      "For a mainboard production return use return-production.", file=sys.stderr)
            else:
                raise RuntimeError(f"Pending {role} is outside this job. Return that component to production first.")
        if "incremental_stage" in kit:
            inventory, desired = incremental_inventory(kit)
            print(json.dumps(incremental.plan_for(inventory.load(), desired, args.sha256), indent=2),
                  file=sys.stderr)
        if args.write_offboard_plan:
            bench_process.record(args.write_offboard_plan, offboard_manifest(kit, args.sha256))
        print("\n".join(order))
        return 0
    if not args.config or not args.out:
        parser.error("Physical phases require --config and --out")
    job = fixture_runs(kit).get(arm_phase(phase)) if args.defer_results else None
    if args.defer_results and (not arm_phase(phase).startswith("run-") or job is None
                               or "human_start" in kit or "listener_handoff" in job):
        parser.error("--defer-results applies to one named automated run without listener handoff")
    failed = phase.removeprefix("recover-after-") if phase.startswith("recover-after-") else None
    managed = "report_lifecycle" in kit
    resume = re.fullmatch(rf"resume-({ATTEMPT_PHASE})-([0-9]{{2}})", phase) if managed else None
    if args.reuse_stage and not managed:
        parser.error("Stage reuse requires opt-in report lifecycle")
    rerun = phase != arm_phase(phase)
    collecting = re.fullmatch(rf"collect-({ATTEMPT_PHASE})-[0-9]{{2}}", phase)
    selected = failed or phase
    order = (["verify-mos"] if phase == "verify-mos" else
             phases(kit, enter_cwd=selected == "enter-cwd" or (args.out / "enter-cwd").is_dir()))
    retry_phase = selected in ("retry-mainboard", "retry-p4")
    ota = olimex_vdp_ota.spec_for(kit)
    if ota and retry_phase:
        parser.error("Agon Flash firmware writes cannot be retried by the runner")
    planned = arm_phase(resume[1]) if resume else selected.replace("retry-", "install-", 1) if retry_phase else selected
    if collecting and not managed:
        planned = arm_phase(collecting[1])
    if rerun:
        planned = arm_phase(phase)
    proof_phase = {"verify-candidate": "install-mainboard", "verify-restore": "restore-mainboard"}.get(phase)
    if proof_phase and ota:
        planned = proof_phase
    if phase == "return-production":
        if not ota or set(kit["firmware"]) != {"mainboard"}:
            parser.error("Standalone production return requires a mainboard-only FLASH packet")
        olimex_vdp_ota.production_path(ota["restore_app"])
        order = [phase]
    if planned not in order:
        parser.error("The selected phase is absent from this job")
    if args.phase != phase:
        folder = args.out / phase
        supervisor = bench_process.read(folder / "supervisor-started.json")
        if supervisor["argv"] != child_argv(args, phase, defer_results=args.defer_results):
            raise RuntimeError("Worker is missing its supervisor binding")
        # Retain only the digest of the local binding in evidence.
        binding = operation_binding(args, config, offboard=offboard)
        bench_process.record(folder / "operation-binding.json", {
            **binding, "config_sha256": sha256(config_bytes).hexdigest(),
        })
        bench = Bench(config, kit, folder)
        bench.job_sha256 = args.sha256
        bench.offboard = offboard
        owner = supervisor["owner"]
        bench.operator = owner
        bench.report_base = report_base(args, kit)
        bench.discard = args.discard_report
        if collecting and not managed:
            report_phase = collecting[1]
            verify_bound_phase(args, report_phase, owner, binding)
            bench.perform(phase, collect=(args.out / report_phase, fixture_runs(kit)[planned]))
            return 0
        if managed:
            if supervisor["lease"] != f"chat:{owner}" or supervisor["phase"] != phase:
                raise RuntimeError("Report phase lacks its original operator binding")
            bench.reports = reports.Lifecycle(bench, owner, binding, agon_boot=lambda: status(bench.url)["boot"])
            bench.reports.custody()
            if resume:
                record = report_resume(args, phase, resume[1], order, kit, owner, binding)
                bench.perform(phase, resume_reports=record)
                return 0
            if args.reuse_stage and phase == "stage":
                bench.reuse_stage = stage_reuse(args, kit, owner, binding)
        if rerun:
            for previous in args.out.iterdir():
                if previous == folder or not (previous / "supervisor-started.json").exists():
                    continue
                if previous.name in fixture_runs(kit) or previous.name.startswith("attempt-run-"):
                    verify_bound_phase(args, previous.name, owner, binding)
        if proof_phase:
            verify_bound_phase(args, proof_phase, owner, binding, code=1)
            bench.perform(phase)
            return 0
        if failed:
            bench.perform(phase, recovery=(args, failed, owner, binding))
            return 0
        if args.close_series:
            # Repeats can exist even when their canonical invocation was skipped.
            # Keep their terminal evidence in the close-series verification.
            for previous in args.out.glob("attempt-run-*"):
                verify_bound_phase(args, previous.name, owner, binding, code=0)
        for prior in order[:order.index(planned)]:
            if (args.close_series and prior in (*fixture_runs(kit), "preload", "enter-cwd")
                    and not (args.out / prior).exists()):
                continue
            if rerun and prior in fixture_runs(kit):
                continue
            if managed and prior in fixture_runs(kit):
                verify_report_run(args, prior, owner, binding, successful=True)
                continue
            if managed and prior == "stage":
                verify_bound_phase(args, prior, owner, binding, code=0)
                continue
            verified = {"install-mainboard": "verify-candidate", "restore-mainboard": "verify-restore"}.get(prior)
            if ota and verified and (args.out / verified).is_dir():
                verify_bound_phase(args, prior, owner, binding, code=1)
                verify_bound_phase(args, verified, owner, binding, code=0)
                continue
            if not ota and prior in ("install-mainboard", "install-p4"):
                retry = prior.replace("install-", "retry-", 1)
                if (args.out / retry).exists():
                    bench_process.verify_child(args.out / prior, child_argv(args, prior),
                                               expected_returncode=1)
                    prior = retry
            if args.close_series:
                verify_bound_phase(args, prior, owner, binding, code=0)
                continue
            argv = child_argv(args, prior)
            if ota or planned == "enter-cwd" or prior == "enter-cwd" or prior.startswith("run-"):
                previous = args.out / prior
                previous_supervisor = bench_process.read(previous / "supervisor-started.json")
                argv = verify_phase_supervisor(args, prior, previous_supervisor, owner, binding, kit=kit)
            bench_process.verify_child(args.out / prior, argv)
        if retry_phase:
            bench_process.verify_child(args.out / planned, child_argv(args, planned),
                                       expected_returncode=1)
        if args.defer_results:
            bench.perform(planned if rerun else phase, defer_results=True)
        else:
            bench.perform(planned if rerun else phase)
        return 0
    if not args.operator:
        parser.error("Physical phases require --operator from the opened chat slot")
    if resume and phase != f"resume-{resume[1]}-{len(report_resume_names(args, resume[1])) + 1:02d}":
        parser.error("Use the next numbered report resume")
    print(f"Operator {args.operator} starting {phase} under its existing slot", flush=True)
    bounds = {"stage": 90 if offboard else stage_seconds(kit), "enter-cwd": 90,
              "install-mainboard": 750, "restore-mainboard": 750, "retry-mainboard": 550,
              "install-p4": 650, "restore-p4": 650, "retry-p4": 760, "handback": 90, "verify-mos": 90}
    bounds.update({"return-production": 840, "verify-candidate": 390, "verify-restore": 390})
    if collecting:
        bounds[phase] = 150 + 330 * len(fixture_runs(kit)[planned]["results"])
    if failed:
        bounds[phase] = 90 + sum(bounds.get(f"restore-{c}", 480) for c in kit["firmware"])
    job = None if phase == "verify-mos" else fixture_runs(kit).get(phase)
    if rerun:
        job = fixture_runs(kit)[planned]
    seconds = (job["seconds"] + job.get("uart_end", {}).get("seconds", 0) + 210
               if job is not None else bounds.get(phase, 480))
    if managed and (job is not None or resume) and not args.defer_results:
        count = len(fixture_runs(kit)[planned]["results"])
        seconds = (job["seconds"] if job is not None else 0) + 150 + count * 690
    return bench_process.run(child_argv(args, phase, defer_results=args.defer_results), args.out / phase,
                             seconds, owner=args.operator,
                             lease=f"chat:{args.operator}", phase=phase,
                             next_action="Keep the slot and follow the bench stop procedure.")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RunnerVersionError as error:
        print(error, file=sys.stderr)
        sys.exit(RUNNER_VERSION_EXIT)
