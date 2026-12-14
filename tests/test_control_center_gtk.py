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
            if os.environ.get("OPIARCH_TEST_MANAGEMENT") == "1":
                from management.registry import MODULES
                app.has_management = True
                fake["modules"] = {"modules": [module.metadata() for module in MODULES.values()]}
                fake["backup"] = {"available": True, "configured": True, "scheduled": False,
                                  "last_success": "2026-01-01T10:00:00+00:00"}
                fake["performance"] = {"cpu_usage_percent": 25, "load_average": [0.1]}
                fake["diagnostics"] = {"redacted": True}
                fake["appearance"] = {"wallpapers": {}, "touchscreens": [], "outputs": [],
                                      "capabilities": {"connection_editor": {"available": True}}}
                fake["network"] = {"interfaces": [], "capabilities": {"connection_editor": {"available": True}}}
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
                self.assertEqual(app.stack.get_pages().get_n_items(), 13 if app.has_management else 2)
                app.window.set_default_size(360, 600)
                app.plan(False)
                self.assertIn("fish", app.summary.get_text())
                self.assertFalse(app.busy)
                app.plan(True)
                self.assertTrue(app.busy)
                scroll = app.confirmation.get_extra_child()
                self.assertIsInstance(scroll, ui.Gtk.ScrolledWindow)
                self.assertLessEqual(scroll.get_max_content_height(), 320)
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
                if app.has_management:
                    row = app.navigation.get_first_child()
                    while row and row.module != "bootloader":
                        row = row.get_next_sibling()
                    self.assertIsNotNone(row)
                    self.assertIn("spi nor", row.term)
                    self.assertIn("прошивка", row.term)
                    app.stack.set_visible_child_name("performance")
                    self.assertIsNotNone(app.timer)
                    self.assertIsNotNone(app.pages["performance"].get_first_child())
                    self.assertEqual(len(app.performance_view), 6)
                    self.assertEqual(app.performance_view["Processor"][2][-1], 25)
                    for module in ("appearance", "network"):
                        app.stack.set_visible_child_name(module)
                        first = app.pages[module].get_first_child()
                        self.assertIsNotNone(first.get_next_sibling())
                    for width, height in ((960, 540), (1024, 600)):
                        app.window.set_default_size(width, height)
                        app.stack.set_visible_child_name("backup")
                        self.assertIsNotNone(app.pages["backup"].get_first_child())
                    app.stack.set_visible_child_name("diagnostics")
                    self.assertIsNone(app.timer)
                    self.assertIsNotNone(app.pages["diagnostics"].get_first_child())
                app.window.destroy()
            app.quit()


if __name__ == "__main__":
    unittest.main()
