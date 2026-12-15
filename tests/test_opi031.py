# SPDX-License-Identifier: GPL-3.0-only
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
import base64
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import packages, violet, wireless
from management.core import Error

spec = spec_from_loader("firstboot031", SourceFileLoader("firstboot031", str(ROOT / "config/opiarch-firstboot.py")))
boot = module_from_spec(spec)
spec.loader.exec_module(boot)


class Contracts(unittest.TestCase):
    def test_bootstrap_key_restricts_root_and_accepts_no_options(self):
        blob = base64.b64encode(b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20" + b"a" * 32).decode()
        self.assertEqual(boot.bootstrap_key("ssh-ed25519 " + blob + " comment"), "ssh-ed25519 " + blob + "\n")
        for invalid in ("command=\"evil\" ssh-ed25519 " + blob, "ssh-ed25519 " + "A" * 68):
            with self.assertRaises(ValueError):
                boot.bootstrap_key(invalid)
        config = boot.ssh_config(True, key_only=True)
        self.assertIn("PermitRootLogin prohibit-password", config)
        self.assertIn("ForceCommand /usr/bin/opiarch-firstboot ssh", config)
        self.assertIn("PermitRootLogin no", boot.ssh_config(False))

    def test_violet_round_trip_preserves_user_bytes(self):
        with tempfile.TemporaryDirectory() as work, patch.object(violet, "ASSETS", ROOT / "config/violet"):
            config = Path(work)
            original = config / "starship.toml"
            original.write_bytes(b"old settings\n")
            violet.apply(config / "opiarch", "install-starship")
            self.assertIn(b"#b89cdb", original.read_bytes())
            violet.apply(config / "opiarch", "restore-starship")
            self.assertEqual(original.read_bytes(), b"old settings\n")
            violet.apply(config / "opiarch", "install-starship")
            original.write_bytes(b"edited")
            with self.assertRaises(Error):
                violet.apply(config / "opiarch", "restore-starship")
            self.assertEqual(original.read_bytes(), b"edited")

    def test_catalog_lists_configured_packages_without_claiming_trust(self):
        output = "core linux-firmware-broadcom 1\nprivate opiarch-firmware-ap6256 2\nother opiarch-firmware-ap6256 99\n"
        with patch.object(packages, "policy"), patch.object(packages, "inventory", return_value={}), \
             patch.object(packages, "capture", side_effect=["core private", output]):
            catalog = wireless.repository_catalog()
        self.assertEqual([item["version"] for item in catalog["candidates"]], ["1", "2"])
        self.assertTrue(all(not row["archive_verified"] and not row["compatible_confirmed"] for row in catalog["candidates"]))


    def test_repository_import_rejects_non_https_and_wrong_package(self):
        for url in ("http://example.test/opiarch-firmware-ap6256-1-any.pkg.tar.zst",
                    "https://example.test/linux-firmware-broadcom-1-any.pkg.tar.zst",
                    "https://person@example.test/opiarch-firmware-ap6256-1-any.pkg.tar.zst"):
            with patch.object(packages, "policy"), patch.object(packages, "capture", side_effect=["private", url]):
                with self.assertRaises(Error):
                    wireless.repository_archive("private")


if __name__ == "__main__":
    unittest.main()
