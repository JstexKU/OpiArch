# SPDX-License-Identifier: GPL-3.0-only
"""Integration fixture for the actual live block executor. Never accepts device arguments."""
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import live_install
from management.core import Error


class Contracts(unittest.TestCase):
    def test_write_gate_precedes_loading_executor(self):
        with patch.object(live_install.os, "geteuid", return_value=0), patch.object(live_install, "review", return_value={"write_gate_open": False}), \
                patch.object(live_install, "backend") as engine:
            with self.assertRaises(Error) as error:
                live_install.execute("/dev/disk/by-id/nvme-test", "1" * 64)
            self.assertEqual(error.exception.reason, "INSTALL_LIVE_GATE")
            engine.assert_not_called()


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

            storage = loop("source", 1024**3)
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
            output = loop("target", 2 * 1024**3)
            # Fake only initramfs decoding on x86; all storage work is real.
            real_run = target.run
            target.run = lambda *a: Path(a[-1]).read_text() if a[0] == "lsinitcpio" else real_run(*a)
            original_module = engine.module
            engine.module = lambda name, path: target if path == "migration-target.py" else original_module(name, path)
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
            (report, baseline), stage = execute(output, progress=events.append)
            self.assertEqual(events, ["partitioning", "filesystems", "copying", "boot_configuration", "verification"])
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
            emmc = replace(loop("emmc-user-area", 2 * 1024**3), medium="emmc")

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
