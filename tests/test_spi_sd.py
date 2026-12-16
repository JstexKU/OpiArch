# SPDX-License-Identifier: GPL-3.0-only
from contextlib import nullcontext
import importlib.util
import unittest
from unittest.mock import Mock, patch
import test_spi_policy as base
from management import spi_sd as sd


class SD(unittest.TestCase):
    setUp = base.Policy.setUp

    def test_logout_requires_consent_and_arms_cleanup_before_stop(self):
        import tempfile
        with (tempfile.TemporaryDirectory() as tmp, patch("builtins.print"),
              patch.object(sd.os, "ttyname", return_value="/dev/tty4"),
              patch.object(sd.subprocess, "run", return_value=Mock(returncode=0)) as run,
              patch("builtins.input", side_effect=["", "д"]), patch.object(sd.time, "sleep")):
            state = sd.Path(tmp)
            self.assertFalse(sd.prepare_console(state, True))
            self.assertFalse((state / "restart").exists())
            self.assertEqual(run.call_count, 1)
            self.assertTrue(sd.prepare_console(state, True))
            self.assertTrue((state / "restart").exists())
            self.assertEqual(run.call_args_list[-2].args[0][1:], ["stop", "display-manager.service"])
            self.assertEqual(run.call_args.args[0], ["/usr/bin/chvt", "4"])

    def test_full_install(self):
        self.assertEqual(sd.install_step({"partitions": [1]}), "occupied")
        self.assertEqual(sd.install_step({"medium": "emmc"}), "emmc")
        with (patch.object(sd.live_install, "load_backend", return_value=self.spi), patch.object(sd.p, "hardware")):
            self.spi.inventory.return_value["bootloader_version"] = sd.VERSIONS["restore"]
            self.spi.sha = lambda _: "195f768f2393bb16b2fcdbffd3d6c9da27c700ed6426baf7534beca59ab22432"
            self.assertEqual(sd.install_step({"medium": "nvme"}), "installed")
            self.spi.inventory.return_value["bootloader_version"] = "other"
            self.assertEqual(sd.install_step({"medium": "nvme"}), "restart")

    def test_scopes_are_disjoint(self):
        for scope in (sd.SCOPE, sd.a.SCOPE):
            self.policy["scope"] = scope
            with patch.object(sd.p, "signed_release", return_value=self.policy):
                sd.a.release(self.spi, self.target, None, scope=scope)
                wrong = sd.SCOPE if scope == sd.a.SCOPE else sd.a.SCOPE
                with self.assertRaises(sd.a.Error):
                    sd.a.release(self.spi, self.target, None, scope=wrong)

    def test_environment(self):
        spec = importlib.util.spec_from_file_location("sd_runtime", base.ROOT/"bootloader/opiarch-boot.py")
        spi = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(spi)
        spi.inventory = self.spi.inventory
        self.spi.inventory.return_value["bootloader_version"] = sd.VERSIONS["update"]
        with self.assertRaises(ValueError):
            spi.recovery_runtime()
        spi.SD_ACCEPTANCE_VERSION = sd.VERSIONS["update"]
        results = ["/dev/mmcblk1p2[/@]", "/dev/mmcblk1p1", '{"blockdevices":[]}']
        with (patch.object(spi.os, "uname", return_value=Mock(release="7.3.8-opiarch-pciefix")),
              patch.object(spi.subprocess, "check_output") as run):
            run.side_effect = results
            spi.recovery_runtime()
            run.side_effect = ["/dev/nvme0n1p2[/@]"]
            with self.assertRaises(ValueError):
                spi.recovery_runtime()
            run.side_effect = results[:2] + ['{"blockdevices":[{"name":"nvme0n1","mountpoints":["/data"]}]}']
            with self.assertRaises(ValueError):
                spi.recovery_runtime()
            spi.SD_ACCEPTANCE_VERSION = sd.VERSIONS["restore"]
            with self.assertRaises(ValueError):
                spi.recovery_runtime()
        self.assertFalse(spi.SPI_PHYSICAL_WRITE_QUALIFIED or spi.SPI_FIRST_WRITE_ENABLED)

    def test_confirmation_and_revalidation(self):
        self.spi.spi_lock.side_effect = nullcontext
        fresh = {"transition": {"backup":"a", "before":"a", "after":"b"},
                 "runtime":"test", "changed":1}
        with (patch.object(sd.os, "geteuid", return_value=0),
              patch.object(sd.Path, "is_file", return_value=True),
              patch.object(sd.live_install, "load_backend", return_value=self.spi),
              patch.object(sd.s, "lock", nullcontext), patch.object(sd.s, "pacman_idle", nullcontext),
              patch.object(sd, "storage", return_value=nullcontext()), patch("builtins.print"),
              patch.object(sd.secrets, "token_hex", return_value="11223344"),
              patch.object(sd, "verify", return_value=fresh) as verify,
              patch.object(sd.a, "execute", return_value={"sha256":"b"}) as execute,
              patch("builtins.input", side_effect=["", "11223344", "11223344"])):
            self.assertFalse(sd.session("update", False))
            verify.side_effect = [fresh, fresh | {"changed": 2}, fresh, fresh]
            with self.assertRaises(sd.a.Error):
                sd.session("update", True)
            execute.assert_not_called()
            self.assertTrue(sd.session("update", True))
            execute.assert_called_once()

    def test_bad_release_precedes_backup(self):
        self.spi.SPI_LEDGER_UUID = "usb"
        self.spi.SPI_LEDGER_MOUNT = sd.Path("/example")
        self.spi.approval_ledger.return_value = nullcontext()
        with (patch.object(sd.p, "hardware", return_value="board"), patch.object(sd.a, "media", return_value=("sda", "usb")),
              patch.object(sd.a, "release", side_effect=ValueError()), self.assertRaises(sd.a.Error) as failure):
            sd.verify(self.spi, "update", True)
        self.assertEqual(failure.exception.reason, "SPI_SD_SIGNATURE")
        self.spi.backup.assert_not_called()


if __name__ == "__main__":
    unittest.main()
