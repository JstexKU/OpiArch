# OpiArch Branding

Base and Touch ship the OpiArch logo, wallpaper set and interactive login
greeting. Bash and Fish login shells show the greeting once on a local
text console or SSH session with an interactive terminal. Root bootstrap,
graphical terminal tabs, and SSH commands without an interactive login
stay quiet.

In **Control Center → Appearance → Login greeting**, choose Compact MOTD
(the default), Expanded MOTD, Fastfetch or Disabled. The system default
requires administrator authorization. A user can inherit or override it.
An existing per-user quiet-login marker becomes an effective Disabled
override until the user chooses another mode.

The MOTD reads local kernel state, system services and existing update
and snapshot caches. It uses no remote checks. Update counts older than
24 hours or followed by a failed refresh are marked stale. An absent cache
or unsupported reading displays as unavailable. The reboot indicator covers
the explicit local marker and installed kernel modules. RF status reports
kernel detection and known rfkill blocks. For plain terminals and
`NO_COLOR`, the greeting uses text without color escapes.

`opiarch-fastfetch --graphical` still enables the logo graphics in a
Kitty-compatible terminal.

GNOME uses the light and dark desktop defaults and Phosh uses the portrait default. The landscape wallpaper is also available in the gallery. KDE Plasma seeds a wallpaper on the first run of its desktop update script when the image setting is unset. XFCE seeds missing settings for connected Xorg outputs on first use and applies the default to fresh accounts. Both leave custom wallpapers alone. GDM uses its supported logo setting, SDDM uses the Breeze background override, and LightDM GTK uses its greeter drop-in. GDM's stock shell background stays in use because the greeter has no supported wallpaper setting.

## Diagnostic boot

Touch uses the Plymouth initramfs by default. In the U-Boot menu, choose **OpiArch diagnostics (text)** for kernel messages and console access with Plymouth disabled. **Arch stock kernel (fallback)** uses the pre-existing stock image and initramfs. Base starts in text mode. Installing and activating a graphical profile can enable splash on a recognized managed boot layout. Migration regenerates the appropriate initramfs archives and retains the menu entries with destination UUIDs. A customized boot layout requires manual review.

Early graphics, splash shutdown, greeter appearance, touch input and the resulting hardware boot paths require verification on the Orange Pi 3B v2.1. Trademark and redistribution review is required before public release.

[Русский](README.ru.md)
