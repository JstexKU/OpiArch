# OpiArch branding

Base and Touch ship the OpiArch mark and wallpaper set in `opiarch-branding`. Fastfetch and its dependencies are installed from signed Arch Linux ARM packages. `opiarch-fastfetch --graphical` enables the logo graphics in a Kitty-compatible terminal. Bash and Fish show the text banner once per local interactive login after first boot. SSH and automated sessions stay quiet.

GNOME uses the light and dark desktop defaults and Phosh uses the portrait default. The landscape wallpaper is also available in the gallery. KDE Plasma seeds a wallpaper on the first run of its desktop update script when the image setting is unset. XFCE seeds missing settings for connected Xorg outputs on first use and applies the default to fresh accounts. Both leave custom wallpapers alone. GDM uses its supported logo setting, SDDM uses the Breeze background override, and LightDM GTK uses its greeter drop-in. GDM's stock shell background stays in use because the greeter has no supported wallpaper setting.

## Diagnostic boot

Touch uses the Plymouth initramfs by default. In the U-Boot menu, choose **OpiArch diagnostics (text)** for kernel messages and console access with Plymouth disabled. **Arch stock kernel (fallback)** uses the pre-existing stock image and initramfs. Base starts in text mode. Installing and activating a graphical profile can enable splash on a recognized managed boot layout. Migration regenerates the appropriate initramfs archives and retains the menu entries with destination UUIDs. A customized boot layout requires manual review.

Early graphics, splash shutdown, greeter appearance, touch input and the resulting hardware boot paths require verification on the Orange Pi 3B v2.1. Trademark and redistribution review is required before public release.

[Русский](README.ru.md)
