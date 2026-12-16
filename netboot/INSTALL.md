# Install OpiArch Alpha 2 from microSD

Download one netinstall image, its .sig and owner-public.asc from the same release. Replace base with touch for Touch. Use GnuPG, Zstandard and a spare microSD of at least 16 GB. On Windows use Gpg4win, zstd.exe and PowerShell.

```
gpg --show-keys --fingerprint owner-public.asc
```

Continue only if this fingerprint matches. A30BF37012B0B7661B338760BE1435946A58BC9B

```
gpg --import owner-public.asc
gpg --verify opiarch-base-netinstall-aarch64.img.zst.sig opiarch-base-netinstall-aarch64.img.zst
```

After successful signature verification, decompress the image.

```
zstd -d opiarch-base-netinstall-aarch64.img.zst
```

**Linux.** In GNOME Disks identify the spare card by size and model. Unmount its partitions, choose Restore Disk Image and select the IMG. This erases the selected card.

**Windows.** In Raspberry Pi Imager choose Use custom, select the IMG and the spare microSD. Skip OS customisation. Write and verify. Decline any Windows prompts to format partitions.

Safely eject the card and insert it into a powered-off Orange Pi 3B v2.1. Connect a display, keyboard and Ethernet with internet access and DHCP. Power on and wait for installation and automatic reboot. Restore network access after a disconnect. The root archive download resumes and incomplete package transactions restart. In the wizard create an administrator and select language, timezone and profile. SPI installation and migration are optional. Stay on microSD for the first check.
