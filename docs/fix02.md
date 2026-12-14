# OPI-010-FIX-02 physical acceptance candidate

Based on physical Touch acceptance of 8463683 (CI 48163040902). SD expansion, Phosh, touch, keyboard, analog sound, SSH, Wi-Fi 5 GHz and signed package installation worked. Bluetooth discovery worked, pairing and HDMI audible output remain unconfirmed. Both settings apps were verified manually. The local wizard required Enter and a separate sudo configure step; the new local tty1 path continues only for a newly created administrator. Interrupted setup still requires normal authenticated login and sudo configure. SSH bootstrap is unchanged.

Fresh images use NetworkManager alone, resolved and Bluetooth enabled. The failed Berlin mirror is omitted; sudo opiarch-mirrors ranks reachable official ALARM mirrors by database request latency (not freshness or throughput). Package signatures remain enabled.

The exact four physical-reference firmware SHA256 hashes are in firmware/confirmed.sha256. Payloads are not included in CI images. With a trusted reference NVMe mounted read-only, run sudo opiarch-install-firmware /mnt/reference/usr/lib/firmware/brcm and reboot. No package ownership changes. The installer refuses mismatches and path conflicts.

Touch adds gnome-control-center and phosh-mobile-settings in a full signed transaction. The candidate must preserve the entire boot partition, loader gap and kernel package versions. Base remains CLI. Retest both on spare SD before migration; do not overwrite the working NVMe.
