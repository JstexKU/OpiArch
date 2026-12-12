# SPDX-License-Identifier: GPL-3.0-only
from contextlib import ExitStack, nullcontext
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import performance as p
from management.core import Error


class Performance(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.sys = self.root / "sys"
        self.proc = self.root / "proc"
        self.config = self.root / "etc/opiarch/performance.json"
        stack.enter_context(patch.object(p, "SYS", self.sys))
        stack.enter_context(patch.object(p, "PROC", self.proc))
        stack.enter_context(patch.object(p, "CONFIG", self.config))
        stack.enter_context(patch.object(p, "ZRAM", self.root / "etc/zram.conf"))
        stack.enter_context(patch.object(p, "competing", return_value=[]))
        stack.enter_context(patch.object(p.snapshots, "lock", return_value=nullcontext()))
        stack.enter_context(patch.object(p.snapshots, "trusted", side_effect=lambda path, **_: path))

    def put(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(value) + "\n")

    def cpufreq(self, name="policy0"):
        path = self.sys / "devices/system/cpu/cpufreq" / name
        for key, value in {"scaling_governor": "schedutil", "scaling_available_governors": "performance powersave schedutil",
                           "scaling_min_freq": "200000", "scaling_max_freq": "1000000",
                           "scaling_available_frequencies": "200000 600000 1000000", "related_cpus": "0 1 2 3"}.items():
            self.put(path / key, value)
        return path

    def test_cpu_policy_and_duplicate_core_control_prohibited(self):
        self.cpufreq()
        self.cpufreq("cpu2")
        controls = p.enumerate_controls()
        self.assertEqual(list(controls), ["cpu:policy0"])
        self.assertEqual(controls["cpu:policy0"]["related_cpus"], "0 1 2 3")
        with self.assertRaises(Error):
            p.plan("custom", {"devices": {"/sys/kernel/debug/foo": {"governor": "performance"}}})

    def test_gpu_requires_panfrost_driver_and_known_sysfs_scope(self):
        device = self.sys / "devices/platform/gpu"
        self.put(device / "governor", "simple_ondemand")
        self.put(device / "available_governors", "simple_ondemand performance")
        self.put(device / "available_frequencies", "100000000 200000000")
        writeable = self.sys / "devices/platform/drivers/panfrost"
        writeable.mkdir(parents=True)
        (device / "device").mkdir()
        (device / "device/driver").symlink_to(writeable)
        class_path = self.sys / "class/devfreq"
        class_path.mkdir(parents=True)
        (class_path / "gpu").symlink_to(device)
        (class_path / "foreign").symlink_to(self.root)
        self.assertEqual(p.enumerate_controls()["gpu:gpu"]["unit"], "Hz")
        self.assertNotIn("gpu:foreign", p.enumerate_controls())

    def test_allowed_governors_range_and_owner_conflict(self):
        self.cpufreq()
        for values in ({"governor": "made-up"}, {"minimum": 600001}, {"maximum": 200000, "minimum": 600000},
                       {"minimum": True}, {"scaling_setspeed": 600000}):
            with self.subTest(values=values), self.assertRaises(Error):
                p.plan("custom", {"devices": {"cpu:policy0": values}})
        with patch.object(p, "competing", return_value=["tuned.service"]):
            self.assertEqual(p.plan("performance")["skipped"], ["cpu:policy0"])
            with self.assertRaises(Error) as error:
                p.plan("custom", {"devices": {"cpu:policy0": {"governor": "performance"}}})
            self.assertEqual(error.exception.reason, "PERFORMANCE_OWNER")

    def test_revalidate_before_apply_and_restore_saved_defaults(self):
        path = self.cpufreq()
        plan = p.plan("performance")
        self.put(path / "scaling_governor", "powersave")
        with self.assertRaises(Error) as error:
            p.apply("performance", plan["plan_token"])
        self.assertEqual(error.exception.code, "STALE_PLAN")
        plan = p.plan("performance")
        self.assertTrue(p.apply("performance", plan["plan_token"])["verified"])
        self.assertEqual(p.config()["original"]["cpu:policy0"]["governor"], "powersave")
        self.put(path / "scaling_governor", "schedutil")
        self.assertEqual(p.boot_apply()["skipped"], [])
        self.assertEqual((path / "scaling_governor").read_text().strip(), "performance")
        plan = p.plan("default")
        p.apply("default", plan["plan_token"])
        self.assertEqual((path / "scaling_governor").read_text().strip(), "powersave")
        self.assertEqual(p.config()["settings"], {})

    def test_partial_failure_restores_all_writes(self):
        a = self.cpufreq("policy0")
        b = self.cpufreq("policy4")
        plan = p.plan("performance")
        original = p.verify_write
        def fail_second(path, value, **kw):
            if path.parent == b and value == "performance":
                raise OSError("injected")
            return original(path, value, **kw)
        with patch.object(p, "verify_write", side_effect=fail_second), self.assertRaises(OSError):
            p.apply("performance", plan["plan_token"])
        for path in (a, b):
            self.assertEqual((path / "scaling_governor").read_text().strip(), "schedutil")
        self.assertFalse(self.config.exists())

    def test_absent_and_unknown_sensors(self):
        self.assertEqual(p.thermal(), ([], []))
        sensor = self.sys / "class/thermal/thermal_zone0"
        self.put(sensor / "type", "board-unknown")
        self.put(sensor / "temp", "42321")
        self.put(sensor / "trip_point_0_temp", "75000")
        self.put(sensor / "trip_point_0_type", "passive")
        zones, _ = p.thermal()
        self.assertEqual(zones[0]["type"], "board-unknown")
        self.assertEqual(zones[0]["trips"][0]["temperature_millic"], 75000)


if __name__ == "__main__":
    unittest.main()
