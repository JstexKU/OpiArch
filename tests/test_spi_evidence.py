# SPDX-License-Identifier: GPL-3.0-only
from contextlib import redirect_stdout
import errno
import importlib.util
import io
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "bootloader" / file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ev = load("spi_evidence", "opiarch-spi-evidence.py")
boot = load("opiarch_boot", "opiarch-boot.py")
BTRFS = b"21 20 0:42 /@ / rw - btrfs /dev/mmcblk1p2 rw\n"
DEVTMPFS = b"22 20 0:45 / / rw - devtmpfs devtmpfs rw\n"
FUSE = b"23 21 0:46 / /portal rw - fuse.portal portal rw\n"


class ProcTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)
        self.proc = self.root / "proc"
        self.proc.mkdir()
        self.sys = self.root / "sys"
        member = self.sys / "fs/btrfs/fs-test/devices/mmcblk1p2"
        member.mkdir(parents=True)
        (member / "dev").write_text("179:2\n")
        self.tasks = {}

    def add(self, group, pid, ns, root, data, kernel=False):
        path = self.proc / str(group) / "task" / str(pid)
        (path / "fd").mkdir(parents=True)
        (path / "mountinfo").write_bytes(data)
        self.tasks[path] = ev.Task(pid * 10, kernel, ns, root)
        return path

    def audit(self, inspector=None):
        output = io.StringIO()
        with (patch.object(ev, "task_view", side_effect=self.tasks.__getitem__),
              patch.object(ev, "empty_kernel_view", side_effect=lambda _, t: t.kernel),
              patch.object(ev, "fd_consumer", side_effect=inspector or ev.fd_consumer),
              patch.object(ev.time, "sleep"),
              redirect_stdout(output)):
            ev.audit_proc({"179:2", "259:0"}, {"259:0"}, {("b", "259:0")}, self.proc, self.sys)
        return output.getvalue()

    def test_grouped_roots_kernel_and_devtmpfs(self):
        self.add(1, 1, 10, (4, 1, 21), BTRFS)
        self.add(1, 8, 10, (4, 2, 21), BTRFS)
        self.add(3, 3, 10, (7, 1, 12), b"", kernel=True)
        self.add(4, 4, 20, (8, 2, 22), DEVTMPFS, kernel=True)
        self.assertIn("B.access | PASS |", self.audit())
        self.assertIn("2 namespaces, 4 rooted views", self.audit())

    def test_nullfs_requires_pinned_readonly_root_and_cwd(self):
        path = self.proc / "2/task/2"
        root = (os.makedev(0, 4), 1, 12)
        task = ev.Task(20, True, 10, root)
        good = (root, "4e554c4c", True)
        different = ((root[0], root[1] + 1, root[2]), "4e554c4c", True)
        for label, root_info, cwd_info, current, expected in (
            ("valid", good, good, task, True),
            ("different cwd", good, different, task, False),
            ("changed root", different, different, task, False),
            ("writable", (root, "4e554c4c", False), (root, "4e554c4c", False), task, False),
            ("wrong magic", (root, "1021994", True), (root, "1021994", True), task, False),
            ("changed task", good, good, ev.Task(21, True, 10, root), False),
        ):
            with (self.subTest(label=label),
                  patch.object(ev.subprocess, "run", return_value=SimpleNamespace(stdout="4e554c4c\n")),
                  patch.object(ev, "task_view", return_value=current),
                  patch.object(ev, "pinned_root", side_effect=[root_info, cwd_info])):
                self.assertEqual(ev.empty_kernel_view(path, task), expected)
        with patch.object(ev.subprocess, "run") as run:
            self.assertFalse(ev.empty_kernel_view(path, ev.Task(20, False, 10, root)))
            run.assert_not_called()
        with (patch.object(ev.subprocess, "run", return_value=SimpleNamespace(stdout="4e554c4c\n")),
              patch.object(ev, "task_view", side_effect=[task, ev.Task(21, True, 10, root)]),
              patch.object(ev, "pinned_root", side_effect=[good, good])):
            self.assertFalse(ev.empty_kernel_view(path, task))
        with (patch.object(ev.subprocess, "run", return_value=SimpleNamespace(stdout="4e554c4c\n")),
              patch.object(ev, "task_view", return_value=task),
              patch.object(ev, "pinned_root", side_effect=PermissionError(errno.EACCES, "test"))):
            with self.assertRaises(PermissionError):
                ev.empty_kernel_view(path, task)

    def test_empty_kernel_namespace_without_other_coverage(self):
        self.add(1, 1, 10, (4, 1, 21), BTRFS)
        self.add(3, 3, 11, (7, 1, 12), b"", kernel=True)
        self.assertIn("B.access | NOT PROVEN |", self.audit())

    def test_unresolved_fuse_and_nvme_mount(self):
        self.add(1, 1, 10, (4, 1, 21), BTRFS + FUSE)
        self.assertIn("B.mounts | NOT PROVEN | Unresolved backing: fuse.portal.", self.audit())
        self.add(2, 2, 20, (4, 1, 21), BTRFS + FUSE.replace(b"0:46", b"259:0"))
        self.assertIn("B.mounts | STOP |", self.audit())

    def test_fuse_with_open_nvme_backing_and_unstable_fd(self):
        self.add(1, 1, 10, (4, 1, 21), BTRFS + FUSE)
        self.assertIn("B.fd | STOP |", self.audit(lambda *_: (True, True)))
        self.assertIn("B.access | NOT PROVEN |", self.audit(lambda *_: (False, True)))
        observations = iter([(False, True), (False, False), (False, False)])
        self.assertIn("B.access | PASS |", self.audit(lambda *_: next(observations)))

    def test_descriptor_alias_and_disappearance_are_detected(self):
        path = self.add(1, 1, 10, (4, 1, 21), BTRFS)
        alias = path / "fd" / "7"
        alias.symlink_to(self.root / "not-present")
        found, lost = ev.fd_consumer(path, {("b", "259:0")}, set())
        self.assertFalse(found)
        self.assertTrue(lost)

        class Alias:
            def stat(self, **kwargs):
                return SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=os.makedev(259, 0), st_dev=0)

        with patch.object(ev.os, "scandir", return_value=FakeListing([Alias()])):
            self.assertEqual(ev.fd_consumer(path, {("b", "259:0")}, set()), (True, False))

    def test_desktop_settles_after_three_races_but_consumer_is_sticky(self):
        self.add(1, 1, 10, (4, 1, 21), BTRFS)
        for conflict in (False, True):
            attempts = iter([(conflict, True)] * 3 + [(False, False)] * 2)
            result = self.audit(lambda *_: next(attempts))
            self.assertIn("B.access | PASS |", result)
            self.assertIn("B.fd | STOP |" if conflict else "B.fd | PASS |", result)

    def test_isolation_reports_actual_conflict_and_rejects_missing_rows(self):
        with patch.object(boot, "trusted_path"), patch.object(boot.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = "B.access | NOT PROVEN | race\nB.fd | STOP | consumer\n"
            with self.assertRaisesRegex(ValueError, "B.fd STOP .*consumer"):
                boot.runtime_isolation()
            run.return_value.stdout = "B | PASS | incomplete\n"
            with self.assertRaises(ValueError):
                boot.runtime_isolation()

    def test_task_reuse_and_mount_growth_fail_closed(self):
        path = self.add(1, 1, 10, (4, 1, 21), BTRFS)

        def changing(*_):
            prior = self.tasks[path]
            self.tasks[path] = ev.Task(prior.start + 1, prior.kernel, prior.namespace, prior.root)
            return False, False

        self.assertIn("B.access | NOT PROVEN |", self.audit(changing))
        (path / "mountinfo").write_bytes(BTRFS + b"31 21 179:2 / /incomplete")
        self.assertIn("B.mounts | NOT PROVEN |", self.audit())

    def test_real_linux_namespace_and_rooted_mountinfo(self):
        unshare = shutil.which("unshare")
        require = os.environ.get("OPIARCH_REQUIRE_MOUNT_TEST") == "1"
        if not unshare:
            if require:
                self.fail("unshare unavailable")
            self.skipTest("unshare unavailable")
        command = [unshare, "--mount", "--propagation", "private"]
        if os.geteuid() and shutil.which("sudo"):
            command = ["sudo", "-n", *command]
        target = self.root / "rooted"
        target.mkdir()
        payload = """
import os,subprocess,sys
subprocess.run(["mount","-n","-t","tmpfs","-o","size=1m","tmpfs",sys.argv[1]],check=True)
os.chroot(sys.argv[1])
os.chdir("/")
print(os.getpid(),flush=True)
input()
"""
        with subprocess.Popen([*command, sys.executable, "-c", payload, str(target)],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True) as child:
            try:
                line = child.stdout.readline()
                if not line:
                    diagnostic = child.stderr.read()
                    if require:
                        self.fail(diagnostic)
                    self.skipTest("isolated mount namespace unavailable")
                pid = int(line)
                path = Path(f"/proc/{pid}/task/{pid}")
                # Read as root in strict CI; /proc may restrict an unprivileged observer.
                probe = """
import os,sys,runpy
from pathlib import Path
m=runpy.run_path(sys.argv[1]); p=Path(sys.argv[2])
t=m['task_view'](p)
rows=m['parse_mounts'](m['bounded'](p/'mountinfo',m['MOUNT_LIMIT']),t.root)
assert t.namespace != int(sys.argv[3])
assert any(row.point=='/' and row.fs=='tmpfs' for row in rows)
"""
                parent = os.stat("/proc/self/ns/mnt").st_ino
                privilege = ["sudo", "-n"] if command[0] == "sudo" else []
                subprocess.run([*privilege, sys.executable, "-c", probe,
                                str(ROOT / "bootloader/opiarch-spi-evidence.py"),
                                str(path), str(parent)], check=True, timeout=10)
            finally:
                child.stdin.close()
                child.wait(timeout=10)


class FakeListing:
    def __init__(self, items):
        self.items = items

    def __enter__(self):
        return iter(self.items)

    def __exit__(self, *exc):
        return False


class StorageTests(unittest.TestCase):
    def test_json_publication_is_atomic_no_clobber_and_fsync_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            with patch.object(boot.os, "fsync", side_effect=OSError(errno.ENOSPC, "test")):
                with self.assertRaises(OSError):
                    boot.journal(directory, {}, "prepared")
            self.assertEqual(list(directory.iterdir()), [])
            boot.journal(directory, {"example": 1}, "prepared")
            record = directory / "prepared.json"
            original = record.read_bytes()
            with self.assertRaises(FileExistsError):
                boot.journal(directory, {"example": 2}, "prepared")
            self.assertEqual(record.read_bytes(), original)
            self.assertEqual(len(list(directory.iterdir())), 1)

    def test_legacy_receipts_block_external_ledger_until_migrated(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            nonce = "1" * 32
            receipt = directory / nonce
            receipt.touch()
            with (patch.object(boot, "SPI_LEDGER_UUID", "09000000-0000-4000-8000-000000000001"),
                  patch.object(boot, "SPI_USED_APPROVALS", directory),
                  patch.object(boot, "trusted_path", side_effect=lambda path, **kwargs: path)):
                with self.assertRaisesRegex(ValueError, "require reviewed offline migration"):
                    boot.approval_receipt(nonce)
                with self.assertRaisesRegex(ValueError, "require reviewed offline migration"):
                    boot.approval_receipt(nonce, consume=True)
                self.assertEqual(list(directory.iterdir()), [receipt])

    def test_kernel_asset_is_not_enabled_by_qualification(self):
        self.assertFalse(boot.SPI_PHYSICAL_WRITE_QUALIFIED)
        self.assertFalse(boot.TRUSTED_SPI_SIGNERS)
        self.assertFalse(boot.QUALIFIED_SPI_BOARD_IDS)
        self.assertIsNone(boot.SPI_LEDGER_UUID)
        self.assertFalse(boot.SPI_FIRST_WRITE_ENABLED)
        self.assertEqual(boot.SPI_FIRST_WRITE_CASES, ())
        self.assertEqual(boot.SPI_FIRST_WRITE_SIGNERS, ())
        self.assertIsNone(boot.SPI_KEYRING_SHA256)
        self.assertIsNone(boot.SPI_KEYRING_REVIEWED_AT)
        self.assertIsNone(boot.SPI_KEYRING_VALID_UNTIL)

    def test_host_backup_requires_distinct_hardware_and_private_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old, new = root / "old", root / "new"
            for path in (old, new):
                path.write_bytes(b"synthetic bytes")
                path.chmod(0o600)
            with (patch.object(ev, "NOR_SIZE", 15),
                  patch.object(ev, "physical_disk", return_value=root / "same"),
                  redirect_stdout(io.StringIO()) as out):
                self.assertEqual(ev.audit_host(old, new), 1)
                self.assertIn("same physical device", out.getvalue())
            with (patch.object(ev, "NOR_SIZE", 15),
                  patch.object(ev, "physical_disk", side_effect=[root / "disk1", root / "disk2"]),
                  redirect_stdout(io.StringIO())):
                self.assertEqual(ev.audit_host(old, new), 0)
            new.chmod(0o644)
            with patch.object(ev, "NOR_SIZE", 15), self.assertRaises(ev.Unproven):
                ev.open_private(new, os.geteuid())

    def test_otp_reads_only_exact_id_cell_and_redacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = Path(tmp)
            dt = sysfs / "firmware/devicetree/base"
            node = dt / "efuse@fe38c000"
            (node / "nvmem-layout/id@a").mkdir(parents=True)
            (node / "compatible").write_bytes(b"rockchip,rk3568-otp\0")
            (node / "nvmem-layout/id@a/reg").write_bytes(struct.pack(">II", 10, 16))
            (dt / "compatible").write_bytes(b"xunlong,orangepi-3b-v2.1\0")
            id_data = bytes(range(16))
            (dt / "serial-number").write_bytes(ev.serial_from_otp(id_data) + b"\0")
            endpoint = sysfs / "devices/fe38c000.efuse"
            provider = endpoint / "rockchip-otp0"
            provider.mkdir(parents=True)
            (provider / "nvmem").write_bytes(b"x" * 10 + id_data + b"ignore")
            for path, target in [
                (sysfs / "bus/platform/devices/fe38c000.efuse", endpoint),
                (sysfs / "bus/nvmem/devices/rockchip-otp0", provider),
                (endpoint / "of_node", node),
                (endpoint / "driver", sysfs / "bus/platform/drivers/rockchip-otp"),
            ]:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.symlink_to(target)
            (sysfs / "bus/platform/drivers/rockchip-otp").mkdir(parents=True)
            with patch.object(ev.os, "pread", wraps=os.pread) as pread:
                self.assertTrue(ev.otp_observation(sysfs))
                self.assertEqual([call.args[1:] for call in pread.call_args_list], [(16, 10), (16, 10)])
            (endpoint / "driver").unlink()
            with self.assertRaises(FileNotFoundError):
                ev.otp_observation(sysfs)


if __name__ == "__main__":
    unittest.main()
