# SPDX-License-Identifier: GPL-3.0-only
from contextlib import ExitStack, nullcontext
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import boot_manager as b, snapshots as s, live_install, spi_local, recovery
from management.core import Error

layout = runpy.run_path(str(ROOT / "installer/image-layout.py"))
hint = runpy.run_path(str(ROOT / "desktop/source-hint"))["source"]


load_backend = live_install.load_backend


class Menus(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        work = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.disks = {}
        self.paths = {}
        for medium, digit in (("sd", "1"), ("nvme", "2")):
            uid = digit * 8 + "-2222-4333-8444-555555555555"
            fat = digit * 4 + "-abcd"
            pair = {"p1": {"uuid": fat, "partuuid": "boot" + digit},
                    "p2": {"uuid": uid, "partuuid": "root" + digit}}
            self.disks[medium] = pair
            boot, root = work / (medium + "boot"), work / medium
            self.paths.update({uid: root, fat: boot})
            (root / "etc").mkdir(parents=True)
            (root / "var/lib/opiarch").mkdir(parents=True)
            (boot / "extlinux").mkdir(parents=True)
            fstab, menu = layout["configs"](uid, fat)
            (root / "etc/fstab").write_text(fstab)
            (boot / b.CONFIG).write_text(menu)
            entry = s.boot_entry(menu, b.identity(pair))
            for key in b.FIELDS:
                path = boot / entry[key][1:]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(medium + key)
        self.nv = b.identity(self.disks["nvme"])
        self.sd = b.identity(self.disks["sd"])
        self.card = self.paths[self.sd["boot_uuid"]]
        self.disk = self.paths[self.nv["boot_uuid"]]
        self.config = self.card / b.CONFIG
        self.record = {"medium": "nvme", "root_uuid": self.nv["root_uuid"],
                       "boot_uuid": self.nv["boot_uuid"].upper(), "physical_boot_verified": False,
                       "boot_path": "compatible SPI U-Boot required"}
        s.save(self.paths[self.nv["root_uuid"]] / "var/lib/opiarch/migration.json", self.record)
        engine = Mock()
        engine.boot_files.return_value = ("baseline",)
        live_install.boot_entry(engine, self.card, self.disk, self.record, "baseline")
        stack.enter_context(patch.object(live_install, "load_backend", return_value=engine))
        stack.enter_context(patch.object(b, "PENDING", work / "plan"))
        stack.enter_context(patch.object(s, "json_read", side_effect=lambda p: json.loads(p.read_text())))
        stack.enter_context(patch.object(b, "volume", side_effect=lambda row, *a, **k: nullcontext(self.paths[row["uuid"]])))
        for field in ("BOOT", "ROOT"):
            stack.enter_context(patch.object(s, field))
        stack.enter_context(patch.object(s, "layout", side_effect=lambda: self.active))
        self.start("sd")

    def start(self, name):
        self.active = b.identity(self.disks[name])
        s.ROOT, s.BOOT = (self.paths[self.active[k]] for k in ("root_uuid", "boot_uuid"))
        self.args = ["root=UUID=" + self.active["root_uuid"]]
        self.info = b.current(self.disks, self.active, self.args + [b.MARK + self.sd["boot_uuid"]])

    def change(self, name):
        plan = b.switch(self.disks, self.info, name, None)
        return b.switch(self.disks, self.info, name, plan["plan_token"])

    def test_roundtrip(self):
        before = self.config.read_text()
        self.assertTrue(self.change("nvme")["requires_reboot"])
        self.assertEqual(self.config.with_name("extlinux.before-switch").read_text(), before)
        self.start("nvme")
        self.assertEqual(self.info["configuration_source"], "sd")
        self.assertEqual(self.info["system"], "nvme")
        self.assertEqual(b.current(self.disks, self.active, self.args)["configuration_source"], "unknown")
        self.assertEqual(self.change("sd")["next"], "pciefix")
        self.assertEqual(s.extlinux(self.config.read_text())[0], "pciefix")
        self.assertNotIn("nvme-managed", self.config.read_text())

    def test_recovery_mirror(self):
        self.change("nvme")
        self.start("nvme")
        path = self.disk / b.CONFIG
        old = path.read_text()
        ident = "a" * 24
        target = "@opiarch-restore-" + ident
        cfg = recovery.append_entry(old, self.nv | {"id": ident, "boot_entry": s.boot_entry(old, self.nv)}, target)
        path.write_text(recovery.set_default(cfg, "pciefix", "recovery-" + ident))
        folder = self.disk / "opiarch-recovery" / ident
        folder.mkdir(parents=True)
        for key in b.FIELDS:
            (folder / key.lower()).write_text(key)
        fstab = s.ROOT / "etc/fstab"
        text = fstab.read_text()
        fstab.write_text(text.replace("subvol=@ ", "subvol=" + target + " "))
        b.switch(self.disks, self.info, "nvme", None, recovery_change=True)
        s.boot_entry(self.config.read_text(), self.nv | {"root_volume": target}, "nvme-managed")
        path.write_text(old)
        fstab.write_text(text)
        b.switch(self.disks, self.info, "nvme", None, recovery_change=True)
        s.boot_entry(self.config.read_text(), self.nv, "nvme-managed")

    def test_stale_and_wrong_uuid(self):
        plan = b.switch(self.disks, self.info, "nvme", None)
        before = self.config.read_text()
        self.config.write_text(before + "\n")
        with self.assertRaises(Error) as stale:
            b.switch(self.disks, self.info, "nvme", plan["plan_token"])
        self.assertEqual((stale.exception.code, stale.exception.reason), ("STALE_PLAN", "BOOT_STALE"))
        self.assertEqual(self.config.read_text(), before + "\n")
        with self.assertRaises(Error):
            b.current(self.disks, self.nv, self.args)
        (self.paths[self.nv["root_uuid"]] / "etc/fstab").write_text("UUID=x /boot vfat defaults 0 2")
        with self.assertRaises(Error):
            self.change("nvme")

    def test_fix3_kernel_and_initramfs(self):
        target = load_backend("target_fix3", ROOT / "installer/migration-target.py")
        live_install.load_backend.return_value = target
        release = "7.3.8-opiarch-pciefix"
        modules = self.paths[self.nv["root_uuid"]] / "usr/lib/modules" / release
        modules.mkdir(parents=True)
        (modules / "modules.dep").touch()
        kernel = self.disk / "Image-opiarch-pciefix"
        kernel.write_bytes(b"Linux version " + release.encode() + b" fixture")
        with patch.object(target, "run", return_value="usr/lib/modules/" + release + "/kernel/test.ko"):
            plan = b.switch(self.disks, self.info, "nvme", None)
            self.assertEqual(plan["destination"], self.nv)
            kernel.write_bytes(b"Linux version wrong fixture")
            with self.assertRaises(Error) as failed:
                self.change("nvme")
            self.assertEqual(failed.exception.reason, "BOOT_KERNEL")

    def test_fix3_and_diagnostics(self):
        plan = b.switch(self.disks, self.info, "nvme", None)
        for lang, title in (("ru", "Источник конфигурации загрузки"), ("en", "Boot configuration source")):
            rendered = b.summary(plan, lang)
            for value in (title, "microSD", "NVMe", self.nv["root_uuid"]):
                self.assertIn(value, rendered)
            self.assertNotIn(plan["plan_token"], rendered)
        with patch.object(live_install.load_backend.return_value, "boot_release", side_effect=ValueError("ABI")):
            with self.assertRaises(Error) as failed:
                self.change("nvme")
            self.assertEqual(failed.exception.reason, "BOOT_KERNEL")
            self.assertIn("ABI", failed.exception.data["diagnostic"])
        self.record["boot_uuid"] = "FFFF-FFFF"
        s.save(self.paths[self.nv["root_uuid"]] / "var/lib/opiarch/migration.json", self.record)
        with self.assertRaises(Error) as failed:
            self.change("nvme")
        self.assertEqual(failed.exception.reason, "BOOT_UUID")
        self.config.unlink()
        with self.assertRaises(Error) as failed:
            self.change("nvme")
        self.assertEqual(failed.exception.reason, "BOOT_FILE")

    def test_source_hint(self):
        self.start("nvme")
        args = self.args + [b.MARK + self.sd["boot_uuid"], "opiarch.source=" + self.sd["root_uuid"]]
        for part in ("p1", "p2"):
            uid = self.disks["sd"][part]["uuid"]
            self.assertTrue(hint("mmcblk1" + part, args, self.record, "nvme0n1p2", uid))
            self.assertFalse(hint("mmcblk1" + part, args, self.record, "nvme0n1p2", "wrong"))
            self.assertFalse(hint("sda1", args, self.record, "nvme0n1p2", uid))
            self.assertFalse(hint("mmcblk1" + part, args, self.record, "mmcblk1p2", uid))

    def test_local_spi_keeps_blockers(self):
        spi = Mock(SPI_FIRST_WRITE_CASES=[("board", "original", "candidate")],
                   SPI_LEDGER_UUID="ledger", SPI_KEYRING_VALID_UNTIL=50, RECOVERY_VERSION="recovery")
        spi.sha.side_effect = lambda value: value
        spi.clock_sample.return_value = {"boot_id": "test"}
        blockers = [spi_local.APPROVAL, "console missing"]
        spi.transaction_plan.return_value = ({"plan": {"erase_start": 0, "erase_extent": 4},
                                              "target": "flash", "blockers": blockers}, "before", "after")
        def plan(action):
            return spi_local.review(spi, "mtd0", action, "admin")[0]
        self.assertFalse(plan("update")["can_authorize"])
        blockers.pop()
        self.assertTrue(plan("update")["can_authorize"])
        self.assertNotEqual(plan("update")["plan_token"], plan("restore")["plan_token"])
        spi.execute_transaction.assert_not_called()


if __name__ == "__main__":
    unittest.main()
