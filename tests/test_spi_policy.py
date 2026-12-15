# SPDX-License-Identifier: GPL-3.0-only
from contextlib import nullcontext
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import spi_manager, spi_policy as p
from management.core import Error

backend = runpy.run_path(str(ROOT / "bootloader/opiarch-boot.py"))
sha = backend["sha"]


class Policy(unittest.TestCase):
    def setUp(self):
        self.payload = b"c" * 0x1b1600
        self.original = b"a" * 16777216
        self.target = {"name": "spi4.0", "size": len(self.original), "erasesize": 4096,
                       "board": "Orange Pi 3B v2.1", "type": "nor"}
        self.spi = Mock(SPI_BYTES=len(self.payload), SPI_SHA256=sha(self.payload), SPI_UPDATE_EXTENT=0x1b2000,
                        RECOVERY_VERSION="recovery", sha=sha, plan_bytes=backend["plan_bytes"])
        self.spi.spi_target.return_value = self.target
        self.spi.inventory.return_value = {"compatible": [p.COMPATIBLE, "rockchip,rk3566"],
                                           "v2_1_detected": True, "bootloader_version": "2026.01"}
        self.spi.current_bytes.return_value = self.original
        self.spi.spi_layout_snapshot.return_value = ({}, self.payload)
        self.spi.clock_sample.return_value = {"boot_id": "boot-a"}
        self.policy = {"schema": 1, "purpose": "opiarch-spi-release", "version": "2026.01",
                       "compatible": p.COMPATIBLE, "soc": "rockchip,rk3566", "nor": "spi4.0",
                       "capacity": 16777216, "erase_size": 4096, "erase_start": 0, "erase_extent": 0x1b2000,
                       "candidate_sha256": sha(self.payload), "candidate_bytes": len(self.payload),
                       "recovery": "recovery", "original_sha256": [sha(self.original)]}
        pin = patch.object(p, "ARMBIAN", sha(self.original[:len(self.payload)]))
        pin.start()
        self.addCleanup(pin.stop)

    def test_strict_release(self):
        self.assertEqual(p.validate(self.spi, self.policy, self.target, self.payload), [sha(self.original)])
        for k, v in (("schema", True), ("version", "older"), ("extra", True), ("compatible", "*"),
                     ("erase_extent", 16777216), ("original_sha256", ["*"]), ("original_sha256", [])):
            with self.assertRaises(ValueError):
                p.validate(self.spi, self.policy | {k: v}, self.target, self.payload)
        with self.assertRaises(ValueError):
            p.validate(self.spi, self.policy, self.target | {"erasesize": 8192}, self.payload)

    def test_exact_update_and_restore_only(self):
        def step(action, current):
            return p.transition(self.spi, action, self.original, current, self.payload, [sha(self.original)])
        after = self.payload + self.original[len(self.payload):]
        self.assertEqual(step("update", self.original)["after"], sha(after))
        self.assertEqual(step("restore", after)["after"], sha(self.original))
        for action, value in (("update", self.original), ("restore", after)):
            with self.assertRaises(ValueError):
                step(action, value[:-1] + b"x")

    def test_unregistered_board_and_closed_gate(self):
        for signed in (False, True):
            with (patch.object(p, "hardware", return_value="board"), patch.object(p, "external", return_value=self.original),
                  patch.object(p, "signed_release", return_value=self.policy, side_effect=None if signed else FileNotFoundError),
                  patch.object(p.spi_owner, "enrolled", side_effect=AssertionError),
                  patch.object(p.spi_owner, "backend", return_value=self.spi),
                  patch.object(p.os, "geteuid", return_value=0), patch.object(p.snapshots, "lock", nullcontext)):
                self.spi.spi_lock.return_value = nullcontext()
                report = spi_manager.request("local-plan", "mtd0", action="update")
                self.assertEqual(report["checks"]["transition"], signed)
                self.assertIn("Armbian", report["installed_spi"])
                self.assertIn("необязательно", p.summary(report, "ru"))
                self.assertIn("optional", p.summary(report, "en"))
                self.assertFalse(report["ready"] or report["can_authorize"] or report["writes_enabled"])
                self.assertNotIn("plan_token", report)
                for op in ("local-authorize", "local-execute"):
                    with self.assertRaises(Error) as caught:
                        spi_manager.request(op, "mtd0", action="update", token="0" * 64)
                    self.assertEqual(caught.exception.reason, "SPI_ALPHA_READ_ONLY")
                self.spi.execute_transaction.assert_not_called()

    def test_unstable_or_wrong_board(self):
        self.spi.current_bytes.side_effect = [self.original, b"other"]
        with self.assertRaises(ValueError):
            p.inspect(self.spi, "mtd0", "update")
        self.spi.inventory.return_value["compatible"] = ["rockchip,rk3566"]
        with self.assertRaises(ValueError):
            p.inspect(self.spi, "mtd0", "update")

    def test_local_binding_expiry_and_replay(self):
        step = p.transition(self.spi, "update", self.original, self.original, self.payload, [sha(self.original)])
        fresh = p.binding(self.spi, "board", self.target, step, self.policy)
        with tempfile.TemporaryDirectory() as tmp, patch.object(p.snapshots, "trusted", side_effect=lambda path: path):
            path = Path(tmp) / "pending"
            record = p.challenge(fresh)
            p.snapshots.save(path, record)
            token = p.digest(record)
            for k in ("board", "target", "release", "boot"):
                with self.assertRaises(Error):
                    p.consume(path, token, fresh | {k: "changed"})
            for k in ("before", "after", "backup", "action", "extent"):
                with self.assertRaises(Error):
                    p.consume(path, token, fresh | {"transition": step | {k: "changed"}})
            with patch.object(p.time, "clock_gettime", return_value=record["issued"] + 300), self.assertRaises(Error):
                p.consume(path, token, fresh)
            p.consume(path, token, fresh)
            with self.assertRaises(Error):
                p.consume(path, token, fresh)

    def test_external_backup_rejects_local_writable_and_foreign(self):
        for mount in ("/dev/nvme0n1p2 ro", "/dev/sda1 rw"):
            with patch.object(subprocess, "check_output", return_value=mount), self.assertRaises(ValueError):
                p.external(self.spi, self.target, "board")
        self.spi.backup_snapshot.return_value = ({"sha256": sha(self.original)}, self.original)
        with (patch.object(subprocess, "check_output", side_effect=["/dev/sda1 ro,nodev", "usb"] * 2),
              patch.object(p.snapshots, "trusted"),
              patch.object(p.snapshots, "json_read", return_value={"sha256": sha(self.original), "board": "board"})):
            with self.assertRaises(ValueError):
                p.external(self.spi, self.target, "another")
            self.assertEqual(p.external(self.spi, self.target, "board"), self.original)

    def test_missing_otp_does_not_inhibit_backup(self):
        with (tempfile.TemporaryDirectory() as tmp, patch.object(p.snapshots, "STATE", Path(tmp)),
              patch.object(p.snapshots, "lock", nullcontext), patch.object(p.snapshots, "trusted"),
              patch.object(spi_manager.packages, "capture", return_value=json.dumps(
                  {"sha256": sha(self.original), "bytes": len(self.original)})),
              patch.object(p.spi_owner, "backend", return_value=self.spi),
              patch.object(p, "hardware", side_effect=ValueError("no OTP"))):
            self.spi.spi_lock.return_value = nullcontext()
            result = spi_manager.backup("mtd0")
            self.assertTrue(result["verified"])
            self.assertFalse(result["board_bound"])

    def test_console_and_recovery_cannot_be_substituted(self):
        self.spi.local_console.side_effect = ValueError()
        self.spi.recovery_runtime.side_effect = ValueError()
        with (patch.object(p, "hardware", side_effect=ValueError()),
              patch.object(p, "external", side_effect=ValueError()),
              patch.object(p, "signed_release", return_value=self.policy)):
            result = p.inspect(self.spi, "mtd0", "restore")
        self.assertTrue({"otp", "local_vt", "ram_recovery", "external_backup", "isolation"} <= set(result["blockers"]))
        self.spi.runtime_isolation.assert_not_called()

    def test_polkit_is_read_only(self):
        with patch.object(spi_manager.packages, "authorize") as auth:
            spi_manager.request("local-plan", "mtd0", action="restore", polkit=True)
            auth.assert_called_once_with(["/usr/bin/pkexec", spi_manager.HELPER, "mtd0", "local-plan", "restore"])
            with self.assertRaises(Error):
                spi_manager.request("local-execute", "mtd0", action="update", polkit=True)

    @unittest.skipUnless(os.environ.get("GITHUB_ACTIONS") == "true", "disposable CI GPG agent")
    def test_signed_release_and_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            gpg = ["gpg", "--homedir", tmp, "--batch", "--pinentry-mode", "loopback", "--passphrase", ""]
            subprocess.run(gpg + ["--quick-generate-key", "Fixture <test@example.invalid>", "ed25519", "sign", "1d"], check=True)
            fp = next(row.split(":")[9] for row in subprocess.check_output(gpg + ["--with-colons", "--list-keys"],
                      text=True).splitlines() if row.startswith("fpr:"))
            (d / "key").write_bytes(subprocess.check_output(gpg + ["--export", fp]))
            (d / "fp").write_text(fp)
            (d / "image").write_bytes(self.payload)
            (d / p.POLICY).write_text(json.dumps(self.policy))
            for path in (d / "image", d / p.POLICY):
                subprocess.run(gpg + ["--detach-sign", str(path)], check=True)
            self.spi.INSTALLED = d
            self.spi.IMAGES = {"spi": "image"}
            self.spi.read_privileged_file.side_effect = lambda path, limit: path.read_bytes()
            self.spi.unique_json = backend["unique_json"]
            with (patch.object(p.repository, "KEY", d / "key"), patch.object(p.repository, "FINGERPRINT", d / "fp"),
                  patch.object(p.repository, "trusted")):
                self.assertEqual(p.signed_release(self.spi, self.payload), self.policy)
                with self.assertRaises(subprocess.CalledProcessError):
                    p.signed_release(self.spi, b"tampered")
                (d / p.POLICY).write_text("{}")
                with self.assertRaises(subprocess.CalledProcessError):
                    p.signed_release(self.spi, self.payload)


if __name__ == "__main__":
    unittest.main()
