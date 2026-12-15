# SPDX-License-Identifier: GPL-3.0-only
from contextlib import contextmanager, nullcontext
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import os
import stat

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import devices, edid, monitor_config as monitors, rtc, snapshots
from management.core import Error


class HardwareLifecycle(unittest.TestCase):
    def test_rtc_skips_only_automatic_lock_contention(self):
        with tempfile.TemporaryDirectory() as work, \
                patch.object(snapshots, "STATE", Path(work)), \
                patch.object(snapshots, "trusted"), \
                patch.object(rtc.os, "geteuid", return_value=0), \
                patch.object(rtc, "find_rtc") as hardware, \
                patch.object(rtc, "tool") as command, snapshots.lock():
            self.assertEqual(rtc.sync(automatic=True), {"verified": False, "reason": "BUSY"})
            with self.assertRaises(Error) as error:
                rtc.sync()
            self.assertEqual(error.exception.code, "BUSY")
            hardware.assert_not_called()
            command.assert_not_called()

    def test_rtc_automatic_propagates_lock_authorization_failure(self):
        with patch.object(rtc.os, "geteuid", return_value=0), \
                patch.object(snapshots, "lock", side_effect=Error("NOT_AUTHORIZED")):
            with self.assertRaises(Error) as error:
                rtc.sync(automatic=True)
            self.assertEqual(error.exception.code, "NOT_AUTHORIZED")

    def test_rtc_identifies_platform_driver_and_bound_character_device(self):
        for kernel_name, driver, devnum, expected in (
                ("rk808-rtc rk808-rtc.5.auto", rtc.DRIVER, "254:7", True),
                ("rk808-rtc", rtc.DRIVER, "254:7", True),
                ("not-rk808-rtc", rtc.DRIVER, "254:7", False),
                ("rk808-rtc", Path("/sys/bus/platform/drivers/other"), "254:7", False),
                ("rk808-rtc", rtc.DRIVER, "254:8", False)):
            with self.subTest(name=kernel_name, driver=driver, devnum=devnum), \
                    patch.object(Path, "glob", return_value=[rtc.RTC_CLASS / "rtc7"]), \
                    patch.object(Path, "resolve", return_value=driver), \
                    patch.object(Path, "lstat", return_value=Mock(st_mode=stat.S_IFCHR, st_rdev=os.makedev(254, 7))), \
                    patch.object(rtc, "text", side_effect=lambda p: kernel_name if p.name == "name" else devnum):
                self.assertEqual(bool(rtc.find_rtc()), expected)

    def test_rtc_never_writes_without_sync_or_when_time_regressed(self):
        for state, floor, reason in (
                ({"NTPSynchronized": "no", "LocalRTC": "no"}, 0, "RTC_UNSYNCED"),
                ({"NTPSynchronized": "yes", "LocalRTC": "yes"}, 0, "RTC_UNSYNCED"),
                ({"NTPSynchronized": "yes", "LocalRTC": "no"}, 1_900_000_000, "RTC_TIME")):
            with self.subTest(reason=reason), patch.object(snapshots, "lock", side_effect=nullcontext), \
                 patch.object(rtc.os, "geteuid", return_value=0), patch.object(rtc, "find_rtc", return_value=(Path("/sys/rtc-fixture"), Path("/dev/rtc7"))), patch.object(rtc, "reading", return_value=1), \
                 patch.object(rtc, "clock_source", return_value=state), patch.object(rtc, "saved_epoch", return_value=floor), \
                 patch.object(rtc.time, "time", return_value=1_800_000_000), patch.object(rtc, "tool") as command:
                with self.assertRaises(Error) as error:
                    rtc.sync()
                self.assertEqual(error.exception.reason, reason)
                command.assert_not_called()

    def test_clock_floor_and_fresh_ntp_marker(self):
        with patch.object(rtc.os, "geteuid", return_value=0), \
                patch.object(rtc, "saved_epoch", return_value=1_800_000_000), \
                patch.object(rtc.time, "time", side_effect=[1_500_000_000, 1_800_000_000]), \
                patch.object(rtc.time, "clock_settime") as set_time:
            self.assertTrue(rtc.restore_floor())
            self.assertFalse(rtc.restore_floor())
            set_time.assert_called_once_with(rtc.time.CLOCK_REALTIME, 1_800_000_000)
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "synchronized"
            marker.touch()
            os.utime(marker, (1_800_000_000, 1_800_000_000))
            with patch.object(rtc, "SYNC_MARKER", marker):
                self.assertEqual(rtc.fresh_ntp_epoch(1_800_000_030), 1_800_000_000)
                self.assertIsNone(rtc.fresh_ntp_epoch(1_900_000_000))

    def test_rtc_rechecks_hardware_after_writing(self):
        for observed in (1, 1_800_000_000):
            with patch.object(snapshots, "lock", side_effect=nullcontext), patch.object(rtc.os, "geteuid", return_value=0), \
                 patch.object(rtc, "find_rtc", return_value=(Path("/sys/rtc-fixture"), Path("/dev/rtc7"))), \
                 patch.object(rtc, "reading", side_effect=[1, observed, observed]), patch.object(rtc, "saved_epoch", return_value=0), \
                 patch.object(rtc, "clock_source", return_value={"NTPSynchronized": "yes", "LocalRTC": "no"}), \
                 patch.object(rtc, "fresh_ntp_epoch", return_value=1_800_000_000), \
                 patch.object(snapshots, "save"), \
                 patch.object(rtc.time, "time", return_value=1_800_000_000), patch.object(rtc, "tool") as command:
                if observed == 1:
                    with self.assertRaises(Error) as error:
                        rtc.sync()
                    self.assertEqual(error.exception.reason, "RTC_VERIFY")
                else:
                    self.assertTrue(rtc.sync()["verified"])
                command.assert_called_once_with("hwclock", "--systohc", "--utc", "--noadjfile", "--rtc", "/dev/rtc7")

    def test_distinguishes_missing_damaged_and_verified_firmware(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            digest = hashlib.sha256(b"correct").hexdigest()
            (folder / "good.bin").write_bytes(b"correct")
            (folder / "bad.bin").write_bytes(b"wrong")
            with patch.object(devices, "text", return_value="\n".join(
                    f"{digest}  {name}.bin" for name in ("good", "bad", "missing"))):
                self.assertEqual(devices.ap6256_firmware(folder), {
                    "good.bin": "verified", "bad.bin": "damaged", "missing.bin": "missing"})

    def test_edid_checks_header_manufacturer_extension_count_and_all_checksums(self):
        data = bytearray(256)
        data[:8] = edid.HEADER
        data[8:10] = (13 << 10 | 16 << 5 | 9).to_bytes(2, "big")
        data[18] = 1
        data[126] = 1
        data[127] = -sum(data[:127]) % 256
        self.assertEqual(edid.validate(data)["manufacturer"], "MPI")
        for index in (0, 18, 126, 128, 255):
            invalid = bytearray(data)
            invalid[index] ^= 1
            with self.subTest(index=index), self.assertRaises(Error):
                edid.validate(invalid)
        with self.assertRaises(Error):
            edid.validate(data[:128])

    def test_preserves_compatible_scale_and_repairs_stale_200_percent(self):
        spec = ("HDMI-A-1", "MPI", "MPI7002", "1")
        modes = [("hd", 1920, 1080, 60., 2., [1., 2.], {"is-current": True}),
                 ("600p", 1024, 600, 60., 1.333, [1., 1.333], {})]
        state = (4, [(spec, modes, {})], [(0, 0, 2., 0, True, [spec], {})], {})
        self.assertEqual(monitors.proposed(state, {"HDMI-A-1": {"mode": "hd"}})["proposed"][0][2], 2.)
        self.assertEqual(monitors.proposed(state, {"HDMI-A-1": {"mode": "600p"}})["proposed"][0][2], 1.)
        modes[0][-1].clear()
        modes[1][-1]["is-current"] = True
        with patch.object(monitors, "send") as send:
            monitors.normalize_current("fixture", state)
            self.assertEqual([call.args[2] for call in send.call_args_list], [0, 1])
            self.assertEqual(send.call_args.args[3][0][2], 1.)

    def test_display_plans_reject_unadvertised_modes_and_revert(self):
        spec = ("HDMI-A-1", "MPI", "MPI7002", "1")
        mode = ("600p", 1024, 600, 60.0, 1.0, [1.0], {"is-current": True})
        old = (4, [(spec, [mode], {})], [(0, 0, 1.0, 0, True, [spec], {})], {})
        new = (5, old[1], [(0, 0, 1.0, 1, True, [spec], {})], {})
        settings = {"HDMI-A-1": {"mode": "600p", "rotation": 1}}
        with self.assertRaises(Error):
            monitors.proposed(old, {"HDMI-A-1": {"scale": 2}})
        with tempfile.TemporaryDirectory() as work:
            @contextmanager
            def lock():
                yield Path(work) / "preview.json"
            with patch.object(monitors, "locked", lock), \
                 patch.object(monitors.display, "display_state", side_effect=[("gio", old), ("gio", old), ("gio", new)]), \
                 patch.object(monitors, "send") as send, patch.object(monitors, "tool") as schedule:
                review = monitors.plan(settings)
                ticket = monitors.apply(settings, review["plan_token"])["preview_token"]
                self.assertTrue(monitors.finish(ticket)["reverted"])
                self.assertEqual([call.args[2] for call in send.call_args_list], [0, 1, 1])
                self.assertEqual(send.call_args.args[3][0][3], 0)
                self.assertIn("revert-display", schedule.call_args.args)


if __name__ == "__main__":
    unittest.main()
