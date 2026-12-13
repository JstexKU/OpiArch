#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
from contextlib import nullcontext
import os
from pathlib import Path
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import backup as b
from management.core import Error


class ReviewTests(unittest.TestCase):
    def test_vulnerable_or_prerelease_restic_is_rejected(self):
        for version in ("0.19.1", "0.20.0-dev"):
            with patch.object(Path, "is_file", return_value=True), patch.object(
                    b.subprocess, "run", return_value=subprocess.CompletedProcess(
                        [], 0, f"restic {version} compiled with fixture", "")):
                with self.assertRaises(Error) as error:
                    b.require_restic()
                self.assertEqual(error.exception.reason, "BACKUP_TOOL_VERSION")

    def test_external_mount_is_required_and_cannot_fall_back(self):
        mounted = {"target": "/mnt/usb", "uuid": "fixture", "source": "/dev/sdb1", "fstype": "btrfs",
                   "maj:min": "8:17"}
        fallback = {"target": "/", "uuid": "system", "source": "/dev/sda1", "fstype": "btrfs",
                    "maj:min": "8:1"}
        with patch.object(b, "trusted"), patch.object(b, "find_mount", side_effect=[fallback, mounted]):
            with self.assertRaises(Error) as error:
                b.destination({"destination": "/mnt/usb/restic", "mount": "/mnt/usb",
                               "mount_identity": "fixture"}, [Path("/home")])
            self.assertEqual(error.exception.reason, "BACKUP_DESTINATION")

    def test_recursion_untrusted_sftp_and_archive_traversal(self):
        with self.assertRaises(Error) as error:
            b.destination({"destination": "/home/user/repo"}, [Path("/home")])
        self.assertEqual(error.exception.reason, "BACKUP_RECURSION")
        for value in ("sftp://root@example.invalid/a;evil", "sftp://root@-ProxyCommand/b",
                      "sftp://root@example.invalid/../repo", "sftp://root@example.invalid/repo?password=secret"):
            with self.assertRaises(Error):
                b.destination({"destination": value}, [])
        for name in ("/root/../etc/passwd", "relative", "/root/**", "/root/x\nfoo"):
            with self.assertRaises(Error):
                b.archive_path(name)

    def test_temporary_snapshot_cleanup_on_cancel(self):
        with tempfile.TemporaryDirectory() as temp:
            parent = Path(temp)
            work = parent / "external"
            unrelated = parent / "other-snapshot"
            unrelated.mkdir()
            def command(*args, **kwargs):
                path = Path(args[-1])
                if args[2] == "snapshot":
                    path.mkdir()
                elif args[2] == "delete":
                    path.rmdir()
            with patch.object(b, "WORK", work), patch.object(b.s, "layout", return_value={}), \
                    patch.object(b.s, "tool", side_effect=command):
                with self.assertRaises(KeyboardInterrupt):
                    with b.checkpoint("home") as sources:
                        self.assertTrue(sources[0].is_dir())
                        raise KeyboardInterrupt
            self.assertFalse(work.exists())
            self.assertTrue(unrelated.is_dir())

    def test_required_backup_blocks_prechange(self):
        with patch.object(b, "CONFIG", Path(__file__)), \
                patch.object(b, "settings", return_value={"before_changes": ["update"]}), \
                patch.object(b, "operations", side_effect=Error("BUSY")) as run:
            b.before_change("desktop")
            run.assert_not_called()
            with self.assertRaises(Error):
                b.before_change("update", already_locked=True)
            run.assert_called_once_with("scheduled", already_locked=True)


RESTIC = os.environ.get("OPIARCH_TEST_RESTIC", shutil.which("restic") or "")
SSHD = shutil.which("sshd") or "/usr/sbin/sshd"


@unittest.skipUnless(RESTIC, "Restic is unavailable")
class RepoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.source = self.directory / "source"
        self.source.mkdir()
        self.store = self.directory / "repo"
        self.store.mkdir()
        self.password = self.directory / "password"
        self.password.write_text("test-only-correct-password\n")
        self.password.chmod(0o600)
        self.data = {"password_file": str(self.password), "exclude": [],
                     "retention": {"daily": 1, "weekly": 1, "monthly": 1}}
        info = self.store.stat()
        self.target = {"type": "local", "location": str(self.store),
                       "directory": [info.st_dev, info.st_ino]}
        self.review = {"profile": "custom", "sources": [str(self.source)], "destination": self.target}
        # Only the temporary fixture's directory is exempt from the /tmp parent policy.
        p = patch.object(b, "trusted", side_effect=lambda path, **kwargs: path)
        p.start()
        self.addCleanup(p.stop)
        p = patch.object(b, "RESTIC", RESTIC)
        p.start()
        self.addCleanup(p.stop)
        p = patch.object(b, "VOLATILE", tuple(name for name in b.VOLATILE if name != "tmp"))
        p.start()
        self.addCleanup(p.stop)

    def test_encrypted_incremental_backup_verify_and_restore(self):
        original = self.source / "private.txt"
        original.write_bytes(b"fixture to encrypt\n" * 10000)
        original.chmod(0o640)
        secret = self.source / ".gnupg"
        secret.mkdir()
        (secret / "secring.gpg").write_text("fixture-private-key")
        with b.repo(self.data, self.target) as handle:
            b.invoke(handle, "init")
            first = b.create(self.data, self.review, handle)
            second = b.create(self.data, self.review, handle)
            self.assertNotEqual(first["snapshot_id"], second["snapshot_id"])
            self.assertLess(second["data_added_packed"], first["data_added_packed"])
            b.invoke(handle, "check", "--read-data")
            ident = second["snapshot_id"]
            nodes = b.invoke(handle, "ls", "--json", ident, lines=True)
            self.assertTrue(any(row.get("path") == str(original) for row in nodes))
            self.assertFalse(any(".gnupg" in row.get("path", "") for row in nodes))
            self.assertEqual(b.retained(self.data, handle), [first["snapshot_id"]])
            b.invoke(handle, "tag", "--add", "opiarch-protected", first["snapshot_id"])
            self.assertEqual(b.retained(self.data, handle), [])
            target = self.directory / "restored"
            with patch.object(b.os, "geteuid", return_value=0), patch.object(b.s, "lock", side_effect=nullcontext), \
                    patch.object(b, "settings", return_value=self.data | {"restore_directory": str(self.directory)}), \
                    patch.object(b, "review", return_value=self.review | {"plan_token": "a" * 64}), \
                    patch.object(b, "journal"):
                plan = b.operations("restore-plan", snapshot=ident, path=str(original))
                with self.assertRaises(Error):
                    b.operations("restore", snapshot=ident, path=str(original), token="b" * 64)
                result = b.operations("restore", snapshot=ident, path=str(original), token=plan["plan_token"])
                target = Path(result["target"])
            restored = target / original.name
            self.assertEqual(restored.read_bytes(), original.read_bytes())
            self.assertEqual(stat.S_IMODE(restored.stat().st_mode), 0o640)
            self.assertEqual(restored.stat().st_uid, original.stat().st_uid)
            self.assertEqual(restored.stat().st_mtime_ns, original.stat().st_mtime_ns)
        self.assertFalse(any(b"fixture to encrypt" in p.read_bytes() for p in (self.store / "data").rglob("*")
                             if p.is_file()))
        self.password.write_text("test-only-wrong-password\n")
        with b.repo(self.data, self.target) as handle, self.assertRaises(Error) as exc:
            b.listing(handle)
        self.assertEqual(exc.exception.reason, "BACKUP_REPOSITORY")
        self.assertNotIn("wrong-password", str(exc.exception))

    def test_missing_mount_and_failed_transfer_are_redacted(self):
        with b.repo(self.data, self.target) as handle, patch.object(b.subprocess, "run",
                return_value=subprocess.CompletedProcess([], 1, "", "ENOSPC credential diagnostic")):
            with self.assertRaises(Error) as exc:
                b.invoke(handle, "backup", str(self.source))
        self.assertNotIn("credential diagnostic", str(exc.exception))
        self.store.rename(self.store.with_name("disconnected"))
        self.store.mkdir()
        with self.assertRaises(Error) as exc, b.repo(self.data, self.target):
            pass
        self.assertEqual(exc.exception.reason, "BACKUP_DESTINATION")

    @unittest.skipUnless(os.environ.get("OPIARCH_TEST_BACKUP_SFTP") == "1", "requires isolated root SSH service")
    def test_sftp_trust_and_host_key_mismatch(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        host = self.directory / "host"
        key = self.directory / "ssh-key"
        wrong = self.directory / "wrong"
        for filename in (host, key, wrong):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(filename)], check=True)
        config = self.directory / "sshd.conf"
        config.write_text(f"ListenAddress 127.0.0.1\nPort {port}\nHostKey {host}\n"
                          f"AuthorizedKeysFile {key}.pub\nPidFile {self.directory}/sshd.pid\n"
                          "Subsystem sftp internal-sftp\nStrictModes no\n"
                          "PasswordAuthentication no\nPermitRootLogin prohibit-password\nUsePAM yes\n")
        process = subprocess.Popen([SSHD, "-D", "-e", "-f", str(config)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        def stop():
            if process.poll() is None:
                process.terminate()
            process.communicate(timeout=10)
        self.addCleanup(stop)
        for _ in range(40):
            if process.poll() is not None:
                self.fail(process.stderr.read().decode())
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                    break
            except OSError:
                time.sleep(0.05)
        known = self.directory / "known_hosts"
        known.write_text(f"[127.0.0.1]:{port} {host.with_suffix('.pub').read_text()}")
        destination = f"sftp://root@127.0.0.1:{port}/{self.store}"
        location = b.destination({"destination": destination}, [])
        with patch.object(b, "SECRETS", self.directory):
            with b.repo(self.data, location) as handle:
                b.invoke(handle, "init")
                self.assertEqual(b.listing(handle), [])
            known.write_text(f"[127.0.0.1]:{port} {wrong.with_suffix('.pub').read_text()}")
            with b.repo(self.data, location) as handle, self.assertRaises(Error):
                b.listing(handle)


if __name__ == "__main__":
    unittest.main()
