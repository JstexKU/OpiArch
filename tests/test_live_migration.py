# SPDX-License-Identifier: GPL-3.0-only
"""Integration fixture for the actual live block executor. Never accepts device arguments."""
from contextlib import ExitStack, nullcontext
from dataclasses import replace
from pathlib import Path
import errno
import os
import socket
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import live_install, packages, snapshots
from management.core import Error


class Contracts(unittest.TestCase):
    def test_missing_confirmation_stops_before_loading_executor(self):
        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(live_install.os, "geteuid", return_value=0),
              patch.object(live_install.shutil, "which", return_value="/usr/bin/tool"),
              patch.object(snapshots, "lock", return_value=nullcontext()),
              patch.object(snapshots, "STATE", Path(tmp)),
                  patch.object(snapshots, "trusted", side_effect=lambda path: path),
              patch.object(live_install, "backend") as engine):
            with self.assertRaises(Error) as error:
                live_install.execute("/dev/disk/by-id/nvme-test", "1" * 64)
            self.assertEqual(error.exception.code, "STALE_PLAN")
            engine.assert_not_called()

    def test_confirmation_is_local_one_use_and_bound_to_exact_inventory(self):
        device = "/dev/disk/by-id/nvme-test"
        for medium in ("nvme", "emmc"):
            with (tempfile.TemporaryDirectory() as tmp,
                  patch.object(snapshots, "STATE", Path(tmp)),
                  patch.object(snapshots, "trusted", side_effect=lambda path: path),
                  patch.object(snapshots, "lock", return_value=nullcontext()),
                  patch.object(live_install, "boot_id", return_value="boot"),
                  patch.object(live_install, "inspect") as inspect):
                plan = {"source": "/dev/mmcblk1", "targets": [{"medium": medium, "partition_table_id": "old"}]}
                inspect.return_value = plan
                token = live_install.review(device)["plan_token"]
                self.assertEqual(live_install.accept_confirmation(device, token), plan)
                with self.assertRaises(Error):
                    live_install.accept_confirmation(device, token)
                fresh = live_install.review(device)["plan_token"]
                self.assertNotEqual(fresh, token)
                inspect.return_value = plan | {"targets": [{"medium": medium, "partition_table_id": "changed"}]}
                with self.assertRaises(Error) as error:
                    live_install.accept_confirmation(device, fresh)
                self.assertEqual(error.exception.code, "STALE_PLAN")
                self.assertFalse((Path(tmp) / live_install.CONFIRMATION).exists())

    def test_confirmation_expiry_is_checked_only_on_acceptance(self):
        plan = {"targets": [{"medium": "nvme"}]}
        device = "/dev/disk/by-id/nvme-test"
        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(snapshots, "STATE", Path(tmp)),
              patch.object(snapshots, "trusted", side_effect=lambda path: path),
              patch.object(snapshots, "lock", return_value=nullcontext()),
              patch.object(live_install, "boot_id", return_value="boot"),
              patch.object(live_install, "inspect", return_value=plan),
              patch.object(live_install.time, "clock_gettime", return_value=100.) as now):
            token = live_install.review(device)["plan_token"]
            now.return_value = 100 + live_install.CONFIRMATION_SECONDS
            with self.assertRaises(Error) as expired:
                live_install.accept_confirmation(device, token)
            self.assertEqual(expired.exception.code, "STALE_PLAN")
            token = live_install.review(device)["plan_token"]
            self.assertEqual(live_install.accept_confirmation(device, token), plan)
            now.return_value += 3600
            live_install.check_plan(device, plan)

    def test_polkit_denial_and_cancellation_are_distinct(self):
        for status, reason in ((126, "CANCELLED"), (127, "NOT_AUTHORIZED")):
            with self.assertRaises(Error) as error:
                packages.authorize([sys.executable, "-c", f"raise SystemExit({status})"])
            self.assertEqual(error.exception.code, reason)

    def engines(self):
        with patch.object(live_install, "ENGINE", ROOT / "installer"):
            engine = live_install.backend()
        evidence = engine.module("proc_evidence", "opiarch-spi-evidence.py", ROOT / "bootloader")
        return engine, evidence

    def test_proc_einval_requires_proved_empty_kernel_view(self):
        engine, evidence = self.engines()
        path = Path("/proc/849/task/849")
        kernel = evidence.Task(1, True, 2, None)
        user = evidence.Task(1, False, 2, (42, 13, 9))
        with (patch.object(evidence, "task_view", return_value=kernel),
              patch.object(evidence, "bounded", side_effect=OSError(errno.EINVAL, "mountinfo")),
              patch.object(evidence, "empty_kernel_view", return_value=True) as proof):
            self.assertEqual(engine.mount_view(evidence, path, kernel), [])
            proof.assert_called_once_with(path, kernel)
            with self.assertRaises(OSError):
                engine.mount_view(evidence, path, user)
            proof.return_value = False
            with self.assertRaises(evidence.Unproven):
                engine.mount_view(evidence, path, kernel)

    def test_empty_kernel_namespace_requires_rooted_peer(self):
        engine, evidence = self.engines()
        a, b = Path("/proc/1"), Path("/proc/2")
        kernel = evidence.Task(1, True, 2, None)
        user = evidence.Task(1, False, 2, (42, 13, 9))
        with (patch.object(evidence, "task_paths", return_value=[a, b]),
              patch.object(evidence, "task_view", side_effect={a: kernel, b: user}.__getitem__),
              patch.object(engine, "mount_view", side_effect=lambda *a: [] if a[-1].kernel else
                           [evidence.Mount(9, "7:1", "/", "ext4")])):
            self.assertTrue(engine.mounted_numbers(evidence, Path("/proc"), {"7:1"}))
            self.assertFalse(engine.mounted_numbers(evidence, Path("/proc"), {"7:2"}))
        with (patch.object(evidence, "task_paths", return_value=[a]),
              patch.object(evidence, "task_view", return_value=kernel),
              patch.object(engine, "mount_view", return_value=[])):
            with self.assertRaises(evidence.Unproven):
                engine.mounted_numbers(evidence, Path("/proc"), {"7:1"})

    def test_timeout_or_interrupt_kills_process_group(self):
        engine, _ = self.engines()
        for error in (subprocess.TimeoutExpired("rsync", 120), KeyboardInterrupt()):
            process = Mock(pid=423, returncode=None)
            process.__enter__ = Mock(return_value=process)
            process.__exit__ = Mock(return_value=False)
            process.communicate.side_effect = error
            with (patch.object(engine.subprocess, "Popen", return_value=process),
                  patch.object(engine.os, "killpg") as kill):
                with self.assertRaises(type(error)):
                    engine.run("rsync", timeout=engine.CHECKSUM_TIMEOUT)
                process.communicate.assert_called_once_with(timeout=engine.CHECKSUM_TIMEOUT)
                self.assertGreater(engine.CHECKSUM_TIMEOUT, 120)
                kill.assert_called_once_with(process.pid, engine.signal.SIGKILL)
                process.wait.assert_called_once()


@unittest.skipUnless(os.environ.get("OPIARCH_TEST_LIVE_MIGRATION") == "1", "requires isolated CI loop devices")
class LiveMigration(unittest.TestCase):
    def test_configured_source_to_block_device(self):
        self.assertEqual(os.geteuid(), 0)
        self.assertEqual(os.environ.get("GITHUB_ACTIONS"), "true")
        self.assertNotEqual(os.readlink("/proc/self/ns/mnt"), os.readlink("/proc/1/ns/mnt"))
        with patch.object(live_install, "ENGINE", ROOT / "installer"):
            engine = live_install.backend()
        target = engine.module("target", "migration-target.py")
        layout = target.load_layout()

        def run(*args):
            return subprocess.check_output(args, text=True).strip()

        with tempfile.TemporaryDirectory() as directory, ExitStack() as cleanup:
            work = Path(directory)

            def loop(name, capacity):
                file = work / name
                file.touch()
                with file.open("r+b") as output:
                    output.truncate(capacity)
                device = Path(run("losetup", "--find", "--show", "--partscan", str(file)))
                self.assertRegex(str(device), r"^/dev/loop\d+$")
                cleanup.callback(run, "losetup", "--detach", str(device))
                self.assertEqual(run("losetup", "-n", "-O", "BACK-FILE", str(device)), str(file))
                alias = work / (name + "-id")
                alias.symlink_to(device)
                info = device.stat()
                return engine.Disk(alias, device, f"{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}",
                                   int((Path("/sys/class/block") / device.name / "diskseq").read_text()), capacity)

            def mount(path, device, *options):
                path.mkdir()
                run("mount", *options, str(device), str(path))
                cleanup.callback(run, "umount", str(path))

            namespace_disk = loop("other-namespace", 64 * 1024**2)
            run("mkfs.vfat", str(namespace_disk.path))
            other_mount = work / "other-mount"
            other_mount.mkdir()
            with subprocess.Popen(
                    ["unshare", "--mount", "--propagation", "private", "sh", "-ec",
                     'mount -o ro "$1" "$2"; echo ready; read -r stop', "fixture",
                     str(namespace_disk.path), str(other_mount)],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as worker:
                try:
                    self.assertEqual(worker.stdout.readline().strip(), "ready")
                    self.assertTrue(engine.unsafe_numbers({namespace_disk.major_minor}))
                finally:
                    worker.stdin.close()
                    worker.wait(timeout=10)

            storage = loop("source", 2 * 1024**3)
            bootdisk = loop("source-boot", 128 * 1024**2)
            run("mkfs.btrfs", "-f", str(storage.path))
            run("mkfs.vfat", "-F32", str(bootdisk.path))
            top, boot = work / "live-top", work / "live-boot"
            mount(top, storage.path, "-o", "subvolid=5")
            mount(boot, bootdisk.path, "-o", "umask=0077")
            for volume in ("@", "@home", "@log", "@cache"):
                run("btrfs", "subvolume", "create", str(top / volume))
            root, home = top / "@", top / "@home"
            release = "7.3.8-opiarch-pciefix"
            for name in ("etc", "var/lib/opiarch", "var/lib/pacman/local", f"usr/lib/modules/{release}"):
                (root / name).mkdir(parents=True)
            (root / "var/lib/opiarch/setup-complete").touch()
            (root / f"usr/lib/modules/{release}/modules.dep").touch()
            (root / "etc/passwd").write_text("fixture:x:1000:1000::/home/fixture:/bin/bash\n")
            shutil.copytree("/etc", root / "etc", dirs_exist_ok=True, symlinks=True,
                            ignore=shutil.ignore_patterns("shadow*", "gshadow*", "ssh", "ssl"))
            (root / "etc/passwd").write_text("fixture:x:1000:1000::/home/fixture:/bin/bash\n")
            keyring = root / "etc/pacman.d/gnupg"
            keyring.mkdir(parents=True)
            (keyring / "pubring.kbx").write_bytes(b"fixture keyring")
            for name in ("S.dirmngr", "S.gpg-agent", "S.gpg-agent.browser", "S.gpg-agent.extra",
                         "S.gpg-agent.ssh", "S.keyboxd"):
                with socket.socket(socket.AF_UNIX) as endpoint:
                    endpoint.bind(str(keyring / name))
            os.mkfifo(keyring / "ignored-fifo")
            # Verify the original stdout false positive on the source fixture.
            empty_copy = work / "rsync-probe"
            empty_copy.mkdir()
            self.assertIn("skipping non-regular file", run(
                "rsync", "-aHAXnc", "--no-specials", "--no-devices", str(keyring) + "/", str(empty_copy)))
            lock = root / "var/lib/pacman/db.lck"
            lock.write_text("opiarch-snapshot-lock 123\n")
            changed = home / "settings"
            changed.write_text("current user data\n")
            run("setfattr", "-n", "user.opiarch", "-v", "copied", str(changed))
            run("setfacl", "-m", "u:1001:r--", str(changed))
            os.link(changed, home / "hardlink")
            (home / "symlink").symlink_to(changed.name)
            root_id = run("blkid", "-s", "UUID", "-o", "value", str(storage.path))
            boot_id = run("blkid", "-s", "UUID", "-o", "value", str(bootdisk.path)).lower()
            fstab, menu = layout.configs(root_id, boot_id, splash=True, stock=False)
            (root / "etc/fstab").write_text(fstab)
            (boot / "extlinux").mkdir()
            (boot / "extlinux/extlinux.conf").write_text(menu)
            for name in ("initramfs-opiarch-pciefix.img", "initramfs-opiarch-splash.img"):
                (boot / name).write_text(f"usr/lib/modules/{release}/kernel/fake.ko\n")
            (boot / "Image-opiarch-pciefix").write_text(f"Linux version {release} fixture\n")
            dtb = boot / layout.PATCH_DTB.lstrip("/")
            dtb.parent.mkdir(parents=True)
            dtb.write_text("fixture DTB\n")
            source = engine.Source(root, home, top / "@log", top / "@cache", boot, root_id, boot_id)
            output = loop("target", 3 * 1024**3)
            # Fake only initramfs decoding on x86; all storage work is real.
            real_run = target.run
            target.run = lambda *a: Path(a[-1]).read_text() if a[0] == "lsinitcpio" else real_run(*a)
            original_module = engine.module
            engine.module = lambda name, path, *args: target if path == "migration-target.py" else original_module(name, path, *args)
            attempts = 0

            def execute(disk, progress=lambda stage: None, recheck=lambda: None):
                nonlocal attempts
                attempts += 1
                stage = top / f"capture-{attempts}"
                stage.mkdir()
                try:
                    result = engine.execute(source, disk, stage, progress, recheck, rebuild=False)
                except subprocess.CalledProcessError as error:
                    self.fail(f"{error}: {error.stderr}")
                return result, stage

            with self.assertRaisesRegex(ValueError, "insufficient capacity"):
                execute(loop("small", 1024**3))
            with self.assertRaisesRegex(ValueError, "identity changed"):
                execute(replace(output, sequence=output.sequence + 1))
            with self.assertRaisesRegex(ValueError, "target or a child device is in use"):
                execute(storage)
            self.assertEqual(run("blkid", "-s", "UUID", "-o", "value", str(storage.path)), root_id)
            real_command = engine.run

            def concurrent_home_write(*args, **kwargs):
                result = real_command(*args, **kwargs)
                if args[:5] == ("btrfs", "subvolume", "snapshot", "-r", str(root)):
                    (home / "concurrent-update").write_text("real fixture write\n")
                    real_command("btrfs", "filesystem", "sync", str(home))
                return result

            with tempfile.TemporaryDirectory(dir=top) as staged, patch.object(engine, "run", concurrent_home_write):
                with self.assertRaisesRegex(ValueError, "home changed during capture"):
                    with engine.captured(source, Path(staged)):
                        self.fail("source changed")
            self.assertEqual((home / "concurrent-update").read_text(), "real fixture write\n")
            def stale():
                raise ValueError("fixture identity changed after review")
            with self.assertRaisesRegex(ValueError, "identity changed after review"):
                execute(output, recheck=stale)
            self.assertFalse(engine.block_options(output).get("children"))

            def interrupt(phase):
                if phase == "copying":
                    raise KeyboardInterrupt
            with self.assertRaises(KeyboardInterrupt):
                execute(output, progress=interrupt)
            self.assertEqual(changed.read_text(), "current user data\n")
            events = []

            def slow_comparison(*args, **kwargs):
                if args[:2] == ("rsync", "-aHAXnc") and "home-check" in args[-1]:
                    # Model a comparison exceeding the old 120-second budget
                    # without sleeping. The real comparison still runs.
                    if kwargs.get("timeout", 120) < 121:
                        raise subprocess.TimeoutExpired(args, 120)
                return real_command(*args, **kwargs)

            with patch.object(engine, "run", slow_comparison):
                (report, baseline), stage = execute(output, progress=events.append)
            self.assertEqual(events, ["source_verification", "target_verification", "partitioning",
                                      "filesystems", "copying", "boot_configuration", "verification"])
            self.assertNotEqual(report["root_uuid"], root_id)
            self.assertNotEqual(report["boot_uuid"].lower(), boot_id)
            restored = work / "read-back"
            root_block = engine.block_options(output)["children"][1]["path"]
            mount(restored, root_block, "-o", "ro,subvolid=5")
            self.assertEqual((restored / "@home/settings").read_bytes(), changed.read_bytes())
            self.assertEqual((restored / "@/etc/passwd").read_bytes(), (root / "etc/passwd").read_bytes())
            self.assertTrue(os.path.samefile(restored / "@home/settings", restored / "@home/hardlink"))
            self.assertEqual((restored / "@home/symlink").readlink(), Path("settings"))
            self.assertEqual(os.getxattr(restored / "@home/settings", "user.opiarch"), b"copied")
            self.assertIn("user:1001:r--", run("getfacl", "-ncp", str(restored / "@home/settings")))
            copied_ring = restored / "@/etc/pacman.d/gnupg"
            self.assertEqual(sorted(file.name for file in copied_ring.iterdir()), ["pubring.kbx"])
            verifier = engine.module("copy_tests", "copy-system.py")
            fixture = work / "check"
            fixture.mkdir()
            for field in ("checksum", "mode", "acl", "xattr"):
                output_file = fixture / "settings"
                output_file.write_bytes(changed.read_bytes())
                run("rsync", "-aAX", str(changed), str(output_file))
                if field == "checksum":
                    output_file.write_bytes(b"changed user data\n")
                    info = changed.stat()
                    os.utime(output_file, ns=(info.st_atime_ns, info.st_mtime_ns))
                elif field == "mode":
                    output_file.chmod(0o600)
                elif field == "acl":
                    run("setfacl", "-m", "u:1001:rw-", str(output_file))
                else:
                    os.setxattr(output_file, "user.opiarch", b"altered")
                with self.assertRaisesRegex(ValueError, r"(?s)copy verification failed: @.*settings"):
                    verifier.verify_copy(real_command, "@", "-aHAXnc", str(changed), str(output_file))
            with self.assertRaises(subprocess.CalledProcessError):
                verifier.verify_copy(real_command, "@", "-aHAXnc", str(work / "missing"), str(fixture))
            self.assertFalse((restored / "@/var/lib/pacman/db.lck").exists())
            self.assertTrue(lock.exists())
            self.assertEqual((root / "etc/fstab").read_text(), fstab)
            self.assertEqual((boot / "extlinux/extlinux.conf").read_text(), menu)
            ready = live_install.boot_entry(engine, boot, stage / report["boot_files"], report, baseline)
            actual_menu = (boot / "extlinux/extlinux.conf").read_text()
            self.assertIn("DEFAULT pciefix", actual_menu)
            self.assertIn("LABEL " + ready["sd_menu_entry"], actual_menu)
            self.assertIn("root=UUID=" + report["root_uuid"], actual_menu)
            _, _, standalone = target.menu_for(actual_menu, root_id, boot_id, report["root_uuid"], report["boot_uuid"])
            self.assertNotIn(ready["sd_menu_entry"], standalone)
            loader_dir = root / "usr/share/opiarch/uboot"
            loader_dir.mkdir(parents=True)
            loader = b"synthetic qualified-loader fixture"
            (loader_dir / "u-boot-rockchip.bin").write_bytes(loader)
            emmc = replace(loop("emmc-user-area", 3 * 1024**3), medium="emmc")

            def verified_loader(*args, **kwargs):
                if args[:2] == ("opiarch-boot", "check"):
                    self.assertEqual(args[-2:], ("--medium", "sd-emmc"))
                    return "fixture: qualification substituted"
                return real_command(*args, **kwargs)

            with patch.object(engine, "run", verified_loader):
                (emmc_report, _), _ = execute(emmc)
            self.assertEqual(emmc_report["medium"], "emmc")
            with emmc.path.open("rb") as device:
                device.seek(32768)
                self.assertEqual(device.read(len(loader)), loader)
            self.assertEqual((boot / "extlinux/extlinux.conf").read_text(), actual_menu)



if __name__ == "__main__":
    unittest.main()
