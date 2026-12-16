#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Read-only SPI qualification probes. Public output contains observations only."""
import argparse
import errno
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import time
from dataclasses import dataclass

PF_KTHREAD = 0x00200000
NOR_SIZE = 16 * 1024 * 1024
MOUNT_LIMIT = 4 * 1024 * 1024
VIRTUAL_FS = frozenset(
    "proc sysfs tmpfs devtmpfs devpts cgroup cgroup2 pstore securityfs debugfs "
    "tracefs configfs hugetlbfs mqueue bpf efivarfs autofs fusectl ramfs "
    "rpc_pipefs binfmt_misc".split()
)
NAMESPACE_LINK = re.compile(r"mnt:\[([1-9][0-9]*)\]")
DEVICE_ID = re.compile(r"[0-9]+:[0-9]+")
TRANSIENT = {errno.ENOENT, errno.ESRCH, errno.ESTALE, errno.EBADF}


class Unproven(Exception):
    pass


def output(stage, status, reason):
    print(f"{stage} | {status} | {reason}")


def device_id(number):
    return f"{os.major(number)}:{os.minor(number)}"


def bounded(path, limit):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise Unproven("procfs record exceeded limit")
    return data


@dataclass(frozen=True)
class Task:
    start: int
    kernel: bool
    namespace: int
    root: tuple | None


def task_view(path):
    def identity():
        data = bounded(path / "stat", 8192)
        pid, sep, body = data.rpartition(b") ")
        fields = body.split()
        if not sep or not pid.startswith(path.name.encode() + b" (") or len(fields) < 20:
            raise Unproven("malformed task identity")
        return int(fields[19]), bool(int(fields[6]) & PF_KTHREAD)

    before = identity()
    ns = os.readlink(path / "ns/mnt")
    match = NAMESPACE_LINK.fullmatch(ns)
    if not match:
        raise Unproven("unexpected namespace identity")
    root = None
    try:
        fd = os.open(path / "root", os.O_PATH | os.O_DIRECTORY | os.O_CLOEXEC)
    except FileNotFoundError:
        # A detached fs is only considered below with corroborating evidence.
        if not before[1]:
            raise
    else:
        try:
            st = os.fstat(fd)
            info = bounded(Path(f"/proc/self/fdinfo/{fd}"), 8192)
            line = re.search(rb"^mnt_id:\s*([1-9][0-9]*)$", info, re.M)
            if not line:
                raise Unproven("root mount ID unavailable")
            root = (st.st_dev, st.st_ino, int(line[1]))
        finally:
            os.close(fd)
    if identity() != before or os.readlink(path / "ns/mnt") != ns:
        raise Unproven("task identity changed")
    return Task(*before, int(match[1]), root)


def task_paths(proc):
    return sorted(
        task for group in proc.iterdir() if group.name.isascii() and group.name.isdigit()
        for task in (group / "task").iterdir()
        if task.name.isascii() and task.name.isdigit()
    )


@dataclass(frozen=True)
class Mount:
    mount_id: int
    dev: str
    point: str
    fs: str
    record: str = ""


def parse_mounts(data, root):
    if not data or not data.endswith(b"\n") or b"\x00" in data:
        raise Unproven("empty or incomplete mountinfo")
    rows = []
    visited = set()
    for line in data.decode("utf-8", "surrogateescape").split("\n")[:-1]:
        fields = line.split()
        if len(fields) < 10:
            raise Unproven("malformed mountinfo")
        separator = fields.index("-", 6)
        row = Mount(int(fields[0]), fields[2], fields[4], fields[separator + 1], line)
        if (len(fields) != separator + 4 or row.mount_id <= 0 or int(fields[1]) < 0
                or not DEVICE_ID.fullmatch(row.dev) or not fields[3].startswith("/")
                or not row.point.startswith("/") or row.mount_id in visited):
            raise Unproven("invalid mount record")
        visited.add(row.mount_id)
        rows.append(row)
    if root is None or not any(r.mount_id == root[2] and r.point == "/" for r in rows):
        raise Unproven("root record does not match the process")
    return rows


def empty_kernel_view(path, task):
    if not task.kernel:
        return False
    if task.root is None:
        # Verify the expected no-fs state, rather than treating denied access
        # as absence. The namespace must independently have a readable root.
        for name in ("root", "cwd"):
            try:
                os.stat(path / name)
            except FileNotFoundError:
                continue
            return False
        return True
    if os.major(task.root[0]) != 0:
        return False
    # An empty rooted kernel view is eligible only for a proven memory-backed
    # root. The same namespace still needs a nonempty independent view below.
    result = subprocess.run(
        ["stat", "-fLc", "%t", "--", str(path / "root")],
        capture_output=True, timeout=3, text=True, check=True,
    )
    if result.stdout.strip().lower() in {"1021994", "858458f6"}:
        return True
    # Newer Linux gives kernel threads a private nullfs root and cwd.
    # Do not accept the magic alone or treat nullfs as a generic safe mount.
    if result.stdout.strip().lower() != "4e554c4c":
        return False
    if task_view(path) != task:
        return False
    root = pinned_root(path / "root")
    cwd = pinned_root(path / "cwd")
    return (root == cwd and root[0] == task.root and root[1] == "4e554c4c"
            and root[2] and task_view(path) == task)


def pinned_root(path):
    """Observe the identity and filesystem of the same pinned directory."""
    fd = os.open(path, os.O_PATH | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        fdinfo = bounded(Path(f"/proc/self/fdinfo/{fd}"), 8192)
        match = re.search(rb"^mnt_id:\s*([1-9][0-9]*)$", fdinfo, re.M)
        if not match:
            raise Unproven("root mount ID unavailable")
        result = subprocess.run(
            ["stat", "-fLc", "%t", "--", f"/proc/self/fd/{fd}"],
            pass_fds=(fd,), capture_output=True, timeout=3, text=True, check=True,
        )
        return ((info.st_dev, info.st_ino, int(match[1])),
                result.stdout.strip().lower(),
                bool(os.fstatvfs(fd).f_flag & os.ST_RDONLY))
    finally:
        os.close(fd)


def fd_consumer(path, devices, nvme):
    # scandir keeps its directory descriptor alive while we inspect our own
    # task. A disappearing unrelated descriptor requests a new observation.
    lost = False
    with os.scandir(path / "fd") as listing:
        for fd in listing:
            try:
                info = fd.stat(follow_symlinks=True)
            except OSError as exc:
                if exc.errno not in TRANSIENT:
                    raise
                lost = True
                continue
            fmt = stat.S_IFMT(info.st_mode)
            kind = {stat.S_IFBLK: "b", stat.S_IFCHR: "c"}.get(fmt)
            if ((kind and (kind, device_id(info.st_rdev)) in devices)
                    or device_id(info.st_dev) in nvme):
                return True, lost
    return False, lost


def proc_sweep(proc, devices, nvme, observed):
    tasks, views, groups, rooted, empty = {}, {}, {}, set(), set()
    fd_found = fd_unstable = False
    for path in task_paths(proc):
        task = task_view(path)
        key = (task.namespace, task.root)
        tasks[path] = task
        if key not in views:
            try:
                data = bounded(path / "mountinfo", MOUNT_LIMIT)
            except FileNotFoundError:
                if task.root is not None or not task.kernel:
                    raise
                data = b""
            if data:
                views[key] = parse_mounts(data, task.root)
                rooted.add(task.namespace)
                observed["mount"] |= any(row.dev in nvme for row in views[key])
            elif empty_kernel_view(path, task):
                views[key] = []
                empty.add(key)
            else:
                raise Unproven("unresolved empty mountinfo")
            groups[key] = path

        if key in empty and not task.kernel:
            raise Unproven("userspace without a verified mountinfo view")
        found, lost = fd_consumer(path, devices, nvme)
        fd_found |= found
        observed["fd"] |= found
        fd_unstable |= lost
        if task_view(path) != task:
            raise Unproven("task changed during descriptor enumeration")

    if not tasks or any(ns not in rooted for ns, _ in empty):
        raise Unproven("empty kernel view without independently covered namespace")
    if task_paths(proc) != list(tasks):
        raise Unproven("task or thread enumeration changed")
    # Compare each representative again inside this sweep.
    for key, path in groups.items():
        representative = tasks[path]
        try:
            data = bounded(path / "mountinfo", MOUNT_LIMIT)
        except FileNotFoundError:
            if key not in empty or representative.root is not None:
                raise
            data = b""
        rows = parse_mounts(data, representative.root) if data else []
        if rows != views[key] or task_view(path) != representative:
            raise Unproven("representative root or mounts changed")
    return tasks, views, fd_found, fd_unstable


def btrfs_backing(sys, known, nvme):
    found = False
    unknown = False
    for members in (sys / "fs/btrfs").glob("*/devices"):
        for member in members.iterdir():
            try:
                dev = (member / "dev").read_text().strip()
            except OSError:
                unknown = True
                continue
            if dev in nvme:
                return "STOP"
            unknown |= dev not in known
            found = True
    return "PASS" if found and not unknown else "NOT PROVEN"


def mount_results(views, sys, known, nvme):
    btrfs = seen_nvme = unknown = False
    fuse = set()
    for rows in views.values():
        for row in rows:
            seen_nvme |= row.dev in nvme
            btrfs |= row.fs == "btrfs"
            if row.fs.startswith(("fuse.", "fuseblk")) or row.fs == "fuse":
                if row.fs in {"fuse.gvfsd-fuse", "fuse.portal"}:
                    fuse.add(row.fs)
                else:
                    fuse.add("other FUSE")
                unknown = True
            elif row.fs != "btrfs" and row.dev not in known:
                unknown |= not (row.dev.startswith("0:") and row.fs in VIRTUAL_FS)
    bt = btrfs_backing(sys, known, nvme) if btrfs else "PASS"
    mount = "STOP" if seen_nvme or bt == "STOP" else "NOT PROVEN" if unknown or bt != "PASS" else "PASS"
    return mount, bt, sorted(fuse)


def audit_proc(known, nvme, devices, proc=Path("/proc"), sys=Path("/sys")):
    # Bounded retries handle ordinary procfs churn. A STOP observation is
    # sticky; races never erase evidence of a consumer or NVMe backing.
    last = None
    confirmed = None
    observed = {"fd": False, "mount": False}
    found_btrfs = False
    reason = "Task or mount inventory changed"
    # Allow desktop logout and transient workers to settle within the
    # shell timeout. Never combine partial sweeps or discard a STOP.
    deadline = time.monotonic() + 40
    for _ in range(16):
        if time.monotonic() >= deadline:
            break
        try:
            tasks, views, found, fd_unstable = proc_sweep(proc, devices, nvme, observed)
            mount, bt, fuse = mount_results(views, sys, known, nvme)
            observed["fd"] |= found
            observed["mount"] |= mount == "STOP"
            found_btrfs |= bt == "STOP"
            current = (tasks, views, mount, bt, fuse)
            reason = "Descriptor disappeared" if fd_unstable else "Task or mount inventory changed"
            if fd_unstable:
                last = None
            elif current == last:
                confirmed = current
                break
            else:
                last = current
        except (OSError, ValueError, UnicodeError, Unproven, subprocess.SubprocessError) as exc:
            # No proc paths, arguments or descriptor targets in public output.
            reason = str(exc) if isinstance(exc, Unproven) else type(exc).__name__
            if isinstance(exc, OSError):
                reason += " errno=" + str(exc.errno)
            last = None
        time.sleep(0.25)
    found_fd, found_mount = observed["fd"], observed["mount"]
    if confirmed is None:
        output("B.namespaces", "NOT PROVEN", reason)
        output("B.access", "NOT PROVEN", reason)
        output("B.mounts", "STOP" if found_mount else "NOT PROVEN", "NVMe mount observed." if found_mount else "Mount coverage incomplete.")
        output("B.btrfs", "STOP" if found_btrfs else "NOT PROVEN", "NVMe Btrfs member observed." if found_btrfs else "Btrfs coverage incomplete.")
        output("B.fd", "STOP" if found_fd else "NOT PROVEN", "Device consumer observed." if found_fd else "Descriptor inventory incomplete.")
        return
    tasks, views, mount, bt, fuse = confirmed
    output("B.namespaces", "PASS", f"{len({t.namespace for t in tasks.values()})} namespaces, {len(views)} rooted views.")
    output("B.access", "PASS", "Two matching observations of visible task and root views, including covered empty kernel views.")
    output("B.mounts", "STOP" if found_mount else mount,
           "NVMe backing observed." if found_mount else
           "Unresolved backing: " + ", ".join(fuse) + "." if fuse else
           "Visible mounts resolved." if mount == "PASS" else "Mount backing unresolved.")
    output("B.btrfs", "STOP" if found_btrfs else bt, "Btrfs physical membership inspected where present.")
    output("B.fd", "STOP" if found_fd else "PASS",
           "Device consumer observed." if found_fd else "No monitored device descriptor observed in two complete passes.")


def serial_from_otp(value):
    import zlib
    low = zlib.crc32(value[1::2], 0xffffffff) ^ 0xffffffff
    high = zlib.crc32(value[::2], low ^ 0xffffffff) ^ 0xffffffff
    return f"{high:08x}{low:08x}".encode()


def otp_observation(sys=Path("/sys")):
    dt = sys / "firmware/devicetree/base"
    node = dt / "efuse@fe38c000"
    platform = sys / "bus/platform/devices/fe38c000.efuse"
    if (b"xunlong,orangepi-3b-v2.1" not in bounded(dt / "compatible", 4096).split(b"\0")
            or bounded(node / "compatible", 128) != b"rockchip,rk3568-otp\0"
            or (node / "status").exists() and bounded(node / "status", 64) not in (b"okay\0", b"ok\0")
            or not (platform / "of_node").samefile(node)
            or (platform / "driver").resolve(strict=True).name != "rockchip-otp"):
        raise Unproven("exact OTP binding unavailable")
    if struct.unpack(">II", bounded(node / "nvmem-layout/id@a/reg", 8)) != (10, 16):
        raise Unproven("unexpected OTP cell")
    endpoint = platform.resolve(strict=True)
    providers = []
    for provider in (sys / "bus/nvmem/devices").iterdir():
        canonical = provider.resolve(strict=True)
        if canonical.parent == endpoint and canonical.name.startswith("rockchip-otp"):
            providers.append(canonical)
    if len(providers) != 1:
        raise Unproven("OTP provider unavailable or ambiguous")
    fd = os.open(providers[0] / "nvmem", os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        # Only the published ID cell. No full OTP reads and no exposed ID.
        first = os.pread(fd, 16, 10)
        second = os.pread(fd, 16, 10)
    finally:
        os.close(fd)
    if len(first) != 16 or first != second or first in (bytes(16), b"\xff" * 16):
        raise Unproven("OTP ID cell invalid or unstable")
    serial = bounded(dt / "serial-number", 17)
    return hmac.compare_digest(serial, serial_from_otp(first) + b"\0")


def audit_board():
    try:
        match = otp_observation()
    except (OSError, ValueError, struct.error, Unproven):
        output("D.otp", "NOT PROVEN", "Exact OTP driver, provider or declared 16-byte ID cell unavailable.")
    else:
        output("D.otp", "PASS" if match else "NOT PROVEN",
               "Two cell reads agree and reproduce the expected U-Boot DT derivation." if match else
               "Two cell reads agree but the DT serial does not match the reviewed derivation.")


def open_private(path, owner, private_parent=False):
    """Anchor components with openat; final file must be private and stable."""
    if not path.is_absolute() or ".." in path.parts or path == Path("/"):
        raise Unproven("invalid absolute backup path")
    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    directory = os.open("/", dir_flags)
    try:
        for component in path.parts[1:-1]:
            child = os.open(component, dir_flags, dir_fd=directory)
            os.close(directory)
            directory = child
        info = os.fstat(directory)
        if private_parent and (info.st_uid != owner or info.st_mode & 0o077):
            raise Unproven("custody directory is not private")
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK,
                     dir_fd=directory)
    finally:
        os.close(directory)
    with os.fdopen(fd, "rb") as stream:
        state = os.fstat(stream.fileno())
        if (not stat.S_ISREG(state.st_mode) or state.st_uid != owner
                or state.st_mode & 0o077 or state.st_nlink != 1 or state.st_size != NOR_SIZE):
            raise Unproven("backup is not a private full-size regular file")
        data = stream.read(NOR_SIZE + 1)
        if len(data) != NOR_SIZE:
            raise Unproven("incomplete backup")
        # No path-based reread supplies data. Detect relocation/replacement and in-place changes.
        def signature(item):
            return item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns, item.st_ctime_ns
        if signature(state) != signature(os.fstat(stream.fileno())) or signature(state) != signature(path.lstat()):
            raise Unproven("backup changed during read")
        return data, state.st_dev


def physical_disk(path, dev, sys=Path("/sys")):
    result = subprocess.run(
        ["findmnt", "-rn", "-T", str(path), "-o", "FSTYPE,MAJ:MIN"],
        check=True, capture_output=True, text=True, timeout=5,
    ).stdout.split()
    if result != ["ext4", device_id(dev)]:
        raise Unproven("filesystem is not a resolved single-device ext4 mount")
    block = (sys / "dev/block" / result[1]).resolve(strict=True)
    disk = block.parent if (block / "partition").is_file() else block
    devices = (sys / "devices").resolve(strict=True)
    if (devices not in disk.parents or devices / "virtual" in disk.parents
            or not (disk / "device").is_symlink()
            or any((disk / "slaves").iterdir())):
        raise Unproven("backing device is virtual, stacked or ambiguous")
    # A SATA/SCSI whole disk and a direct NVMe namespace have different
    # layouts. Multiple NVMe namespaces on one controller are not independent.
    hardware = (disk / "device").resolve(strict=True)
    direct_ata = disk.parent.name == "block" and any(re.fullmatch(r"ata[0-9]+", part) for part in hardware.parts)
    direct_nvme = (
        re.fullmatch(r"nvme[0-9]+n[0-9]+", disk.name)
        and re.fullmatch(r"nvme[0-9]+", hardware.name)
        and disk.parent == hardware and hardware.parent.name == "nvme"
        and re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", hardware.parent.parent.name)
    )
    if not (direct_ata or direct_nvme):
        raise Unproven("backing device is not direct ATA or PCI NVMe")
    return hardware


def audit_host(original, independent):
    try:
        old, old_dev = open_private(original, os.geteuid())
        copy, new_dev = open_private(independent, os.geteuid(), private_parent=True)
        old_disk = physical_disk(original, old_dev)
        new_disk = physical_disk(independent, new_dev)
    except (OSError, ValueError, Unproven, subprocess.SubprocessError):
        output("G.host", "NOT PROVEN", "Backup privacy, completeness or physical backing could not be established.")
        return 1
    if not hmac.compare_digest(old, copy):
        output("G.host", "STOP", "The two complete backups differ.")
        return 2
    if old_disk == new_disk:
        output("G.host", "NOT PROVEN", "Matching backups resolve to the same physical device.")
        return 1
    output("G.host", "PASS", "Complete private backups match byte for byte and resolve to distinct physical devices in this observation.")
    return 0


def audit_board_backup(directory):
    try:
        data, _ = open_private(directory / "spi-backup.bin", 0, private_parent=True)
        meta = directory / "backup.json"
        fd = os.open(meta, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077
                    or info.st_nlink != 1 or info.st_size > 65536):
                raise Unproven("unsafe backup metadata")
            raw = stream.read(65537)
            after = os.fstat(stream.fileno())
            if (len(raw) != info.st_size or info.st_ctime_ns != after.st_ctime_ns
                    or not os.path.samestat(info, meta.lstat())):
                raise Unproven("backup metadata changed")

        def unique(rows):
            value = dict(rows)
            if len(value) != len(rows):
                raise ValueError("duplicate key")
            return value

        manifest = json.loads(raw, object_pairs_hook=unique)
        target = manifest["target"]
        if (type(manifest["schema"]) is not int or manifest["schema"] != 1
                or manifest["file"] != "spi-backup.bin" or manifest["bytes"] != NOR_SIZE
                or target["device"] != "mtd0" or target["name"] != "spi4.0"
                or target["size"] != NOR_SIZE or target["erasesize"] != 4096
                or target["dev"] != "90:0" or target["offset"] is not None
                or not hmac.compare_digest(manifest["sha256"], hashlib.sha256(data).hexdigest())):
            raise Unproven("backup metadata mismatch")
    except (OSError, ValueError, TypeError, KeyError, Unproven):
        output("E.backup", "NOT PROVEN", "Existing backup metadata, privacy or full-image digest could not be verified.")
        return 1
    output("E.backup", "PASS", "Existing private full-size SD backup matches its MTD metadata.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    proc = commands.add_parser("proc")
    proc.add_argument("--known", action="append", default=[])
    proc.add_argument("--nvme", action="append", default=[])
    proc.add_argument("--device", action="append", default=[])
    commands.add_parser("otp")
    board_backup = commands.add_parser("board-backup")
    board_backup.add_argument("directory", type=Path)
    backup = commands.add_parser("host-backup")
    backup.add_argument("original", type=Path)
    backup.add_argument("independent", type=Path)
    args = parser.parse_args()
    if args.command == "otp":
        audit_board()
    elif args.command == "board-backup":
        return audit_board_backup(args.directory)
    elif args.command == "host-backup":
        return audit_host(args.original, args.independent)
    else:
        devices = {tuple(value.split(":", 1)) for value in args.device
                   if re.fullmatch(r"[bc]:[0-9]+:[0-9]+", value)}
        known, nvme = set(args.known), set(args.nvme)
        if (not known or len(devices) != len(set(args.device)) or not nvme <= known
                or not all(DEVICE_ID.fullmatch(item) for item in known)):
            return 1
        audit_proc(known, nvme, devices)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
