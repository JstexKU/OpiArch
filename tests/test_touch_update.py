# SPDX-License-Identifier: GPL-3.0-only
from contextlib import nullcontext
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import boot_edid, edid, snapshots
from management.core import Error

KEYBOARDS = runpy.run_path(str(ROOT / "desktop/compact-keyboards"))
UUID = "11111111-2222-4333-8444-555555555555"
IDENTITY = {"root_uuid": UUID, "boot_uuid": "1234-5678", "root_volume": "@"}
ORIGINAL = (f"DEFAULT pciefix\nLABEL pciefix\n  LINUX /Image-opiarch\n"
            f"  INITRD /initramfs-opiarch-pciefix.img\n  FDT /test.dtb\n"
            f"  APPEND root=UUID={UUID} rootflags=subvol=@ rw\n")
ENTRY = snapshots.boot_entry(ORIGINAL, IDENTITY)


def display_edid(extra=0):
    data = bytearray(128)
    data[:8] = edid.HEADER
    data[8:10] = (13 << 10 | 16 << 5 | 9).to_bytes(2, "big")
    data[18] = 1
    data[20] = extra
    data[127] = -sum(data) % 256
    return bytes(data)


class TouchUpdate(unittest.TestCase):
    def test_compact_phosh_does_not_change_submit_handler(self):
        fixture = b"""<interface><template>
          <object id="box_unlock"><property name="margin-top">100</property>
            <property name="spacing">12</property></object>
          <object id="entry_pin"><property name="margin-top">12</property>
            <property name="margin-bottom">12</property></object>
          <object id="keypad"><property name="margin-top">12</property>
            <property name="margin-bottom">12</property></object>
          <object id="submit"><signal handler="submit_cb"/></object>
        </template></interface>"""
        root = ET.fromstring(KEYBOARDS["phosh_unlock"](fixture))
        self.assertEqual(root.find(".//object[@id='box_unlock']/property[@name='margin-top']").text, "16")
        self.assertEqual(root.find(".//object[@id='submit']/signal").get("handler"), "submit_cb")
        self.assertIsNotNone(root.find(".//object[@id='box_unlock']/child/object[@class='GtkScrolledWindow']"))
        with self.assertRaises(ValueError):
            KEYBOARDS["phosh_unlock"](b"<interface/>")

    def test_gdm_overlay_is_scoped_to_greeter_and_a_short_display(self):
        fixture = b"""        if (monitor.width > monitor.height)
            this.height = monitor.height / 3;
        else
            this.height = monitor.height / 4;

        this.height = Math.clamp(this.height, minHeight, monitor.height / 2);"""
        replacement = KEYBOARDS["gdm_keyboard"](fixture)
        self.assertIn(b"Main.sessionMode.isGreeter && monitor.height <= 600", replacement)
        self.assertIn(fixture, replacement)
        with self.assertRaises(ValueError):
            KEYBOARDS["gdm_keyboard"](b"upstream changed")

    def test_boot_edid_round_trip_and_foreign_override_refusal(self):
        changed, record = boot_edid.stage_entry(ORIGINAL, ENTRY, "HDMI-A-1", "a" * 64)
        self.assertEqual(snapshots.extlinux(changed)[0], "opiarch-edid")
        self.assertEqual(snapshots.boot_entry(changed, IDENTITY)["LINUX"], ENTRY["LINUX"])
        self.assertIn("drm.edid_firmware=HDMI-A-1:edid/opiarch-", changed)
        foreign = ENTRY | {"APPEND": ENTRY["APPEND"] + " video=HDMI-A-1:800x600@60"}
        with self.assertRaises(Error):
            boot_edid.stage_entry(ORIGINAL, foreign, "HDMI-A-1", "a" * 64)
        with tempfile.TemporaryDirectory() as work, patch.object(snapshots, "json_read", return_value=record):
            boot = Path(work)
            (boot / "opiarch-edid").mkdir()
            (boot / "opiarch-edid/state.json").touch()
            combined = changed + "LABEL later-recovery\n  LINUX /recovery/Image\n"
            restored = boot_edid.original_config(boot, combined)
            self.assertEqual(snapshots.extlinux(restored)[0], "pciefix")
            self.assertIn("LABEL later-recovery", restored)
            self.assertNotIn("drm.edid_firmware", restored)

    def test_failed_or_stale_edid_build_preserves_original_boot(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            boot = folder / "boot"
            (boot / "extlinux").mkdir(parents=True)
            config = boot / "extlinux/extlinux.conf"
            config.write_text(ORIGINAL)
            for path in ("Image-opiarch", "test.dtb", "initramfs-opiarch-pciefix.img"):
                (boot / path).write_bytes(b"known-good")
            cfg = folder / "mkinitcpio.conf"
            cfg.write_text("FILES=()\n")
            data = display_edid(1)
            with patch.object(snapshots, "BOOT", boot), patch.object(snapshots, "layout", return_value=IDENTITY), \
                 patch.object(snapshots, "lock", side_effect=nullcontext), \
                 patch.object(snapshots, "pacman_idle", side_effect=nullcontext), \
                 patch.object(boot_edid.external_backup, "guard", return_value=nullcontext()), \
                 patch.object(snapshots, "trusted", side_effect=lambda path, **_: path), \
                 patch.object(snapshots, "boot_bundle", return_value=(ENTRY, "test-kernel", {})), \
                 patch.object(boot_edid.os, "geteuid", return_value=0), \
                 patch.object(boot_edid, "FIRMWARE_DIR", folder / "edid"), \
                 patch.object(boot_edid, "STANDARD_CONFIG", cfg), \
                 patch.object(edid, "live_read", return_value=display_edid()), \
                 patch.object(boot_edid, "command", side_effect=["", "missing payload"]) as commands:
                token = boot_edid.run("set", "HDMI-A-1", data)["plan_token"]
                with self.assertRaises(Error) as stale:
                    boot_edid.run("set", "HDMI-A-1", data, "1" * 64)
                self.assertEqual(stale.exception.code, "STALE_PLAN")
                commands.assert_not_called()
                with self.assertRaises(Error) as failed:
                    boot_edid.run("set", "HDMI-A-1", data, token)
                self.assertEqual(failed.exception.reason, "EDID_BUILD")
                self.assertEqual(config.read_text(), ORIGINAL)
                self.assertEqual((boot / "initramfs-opiarch-pciefix.img").read_bytes(), b"known-good")
                self.assertEqual(list((folder / "edid").iterdir()), [])

    def test_cleanup_waits_for_running_kernel_and_other_boot_references(self):
        import json
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            boot = folder / "boot"
            (boot / "extlinux").mkdir(parents=True)
            (boot / "opiarch-edid").mkdir()
            (boot / "extlinux/extlinux.conf").write_text(ORIGINAL)
            checksum = "a" * 64
            changed, record = boot_edid.stage_entry(ORIGINAL, ENTRY, "HDMI-A-1", checksum)
            initrd = boot / record["initrd"].lstrip("/")
            initrd.write_bytes(b"fixture")
            record["initrd_sha256"] = snapshots.file_digest(initrd)
            state = boot / "opiarch-edid/state.json"
            state.write_text(json.dumps(record))
            latest = boot / "extlinux/extlinux.before-edid"
            latest.write_text(changed)
            point = boot / "opiarch-recovery/test"
            point.mkdir(parents=True)
            reference = point / "extlinux.before"
            cmdline = folder / "cmdline"
            with patch.object(boot_edid, "CMDLINE", cmdline), \
                    patch.object(snapshots, "trusted", side_effect=lambda path, **_: path):
                cmdline.write_text("rw " + checksum)
                self.assertFalse(boot_edid.cleanup(boot, ORIGINAL))
                cmdline.write_text("rootflags=subvol=@ rw")
                reference.write_text(changed)
                self.assertFalse(boot_edid.cleanup(boot, ORIGINAL))
                reference.unlink()
                initrd.write_bytes(b"not the recorded file")
                self.assertFalse(boot_edid.cleanup(boot, ORIGINAL))
                initrd.write_bytes(b"fixture")
                self.assertTrue(boot_edid.cleanup(boot, ORIGINAL))
            self.assertEqual(latest.read_text(), ORIGINAL)
            self.assertFalse(initrd.exists())
            self.assertFalse(state.exists())

    def test_build_verifies_edid_and_release_before_changing_default(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            boot = folder / "boot"
            (boot / "extlinux").mkdir(parents=True)
            config = boot / "extlinux/extlinux.conf"
            config.write_text(ORIGINAL)
            for path in ("Image-opiarch", "test.dtb", "initramfs-opiarch-pciefix.img"):
                (boot / path).write_bytes(b"known-good")
            cfg = folder / "mkinitcpio.conf"
            cfg.write_text("FILES=()\n")
            data = display_edid(1)
            checksum = edid.validate(data)["sha256"]
            payload = folder / "edid" / ("opiarch-" + checksum + ".bin")

            def builder(*argv, **_):
                if argv[0].endswith("mkinitcpio"):
                    self.assertIn(str(payload), Path(argv[2]).read_text())
                    self.assertEqual(payload.read_bytes(), data)
                    Path(argv[-1]).write_bytes(b"verified initramfs fixture")
                    self.assertEqual(config.read_text(), ORIGINAL)
                    return ""
                return f"usr/lib/modules/test-kernel/kernel/test.ko\n{str(payload).lstrip('/')}"

            with patch.object(snapshots, "BOOT", boot), patch.object(snapshots, "layout", return_value=IDENTITY), \
                 patch.object(snapshots, "lock", side_effect=nullcontext), \
                 patch.object(snapshots, "pacman_idle", side_effect=nullcontext), \
                 patch.object(boot_edid.external_backup, "guard", return_value=nullcontext()), \
                 patch.object(snapshots, "trusted", side_effect=lambda path, **_: path), \
                 patch.object(snapshots, "boot_bundle", return_value=(ENTRY, "test-kernel", {})), \
                 patch.object(boot_edid.os, "geteuid", return_value=0), \
                 patch.object(boot_edid, "FIRMWARE_DIR", folder / "edid"), \
                 patch.object(boot_edid, "STANDARD_CONFIG", cfg), \
                 patch.object(edid, "live_read", return_value=display_edid()), \
                 patch.object(boot_edid, "command", side_effect=builder):
                plan = boot_edid.run("set", "HDMI-A-1", data)
                self.assertEqual(boot_edid.run("set", "HDMI-A-1", data, plan["plan_token"])["default"], "opiarch-edid")
                self.assertEqual((boot / "extlinux/extlinux.before-edid").read_text(), ORIGINAL)
                self.assertEqual((boot / "opiarch-edid" / (checksum + ".img")).read_bytes(), b"verified initramfs fixture")
                with patch.object(boot_edid, "text", return_value="rootflags=subvol=@ rw"):
                    restore = boot_edid.run("clear")
                    result = boot_edid.run("clear", token=restore["plan_token"])
                self.assertFalse(result["cleanup_pending"])
                self.assertFalse((boot / "opiarch-edid" / (checksum + ".img")).exists())
                self.assertEqual(result["default"], "pciefix")
                self.assertEqual(config.read_text(), ORIGINAL)
                self.assertEqual((boot / "initramfs-opiarch-pciefix.img").read_bytes(), b"known-good")


if __name__ == "__main__":
    unittest.main()
