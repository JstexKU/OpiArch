# SPDX-License-Identifier: GPL-3.0-only
"""Management entry point for reviewed live microSD to NVMe migration."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from . import installer, packages, physical_approval, snapshots as s
from .core import Error, digest, require_token

ENGINE = Path("/usr/lib/opiarch/installer")
STORAGE = Path("/usr/bin/opiarch-storage")
JOURNAL = "last-live-install.json"


def backend():
    from importlib.machinery import SourceFileLoader
    from importlib.util import module_from_spec, spec_from_loader
    spec = spec_from_loader("opiarch_live_engine", SourceFileLoader("opiarch_live_engine", str(ENGINE / "live-migration.py")))
    engine = module_from_spec(spec)
    spec.loader.exec_module(engine)
    return engine


def review(device=None, token=None):
    if device is not None and not re.fullmatch(r"/dev/disk/by-id/[A-Za-z0-9._:+-]{1,200}", device):
        raise Error("INVALID_ARGUMENT")
    args = [str(STORAGE), "plan"]
    if device:
        args += ["--target", device]
    signed_scope = physical_approval.live_storage_claim() if device else None
    preferred = physical_approval.preferred_storage_token(signed_scope, device) if token is None else None
    if token is not None:
        require_token(token)
        if not device:
            raise Error("INVALID_ARGUMENT")
        args += ["--recheck-token", token]
    try:
        if preferred:
            try:
                raw = packages.capture(*args, "--recheck-token", preferred, timeout=30)
            except Error:
                raw = packages.capture(*args, timeout=30)
        else:
            raw = packages.capture(*args, timeout=30)
        data = json.loads(raw)
    except Error:
        if token:
            raise Error("STALE_PLAN") from None
        raise installer.reason("INSTALL_LIVE_SOURCE") from None
    data["targets"] = [entry for entry in data["targets"] if entry["medium"] in {"nvme", "emmc"}]
    if device and len(data["targets"]) != 1:
        raise Error("INVALID_ARGUMENT")
    scope = None
    if device:
        scope = {"purpose": "opiarch-live-storage", "device": device,
                 "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                 "source": data["source"], "target": data["targets"][0], "plan_token": data["plan_token"]}
    approved = scope is not None and signed_scope is not None and digest(scope) == digest(signed_scope)
    return data | {"write_gate_open": approved,
                   "owner_request": ({"scope": scope, "issued_boottime": int(time.clock_gettime(time.CLOCK_BOOTTIME))}
                                     if scope else None),
                   "boot_modes": (("emmc-user-area", "original-microsd")
                                  if device and data["targets"][0]["medium"] == "emmc" else
                                  ("sd-uboot-nvme-root", "compatible-spi-uboot-nvme", "original-microsd")),
                   "boot_modes_verified_on_board": False,
                   "source_capture": "read-only Btrfs snapshots with a write-checked home bracket"}


def boot_entry(engine, source_boot, stage, report, baseline):
    boot_uuid, root_uuid = report["boot_uuid"], report["root_uuid"]
    suffix = root_uuid.replace("-", "")
    label = "nvme-" + suffix
    source_path = s.asset(source_boot, "extlinux/extlinux.conf")
    source_config = source_path.read_text()
    default, entries = s.extlinux(source_config)
    if label in entries or default.startswith("recovery-"):
        raise ValueError("unexpected source boot default")
    if engine.boot_files(source_boot)[0] != baseline:
        raise ValueError("microSD boot files changed since preparation")
    target_config = s.asset(stage, "extlinux/extlinux.conf").read_text()
    entry = s.boot_entry(target_config, {"root_uuid": root_uuid, "boot_uuid": boot_uuid, "root_volume": "@"})
    copy_to = source_boot / "opiarch-nvme" / suffix
    if copy_to.parent.is_symlink() or os.path.lexists(copy_to):
        raise ValueError("unsafe microSD boot staging path")
    data = {field: s.asset(stage, entry[field]) for field in ("LINUX", "INITRD", "FDT")}
    if shutil.disk_usage(source_boot).free < sum(path.stat().st_size for path in data.values()) + 8 * 1024**2:
        raise ValueError("microSD boot partition lacks space for alternate entry")
    copy_to.mkdir(parents=True)
    for field, asset in data.items():
        from .recovery import copy_verified
        copy_verified(asset, copy_to / field.lower(), s.file_digest(asset))
    if source_path.read_text() != source_config:
        raise Error("STALE_PLAN")
    rows = ["", "LABEL " + label, "  MENU LABEL OpiArch on NVMe"]
    rows += [f"  {field} /opiarch-nvme/{suffix}/{field.lower()}" for field in data]
    rows.append("  APPEND " + entry["APPEND"])
    config = source_config.rstrip() + "\n" + "\n".join(rows) + "\n"
    if s.extlinux(config)[0] != default:
        raise ValueError("default boot entry changed")
    s.atomic(source_path, config, None)
    if source_path.read_text() != config:
        raise ValueError("could not verify microSD boot entry")
    return {"sd_menu_entry": label, "original_sd_entry": default, "primary_boot_partition": "NVMe",
            "sd_boot_assets_static": True, "spi_boot_requirement": "compatible preinstalled SPI U-Boot",
            "physical_boot_verified": False}


@contextmanager
def catch_termination():
    def cancel(*_):
        raise KeyboardInterrupt
    previous = signal.signal(signal.SIGTERM, cancel)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


def execute(device, token):
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    require_token(token)
    plan = review(device, token)
    if not plan["write_gate_open"]:
        raise installer.reason("INSTALL_LIVE_GATE")
    required = ("btrfs", "rsync", "sgdisk", "blockdev", "lsblk", "blkid", "findmnt", "mount", "umount",
                "mkfs.vfat", "fsck.vfat", "mkfs.btrfs", "lsinitcpio", "unshare")
    if any(shutil.which(executable) is None for executable in required):
        installer.fail("INSTALL_TOOLS")
    engine = backend()
    with s.lock(), catch_termination():
        plan = review(device, token)
        if not plan["write_gate_open"]:
            raise installer.reason("INSTALL_LIVE_GATE")
        if len(plan["targets"]) != 1:
            raise Error("INVALID_ARGUMENT")
        identity = s.layout()
        if identity["root_volume"] != "@" or (s.status().get("pending") or {}):
            raise installer.reason("INSTALL_LIVE_SOURCE")
        workspace = s.trusted(s.MOUNT, directory=True)
        journal = s.STATE / JOURNAL
        final = {"state": "starting", "plan": plan, "started_at": s.now()}
        final["plan"].pop("plan_token", None)
        final["plan"].pop("owner_request", None)

        def progress(stage):
            final["state"] = stage
            s.save(journal, final)
            print("OPIARCH_PROGRESS " + stage, file=sys.stderr, flush=True)

        def recheck():
            checked = review(device, token)
            if (not checked["write_gate_open"] or checked["targets"] != plan["targets"]
                    or s.layout() != identity):
                raise Error("STALE_PLAN")
            physical_approval.consume(token)

        item, = plan["targets"]
        disk = engine.Disk(Path(device), Path(item["device"]), item["major_minor"], item["disk_sequence"], item["bytes"], item["medium"])
        source = engine.Source(s.ROOT, Path("/home"), Path("/var/log"), Path("/var/cache"), s.BOOT,
                               identity["root_uuid"], identity["boot_uuid"])
        # Private mounts disappear on process exit even if the worker is killed.
        try:
            progress("source_capture")
            os.unshare(os.CLONE_NEWNS)
            engine.run("mount", "--make-rprivate", "/")
            s.check_health()
            with s.pacman_idle():
                work = Path(tempfile.mkdtemp(prefix=".opiarch-live-", dir=workspace))
                try:
                    record, baseline = engine.execute(source, disk, work, progress, recheck)
                    progress("boot_configuration")
                    staged_boot = work / record.pop("boot_files")
                    if disk.medium == "nvme":
                        boot = boot_entry(engine, s.BOOT, staged_boot, record, baseline)
                    else:
                        boot = {"primary_boot_partition": "eMMC user area", "physical_boot_verified": False}

                    final.update(destination=record, boot=boot, state="completed")
                finally:
                    # Do not recurse into a mount left behind by a failed cleanup.
                    mounts = Path("/proc/self/mountinfo").read_text()
                    if not any(row.split()[4].startswith(str(work) + "/") for row in mounts.splitlines()):
                        shutil.rmtree(work)
        except (KeyboardInterrupt, Error, OSError, ValueError, subprocess.SubprocessError) as error:
            final.update(failed_phase=final["state"], state="interrupted" if isinstance(error, KeyboardInterrupt) else "failed")
            diagnostic = str(error)
            if isinstance(error, subprocess.CalledProcessError) and error.stderr:
                diagnostic += "\n" + error.stderr
            final["diagnostic"] = diagnostic[:1000]
            s.save(journal, final)
            if isinstance(error, Error):
                raise
            raise installer.reason("INSTALL_LIVE_FAILED", "OPERATION_FAILED") from None
        finally:
            final["finished_at"] = s.now()
            s.save(journal, final)
        return final


def request(operation, device=None, token=None, polkit=False):
    if operation == "live-plan" and token is None and not polkit:
        return review(device)
    if operation == "live-apply" and device and token:
        require_token(token)
        if polkit:
            return packages.authorize(["/usr/bin/pkexec", installer.HELPER, operation, device, token])
        return execute(device, token)
    if operation == "live-report" and device is None and token is None:
        if polkit:
            return packages.authorize(["/usr/bin/pkexec", installer.HELPER, operation])
        if os.geteuid() != 0:
            raise Error("NOT_AUTHORIZED")
        return s.json_read(s.STATE / JOURNAL)
    raise Error("INVALID_ARGUMENT")
