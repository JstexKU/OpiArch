#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import unittest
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
        run = subprocess.run(["bash", "-c", 'source "$1"; echo protocol', "bash",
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
