# SPDX-License-Identifier: GPL-3.0-only
"""Real GTK widget smoke under Xvfb; fake backend, never authorizes or installs."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from gi.repository import GLib

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("control", ROOT / "desktop/opiarch-control-center.py")
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)


class GtkSmoke(unittest.TestCase):
    def test_bilingual_ui_and_confirmation(self):
        tr = ui.translator("ru_RU.UTF-8")
        self.assertEqual(tr("Environment"), "Окружение")
        self.assertEqual(ui.translator("en_US.UTF-8")("Environment"), "Environment")
        self.assertEqual(ui.error_message("", tr, 126), tr("Authorization cancelled or denied."))
        self.assertEqual(ui.error_message("less than 2 GiB free", tr), tr("At least 2 GiB of free space is required for installation."))
        fake = {"status": {"profile": "phosh", "groups": []},
                "presets": {"tablet": {"profile": "phosh", "groups": ["touch"]}},
                "inventory": {"board": "Orange Pi", "kernel": "test", "architecture": "aarch64",
                              "root": {"filesystem": "btrfs", "free_bytes": 4 * 1024**3}},
                "plan": {"profile": "phosh", "packages": ["phosh", "fish"], "missing_packages": ["fish"]}}
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "packages.json"
            manifest.write_text(json.dumps({"groups": {"console": ["fish"], "touch": ["squeekboard"]}}))
            # One application registration per process. GApplication keeps
            # its D-Bus object exported until process shutdown.
            lang = os.environ.get("OPIARCH_TEST_LANGUAGE", "en")
            self.assertIn(lang, ("en", "ru"))
            print(f"Testing GTK interface: {lang}", flush=True)
            app = ui.App(lang)
            app.set_flags(ui.Gio.ApplicationFlags.NON_UNIQUE)
            self.assertTrue(app.register(None))
            with patch.object(ui, "Path", return_value=manifest), \
                 patch.object(app, "query", side_effect=lambda args, cb: cb(fake[args[0]], "")), \
                 patch.object(app, "authorized_apply") as apply:
                app.activate()
                while GLib.MainContext.default().pending():
                    GLib.MainContext.default().iteration(False)
                self.assertEqual(app.window.get_title(), ui.translator(lang)("OpiArch Control Center"))
                self.assertEqual(app.choice.get_selected(), 1)
                self.assertEqual(app.stack.get_pages().get_n_items(), 2)
                app.window.set_default_size(360, 600)
                app.plan(False)
                self.assertIn("fish", app.summary.get_text())
                self.assertFalse(app.busy)
                app.plan(True)
                self.assertTrue(app.busy)
                app.confirmation.response("cancel")
                apply.assert_not_called()
                self.assertFalse(app.busy)
                app.plan(True)
                app.confirmation.response("apply")
                apply.assert_called_once_with(["--profile", "phosh"], True)
                app.set_busy(False)
                fake["plan"]["missing_packages"] = []
                apply.reset_mock()
                app.plan(True)
                app.confirmation.response("apply")
                apply.assert_called_once_with(["--profile", "phosh"], False)
                fake["plan"]["missing_packages"] = ["fish"]
                app.set_busy(False)
                app.window.set_default_size(900, 700)
                app.stack.set_visible_child_name("system")
                self.assertIsNotNone(app.system_info.get_first_child())
                app.window.destroy()
            app.quit()


if __name__ == "__main__":
    unittest.main()
