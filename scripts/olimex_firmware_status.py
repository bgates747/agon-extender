"""Opt-in Agon FLASH proof via the MOSlet, P4 and the passive MOS console."""

from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import re
import secrets
import struct
import subprocess
import sys
import time
import zlib

from bench_process import record
from olimex_cli import Observer
from passive_serial import open_passive_serial
from reset_agon import wait_boot
from reset_agon_usb import pulse


ROUTE = "/diagnostics/firmware-status"
METHOD = "vdplet-runtime-sha256"
ROM_METHOD = "agon-flash-rom-crc32-console"
SLOTS = (0x10000, 0x150000)
GEOMETRY = (*SLOTS, 0x140000, 0xE000, 0x2000)
SIZES = {1: 20, 2: 16, 3: 20, 5: 96}
LOAD_ADDRESS = "0B0000"
# The MOSlet's 110-second terminal wait starts after sending the application.
# Budget the arm and stream separately so the Pi can still receive its error.
VDP_ARM_AND_STREAM_SECONDS = 130
VDP_TERMINAL_SECONDS = 110
VDP_PUBLICATION_MARGIN_SECONDS = 10
VDP_RESULT_SECONDS = VDP_ARM_AND_STREAM_SECONDS + VDP_TERMINAL_SECONDS + VDP_PUBLICATION_MARGIN_SECONDS
ROM_LINE = re.compile(
    rb"(?m)^FLASHMOS1 ([0-9a-f]{16}) ([0-9a-f]{8}) ([0-9a-f]{8}) ([0-9a-f]{2})\r\n"
)


def decode_record(reply):
    encoded = reply["record"]
    if not isinstance(encoded, str) or len(encoded) > 192:
        raise RuntimeError("Invalid P4 firmware status reply")
    raw = bytes.fromhex(encoded)
    if not raw:
        return None
    if (len(raw) < 12 or raw[:3] != b"OF\x01" or len(raw) != SIZES.get(raw[3])
            or raw[4:12] == bytes(8)):
        raise RuntimeError("Invalid P4 firmware status record")
    return raw[3], int.from_bytes(raw[4:12], "little"), raw[12:]


def verify_snapshot(snapshot, challenge, slot, length, expected_digest):
    if len(snapshot) != 84:
        raise RuntimeError("Invalid VDP runtime proof extent")
    version, layout, running, configured, observed, boot, *geometry = struct.unpack_from(
        "<BBBBQQ8I", snapshot)
    address, offset, count = geometry[5:]
    if (version != 1 or layout != 1 or not challenge or observed != challenge or not boot
            or tuple(geometry[:5]) != GEOMETRY or running not in (0, 1)
            or running != configured or address != SLOTS[running]
            or (slot is not None and running != slot)
            or offset != 0 or not 0 < count <= GEOMETRY[2] or count != length):
        raise RuntimeError("VDP runtime proof does not match the challenge, extent or selected slot")
    if snapshot[52:].hex() != expected_digest:
        raise RuntimeError("VDP runtime SHA-256 differs from the pinned application")
    return {"verification_method": METHOD, "slot": running, "address": hex(address),
            "bytes": count, "sha256": expected_digest,
            "runtime_challenge": f"{challenge:016x}", "runtime_boot_nonce": f"{boot:016x}",
            "runtime_snapshot": snapshot.hex()}


def read_status(target, challenge, kind, seconds, *, observe=None):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        answer = decode_record(target.get(ROUTE))
        if observe is not None:
            observe()
        if answer is not None and answer[:2] == (kind, challenge):
            return answer[2]
        time.sleep(0.25)
    raise TimeoutError(f"P4 did not return firmware status kind {kind}")


@contextmanager
def load_tool(target, path, label, *, keep_console=False, keep_mirror=False):
    # LOAD needs a command-correlated MOS witness. FLASH emits any MOS write
    # receipt directly to UART0, independently of the temporary printer mirror.
    decode_record(target.get(ROUTE))
    suffix = "console" if keep_console else "load"
    with open_passive_serial(target.c["ports"][0], timeout=0.2) as reader:
        with (target.out / f"{label}-{suffix}.bin").open("xb") as capture:
            def dispatch(action, command):
                target.type_line(f"{label}-{action}", command)
            observer = Observer(reader, capture, dispatch)
            dispatch("mirror-on", "VDU 2")
            prompt = observer.witness("entry")
            observer.quiet_load(f"LOAD {path} &{LOAD_ADDRESS}", prompt)
            if not keep_mirror:
                observer.mirror_off(prompt)
            if keep_console:
                yield observer
                return
    yield None


def runtime_proof(target, tool, image, slot):
    challenge = secrets.randbelow((1 << 64) - 1) + 1
    with load_tool(target, tool, "runtime-proof-tool"):
        target.type_line("runtime-vdp-proof", f"RUN &{LOAD_ADDRESS} proof {challenge:016x} {len(image):08x}")
    return verify_snapshot(read_status(target, challenge, 5, 25), challenge,
                           slot, len(image), sha256(image).hexdigest())


def mos_result(data, challenge):
    operation = f"{challenge:016x}".encode("ascii")
    matches = [match.groups()[1:] for match in ROM_LINE.finditer(data) if match[1] == operation]
    if len(matches) > 1:
        raise RuntimeError("Duplicate FLASH MOS ROM CRC receipt")
    if matches:
        return tuple(int(field, 16) for field in matches[0])


def confirm_write(target, evidence, begin):
    target.keyboard()
    begin()
    record(target.out / "write-intent.json", evidence)
    subprocess.run([sys.executable, str(Path(__file__).with_name("keyboard.py")),
                    "--url", target.url, "--state", str(target.out / "keys-flash-yes.json"),
                    "type", "y"], check=True, timeout=15)


def structured_flash(target, tool, component, sd_path, image, begin):
    before = target.keyboard()["boot"]
    challenge = secrets.randbelow((1 << 64) - 1) + 1
    mos = component == "mos"
    crc = zlib.crc32(image)
    with load_tool(target, tool, "flash-status-tool", keep_console=True, keep_mirror=not mos) as observer:
        target.type_line("flash-status", f"RUN &{LOAD_ADDRESS} record {challenge:016x} {component} {sd_path}")
        size, card_crc = struct.unpack("<II", read_status(target, challenge, 3 if mos else 1, 25))
        if (size, card_crc) != (len(image), crc):
            raise RuntimeError("FLASH P4 status did not confirm the pinned SD input")
        evidence = {"operation": f"{challenge:016x}", "bytes": size, "sd_path": sd_path,
                    "input_crc32": f"{card_crc:08X}", "write_sha256": sha256(image).hexdigest()}
        record(target.out / "flash-sd-input.json", evidence)
        if mos:
            observer.discard_buffered_input()
        confirm_write(target, evidence, begin)
        if mos:
            size, written_crc, error = observer.receive(
                "FLASH MOS ROM CRC", bytearray(), lambda data: mos_result(data, challenge), 125)
        else:
            # Keep an independent capture of the VDP's arm/update messages.
            # The matching P4 record remains the completion criterion.
            result = read_status(target, challenge, 2, VDP_RESULT_SECONDS,
                                 observe=observer.discard_buffered_input)
            error, slot, reboot = struct.unpack("<HBB", result)
    if not mos:
        record(target.out / "flash-status-terminal.json",
               evidence | {"receiver_error": error, "slot": slot, "reboot_intended": reboot})
        if error or slot not in (0, 1) or reboot != 1:
            raise RuntimeError("FLASH P4 status did not establish VDP slot selection and reboot intent")
        return before, slot
    record(target.out / "flash-status-terminal.json",
           evidence | {"size_written": size, "actual_crc32": f"{written_crc:08X}", "error": error})
    if error or (size, written_crc) != (len(image), crc):
        raise RuntimeError("Passive USB receipt did not establish the written MOS ROM CRC")
    return before, evidence | {"method": ROM_METHOD, "offset": 0, "crc32": f"{written_crc:08X}"}


def flash_mos(target, tool, sd_path, image, begin):
    if len(image) != 0x20000:
        raise ValueError("FLASH MOS requires a full 128 KiB ROM")
    before, proof = structured_flash(target, tool, "mos", sd_path, image, begin)
    # The controlled utility is still running from RAM. Capture and journal
    # the CRC before resetting Agon through the commissioned RTS circuit.
    result = target.out / "write-verified.json"
    record(result, proof)
    target.validate_ports()
    pulse(target.reset_config)
    record(target.out / "post-flash-admitted.json", wait_boot(target.url, before, 100))
    target.verify_mos("after-flash-mos")
    target.validate_ports()
    target.idle()
    return result
