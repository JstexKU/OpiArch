# SPDX-License-Identifier: GPL-3.0-only
from contextlib import nullcontext
import importlib.util
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch, Mock
import test_spi_policy as base
from management import spi_accept as a


class Acceptance(unittest.TestCase):
    setUp = base.Policy.setUp

    def test_scope_and_external(self):
        with patch.object(a.p, "signed_release", return_value=self.policy):
            with self.assertRaises(a.Error):
                a.release(self.spi, self.target, a.RELEASE)
            self.policy["scope"] = a.SCOPE
            a.release(self.spi, self.target, a.RELEASE)
            self.policy["erase_extent"] += 4096
            with self.assertRaises(ValueError):
                a.release(self.spi, self.target, a.RELEASE)
        with patch.object(a.os, "geteuid", return_value=0):
            with self.assertRaises(a.Error):
                a.export("mtd0", "../other")

    @unittest.skipUnless(os.getenv("OPIARCH_SPI_SIM") == "1", "requires isolated CI /run")
    def test_local_consent(self):
        from management import live_install
        self.spi.spi_lock.side_effect = nullcontext
        fresh = {"board": "board-a", "transition": {"action": "update"}, "boot": "boot-a"}
        with (tempfile.TemporaryDirectory(dir="/run") as tmp,
              patch.object(a, "RELEASE", Path(tmp)), patch.object(a, "PLAN", Path(tmp)/"plan"),
              patch.object(a, "GRANT", Path(tmp)/"grant"), patch.object(a, "STOP", Path(tmp)/"stop"),
              patch.object(a.s, "lock", nullcontext), patch.object(a.s, "pacman_idle", nullcontext),
              patch.object(live_install, "load_backend", return_value=self.spi),
              patch.object(a, "inspect", return_value=fresh) as probe, patch.object(a, "execute") as execute):
            record = a.p.challenge(fresh)
            a.s.save(a.PLAN, record)
            grant = a.authorize("local-authorize", "mtd0", "update", a.digest(record), "verified-offboard-backup")
            self.assertFalse(a.PLAN.exists())
            args = ("local-execute", "mtd0", "update", grant["confirmation"], "CONFIRM-UPDATE")
            probe.return_value = fresh | {"board": "other"}
            with self.assertRaises(a.Error):
                a.authorize(*args)
            execute.assert_not_called()
            probe.return_value = fresh
            a.authorize(*args)
            with self.assertRaises(a.Error):
                a.authorize(*args)
            execute.assert_called_once()

    def test_latch(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(a, "STOP", Path(tmp)/"stop"):
            a.STOP.touch()
            with self.assertRaises(a.Error) as caught:
                a.inspect(self.spi, "mtd0", "restore")
            self.assertEqual(caught.exception.reason, "SPI_STOP")
            self.spi.current_bytes.assert_not_called()

    @unittest.skipUnless(os.getenv("OPIARCH_SPI_SIM") == "1", "requires isolated CI /run")
    def test_signed_backend_roundtrip(self):
        self.roundtrip(False)
        self.roundtrip(True)

    def roundtrip(self, sd):
        from management.spi_sd import VERSIONS
        spec = importlib.util.spec_from_file_location("sim", base.ROOT/"bootloader/opiarch-boot.py")
        spi = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(spi)
        self.target.update(device="mtd0", offset=None)
        board = "b"*64
        memory = bytearray(self.original)
        spi.SPI_SHA256 = spi.sha(self.payload)
        spi.spi_lock = nullcontext
        spi.local_console = spi.recovery_runtime = spi.runtime_isolation = lambda: None
        spi.qualified_board_id = lambda: board
        spi.spi_target = lambda device: self.target
        spi.qualified_target = lambda target: None
        spi.backup_snapshot = lambda *args, **kw: ({"sha256": spi.sha(self.original)}, self.original)
        spi.current_bytes = lambda target: bytes(memory)
        spi.spi_layout_snapshot = lambda path: ({}, self.payload)
        spi.runtime_storage = lambda path: (1, 2, 3)
        spi.SPI_LEDGER_UUID = "test"
        used = set()

        def receipt(key, consume=False, require_consumed=False):
            self.assertEqual(key in used, require_consumed)
            if consume:
                used.add(key)

        def snapshot(device, path):
            path.mkdir()
            return {"target": self.target, "sha256": spi.sha(memory)}

        class NOR:
            def read_at(self, pos, size):
                return bytes(memory[pos:pos+size])

            def erase_sector(self, pos):
                memory[pos:pos+4096] = b"\xff"*4096

            def write_sector(self, pos, data):
                memory[pos:pos+len(data)] = data

        spi.MtdWriter = Mock(side_effect=lambda target: nullcontext(NOR()))
        spi.approval_receipt = receipt
        spi.backup = snapshot
        with tempfile.TemporaryDirectory(dir="/run") as tmp, patch.object(a, "STOP", Path(tmp)/"stop"):
            spi.SPI_SNAPSHOT_PARENT = Path(tmp)
            for index, action in enumerate(("update", "restore", "update")):
                step = a.p.transition(spi, action, self.original, bytes(memory), self.payload, [spi.sha(self.original)])
                fresh = {"target": self.target, "board": board, "transition": step, "changed": 434}
                options = {}
                if sd:
                    spi.SD_ACCEPTANCE_VERSION = fresh["runtime"] = VERSIONS[action]
                    options["sd_check"] = lambda: fresh
                with patch.object(a, "inspect", return_value=fresh):
                    if index == 2:
                        with self.assertRaises(a.Error):
                            a.execute(spi, fresh, 0, **options)
                        break
                    result = a.execute(spi, fresh, time.clock_gettime(time.CLOCK_BOOTTIME)+300, **options)
                    self.assertEqual(result["readback"], "pass")
                    self.assertFalse(a.STOP.exists())
            self.assertEqual(memory, self.original)
            self.assertEqual(spi.MtdWriter.call_count, 2)
            self.assertFalse(spi.SPI_PHYSICAL_WRITE_QUALIFIED)


if __name__ == "__main__":
    unittest.main()
