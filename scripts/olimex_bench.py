#!/usr/bin/env python3
"""Explicit Olimex operator phases. Run preflight offline and obtain custody first."""

import argparse
from contextlib import contextmanager, nullcontext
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
from olimex_cli import Observer, completion_markers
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


def validate_fixture(job, schema, *, named, manual=False):
    sd_path(job["sd_program"], ("/test",))
    if "run_mirror" in job:
        if job["run_mirror"] not in ("on", "off"):
            raise ValueError("run_mirror must be on or off")
        if manual or "listener_handoff" in job:
            raise ValueError("run_mirror applies to automated RUN with fixture completion markers")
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


def stage_seconds(kit):
    if not uart_transfer(kit):
        return 300
    files = [spec for job in fixture_runs(kit).values() for spec in fixture_inputs(job).values()]
    if ota := olimex_vdp_ota.spec_for(kit):
        files.extend(ota[f"{selection}_app"] for selection in ("candidate", "restore")
                     if not olimex_vdp_ota.cached_app(ota, selection))
    seconds = 300
    if emos := kit["firmware"].get("emos"):
        files.extend(emos[f"{selection}_write"] for selection in ("candidate", "restore"))
    return seconds + sum(uart_upload_seconds(spec["bytes"]) for spec in files)


def preflight(kit):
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
    targets = [path for job in jobs for path in validate_fixture(job, schema, named=named, manual=manual)]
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
                or set(cfg) - {"tool", "runtime", "vdp_status", "mos_status", "compact_rollback"}
                or not set(cfg) & {"runtime", "vdp_status", "mos_status"}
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
        if ota:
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
    if ota:
        if (set(kit["firmware"]) != {"mainboard"} and "flashproof" not in kit
                or not named or manual or not uart_transfer(kit)):
            raise ValueError("Agon Flash requires an automated named schema-3 mainboard-only job with UART staging")
        olimex_vdp_ota.validate(ota, pinned)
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


def offboard_proof(kit, job_sha, option):
    if "flashproof" in kit:
        raise ValueError("Offboard FLASH proof packets do not yet bind relay firmware and the utility")
    spec = olimex_vdp_ota.spec_for(kit)
    if not uart_transfer(kit) or "fixtures" not in kit or (kit["firmware"] and spec is None):
        raise ValueError("Offboard staging requires a named UART job using production or Agon Flash")
    directory, manifest_sha, verification_sha = option
    paths = [Path(directory).resolve() / name for name in ("manifest.json", "verification.json")]
    documents = []
    for path, digest in zip(paths, (manifest_sha, verification_sha), strict=True):
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError(f"Offboard staging evidence changed: {path}")
        documents.append(json.loads(raw))
    manifest, verified = documents
    payloads = {path: pin for job in fixture_runs(kit).values()
                for path, pin in fixture_inputs(job).items()}
    if spec:
        for selection in ("candidate", "restore"):
            payloads[f"/extender/install/{kit['namespace']}/{selection}-vdp.bin"] = spec[f"{selection}_app"]
    pins = {path: {key: pin[key] for key in ("bytes", "sha256")} for path, pin in payloads.items()}
    reports = [path for job in fixture_runs(kit).values() for path in fixture_results(job)]
    if (manifest["job_sha256"] != job_sha or manifest["payloads"] != pins
            or manifest["expected_absent"] != reports or manifest["preserve"] != kit["preserve"]):
        raise ValueError("Offboard staging manifest differs from the commissioned files")
    preserved = list(kit["preserve"])
    if spec:
        preserved.append(olimex_vdp_ota.FLASH_PATH)
    if (verified["job_sha256"] != job_sha or verified["files_verified"] != len(pins)
            or verified["bytes_verified"] != sum(pin["bytes"] for pin in pins.values())
            or verified["expected_results_absent"] != reports or verified["writes_synced"] is not True
            or sorted(verified["preservation_verified"]) != sorted(preserved)):
        raise ValueError("Offboard staging receipt does not establish synced files and fresh reports")
    return {"manifest": str(paths[0]), "manifest_sha256": manifest_sha,
            "verification": str(paths[1]), "verification_sha256": verification_sha,
            "job_sha256": job_sha, "files": len(pins), "bytes": verified["bytes_verified"]}


class Bench:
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
                payloads[f"{self.install_dir}/{selection}.bin"] = pinned(emos[f"{selection}_write"])

        if ota := olimex_vdp_ota.spec_for(self.kit):
            inventory = bench_process.read(self.config["inventory"])
            if ota["candidate_slot"] is None:
                pending = inventory.get("pending_operation")
                if not pending or (pending.get("component"), pending.get("method")) != (
                        "native_vdp", "agon-flash-v1.9"):
                    raise RuntimeError("Direct replacement requires a pending mainboard FLASH")
                entry = {"supersedes": pending, "companions": olimex_vdp_ota.verified_companions(inventory)}
            else:
                verified = olimex_vdp_ota.installed(inventory, ota, "restore", allow_padded=True)
                entry = {"verification_receipt": verified["verification_receipt"],
                         "companions": olimex_vdp_ota.companion_pins(inventory)}
            bench_process.record(self.out / "flash-entry.json", entry)
            if not self.offboard:
                for selection in ("candidate", "restore"):
                    app = ota[f"{selection}_app"]
                    if path := olimex_vdp_ota.cached_app(ota, selection):
                        olimex_vdp_ota.require_cache_receipt(path, app)
                        firmware_cache[selection] = {"path": path, "bytes": app["bytes"], "sha256": app["sha256"]}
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
            for selection, cached in (firmware_cache or {}).items():
                path = cached["path"]
                entry = existing(client, path)
                if entry is None or entry[0] != cached["bytes"] or entry[1] & 0x10:
                    raise RuntimeError(f"Provision the expected FLASH recovery image before staging: {path}")
                bench_process.record(self.out / f"flash-{selection}-cache.json", cached)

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

            for path in (*[p for p in payloads if p not in desired], *result_paths):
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

    def stage_parallel(self, payloads, result_paths, existing):
        capabilities = self.get("/sd/fast")
        both = self.kit.get("schema", DEFAULT_SCHEMA) == 3
        if capabilities.get("parallel_required_supported") is not True:
            raise RuntimeError("P4 does not support required parallel uploads")
        if both and capabilities.get("parallel_get_required_supported") is not True:
            raise RuntimeError("P4 does not support required parallel downloads")
        self.start_listener("stage", PARALLEL_LISTENER)
        targets = [*payloads, *result_paths]
        client = Client(self.url, self.out / "sd-stage-metadata.json", timeout=12)
        try:
            client.connect(require_fast=True)
            hello = client.rpc(1)
            required = 0x180 if both else 0x80
            if len(hello) != 8 or struct.unpack_from("<H", hello, 6)[0] & required != required:
                raise RuntimeError("The foreground listener lacks the required parallel capabilities")
            for directory in sorted({str(PurePosixPath(path).parent) for path in targets}):
                client.make_directory(directory, parents=True)
            for path in targets:
                if existing(client, path) is not None:
                    raise RuntimeError(f"Parallel staging requires a fresh target: {path}")
        finally:
            client.lock.close()

        for number, (path, payload) in enumerate(payloads.items()):
            prefix = self.out / f"stage-file-{number:02d}"
            source = prefix.with_suffix(".bin")
            with source.open("xb") as stream:
                stream.write(payload)
            staged = StagedClient(self.url, prefix.with_suffix(".json"))
            try:
                result = staged.begin("put", path, source=source, activate=True,
                                      require_parallel=True)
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
        self.validate_ports()
        self.idle()
        before = self.keyboard()
        spec = self.kit["firmware"][component]
        image = pinned(spec[f"{selection}_write"])
        original = spec.get(f"{selection}_app", spec[f"{selection}_write"])
        role, hash_field = INVENTORY[component]
        inventory = bench_process.read(self.config["inventory"])
        pending = inventory.get("pending_operation")
        required_entry = None
        if retry:
            original_attempt = self.out.parent / f"install-{component}"
            if (not pending or pending["component"] != role or
                    pending["selection"] != "candidate" or
                    Path(pending["operation"]).resolve() != original_attempt.resolve() or
                    pending["write_sha256"] != sha256(image).hexdigest()):
                raise RuntimeError(f"The firmware record does not bind the original {component} failure")
            required_entry = pinned(spec["restore_write"])
        elif pending:
            raise RuntimeError("A prior firmware action requires reconciliation")
        bench_process.record(self.out / "inventory-before.json", inventory)

        def begin():
            inventory["pending_operation"] = {
                "component": role, "selection": selection, "operation": str(self.out),
                "write_sha256": sha256(image).hexdigest(), "recorded_epoch": time.time(),
            }
            inventory["ready_claim"] = False
            self.update_inventory(inventory)

        if component == "emos":
            sd_rom = f"{self.install_dir}/{selection}.bin"
            mode = getattr(self, "firmware_proof", None)
            if mode and selection in mode.get("mos_status", []):
                root = job_root or self.out.parent
                olimex_vdp_ota.require_staged_file(root, mode["tool_sd"], mode["tool"])
                result = firmware_status.flash_mos(self, mode["tool_sd"], sd_rom, image, begin)
            else:
                olimex_vdp_ota.check_updater(self, rom=sd_rom)
                result = flash_mos(self, sd_rom, image, begin)
        else:
            table = pinned(spec["partition_table"])
            if component == "p4":
                result = olimex_p4_app.replace(self, spec, image, table, before["boot"],
                                              begin, required_entry=required_entry)
            else:
                result = flash_application(
                    component, self.c["ports"][0],
                    self.config["mainboard_mac"], spec, image, table, self.out, begin,
                    required_entry=required_entry)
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
        }
        receipt["verification_receipt"] = str(self.out / "independent-verification.json")
        bench_process.record(receipt["verification_receipt"], receipt)
        inventory["components"][hash_field] = original["sha256"]
        inventory[role] = dict(receipt, prior=inventory.get(role))
        inventory["pending_operation"] = None
        inventory["recorded_epoch"] = time.time()
        inventory["source"] = "Olimex operator verified write and CLI"
        self.update_inventory(inventory)

    def firmware_ota(self, spec, selection, root):
        inventory = bench_process.read(self.config["inventory"])
        entry = bench_process.read(root / "stage" / "flash-entry.json")
        replacing = spec["candidate_slot"] is None
        prior = None
        if replacing and selection == "candidate":
            if entry["supersedes"] != inventory.get("pending_operation"):
                raise RuntimeError("The pending mainboard FLASH changed after staging")
            companions = olimex_vdp_ota.verified_companions(inventory)
        else:
            previous = "restore" if selection == "candidate" else "candidate"
            previous_receipt = (Path(entry["verification_receipt"]) if previous == "restore"
                                else root / "install-mainboard" / "independent-verification.json")
            prior = olimex_vdp_ota.installed(inventory, spec, previous, receipt_path=previous_receipt,
                                            allow_padded=selection == "candidate")
            companions = olimex_vdp_ota.companion_pins(inventory)
            if replacing:
                spec = {**spec, "restore_slot": 1 - prior["slot"]}
        expected_companions = dict(entry["companions"])
        if mode := getattr(self, "firmware_proof", None):
            for role, field in olimex_vdp_ota.COMPANIONS.items():
                if partner := self.kit["firmware"].get(role):
                    pin = partner["candidate_app"] if role == "p4" else partner["candidate_write"]
                    expected_companions[field] = pin["sha256"]
            if selection in mode.get("runtime", []) or selection in mode.get("vdp_status", []):
                olimex_vdp_ota.require_staged_file(root, mode["tool_sd"], mode["tool"])
        if expected_companions != companions:
            raise RuntimeError("The production P4 or EMOS identity changed after staging")
        app = spec[f"{selection}_app"]
        image = pinned(app)
        table = pinned(spec["partition_table"])
        slot = spec[f"{selection}_slot"]
        olimex_vdp_ota.stage_proof(self, root, selection, app)
        self.validate_ports()
        self.idle()
        bench_process.record(self.out / "inventory-before.json", inventory)

        def begin():
            if bench_process.read(self.config["inventory"]) != inventory:
                raise RuntimeError("Firmware inventory changed before FLASH confirmation")
            inventory["pending_operation"] = {
                "component": "native_vdp", "selection": selection, "operation": str(self.out),
                "write_sha256": app["sha256"], "method": "agon-flash-v1.9", "slot": slot,
                "recorded_epoch": time.time(),
            }
            if replacing and selection == "candidate":
                inventory["pending_operation"]["supersedes"] = entry["supersedes"]["operation"]
            inventory["ready_claim"] = False
            self.update_inventory(inventory)

        selected, boot = olimex_vdp_ota.replace(self, spec, selection, image, table, begin)
        nonce = selected.get("runtime_boot_nonce")
        if nonce and prior and prior.get("runtime_boot_nonce") == nonce:
            raise RuntimeError("New VDP firmware proof repeats the previous VDP boot nonce")
        slot = selected["slot"]
        if bench_process.read(self.config["inventory"]) != inventory:
            raise RuntimeError("Firmware inventory changed during FLASH verification")
        receipt_path = self.out / "independent-verification.json"
        receipt = {
            **selected,
            "component": "native_vdp", "selection": selection, "method": "agon-flash-v1.9",
            "verified_extent_sha256": app["sha256"], "verified_extent_bytes": app["bytes"],
            "boot_cli_ready": True, "mos_boot": boot,
            "companions": companions, "verified_epoch": time.time(),
            "verification_receipt": str(receipt_path.resolve()),
            "status": "verified-standard" if selection == "restore" and slot == 0 else "verified-exception",
        }
        olimex_vdp_ota.require_image(receipt, spec, selection)
        bench_process.record(receipt_path, receipt)
        inventory["components"]["native_vdp_sha256"] = app["sha256"]
        inventory["native_vdp"] = dict(receipt, prior=inventory["native_vdp"])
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
            olimex_vdp_ota.installed(inventory, ota, "candidate", receipt_path=(
                self.out.parent / "install-mainboard" / "independent-verification.json"))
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
                else:
                    observer.run(f"RUN &{job['address']}", prompt, job["success"].encode(),
                                 job["failure"].encode(), job["seconds"], uart_end=job.get("uart_end"),
                                 mirror_off=job.get("run_mirror") == "off")
                if leave_reports:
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

        if not handoff and not leave_reports:
            self.collect_results(job, output_dir, named)

    def collect_results(self, job, output_dir, named, *, listener_online=False):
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
                        display.start_file(path, sizes.get(path))
                        result = self.staged_uart(channel, "get", path, destination=destination)
                        bench_process.record(self.out / f"{channel}.receipt.json", {**result, "target": path})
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
        if restores is None:
            restores = {c: self.out.parent / f"restore-{c}" for c in self.kit["firmware"]}
        self.verify_mos("handback-mos")
        self.idle()
        self.validate_ports()
        inventory = bench_process.read(self.config["inventory"])
        if inventory.get("pending_operation"):
            raise RuntimeError("Firmware is still pending reconciliation")
        ota = olimex_vdp_ota.spec_for(self.kit)
        production_slot = None
        for component, spec in self.kit["firmware"].items():
            if spec is ota:
                receipt = restores.get(component)
                verified = olimex_vdp_ota.installed(inventory, ota, "restore", receipt_path=(
                    receipt / "independent-verification.json" if receipt is not None else None))
                production_slot = verified["slot"]
                continue
            role, hash_field = INVENTORY[component]
            expected = spec.get("restore_app", spec["restore_write"])["sha256"]
            if inventory["components"][hash_field] != expected:
                raise RuntimeError(f"Inventory differs from production for {role}")
            if component not in restores:
                continue
            receipt = bench_process.read(restores[component] / "independent-verification.json")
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
            inventory["recorded_epoch"] = time.time()
            self.update_inventory(inventory)

    def recover(self, args, failed, owner, binding):
        root = self.out.parent
        history = recovery_history(args, self.kit, failed, owner, binding)
        inventory = bench_process.read(self.config["inventory"])
        if inventory.get("pending_operation"):
            raise RuntimeError("Unreconciled firmware operation. Inspect the inventory and original write evidence")
        changed, restores = [], {}
        for component in reversed(firmware_order(self.kit)):
            spec = self.kit["firmware"][component]
            role, field = INVENTORY[component]
            operation = next((phase for phase in reversed(history)
                              if phase in (f"install-{component}", f"retry-{component}",
                                           f"restore-{component}")), None)
            selection = "restore" if operation in (None, f"restore-{component}") else "candidate"
            ota = spec is olimex_vdp_ota.spec_for(self.kit)
            suffix = "app" if ota else "write"
            extent = spec[f"{selection}_{suffix}"]
            digest = spec.get(f"{selection}_app", extent)["sha256"]
            if inventory["components"][field] != digest:
                raise RuntimeError(f"Inventory does not establish the expected {component} image")
            receipt_path = root / operation / "independent-verification.json" if operation else None
            if ota:
                olimex_vdp_ota.installed(inventory, spec, selection, receipt_path=receipt_path,
                                         allow_padded=operation is None)
            if receipt_path is None:
                continue
            receipt = bench_process.read(receipt_path)
            if (receipt["component"] != role or receipt["selection"] != selection
                    or receipt["sha256"] != digest or receipt["boot_cli_ready"] is not True
                    or receipt["verified_extent_sha256"] != extent["sha256"]
                    or receipt["verified_extent_bytes"] != extent["bytes"]
                    or Path(inventory[role]["verification_receipt"]).resolve() != receipt_path.resolve()):
                raise RuntimeError(f"Firmware evidence does not bind {component} to the original operation")
            if selection == "restore":
                restores[component] = receipt_path.parent
            elif ota or extent["sha256"] != spec["restore_write"]["sha256"]:
                changed.append(component)
        bench_process.record(self.out / "plan.json", {"failed": failed, "restore": changed,
                                                     "completed": history})
        for component in changed:
            folder = self.out / f"restore-{component}"
            folder.mkdir()
            restore = Bench(self.config, self.kit, folder)
            restore.lock = self.lock
            restore.offboard = getattr(self, "offboard", None)
            if component == "mainboard" and olimex_vdp_ota.spec_for(self.kit):
                restore.firmware(component, "restore", job_root=root)
            else:
                restore.firmware(component, "restore", job_root=root)
            restores[component] = folder
        self.handback(restores)

    def perform(self, phase, *, recovery=None, defer_results=False):
        path = Path(self.config["operation_lock"])
        with path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.lock = lock
            if recovery is not None:
                self.recover(*recovery)
            elif phase == "verify-mos":
                self.verify_mos()
            elif any(self.out.parent.glob("recover-after-*")):
                raise RuntimeError("Recovery has started in this evidence directory")
            elif phase == "stage":
                self.validate_ports()
                self.stage()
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
    if option := getattr(args, "offboard_stage", None):
        argv.extend(("--offboard-stage", *option))
    if getattr(args, "replace_unverified_mainboard", False):
        argv.append("--replace-unverified-mainboard")
    if defer_results:
        argv.append("--defer-results")
    return [*argv, f"worker-{phase}"]


def prior_argv(args, kit, phase, supervisor):
    argv = child_argv(args, phase)
    if phase.startswith("run-") and (job := fixture_runs(kit).get(phase)) and "listener_handoff" not in job:
        deferred = child_argv(args, phase, defer_results=True)
        if supervisor["argv"] == deferred:
            return deferred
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


def recovery_history(args, kit, failed, owner, binding):
    order = phases(kit, enter_cwd=(args.out / "enter-cwd").is_dir())
    planned = failed.replace("retry-", "install-", 1) if failed.startswith("retry-") else failed
    completed = []
    expected = {f"recover-after-{failed}"}

    def verify(phase, *, fault=False):
        folder = args.out / phase
        supervisor = bench_process.read(folder / "supervisor-started.json")
        argv = prior_argv(args, kit, phase, supervisor)
        if (supervisor["owner"] != owner or supervisor["lease"] != f"chat:{owner}"
                or supervisor["phase"] != phase or supervisor["argv"] != argv
                or bench_process.read(folder / "operation-binding.json") != binding):
            raise RuntimeError(f"Original operator, packet or config differs for {phase}")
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
    # A failed flash that reached an intent or a readback needs reconciliation.
    if failed.startswith(("install-", "retry-", "restore-")) and any(
            (args.out / failed / name).exists() for name in
            ("write-intent.json", "write-dispatched.json", "dispatch-flash.json",
             "write-verified.json", "independent-verification.json")):
        raise RuntimeError("The failed firmware phase has write evidence and needs reconciliation")
    known = set(order) | {"retry-mainboard", "retry-p4"}
    for folder in args.out.iterdir():
        if folder.name not in expected and (folder.name in known or folder.name.startswith("recover-after-")
                                             or (folder / "supervisor-started.json").is_file()):
            raise RuntimeError(f"Unexpected phase evidence: {folder.name}")
    return completed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--offboard-stage", nargs=3, metavar=("DIR", "MANIFEST_SHA256", "RECEIPT_SHA256"),
                        help="Use pinned physical SD staging evidence and retain reports on card")
    parser.add_argument("--replace-unverified-mainboard", action="store_true",
                        help="Replace a pending Agon FLASH using a verified offboard mainboard-only job")
    parser.add_argument("--defer-results", action="store_true",
                        help="For this named run, prove MOS return and leave the reports on card")
    parser.add_argument("--operator", help="The chat holding the open slot")
    parser.add_argument("phase")
    args = parser.parse_args()
    raw = args.job.read_bytes()
    if sha256(raw).hexdigest() != args.sha256:
        raise ValueError("Job manifest differs from the named hash")
    kit = json.loads(raw)
    phase = args.phase.removeprefix("worker-")
    order = []
    if phase != "verify-mos":
        require_commissioned_policy(kit)
        order = preflight(kit)
    if args.offboard_stage and "incremental_stage" in kit:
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
            for selection in ("candidate", "restore"):
                if path := olimex_vdp_ota.cached_app(ota, selection):
                    olimex_vdp_ota.require_cache_receipt(path, ota[f"{selection}_app"])
    config = bench_process.read(args.config) if args.config else None
    if config is not None and phase != "verify-mos":
        runtime_preflight(kit, config)
    if args.phase == "preflight":
        if "incremental_stage" in kit:
            inventory, desired = incremental_inventory(kit)
            print(json.dumps(incremental.plan_for(inventory.load(), desired, args.sha256), indent=2),
                  file=sys.stderr)
        print("\n".join(order))
        return 0
    if not args.config or not args.out:
        parser.error("Physical phases require --config and --out")
    job = fixture_runs(kit).get(phase) if args.defer_results else None
    if args.defer_results and (not phase.startswith("run-") or job is None
                               or "human_start" in kit or "listener_handoff" in job):
        parser.error("--defer-results applies to one named automated run without listener handoff")
    failed = phase.removeprefix("recover-after-") if phase.startswith("recover-after-") else None
    selected = failed or phase
    order = (["verify-mos"] if phase == "verify-mos" else
             phases(kit, enter_cwd=selected == "enter-cwd" or (args.out / "enter-cwd").is_dir()))
    retry_phase = selected in ("retry-mainboard", "retry-p4")
    ota = olimex_vdp_ota.spec_for(kit)
    if ota and retry_phase:
        parser.error("Agon Flash firmware writes cannot be retried by the runner")
    planned = selected.replace("retry-", "install-", 1) if retry_phase else selected
    if planned not in order:
        parser.error("The selected phase is absent from this job")
    if args.phase != phase:
        folder = args.out / phase
        supervisor = bench_process.read(folder / "supervisor-started.json")
        if supervisor["argv"] != child_argv(args, phase, defer_results=args.defer_results):
            raise RuntimeError("Worker is missing its supervisor binding")
        binding = {"cwd": str(Path.cwd()), "job_sha256": args.sha256, "config": config,
                   "reset_config_sha256": sha256(Path(config["reset_config"]).read_bytes()).hexdigest()}
        if offboard:
            binding["offboard_stage"] = offboard
        if args.replace_unverified_mainboard:
            binding["replace_unverified_mainboard"] = True
        # Retain only the digest of the local binding in evidence.
        binding = {"sha256": sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest()}
        bench_process.record(folder / "operation-binding.json", binding)
        bench = Bench(config, kit, folder)
        bench.job_sha256 = args.sha256
        bench.offboard = offboard
        if failed:
            bench.perform(phase, recovery=(args, failed, supervisor["owner"], binding))
            return 0
        for prior in order[:order.index(planned)]:
            if not ota and prior in ("install-mainboard", "install-p4"):
                retry = prior.replace("install-", "retry-", 1)
                if (args.out / retry).exists():
                    bench_process.verify_child(args.out / prior, child_argv(args, prior),
                                               expected_returncode=1)
                    prior = retry
            argv = child_argv(args, prior)
            if ota or planned == "enter-cwd" or prior == "enter-cwd" or prior.startswith("run-"):
                previous = args.out / prior
                previous_supervisor = bench_process.read(previous / "supervisor-started.json")
                argv = prior_argv(args, kit, prior, previous_supervisor)
                if (previous_supervisor["owner"] != supervisor["owner"]
                        or previous_supervisor["lease"] != supervisor["lease"]
                        or previous_supervisor["phase"] != prior
                        or bench_process.read(previous / "operation-binding.json") != binding):
                    raise RuntimeError(f"Original operator, packet or config differs for {prior}")
            bench_process.verify_child(args.out / prior, argv)
        if retry_phase:
            bench_process.verify_child(args.out / planned, child_argv(args, planned),
                                       expected_returncode=1)
        bench.perform(phase, defer_results=args.defer_results)
        return 0
    if not args.operator:
        parser.error("Physical phases require --operator from the opened chat slot")
    print(f"Operator {args.operator} starting {phase} under its existing slot", flush=True)
    bounds = {"stage": 90 if offboard else stage_seconds(kit), "enter-cwd": 90,
              "install-mainboard": 550, "restore-mainboard": 550, "retry-mainboard": 550,
              "install-p4": 650, "restore-p4": 650, "retry-p4": 760, "handback": 90, "verify-mos": 90}
    if failed:
        bounds[phase] = 90 + sum(bounds.get(f"restore-{c}", 480) for c in kit["firmware"])
    job = None if phase == "verify-mos" else fixture_runs(kit).get(phase)
    seconds = (job["seconds"] + job.get("uart_end", {}).get("seconds", 0) + 210
               if job is not None else bounds.get(phase, 480))
    return bench_process.run(child_argv(args, phase, defer_results=args.defer_results), args.out / phase,
                             seconds, owner=args.operator,
                             lease=f"chat:{args.operator}", phase=phase,
                             next_action="Keep the slot and follow the bench stop procedure.")


if __name__ == "__main__":
    sys.exit(main())
