# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import pathlib
import tempfile
import unittest
from unittest.mock import patch, Mock

root = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("firstboot", root / "config/opiarch-firstboot.py")
fb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fb)


class FirstBootTests(unittest.TestCase):
    def test_validation(self):
        for value in ("root", "alarm", "a;id", "-a", "foo:bar", "a/b"):
            with self.assertRaises(ValueError):
                fb.username(value)
        self.assertEqual(fb.username("andrew"), "andrew")
        for value in ("foo.bar", "-foo", "a;id", "a\nb"):
            with self.assertRaises(ValueError):
                fb.hostname(value)
        self.assertEqual(fb.hostname("OpiArch"), "opiarch")

    def test_password_policy(self):
        for secret in ("", "123", "a:bcd", "abcd\n", "abcd\r", "abcd\x00", "opiarch"):
            with self.assertRaises(ValueError):
                fb.validate_password(secret)
        fb.validate_password("1234")
        fb.validate_password("unique-long-password")

    def test_timezone_offsets(self):
        for source, expected in (("UTC+3", "Etc/GMT-3"), ("UTC-5", "Etc/GMT+5"),
                                 ("UTC+0", "UTC"), ("UTC+14", "Etc/GMT-14"),
                                 ("Europe/Moscow", "Europe/Moscow")):
            self.assertEqual(fb.normalize_timezone(source), expected)
        for source in ("UTC+15", "UTC-13"):
            with self.assertRaises(ValueError):
                fb.normalize_timezone(source)

    def test_ssh_modes(self):
        bootstrap = fb.ssh_config(True)
        self.assertIn("ForceCommand /usr/bin/opiarch-firstboot ssh", bootstrap)
        self.assertIn("DisableForwarding yes", bootstrap)
        self.assertNotIn("Subsystem", bootstrap)
        self.assertNotIn("Include", bootstrap)
        self.assertIn("PermitRootLogin no", fb.ssh_config(False))

    def test_atomic(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "state"
            fb.atomic(p, "one")
            fb.atomic(p, "two")
            self.assertEqual(p.read_text(), "two")
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)

    def test_keyring_initialized_offline_and_retryable(self):
        with tempfile.TemporaryDirectory() as d:
            state = pathlib.Path(d)
            keyring = state / "gnupg"
            keyring.mkdir()
            with patch.multiple(fb, STATE=state, PACMAN_KEYRING=keyring), patch.object(fb, "run") as run:
                run.side_effect = [None, RuntimeError("populate failed")]
                with self.assertRaises(RuntimeError):
                    fb.ensure_pacman_keyring()
                self.assertFalse((state / "pacman-keyring-ready").exists())
                run.side_effect = None
                run.reset_mock()
                fb.ensure_pacman_keyring()
                self.assertEqual([x.args for x in run.call_args_list],
                                 [("pacman-key", "--init"), ("pacman-key", "--populate", "archlinuxarm")])
                self.assertTrue((state / "pacman-keyring-ready").is_file())
                for name in ("pubring.gpg", "trustdb.gpg"):
                    (keyring / name).touch()
                run.reset_mock()
                fb.ensure_pacman_keyring()
                run.assert_not_called()

    def test_console_font_preserves_keyboard_and_other_settings(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d)
            cfg = path / "vconsole.conf"
            cfg.write_text("KEYMAP=us\nFONT_MAP=custom\n")
            (path / "latarcyrheb-sun32.psfu.gz").touch()
            with patch.multiple(fb, VCONSOLE=cfg, CONSOLE_FONTS_DIR=path):
                self.assertEqual(fb.console_font_choices()[0][0], "latarcyrheb-sun32")
                fb.set_console_font("latarcyrheb-sun32")
                fb.update_vconsole({"KEYMAP": "ru"})
                self.assertEqual(fb.vconsole_value("FONT"), "latarcyrheb-sun32")
                self.assertEqual(fb.vconsole_value("KEYMAP"), "ru")
                self.assertIn("FONT_MAP=custom", cfg.read_text())
                with self.assertRaises(ValueError):
                    fb.set_console_font("../../arbitrary")

    def test_no_default_bootstrap_and_no_rearm(self):
        with tempfile.TemporaryDirectory() as d:
            state = pathlib.Path(d)
            admin = state / "admin"
            armed = state / "armed"
            complete = state / "complete"
            with patch.multiple(fb, STATE=state, ADMIN=admin, ARMED=armed,
                                COMPLETE=complete, BOOT=state), \
                 patch.object(fb, "run") as run, patch.object(fb, "configure_ssh") as cfg:
                fb.prepare()
                cfg.assert_called_with(False)
                self.assertFalse(armed.exists())
                marker = state / "opiarch-bootstrap.allow-shared"
                marker.write_text("I ACCEPT TRUSTED LAN ONLY")
                fb.prepare()
                cfg.assert_called_with(True)
                self.assertTrue(armed.exists())
                self.assertFalse(marker.exists())
                self.assertEqual(sum(c.args[0] == "chpasswd" for c in run.call_args_list), 1)
                marker.write_text("I ACCEPT TRUSTED LAN ONLY")
                fb.prepare()
                self.assertEqual(sum(c.args[0] == "chpasswd" for c in run.call_args_list), 1)
                admin.write_text("tester\n")
                fb.prepare()
                cfg.assert_called_with(False)
                self.assertIn(("usermod", "-p", "!", "root"), [c.args for c in run.call_args_list])

    def test_wrong_opt_in(self):
        with tempfile.TemporaryDirectory() as d:
            state = pathlib.Path(d)
            (state / "opiarch-bootstrap.allow-shared").write_text("yes")
            with patch.multiple(fb, STATE=state, ADMIN=state/"admin", ARMED=state/"armed",
                                COMPLETE=state/"complete", BOOT=state), \
                 patch.object(fb, "run"), patch.object(fb, "configure_ssh"):
                with self.assertRaises(ValueError):
                    fb.prepare()
                self.assertFalse((state/"armed").exists())


if __name__ == "__main__":
    unittest.main()
