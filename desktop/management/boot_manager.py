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
LAST_ERROR = Path("/run/opiarch-boot-error.json")


def failure(reason, detail="", exc=None):
    error = installer.reason(reason, "STALE_PLAN" if reason == "BOOT_STALE" else "PRECONDITION_FAILED")
    error.data = {"stage": reason, "diagnostic": str(detail)[:512]}
    if reason in ("BOOT_MOUNT", "BOOT_BUSY", "BOOT_UNMOUNT"):
        error.data["filesystem"] = "btrfs" if "subvol=" in detail else "vfat" if "nodev" in detail else None
    if exc:
        message = str(getattr(exc, "stderr", None) or exc).lower()
        for pattern, category in (("unknown parameter", "unknown_parameter"), ("fsconfig", "fsconfig"),
                                  ("modules", "modules"), ("initramfs", "initramfs"), ("kernel", "kernel")):
            if pattern in message:
                error.data["cause"] = category
                break
        error.data["status"] = getattr(exc, "returncode", None) or getattr(exc, "errno", None)
        error.data["diagnostic"] = (str(detail) + " " + str(getattr(exc, "stderr", None) or exc))[:1024]
    return error


def check(ok, reason="BOOT_CONFIG", detail=""):
    if not ok:
        raise failure(reason, detail)


def asset(root, name):
    try:
        path = s.asset(root, name)
    except Error:
        raise failure("BOOT_FILE", name) from None
    check(path.stat().st_size, "BOOT_FILE", name)
    return path


def entry(config, dest, label):
    args = s.extlinux(config)[1].get(label, {}).get("APPEND", "").split()
    if args:
        check([a.lower() for a in args if a.startswith("root=")] == ["root=uuid=" + dest["root_uuid"]],
              "BOOT_UUID", label + " root=")
    return s.boot_entry(config, dest, label)


def summary(data, lang):
    ru = lang == "ru"
    names = {"nvme-managed": "NVMe (microSD)", "sd": "microSD", "nvme": "NVMe", "unknown": "Неизвестно" if ru else "Unknown"}
    fields = [("system", "Running system", "Текущая система"),
              ("mounted_boot", "Mounted /boot UUID", "UUID подключённого /boot"),
              ("configuration_source", "Boot configuration source", "Источник конфигурации загрузки"),
              ("root_volume", "Root subvolume", "Корневой подтом"),
              ("target", "Boot from", "Загрузиться с"),
              ("selector", "Boot menu on", "Меню загрузки на"),
              ("previous", "Current menu entry", "Текущий пункт меню"),
              ("next", "New menu entry", "Новый пункт меню"),
              ("root_uuid", "Target root UUID", "UUID целевого корня"),
              ("boot_uuid", "Target /boot UUID", "UUID целевого /boot")]
    values = {**data, **{k: v for k, v in data.get("destination", {}).items() if k.endswith("_uuid")}}
    return "\n".join(f"{r if ru else en}  {names.get(values[k], values[k])}"
                     for k, en, r in fields if k in values)


def run(*args):
    return subprocess.check_output(args, timeout=30, text=True, stderr=subprocess.PIPE, errors="replace").strip()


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
            check(len(matches) == 1, "BOOT_CONFIG", disks[0] + part)
            row = matches[0]
            check(row["fstype"] == fs, "BOOT_CONFIG", fs)
            check(row["uuid"] and row["partuuid"], "BOOT_UUID", row["name"])
            check(re.fullmatch(r"[a-fA-F0-9]{4}-[a-fA-F0-9]{4}", row["uuid"]) if part == "p1"
                  else re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", row["uuid"].lower()), "BOOT_UUID", row["name"])
            for key in ("uuid", "partuuid"):
                check(sum((r[key] or "").lower() == row[key].lower() for r in rows) == 1, "BOOT_UUID", key)
            pair[part] = row
        result[medium] = pair
    return result


def identity(pair, volume="@"):
    return {"root_uuid": str(uuid.UUID(pair["p2"]["uuid"])),
            "boot_uuid": pair["p1"]["uuid"].lower(), "root_volume": volume}


def current(disks, mounted, args):
    matches = [name for name, pair in disks.items() if identity(pair, mounted["root_volume"]) == mounted]
    check(len(matches) == 1, "BOOT_UUID", "mounted / and /boot")
    check([x.lower() for x in args if x.startswith("root=")] == ["root=uuid=" + mounted["root_uuid"]], "BOOT_UUID", "/proc/cmdline")
    marks = [x[len(MARK):].lower() for x in args if x.startswith(MARK)]
    sources = [name for name, pair in disks.items() if marks == [identity(pair)["boot_uuid"]]]
    return {"system": matches[0], "mounted_boot": mounted["boot_uuid"],
            "configuration_source": sources[0] if len(sources) == 1 else "unknown",
            "root_volume": mounted["root_volume"]}


@contextmanager
def volume(row, write=False, subvolume=None):
    device = "/dev/" + row["name"]
    check(not any(row["mountpoints"]) or (subvolume and not write and row["fstype"] == "btrfs"),
          "BOOT_BUSY", device)
    opts = ("rw" if write else "ro") + ",nodev,nosuid,noexec"
    if row["fstype"] == "btrfs":
        check(not write)
        opts += ",subvol=" + (subvolume or "@") + ",rescue=nologreplay"
    path = Path(tempfile.mkdtemp(dir=s.STATE))
    mounted = False
    try:
        try:
            run("mount", "-i", "-t", row["fstype"], "-o", opts, device, str(path))
            mounted = True
            actual = run("findmnt", "-n", "-M", str(path), "-o", "SOURCE").split("[")[0]
            check(actual == device, "BOOT_MOUNT", device)
            info = s.mounted(path)
            check((info.get("uuid") or "").lower() == row["uuid"].lower(), "BOOT_UUID", device)
            if row["fstype"] == "btrfs":
                check(info["fsroot"] == "/" + (subvolume or "@"), "BOOT_CONFIG", "subvol")
        except Error as exc:
            if exc.reason == "LAYOUT":
                raise failure("BOOT_MOUNT", "findmnt " + device) from None
            raise
        except (OSError, subprocess.SubprocessError) as exc:
            reason = "BOOT_BUSY" if "busy" in str(getattr(exc, "stderr", "")).lower() else "BOOT_MOUNT"
            raise failure(reason, device + " " + opts, exc) from None
        yield path
    finally:
        if mounted:
            try:
                run("umount", str(path))
            except (OSError, subprocess.SubprocessError) as exc:
                raise failure("BOOT_UNMOUNT", device, exc) from None
        # Never recursively remove a mount point, even after a timeout.
        path.rmdir()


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
    rows = [line.split() for line in asset(root, "etc/fstab").read_text().splitlines()
            if line.strip() and not line.lstrip().startswith("#")]
    for mount, kind, key in (("/", "btrfs", "root_uuid"), ("/boot", "vfat", "boot_uuid")):
        matches = [r for r in rows if len(r) >= 4 and r[1] == mount]
        check(len(matches) == 1)
        row = matches[0]
        check(row[0].lower() == "uuid=" + dest[key], "BOOT_UUID", "fstab " + mount)
        check(row[2] == kind)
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
        path = asset(menu, CONFIG)
        old = path.read_text()
        default, entries = s.extlinux(old)
        check(not default.startswith("recovery-"))
        check(all(not line.strip() or line.strip().startswith("#") or
                  line.strip().split()[0] in {"DEFAULT", "TIMEOUT", "MENU", "LABEL", "LINUX", "INITRD", "FDT", "APPEND"}
                  for line in old.splitlines()))
        original = default
        if default.startswith("nvme-"):
            original = asset(path.parent, "opiarch.sd-default").read_text().strip()
        check(not original.startswith(("nvme-", "recovery-")))
        sd_entry = entry(old, sd, original)
        for key in FIELDS:
            asset(menu, sd_entry[key])
        dest = identity(disks[target])
        boot = access("nvme", "p1") if target == "nvme" else menu
        root = access(target, "p2")
        cfg = asset(boot, CONFIG).read_text()
        label = original
        copies = {}
        base = recovery.set_default(old, default, original)
        if recovery_change:
            check(default == "nvme-managed")
        # The recovery selector belongs to the filesystem that owns its snapshot.
        if target == "nvme":
            record = json.loads(asset(root, "var/lib/opiarch/migration.json").read_text())
            check(record["medium"] == "nvme" and record["root_uuid"].lower() == dest["root_uuid"]
                  and record["boot_uuid"].lower() == dest["boot_uuid"], "BOOT_UUID", "migration.json")
            label = "nvme-" + dest["root_uuid"].replace("-", "")
            check(label in entries, "BOOT_CONFIG", "missing FIX3 NVMe entry")
            entry(old, dest, label)
            selected = s.extlinux(cfg)[0]
            if selected.startswith("recovery-"):
                check(active == "nvme" and re.fullmatch("recovery-[a-f0-9]{24}", selected))
                dest["root_volume"] = "@opiarch-restore-" + selected[9:]
            row = entry(cfg, dest, selected)
        else:
            row = sd_entry
        check(active != target or info["root_volume"] == "@" or target == "nvme")
        if not recovery_change:
            check(info["root_volume"] == "@" and dest["root_volume"] == "@")
        if recovery_change and dest["root_volume"] != info["root_volume"]:
            root = stack.enter_context(volume(disks[target]["p2"], subvolume=dest["root_volume"]))
        check_fstab(root, dest)
        assets = {k: asset(boot, row[k]) for k in FIELDS}
        hashes = {k: s.file_digest(p) for k, p in assets.items()}
        from .live_install import load_backend, ENGINE
        engine = load_backend("boot_validation", ENGINE / "migration-target.py")
        try:
            engine.boot_release(assets["INITRD"], root, assets["LINUX"])
        except (OSError, EOFError, ValueError, subprocess.SubprocessError) as exc:
            raise failure("BOOT_KERNEL", "boot_release", exc) from None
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
        entry(new, dest, label)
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
            check(PENDING.is_file(), "BOOT_STALE", "missing plan")
            saved = s.json_read(PENDING)
            plan["nonce"] = saved["plan"]["nonce"]
            if plan != saved["plan"] or digest(plan) != token or not 0 <= now - saved["issued"] < 300:
                raise failure("BOOT_STALE", "token, boot identity, inputs or 300s expiry")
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
        except Error as exc:
            if exc.reason in ("SNAPSHOT_BOOT", "LAYOUT"):
                error = failure("BOOT_CONFIG", exc.reason)
            elif exc.reason and exc.reason.startswith("BOOT_"):
                error = exc
            else:
                raise
        except (OSError, KeyError, ValueError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
            error = failure("BOOT_FILE" if isinstance(exc, FileNotFoundError) else "BOOT_CONFIG", operation, exc)
        try:
            s.save(LAST_ERROR, {"operation": operation, "stage": error.reason,
                                "cause": error.data.get("cause"),
                                "filesystem": error.data.get("filesystem"),
                                "status": error.data.get("status"), "time": int(time.time())}, 0o644)
        except OSError:
            pass
        raise error
