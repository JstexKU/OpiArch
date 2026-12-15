# SPDX-License-Identifier: GPL-3.0-only
"""Acceptance fixes tested without opening a physical device for writing."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import installer, live_install, packages, spi_owner, system
from management.core import Error


def storage_backend():
    with patch.object(live_install, "ENGINE", ROOT / "installer"):
        return live_install.load_backend("opiarch_storage_test", "opiarch-storage.py")


class Fixes(unittest.TestCase):
    @unittest.skipUnless(os.geteuid() == 0, "requires root to drop privileges to nobody")
    def test_private_setup_marker_and_unprivileged_planner(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            workspace.chmod(0o755)
            state = workspace / "state"
            state.mkdir(mode=0o700)
            marker = state / "setup-complete"
            marker.touch(mode=0o600)
            self.assertEqual((state.stat().st_uid, state.stat().st_mode & 0o777), (0, 0o700))
            self.assertEqual((marker.stat().st_uid, marker.stat().st_mode & 0o777), (0, 0o600))
            backend = storage_backend()
            with (patch.object(backend, "STATE", state),
                  patch.object(backend, "sd_source", return_value=("/dev/mmcblk1", "/dev/mmcblk1p1", "/dev/mmcblk1p2")),
                  patch.object(backend, "run", return_value='{"blockdevices": []}'),
                  patch.object(live_install, "load_backend", return_value=backend)):
                self.assertEqual(live_install.request("live-plan")["source"], "/dev/mmcblk1")
                # Give the child readable test code even if the CI checkout is
                # below a private home directory. The private state stays 0700.
                shutil.copytree(ROOT / "desktop/management", workspace / "desktop/management",
                                ignore=shutil.ignore_patterns("__pycache__"))
                for relative in ("tests/test_opi032.py", "installer/opiarch-storage.py"):
                    target = workspace / relative
                    target.parent.mkdir(exist_ok=True)
                    shutil.copyfile(ROOT / relative, target)
                subprocess.run(["runuser", "-u", "nobody", "--", sys.executable,
                                workspace / "tests/test_opi032.py", "--unprivileged", state], check=True)
                marker.unlink()
                with self.assertRaises(Error) as stopped:
                    live_install.request("live-plan")
                self.assertEqual(stopped.exception.reason, "INSTALL_LIVE_SETUP")

    def test_storage_errors_are_distinct(self):
        backend = storage_backend()
        for failure, expected in (
                (backend.SetupIncomplete(), "INSTALL_LIVE_SETUP"),
                (backend.UnsupportedSource(), "INSTALL_LIVE_SOURCE"),
                (backend.IneligibleTarget(), "INSTALL_LIVE_TARGET"),
                (PermissionError(), "NOT_AUTHORIZED"),
                (OSError(), "INSTALL_LIVE_INSPECTION")):
            with (self.subTest(expected=expected),
                    patch.object(live_install.os, "geteuid", return_value=0),
                    patch.object(live_install, "load_backend", return_value=backend),
                    patch.object(backend, "migration_plan", side_effect=failure)):
                with self.assertRaises(Error) as stopped:
                    live_install.request("live-plan")
                self.assertEqual(stopped.exception.reason or stopped.exception.code, expected)

    def test_helper_preserves_typed_spi_error(self):
        with self.assertRaises(Error) as stopped:
            packages.authorize([sys.executable, "-c", "raise SystemExit('OPIARCH_ERROR SPI_ENROLLMENT')"])
        self.assertEqual(stopped.exception.reason, "SPI_ENROLLMENT")
        self.assertIn("зарегистрируйте", stopped.exception.detail["ru"])

    def test_spi_reports_approval_console_and_recovery(self):
        spi = SimpleNamespace(transaction_plan=Mock(return_value=(
            {"ready": False, "blockers": ["SPI writes require the active foreground local virtual console",
                                        "signed SPI authorization required"]}, None, None)),
            recovery_runtime=Mock(side_effect=ValueError("boot the physically qualified RAM Recovery first")))
        with tempfile.TemporaryDirectory() as tmp, patch.object(spi_owner, "TRANSACTION", Path(tmp)):
            report = spi_owner.review_transaction(spi, "restore", "mtd0")
        spi.transaction_plan.assert_called_once_with("restore", "mtd0", spi_owner.ORIGINAL, None, qualification=True)
        self.assertFalse(report["ready"])
        self.assertIn("консоль", report["blocker_details"][0]["ru"])
        self.assertIn("разрешение", report["blocker_details"][1]["ru"])
        self.assertIn("RAM Recovery", report["blocker_details"][2]["ru"])

    def test_missing_spi_enrollment_is_distinct(self):
        with patch.object(spi_owner.physical_approval, "read_signed", side_effect=FileNotFoundError):
            with self.assertRaises(Error) as stopped, spi_owner.enrolled(None, "mtd0"):
                self.fail("entered qualified executor without enrollment")
        self.assertEqual(stopped.exception.reason, "SPI_ENROLLMENT")

    def test_pacman_lock_releases_own_inode_on_failure_and_preserves_replacement(self):
        real_path = Path
        with tempfile.TemporaryDirectory() as tmp:
            directory = real_path(tmp)
            lock = directory / "db.lck"
            from management import snapshots
            with (patch.object(packages, "db_path", return_value=directory),
                  patch.object(snapshots, "Path", return_value=directory)):
                with self.assertRaises(KeyboardInterrupt), snapshots.pacman_idle():
                    self.assertIn("opiarch-snapshot-lock", lock.read_text())
                    raise KeyboardInterrupt
                self.assertFalse(lock.exists())
                with snapshots.pacman_idle():
                    lock.rename(directory / "saved")
                    lock.touch(mode=0)
                self.assertTrue(lock.exists())
                with self.assertRaises(Error) as stopped, snapshots.pacman_idle():
                    self.fail("overrode a foreign lock")
                self.assertEqual(stopped.exception.reason, "PACMAN_LOCK")
                self.assertEqual(lock.stat().st_mode & 0o777, 0)

    def test_update_commit_requires_installed_matching_package(self):
        commit = "d" * 40
        with (patch.object(system, "text", return_value=f"0.1.0-24 {commit}"),
              patch.object(system, "tool", return_value="opiarch-management") as query):
            self.assertEqual(system.update_commit("0.1.0-24"), commit)
            self.assertIsNone(system.update_commit("0.1.0-23"))
            query.return_value = None
            self.assertIsNone(system.update_commit("0.1.0-24"))


def unprivileged(state):
    assert os.geteuid() != 0
    backend = storage_backend()
    backend.STATE = state
    try:
        backend.require_setup()
    except PermissionError:
        pass
    else:
        raise AssertionError("private marker was accessible")
    target = "/dev/disk/by-id/nvme-test"
    with patch.object(packages, "authorize", return_value={"targets": []}) as relay:
        assert live_install.request("live-plan", target) == {"targets": []}
        relay.assert_called_once_with(["/usr/bin/pkexec", installer.HELPER, "live-plan", target])
        relay.reset_mock()
        try:
            live_install.request("live-plan", "/dev/nvme0n1")
        except Error as error:
            assert error.code == "INVALID_ARGUMENT"
        else:
            raise AssertionError("raw disk path accepted")
        relay.assert_not_called()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--unprivileged":
        unprivileged(Path(sys.argv[2]))
    else:
        unittest.main()
