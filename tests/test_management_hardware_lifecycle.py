# SPDX-License-Identifier: GPL-3.0-only
from contextlib import contextmanager, nullcontext
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import devices, edid, monitor_config as monitors, rtc, snapshots
from management.core import Error


class HardwareLifecycle(unittest.TestCase):
    def test_rtc_never_writes_without_sync_or_when_time_regressed(self):
        for state, floor, reason in (
                ({"NTPSynchronized": "no", "LocalRTC": "no"}, 0, "RTC_UNSYNCED"),
                ({"NTPSynchronized": "yes", "LocalRTC": "yes"}, 0, "RTC_UNSYNCED"),
                ({"NTPSynchronized": "yes", "LocalRTC": "no"}, 1_900_000_000, "RTC_TIME")):
            with self.subTest(reason=reason), patch.object(snapshots, "lock", side_effect=nullcontext), \
                 patch.object(rtc.os, "geteuid", return_value=0), patch.object(rtc, "DEVICE", Mock()), \
                 patch.object(rtc, "text", return_value="rk808-rtc"), patch.object(rtc, "reading", return_value=1), \
                 patch.object(rtc, "clock_source", return_value=state), patch.object(rtc, "saved_epoch", return_value=floor), \
                 patch.object(rtc.time, "time", return_value=1_800_000_000), patch.object(rtc, "tool") as command:
                with self.assertRaises(Error) as error:
                    rtc.sync()
                self.assertEqual(error.exception.reason, reason)
                command.assert_not_called()

    def test_rtc_rechecks_hardware_after_writing(self):
        for observed in (1, 1_800_000_000):
            with patch.object(snapshots, "lock", side_effect=nullcontext), patch.object(rtc.os, "geteuid", return_value=0), \
                 patch.object(rtc, "DEVICE", Mock()), patch.object(rtc, "text", return_value="rk808-rtc"), \
                 patch.object(rtc, "reading", side_effect=[1, observed, observed]), patch.object(rtc, "saved_epoch", return_value=0), \
                 patch.object(rtc, "clock_source", return_value={"NTPSynchronized": "yes", "LocalRTC": "no"}), \
                 patch.object(rtc.time, "time", return_value=1_800_000_000), patch.object(rtc, "tool") as command:
                if observed == 1:
                    with self.assertRaises(Error) as error:
                        rtc.sync()
                    self.assertEqual(error.exception.reason, "RTC_VERIFY")
                else:
                    self.assertTrue(rtc.sync()["verified"])
                command.assert_called_once_with("hwclock", "--systohc", "--utc", "--rtc", str(rtc.DEVICE))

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
