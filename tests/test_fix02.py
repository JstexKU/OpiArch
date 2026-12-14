# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("entry", ROOT / "desktop/firstboot-entry.py")
entry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(entry)


class Fix02(unittest.TestCase):
    def test_local_continuation_rejects_changed_admin(self):
        base, desktop = Mock(), Mock()
        base.username.return_value = "tester"
        base.ADMIN.read_text.return_value = "other"
        from contextlib import nullcontext
        base.locked.return_value = nullcontext()
        with patch.object(entry.sys.stdin, "isatty", return_value=True), patch.object(entry.sys.stdout, "isatty", return_value=True):
            with self.assertRaisesRegex(ValueError, "administrator changed"):
                entry.configure(base, desktop, local_new_admin="tester")
        desktop.apply_locked.assert_not_called()

    def test_existing_account_does_not_continue(self):
        base, desktop = Mock(), Mock()
        base.create_admin.return_value = None
        with patch.object(entry.os, "geteuid", return_value=0), patch.object(entry.sys, "argv", ["firstboot", "console"]), patch.object(entry, "module", side_effect=[base, desktop]), patch.object(entry.sys.stdin, "isatty", return_value=True), patch.object(entry.sys.stdout, "isatty", return_value=True), patch.object(entry.os, "ttyname", return_value="/dev/tty1"), patch.object(entry, "configure") as configure:
            entry.main()
        configure.assert_not_called()

    def test_remote_console_rejected(self):
        base, desktop = Mock(), Mock()
        with patch.object(entry.os, "geteuid", return_value=0), patch.object(entry.sys, "argv", ["firstboot", "console"]), patch.object(entry, "module", side_effect=[base, desktop]), patch.object(entry.sys.stdin, "isatty", return_value=True), patch.object(entry.sys.stdout, "isatty", return_value=True), patch.object(entry.os, "ttyname", return_value="/dev/pts/0"):
            with self.assertRaises(SystemExit):
                entry.main()
        base.create_admin.assert_not_called()

    def test_settings_and_firmware_contract(self):
        packages = {"gnome-control-center", "phosh-mobile-settings"}
        for path, get in (("desktop/profiles.json", lambda d: d["phosh"]["packages"]), ("profiles/base/packages.json", lambda d: d["profiles"]["phosh"]["packages"])):
            self.assertTrue(packages <= set(get(json.loads((ROOT / path).read_text()))))
        self.assertTrue(packages <= set((ROOT / "profiles/touch/packages.txt").read_text().splitlines()))
        manifest = json.loads((ROOT / "firmware/ap6256-provenance.json").read_text())
        expected = {next(x["sha256"] for x in f["candidates"] if x["source"] == "armbian") + "  " + f["name"] for f in manifest["files"]}
        self.assertEqual(set((ROOT / "firmware/confirmed.sha256").read_text().splitlines()), expected)
        self.assertNotIn("http://de.mirror.archlinuxarm.org/", (ROOT / "overlays/base/etc/opiarch/mirrors").read_text())

    def test_icon_absolute_resource(self):
        icon = next(line[5:] for line in (ROOT / "desktop/org.opiarch.ControlCenter.desktop").read_text().splitlines() if line.startswith("Icon="))
        self.assertEqual(icon, "/usr/share/icons/hicolor/scalable/apps/org.opiarch.ControlCenter.svg")
        self.assertTrue((ROOT / "desktop" / Path(icon).name).is_file())


if __name__ == "__main__":
    unittest.main()
