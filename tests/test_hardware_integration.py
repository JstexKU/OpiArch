# SPDX-License-Identifier: GPL-3.0-only
import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import runpy
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import connectivity, display
from management.core import Error


class HardwareTests(unittest.TestCase):
    def test_map_active_output_by_identity_without_connector_dependency(self):
        monitor = ("DP-9", "Vendor", "Model", "123")
        disconnected = ("HDMI-A-1", "Other", "123", "4")
        state = (4, [(monitor, [], {}), (disconnected, [], {})],
                 [(0, 0, 1.0, 0, True, [monitor], {})], {})
        outputs = display.active_outputs(state)
        self.assertEqual(outputs, [{"connector": "DP-9", "identity": ["Vendor", "Model", "123"]}])
        self.assertEqual(display.proposed(outputs, "DP-9"), ["Vendor", "Model", "123"])
        with self.assertRaises(Error):
            display.proposed(outputs, "HDMI-A-1")
        with self.assertRaises(Error):
            display.proposed(outputs + [outputs[0] | {"connector": "DP-10"}], "DP-9")

    def test_monitor_reports_active_refresh_scale_and_orientation(self):
        monitor = ("HDMI-A-1", "MPI", "MPI7002", "")
        state = (4, [(monitor, [("mode", 1024, 600, 60.0, 1.0, [1.0, 2.0], {"is-current": True})], {})],
                 [(0, 0, 1.0, 1, True, [monitor], {})], {})
        row, = display.monitor_details(state)
        self.assertEqual((row["connector"], row["scale"], row["transform"]), ("HDMI-A-1", 1.0, 1))
        mode, = row["modes"]
        self.assertEqual((mode["width"], mode["height"], mode["refresh_hz"], mode["current"]),
                         (1024, 600, 60.0, True))

    def test_stale_touchscreen_plan_keeps_user_value(self):
        with patch.object(display, "plan", return_value={"plan_token": "0"*64}):
            with self.assertRaises(Error) as error:
                display.apply("1234:5678", "DP-9", "1"*64)
            self.assertEqual(error.exception.code, "STALE_PLAN")

    def test_identity_preserves_vendor_and_local_edit(self):
        m = runpy.run_path(str(ROOT / "branding/os-identity"))
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "etc").mkdir()
            (root / "usr/lib").mkdir(parents=True)
            data = b'NAME="Arch Linux ARM"\nID=archarm\nID_LIKE=arch\nBUILD_ID=rolling\n'
            vendor = root / "usr/lib/os-release"
            vendor.write_bytes(data)
            local = root / "etc/os-release"
            local.symlink_to("../usr/lib/os-release")
            m["apply"](root)
            self.assertEqual(vendor.read_bytes(), data)
            output = local.read_bytes()
            self.assertIn(b'NAME="OpiArch"\n', output)
            self.assertIn(b'ID=archarm\nID_LIKE=arch\n', output)
            m["apply"](root)
            self.assertEqual(local.read_bytes(), output)
            m["apply"](root, restore=True)
            self.assertTrue(local.is_symlink())
            m["apply"](root)
            local.write_bytes(output + b'ANSI_COLOR="0"\n')
            modified = local.read_bytes()
            m["apply"](root)
            m["apply"](root, restore=True)
            self.assertEqual(local.read_bytes(), modified)

    def test_phosh_overrides_are_scoped(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "usr").mkdir()
            subprocess.run(["bash", str(ROOT / "desktop/install-control-center.sh"),
                            work, "--frontend-only"], check=True)
            self.assertFalse((root / "usr/local/share/applications").exists())
            override = root / "usr/share/opiarch/phosh/applications/qv4l2.desktop"
            self.assertIn("Hidden=true", override.read_text())
            self.assertTrue((root / "usr/share/wayland-sessions/opiarch-phosh.desktop").is_file())
            self.assertIn("XDG_DATA_DIRS", (root / "usr/bin/opiarch-phosh-session").read_text())

    def test_libnm_uses_user_permissions_no_saved_secret_and_default_security(self):
        try:
            nm, glib = connectivity.bindings()
        except Error:
            if os.environ.get("OPIARCH_REQUIRE_DESKTOP_TESTS") == "1":
                self.fail("libnm required")
            self.skipTest("libnm unavailable")
        connection = connectivity.build_connection(nm, glib, b"FixtureSSID", "wpa-psk", "synthetic-pass")
        self.assertTrue(connection.verify())
        setting = connection.get_setting_wireless_security()
        self.assertEqual(setting.props.psk_flags, nm.SettingSecretFlags.NOT_SAVED)
        self.assertFalse(connection.get_setting_connection().props.autoconnect)
        self.assertEqual(connection.get_setting_connection().get_num_permissions(), 1)
        with self.assertRaises(Error):
            connectivity.build_connection(nm, glib, b"FixtureSSID", "wpa-psk", "short")
        with self.assertRaises(Error):
            connectivity.build_connection(nm, glib, b"FixtureSSID", "wep", "unused")

    def test_touch_profile_keeps_graphics_out_of_base(self):
        touch = (ROOT / "profiles/touch/packages.txt").read_text().splitlines()
        base = json.loads((ROOT / "profiles/base/packages.json").read_text())
        self.assertTrue({"nautilus", "mpv", "papers", "nm-connection-editor"} <= set(touch))
        self.assertFalse({"nautilus", "mpv", "papers", "nm-connection-editor", "vulkan-panfrost"} & set(base["required"]))
        self.assertIn("vulkan-panfrost", base["groups"]["hardware"])


class DialogPTY(unittest.TestCase):
    def test_reviews_are_visible_in_a_small_pty_and_default_to_no(self):
        if not shutil.which("dialog"):
            if os.environ.get("OPIARCH_REQUIRE_DESKTOP_TESTS") == "1":
                self.fail("dialog required")
            self.skipTest("dialog unavailable")
        for lang, first, second in (
            ("en", "Review settings", "Apply reviewed settings?"),
            ("ru", "Проверьте настройки", "Применить настройки?"),
        ):
            with self.subTest(lang=lang):
                master, slave = pty.openpty()
                fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 12, 42, 0, 0))
                code = (
                    "import sys; sys.path.insert(0, 'desktop'); import importlib.util;"
                    "s=importlib.util.spec_from_file_location('setup', 'desktop/setup-tui.py');"
                    "w=importlib.util.module_from_spec(s); s.loader.exec_module(w);"
                    "w.DIALOGRC='desktop/dialogrc'; wizard=w.Wizard(); wizard.ru=sys.argv[1]=='ru';"
                    "assert not wizard.confirm(('Review item with visible text\\n' * 12).strip());"
                    "print('NO_CHANGE')"
                )
                env = dict(os.environ, TERM="xterm", LC_ALL="C.UTF-8")
                with subprocess.Popen([sys.executable, "-c", code, lang], cwd=ROOT, env=env,
                                      stdin=slave, stdout=slave, stderr=slave) as child:
                    os.close(slave)
                    content = bytearray()
                    sent = 0
                    try:
                        deadline = time.monotonic() + 8
                        while time.monotonic() < deadline:
                            ready, _, _ = select.select([master], [], [], 0.3)
                            if not ready:
                                continue
                            try:
                                data = os.read(master, 8192)
                            except OSError as error:
                                if error.errno == errno.EIO:
                                    break
                                raise
                            content.extend(data)
                            for expected in [first, second][sent:sent + 1]:
                                if expected.encode() in content and (sent or b"Review item" in content):
                                    os.write(master, b"\r")
                                    sent += 1
                            if b"NO_CHANGE" in content:
                                break
                        self.assertEqual(sent, 2, bytes(content[-850:]))
                        self.assertIn(b"NO_CHANGE", content, bytes(content[-850:]))
                        self.assertEqual(child.wait(timeout=2), 0)
                    finally:
                        if child.poll() is None:
                            child.kill()
                        os.close(master)


if __name__ == "__main__":
    unittest.main()
