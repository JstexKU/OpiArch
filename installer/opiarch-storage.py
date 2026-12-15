#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Guarded SD expansion and read-only migration planning."""
import argparse
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

STATE = Path("/var/lib/opiarch")
BLOCK_SYSFS = Path("/sys/class/block")
MARKER = Path("/usr/share/opiarch/sd-layout-v1")
LINUX = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"
FAT = "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7"


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def table(disk):
    return json.loads(run("sfdisk", "--json", disk))["partitiontable"]


def geometry(t, sectors):
    if t["label"] != "gpt" or t.get("sectorsize") != 512:
        raise ValueError("not the supported 512-byte-sector GPT layout")
    p = t["partitions"]
    if len(p) != 2:
        raise ValueError("expected exactly two partitions")
    b, root = p
    if (b["start"], b["size"], b.get("name"), b["type"].upper()) != (
            32768, 2097152, "OPIARCH_BOOT", FAT):
        raise ValueError("unexpected boot partition")
    if (root["start"], root.get("name"), root["type"].upper()) != (
            2129920, "OPIARCH_ROOT", LINUX):
        raise ValueError("unexpected root partition")
    if root.get("attrs") or b.get("attrs"):
        raise ValueError("unexpected GPT attributes")
    # Standard GPT reserves final 33 sectors for its secondary table/header.
    end = sectors - 34
    current = root["start"] + root["size"] - 1
    if root["size"] <= 0 or current > end:
        raise ValueError("invalid root partition extent")
    return b, root, end


def block(path):
    if not stat.S_ISBLK(os.stat(path).st_mode):
        raise ValueError("expected block device")
    return str(Path(path).resolve())


def mount_source(target, fs):
    if run("findmnt", "-n", "-o", "FSTYPE", "--mountpoint", target) != fs:
        raise ValueError("unexpected filesystem at " + target)
    source = run("findmnt", "-n", "-o", "SOURCE", "--mountpoint", target)
    return block(source.split("[", 1)[0])


def parent(part):
    name = run("lsblk", "-dn", "-o", "PKNAME", part)
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        raise ValueError("unexpected device parent")
    return block("/dev/" + name)


def sd_source():
    if not MARKER.is_file():
        raise ValueError("not an OpiArch SD image")
    model = Path("/sys/firmware/devicetree/base/model").read_text().strip("\0\n")
    if "Orange Pi 3B" not in model or "2.1" not in model:
        raise ValueError("board revision not positively identified")
    root, boot = mount_source("/", "btrfs"), mount_source("/boot", "vfat")
    disk = parent(root)
    if parent(boot) != disk or not re.fullmatch(r"/dev/mmcblk[0-9]+", disk):
        raise ValueError("root and boot are not on the same MMC disk")
    if Path("/sys/class/block", Path(disk).name, "device/type").read_text().strip() != "SD":
        raise ValueError("running root is not microSD")
    if run("findmnt", "-n", "-o", "FSROOT", "--mountpoint", "/") != "/@":
        raise ValueError("root subvolume mismatch")
    return disk, boot, root


def grow(disk, boot, root, mountpoint):
    """Only invoked after production SD validation or owned loop fixture validation."""
    disk, boot, root = map(block, (disk, boot, root))
    if parent(boot) != disk or parent(root) != disk:
        raise ValueError("partition parent mismatch")
    if mount_source(mountpoint, "btrfs") != root:
        raise ValueError("mounted root identity mismatch")
    if run("blockdev", "--getss", disk) != "512":
        raise ValueError("unsupported logical sector size")
    sectors = int(run("blockdev", "--getsz", disk))
    before = table(disk)
    b, p, end = geometry(before, sectors)
    if block(b["node"]) != boot or block(p["node"]) != root:
        raise ValueError("unexpected partition nodes")
    if int(run("blockdev", "--getro", disk)) != 0:
        raise ValueError("read-only source")
    if p["start"] + p["size"] - 1 != end:
        # Keep all IDs, names and starts. No shrink, formatting or bootloader writes.
        run("sgdisk", "-e", "-d", "2", "-n", f'2:{p["start"]}:{end}',
            "-t", "2:8300", "-c", "2:OPIARCH_ROOT", "-u", "2:" + p["uuid"], disk)
    after = table(disk)
    new_b, new_p, new_end = geometry(after, sectors)
    if (before["id"] != after["id"] or b != new_b or
            any(p[k] != new_p[k] for k in ("start", "uuid", "type", "name", "node")) or
            new_p["start"] + new_p["size"] - 1 != new_end):
        raise ValueError("partition readback mismatch; stop and inspect")
    expected = new_p["size"]
    if int(run("blockdev", "--getsz", root)) != expected:
        # If kernel refuses live update, a reboot followed by retry resumes safely.
        subprocess.run(["partx", "--update", "--nr", "2", disk], check=False)
    if int(run("blockdev", "--getsz", root)) != expected:
        raise ValueError("kernel partition size not updated; reboot and retry")
    run("btrfs", "filesystem", "resize", "max", mountpoint)
    return {"partition_bytes": expected * 512, "disk": disk, "root": root}


def expand():
    if os.geteuid() != 0:
        raise ValueError("root privileges required")
    if (STATE / "sd-expanded").exists():
        return {"status": "already expanded"}
    disk, boot, root = sd_source()
    with (STATE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = grow(disk, boot, root, "/")
        temp = STATE / ".sd-expanded.tmp"
        temp.write_text(json.dumps(result) + "\n")
        os.chmod(temp, 0o600)
        os.replace(temp, STATE / "sd-expanded")
        return result


def migration_target(item, medium, aliases, swap, btrfs_members):
    path = item["path"]
    if item["type"] != "disk" or item["ro"] or not aliases or not item.get("serial"):
        return None

    def walk(node):
        yield node
        for child in node.get("children", []):
            yield from walk(child)

    devices = list(walk(item))
    for node in devices:
        name = Path(node["path"]).name
        sysfs = BLOCK_SYSFS / name
        if (any(node.get("mountpoints") or []) or node["type"] not in {"disk", "part"}
                or node["path"] in swap or name in btrfs_members
                or any((sysfs / "holders").iterdir())):
            return None

    identity = (BLOCK_SYSFS / Path(path).name / "diskseq").read_text().strip()
    if not identity.isdecimal():
        raise ValueError("kernel disk sequence unavailable")
    return {"device": path, "by_id": sorted(aliases), "major_minor": item["maj:min"],
            "disk_sequence": int(identity), "medium": medium, "bytes": item["size"],
            "model": item.get("model"), "serial": item["serial"], "partition_table": item.get("pttype"),
            "partitions": [{key: node.get(key) for key in ("path", "maj:min", "size", "partuuid", "fstype")}
                           for node in devices if node["type"] == "part"],
            "boot_path_verified": False, "write_available": False}


def migration_plan(target=None, token=None):
    disk, boot, root = sd_source()
    if not (STATE / "setup-complete").is_file():
        raise ValueError("complete first-boot setup before migration")
    if token and not target:
        raise ValueError("explicit target required to recheck a plan")
    if target is not None:
        target = block(target)
    data = json.loads(run("lsblk", "--tree", "-J", "-b", "-o",
                          "PATH,TYPE,SIZE,RO,MOUNTPOINTS,MODEL,SERIAL,MAJ:MIN,PTTYPE,PARTUUID,FSTYPE"))
    by_id = {}
    for alias in Path("/dev/disk/by-id").glob("*"):
        if alias.is_symlink():
            by_id.setdefault(str(alias.resolve()), []).append(str(alias))
    swap = {str(Path(line.split()[0]).resolve()) for line in
            Path("/proc/swaps").read_text().splitlines()[1:] if line.split()}
    btrfs_members = {entry.name for entry in Path("/sys/fs/btrfs").glob("*/devices/*")}
    candidates = []
    for item in data["blockdevices"]:
        path = item["path"]
        if item["type"] != "disk" or path == disk or item["ro"] or target and path != target:
            continue
        if re.fullmatch(r"/dev/nvme\d+n\d+", path):
            medium = "nvme"
        elif re.fullmatch(r"/dev/mmcblk\d+", path):
            type_file = Path("/sys/class/block", Path(path).name, "device/type")
            if not type_file.is_file() or type_file.read_text().strip() != "MMC":
                continue
            medium = "emmc"
        else:
            continue
        candidate = migration_target(item, medium, by_id.get(path, []), swap, btrfs_members)
        if candidate is not None:
            candidates.append(candidate)
    if target is not None and len(candidates) != 1:
        raise ValueError("target not eligible; no writes permitted")
    result = {"source": disk, "root": root, "boot": boot, "targets": candidates,
              "status": "read-only plan; physical writes unavailable",
              "policy": "offline/quiesced source, new UUIDs, preserve accounts and settings, retain SD"}
    if target:
        reviewed = hashlib.sha256(json.dumps(result, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if token and not hmac.compare_digest(token, reviewed):
            raise ValueError("migration target or layout changed since planning")
        result["plan_token"] = reviewed
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("expand")
    p = sub.add_parser("plan")
    p.add_argument("--target")
    p.add_argument("--recheck-token")
    args = parser.parse_args()
    try:
        result = expand() if args.action == "expand" else migration_plan(args.target, args.recheck_token)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"Storage operation stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
