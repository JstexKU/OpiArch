# SPDX-License-Identifier: GPL-3.0-only
"""Capture a configured Btrfs system and transfer it directly to a guarded block device."""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import errno
import fcntl
import hashlib
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import struct
import subprocess
import time
import uuid

HERE = Path(__file__).resolve().parent
MIB = 1024**2
BOOT_MIB = 1024
FIRST = 32768
BLKGETDISKSEQ = 0x80081280
BLKGETSIZE64 = 0x80081272
SYS_BLOCK = Path("/sys/class/block")
CHECKSUM_TIMEOUT = 24 * 3600
DATA_SYNC_TIMEOUT = 3600


def module(name, filename, directory=HERE):
    spec = spec_from_loader(name, SourceFileLoader(name, str(directory / filename)))
    obj = module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def run(*args, fds=(), timeout=120):
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          pass_fds=fds, start_new_session=True,
                          env={"PATH": "/usr/bin:/usr/sbin:/bin:/sbin", "LC_ALL": "C"}) as proc:
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except BaseException:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
            raise
        if proc.returncode:
            raise subprocess.CalledProcessError(proc.returncode, args, stdout, stderr)
        return stdout.strip()


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def boot_files(boot):
    files = {}
    total = 0
    for root, dirs, names in os.walk(boot):
        prefix = Path(root)
        dirs[:] = [name for name in dirs if prefix != boot or name not in {"opiarch-recovery", "opiarch-nvme"}]
        for name in dirs + names:
            if prefix == boot and name in {"opiarch-bootstrap.hash", "opiarch-bootstrap.pub",
                                           "opiarch-bootstrap.allow-shared"}:
                raise ValueError("unconsumed SSH bootstrap credential on configured source")
            path = prefix / name
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_size > 256 * MIB:
                raise ValueError("unexpected source boot file")
            total += info.st_size
            if total > 384 * MIB:
                raise ValueError("source boot files exceed capture limit")
            files[path.relative_to(boot)] = sha(path)
    return files, total


def inode_state(tree):
    # Snapshot operations advance Btrfs generation even with no user writes.
    # ctime covers writes reverted between snapshots, including metadata changes
    # that a normal rsync comparison alone cannot observe.
    def entry(path):
        info = path.lstat()
        return path.relative_to(tree), info.st_ino, info.st_ctime_ns, info.st_mtime_ns

    def unreadable(error):
        raise error

    yield entry(tree)
    for directory, names, files in os.walk(tree, followlinks=False, onerror=unreadable):
        root = Path(directory)
        for name in sorted(names + files):
            yield entry(root / name)
        names.sort()


@dataclass(frozen=True)
class Source:
    root: Path
    home: Path
    log: Path
    cache: Path
    boot: Path
    root_uuid: str
    boot_uuid: str


@contextmanager
def captured(source, work, progress=lambda stage: None):
    tree = work / "tree"
    boot = work / "boot"
    tree.mkdir()
    boot.mkdir()
    if not (source.root / "var/lib/opiarch/setup-complete").is_file():
        raise ValueError("configured source required")
    volumes = {"@": source.root, "@home": source.home, "@log": source.log, "@cache": source.cache}
    for path in volumes.values():
        if run("btrfs", "subvolume", "list", "-o", str(path)):
            raise ValueError("nested source subvolumes require manual migration")
    baseline, boot_bytes = boot_files(source.boot)
    if shutil.disk_usage(work).free < boot_bytes + 128 * MIB:
        raise ValueError("insufficient free space to capture boot files")
    with ExitStack() as cleanup:
        def snapshot(path, name):
            target = tree / name
            def remove():
                if target.is_dir():
                    run("btrfs", "subvolume", "delete", str(target))
            cleanup.callback(remove)
            run("btrfs", "subvolume", "snapshot", "-r", str(path), str(target))

        run("btrfs", "filesystem", "sync", str(source.home), timeout=DATA_SYNC_TIMEOUT)
        snapshot(source.home, "@home")
        snapshot(source.root, "@")
        snapshot(source.home, "home-check")
        run("btrfs", "filesystem", "sync", str(source.home), timeout=DATA_SYNC_TIMEOUT)
        progress("source_verification")
        from itertools import zip_longest
        if (any(before != after for before, after in zip_longest(
                inode_state(tree / "@home"), inode_state(tree / "home-check"))) or run(
                "rsync", "-aHAXnc", "--info=nonreg0", "--no-specials", "--no-devices", "--numeric-ids", "--delete", "--itemize-changes",
                str(tree / "@home") + "/", str(tree / "home-check") + "/", timeout=CHECKSUM_TIMEOUT)):
            raise ValueError("home changed during capture; stop writers and retry")
        snapshot(source.log, "@log")
        snapshot(source.cache, "@cache")
        (tree / "@snapshots").mkdir()
        for relative in baseline:
            target = boot / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source.boot / relative, target, follow_symlinks=False)
        if boot_files(boot)[0] != baseline or boot_files(source.boot)[0] != baseline:
            raise ValueError("boot changed during capture")
        extlinux = boot / "extlinux/extlinux.conf"
        if extlinux.stat().st_size > 32768:
            raise ValueError("source Extlinux configuration exceeds validation bound")
        yield tree, boot, baseline


def capacity(tree, boot, requested):
    # Apparent bytes bound ordinary data even when the source uses compression or reflinks.
    # Hard links are counted by du only once. Reserve fixed workspace overhead and free space.
    size = sum(int(run("du", "-sx", "--apparent-size", "--block-size=1", str(tree / volume), timeout=DATA_SYNC_TIMEOUT).split()[0])
               for volume in ("@", "@home", "@log", "@cache"))
    if size + max(512 * MIB, size // 5) > requested - (BOOT_MIB + 32) * MIB:
        raise ValueError("destination has insufficient capacity before partitioning")
    if boot_files(boot)[1] + 64 * MIB > BOOT_MIB * MIB:
        raise ValueError("destination boot partition is too small")


def number(fd, operation):
    return struct.unpack("=Q", fcntl.ioctl(fd, operation, bytes(8)))[0]


def devnum(fd):
    entry = os.fstat(fd)
    if not stat.S_ISBLK(entry.st_mode):
        raise ValueError("destination is not a block device")
    return f"{os.major(entry.st_rdev)}:{os.minor(entry.st_rdev)}"


def mounted_numbers(evidence, proc, numbers):
    # Use the same task identity, rooted mount and nullfs proofs as SPI
    # qualification. The exception policy here is specific to storage.
    tasks = evidence.task_paths(proc)
    representatives = {}
    rooted, empty = set(), set()
    for path in tasks:
        task = evidence.task_view(path)
        key = (task.namespace, task.root)
        if key in representatives:
            if key in empty and not task.kernel:
                raise evidence.Unproven("userspace has no readable rooted view")
            continue
        rows = mount_view(evidence, path, task)
        if rows:
            if any(row.dev in numbers for row in rows):
                return True
            rooted.add(task.namespace)
        else:
            empty.add(key)
        representatives[key] = (path, task, rows)
    if not rooted or any(namespace not in rooted for namespace, _ in empty):
        raise evidence.Unproven("mount namespace has no independently readable rooted view")
    if evidence.task_paths(proc) != tasks:
        raise evidence.Unproven("process list changed during mount inspection")
    for path, task, rows in representatives.values():
        current = mount_view(evidence, path, task)
        if any(row.dev in numbers for row in current):
            return True
        if current != rows:
            raise evidence.Unproven("mount view changed during inspection")
    return False


def mount_view(evidence, path, task):
    try:
        data = evidence.bounded(path / "mountinfo", evidence.MOUNT_LIMIT)
    except OSError as error:
        if error.errno not in {errno.EINVAL, errno.ENOENT} or not task.kernel:
            raise
        data = b""
    if data:
        rows = evidence.parse_mounts(data, task.root)
    elif evidence.empty_kernel_view(path, task):
        rows = []
    else:
        raise evidence.Unproven("cannot prove the safety of an empty mount view")
    if evidence.task_view(path) != task:
        raise evidence.Unproven("task identity or mount namespace changed")
    return rows


def unsafe_numbers(numbers, proc=Path("/proc")):
    filename = "opiarch-spi-evidence.py"
    directory = HERE if (HERE / filename).is_file() else HERE.parent / "bootloader"
    evidence = module("opiarch_proc_evidence", filename, directory)
    for attempt in range(3):
        try:
            if mounted_numbers(evidence, proc, numbers):
                return True
            break
        except (evidence.Unproven, FileNotFoundError, ProcessLookupError, ValueError) as error:
            if attempt == 2:
                raise ValueError("cannot verify every active mount namespace") from error
    for row in (proc / "swaps").read_text().splitlines()[1:]:
        name = re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), row.split()[0])
        entry = Path(name).stat()
        device = entry.st_rdev if stat.S_ISBLK(entry.st_mode) else entry.st_dev
        if evidence.device_id(device) in numbers:
            return True
    return False


@dataclass(frozen=True)
class Disk:
    alias: Path
    path: Path
    major_minor: str
    sequence: int
    size: int
    medium: str = "nvme"

    def verify(self, fd):
        if self.medium not in {"nvme", "emmc"}:
            raise ValueError("unsupported migration medium")
        if (self.alias.resolve(strict=True) != self.path or devnum(fd) != self.major_minor or
                number(fd, BLKGETDISKSEQ) != self.sequence or number(fd, BLKGETSIZE64) != self.size):
            raise ValueError("destination device identity changed")
        if (SYS_BLOCK / self.path.name / "diskseq").read_text().strip() != str(self.sequence):
            raise ValueError("kernel destination identity changed")


def block_options(disk):
    listing = json.loads(run("lsblk", "--tree", "-J", "-b", "-o", "PATH,TYPE,PARTUUID,MAJ:MIN",
                             str(disk.path)))["blockdevices"]
    if len(listing) != 1 or listing[0]["path"] != str(disk.path):
        raise ValueError("ambiguous device topology")
    return listing[0]


def refuse_busy(disk, row):
    members = {entry.name for entry in Path("/sys/fs/btrfs").glob("*/devices/*")}
    nodes = [row, *row.get("children", [])]
    if (row["type"] not in {"disk", "loop"} or unsafe_numbers({node["maj:min"] for node in nodes}) or
            any((node is not row and node["type"] != "part") or node.get("children") and node is not row
                or Path(node["path"]).name in members
                or any((SYS_BLOCK / Path(node["path"]).name / "holders").iterdir()) for node in nodes)):
        raise ValueError("target or a child device is in use")


@contextmanager
def fd_for(path, flags):
    fd = os.open(path, flags | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        yield fd, f"/proc/{os.getpid()}/fd/{fd}"
    finally:
        os.close(fd)


def partitions(disk, expected):
    for _ in range(25):
        row = block_options(disk)
        found = {item["partuuid"]: item for item in row.get("children", [])}
        if len(row.get("children", [])) == 2 and found.keys() == set(expected):
            refuse_busy(disk, row)
            return [found[key] for key in expected]
        time.sleep(0.2)
    raise ValueError("verified GPT partitions did not appear")


def partition_fd(disk, whole, row, expected, fd):
    disk.verify(whole)
    path = Path(row["path"])
    sysfs = SYS_BLOCK / path.name
    if (devnum(fd) != row["maj:min"] or (sysfs / "dev").read_text().strip() != row["maj:min"] or
            sysfs.resolve().parent.name != disk.path.name or
            run("blkid", "-p", "-s", "PART_ENTRY_UUID", "-o", "value", f"/proc/{os.getpid()}/fd/{fd}", fds=(fd,)) != expected):
        raise ValueError("partition identity changed")


def clear_transaction_marker(tree, destination):
    relative = "@/var/lib/pacman/db.lck"
    captured_lock = tree / relative
    if captured_lock.exists():
        target = destination / relative
        if (captured_lock.is_symlink() or target.is_symlink() or
                not re.fullmatch(r"opiarch-snapshot-lock [0-9]+\n", captured_lock.read_text()) or
                captured_lock.read_bytes() != target.read_bytes()):
            raise ValueError("unexpected package transaction marker")
        target.unlink()


def verify_boot(target, top, boot, config=None):
    if config is None:
        config = (boot / "extlinux/extlinux.conf").read_text()
    for stanza in re.split(r"(?m)(?=^LABEL )", config)[1:]:
        label = stanza.splitlines()[0].removeprefix("LABEL ")
        if re.fullmatch(r"recovery-[0-9a-f]{24}|nvme-[0-9a-f]{32}", label):
            continue
        def asset(field):
            names = re.findall(rf"(?m)^  {field} /([a-zA-Z0-9./_-]+)$", stanza)
            if len(names) != 1:
                raise ValueError("unexpected destination boot layout")
            path = boot / names[0]
            if not path.resolve().is_relative_to(boot) or not path.is_file() or path.is_symlink():
                raise ValueError("unsafe destination boot file")
            return path
        asset("FDT")
        target.boot_release(asset("INITRD"), top / "@", asset("LINUX"))


def copy_command(*args):
    return run(*args, timeout=6 * 3600)


def execute(source, disk, work, progress, recheck, *, rebuild=True):
    """The privileged production caller and the owned-loop runner use this executor."""
    target = module("opiarch_target", "migration-target.py")
    copy = module("opiarch_copy", "copy-system.py")
    with fd_for(disk.path, os.O_RDONLY) as (whole, whole_ref), captured(source, work, progress) as (tree, boot, baseline):
        progress("target_verification")
        disk.verify(whole)
        refuse_busy(disk, block_options(disk))
        if run("blockdev", "--getss", whole_ref, fds=(whole,)) != "512":
            raise ValueError("destination needs 512-byte logical sectors")
        capacity(tree, boot, disk.size)
        old_fstab, _, _ = target.menu_for((boot / "extlinux/extlinux.conf").read_text(),
                                          source.root_uuid, source.boot_uuid, str(uuid.uuid4()), "1234-ABCD")
        target.validate_fstab((tree / "@/etc/fstab").read_text(), old_fstab)
        verify_boot(target, tree, boot, (boot / "extlinux/extlinux.conf").read_text())
        loader = None
        if disk.medium == "emmc":
            directory = tree / "@/usr/share/opiarch/uboot"
            binary = directory / "u-boot-rockchip.bin"
            if binary.is_symlink() or not binary.is_file() or not 1 <= binary.stat().st_size <= FIRST * 512 - 32768:
                raise ValueError("invalid SD/eMMC loader")
            run("opiarch-boot", "check", str(directory), "--medium", "sd-emmc")
            loader = binary.read_bytes()
        ids = [str(uuid.uuid4()), str(uuid.uuid4())]
        # O_EXCL rejects a claim held by another kernel subsystem, including mounted children.
        with fd_for(disk.path, os.O_RDWR | os.O_EXCL) as (writer, target_ref):
            disk.verify(whole)
            disk.verify(writer)
            refuse_busy(disk, block_options(disk))
            recheck()
            disk.verify(writer)
            progress("partitioning")
            start = FIRST + BOOT_MIB * 2048
            run("sgdisk", "--clear", f"--disk-guid={uuid.uuid4()}", f"--new=1:{FIRST}:{start - 1}", "--typecode=1:0700",
                "--change-name=1:OPIARCH_BOOT", f"--partition-guid=1:{ids[0]}",
                f"--new=2:{start}:0", "--typecode=2:8300", "--change-name=2:OPIARCH_ROOT",
                f"--partition-guid=2:{ids[1]}", target_ref, fds=(writer,))
            if loader is not None:
                disk.verify(writer)
                if os.pwrite(writer, loader, 32768) != len(loader):
                    raise ValueError("short eMMC user-area loader write")
            os.fsync(writer)
            if loader is not None and os.pread(writer, len(loader), 32768) != loader:
                raise ValueError("eMMC user-area loader readback mismatch")
            run("sgdisk", "--verify", target_ref, fds=(writer,))
        disk.verify(whole)
        run("blockdev", "--rereadpt", whole_ref, fds=(whole,))
        read = partitions(disk, ids)
        progress("filesystems")
        for (row, ident, formatter) in zip(read, ids, (
                ("mkfs.vfat", "-F32", "-n", "OPIARCHBOOT"), ("mkfs.btrfs", "-f", "-L", "OPIARCHROOT"))):
            # Formatters take their own exclusive claim on the partition.
            # Keep the identity pinned without blocking that claim.
            with fd_for(Path(row["path"]), os.O_RDWR) as (fd, ref):
                partition_fd(disk, whole, row, ident, fd)
                run(*formatter, ref, fds=(fd,), timeout=300)
        top, fat = work / "target-root", work / "target-boot"
        top.mkdir()
        fat.mkdir()
        with ExitStack() as mounts:
            for row, ident, path, fs, options in (
                    (read[1], ids[1], top, "btrfs", "subvolid=5,compress=zstd:3"),
                    (read[0], ids[0], fat, "vfat", "umask=0077")):
                fd, ref = mounts.enter_context(fd_for(Path(row["path"]), os.O_RDONLY))
                partition_fd(disk, whole, row, ident, fd)
                filesystem_uuid = run("blkid", "-p", "-s", "UUID", "-o", "value", ref, fds=(fd,))
                run("mount", "--no-canonicalize", "-t", fs, "-o", options, ref, str(path), fds=(fd,))
                mounts.callback(run, "umount", str(path))
                if not filesystem_uuid or run("findmnt", "-n", "-o", "UUID", "--mountpoint", str(path)) != filesystem_uuid:
                    raise ValueError("mounted an unexpected destination")
            for volume in copy.VOLUMES:
                run("btrfs", "subvolume", "create", str(top / volume))
            progress("copying")
            copy.copy_payload(tree, top, boot, fat, command=copy_command)
            clear_transaction_marker(tree, top)
            progress("boot_configuration")
            record = target.finalize(top, fat, disk.medium, source.root_uuid, source.boot_uuid)
            if rebuild:
                run("unshare", "--mount", "--pid", "--fork", "--kill-child=SIGKILL", "--net", "--propagation", "private",
                    "bash", str(HERE / "rebuild-migrated-initramfs.sh"), str(top / "@"), str(fat), timeout=600)
            verify_boot(target, top, fat)
            progress("verification")
            disk.verify(whole)
            run("btrfs", "filesystem", "sync", str(top))
            run("sync", "-f", str(fat))
            # Save the verified destination boot assets before unmounting.
            stage = work / "verified-boot"
            shutil.copytree(fat, stage)
        for (row, ident, checker) in zip(read, ids, (("fsck.vfat", "-n"), ("btrfs", "check", "--readonly"))):
            with fd_for(Path(row["path"]), os.O_RDONLY) as (fd, ref):
                partition_fd(disk, whole, row, ident, fd)
                run(*checker, ref, fds=(fd,), timeout=600)
        disk.verify(whole)
        return record | {"partuuids": ids, "boot_files": stage.name}, baseline
