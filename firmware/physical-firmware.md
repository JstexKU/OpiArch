# Practical firmware acceptance — existing working files

Use the exact four files from the current working test SD. Do not substitute
the Manjaro package or a mirror. Default remains direct local copying, not a
new package. The optional local package recipe remains available for users
who want Pacman ownership. Both must avoid forced overwrite.

On the existing working board, before reimaging anything, record hashes:

    sha256sum /usr/lib/firmware/brcm/brcmfmac43456-sdio.* /usr/lib/firmware/brcm/BCM4345C5.hcd

On the main Arch PC, copy the four exact files to a private directory
using the working board's SSH connection. Keep a second copy and record
SHA256. Preserve the current working SD and original NVMe. Use accepted
Base/Touch from CI 48163040902 on a separate test card. No new firmware
image has been built because the actual device files are not available
to CI.

On the fresh test SD, copy the firmware directory privately and run
the scripts from this branch:

    python3 firmware/check-pacman-paths.py --fresh
    sudo bash firmware/install-local.sh ~/opiarch-firmware-source

The preflight checks the actual Pacman local database and filesystem,
including compressed alternatives; the installer refuses existing
different contents or symlinks. No network package installation, no
signature policy changes, no kernel compilation. Reboot with Ethernet
or console access available. Check nmcli device status, Wi-Fi scanning
and association, Bluetooth controller and pairing, and kernel log errors.

The targeted CI reads the accepted image copies without modifying them.
Synthetic signed Pacman transactions test an unrelated Broadcom upgrade
and the rejection of a future package which claims an existing local
file. This is not a full rolling repository upgrade or proof of future
compatibility. Never use --overwrite to hide a conflict; inspect the
new official package and compare its content before deciding what to
replace. Keep a backup of the working four files. No system-wide IgnorePkg.

## Русский

Рабочий набор не заменяем. Base/Touch из CI 48163040902 остаются
кандидатами для испытаний. Локально копируем четыре файла с эталонной
карты, сверяем SHA256 и устанавливаем на отдельную свежую SD после
проверки путей в базе Pacman. CI проверяет обновление и конфликт на
синтетических подписанных пакетах, не меняет образы и не пересобирает
ядро. Полный pacman -Syu и реальная приёмка на плате ещё предстоят.
