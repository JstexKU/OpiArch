#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "branding"


class Branding(unittest.TestCase):
    def test_approved_logo_and_wallpaper_geometry(self):
        logo = (BRAND / "logo.svg").read_bytes()
        self.assertEqual(hashlib.sha256(logo).hexdigest(),
                         "31a751ac1a92698171a47eed1d19174beded4d825b01380e057c6427b46cf1de")
        geometry = [(node.tag, node.attrib.get("d"), node.attrib.get("r"))
                    for node in ElementTree.fromstring(logo) if node.tag.endswith(("path", "circle"))]
        for name, dimensions in {
            "desktop-dark": (3840, 2160), "desktop-light": (3840, 2160),
            "touch-portrait": (1440, 2560), "touch-landscape": (2560, 1440),
            "login": (1920, 1080),
        }.items():
            document = ElementTree.parse(BRAND / f"wallpapers/{name}.svg").getroot()
            self.assertEqual((document.get("width"), document.get("height")), tuple(map(str, dimensions)))
            self.assertEqual([(node.tag, node.attrib.get("d"), node.attrib.get("r"))
                              for node in document.iter() if node.tag.endswith(("path", "circle"))],
                             geometry)
        ElementTree.parse(BRAND / "gnome-background.xml")

    def test_fastfetch_config_and_silent_automation(self):
        config = json.loads((BRAND / "fastfetch.jsonc").read_text())
        self.assertEqual(config["logo"]["type"], "file")
        self.assertTrue({"os", "host", "kernel", "cpu", "memory", "disk", "de"} <=
                        {m for m in config["modules"] if isinstance(m, str)})
        run = subprocess.run(["bash", "-ec", 'source "$1"; echo protocol', "bash",
                              str(BRAND / "profile.sh")], capture_output=True, check=True, text=True)
        self.assertEqual(run.stdout, "protocol\n")
        if shutil.which("fish"):
            run = subprocess.run(["fish", "--no-config", "-c", 'source "$argv[1]"; echo protocol',
                                  str(BRAND / "fish/opiarch-branding.fish")],
                                 capture_output=True, check=True, text=True)
            self.assertEqual(run.stdout, "protocol\n")

    def test_plymouth_entry_and_diagnostics(self):
        layout = runpy.run_path(str(ROOT / "installer/image-layout.py"))
        args = ("abcdef01-2345-6789-abcd-ef0123456789", "0123-4567")
        plain = layout["configs"](*args)[1]
        menu = layout["configs"](*args, splash=True)[1]
        entries = {"LABEL " + text.splitlines()[0]: text for text in menu.split("\nLABEL ")[1:]}
        self.assertIn("quiet splash", entries["LABEL pciefix"])
        self.assertIn("INITRD /initramfs-opiarch-splash.img", entries["LABEL pciefix"])
        for entry in ("pciefix-text", "arch"):
            self.assertIn("console=tty1 plymouth.enable=0", entries[f"LABEL {entry}"])
            self.assertNotIn("quiet splash", entries[f"LABEL {entry}"])
        self.assertIn("INITRD /initramfs-opiarch-pciefix.img", entries["LABEL pciefix-text"])
        self.assertIn("INITRD /initramfs-linux.img", entries["LABEL arch"])
        self.assertNotIn("splash", plain)
        self.assertIn("rockchipdrm", (BRAND / "plymouth/opiarch-mkinitcpio.conf").read_text())
        self.assertIn("plymouth block", (BRAND / "plymouth/opiarch-mkinitcpio.conf").read_text())

    def test_migration_preserves_all_managed_boot_entries(self):
        spec = importlib.util.spec_from_file_location(
            "migration", ROOT / "installer/migration-target.py")
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        old_root = "abcdef01-2345-6789-abcd-ef0123456789"
        new_root = "abcdef02-2345-6789-abcd-ef0123456789"
        old_fat, new_fat = "0123-4567", "7654-3210"
        layout = migration.load_layout()
        for medium in ("nvme", "emmc"):
            with self.subTest(medium=medium), tempfile.TemporaryDirectory() as work:
                top, boot = Path(work) / "top", Path(work) / "boot"
                root = top / "@"
                fstab, menu = layout.configs(old_root, old_fat, splash=True)
                files = {
                    root / "etc/fstab": fstab, boot / "extlinux/extlinux.conf": menu,
                    root / "var/lib/opiarch/setup-complete": "ready",
                    boot / "initramfs-opiarch-splash.img": "splash",
                    **{boot / line.split()[1].lstrip("/"): "boot data"
                       for line in menu.splitlines()
                       if line.strip().startswith(("LINUX ", "INITRD ", "FDT "))},
                    **{root / "usr/lib/modules" / version / "modules.dep": "modules" for version in
                       ("7.3.8-opiarch-pciefix", "7.3.8-1-aarch64-ARCH")},
                }
                for path, content in files.items():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(content)
                with patch.object(migration, "require_mount", side_effect=[new_root, new_fat]):
                    result = migration.finalize(top, boot, medium, old_root, old_fat)
                self.assertFalse(result["physical_boot_verified"])
                new_fstab, new_menu = layout.configs(new_root, new_fat, splash=True)
                self.assertEqual((root / "etc/fstab").read_text(), new_fstab)
                self.assertEqual((boot / "extlinux/extlinux.conf").read_text(), new_menu)

    def test_xfce_seeds_missing_outputs_and_preserves_existing_wallpaper(self):
        script = BRAND / "xfce/xfce-wallpaper-default"
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            commands = {
                "xrandr": "#!/bin/sh\nprintf '%s\\n' 'HDMI-1 connected primary' 'DP-1 connected'\n",
                "xfconf-query": (
                    "#!/bin/sh\n"
                    'case "$3" in -l) echo /backdrop/screen0/monitorHDMI-1/workspace0/last-image;; '
                    '*) printf "%s\\n" "$*" >> "$OPIARCH_TEST_LOG";; esac\n'
                ),
            }
            for name, body in commands.items():
                target = folder / name
                target.write_text(body)
                target.chmod(0o755)
            log = folder / "calls"
            env = dict(os.environ, HOME=work, XDG_STATE_HOME=work,
                       PATH=f"{work}:{os.environ['PATH']}", OPIARCH_TEST_LOG=str(log))
            for _ in range(2):
                subprocess.run(["bash", str(script)], check=True, env=env)
            calls = log.read_text().splitlines()
            self.assertEqual(len(calls), 1)
            self.assertIn("/monitorDP-1/workspace0/last-image", calls[0])
            self.assertIn("/usr/share/backgrounds/opiarch/desktop-dark.svg", calls[0])

    def test_control_center_installs_brand_at_desktop_icon_path(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            logo = folder / "usr/share/opiarch/branding/logo.svg"
            logo.parent.mkdir(parents=True)
            logo.write_bytes((BRAND / "logo.svg").read_bytes())
            subprocess.run(["bash", str(ROOT / "desktop/install-control-center.sh"), work], check=True)
            entry = folder / "usr/share/applications/org.opiarch.ControlCenter.desktop"
            icon = next(line.removeprefix("Icon=").lstrip("/") for line in entry.read_text().splitlines()
                        if line.startswith("Icon="))
            self.assertEqual((folder / icon).read_bytes(), logo.read_bytes())

    def test_supported_desktop_defaults(self):
        self.assertIn("[org.gnome.desktop.background:Phosh]",
                      (BRAND / "opiarch-background.gschema.override").read_text())
        self.assertIn("logo=", (BRAND / "gdm/90-opiarch").read_text())
        for greeter in ("sddm/theme.conf.user", "lightdm/90-opiarch.conf"):
            self.assertIn("/usr/share/backgrounds/opiarch/login.svg", (BRAND / greeter).read_text())
        self.assertIn('if (!desktop.readConfig("Image", ""))',
                      (BRAND / "plasma/opiarch-wallpaper.js").read_text())
        self.assertIn("OnlyShowIn=XFCE;", (BRAND / "xfce/opiarch-wallpaper.desktop").read_text())


if __name__ == "__main__":
    unittest.main()
