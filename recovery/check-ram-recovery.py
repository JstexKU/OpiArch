# SPDX-License-Identifier: GPL-3.0-only
"""Validate the local engineering artifact, not release authenticity or hardware."""
import hashlib
from pathlib import Path
import re
import sys
import struct

FILES = set("""u-boot-rockchip-usb471.bin u-boot-rockchip-usb472.bin
opiarch-rk3566-ram-loader.bin simple-bin-usb471.map simple-bin-usb472.map
uboot.config RK3566-RAM.ini build-ram-recovery.sh check-ram-recovery.py
ram-recovery.md ram-recovery.ru.md rkbin-LICENSE.TXT uboot-Licenses-README
uboot-source.tar.gz firmware-inputs.sha256 uboot-commit.txt rkbin-commit.txt
opiarch-commit.txt version-marker.txt compiler.txt""".split())


def require(condition, message):
    if not condition:
        raise ValueError(message)



def rockchip_crc(data):
    # Rockchip RKBoot CRC_32 uses 0x04c10db7, not IEEE 0x04c11db7.
    table = []
    for n in range(256):
        crc = n << 24
        for _ in range(8):
            crc = ((crc << 1) ^ (0x04c10db7 if crc & 0x80000000 else 0)) & 0xffffffff
        table.append(crc)
    crc = 0
    for byte in data:
        crc = ((crc << 8) & 0xffffffff) ^ table[(crc >> 24) ^ byte]
    return crc


def check_container(packed, tpl, spl):
    # Packed layouts from rkdeveloptool RKBoot.h / RKBoot.cpp.
    # NEWIDB emits LDR-space with an extra UsbHead record; db consumes
    # only the USB471 and USB472 tables, not the flash loader records.
    require(len(packed) >= 106, "truncated RKBOOT container")
    tag = packed[:4]
    require(tag in (b"BOOT", b"LDR "), "invalid RKBOOT tag")
    require(struct.unpack_from("<H", packed, 4)[0] == 102,
            "wrong RKBOOT header size")
    require(struct.unpack_from("<I", packed, 21)[0] == 0x33353638,
            "wrong RK3568 family chip code")
    require(packed[44] == 1, "unexpected RKBOOT RC4 flag")
    end = len(packed) - 4
    require(rockchip_crc(packed[:end]) == struct.unpack_from("<I", packed, end)[0],
            "RKBOOT CRC mismatch")
    tables = []
    metadata_end = 102
    for header_offset, kind, expected_counts in ((25, 1, (1, 2)), (31, 2, (1,)), (37, 4, (2, 3))):
        count, start, stride = struct.unpack_from("<BIB", packed, header_offset)
        require(count in expected_counts and stride == 57 and start == metadata_end,
                "unexpected RKBOOT entry table")
        metadata_end = start + count * stride
        require(metadata_end <= end, "RKBOOT table out of bounds")
        tables.append((kind, start, count))
    require((tables[0][2], tables[2][2]) == ((2, 3) if tag == b"LDR " else (1, 2)),
            "RKBOOT tag/table count mismatch")
    groups = {}
    ranges = []
    for kind, start, count in tables:
        entries = []
        for i in range(count):
            offset = start + i * 57
            require(packed[offset] == 57 and struct.unpack_from("<I", packed, offset + 1)[0] == kind,
                    "invalid RKBOOT entry type or size")
            name = packed[offset + 5:offset + 45].decode("utf-16-le").split("\0", 1)[0]
            begin, size, delay = struct.unpack_from("<III", packed, offset + 45)
            require(size > 0 and metadata_end <= begin <= end and size <= end - begin,
                    "RKBOOT payload out of bounds")
            ranges.append((begin, begin + size))
            entries.append((name, packed[begin:begin + size], delay))
        groups[kind] = entries
    ranges.sort()
    require(all(a[1] <= b[0] for a, b in zip(ranges, ranges[1:])),
            "overlapping RKBOOT payloads")
    usb471 = groups[1]
    if tag == b"LDR ":
        name, header, _ = usb471[0]
        require(name == "UsbHead" and len(header) == 2048 and header[:4] == b"RKNS",
                "invalid NEWIDB USB header")
        usb471 = usb471[1:]
        require([e[0] for e in groups[4]] == ["FlashHead", "FlashData", "FlashBoot"],
                "unexpected flash entry names")
    else:
        require([e[0] for e in groups[4]] == ["FlashData", "FlashBoot"],
                "unexpected flash entry names")
    for kind, entry, raw in (("USB471", usb471[0], tpl), ("USB472", groups[2][0], spl)):
        name, payload, _ = entry
        # The merger may zero-pad a payload to its block alignment.
        require(payload.startswith(raw) and len(payload) - len(raw) < 2048 and
                not any(payload[len(raw):]), kind + " payload mismatch")
        print(f"{kind}: {name}, {len(raw)} source bytes, {len(payload)} packed bytes")
    print(f"RKBOOT {tag.decode()!r}: entry tables, CRC and RAM payloads PASS")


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
    check_container(packed, tpl, spl)
    return "RAM recovery artifact integrity/layout PASS (not physical acceptance)"


if __name__ == "__main__":
    try:
        print(check(Path(sys.argv[1])))
    except (OSError, ValueError, IndexError) as exc:
        sys.exit(str(exc))
