# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


audit = load("audit", "security/audit-image.py")
evidence = load("evidence", "installer/alpha-evidence.py")
final = load("final", "installer/finalize-alpha-packages.py")


class PolicyTests(unittest.TestCase):
    def test_kernel_policy(self):
        names = {"linux-opiarch", "opiarch-kernel-hooks", "uboot-opiarch", "openssh", "networkmanager"}
        for policy in ("engineering", "official-alpha"):
            self.assertEqual(audit.kernel_package_findings(names, policy), [])
            self.assertIn("MANDATORY_PACKAGE_MISSING", audit.kernel_package_findings(names - {"linux-opiarch"}, policy))
        self.assertEqual(audit.kernel_package_findings(names | {"linux-aarch64"}, "engineering"), [])
        self.assertIn("FORBIDDEN_STOCK_KERNEL", audit.kernel_package_findings(names | {"linux-aarch64"}, "official-alpha"))

    def test_freeze_and_catalog(self):
        freeze = json.loads((ROOT / "installer/alpha-freeze.json").read_text())
        catalog = json.loads((ROOT / "release/alpha-catalog.json").read_text())["packages"]
        for variant in ("base", "touch"):
            inventory = {name: {"version": version} for name, version in freeze["packages"].items()
                         if variant in catalog[name]["variants"]}
            self.assertEqual(inventory["opiarch-management"]["version"], "0.1.0-18")
            evidence.verify_inventory(inventory, variant, freeze, catalog, "official-alpha")
            old = inventory | {"linux-aarch64": {"version": "7.3.8-1"}}
            evidence.verify_inventory(old, variant, freeze, catalog, "engineering")
            with self.assertRaisesRegex(ValueError, "Historical kernel"):
                evidence.verify_inventory(old, variant, freeze, catalog, "official-alpha")
            with self.assertRaisesRegex(ValueError, "differs from freeze"):
                evidence.verify_inventory(inventory | {"opiarch-management": {"version": "0.1.0-16"}},
                                          variant, freeze, catalog, "official-alpha")

    def test_final_delta(self):
        before = {"linux-aarch64": "7.3.8-1", "linux-opiarch": "7.3.8-2",
                  "libfdk-aac": "old", "wget": "old", "libpipewire": "old",
                  "libnewt": "0.52.25-2", "libxml2": "2.15.4-1", "other": "1"}
        selected, after = final.expected_inventory(before, "base")
        self.assertEqual(selected, {"wget", "libpipewire", "libnewt"})
        self.assertEqual(after, {"linux-opiarch": "7.3.8-2", "wget": "1.25.0-6.1",
                                 "libpipewire": "1:1.6.12-1.1", "libnewt": "0.52.25-2.1",
                                 "libxml2": "2.15.4-1", "other": "1"})
        touch = before | {n: "old" for n in final.VERSIONS if n not in before}
        selected, after = final.expected_inventory(touch, "touch")
        self.assertEqual(selected, set(final.VERSIONS))
        self.assertEqual(after, {"linux-opiarch": "7.3.8-2", "libxml2": "2.15.4-1", "other": "1"} | final.VERSIONS)
        with self.assertRaises(ValueError):
            final.expected_inventory({}, "base")
        with self.assertRaises(ValueError):
            final.expected_inventory(touch, "base")
        with self.assertRaises(ValueError):
            final.expected_inventory(before | {"libxml2": "unknown"}, "base")


if __name__ == "__main__":
    unittest.main()
