#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DesktopProfiles(unittest.TestCase):
    def test_curated_profile_contracts(self):
        desktop = json.loads((ROOT / "desktop/profiles.json").read_text())
        base = json.loads((ROOT / "profiles/base/packages.json").read_text())
        touch = (ROOT / "profiles/touch/packages.txt").read_text().splitlines()
        required = {
            "xfce": """xfce4-settings xfce4-power-manager xfce4-appfinder xfce4-terminal
                       xfce4-notifyd xfce4-pulseaudio-plugin xfce4-screensaver thunar
                       thunar-volman gvfs network-manager-applet nm-connection-editor
                       blueman polkit-gnome xdg-desktop-portal-gtk""",
            "gnome": """gnome-shell gnome-settings-daemon gnome-control-center gnome-console
                        nautilus gnome-bluetooth-3.0 xdg-desktop-portal-gnome""",
            "phosh": """phosh phoc gnome-settings-daemon gnome-control-center
                        phosh-mobile-settings squeekboard nm-connection-editor
                        xdg-desktop-portal-phosh""",
            "plasma": """plasma-desktop plasma-workspace kwin kscreen systemsettings plasma-nm
                         bluedevil plasma-pa powerdevil kscreenlocker polkit-kde-agent
                         xdg-desktop-portal-kde dolphin konsole""",
        }
        common = set("pipewire pipewire-pulse wireplumber bluez networkmanager polkit xdg-desktop-portal".split())
        for name, mandatory in required.items():
            with self.subTest(profile=name):
                packages = desktop[name]["packages"]
                self.assertEqual(len(set(packages)), len(packages))
                self.assertEqual(packages, base["profiles"][name]["packages"])
                self.assertLessEqual(set(mandatory.split()) | common, set(packages))
                self.assertTrue(desktop[name]["sessions"])
                self.assertTrue(desktop[name]["manager"])
        self.assertEqual(set(touch), set(desktop["phosh"]["packages"]) - {"gdm"})
        self.assertEqual(desktop["cli"]["packages"], [])
        self.assertEqual(base["profiles"]["cli"]["packages"], [])
        self.assertFalse({"plasma-meta", "gnome-shell", "xfce4-session", "phosh",
                          "gtk4", "libadwaita", "xdg-desktop-portal"} & set(base["required"]))


if __name__ == "__main__":
    unittest.main()
