# SPDX-License-Identifier: GPL-3.0-only
"""Validate the local engineering artifact, not release authenticity or hardware."""
import hashlib
from pathlib import Path
import re
import sys

FILES = set("""u-boot-rockchip-usb471.bin u-boot-rockchip-usb472.bin
opiarch-rk3566-ram-loader.bin simple-bin-usb471.map simple-bin-usb472.map
uboot.config RK3566-RAM.ini build-ram-recovery.sh check-ram-recovery.py
ram-recovery.md ram-recovery.ru.md rkbin-LICENSE.TXT uboot-Licenses-README
uboot-source.tar.gz firmware-inputs.sha256 uboot-commit.txt rkbin-commit.txt
opiarch-commit.txt version-marker.txt compiler.txt""".split())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check(root):
    require({p.name for p in root.iterdir()} == FILES | {"SHA256SUMS"},
            "unexpected/missing artifact entry")
    require(all(p.is_file() and not p.is_symlink() for p in root.iterdir()),
            "non-regular file in artifact")
    seen = set()
    for line in (root / "SHA256SUMS").read_text().splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9._-]+)", line)
        require(match is not None, "malformed checksum")
        digest, name = match.groups()
        require(name in FILES and name not in seen, "unexpected/duplicate checksum")
        require(hashlib.sha256((root / name).read_bytes()).hexdigest() == digest,
                "checksum mismatch: " + name)
        seen.add(name)
    require(seen == FILES, "incomplete manifest")
    require((root / "uboot-commit.txt").read_text().strip() ==
            "127a42c7257a6ffbbd1575ed1cbaa8f5408a44b3", "wrong U-Boot revision")
    require((root / "rkbin-commit.txt").read_text().strip() ==
            "98f106532c684c1741c10d027566bfd3662a4698", "wrong rkbin revision")
    revision = (root / "opiarch-commit.txt").read_text().strip()
    require(re.fullmatch(r"[0-9a-f]{40}", revision), "wrong OpiArch revision")
    marker = (root / "version-marker.txt").read_text().strip()
    require(marker == "-opiarch-ram-recovery-" + revision[:12], "wrong marker")
    config = (root / "uboot.config").read_text()
    lines = set(config.splitlines())
    for name in ("TARGET_ORANGEPI_3B_RK3566", "ROCKCHIP_MASKROM_IMAGE",
                 "ROCKCHIP_EXTERNAL_TPL", "SPL_RAM_DEVICE", "SPL_LOAD_FIT",
                 "SPL_ATF", "ENV_IS_NOWHERE", "CMD_BOOTFLOW_FULL",
                 "BOOTSTD_FULL", "USE_BOOTCOMMAND"):
        require("CONFIG_" + name + "=y" in lines, "missing " + name)
    require(not re.search(r"^CONFIG_(ENV_IS_IN_.*|ROCKCHIP_SPI_IMAGE|CMD_SAVEENV|BOOTCOUNT_LIMIT)=y$", config, re.M),
            "persistent environment or ordinary SPI output enabled")
    require('CONFIG_BOOTCOMMAND="bootflow scan -b mmc1"' in lines, "wrong boot path")
    require('CONFIG_LOCALVERSION="' + marker + '"' in lines, "wrong local version")
    require("rk3566-orangepi-3b-v2.1" in config, "missing v2.1 board")
    tpl = (root / "u-boot-rockchip-usb471.bin").read_bytes()
    spl = (root / "u-boot-rockchip-usb472.bin").read_bytes()
    packed = (root / "opiarch-rk3566-ram-loader.bin").read_bytes()
    require(len(tpl) > 0 and len(spl) > 0 and len(packed) > len(spl),
            "missing/truncated payload")
    require(hashlib.sha1(b"blob " + str(len(tpl)).encode() + b"\0" + tpl).hexdigest() ==
            "0c5ae55592c64c04df4742e5815171a023c94d7e", "unexpected DDR payload")
    match = re.search(r"^CONFIG_SPL_LOAD_FIT_ADDRESS=(0x[0-9a-fA-F]+)$", config, re.M)
    require(match is not None, "missing FIT address")
    offset = int(match.group(1), 16)  # RK3568 CFG_SYS_SDRAM_BASE=0
    require(offset > 0 and spl[offset:offset+4] == b"\xd0\x0d\xfe\xed",
            "missing FIT at configured RAM offset")
    require(marker.encode() in spl, "recovery version absent from USB472")
    require(packed[:4] == b"BOOT" and tpl in packed and spl in packed,
            "packed container does not contain both raw RAM payloads")
    return "RAM recovery artifact integrity/layout PASS (not physical acceptance)"


if __name__ == "__main__":
    try:
        print(check(Path(sys.argv[1])))
    except (OSError, ValueError, IndexError) as exc:
        sys.exit(str(exc))
