# SPDX-License-Identifier: GPL-3.0-only
"""Inspect onboard wireless hardware and manage the verified private AP6256 package."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tarfile
import tempfile

from . import devices, packages, snapshots
from .core import Error, digest, json_tool, require_token, tool

NAME = "opiarch-firmware-ap6256"
BOARD = b"xunlong,orangepi-3b-v2.1"
LIMIT = 4 * 1024**2
SIGNATURE_LIMIT = 64 * 1024
MANIFEST = Path("/usr/lib/opiarch/firmware/ap6256-manifest.sha256")
FIRMWARE = "usr/lib/firmware/brcm/"
HELPER = "/usr/lib/opiarch/manage-wireless"
CONFIG = """[options]
Architecture = auto
SigLevel = Required TrustedOnly
LocalFileSigLevel = Required TrustedOnly
"""


def compatible(tree=Path("/sys/firmware/devicetree/base")):
    try:
        return BOARD in (tree / "compatible").read_bytes().split(b"\0")
    except OSError:
        return False


def installed():
    line = packages.capture(packages.PACMAN, "-Q", "--", NAME, accepted=(0, 1)).strip()
    return line.split(maxsplit=1)[1] if line.startswith(NAME + " ") else None


def initialization_errors(log):
    if log is None:
        return {"wlan": None, "bluetooth": None}
    counts = {"wlan": 0, "bluetooth": 0}
    for line in log.lower().splitlines():
        if not re.search(r"fail(?:ed|ure)?|error|timed? out|not found|timeout", line):
            continue
        if "brcmfmac" in line:
            counts["wlan"] += 1
        if re.search(r"bluetooth: hci[0-9]+|hci_uart|btbcm", line):
            counts["bluetooth"] += 1
    return counts


def status():
    board = compatible()
    wifi = bool(list(Path("/sys/class/ieee80211").glob("phy*")))
    bluetooth = bool(list(Path("/sys/class/bluetooth").glob("hci*")))
    files = devices.ap6256_firmware() if board else None
    blocked = {}
    rfkill = (json_tool("rfkill", "--json", optional=True) or {}).get("rfkilldevices", [])
    for kind in ("wlan", "bluetooth"):
        radios = [item for item in rfkill if item.get("type") == kind]
        blocked[kind] = (all(any(item.get(key) == "blocked" for key in ("soft", "hard"))
                             for item in radios) if radios else None)
    drivers = {module: {"active": Path("/sys/module", module).is_dir(),
                        "provided": bool(tool("modinfo", "-F", "filename", module, optional=True))}
               for module in ("brcmfmac", "brcmutil", "hci_uart", "btbcm")}
    errors = initialization_errors(tool("journalctl", "-k", "-b", "-n", "2000", "--no-pager",
                                         "-o", "cat", optional=True))
    def radio(kind, initialized, driver, suffixes):
        states = [state for name, state in (files or {}).items() if name.endswith(suffixes)]
        if blocked[kind]:
            state = "blocked"
        elif not board:
            state = "detected" if initialized else "hardware not detected"
        elif any(item == "damaged" for item in states):
            state = "firmware mismatch"
        elif "missing" in states:
            state = "firmware missing"
        elif initialized:
            state = "initialized"
        elif not any(drivers[driver].values()):
            state = "driver unavailable"
        elif errors[kind]:
            state = "initialization error"
        else:
            state = "initialization unconfirmed"
        return {"state": state, "kernel_device_detected": initialized, "rfkill_blocked": blocked[kind],
                "kernel_errors": errors[kind]}

    return {"board_compatible": board, "chip": "AMPAK AP6256 (Broadcom)" if board else None,
            "sdio_devices": len(list(Path("/sys/bus/sdio/devices").glob("*"))),
            "serial_devices": len(list(Path("/sys/bus/serial/devices").glob("*"))),
            "drivers": drivers, "firmware_files": files, "installed_version": installed(),
            "wifi": radio("wlan", wifi, "brcmfmac", (".bin", ".txt", ".clm_blob")),
            "bluetooth": radio("bluetooth", bluetooth, "hci_uart", (".hcd",)),
            "services": {name: devices.service(name) for name in ("NetworkManager.service", "bluetooth.service")},
            "local_available": board and MANIFEST.is_file(), "public_source_confirmed": False}


def caller_file(path, limit):
    if not isinstance(path, str) or not path:
        raise Error("INVALID_ARGUMENT")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or not 1 <= info.st_size <= limit:
            raise Error("INVALID_ARGUMENT")
        data = stream.read(limit + 1)
        if len(data) != info.st_size:
            raise Error("STALE_PLAN")
        return data


def package_files(data):
    expected = {FIRMWARE + name: checksum
                for checksum, name in (line.split() for line in MANIFEST.read_text().splitlines())}
    with tempfile.TemporaryFile() as source:
        source.write(data)
        source.seek(0)
        with subprocess.Popen(["/usr/bin/zstd", "-dc", "--memory=32MB"],
                              stdin=source, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as decoder:
            payload = decoder.stdout.read(2 * LIMIT + 1)
            if len(payload) > 2 * LIMIT:
                decoder.kill()
            if decoder.wait() or len(payload) > 2 * LIMIT:
                raise Error("INVALID_ARGUMENT")
    permitted = {".PKGINFO", ".BUILDINFO", ".MTREE", *expected}
    directories = {"usr", "usr/lib", "usr/lib/firmware", "usr/lib/firmware/brcm"}
    actual = {}
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as archive:
        for member in archive:
            if member.isdir() and member.name in directories and not (member.mode & 0o7022):
                continue
            if (not member.isreg() or member.name not in permitted or member.name in actual or
                    member.mode & 0o7133 or member.uid or member.gid):
                raise Error("INVALID_ARGUMENT")
            actual[member.name] = archive.extractfile(member).read()
    if ".PKGINFO" not in actual or any(
            hashlib.sha256(actual.get(path, b"")).hexdigest() != sha for path, sha in expected.items()):
        raise Error("INVALID_ARGUMENT")
    values = {}
    for line in actual[".PKGINFO"].decode().splitlines():
        key, sep, value = line.partition(" = ")
        if sep:
            values.setdefault(key, []).append(value)
    version = values.get("pkgver", [])
    if (values.get("pkgname") != [NAME] or values.get("arch") not in (["any"], ["aarch64"])
            or values.get("depend") != ["wireless-regdb"] or values.keys() & {"replaces", "provides", "backup"}
            or set(values.get("conflict", [])) - {"ap6256-firmware", "opiarch-firmware"}
            or len(version) != 1 or not re.fullmatch(r"[a-zA-Z0-9._+:-]+", version[0])):
        raise Error("INVALID_ARGUMENT")
    return version[0]


def review(action, data=b"", signature=b""):
    if action not in {"install", "remove"}:
        raise Error("INVALID_ARGUMENT")
    if not compatible():
        raise Error("UNSUPPORTED")
    version = installed()
    if action == "remove":
        if data or signature:
            raise Error("INVALID_ARGUMENT")
        if not version:
            raise Error("NOT_INSTALLED")
        candidate = None
    else:
        if not (1 <= len(data) <= LIMIT and 1 <= len(signature) <= SIGNATURE_LIMIT):
            raise Error("INVALID_ARGUMENT")
        candidate = package_files(data)
    result = {"action": action, "package": NAME, "installed_version": version, "version": candidate,
              "archive_sha256": hashlib.sha256(data).hexdigest(),
              "signature_sha256": hashlib.sha256(signature).hexdigest(), "requires_reboot": True}
    return result | {"plan_token": digest(result)}


def verify_signature(archive, signature):
    keydir = packages.capture(packages.CONF, "GPGDir").strip()
    check = subprocess.run(["/usr/bin/gpg", "--no-options", "--batch", "--homedir", keydir,
                            "--status-fd", "1", "--verify", str(signature), str(archive)],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=30, env=packages.ENV)
    lines = check.stdout.splitlines()
    if (check.returncode or sum(line.startswith(b"[GNUPG:] VALIDSIG ") for line in lines) != 1 or
            not any(line.startswith((b"[GNUPG:] TRUST_FULLY", b"[GNUPG:] TRUST_ULTIMATE")) for line in lines)):
        raise packages.failure("KEYRING")


def apply(action, token, data=b"", signature=b""):
    require_token(token)
    with snapshots.lock():
        packages.policy()
        packages.preflight()
        with tempfile.TemporaryDirectory(prefix="wireless-", dir=snapshots.STATE) as directory:
            directory = Path(directory)
            config = directory / "pacman.conf"
            config.write_text(CONFIG)
            command = [packages.PACMAN, "--config", str(config), "--noconfirm"]
            if action == "install":
                archive = directory / (NAME + ".pkg.tar.zst")
                sigpath = archive.with_suffix(archive.suffix + ".sig")
                archive.write_bytes(data)
                sigpath.write_bytes(signature)
                verify_signature(archive, sigpath)
                operation = ["-U", "--", str(archive)]
            else:
                operation = ["-R", "--", NAME]
            checked = review(action, data, signature)
            if checked["plan_token"] != token:
                raise Error("STALE_PLAN")
            if action == "install":
                inventory = packages.inventory()
                if {"ap6256-firmware", "opiarch-firmware"} & inventory.keys():
                    raise packages.failure("TRANSACTION", "OPERATION_FAILED")
            with snapshots.checkpoint("before_packages", already_locked=True) as audit:
                packages.capture(*command, *operation, timeout=180)
                audit["status"] = "completed"
            version = installed()
            if (action == "install" and
                    (version != checked["version"] or set((devices.ap6256_firmware() or {}).values()) != {"verified"})):
                raise packages.failure("TRANSACTION", "OPERATION_FAILED")
            if action == "remove" and version:
                raise packages.failure("TRANSACTION", "OPERATION_FAILED")
    return {"package": NAME, "installed_version": version, "requires_reboot": True}


def request(operation, action, path=None, token=None, polkit=False):
    if action == "install":
        if not isinstance(path, str) or not path.endswith(".pkg.tar.zst"):
            raise Error("INVALID_ARGUMENT")
        data, signature = caller_file(path, LIMIT), caller_file(path + ".sig", SIGNATURE_LIMIT)
    elif action == "remove" and path is None:
        data, signature = b"", b""
    else:
        raise Error("INVALID_ARGUMENT")
    if operation == "plan" and token is None and not polkit:
        return review(action, data, signature)
    if operation != "apply":
        raise Error("INVALID_ARGUMENT")
    require_token(token)
    if polkit:
        with tempfile.TemporaryFile() as payload:
            payload.write(len(data).to_bytes(4, "big") + data + signature)
            payload.seek(0)
            return packages.authorize(["/usr/bin/pkexec", HELPER, action, token], input_stream=payload)
    return apply(action, token, data, signature)


def privileged():
    try:
        if len(sys.argv) != 3 or os.geteuid() != 0:
            raise Error("NOT_AUTHORIZED")
        stream = sys.stdin.buffer
        header = stream.read(4)
        size = int.from_bytes(header, "big")
        if len(header) != 4 or size > LIMIT:
            raise Error("INVALID_ARGUMENT")
        data, signature = stream.read(size), stream.read(SIGNATURE_LIMIT + 1)
        if len(data) != size or len(signature) > SIGNATURE_LIMIT:
            raise Error("INVALID_ARGUMENT")
        print("OPIARCH_RESULT " + json.dumps(apply(*sys.argv[1:], data, signature)))
    except Error as exc:
        sys.exit("OPIARCH_ERROR " + (exc.reason or exc.code))
    except (OSError, ValueError, tarfile.TarError, subprocess.SubprocessError):
        sys.exit("OPIARCH_ERROR TRANSACTION")
