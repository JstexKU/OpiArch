# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import appearance, cli, core, desktop, devices, diagnostics, registry, regional


class Management(unittest.TestCase):
    def invoke(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(list(args))
        return code, stdout.getvalue(), stderr.getvalue()

    def test_registry_and_envelope(self):
        code, stdout, stderr = self.invoke("modules", "--json")
        self.assertEqual((code, stderr), (0, ""))
        self.assertNotIn("\x1b", stdout)
        envelope = json.loads(stdout)
        self.assertEqual(envelope["schema_version"], 1)
        self.assertTrue(envelope["ok"])
        self.assertEqual(set(envelope["data"]["modules"][0]["name"]), {"en", "ru"})
        modules = {entry["id"]: entry for entry in envelope["data"]["modules"]}
        self.assertEqual(len(modules), len(envelope["data"]["modules"]))
        self.assertEqual(set(modules), {"system", "desktop", "updates", "performance", "storage", "snapshots",
                                        "backup", "network", "wireless", "bootloader", "appearance",
                                        "diagnostics", "regional", "about"})
        self.assertEqual(modules["storage"]["operations"]["switch-plan"], "admin")

    def test_unsupported_spi_and_arbitrary_arguments(self):
        for args, code in [
            (["bootloader", "apply"], "UNSUPPORTED"),
            (["storage", "migrate"], "UNSUPPORTED"),
            (["system", "status", "--value", "unexpected"], "INVALID_ARGUMENT"),
            (["other;private-key", "status"], "INVALID_ARGUMENT"),
        ]:
            with patch.object(core.subprocess, "run") as process:
                _, stdout, stderr = self.invoke("--json", *args)
                self.assertEqual(json.loads(stdout)["error"]["code"], code)
                self.assertEqual(stderr, "")
                self.assertNotIn("private-key", stdout)
                process.assert_not_called()

    def test_missing_and_timeout(self):
        for issue, code in [
            (FileNotFoundError("sensitive path"), "NOT_INSTALLED"),
            (subprocess.TimeoutExpired(["sensitive path"], 5), "TIMEOUT"),
        ]:
            with patch.object(core.subprocess, "run", side_effect=issue):
                with self.assertRaises(core.Error) as error:
                    core.tool("gsettings", "list-schemas")
                self.assertEqual(error.exception.code, code)
                self.assertIsNone(core.tool("gsettings", "list-schemas", optional=True))
        with patch.object(registry.Path, "is_file", return_value=False):
            exit_code, stdout, stderr = self.invoke("desktop", "--json")
        self.assertEqual((exit_code, stderr), (4, ""))
        self.assertEqual(json.loads(stdout)["error"]["code"], "NOT_INSTALLED")

    def test_invalid_profiles_groups_and_unprivileged_apply(self):
        for profile, groups in [("cli;id", []), ("xfce", ["x;id"]), ("xfce", ["x", "x"])]:
            with self.assertRaises(core.Error) as error:
                desktop.arguments(profile, groups)
            self.assertEqual(error.exception.code, "INVALID_ARGUMENT")
        good = "1" * 64
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            for name in ("setup-complete", "admin-ready"):
                (state / name).touch()
            with patch.object(desktop, "STATE", state), patch.object(desktop.os, "geteuid", return_value=1000), \
                 patch.object(desktop, "arguments", return_value=["--profile", "xfce"]), \
                 patch.object(desktop, "plan", return_value={"plan_token": good, "missing_packages": []}), \
                 patch.object(desktop.packages, "authorize") as process:
                for token, code in [("2" * 64, "STALE_PLAN"), (good, "NOT_AUTHORIZED")]:
                    with self.assertRaises(core.Error) as error:
                        desktop.apply("xfce", [], token)
                    self.assertEqual(error.exception.code, code)
                process.assert_not_called()

    def test_gui_delegates_to_exact_polkit_helpers(self):
        good = "1" * 64
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            state.chmod(0o700)
            with patch.object(desktop, "STATE", state), patch.object(desktop.Path, "is_file", side_effect=PermissionError), \
                 patch.object(desktop, "arguments", return_value=["--profile", "xfce"]), \
                 patch.object(desktop, "plan") as plan, patch.object(desktop.packages, "authorize") as process, \
                 patch.object(desktop, "status", return_value={"profile": "xfce", "groups": []}):
                process.return_value = {}
                for install in (False, True):
                    plan.return_value = {"plan_token": good, "missing_packages": ["xfce4"] if install else []}
                    self.assertTrue(desktop.apply("xfce", [], good, install=install, polkit=True)["verified"])
                    self.assertEqual(process.call_args.args[0], [
                        "/usr/bin/pkexec", "/usr/lib/opiarch/" + ("install-desktop" if install else "apply-desktop"),
                        "--profile", "xfce", "--plan-token", good])
                process.side_effect = core.Error("CANCELLED")
                with self.assertRaises(core.Error) as error:
                    desktop.apply("xfce", [], good, install=True, polkit=True)
                self.assertEqual(error.exception.code, "CANCELLED")

    def test_desktop_recomputes_inside_lock(self):
        spec = importlib.util.spec_from_file_location("legacy_desktop", ROOT / "desktop/opiarch-desktop.py")
        legacy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(legacy)
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            for name in ("admin-ready", "setup-complete"):
                (state / name).touch()
            result = {"profile": "xfce", "packages": ["xfce4"]}
            with patch.object(legacy.os, "geteuid", return_value=0), patch.object(legacy, "STATE", state), \
                 patch.object(legacy, "ADMIN", state / "admin-ready"), patch.object(legacy, "COMPLETE", state / "setup-complete"), \
                 patch.object(legacy, "plan", return_value=result) as planner, \
                 patch.object(legacy, "missing_packages", return_value=[]), patch.object(legacy, "apply_locked") as apply:
                first = legacy.reviewed_plan(result)["plan_token"]
                with patch.object(legacy.fcntl, "flock", side_effect=BlockingIOError):
                    with self.assertRaises(BlockingIOError):
                        legacy.apply("xfce", plan_token=first)
                    planner.assert_not_called()
                with patch.object(legacy, "missing_packages", return_value=["xfce4"]):
                    with self.assertRaisesRegex(ValueError, "STALE_PLAN"):
                        legacy.apply("xfce", plan_token=first)
                apply.assert_not_called()

    def test_spi_state_uses_backend_and_keeps_operations_disabled(self):
        data = {"bootloader_version": "running", "physical_write_qualified": False,
                "first_write_qualification_enabled": False, "mtd": []}
        with patch.object(devices, "json_tool", side_effect=[data, None]) as command, \
             patch.object(devices, "pacman_packages", return_value={"uboot-opiarch": "installed"}):
            result = devices.bootloader()
        self.assertEqual((result["running_uboot"], result["installed_uboot_package"]), ("running", "installed"))
        self.assertFalse(result["capabilities"]["write_spi"]["available"])
        self.assertFalse(result["spi_gates"]["physical_write_qualified"])
        self.assertEqual([call.args[:2] for call in command.call_args_list], [("opiarch-boot", "status"), ("opiarch-boot", "check")])

    def test_user_greeting_stale_and_symlink_protection(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(appearance, "config", return_value=Path(folder)), \
             patch.object(appearance.os, "geteuid", return_value=1000), \
             patch.object(appearance, "greeting_supported", return_value=True):
            before = appearance.plan("greeting", "off")
            self.assertTrue(appearance.apply("greeting", "off", before["plan_token"])["verified"])
            with self.assertRaises(core.Error) as error:
                appearance.apply("greeting", "off", before["plan_token"])
            self.assertEqual(error.exception.code, "STALE_PLAN")
            flag = Path(folder) / "quiet-login"
            flag.unlink()
            target = Path(folder) / "unrelated"
            target.write_text("unchanged")
            flag.symlink_to(target)
            with self.assertRaises(OSError):
                appearance.apply("greeting", "off", appearance.plan("greeting", "off")["plan_token"])
            self.assertEqual(target.read_text(), "unchanged")

    def test_diagnostics_never_serializes_sensitive_inventory(self):
        info = {"hostname": "private-host", "root": {"source": "/home/private-user", "free_bytes": 100},
                "network": ["10.0.0.1", "ab:cd:ef:12:34:56"], "kernel": "7.3.8-opiarch-pciefix",
                "services_active": {"sshd.service": "active", "secret.service": "token"},
                "password": "unprintable", "serial": "serial-id",
                "memory_bytes": {"MemTotal": 512, "MemAvailable": "private"}}
        with patch.object(diagnostics, "inventory", return_value=info), \
             patch.object(diagnostics, "pacman_packages", return_value={"opiarch-branding": "0.1.0-4"}):
            data = diagnostics.report()
        for fmt in ("txt", "json"):
            report = diagnostics.render(data, fmt)
            for secret in ("private-", "10.0.0.1", "ab:cd:", "secret.service", "unprintable", "serial-id"):
                self.assertNotIn(secret, report)
        with tempfile.TemporaryDirectory() as folder, patch.object(diagnostics.os, "geteuid", return_value=1000):
            file = Path(folder) / "diag.json"
            diagnostics.export(file, diagnostics.render(data))
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                diagnostics.export(file, "other")
            link = Path(folder) / "bad"
            link.symlink_to(file)
            with self.assertRaises(FileExistsError):
                diagnostics.export(link, "other")
            self.assertTrue(json.loads(file.read_text())["redacted"])

    def test_arch_arm_pacman_version_is_kept_in_redacted_report(self):
        version = "7.1.0.r9.g54d9411-4"
        self.assertEqual(diagnostics.safe_version(version, "pacman"), version)
        self.assertIsNone(diagnostics.safe_version(version + "-private", "pacman"))
        self.assertIsNone(diagnostics.safe_version(version, "unrelated"))

    def test_regional_plan_delegates_validation_and_refuses_user_write(self):
        args = ("opiarch", "ru_RU.UTF-8", "Europe/Moscow", "us")
        backend = {"validate_settings": lambda *values: values}
        plan = regional.plan(*args, backend=backend)
        self.assertEqual(plan["proposed"]["locale"], args[1])
        with patch.object(regional.os, "geteuid", return_value=1000):
            with self.assertRaises(core.Error) as error:
                regional.apply(*args, plan["plan_token"])
        self.assertEqual(error.exception.code, "NOT_AUTHORIZED")

    def test_tui_exposes_all_sections_and_keeps_guarded_actions(self):
        from unittest.mock import Mock
        spec = importlib.util.spec_from_file_location("tui", ROOT / "desktop/config-tui.py")
        tui = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tui)
        with patch.object(tui, "MANAGEMENT", Mock()), patch.object(tui.Center, "management", return_value={
                "modules": [module.metadata() for module in registry.MODULES.values()]}):
            center = tui.Center(Mock(), Mock(), Mock())
            center.ui.ru = False
            menus = center.menus()
        self.assertEqual({name for name, *_ in menus}, set(registry.MODULES))
        actions = {action for _, _, items in menus for action, _ in items}
        self.assertTrue({"w:expand", "spi-write", "connect", "report", "profile", "font", "w:upgrade"} <= actions)


if __name__ == "__main__":
    unittest.main()
