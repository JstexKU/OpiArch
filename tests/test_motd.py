# SPDX-License-Identifier: GPL-3.0-only
from datetime import datetime, timezone
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location("branding_motd", ROOT / "branding/motd.py")
motd = module_from_spec(spec)
sys.modules[spec.name] = motd
spec.loader.exec_module(motd)


class Greeting(unittest.TestCase):
    def test_interactive_scope(self):
        for terminal, env, root, tty, expected in (
            ("/dev/tty1", {}, False, True, True),
            ("/dev/pts/3", {"SSH_CONNECTION": "yes", "SSH_TTY": "/dev/pts/3"}, False, True, True),
            ("/dev/pts/3", {"SSH_CONNECTION": "yes", "SSH_TTY": "/dev/pts/3", "SSH_ORIGINAL_COMMAND": "rsync"}, False, True, False),
            ("/dev/pts/3", {"SSH_CONNECTION": "yes"}, False, False, False),
            ("/dev/pts/3", {}, False, True, False),
            ("/dev/tty2", {}, True, True, False),
        ):
            with self.subTest(env=env, root=root, tty=tty), patch.dict(motd.os.environ, env, clear=True), \
                 patch.object(motd.os, "geteuid", return_value=0 if root else 1000), \
                 patch.object(motd.os, "ttyname", return_value=terminal), \
                 patch.object(motd.sys.stdin, "isatty", return_value=tty), \
                 patch.object(motd.sys.stdout, "isatty", return_value=tty):
                self.assertEqual(motd.session(), expected)

    def test_noninteractive_login_profile_is_silent(self):
        for arguments in (["bash", "-lc"], ["bash", "-c"]):
            result = subprocess.run([*arguments, 'source "$1"; printf protocol', "bash",
                                     str(ROOT / "branding/profile.sh")], capture_output=True, check=True, text=True)
            self.assertEqual((result.stdout, result.stderr), ("protocol", ""))

    def test_preferences_legacy_opt_out_and_inherit(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            default = folder / "system"
            with patch.object(motd, "SYSTEM", default):
                self.assertEqual(motd.settings(folder), {"system": "compact", "user": "inherit"})
                default.write_text("expanded")
                (folder / "quiet-login").touch()
                self.assertEqual(motd.settings(folder), {"system": "expanded", "user": "off"})
                (folder / "greeting").write_text("inherit")
                self.assertEqual(motd.settings(folder), {"system": "expanded", "user": "inherit"})

    def test_cache_age_and_failed_refresh(self):
        with tempfile.TemporaryDirectory() as work, patch.dict(motd.os.environ, {"XDG_STATE_HOME": work}):
            root = Path(work) / "opiarch"
            root.mkdir()
            (root / "update-check.json").write_text(json.dumps({"checked_at": "2026-12-15T00:00:00+00:00", "count": 0}))
            self.assertEqual(motd.updates(datetime(2026, 12, 15, 1, tzinfo=timezone.utc)), (0, False))
            self.assertEqual(motd.updates(datetime(2026, 12, 16, 1, tzinfo=timezone.utc)), (0, True))
            (root / "update-check-error.json").write_text(json.dumps({"checked_at": "2026-12-15T00:10:00+00:00"}))
            self.assertEqual(motd.updates(datetime(2026, 12, 15, 1, tzinfo=timezone.utc)), (0, True))

    def test_monochrome_unknown_and_no_hardware_identifiers(self):
        data = {"version": "0.1.0", "stage": "Alpha", "board": "Orange Pi\033[31m", "arch": "aarch64",
                "kernel": "linux", "uboot": "2026.01", "uptime": 300, "load": (0.25, 0.1, 0.1),
                "temp": None, "mem": 55, "disk": 12, "media": ("microSD", None), "addresses": None,
                "wifi": True, "bluetooth": None, "rtc": None, "ntp": False, "failed": 1,
                "snapshots": None, "updates": (2, True), "reboot": None, "serial": "MUST-NOT-PRINT"}
        out = motd.render(data, ru=True)
        self.assertIn("устарело", out)
        self.assertIn("недоступно", out)
        self.assertNotIn("\033", out)
        self.assertNotIn("MUST-NOT-PRINT", out)
        self.assertIn("\033[31m", motd.render(data, color=True))

    def test_terminfo_without_colors(self):
        with patch.dict(motd.os.environ, {"TERM": "vt100"}, clear=True), \
             patch.object(motd.curses, "setupterm"), patch.object(motd.curses, "tigetnum", return_value=-1):
            self.assertFalse(motd.supports_color())

    def test_fastfetch_and_motd_exclusive(self):
        with patch.object(sys, "argv", ["opiarch-motd", "--login"]), patch.object(motd, "session", return_value=True), \
             patch.object(motd, "settings", return_value={"system": "compact", "user": "fastfetch"}), \
             patch.object(motd, "supports_color", return_value=True), \
             patch.object(motd.Path, "is_file", return_value=True), patch.object(motd.subprocess, "run") as command, \
             patch.object(motd, "collect") as collect:
            motd.main()
        command.assert_called_once()
        collect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
