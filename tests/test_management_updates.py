# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import packages
from management.core import Error, response


def module(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / "desktop" / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Updates(unittest.TestCase):
    def test_sizes_versions_and_transport(self):
        rows = packages.parse_plan("message\nOPIARCH_PACKAGE\tlinux-opiarch\t7.3.8-3\tcore\t123",
                                   {"linux-opiarch": "7.3.8-2"})
        review = packages.summarize(rows)
        self.assertEqual((review["count"], review["download_bytes"]), (1, 123))
        self.assertEqual(rows[0]["installed"], "7.3.8-2")
        self.assertEqual(len(review["plan_token"]), 64)
        self.assertEqual(packages.marker("checking package integrity..."), "signatures")
        self.assertEqual(packages.marker("running post-transaction hooks..."), "hooks")
        err = response("updates", "apply", error=packages.classified("invalid or corrupted package (PGP signature)"))
        self.assertEqual(err["error"]["reason"], "SIGNATURE")
        self.assertFalse(err["requires_reboot"])

    def test_history_does_not_collect_commandline(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pacman.log"
            path.write_text("[1] [PACMAN] Running 'pacman --unsafe-secret ignored'\n"
                            "[2] [ALPM] transaction started\n[3] [ALPM] upgraded abc (1 -> 2)\n"
                            "[4] [ALPM] transaction completed\n[5] [ALPM] transaction started\n")
            self.assertEqual(packages.history(path)["history"], [
                {"started": "5", "completed": None, "count": 0},
                {"started": "2", "completed": "4", "count": 1}])

    def test_stale_review_and_explicit_authorization(self):
        with patch.object(packages.os, "geteuid", return_value=0), patch.object(packages, "preflight"), \
             patch.object(packages, "checked_plan", return_value={"plan_token": "2" * 64, "count": 1}), \
             patch.object(packages, "transaction") as upgrade:
            with self.assertRaises(Error) as failure:
                packages.apply_privileged("1" * 64)
            self.assertEqual(failure.exception.code, "STALE_PLAN")
            upgrade.assert_not_called()
        with patch.object(packages, "latest", return_value={"plan_token": "1" * 64}), \
             patch.object(packages, "authorize", side_effect=Error("CANCELLED")) as helper:
            with self.assertRaises(Error) as failure:
                packages.apply("1" * 64, polkit=True)
            self.assertEqual(failure.exception.code, "CANCELLED")
            helper.assert_called_once_with(["/usr/bin/pkexec", "/usr/lib/opiarch/apply-updates", "1" * 64])

    def test_signed_policy_refuses_unsafe_repositories(self):
        outputs = iter(("core\nextra", "PackageRequired DatabaseOptional", "PackageRequired", "PackageOptional"))
        with patch.object(packages, "capture", side_effect=lambda *a, **k: next(outputs)):
            with self.assertRaises(Error) as error:
                packages.policy()
            self.assertEqual(error.exception.reason, "SIGNATURE")

    def test_backend_reboot_only_for_relevant_upgrades(self):
        for changed, expected in (("mesa", False), ("linux-opiarch", True), ("systemd", True)):
            with patch.object(packages, "policy"), patch.object(packages, "preflight"), \
                 patch.object(packages.Path, "is_file", return_value=True), \
                 patch.object(packages, "inventory", side_effect=[{changed: "1"}, {changed: "2"}]), \
                 patch.object(packages.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
                self.assertEqual(packages.transaction(interactive=True)["requires_reboot"], expected)
                self.assertEqual(run.call_args.args[0][:3], [packages.PACMAN, "-Syu", "--needed"])


class TouchLogin(unittest.TestCase):
    def test_only_fresh_local_password_session_can_skip_initial_lock(self):
        login = module("touch_login", "phosh-login.py")
        props = {"Service": "gdm-password", "User": "1000", "Seat": "seat0", "Class": "user",
                 "Type": "wayland", "Active": "yes", "Remote": "no", "LockedHint": "no",
                 "IdleHint": "no", "TimestampMonotonic": "4000000"}
        for change, expected in (({}, True), ({"Service": "gdm-autologin"}, False),
                                 ({"LockedHint": "yes"}, False), ({"IdleHint": "yes"}, False),
                                 ({"User": "1001"}, False), ({"TimestampMonotonic": "90000000"}, False)):
            with self.subTest(change=change), patch.object(login.subprocess, "check_output",
                     return_value="\n".join(f"{k}={v}" for k, v in (props | change).items())):
                self.assertIs(login.authenticated("c2", 1000, 9_000_000), expected)
                self.assertFalse(login.authenticated("../wrong", 1000, 9_000_000))
                self.assertFalse(login.authenticated("c2", 1000, 200_000_000))

    def test_touch_masks_only_incidental_sessions_and_unmasks_gnome_when_selected(self):
        desktop = module("login_choices", "opiarch-desktop.py")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            vendor = root / "vendor"
            local = root / "local"
            wl = "wayland-sessions"
            (vendor / wl).mkdir(parents=True)
            values = ("opiarch-phosh", "phosh", "gnome", "plasma")
            for name in values:
                (vendor / wl / (name + ".desktop")).write_text(name)
            with patch.object(desktop, "STATE", root / "state"), patch.object(desktop, "VENDOR_SESSIONS", vendor), \
                 patch.object(desktop, "LOCAL_SESSIONS", local), patch.object(desktop, "run",
                     return_value=subprocess.CompletedProcess([], 1)):
                desktop.refresh_login_sessions("phosh")
                self.assertEqual({p.stem for p in (local / wl).iterdir()}, {"phosh", "gnome"})
                desktop.refresh_login_sessions("gnome")
                desktop.refresh_login_sessions("phosh")
                self.assertEqual({p.stem for p in (local / wl).iterdir()}, {"phosh"})
                self.assertEqual({p.read_text() for p in (vendor / wl).iterdir()}, set(values))


if __name__ == "__main__":
    unittest.main()
