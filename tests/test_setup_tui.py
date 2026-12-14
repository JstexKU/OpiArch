# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wizard", ROOT / "desktop/setup-tui.py")
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)


class WizardTests(unittest.TestCase):
    def test_installed_choices(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "locale.gen").write_text("#en_US.UTF-8 UTF-8\nru_RU.UTF-8 UTF-8\n#xx_XX ISO-8859-1\n")
            self.assertEqual(w.locale_choices(p / "locale.gen"), ["en_US.UTF-8", "ru_RU.UTF-8"])
            (p / "us.map.gz").touch()
            (p / "ru.map.zst").touch()
            (p / "bad.txt").touch()
            self.assertEqual(w.keymap_choices(p), ["ru", "us"])

    def test_search_full_catalog(self):
        wizard = w.Wizard()
        with patch.object(wizard, "choose", side_effect=[None, "Europe/Berlin"]) as choose, patch.object(wizard, "dialog", return_value="berlin"):
            self.assertEqual(wizard.search("Zone", ["UTC", "Europe/Berlin"], ["UTC"], "UTC"), "Europe/Berlin")
            self.assertEqual(choose.call_args.args[1], [("Europe/Berlin", "Europe/Berlin")])

    def test_cancel_and_password_output(self):
        wizard = w.Wizard()
        with patch.object(w, "compatible_term", return_value="xterm"), patch.object(w.subprocess, "run", return_value=Mock(returncode=1, stdout="")):
            with self.assertRaises(w.Back):
                wizard.dialog("--menu", "Test", "0", "0", "4")
        with patch.object(w, "compatible_term", return_value="xterm"), patch.object(w.subprocess, "run", return_value=Mock(returncode=0, stdout=" secret ")) as run:
            self.assertEqual(wizard.ask_password(Mock(), True), " secret ")
            self.assertNotIn(" secret ", run.call_args.args[0])

    def test_nmcli_escape_and_network_password(self):
        self.assertEqual(w.split_nmcli(r"My\:SSID:WPA2:75"), ["My:SSID", "WPA2", "75"])
        wizard = w.Wizard()
        with patch.object(w, "nmcli_rows", return_value=[["wlan0", "wifi"]]), patch.object(w.subprocess, "run") as run:
            wizard.apply_network({"kind": "wifi:wlan0", "ssid": "My:SSID"})
            self.assertEqual(run.call_args.args[0], ["/usr/bin/nmcli", "--ask", "device", "wifi", "connect", "My:SSID", "ifname", "wlan0"])
            with self.assertRaises(ValueError):
                wizard.apply_network({"kind": "wifi:wlan0", "ssid": "--help"})

    def test_cancel_account_does_not_create(self):
        wizard = w.Wizard()
        base = Mock()
        with patch.object(wizard, "language", side_effect=w.Back):
            self.assertIsNone(wizard.create_admin(base))
        base.create_admin.assert_not_called()

    def test_offline_keeps_network(self):
        with patch.object(w.subprocess, "run") as run:
            w.Wizard().apply_network({"kind": "keep"})
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
