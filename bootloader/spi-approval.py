#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Offline SPI evidence and unsigned approval template; never accesses MTD."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import zlib

CAPACITY = 16 * 1024 * 1024
ERASE = 4096
PAYLOAD = 1775104
CANDIDATE = "4bcba12431dbb8ed1c5140e8307b39b68f7e66a494e9f2670cf87107bcf07c12"
RECOVERY = "2026.01-opiarch-ram-recovery-1c4495317d5c+"
EXTENT = (PAYLOAD + ERASE - 1) // ERASE * ERASE
SIZES = (0x1000, 0x2000, 0x4000, 0x8000, 0x10000, 0x1f000, 0x20000, 0x40000, 0x80000)
VAR = re.compile(rb"[A-Za-z0-9_][A-Za-z0-9_.-]*=")


def read_regular(path, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        s = os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_size > limit:
            raise ValueError("not a bounded regular file")
        data = f.read(limit + 1)
        if len(data) != s.st_size:
            raise ValueError("file changed while reading")
        return data


def scan(raw):
    if len(raw) != CAPACITY:
        raise ValueError("expected entire 16 MiB raw MTD backup")
    occupied = []
    for pos in range(0, len(raw), ERASE):
        if raw[pos:pos+ERASE] == b"\xff" * ERASE:
            continue
        if occupied and occupied[-1][1] == pos:
            occupied[-1][1] += ERASE
        else:
            occupied.append([pos, pos+ERASE])
    fits = []
    env = []
    for pos in range(0, len(raw), ERASE):
        if raw[pos:pos+4] == b"\xd0\x0d\xfe\xed":
            size = struct.unpack_from(">I", raw, pos+4)[0]
            if 40 <= size <= len(raw)-pos:
                fits.append({"offset": hex(pos), "fdt_size": size})
        for header in (4, 5):
            if header == 5 and raw[pos+4] not in (0, 1, 255):
                continue
            if not VAR.match(raw, pos+header):
                continue
            for size in SIZES:
                if pos+size > len(raw):
                    continue
                stored = struct.unpack_from("<I", raw, pos)[0]
                body = raw[pos+header:pos+size]
                if zlib.crc32(body) != stored:
                    continue
                stop = body.find(b"\0\0")
                if stop < 0:
                    continue
                entries = body[:stop].split(b"\0")
                if not all(VAR.match(entry) for entry in entries):
                    continue
                env.append({"offset": hex(pos), "size": size,
                            "header_bytes": header, "entry_count": len(entries),
                            "overlaps_erase_extent": pos < EXTENT})
    return {"size": CAPACITY, "erase_size": ERASE, "candidate_extent": hex(EXTENT),
            "non_erased_ranges_end_exclusive": [[hex(a), hex(b)] for a,b in occupied],
            "bounded_fdt_headers": fits, "crc_valid_environment_candidates": env,
            "layout_approved": False,
            "warning": "Heuristic only: aligned offsets and listed sizes; no match does not prove absence. No variable values or private hashes emitted."}


def validate_capture(metadata, raw, target=None):
    if len(raw) != CAPACITY:
        raise ValueError("expected whole NOR backup")
    original = hashlib.sha256(raw).hexdigest()
    if target is None:
        target = metadata["target"]
    expected = {"board": "Orange Pi 3B v2.1", "device": "mtd0", "name": "spi4.0", "type": "nor",
                "size": CAPACITY, "erasesize": ERASE, "offset": None,
                "sysfs": "/sys/devices/platform/fe300000.spi/spi_master/spi4/spi4.0/mtd/mtd0"}
    if (set(target) != set(expected) | {"dev"}
            or any(type(target[k]) is not type(v) or target[k] != v for k,v in expected.items())
            or target["dev"] != "90:0"):
        raise ValueError("unqualified target")
    if (type(metadata.get("schema")) is not int or metadata["schema"] != 1
        or metadata.get("target") != target or metadata.get("file") != "spi-backup.bin"
        or type(metadata.get("bytes")) is not int or metadata["bytes"] != CAPACITY
        or metadata.get("sha256") != original):
        raise ValueError("backup metadata mismatch")
    return target, original


def unsigned_approval(target, original, operation, before, desired, extent, qualification):
    return {"schema": 3, "purpose": "first-write" if qualification else "production",
            "target": target, "board_id": None, "original_sha256": original,
            "candidate_sha256": CANDIDATE, "recovery_version": RECOVERY,
            "operation": operation, "before_sha256": before, "desired_sha256": desired,
            "erase_start": 0, "erase_extent": extent,
            "id": None, "expires_at": None, "clock": None,
            "layout_reviewed": False, "offboard_backup_verified": False}


def template(audit, metadata, raw, *, qualification=False):
    target, original = validate_capture(metadata, raw, audit["target"])
    candidate = audit["layout"]["candidate"]
    plan = audit["plan"]
    if (audit["layout"].get("structure") != "pass" or candidate.get("sha256") != CANDIDATE or
        candidate.get("bytes") != PAYLOAD or plan.get("capacity") != CAPACITY or
        plan.get("before_sha256") != original or plan.get("erase_start") != 0 or
        plan.get("erase_extent") != EXTENT or audit.get("backup_matches_current") is not True):
        raise ValueError("audit does not bind exact candidate/current backup")
    desired = plan.get("desired_sha256")
    if not isinstance(desired, str) or not re.fullmatch(r"[a-f0-9]{64}", desired):
        raise ValueError("invalid desired digest")
    if qualification and desired == original:
        raise ValueError("first-write qualification cannot be a no-op")
    return unsigned_approval(target, original, "update", original, desired, EXTENT, qualification)


def restore_template(metadata, raw, current_metadata, current, *, qualification=False):
    """Derive both hashes from separate complete captures; never access hardware."""
    target, original = validate_capture(metadata, raw)
    _, before = validate_capture(current_metadata, current, target)
    if qualification and (current == raw or current[EXTENT:] != raw[EXTENT:]):
        raise ValueError("first-write restore is a no-op or changes outside the approved envelope")
    return unsigned_approval(target, original, "restore", before, original,
                             EXTENT if qualification else CAPACITY, qualification)


def read_json(path, limit):
    def pairs(items):
        result = dict(items)
        if len(result) != len(items):
            raise ValueError("duplicate JSON field")
        return result
    return json.loads(read_regular(path, limit), object_pairs_hook=pairs)


def read_capture(path):
    return read_json(path / "backup.json", 65536), read_regular(path / "spi-backup.bin", CAPACITY)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("scan")
    s.add_argument("raw", type=Path)
    t = sub.add_parser("template")
    t.add_argument("audit", type=Path)
    t.add_argument("backup", type=Path)
    t.add_argument("output", type=Path)
    t.add_argument("--qualification", action="store_true")
    r = sub.add_parser("restore-template", help="unsigned restore template from original and current full captures")
    r.add_argument("backup", type=Path)
    r.add_argument("current", type=Path)
    r.add_argument("output", type=Path)
    r.add_argument("--qualification", action="store_true")
    a = parser.parse_args()
    try:
        if a.command == "scan":
            print(json.dumps(scan(read_regular(a.raw, CAPACITY)), indent=2))
        else:
            metadata, raw = read_capture(a.backup)
            if a.command == "template":
                result = template(read_json(a.audit, 1024*1024), metadata, raw,
                                  qualification=a.qualification)
            else:
                current_metadata, current = read_capture(a.current)
                result = restore_template(metadata, raw, current_metadata, current,
                                          qualification=a.qualification)
            fd = os.open(a.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
            with os.fdopen(fd, "w") as out:
                json.dump(result, out, indent=2)
                out.write("\n")
                out.flush()
                os.fsync(out.fileno())
            print("Unsigned private template created; both approval gates false. Do not sign yet.")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"ERROR: {exc}\n")


if __name__ == "__main__":
    main()
