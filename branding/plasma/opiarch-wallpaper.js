// SPDX-License-Identifier: GPL-3.0-only
for (const desktop of desktops()) {
    if (desktop.wallpaperPlugin !== "org.kde.image") {
        continue;
    }
    desktop.currentConfigGroup = ["Wallpaper", "org.kde.image", "General"];
    if (!desktop.readConfig("Image", "")) {
        desktop.writeConfig("Image", "file:///usr/share/backgrounds/opiarch/desktop-dark.svg");
    }
}
