"""Ordinary Agon Flash staging, invocation and independent mainboard verification."""

from hashlib import md5, sha256
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
import zlib

from bench_process import read, record
from olimex_cli import Observer, returned_output
from olimex_flash import LAYOUTS, mainboard_rom
import olimex_firmware_status as firmware_status
from olimex_p4_app import reboot_pair
from passive_serial import open_passive_serial
from reset_agon import wait_boot
from reset_agon_usb import pulse


FLASH_PATH = "/mos/flash.bin"
FLASH_BYTES = 15624
FLASH_SHA = "480b476703b798cf8d93294cac42d77cad93f7747003b061520b86685c75eb57"
FLASH_BANNER = b"Agon firmware update utility v1.9"
FLASH_PROMPT = b"Flash firmware (y/n)?"
REBOOT_NOTICE = b"Rebooting in 3...2...1...0!"
SELECTOR, APP0, CAPACITY = LAYOUTS["mainboard"]
SLOTS = {0: APP0, 1: APP0 + CAPACITY}
COMPANIONS = {"p4": "p4_app_sha256", "emos": "emos_rom_sha256"}
FLASH_DIGEST_METHOD = "usb-flash-md5"


def spec_for(kit):
    spec = kit.get("firmware", {}).get("mainboard")
    return spec if spec and spec.get("method") == "agon-flash" else None


def staging_path(target, selection):
    return f"{target.install_dir}/{selection}-vdp.bin"


def cache_images():
    """Derive card paths and host pins from the commissioned firmware standard."""
    standard = Path(__file__).resolve().parents[1] / "docs/olimex-firmware-standard.json"
    vdp = read(standard)["vdp"]
    images = {}
    for item in (vdp, vdp["supersedes"]):
        version = item["version"]
        filename = f"vdp-vdplet-{version[1:]}.bin"
        local = (standard.parent / item["retained_assets"] / filename).resolve()
        remote = f"/extender/recovery/vdp/{filename}"
        images[remote] = {"path": str(local), "bytes": item["bytes"], "sha256": item["sha256"]}
    return images


def cached_app(spec, selection):
    app = spec[f"{selection}_app"]
    if path := card_image(app, "vdp"):
        return path
    # The selected release and its rollback need published receipts before use.
    return next((remote for remote, pin in cache_images().items()
                 if (pin["bytes"], pin["sha256"]) == (app["bytes"], app["sha256"])), None)


def production_path(app):
    catalog = read(Path(__file__).resolve().parents[1] / "docs/olimex-firmware-standard.json")["vdp"]
    if (app["sha256"], app["bytes"]) != (catalog["sha256"], catalog["bytes"]):
        raise RuntimeError("Recovery requires the current production mainboard image")
    return "/extender/recovery/vdp/" + catalog["asset"]


def cached_restore(spec):
    return cached_app(spec, "restore")


def cache_receipts():
    path = Path(__file__).resolve().parents[1] / "production/olimex-sd-firmware.json"
    state = read(path)
    if state["schema"] != 1:
        raise ValueError("Unknown Olimex SD firmware receipt format")
    return state["images"]


def cache_receipt(path, app, receipts):
    receipt = receipts.get(path)
    if receipt is not None and (
            (receipt["bytes"], receipt["sha256"]) != (app["bytes"], app["sha256"])
            or receipt["method"] != "uart-readback-byte-compare"
            or not re.fullmatch(r"[0-9a-f]{64}", receipt["receipt_sha256"])):
        raise RuntimeError(f"Published SD firmware receipt disagrees with the pin: {path}")
    return receipt


def require_cache_receipt(path, app):
    receipt = cache_receipt(path, app, cache_receipts())
    if receipt is None:
        raise RuntimeError(f"Publish the initial SD firmware verification receipt before use: {path}")
    return receipt


def cache_binding(path, app):
    return {"path": path, "receipt_sha256": require_cache_receipt(path, app)["receipt_sha256"]}


def card_image(pin, component=None, *, receipts=None):
    if receipts is None:
        receipts = cache_receipts()
    kind = component or "(?:vdp|emos)"
    for path, receipt in receipts.items():
        if re.fullmatch(rf"/extender/recovery/{kind}/[a-zA-Z0-9_.-]+\.bin", path) and (
                (receipt["bytes"], receipt["sha256"]) == (pin["bytes"], pin["sha256"])):
            cache_receipt(path, pin, receipts)
            return path
    return None


def validate(spec, pinned, *, production_return=False):
    fields = {"method", "candidate_app", "restore_app", "partition_table",
              "candidate_slot", "restore_slot"}
    for field in ("candidate_slot", "restore_slot"):
        spec.setdefault(field, None)
    if set(spec) != fields:
        raise ValueError("Agon Flash requires raw apps, a partition-table pin and explicit integer OTA slots")
    slots = (spec["candidate_slot"], spec["restore_slot"])
    if slots != (None, None) and (any(type(slot) is not int for slot in slots) or set(slots) != set(SLOTS)):
        raise ValueError("Agon Flash requires distinct candidate and restore OTA slots")
    table = pinned(spec["partition_table"])
    if len(table) != 0xC00:
        raise ValueError("Agon Flash needs the classic ESP32 partition table")
    entries = []
    for pos in range(0, len(table), 32):
        magic, typ, subtype, address, length, _, flags = struct.unpack_from("<HBBII16sI", table, pos)
        if magic != 0x50AA:
            if magic not in (0xEBEB, 0xFFFF):
                raise ValueError("Unrecognized classic ESP32 partition entry")
            break
        entries.append((typ, subtype, address, length, flags))
    apps = [entry for entry in entries if entry[0] == 0]
    expected = [(0, 0x10 + slot, address, CAPACITY, 0) for slot, address in SLOTS.items()]
    selectors = [entry for entry in entries if entry[:2] == (1, 0)]
    if sorted(apps) != expected or selectors != [(1, 0, SELECTOR, 0x2000, 0)]:
        raise ValueError("Partition table differs from the commissioned two-slot OTA layout")
    for selection in (("restore",) if production_return else ("candidate", "restore")):
        image = pinned(spec[f"{selection}_app"])
        if not 0 < len(image) <= CAPACITY or image[0] != 0xE9:
            raise ValueError(f"Agon Flash {selection} app does not fit its OTA slot")


def selected_slot(selector):
    if len(selector) != 0x2000:
        raise RuntimeError("Short OTA selector read")
    if selector == b"\xff" * len(selector):
        return 0
    entries = []
    for offset in (0, 0x1000):
        row = selector[offset:offset + 32]
        sequence, state, checksum = struct.unpack("<I20xII", row)
        if (sequence not in (0, 0xFFFFFFFF) and state not in (3, 4)
                and checksum == zlib.crc32(row[:4], 0xFFFFFFFF)):
            entries.append((sequence, state))
    if not entries or len({sequence for sequence, _ in entries}) != len(entries):
        raise RuntimeError("Ambiguous OTA selector")
    sequence, state = max(entries)
    if state not in (2, 0xFFFFFFFF):
        raise RuntimeError("Unconfirmed OTA selector")
    return (sequence - 1) % 2


def require_image(verification, spec, selection, *, allow_padded=False):
    app = spec[f"{selection}_app"]
    slot = spec[f"{selection}_slot"]
    if slot is None:
        slot = verification.get("slot")
    if type(slot) is not int or slot not in SLOTS:
        raise RuntimeError(f"Independent proof has no valid {selection} OTA slot")
    if (verification.get("component") != "native_vdp" or verification.get("slot") != slot
            or verification.get("address") != hex(SLOTS[slot])
            or verification.get("sha256") != app["sha256"] or verification.get("bytes") != app["bytes"]
            or verification.get("boot_cli_ready") is not True):
        raise RuntimeError(f"Independent proof does not establish {selection} image on app{slot}")
    extent = verification.get("verified_extent_bytes")
    digest = verification.get("verified_extent_sha256")
    if verification.get("verification_method") == firmware_status.METHOD:
        image = Path(app["path"]).read_bytes()
        expected = sha256(image).hexdigest()
        if (extent != app["bytes"] or extent != len(image) or digest != expected
                or expected != app["sha256"] or verification.get("readback") is not None):
            raise RuntimeError("Stored runtime VDP proof differs from its image pin")
        observed = firmware_status.verify_snapshot(bytes.fromhex(verification["runtime_snapshot"]),
                                                   int(verification["runtime_challenge"], 16),
                                                   slot, len(image), expected)
        if observed["runtime_boot_nonce"] != verification.get("runtime_boot_nonce"):
            raise RuntimeError("Stored runtime boot nonce differs from the snapshot")
        return
    if verification.get("verification_method") == FLASH_DIGEST_METHOD:
        image = Path(app["path"]).read_bytes()
        expected_md5 = md5(image, usedforsecurity=False).hexdigest()
        if (extent == app["bytes"] == len(image)
                and digest == app["sha256"] == sha256(image).hexdigest()
                and verification.get("target_flash_md5") == expected_md5
                and verification.get("expected_flash_md5") == expected_md5
                and verification.get("readback") is None):
            return
        raise RuntimeError(f"Independent digest proof differs for {selection} image on app{slot}")
    if "target_flash_md5" in verification or "expected_flash_md5" in verification:
        raise RuntimeError(f"Unknown flash digest proof method for {selection} image on app{slot}")
    if extent == app["bytes"] and digest == app["sha256"]:
        return
    if allow_padded and selection == "restore" and type(extent) is int and app["bytes"] < extent <= CAPACITY:
        path = Path(verification["readback"])
        if path.stat().st_size == extent:
            data = path.read_bytes()
            if (sha256(data).hexdigest() == digest and
                    sha256(data[:app["bytes"]]).hexdigest() == app["sha256"] and
                    data[app["bytes"]:] == b"\xff" * (extent - app["bytes"])):
                return
    raise RuntimeError(f"Independent extent proof differs for {selection} image on app{slot}")


def installed(inventory, spec, selection, *, receipt_path=None, allow_padded=False):
    if inventory.get("pending_operation"):
        raise RuntimeError("A prior firmware action requires reconciliation")
    entry = inventory["native_vdp"]
    require_image(entry, spec, selection, allow_padded=allow_padded)
    path = Path(entry["verification_receipt"]).resolve(strict=True)
    if receipt_path is not None and path != receipt_path.resolve():
        raise RuntimeError("Installed image belongs to a different firmware operation")
    verification = read(path)
    require_image(verification, spec, selection, allow_padded=allow_padded)
    fields = ("sha256", "slot", "verified_extent_bytes", "verified_extent_sha256", "readback",
              "verification_method", "target_flash_md5", "expected_flash_md5",
              "partition_table_sha256", "ota_selector_sha256", "runtime_challenge", "runtime_snapshot",
              "runtime_boot_nonce")
    if (inventory["components"]["native_vdp_sha256"] != entry["sha256"]
            or Path(verification["verification_receipt"]).resolve() != path
            or any(verification.get(key) != entry.get(key) for key in fields)):
        raise RuntimeError("Selected image evidence disagrees with firmware inventory")
    verified_companions(inventory)
    return verification


def verified_companions(inventory):
    for role, field in COMPANIONS.items():
        companion = inventory[role]
        proof = read(companion["verification_receipt"])
        if (companion["sha256"] != inventory["components"][field]
                or proof["sha256"] != companion["sha256"] or proof["boot_cli_ready"] is not True):
            raise RuntimeError(f"Bench companion {role} lacks matching verification")
    return companion_pins(inventory)


def companion_pins(inventory):
    return {field: inventory["components"][field] for field in COMPANIONS.values()}


def stage_proof(target, root, selection, app):
    if getattr(target, "offboard", None):
        if read(root / "stage" / "offboard-stage.json") != target.offboard:
            raise RuntimeError("Offboard staging proof differs from the admitted job")
        if path := cached_app(spec_for(target.kit), selection):
            recorded = target.offboard.get("firmware_on_card", {}).get(selection)
            if recorded != cache_binding(path, app):
                raise RuntimeError(f"Offboard proof does not name the published firmware at {path}")
        return
    if path := cached_app(spec_for(target.kit), selection):
        if read(root / "stage" / f"flash-{selection}-cache.json") != cache_binding(path, app):
            raise RuntimeError(f"FLASH {selection} cache evidence differs from the pinned image for {path}")
        return
    require_staged_file(root, staging_path(target, selection), app)


def require_staged_file(root, path, app):
    receipts = [file for file in (root / "stage").glob("stage-file-*.receipt.json")
                if read(file)["target"] == path]
    if len(receipts) != 1:
        raise RuntimeError(f"No unique completed FLASH staging receipt for {path}")
    receipt = receipts[0]
    result = read(receipt)
    payload = receipt.with_name(receipt.name.removesuffix(".receipt.json") + ".bin")
    if (result["bytes"] != app["bytes"] or result["activated"] is not True
            or result["payload_carrier"] != "uart" or result["source_sha256"] != app["sha256"]
            or sha256(payload.read_bytes()).hexdigest() != app["sha256"]):
        raise RuntimeError(f"FLASH staging evidence differs from the pinned image for {path}")


def check_updater(target, *, rom=None):
    with target.uart_listener("installed-updater") as client:
        proof = target.check_sd_tool(client, FLASH_PATH, FLASH_SHA)
        record(target.out / "updater.json", proof)
        if rom is not None:
            size, attributes = client.stat_entry(rom)
            if size != 0x20000 or attributes & 0x10:
                raise RuntimeError(f"Expected a complete staged EMOS ROM: {rom}")
            record(target.out / "flash-rom-metadata.json", {"path": rom, "bytes": size})


def invoke_flash(target, selection, app, begin, *, expected_crc, cached_path=None):
    before = target.keyboard()
    path = cached_path or staging_path(target, selection)
    with open_passive_serial(target.c["ports"][0], timeout=0.2) as reader:
        with (target.out / "vdp-usb.bin").open("xb") as capture:
            observer = Observer(reader, capture, target.type_line)
            target.type_line("mirror-on", "VDU 2")
            prompt = observer.witness("flash-entry")
            command = f"flash vdp {path}"

            def confirmation(data):
                lines, tail = returned_output(data, command, prompt)
                if tail is None or not any(FLASH_BANNER in line for line in lines):
                    return False
                if tail != FLASH_PROMPT and FLASH_PROMPT not in lines:
                    return False
                actual = [line for line in lines if line.startswith(b"VDP CRC ")]
                if actual != [f"VDP CRC 0x{expected_crc:08X}".encode("ascii")]:
                    raise RuntimeError(f"FLASH did not confirm the expected on-card CRC for {path}")
                record(target.out / "flash-sd-input.json", {
                    "path": path, "crc32": f"{expected_crc:08X}", "sha256": app["sha256"],
                })
                return True

            observer.exchange("ota-confirmation", command, confirmation, 25)
            target.keyboard()
            begin()
            record(target.out / "write-intent.json", {
                "method": "agon-flash", "sd_path": path, "app": app, "boot": before["boot"],
            })
            keyboard = Path(__file__).with_name("keyboard.py")
            subprocess.run([sys.executable, str(keyboard), "--url", target.url,
                            "--state", str(target.out / "keys-flash-yes.json"), "type", "y"],
                           check=True, timeout=15)
            observer.receive("FLASH checksum and reboot", bytearray(),
                             lambda data: b"checksum ok!" in data and REBOOT_NOTICE in data, 125)
            record(target.out / "ota-reboot-announced.json", {"checksum_ok": True, "reboot_announced": True})
            # Allow FLASH's automatic VDP restart to conclude before the
            # commissioned full Agon/P4 startup sequence.
            time.sleep(8)
    return before["boot"]


def app_digest(target, slot, table, image):
    """Verify the selected raw extent with a 16-byte ESP32 flash digest reply."""
    images = dict.fromkeys(SLOTS, image) if slot is None else {slot: image}
    return selected_app_digest(target, table, images)


def selected_app_digest(target, table, images):
    """Select the pinned comparison extent using the confirmed OTA slot."""
    if not images or images.keys() - SLOTS.keys() or any(
            not 0 < len(image) <= CAPACITY for image in images.values()):
        raise ValueError("Invalid mainboard slot or application extent")
    from esptool.util import FatalError

    before = target.keyboard()["boot"]
    for attempt in range(1, 4):
        rom = mainboard_rom()(target.c["ports"][0], 115200)
        receipt = target.out / f"usb-sync-{attempt:02d}.json"
        try:
            rom.connect("default-reset", 1)
        except Exception as error:
            if rom._port.is_open:
                rom._port.close()
            message = str(error)
            retryable = isinstance(error, TimeoutError) or (
                isinstance(error, FatalError) and any(reason in message.lower() for reason in
                ("no sync reply", "no serial data received", "timed out waiting for packet header")))
            record(receipt, {"attempt": attempt, "connected": False, "error": message,
                             "retryable": retryable})
            if not retryable:
                raise
            if attempt == 3:
                raise RuntimeError(f"USB ROM sync failed after three attempts: {message}") from error
            target.own()
            pulse(target.reset_config)
            before = wait_boot(target.url, before, 60)["boot"]
        else:
            break
    try:
        record(receipt, {"attempt": attempt, "connected": True})
        mac = ":".join(f"{byte:02x}" for byte in rom.read_mac())
        if mac != target.config["mainboard_mac"].lower():
            raise RuntimeError("Classic ESP32 MAC differs from the commissioned board")
        stub = rom.run_stub()
        actual_table = stub.read_flash(0x8000, 0x1000)
        (target.out / "partition-table.bin").write_bytes(actual_table)
        if actual_table != table.ljust(0x1000, b"\xff"):
            raise RuntimeError("Live mainboard partition table differs from the pinned layout")
        selector = stub.read_flash(SELECTOR, 0x2000)
        (target.out / "ota-selector.bin").write_bytes(selector)
        slot = selected_slot(selector)
        if slot not in images:
            raise RuntimeError(f"FLASH selected app{slot}, expected app{next(iter(images))}")
        image = images[slot]
        address = SLOTS[slot]
        proof = {
            "slot": slot, "address": hex(address), "bytes": len(image),
            "sha256": sha256(image).hexdigest(),
            "partition_table_sha256": sha256(actual_table).hexdigest(),
            "ota_selector_sha256": sha256(selector).hexdigest(),
        }
        expected = md5(image, usedforsecurity=False).hexdigest()
        actual = stub.flash_md5sum(address, len(image))
        proof.update(verification_method=FLASH_DIGEST_METHOD, expected_flash_md5=expected,
                     target_flash_md5=actual)
        if actual != expected:
            record(target.out / "app-digest-mismatch.json", proof)
            raise RuntimeError(f"Independent app{slot} flash digest differs from the pinned application")
        record(target.out / "selected-image.json", proof)
        return before, proof
    finally:
        if rom._port.is_open:
            rom._port.close()


def app_readback(target, slot, table, image):
    """Fail before device access for callers still requesting the old route."""
    raise RuntimeError("Full USB application readback is disabled. Use app_digest or stop.")


def mos_witness(target, label):
    with open_passive_serial(target.c["ports"][0], timeout=0.2) as reader:
        with (target.out / f"{label}.bin").open("xb") as capture:
            observer = Observer(reader, capture, target.type_line)
            target.type_line(f"{label}-mirror-on", "VDU 2")
            prompt = observer.witness(label)
            observer.mirror_off(prompt, f"{label}-mirror-off")
    record(target.out / f"{label}.json", {"prompt": prompt.decode("ascii")})


def replace(target, spec, selection, image, table, begin):
    target.own()
    if getattr(target, "offboard", None):
        record(target.out / "updater.json", {"path": FLASH_PATH, "sha256": FLASH_SHA,
                                           "offboard_verification_sha256": target.offboard["verification_sha256"]})
    else:
        check_updater(target)
    cached = cached_app(spec, selection)
    mode = getattr(target, "firmware_proof", None)
    selection_slot = spec[f"{selection}_slot"]
    if mode and selection in mode.get("vdp_status", []):
        path = cached or staging_path(target, selection)
        boot_before_flash, announced = firmware_status.structured_flash(
            target, mode["tool_sd"], "vdp", path, image, begin)
        if selection_slot is not None and selection_slot != announced:
            raise RuntimeError("Structured FLASH chose a different slot from the pinned job")
        selection_slot = announced
        time.sleep(8)
    else:
        boot_before_flash = invoke_flash(target, selection, spec[f"{selection}_app"], begin,
                                         expected_crc=zlib.crc32(image), cached_path=cached)
    reboot_pair(target, boot_before_flash)
    mos_witness(target, "after-flash-mos")
    target.validate_ports()
    target.idle()
    if mode and selection in mode.get("runtime", []):
        proof = firmware_status.runtime_proof(target, mode["tool_sd"], image, selection_slot)
        mos_witness(target, "after-verification-mos")
        target.validate_ports()
        target.idle()
        return proof, target.keyboard()["boot"]
    return compact_verify(target, selection_slot, table, image)


def switch_stock(target, tool, slot, table, image, begin, *, stack_window=None):
    """Select the alternate stock slot and verify the resulting app."""
    target.own()
    address = firmware_status.LOAD_ADDRESS
    command = f"RUN &{address} script-switch"
    with open_passive_serial(target.c["ports"][0], timeout=0.2) as reader:
        with (target.out / "stock-switch-console.bin").open("xb") as capture:
            observer = Observer(reader, capture, target.type_line)
            target.type_line("switch-mirror-on", "VDU 2")
            prompt = observer.witness("switch-entry")
            observer.quiet_load(f"LOAD {tool} &{address}", prompt)

            def restart(data):
                lines, tail = returned_output(data, command, prompt)
                if tail is None:
                    return False
                if any(line.startswith((b"esp_ota_set_boot_partition failed!", b"Updater is locked!",
                                        b"Read unlock code failed!", b"Invalid parameter"))
                       for line in lines):
                    raise RuntimeError("Stock VDP refused the alternate-slot switch")
                if b"restart!" not in lines:
                    return False
                result = {"restart_at": time.monotonic()}
                if stack_window is not None:
                    samples = [re.fullmatch(rb"FLASHSW1 ([0-9A-Fa-f]{4}) ([0-9A-Fa-f]{4})", line)
                               for line in lines if line.startswith(b"FLASHSW1")]
                    if len(samples) != 1 or samples[0] is None:
                        raise RuntimeError("Stock selector stack sample is missing or malformed")
                    used, intact = (int(value, 16) for value in samples[0].groups())
                    if not used or not intact or used + intact != stack_window:
                        raise RuntimeError("Stock selector stack sample disagrees with the linked stack window")
                    result.update(stack_sample_used=used, stack_sample_intact=intact)
                return result

            begin()
            started = time.monotonic()
            result = observer.exchange("stock-switch", command, restart, 15)
    record(target.out / "stock-switch.json", {**result, "requested_at": started})
    # restart! precedes esp_restart(). Leave the first application boot
    # time to confirm the OTA selection before USB enters ROM download mode.
    time.sleep(8)
    target.validate_ports()
    target.idle()
    mos_witness(target, "after-stock-restart-mos")
    mos_at = time.monotonic()
    target.validate_ports()
    target.idle()
    proof, boot = compact_verify(target, slot, table, image)
    record(target.out / "stock-switch-timing.json", {
        "request_to_restart_seconds": result["restart_at"] - started,
        "request_to_mos_seconds": mos_at - started,
        "request_to_verified_mos_seconds": time.monotonic() - started,
    })
    return proof, boot


def compact_verify(target, selection_slot, table, image):
    before, proof = app_digest(target, selection_slot, table, image)
    return proof, resume_after_digest(target, before)


def resume_after_digest(target, before):
    target.validate_ports()
    target.idle()
    pulse(target.reset_config)
    boot = wait_boot(target.url, before, 60)
    record(target.out / "post-read-admitted.json", boot)
    mos_witness(target, "after-verification-mos")
    target.validate_ports()
    target.idle()
    return boot["boot"]
