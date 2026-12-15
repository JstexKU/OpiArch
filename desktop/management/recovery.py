# SPDX-License-Identifier: GPL-3.0-only
"""Prepare and select an alternate Btrfs recovery root."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

from . import snapshots as s
from .core import Error, tool


def assert_offline(top, boot):
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    root, fat = s.mounted(top), s.mounted(boot)
    if (top == s.ROOT or root["fstype"] != "btrfs" or root["fsroot"] != "/" or
            fat["fstype"] != "vfat" or not root["uuid"] or not fat["uuid"]):
        s.fail("LAYOUT")
    rows = json.loads(tool("findmnt", "-J", "-l", "-o", "TARGET,UUID"))["filesystems"]
    if {r["target"] for r in rows if r["uuid"] == root["uuid"]} != {str(top)} or {
            r["target"] for r in rows if r["uuid"] == fat["uuid"]} != {str(boot)}:
        s.fail("LAYOUT")
    for volume in ("@home", "@log", "@cache", "@snapshots"):
        s.trusted(top / volume, directory=True)
        tool("btrfs", "subvolume", "show", str(top / volume))
    return {"root_uuid": root["uuid"].lower(), "boot_uuid": fat["uuid"].lower()}


def fstab_for(data, identity, old, target):
    lines = []
    expected = {**s.SEGMENTS, "/": "/" + old}
    for line in data.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            lines.append(line)
            continue
        fields = line.split()
        if len(fields) != 6:
            s.fail("LAYOUT")
        device, mount, fstype, opts, _, _ = fields
        if mount == "/boot":
            if device.lower() != "uuid=" + identity["boot_uuid"] or fstype != "vfat":
                s.fail("LAYOUT")
            lines.append(line)
            continue
        volume = expected.pop(mount, None)
        options = opts.split(",")
        spec = "subvol=" + volume.removeprefix("/") if volume else None
        if (volume is None or fstype != "btrfs" or device.lower() != "uuid=" + identity["root_uuid"] or
                [part for part in options if part.startswith(("subvol=", "subvolid="))] != [spec]):
            s.fail("LAYOUT")
        if mount == "/":
            fields[3] = ",".join(("subvol=" + target if part == spec else part) for part in options)
        lines.append(" ".join(fields))
    if expected or not any(len(line.split()) >= 2 and line.split()[1] == "/boot" for line in lines):
        s.fail("LAYOUT")
    return "\n".join(lines) + "\n"


def append_entry(config, info, target):
    ident = info["id"]
    label = "recovery-" + ident
    if re.search(rf"^LABEL {label}$", config, re.M | re.I):
        s.fail("SNAPSHOT_DATA")
    s.boot_entry(config, info | {"root_volume": "@"})
    args = info["boot_entry"]["APPEND"].split()
    args = ["rootflags=subvol=" + target if arg.startswith("rootflags=subvol=") else arg for arg in args]
    stanzas = ["", "LABEL " + label, "  MENU LABEL OpiArch recovery " + ident]
    for key in ("LINUX", "INITRD", "FDT"):
        stanzas.append(f"  {key} /opiarch-recovery/{ident}/{key.lower()}")
    stanzas.append("  APPEND " + " ".join(args))
    return config.rstrip() + "\n" + "\n".join(stanzas) + "\n"


def target_uuid(path, parent):
    s.trusted(path, directory=True)
    report = tool("btrfs", "subvolume", "show", str(path))
    identity = re.search(r"^\s*UUID:\s*([0-9a-f-]{36})\s*$", report, re.M)
    source = re.search(r"^\s*Parent UUID:\s*([0-9a-f-]{36})\s*$", report, re.M)
    if not identity or not source or source[1] != parent:
        s.fail("SNAPSHOT_DATA")
    return identity[1]


def copy_verified(source, target, checksum):
    if os.path.lexists(target):
        if s.file_digest(target) != checksum:
            s.fail("SNAPSHOT_BOOT")
        return
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".opiarch-copy-", delete=False) as output:
        temporary = Path(output.name)
        try:
            with source.open("rb") as stream:
                shutil.copyfileobj(stream, output)
            output.flush()
            os.fsync(output.fileno())
            if s.file_digest(temporary) != checksum or os.path.lexists(target):
                s.fail("SNAPSHOT_BOOT")
            temporary.rename(target)
            s.flush_directory(target.parent)
        finally:
            temporary.unlink(missing_ok=True)


def stage(top, boot, ident, token):
    s.require_token(token)
    return stage_root(top, boot, ident, token, assert_offline(top, boot))


def stage_root(top, boot, ident, token, identity, *, online=False):
    base = s.store(top / "@snapshots")
    place = s.entry_dir(base, ident)
    journal = base / "pending.json"
    pending = s.json_read(journal)
    if pending.get("id") != ident:
        s.fail("RECOVERY_STATE")
    if pending.get("staged"):
        return {"staged": True, "already_prepared": True, "boot_label": pending["boot_label"],
                "target": pending["root_volume"], "state": pending.get("state", "prepared")}
    info = s.verify_point(place, identity)
    config_path = s.asset(boot, "extlinux/extlinux.conf")
    config = config_path.read_text()
    report = {"point": s.public_point(info), "pending": pending,
              "boot_config_sha256": s.file_digest(config_path),
              "source": info["subvolume_uuid"], "target": "@opiarch-restore-" + ident}
    actual = s.digest(report)
    if token == "0" * 64:
        return report | {"plan_token": actual}
    if token != actual:
        raise Error("STALE_PLAN")
    target = report["target"]
    target_path = top / target
    if online:
        assert_target_unmounted(target)
    destination = boot / "opiarch-recovery" / ident
    if any(path.is_symlink() for path in (target_path, destination.parent, destination)):
        s.fail("SNAPSHOT_BOOT")
    prior = destination / "extlinux.before"
    if pending.get("state") != "preparing":
        if target_path.exists() or destination.exists():
            s.fail("SNAPSHOT_DATA")
        pending |= {"state": "preparing", "original_config_sha256": report["boot_config_sha256"],
                    "previous_default": s.extlinux(config)[0]}
        s.save(journal, pending)
        s.index(base, boot=boot, identity=identity | {"root_volume": "@"})
    if os.path.lexists(prior):
        if s.file_digest(prior) != pending["original_config_sha256"]:
            s.fail("SNAPSHOT_BOOT")
        original = prior.read_text()
    elif report["boot_config_sha256"] == pending["original_config_sha256"]:
        original = config
    else:
        raise Error("STALE_PLAN")
    new_config = append_entry(original, info, target)
    if config not in (original, new_config):
        raise Error("STALE_PLAN")
    fstab = s.trusted(place / "root/etc/fstab")
    new_fstab = fstab_for(fstab.read_text(), identity, info["root_volume"], target)
    missing = sum(s.asset(place / "boot", info["boot_entry"][key]).stat().st_size
                  for key in ("LINUX", "INITRD", "FDT") if not (destination / key.lower()).exists())
    if shutil.disk_usage(boot).free < missing + 1024**2:
        s.fail("SNAPSHOT_SPACE")
    destination.mkdir(parents=True, exist_ok=True)
    if not prior.exists():
        s.atomic(prior, original, None)
    for key in ("LINUX", "INITRD", "FDT"):
        name = info["boot_entry"][key].lstrip("/")
        copy_verified(s.asset(place / "boot", name), destination / key.lower(), info["boot_files"][name])
    if not target_path.exists():
        tool("btrfs", "subvolume", "snapshot", str(place / "root"), str(target_path), timeout=60)
    uuid = target_uuid(target_path, info["subvolume_uuid"])
    s.trusted(target_path / "etc", directory=True)
    database = s.trusted(target_path / "var/lib/pacman", directory=True)
    lock = database / "db.lck"
    if os.path.lexists(lock):
        s.trusted(lock)
        if not s.PACMAN_LOCK_MARKER.fullmatch(lock.read_text()):
            s.fail("SNAPSHOT_DATA")
        lock.unlink()
        s.flush_directory(database)
    target_fstab = s.trusted(target_path / "etc/fstab")
    current_fstab = target_fstab.read_text()
    if current_fstab not in (fstab.read_text(), new_fstab):
        s.fail("LAYOUT")
    if current_fstab != new_fstab:
        s.atomic(target_fstab, new_fstab, 0o644)
    tool("btrfs", "filesystem", "sync", str(top), timeout=60)
    if s.file_digest(config_path) != report["boot_config_sha256"]:
        raise Error("STALE_PLAN")
    if config != new_config:
        s.atomic(config_path, new_config, None)
    s.save(journal, pending | {"staged": True, "state": "prepared", "boot_label": "recovery-" + ident,
                               "root_volume": target, "target_uuid": uuid})
    s.index(base, boot=boot, identity=identity | {"root_volume": "@"})
    return report | {"staged": True, "boot_label": "recovery-" + ident, "state": "prepared"}


def assert_target_unmounted(target):
    root = "/" + target
    for table in Path("/proc").glob("[0-9]*/mountinfo"):
        try:
            rows = table.read_text().splitlines()
        except (FileNotFoundError, ProcessLookupError):
            continue
        for row in rows:
            mounted_root = row.split()[3]
            if mounted_root == root or mounted_root.startswith(root + "/"):
                s.fail("RECOVERY_ACTIVE")


def preparation(queued, identity, boot):
    if (identity["root_volume"] != "@" or not queued or queued.get("staged") or
            queued.get("state", "scheduled") not in {"scheduled", "preparing"}):
        s.fail("RECOVERY_STATE")
    if not isinstance(queued.get("id"), str) or not s.ID.fullmatch(queued["id"]):
        s.fail("RECOVERY_STATE")
    config = s.asset(boot, "extlinux/extlinux.conf")
    data = config.read_text()
    default, _ = s.extlinux(data)
    s.boot_entry(data, identity, default)
    if queued.get("state") == "preparing" and default != queued.get("previous_default"):
        raise Error("STALE_PLAN")
    return {"id": queued["id"], "state": queued.get("state", "scheduled"), "action": "prepare-recovery",
            "active_root": "@", "default": default, "original_default": default,
            "config_digest": s.file_digest(config), "pending": queued, "target": "@opiarch-restore-" + queued["id"]}


def prepare_online(snapshot, token, identity, queued):
    s.require_token(token)
    review = preparation(queued, identity, s.BOOT)
    if review["id"] != snapshot or s.digest(review) != token:
        raise Error("STALE_PLAN")
    s.check_health()
    top = Path(tempfile.mkdtemp(prefix="opiarch-recovery-", dir=s.STATE))
    mounted = False
    try:
        tool("mount", "--no-mtab", "-t", "btrfs", "-o", "subvolid=5",
             "UUID=" + identity["root_uuid"], str(top), timeout=30)
        mounted = True
        root = s.mounted(top)
        if (root["fstype"] != "btrfs" or root["fsroot"] != "/" or
                (root["uuid"] or "").lower() != identity["root_uuid"]):
            s.fail("LAYOUT")
        if preparation(queued, s.layout(), s.BOOT) != review:
            raise Error("STALE_PLAN")
        plan = stage_root(top, s.BOOT, snapshot, "0" * 64, identity, online=True)
        if (plan.get("pending") != queued or
                plan.get("boot_config_sha256") != review["config_digest"]):
            raise Error("STALE_PLAN")
        return stage_root(top, s.BOOT, snapshot, plan["plan_token"], identity, online=True)
    finally:
        if mounted:
            tool("umount", "--no-mtab", str(top), timeout=30)
        # rmdir must never descend into a filesystem left mounted by a failed command.
        top.rmdir()


BOOT_ACTIONS = {"prepare-recovery", "boot-recovery", "confirm-boot", "boot-original", "finish-recovery", "cancel-prepared"}


def state_for(queued, current):
    state = queued.get("state", "prepared" if queued.get("staged") else "scheduled")
    if queued.get("staged") and current == queued.get("root_volume") and state in {"prepared", "awaiting_boot"}:
        return "booted"
    return state


def choices(queued, current, default, original):
    state = state_for(queued, current)
    allowed = []
    if current == "@" and state == "prepared" and default == original:
        allowed.append("boot-recovery")
    if state == "booted":
        allowed.append("confirm-boot")
    if state in {"prepared", "awaiting_boot", "booted", "confirmed", "returning"} and (
            current == queued["root_volume"] or default == queued["boot_label"]):
        allowed.append("boot-original")
    if current == "@" and default == original:
        if state in {"confirmed", "returning"} or "state" not in queued:
            allowed.append("finish-recovery")
        if state in {"prepared", "awaiting_boot"}:
            allowed.append("cancel-prepared")
    return state, allowed


def review_online(queued, identity, boot):
    ident = queued.get("id")
    if not isinstance(ident, str) or not s.ID.fullmatch(ident) or not queued.get("staged"):
        s.fail("RECOVERY_STATE")
    if queued.get("root_volume") != "@opiarch-restore-" + ident or queued.get("boot_label") != "recovery-" + ident:
        s.fail("SNAPSHOT_DATA")
    config = s.asset(boot, "extlinux/extlinux.conf").read_text()
    previous = s.asset(boot, "opiarch-recovery/" + ident + "/extlinux.before").read_text()
    original = s.extlinux(previous)[0]
    active, entries = s.extlinux(config)
    state, actions = choices(queued, identity["root_volume"], active, original)
    return {"id": ident, "state": state, "actions": actions, "active_root": identity["root_volume"],
            "default": active, "original_default": original, "entries": list(entries),
            "config_digest": s.digest(config)}


def plan_online(action, snapshot):
    status = s.status()
    queued = status.get("pending") or {}
    if snapshot != queued.get("id"):
        s.fail("RECOVERY_STATE")
    if action == "prepare-recovery":
        review = status.get("prepare_review")
        if not review or status.get("root_volume") != "@" or review.get("pending") != queued:
            s.fail("RECOVERY_STATE")
        return review | {"plan_token": s.digest(review)}
    review = status.get("boot_review")
    if not review or action not in review["actions"]:
        s.fail("RECOVERY_STATE")
    result = review | {"action": action}
    return result | {"plan_token": s.digest(result)}


def verify_live_target(queued, point):
    target = queued["root_volume"]
    rows = tool("btrfs", "subvolume", "list", "-u", "-q", str(s.ROOT))
    candidates = []
    for line in rows.splitlines():
        info, sep, path = line.partition(" path ")
        if sep and path.removeprefix("<FS_TREE>/") == target:
            parent = re.search(r"\bparent_uuid ([0-9a-f-]{36})(?:\s|$)", info)
            uuid = re.search(r"\buuid ([0-9a-f-]{36})(?:\s|$)", info)
            if parent and uuid and parent[1] == point["subvolume_uuid"]:
                candidates.append(uuid[1])
    if len(candidates) != 1 or queued.get("target_uuid", candidates[0]) != candidates[0]:
        s.fail("SNAPSHOT_DATA")


def set_default(config, expected, label):
    default, entries = s.extlinux(config)
    if default != expected or label not in entries:
        raise Error("STALE_PLAN")
    return re.sub(r"^DEFAULT [a-z0-9-]+$", "DEFAULT " + label, config, count=1, flags=re.M | re.I)


def apply_online(action, snapshot, token):
    s.require_token(token)
    with s.lock(), s.pacman_idle():
        identity = s.layout()
        base = s.store()
        journal = base / "pending.json"
        queued = s.json_read(journal)
        if queued.get("id") != snapshot:
            s.fail("RECOVERY_STATE")
        if action == "prepare-recovery":
            return prepare_online(snapshot, token, identity, queued)
        review = review_online(queued, identity, s.BOOT)
        if action not in review["actions"] or s.digest(review | {"action": action}) != token:
            raise Error("STALE_PLAN")
        path = s.asset(s.BOOT, "extlinux/extlinux.conf")
        config = path.read_text()
        if s.digest(config) != review["config_digest"]:
            raise Error("STALE_PLAN")
        point = s.metadata(s.entry_dir(base, snapshot))
        verify_live_target(queued, point)
        if action in {"boot-recovery", "boot-original"}:
            target = queued["root_volume"] if action == "boot-recovery" else "@"
            label = queued["boot_label"] if action == "boot-recovery" else review["original_default"]
            entry = s.boot_entry(config, identity | {"root_volume": target}, label)
            for key in ("LINUX", "INITRD", "FDT"):
                asset = s.asset(s.BOOT, entry[key])
                if target != "@":
                    saved = point["boot_entry"][key].lstrip("/")
                    if s.file_digest(asset) != point["boot_files"][saved]:
                        s.fail("SNAPSHOT_BOOT")
            backup = path.with_name("extlinux.opiarch.previous")
            if backup.is_symlink():
                s.fail("SNAPSHOT_BOOT")
            s.atomic(backup, config, None)
            changed = set_default(config, review["default"], label)
            if path.read_text() != config:
                raise Error("STALE_PLAN")
            from . import boot_manager
            if boot_manager.MARK in config:
                changed = boot_manager.select(config, label, identity["boot_uuid"])
            try:
                s.atomic(path, changed, None)
                if path.read_text() != changed:
                    s.fail("SNAPSHOT_BOOT")
                boot_manager.mirror_recovery(identity)
            except BaseException:
                if path.read_text() == changed:
                    s.atomic(path, config, None)
                raise
            state = "awaiting_boot" if action == "boot-recovery" else "returning"
        elif action == "confirm-boot":
            entry, release, hashes = s.boot_bundle(s.BOOT, s.ROOT, identity)
            if release != point["kernel"] or os.uname().release != release or any(
                    hashes[entry[key].lstrip("/")] != point["boot_files"][point["boot_entry"][key].lstrip("/")]
                    for key in ("LINUX", "INITRD", "FDT")):
                s.fail("SNAPSHOT_BOOT")
            state = "confirmed"
        else:
            state = "cancelled" if action == "cancel-prepared" else "completed"
        updated = queued | {"state": state, "updated_at": s.now()}
        if state in {"cancelled", "completed"}:
            s.archive_recovery(base, updated, state)
            journal.unlink()
        else:
            s.save(journal, updated)
        s.index(base)
    return {"state": state, "id": snapshot, "requires_reboot": action in {"boot-recovery", "boot-original"}}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("operation", choices=("plan", "stage"))
    parser.add_argument("--top", required=True, type=Path)
    parser.add_argument("--boot", required=True, type=Path)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--confirm")
    args = parser.parse_args()
    try:
        if bool(args.confirm) != (args.operation == "stage") or args.confirm == "0" * 64:
            raise Error("INVALID_ARGUMENT")
        # A global lock also serializes Recovery on its own independent root.
        with s.lock():
            for path in (args.top, args.boot):
                if not path.is_absolute() or path != path.resolve(strict=True):
                    s.fail("LAYOUT")
            data = stage(args.top, args.boot,
                         args.snapshot, args.confirm or "0" * 64)
        print(json.dumps(data, ensure_ascii=False, indent=2))
    except (Error, OSError, ValueError, KeyError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
