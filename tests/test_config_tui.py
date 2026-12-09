# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


c = load("config_tui", "desktop/config-tui.py")
w = load("setup_tui", "desktop/setup-tui.py")
i = load("installer", "scripts/install-fix04.py")


class Tests(unittest.TestCase):
    def test_sizes(self):
        for cols, rows in ((40, 12), (80, 24), (160, 50)):
            args = w.sized_args(("--menu", "Choose", "0", "0", "12", "0", "CLI"), (cols, rows))
            self.assertLess(int(args[2]), rows)
            self.assertLess(int(args[3]), cols)
            self.assertLess(int(args[4]), rows)
        with self.assertRaises(ValueError):
            w.sized_args(("--menu", "Choose", "0", "0", "12"), (30, 8))

    def test_ascii_and_locale(self):
        with patch.object(w, "compatible_term", return_value="xterm"), patch.object(w.subprocess, "run", return_value=Mock(returncode=0, stdout="1")) as run:
            w.Wizard().dialog("--menu", "Choose", "0", "0", "12")
            self.assertIn("--ascii-lines", run.call_args.args[0])
            self.assertEqual(run.call_args.kwargs["env"]["NCURSES_NO_UTF8_ACS"], "1")

    def test_compact_short_menu_and_long_list(self):
        def menu(n):
            return ["--menu", "Language", "0", "0", "12", *[x for j in range(n) for x in (str(j+1), "Choice")]]
        small = w.sized_args(menu(2), (160, 50))
        large = w.sized_args(menu(100), (160, 50))
        self.assertEqual(int(small[4]), 2)
        self.assertLessEqual(int(small[2]), 12)
        self.assertEqual(int(large[4]), 16)
        viewer = ["--textbox", "/tmp/file", "48", "100"]
        self.assertEqual(w.sized_args(viewer, (160, 50)), viewer)

    def test_one_based_selection(self):
        ui = w.Wizard()
        with patch.object(ui, "dialog", return_value="2") as dialog:
            self.assertEqual(ui.choose("Pick", [("en", "English"), ("ru", "Русский")], "ru"), "ru")
            self.assertEqual(dialog.call_args.args[1], "2")
            self.assertEqual(dialog.call_args.args[7], "1")
        self.assertEqual(w.checklist_values(["a", "b"], "1\n2\n"), ["a", "b"])
        with self.assertRaises(ValueError):
            w.checklist_values(["a"], "0")

    def test_term_fallback(self):
        w.compatible_term.cache_clear()
        with patch.object(w.subprocess, "run", side_effect=[Mock(returncode=1), Mock(returncode=0)]) as run:
            self.assertEqual(w.compatible_term("unknown-terminal"), "xterm-256color")
            self.assertEqual(run.call_args.args[0][-1], "xterm-256color")
        w.compatible_term.cache_clear()
        with patch.object(w.subprocess, "run", return_value=Mock(returncode=0)) as run:
            self.assertEqual(w.compatible_term("xterm", True), "linux")
            self.assertEqual(run.call_args.args[0][-1], "linux")
        w.compatible_term.cache_clear()

    def test_language_preference(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "language"
            self.assertIsNone(w.read_language(path))
            w.save_language(path, "ru")
            self.assertEqual(w.read_language(path), "ru")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            w.save_language(path, "en")
            self.assertEqual(w.read_language(path), "en")
            with self.assertRaises(ValueError):
                w.save_language(path, "other")

    def test_no_remote_console_changes(self):
        with patch.object(w.sys.stdin, "isatty", return_value=True), patch.object(w.sys.stderr, "isatty", return_value=True), patch.object(w.os, "ttyname", return_value="/dev/pts/2"), patch.object(w.subprocess, "run") as run:
            w.prepare_console()
            run.assert_not_called()

    def test_cancel_and_fixed_commands(self):
        center = c.Center(w, Mock(), Mock())
        with patch.object(center.ui, "confirm", return_value=False), patch.object(c.subprocess, "run") as run:
            for action in c.WRITE:
                center.write(action)
            run.assert_not_called()
        self.assertEqual(c.WRITE["upgrade"], ("pacman", "-Syu"))
        self.assertEqual(c.READ["migration"], ("opiarch-install", "plan"))
        self.assertNotIn("migrate", [x for command in c.WRITE.values() for x in command])
        with self.assertRaises(ValueError):
            center.dispatch("arbitrary")
    
    def test_spi_tui_disabled_before_command(self):
        center = c.Center(w, Mock(), Mock())
        with patch.object(center.ui, "message") as message, patch.object(c.subprocess, "run") as run:
            center.spi_transaction({"write_policy_configured": False}, "mtd0")
            message.assert_called_once()
            run.assert_not_called()
        self.assertNotIn("spi-write", c.WRITE)

    def test_spi_tui_refuses_remote_before_collecting_approval(self):
        center = c.Center(w, Mock(), Mock())
        with (patch.object(c, "remote", return_value=True),
              patch.object(center.ui, "message") as message,
              patch.object(center.ui, "choose") as choose,
              patch.object(c.subprocess, "run") as run):
            center.spi_transaction({"write_policy_configured": True}, "mtd0")
        message.assert_called_once()
        choose.assert_not_called()
        run.assert_not_called()

    def test_parallel_preserves_signature_settings(self):
        original = "[options]\n#ParallelDownloads = 5\nSigLevel = Required DatabaseOptional\n[core]\nInclude = /etc/pacman.d/mirrorlist\n"
        self.assertEqual(c.parallel_config(original, 8), original.replace("#ParallelDownloads = 5", "ParallelDownloads = 8"))
        with self.assertRaises(ValueError):
            c.parallel_config(original, 0)

    def test_local_update_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in ("usr/lib/opiarch/firstboot-core.py", "usr/bin/opiarch-mirrors", "usr/bin/opiarch-config"):
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("original")
            backup = i.install(root, ROOT, True)
            self.assertTrue((root / "usr/lib/opiarch/config-tui.py").is_file())
            i.restore(root, backup)
            self.assertEqual((root / "usr/bin/opiarch-config").read_text(), "original")
            self.assertFalse((root / "usr/lib/opiarch/config-tui.py").exists())
            self.assertEqual((root / "usr/bin/opiarch-mirrors").read_text(), "original")
    
    def test_symlink_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "usr").symlink_to("/usr")
            with self.assertRaises(ValueError):
                i.checked(root, "usr/bin/opiarch-config")


if __name__ == "__main__":
    unittest.main()
