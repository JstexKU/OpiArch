# SPDX-License-Identifier: GPL-3.0-only
"""Manage the microSD Extlinux selector independently of the running /boot."""
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import uuid

from . import installer, packages, recovery, snapshots as s
from .core import Error, digest, require_token

CONFIG = "extlinux/extlinux.conf"
FIELDS = ("LINUX", "INITRD", "FDT")
MARK = "opiarch.bootcfg="
PENDING = s.STATE / "boot-switch.json"


def check(ok):
    if not ok:
        raise installer.reason("INSTALL_BOOT")


def run(*args):
    return subprocess.check_output(args, timeout=30, text=True).strip()


def inventory():
    rows = json.loads(run("lsblk", "-Jlb", "-o", "NAME,TYPE,FSTYPE,UUID,PARTUUID,MAJ:MIN,MOUNTPOINTS"))["blockdevices"]
    result = {}
    for medium, pattern in (("sd", r"mmcblk[0-9]+"), ("nvme", r"nvme[0-9]+n[0-9]+")):
        disks = [r["name"] for r in rows if r["type"] == "disk" and re.fullmatch(pattern, r["name"])
                 and (medium != "sd" or Path("/sys/block", r["name"], "device/type").read_text().strip() == "SD")]
        if not disks:
            continue
        check(len(disks) == 1)
        pair = {}
        for part, fs in (("p1", "vfat"), ("p2", "btrfs")):
            matches = [r for r in rows if r["name"] == disks[0] + part and r["type"] == "part"]
            check(len(matches) == 1)
            row = matches[0]
            check(row["fstype"] == fs and row["uuid"] and row["partuuid"])
            check(re.fullmatch(r"[a-fA-F0-9]{4}-[a-fA-F0-9]{4}", row["uuid"]) if part == "p1"
                  else str(uuid.UUID(row["uuid"])) == row["uuid"].lower())
            for key in ("uuid", "partuuid"):
                check(sum((r[key] or "").lower() == row[key].lower() for r in rows) == 1)
            pair[part] = row
        result[medium] = pair
    return result


def identity(pair, volume="@"):
    return {"root_uuid": str(uuid.UUID(pair["p2"]["uuid"])),
            "boot_uuid": pair["p1"]["uuid"].lower(), "root_volume": volume}


def current(disks, mounted, args):
    matches = [name for name, pair in disks.items() if identity(pair, mounted["root_volume"]) == mounted]
    check(len(matches) == 1)
    check([x.lower() for x in args if x.startswith("root=")] == ["root=uuid=" + mounted["root_uuid"]])
    marks = [x[len(MARK):].lower() for x in args if x.startswith(MARK)]
    sources = [name for name, pair in disks.items() if marks == [identity(pair)["boot_uuid"]]]
    return {"system": matches[0], "mounted_boot": mounted["boot_uuid"],
            "configuration_source": sources[0] if len(sources) == 1 else "unknown",
            "root_volume": mounted["root_volume"]}


@contextmanager
def volume(row, write=False, subvolume=None):
    check(not any(row["mountpoints"]) or (subvolume and not write and row["fstype"] == "btrfs"))
    with tempfile.TemporaryDirectory(dir=s.STATE) as name:
        path = Path(name)
        opts = "nodev,nosuid,noexec," + ("rw" if write else "ro")
        if row["fstype"] == "btrfs":
            opts += ",subvol=" + (subvolume or "@") + ("" if subvolume else ",nologreplay")
        run("mount", "-i", "-t", row["fstype"], "-o", opts, "/dev/" + row["name"], name)
        try:
            device = run("findmnt", "-n", "-M", name, "-o", "SOURCE").split("[")[0]
            check(device == "/dev/" + row["name"])
            mounted = s.mounted(path)
            check(mounted["uuid"].lower() == row["uuid"].lower())
            if row["fstype"] == "btrfs":
                check(mounted["fsroot"] == "/" + (subvolume or "@"))
            yield path
        finally:
            run("umount", name)


def select(config, label, boot_uuid):
    check(re.fullmatch(r"[a-f0-9]{4}-[a-f0-9]{4}", boot_uuid))
    default, _ = s.extlinux(config)
    config = recovery.set_default(config, default, label)
    lines = []
    active = False
    for line in config.splitlines():
        if line.startswith("LABEL "):
            active = line == "LABEL " + label
        if line.strip().startswith("APPEND "):
            line = re.sub(r" opiarch\.bootcfg=[a-f0-9]{4}-[a-f0-9]{4}$", "", line)
            check(MARK not in line)
            if active:
                line += " " + MARK + boot_uuid
        lines.append(line)
    updated = "\n".join(lines) + "\n"
    check(s.extlinux(updated)[1][label]["APPEND"].endswith(" " + MARK + boot_uuid))
    return updated


def replace(path, old, new):
    backup = path.with_name("extlinux.before-switch")
    check(path.read_text() == old and not backup.is_symlink())
    s.atomic(backup, old, None)
    check(backup.read_text() == old and path.read_text() == old)
    try:
        s.atomic(path, new, None)
        check(path.read_text() == new)
    except BaseException:
        if path.read_text() == new:
            s.atomic(path, old, None)
        raise


def check_fstab(root, dest):
    rows = [line.split() for line in s.asset(root, "etc/fstab").read_text().splitlines()
            if line.strip() and not line.lstrip().startswith("#")]
    for mount, kind, key in (("/", "btrfs", "root_uuid"), ("/boot", "vfat", "boot_uuid")):
        matches = [r for r in rows if len(r) >= 4 and r[1] == mount]
        check(len(matches) == 1)
        row = matches[0]
        check(row[0].lower() == "uuid=" + dest[key] and row[2] == kind)
        if mount == "/":
            check([v for v in row[3].split(",") if v.startswith(("subvol=", "subvolid="))]
                  == ["subvol=" + dest["root_volume"]])


def switch(disks, info, target, token, *, recovery_change=False):
    check("sd" in disks and target in disks)
    active = info["system"]
    sd = identity(disks["sd"])
    with ExitStack() as stack:
        def access(medium, part):
            if medium == active:
                return s.BOOT if part == "p1" else s.ROOT
            return stack.enter_context(volume(disks[medium][part], bool((token or recovery_change) and medium == "sd" and part == "p1")))

        menu = access("sd", "p1")
        path = s.asset(menu, CONFIG)
        old = path.read_text()
        default, entries = s.extlinux(old)
        check(not default.startswith("recovery-"))
        check(all(not line.strip() or line.strip().startswith("#") or
                  line.strip().split()[0] in {"DEFAULT", "TIMEOUT", "MENU", "LABEL", "LINUX", "INITRD", "FDT", "APPEND"}
                  for line in old.splitlines()))
        original = default
        if default.startswith("nvme-"):
            original = s.asset(path.parent, "opiarch.sd-default").read_text().strip()
        check(not original.startswith(("nvme-", "recovery-")))
        sd_entry = s.boot_entry(old, sd, original)
        for key in FIELDS:
            check(s.asset(menu, sd_entry[key]).stat().st_size)
        dest = identity(disks[target])
        boot = access("nvme", "p1") if target == "nvme" else menu
        root = access(target, "p2")
        cfg = s.asset(boot, CONFIG).read_text()
        label = original
        copies = {}
        base = recovery.set_default(old, default, original)
        if recovery_change:
            check(default == "nvme-managed")
        # The recovery selector belongs to the filesystem that owns its snapshot.
        if target == "nvme":
            record = json.loads(s.asset(root, "var/lib/opiarch/migration.json").read_text())
            check(record["medium"] == "nvme" and record["root_uuid"].lower() == dest["root_uuid"]
                  and record["boot_uuid"].lower() == dest["boot_uuid"])
            label = "nvme-" + dest["root_uuid"].replace("-", "")
            check(label in entries)
            s.boot_entry(old, dest, label)
            selected = s.extlinux(cfg)[0]
            if selected.startswith("recovery-"):
                check(active == "nvme" and re.fullmatch("recovery-[a-f0-9]{24}", selected))
                dest["root_volume"] = "@opiarch-restore-" + selected[9:]
            row = s.boot_entry(cfg, dest, selected)
        else:
            row = sd_entry
        check(active != target or info["root_volume"] == "@" or target == "nvme")
        if not recovery_change:
            check(info["root_volume"] == "@" and dest["root_volume"] == "@")
        if recovery_change and dest["root_volume"] != info["root_volume"]:
            root = stack.enter_context(volume(disks[target]["p2"], subvolume=dest["root_volume"]))
        check_fstab(root, dest)
        assets = {k: s.asset(boot, row[k]) for k in FIELDS}
        hashes = {k: s.file_digest(p) for k, p in assets.items()}
        check(all(p.stat().st_size for p in assets.values()))
        from .live_install import load_backend, ENGINE
        engine = load_backend("boot_validation", ENGINE / "migration-target.py")
        engine.boot_release(assets["INITRD"], root, assets["LINUX"])
        base = re.sub(r"(?ms)^LABEL nvme-managed\n.*?(?=^LABEL |\Z)", "", base)
        if target == "nvme":
            label = "nvme-managed"
            folder = "/opiarch-nvme/" + digest(hashes)
            lines = ["LABEL " + label, "  MENU LABEL OpiArch NVMe / " + selected]
            for key in FIELDS:
                name = folder + "/" + key.lower()
                copies[name] = (assets[key], hashes[key])
                lines.append("  " + key + " " + name)
            args = " ".join(arg for arg in row["APPEND"].split()
                            if not arg.startswith((MARK, "opiarch.source=")))
            lines.append("  APPEND " + args + " opiarch.source=" + sd["root_uuid"])
            base = base.rstrip() + "\n\n" + "\n".join(lines) + "\n"
        new = select(base, label, sd["boot_uuid"])
        s.boot_entry(new, dest, label)
        plan = info | {"target": target, "selector": "sd", "previous": default, "next": label,
                       "destination": dest, "assets": hashes, "before": digest(old), "after": digest(new),
                       "devices": {k: [r["partuuid"] for r in pair.values()] for k, pair in disks.items()},
                       "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip()}
        now = time.clock_gettime(time.CLOCK_BOOTTIME)
        if not token and not recovery_change:
            plan["nonce"] = uuid.uuid4().hex
            s.save(PENDING, {"plan": plan, "issued": now})
            return plan | {"plan_token": digest(plan)}
        if not recovery_change:
            saved = s.json_read(PENDING)
            plan["nonce"] = saved["plan"]["nonce"]
            if plan != saved["plan"] or digest(plan) != token or not 0 <= now - saved["issued"] < 300:
                raise Error("STALE_PLAN")
            PENDING.unlink()
        for name, (source, checksum) in copies.items():
            dest_path = menu / name.lstrip("/")
            check(not dest_path.parent.parent.is_symlink() and not dest_path.parent.is_symlink()
                  and not dest_path.is_symlink())
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            recovery.copy_verified(source, dest_path, checksum)
        check(s.layout() == identity(disks[active], info["root_volume"]))
        check(all(s.file_digest(assets[k]) == hashes[k] for k in FIELDS))
        if not default.startswith("nvme-"):
            s.atomic(path.with_name("opiarch.sd-default"), original, None)
        replace(path, old, new)
        return plan | {"requires_reboot": True}


def mirror_recovery(identity):
    # Called inside the snapshot lock and the Pacman exclusion window.
    args = Path("/proc/cmdline").read_text().split()
    if not any(x.startswith(MARK) for x in args):
        # A legacy NVMe cmdline cannot tell which menu was used. Establish
        # managed boot once before staging a cross-disk recovery selection.
        if (s.ROOT / "var/lib/opiarch/migration.json").is_file():
            record = s.json_read(s.ROOT / "var/lib/opiarch/migration.json")
            if record.get("medium") == "nvme":
                check("sd" not in inventory())
        return
    disks = inventory()
    info = current(disks, identity, args)
    check(info["configuration_source"] != "unknown")
    if info["system"] == "nvme" and info["configuration_source"] == "sd":
        os.unshare(os.CLONE_NEWNS)
        run("mount", "--make-rprivate", "/")
        switch(disks, info, "nvme", None, recovery_change=True)


def request(operation, medium=None, token=None, polkit=False):
    if operation == "switch-apply":
        require_token(token)
    elif operation not in {"switch-plan", "switch-status"} or token is not None:
        raise Error("INVALID_ARGUMENT")
    if (operation == "switch-status" and medium is not None or
            operation != "switch-status" and medium not in ("sd", "nvme")):
        raise Error("INVALID_ARGUMENT")
    if polkit:
        return packages.authorize(["/usr/bin/pkexec", installer.HELPER, operation]
                                  + ([medium] if medium else []) + ([token] if token else []))
    with s.lock():
        try:
            disks = inventory()
            info = current(disks, s.layout(), Path("/proc/cmdline").read_text().split())
            if operation == "switch-status":
                return info
            os.unshare(os.CLONE_NEWNS)
            run("mount", "--make-rprivate", "/")
            with s.pacman_idle():
                return switch(disks, info, medium, token)
        except (OSError, KeyError, ValueError, subprocess.SubprocessError):
            raise installer.reason("INSTALL_BOOT") from None
