# SPDX-License-Identifier: GPL-3.0-only
"""Stage a separate EDID boot entry without rewriting the known-good initramfs."""
import base64
from contextlib import ExitStack
import os
from pathlib import Path
import re
import shutil
import tempfile

from . import backup as external_backup
from . import edid, recovery, snapshots as s
from .core import Error, command, digest, localized, require_token, text

LABEL = "opiarch-edid"
CMDLINE = Path("/proc/cmdline")
MANAGED_INITRD = re.compile(r"/opiarch-edid/([a-f0-9]{64})\.img")
FIRMWARE_DIR = Path("/usr/lib/firmware/edid")
STANDARD_CONFIG = Path("/etc/mkinitcpio.conf")
SPLASH_CONFIG = Path("/usr/share/opiarch/branding/opiarch-mkinitcpio.conf")
DETAILS = {
    "EDID_BOOT": ("Review the original Extlinux entries and any existing display override.",
                  "Проверьте исходные записи Extlinux и действующую подмену EDID."),
    "EDID_DISPLAY": ("The override does not match the connected monitor.",
                     "Подмена EDID не соответствует подключённому монитору."),
    "EDID_CLEANUP": ("Restart and clear the previous startup EDID before installing another override.",
                     "Перезагрузите систему и удалите предыдущую подмену EDID перед установкой новой."),
    "EDID_BUILD": ("The replacement initramfs could not be built and verified.",
                   "Не удалось создать и проверить отдельный initramfs."),
}


def fail(reason):
    raise Error("PRECONDITION_FAILED", reason, localized(*DETAILS[reason]))


def saved_record(boot):
    path = s.asset(boot, "opiarch-edid/state.json")
    record = s.json_read(path)
    if (not isinstance(record, dict) or not re.fullmatch(r"[a-z0-9-]+", record.get("original", ""))
            or record["original"] == LABEL or not MANAGED_INITRD.fullmatch(record.get("initrd", ""))):
        fail("EDID_BOOT")
    return path, record


def original_config(root, config):
    _, record = saved_record(root)
    default, entries = s.extlinux(config)
    original = record["original"]
    if LABEL not in entries:
        return config
    if default not in {LABEL, original} or original not in entries:
        fail("EDID_BOOT")
    if entries[LABEL].get("INITRD") != record["initrd"]:
        fail("EDID_BOOT")
    # Keep unrelated entries, including recovery entries staged after activation.
    if default == LABEL:
        config = recovery.set_default(config, LABEL, original)
    lines = config.splitlines()
    start, = [idx for idx, line in enumerate(lines) if line.strip() == "LABEL " + LABEL]
    end = next((idx for idx in range(start + 1, len(lines)) if re.match(r"^\s*LABEL\s", lines[idx])), len(lines))
    return "\n".join(lines[:start] + lines[end:]).rstrip() + "\n"


def stage_entry(config, entry, connector, stamp):
    original, entries = s.extlinux(config)
    if LABEL in entries:
        fail("EDID_BOOT")
    args = entry["APPEND"].split()
    if any(arg.startswith("drm.edid_firmware=") or arg.startswith("video=" + connector + ":") for arg in args):
        fail("EDID_BOOT")
    arguments = entry["APPEND"] + f" drm.edid_firmware={connector}:edid/opiarch-{stamp}.bin"
    initrd = "/opiarch-edid/" + stamp + ".img"
    new = config.rstrip() + "\n\n" + "\n".join((
        "LABEL " + LABEL, "  MENU LABEL OpiArch custom display EDID",
        "  LINUX " + entry["LINUX"], "  INITRD " + initrd,
        "  FDT " + entry["FDT"], "  APPEND " + arguments, ""))
    return recovery.set_default(new, original, LABEL), {"original": original, "initrd": initrd}


def safe_asset(boot, text, identity):
    for key in ("LINUX", "INITRD", "FDT"):
        s.asset(boot, s.boot_entry(text, identity)[key])


def current(action, device=None, data=None):
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    identity = s.layout()
    if identity["root_volume"] != "@":
        fail("EDID_BOOT")
    conf = s.asset(s.BOOT, "extlinux/extlinux.conf")
    config = conf.read_text()
    default, entries = s.extlinux(config)
    review = {"action": action, "current_default": default, "boot_config_sha256": s.file_digest(conf),
              "root_uuid": identity["root_uuid"], "boot_uuid": identity["boot_uuid"]}
    if action == "clear":
        updated = original_config(s.BOOT, config)
        safe_asset(s.BOOT, updated, identity)
        state, _ = saved_record(s.BOOT)
        return conf, updated, review | {"next_default": s.extlinux(updated)[0], "state_sha256": s.file_digest(state)}, None
    if action != "set" or not data or not device or not edid.CONNECTOR.fullmatch(device):
        raise Error("INVALID_ARGUMENT")
    if LABEL in entries:
        fail("EDID_BOOT")
    old_edid = edid.validate(edid.live_read(device))
    new_edid = edid.validate(data)
    if any(old_edid[name] != new_edid[name] for name in ("manufacturer", "product")):
        fail("EDID_DISPLAY")
    entry = s.boot_entry(config, identity)
    if entry["INITRD"] not in {"/initramfs-opiarch-splash.img", "/initramfs-opiarch-pciefix.img"}:
        fail("EDID_BOOT")
    safe_asset(s.BOOT, config, identity)
    updated, record = stage_entry(config, entry, device, new_edid["sha256"])
    return conf, updated, review | {"next_default": LABEL, "connector": device,
                                    "monitor_sha256": old_edid["sha256"], "edid": new_edid,
                                    "initramfs": entry["INITRD"]}, record


def cleanup(boot, config):
    """Retire only the archive named in the managed state after all references go away."""
    state = boot / "opiarch-edid/state.json"
    if not os.path.lexists(state):
        return True
    state, record = saved_record(boot)
    checksum = MANAGED_INITRD.fullmatch(record["initrd"])[1]
    cmdline = text(CMDLINE)
    if not cmdline or checksum in cmdline.casefold():
        return False

    directory = boot / "extlinux"
    if directory.is_symlink() or not directory.is_dir():
        return False
    # Alternative scripts/configurations are outside OpiArch's Extlinux policy.
    if any(os.path.lexists(boot / name) for name in ("boot.scr", "boot.cmd", "uEnv.txt", "extlinux.conf")):
        return False
    entries = list(directory.iterdir())
    recovery_dir = boot / "opiarch-recovery"
    if recovery_dir.is_symlink():
        return False
    if recovery_dir.is_dir():
        for point in recovery_dir.iterdir():
            if point.is_symlink() or not point.is_dir():
                return False
            entries.extend(point.glob("extlinux*"))
            entries.extend(point.glob("boot/extlinux/*"))
    legacy = None
    for path in entries:
        if path.resolve() != path or not path.is_file() or path.stat().st_size > 32768:
            return False
        value = path.read_text(errors="replace")
        if checksum not in value.casefold():
            continue
        if path == directory / "extlinux.before-edid" and original_config(boot, value) == config:
            legacy = path
            continue
        return False

    target = boot / record["initrd"].lstrip("/")
    if os.path.lexists(target):
        target = s.asset(boot, record["initrd"])
        fingerprint = record.get("initrd_sha256")
        if fingerprint:
            if s.file_digest(target) != fingerprint:
                return False
        else:
            # OPI-020 recorded the path but not its digest. Verify its
            # distinctive managed payload before retiring that archive.
            listing = command("/usr/bin/lsinitcpio", "-l", str(target), timeout=30, optional=True)
            if not listing or "usr/lib/firmware/edid/opiarch-" + checksum + ".bin" not in listing.split():
                return False
    if legacy:
        s.atomic(legacy, config, None)
    if os.path.lexists(target):
        target.unlink()
    if record.get("created_payload") is True:
        payload = FIRMWARE_DIR / ("opiarch-" + checksum + ".bin")
        if payload.is_file() and not payload.is_symlink() and not payload.parent.is_symlink() and s.file_digest(payload) == checksum:
            payload.unlink()
    state.unlink()
    s.flush_directory(state.parent)
    return True



def build(boot, review, record, data):
    identity = s.layout()
    _, release, _ = s.boot_bundle(boot, s.ROOT, identity)
    source = SPLASH_CONFIG if review["initramfs"].endswith("-splash.img") else STANDARD_CONFIG
    payload = FIRMWARE_DIR / ("opiarch-" + review["edid"]["sha256"] + ".bin")
    if payload.parent.is_symlink():
        fail("EDID_BUILD")
    original_size = s.asset(boot, review["initramfs"]).stat().st_size
    if shutil.disk_usage(boot).free < original_size + 64 * 1024**2:
        fail("EDID_BUILD")
    payload.parent.mkdir(exist_ok=True)
    s.trusted(payload.parent, directory=True)
    directory = boot / "opiarch-edid"
    directory.mkdir(exist_ok=True)
    if directory.is_symlink():
        fail("EDID_BOOT")
    target = directory / Path(record["initrd"]).name
    if os.path.lexists(target) and (target.is_symlink() or not target.is_file()):
        fail("EDID_BOOT")
    with ExitStack() as cleanup:
        record["created_payload"] = not os.path.lexists(payload)
        if record["created_payload"]:
            edid.write_new(payload, data)
            cleanup.callback(payload.unlink)
        elif s.file_digest(payload) != review["edid"]["sha256"]:
            fail("EDID_BUILD")
        with tempfile.TemporaryDirectory(prefix="opiarch-edid-") as work:
            fd, staged = tempfile.mkstemp(dir=directory, prefix=".candidate-")
            os.close(fd)
            candidate = Path(staged)
            cleanup.callback(candidate.unlink, missing_ok=True)
            cfg = Path(work) / "mkinitcpio.conf"
            cfg.write_text(s.trusted(source).read_text() + "\nFILES+=('" + str(payload) + "')\n")
            command("/usr/bin/mkinitcpio", "-c", str(cfg), "-k", release, "-g", str(candidate), timeout=300)
            listing = command("/usr/bin/lsinitcpio", "-l", str(candidate), timeout=30)
            release_paths = set(re.findall(r"(?:^|\s)(?:usr/)?lib/modules/([^/\s]+)", listing, re.M))
            if str(payload).lstrip("/") not in listing.split() or release_paths != {release}:
                fail("EDID_BUILD")
            with candidate.open("rb") as stream:
                os.fsync(stream.fileno())
            # The original entry and initramfs remain untouched. Publish the new image first.
            record["initrd_sha256"] = s.file_digest(candidate)
            os.replace(candidate, target)
            s.flush_directory(directory)
        cleanup.pop_all()


def run(action, device=None, data=None, token=None):
    if token is None:
        _, _, reviewed, _ = current(action, device, data)
        return reviewed | {"plan_token": digest(reviewed)}
    require_token(token)
    with s.lock(), external_backup.guard("boot"), s.pacman_idle():
        conf, updated, reviewed, record = current(action, device, data)
        if digest(reviewed) != token:
            raise Error("STALE_PLAN")
        original = conf.read_text()
        if record:
            if not cleanup(s.BOOT, original):
                fail("EDID_CLEANUP")
            build(s.BOOT, reviewed, record, data)
            s.save(s.BOOT / "opiarch-edid/state.json", record, None)
        if s.file_digest(conf) != reviewed["boot_config_sha256"]:
            raise Error("STALE_PLAN")
        safe_asset(s.BOOT, updated, s.layout())
        if original != updated:
            backup = conf.with_name("extlinux.before-edid")
            if backup.is_symlink():
                fail("EDID_BOOT")
            if record:
                s.atomic(backup, original, None)
            s.atomic(conf, updated, None)
            if conf.read_text() != updated:
                fail("EDID_BOOT")
        removed = None
        if action == "clear":
            try:
                removed = cleanup(s.BOOT, updated)
            except (Error, OSError, ValueError):
                removed = False
    return {"default": reviewed["next_default"], "requires_reboot": original != updated,
            "cleanup_pending": removed is False}


def request(operation, action, device=None, path=None, token=None, polkit=False):
    if action not in {"set", "clear"} or (operation == "apply-boot-edid") != bool(token):
        raise Error("INVALID_ARGUMENT")
    if action == "set" and not (device and path and edid.CONNECTOR.fullmatch(device)):
        raise Error("INVALID_ARGUMENT")
    if action == "clear" and (device or path):
        raise Error("INVALID_ARGUMENT")
    if token:
        require_token(token)
    data = edid.read_profile(path) if path else None
    if data is not None:
        edid.validate(data)
    if polkit:
        from .packages import authorize
        encoded = base64.b64encode(data).decode("ascii") if data else "-"
        return authorize(["/usr/bin/pkexec", "/usr/lib/opiarch/manage-boot-edid", action,
                          device or "-", encoded, token or "-"])
    return run(action, device, data, token)
