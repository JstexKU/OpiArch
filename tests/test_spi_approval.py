# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import json
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
import zlib

ROOT = Path(__file__).resolve().parents[1]
def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / file)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj

a = load("approval", "bootloader/spi-approval.py")
b = load("boot", "bootloader/opiarch-boot.py")


class Tests(unittest.TestCase):
    def test_scan(self):
        raw = bytearray(b"\xff" * a.CAPACITY)
        pos, size = 0x100000, 0x1000
        body = b"bootcmd=private-value\0\0".ljust(size-4, b"\xff")
        raw[pos:pos+size] = struct.pack("<I", zlib.crc32(body)) + body
        result = a.scan(raw)
        self.assertEqual(result["crc_valid_environment_candidates"],
                         [{"offset": hex(pos), "size": size, "header_bytes": 4,
                           "entry_count": 1, "overlaps_erase_extent": True}])
        self.assertNotIn("private-value", json.dumps(result))
        self.assertFalse(result["layout_approved"])
        raw[pos+8] ^= 1
        self.assertEqual(a.scan(raw)["crc_valid_environment_candidates"], [])

    def test_template(self):
        raw = b"\xff" * a.CAPACITY
        digest = hashlib.sha256(raw).hexdigest()
        target = {"board": "Orange Pi 3B v2.1", "device": "mtd0", "name": "spi4.0",
                  "type": "nor", "size": a.CAPACITY, "erasesize": a.ERASE, "offset": None,
                  "dev": "90:0", "sysfs": "/sys/devices/platform/fe300000.spi/spi_master/spi4/spi4.0/mtd/mtd0"}
        metadata = {"schema": 1, "target": target, "file": "spi-backup.bin", "bytes": a.CAPACITY, "sha256": digest}
        audit = {"target": target, "layout": {"structure": "pass", "candidate": {"sha256": a.CANDIDATE, "bytes": a.PAYLOAD}},
                 "plan": {"capacity": a.CAPACITY, "before_sha256": digest, "desired_sha256": "a" * 64, "erase_start": 0, "erase_extent": a.EXTENT},
                 "backup_matches_current": True}
        result = a.template(audit, metadata, raw)
        self.assertFalse(result["layout_reviewed"])
        self.assertFalse(result["offboard_backup_verified"])
        self.assertEqual(result["schema"], 3)
        self.assertIsNone(result["clock"])
        self.assertEqual(a.template(audit, metadata, raw, qualification=True)["purpose"], "first-write")
        with self.assertRaises(ValueError):
            b.validate_approval(result, target, raw, "update", audit["plan"], "qualified-synthetic-board")
        for bad in (metadata | {"sha256": "wrong"}, metadata | {"target": target | {"name": "other"}}):
            with self.assertRaises(ValueError):
                a.template(audit, bad, raw)
        with self.assertRaises(ValueError):
            a.template(audit | {"backup_matches_current": False}, metadata, raw)

    def test_restore_template_uses_two_complete_captures(self):
        raw = b"O" * a.CAPACITY
        current = b"N" + raw[1:]
        target = {"board": "Orange Pi 3B v2.1", "device": "mtd0", "name": "spi4.0",
                  "type": "nor", "size": a.CAPACITY, "erasesize": a.ERASE, "offset": None,
                  "dev": "90:0", "sysfs": "/sys/devices/platform/fe300000.spi/spi_master/spi4/spi4.0/mtd/mtd0"}
        def metadata(data):
            return {"schema": 1, "target": target, "file": "spi-backup.bin", "bytes": a.CAPACITY,
                    "sha256": hashlib.sha256(data).hexdigest()}
        result = a.restore_template(metadata(raw), raw, metadata(current), current, qualification=True)
        self.assertEqual(result["operation"], "restore")
        self.assertEqual(result["purpose"], "first-write")
        self.assertEqual(result["erase_extent"], a.EXTENT)
        self.assertEqual(result["before_sha256"], metadata(current)["sha256"])
        self.assertEqual(result["desired_sha256"], metadata(raw)["sha256"])
        self.assertIsNone(result["id"])
        self.assertFalse(result["layout_reviewed"])
        self.assertEqual(a.restore_template(metadata(raw), raw, metadata(current), current)["erase_extent"], a.CAPACITY)
        with self.assertRaises(ValueError):
            a.restore_template(metadata(raw), raw, metadata(raw), current)
        for changed in (raw, raw[:-1] + b"X"):
            with self.assertRaises(ValueError):
                a.restore_template(metadata(raw), raw, metadata(changed), changed, qualification=True)

    def test_real_disposable_gpg_signature(self):
        # Exercise production signature verifier, not a fake signature or live MTD.
        self.assertTrue(shutil.which("gpg"))
        self.assertFalse(b.TRUSTED_SPI_SIGNERS)
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            home = d / "gpg"
            home.mkdir(mode=0o700)
            cmd = ["gpg", "--homedir", str(home), "--batch", "--pinentry-mode", "loopback", "--passphrase", ""]
            subprocess.run(cmd + ["--quick-generate-key", "SPI synthetic CI only <spi@example.invalid>", "ed25519", "sign", "1d"], check=True, capture_output=True)
            listing = subprocess.check_output(cmd + ["--with-colons", "--list-keys"], text=True)
            fp = next(x.split(":")[9] for x in listing.splitlines() if x.startswith("fpr:"))
            key = d / "pub.gpg"
            public_key = subprocess.check_output(cmd + ["--export", fp])
            key.write_bytes(public_key)
            payload = d / "approval.json"
            payload.write_text('{"synthetic": true}\n')
            sig = d / "approval.json.sig"
            subprocess.run(cmd + ["--local-user", fp, "--output", str(sig), "--detach-sign", str(payload)], check=True, capture_output=True)
            with patch.object(b, "SPI_KEYRING", key), patch.object(b, "SPI_KEYRING_SHA256", b.sha(public_key)), patch.object(b, "trusted_path", side_effect=lambda p, **kw: p), patch.object(b.os, "geteuid", return_value=0), patch.object(
                    b, "read_privileged_file", side_effect=lambda p, limit: p.read_bytes()):
                with patch.object(b, "TRUSTED_SPI_SIGNERS", (fp,)):
                    self.assertEqual(b.signed_approval(d), {"synthetic": True})
                    payload.write_text('{"synthetic": false}\n')
                    with self.assertRaises(ValueError):
                        b.signed_approval(d)
                    payload.write_text('{"synthetic": true}\n')
                    run = subprocess.run
                    after_key_expiry = str(int(time.time()) + 2 * 86400)

                    def verify_with_future_clock(args, **kwargs):
                        return run([args[0], "--faked-system-time", after_key_expiry, *args[1:]], **kwargs)

                    with patch.object(b.subprocess, "run", side_effect=verify_with_future_clock):
                        with self.assertRaisesRegex(ValueError, "signature or signer"):
                            b.signed_approval(d)

                    # GnuPG prefixes the armor header to prevent accidental import.
                    certificate = (home / "openpgp-revocs.d" / (fp + ".rev")).read_bytes()
                    armor = certificate[certificate.index(b":-----BEGIN PGP PUBLIC KEY BLOCK-----") + 1:]
                    subprocess.run(cmd + ["--import"], input=armor, check=True, capture_output=True)
                    key.write_bytes(subprocess.check_output(cmd + ["--export", fp]))
                    with self.assertRaisesRegex(ValueError, "pinned reviewed snapshot"):
                        b.signed_approval(d)
                    with patch.object(b, "SPI_KEYRING_SHA256", b.sha(key.read_bytes())):
                        with self.assertRaisesRegex(ValueError, "signature or signer"):
                            b.signed_approval(d)
                key.write_bytes(public_key)
                with patch.object(b, "TRUSTED_SPI_SIGNERS", ("0"*40,)):
                    with self.assertRaises(ValueError):
                        b.signed_approval(d)
            subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"], check=False)
        self.assertFalse(b.TRUSTED_SPI_SIGNERS)


if __name__ == "__main__":
    unittest.main()
