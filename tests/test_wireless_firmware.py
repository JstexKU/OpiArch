# SPDX-License-Identifier: GPL-3.0-only
from contextlib import contextmanager, nullcontext
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
from management import packages, registry, snapshots, wireless as w
from management.core import Error


class Firmware(unittest.TestCase):
    def setUp(self):
        self.fixture = tempfile.TemporaryDirectory()
        self.addCleanup(self.fixture.cleanup)
        self.directory = Path(self.fixture.name)
        self.payload = {w.FIRMWARE + "synthetic.bin": b"synthetic test data only"}
        self.manifest = self.directory / "confirmed.sha256"
        self.manifest.write_text(hashlib.sha256(next(iter(self.payload.values()))).hexdigest() + "  synthetic.bin\n")
        patches = (
            patch.object(w, "MANIFEST", self.manifest),
            patch.object(w, "compatible", return_value=True),
            patch.object(w, "installed", return_value=None),
        )
        for stub in patches:
            stub.start()
            self.addCleanup(stub.stop)

    def archive(self, *, extra=(), arch="any"):
        contents = self.payload | {".PKGINFO": (
            "pkgname = opiarch-firmware-ap6256\npkgver = 0.1.test-1\n" +
            f"arch = {arch}\ndepend = wireless-regdb\nconflict = ap6256-firmware\n").encode()}
        payload = io.BytesIO()
        with tarfile.open(fileobj=payload, mode="w") as archive:
            for name, data in (*contents.items(), *extra):
                item = tarfile.TarInfo(name)
                item.size = len(data)
                archive.addfile(item, io.BytesIO(data))
        return subprocess.check_output(["zstd", "-q", "-c"], input=payload.getvalue())

    def test_kernel_report_counts_errors_without_identifiers(self):
        journal = ("brcmfmac: loading firmware failed for fixture-ssid\n"
                   "Bluetooth: hci0: timeout, fixture-address\n"
                   "Bluetooth: hci0: initialized\n"
                   "unrelated: failed")
        self.assertEqual(w.initialization_errors(journal), {"wlan": 1, "bluetooth": 1})
        self.assertEqual(w.initialization_errors(None), {"wlan": None, "bluetooth": None})

    def test_exact_package_only(self):
        self.assertEqual(w.package_files(self.archive()), "0.1.test-1")
        for bad in (self.archive(arch="x86_64"), self.archive(extra=((".INSTALL", b"script"),)),
                    self.archive(extra=tuple(self.payload.items()))):
            with self.assertRaises(Error):
                w.package_files(bad)
        self.payload[next(iter(self.payload))] = b"changed hash"
        with self.assertRaises(Error):
            w.package_files(self.archive())

    def test_wireless_plan_binds_signature_and_caller_reads_paths(self):
        path = self.directory / "firmware.pkg.tar.zst"
        path.write_bytes(self.archive())
        signature = path.with_suffix(".zst.sig")
        signature.write_bytes(b"fixture")
        plan = registry.dispatch("wireless", "plan", {"action": "install", "path": str(path)})
        signature.write_bytes(b"changed")
        updated = registry.dispatch("wireless", "plan", {"action": "install", "path": str(path)})
        self.assertNotEqual(plan["plan_token"], updated["plan_token"])

        def authorize(argv, *, input_stream):
            self.assertEqual(argv, ["/usr/bin/pkexec", w.HELPER, "install", updated["plan_token"]])
            self.assertNotIn(str(path), argv)
            self.assertEqual(int.from_bytes(input_stream.read(4), "big"), path.stat().st_size)
            self.assertEqual(input_stream.read(), path.read_bytes() + b"changed")
            raise Error("CANCELLED")

        with patch.object(packages, "authorize", side_effect=authorize):
            with self.assertRaisesRegex(Error, "CANCELLED"):
                registry.dispatch("wireless", "apply", {"action": "install", "path": str(path),
                                                         "token": updated["plan_token"], "polkit": True})
        with patch.object(w, "compatible", return_value=False), self.assertRaises(Error):
            w.review("install", path.read_bytes(), signature.read_bytes())

    def test_apply_uses_checkpoint_and_offline_required_signatures(self):
        archive = self.archive()
        token = w.review("install", archive, b"signature")["plan_token"]
        events = []

        @contextmanager
        def checkpoint(reason, *, already_locked):
            self.assertEqual(reason, "before_packages")
            self.assertTrue(already_locked)
            audit = {}
            events.append(audit)
            yield audit

        def pacman(*argv, **_):
            config = Path(argv[2]).read_text()
            self.assertIn("LocalFileSigLevel = Required TrustedOnly", config)
            self.assertIn("-U", argv)
            self.assertEqual(Path(argv[-1]).read_bytes(), archive)
            self.assertEqual(Path(argv[-1] + ".sig").read_bytes(), b"signature")

        with patch.object(snapshots, "STATE", self.directory), patch.object(snapshots, "lock", return_value=nullcontext()), \
             patch.object(snapshots, "checkpoint", side_effect=checkpoint), patch.object(packages, "policy"), \
             patch.object(packages, "preflight"), patch.object(packages, "inventory", return_value={}), \
             patch.object(w, "verify_signature"), patch.object(packages, "capture", side_effect=pacman), \
             patch.object(w, "installed", side_effect=[None, "0.1.test-1"]), \
             patch.object(w.devices, "ap6256_firmware", return_value={"radio": "verified"}):
            result = w.apply("install", token, archive, b"signature")
        self.assertEqual(result["installed_version"], "0.1.test-1")
        self.assertEqual(events, [{"status": "completed"}])

    def test_detached_signature_uses_trusted_key_and_detects_tampering(self):
        keyring = self.directory / "gnupg"
        keyring.mkdir(mode=0o700)
        gpg = ["gpg", "--homedir", str(keyring), "--batch", "--pinentry-mode", "loopback", "--passphrase", ""]
        subprocess.run(gpg + ["--quick-generate-key", "Wireless fixture <wireless@fixture.invalid>", "ed25519",
                              "sign", "1d"], capture_output=True, check=True)
        try:
            path = self.directory / "firmware.pkg.tar.zst"
            path.write_bytes(self.archive())
            sig = path.with_suffix(".zst.sig")
            subprocess.run(gpg + ["--detach-sign", str(path)], capture_output=True, check=True)
            with patch.object(packages, "capture", return_value=str(keyring)):
                w.verify_signature(path, sig)
                path.write_bytes(b"changed")
                with self.assertRaises(Error):
                    w.verify_signature(path, sig)
        finally:
            subprocess.run(["gpgconf", "--homedir", str(keyring), "--kill", "all"], capture_output=True)


if __name__ == "__main__":
    unittest.main()
