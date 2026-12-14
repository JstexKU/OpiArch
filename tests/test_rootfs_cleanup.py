# SPDX-License-Identifier: GPL-3.0-only
import pathlib
import subprocess
import tempfile
import unittest

repo = pathlib.Path(__file__).resolve().parents[1]

class RootfsCleanupTests(unittest.TestCase):
    def test_cleanup_and_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for directory in ("etc", "usr", "run/systemd"):
                (root / directory).mkdir(parents=True)
            markers = (".dockerenv", "run/.containerenv", "run/systemd/container")
            for marker in markers:
                (root / marker).touch()
            keep = root / "etc/keep"
            keep.write_text("keep")
            for _ in range(2):
                subprocess.run(["bash", str(repo / "scripts/clean-rootfs.sh"), str(root)], check=True)
            self.assertTrue(all(not (root / p).exists() for p in markers))
            self.assertEqual(keep.read_text(), "keep")

    def test_removes_only_empty_offline_ssh_directory(self):
        script = str(repo / "scripts/clean-rootfs.sh")
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "image"
            for directory in ("etc", "usr", "root/.ssh"):
                (root / directory).mkdir(parents=True)
            ssh = root / "root/.ssh"
            subprocess.run(["bash", script, str(root)], check=True)
            self.assertFalse(ssh.exists())
            ssh.mkdir()
            marker = ssh / "test-fixture"
            marker.write_text("test data")
            self.assertNotEqual(subprocess.run(["bash", script, str(root)]).returncode, 0)
            self.assertEqual(marker.read_text(), "test data")
            marker.unlink()
            ssh.rmdir()
            ssh.symlink_to(root / "etc", target_is_directory=True)
            self.assertNotEqual(subprocess.run(["bash", script, str(root)]).returncode, 0)
            self.assertTrue(ssh.is_symlink())

    def test_reject_host_and_escaping_parent(self):
        script = str(repo / "scripts/clean-rootfs.sh")
        self.assertNotEqual(subprocess.run(["bash", script, "/"]).returncode, 0)
        with tempfile.TemporaryDirectory() as tmp:
            top = pathlib.Path(tmp)
            root = top / "root"
            root.mkdir()
            for directory in ("etc", "usr"):
                (root / directory).mkdir()
            (root / "run").symlink_to(top, target_is_directory=True)
            marker = top / ".containerenv"
            marker.touch()
            self.assertNotEqual(subprocess.run(["bash", script, str(root)]).returncode, 0)
            self.assertTrue(marker.exists())

if __name__ == "__main__":
    unittest.main()
