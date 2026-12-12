# SPDX-License-Identifier: GPL-3.0-only
"""Inspect package tar metadata without installing or extracting to the host."""
import argparse
import pathlib
import subprocess
import tarfile

release = "7.3.8-opiarch-pciefix"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("package")
parser.add_argument("--otp", action="store_true", help="require the OTP build and its packaged module")
args = parser.parse_args()
prefix = f"usr/lib/modules/{release}/"
required = {
    ".PKGINFO", ".BUILDINFO", ".MTREE",
    "boot/Image-opiarch-pciefix",
    "boot/dtbs/rockchip/rk3566-orangepi-3b-v2.1-pciefix.dtb",
    "etc/mkinitcpio.d/linux-opiarch.preset",
    f"usr/lib/initcpio/{release}",
    prefix + "pkgbase", prefix + "modules.dep", prefix + "modules.dep.bin",
    prefix + "modules.alias", prefix + "modules.builtin",
}
if args.otp:
    required.add(prefix + "kernel/drivers/nvmem/nvmem-rockchip-otp.ko")
seen = set()
modules = 0
def check(condition, message):
    if not condition:
        raise ValueError(message)

with subprocess.Popen(["zstd", "-dc", args.package], stdout=subprocess.PIPE) as proc:
    try:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as archive:
            for entry in archive:
                name = entry.name.removeprefix("./").rstrip("/")
                if name in ("", "."):
                    continue
                path = pathlib.PurePosixPath(name)
                check(not path.is_absolute() and ".." not in path.parts, f"unsafe path: {name}")
                check(name not in seen, f"duplicate: {name}")
                seen.add(name)
                check(entry.uid == entry.gid == 0, f"non-root ownership: {name}")
                check(entry.isdir() or entry.isfile(), f"unexpected entry type: {name}")
                check(not entry.mode & 0o6022, f"unsafe mode: {name}")
                if entry.isdir():
                    continue
                check(name in required or name.startswith(prefix), f"unexpected file: {name}")
                if name.endswith((".ko", ".ko.zst", ".ko.xz", ".ko.gz")):
                    modules += 1
                if name == ".PKGINFO":
                    info = archive.extractfile(entry).read().decode().splitlines()
                    version = "7.3.8-2" if args.otp else "7.3.8-1"
                    for value in ("pkgname = linux-opiarch", f"pkgver = {version}", "arch = aarch64"):
                        check(value in info, f"missing metadata: {value}")
                if name == "boot/Image-opiarch-pciefix":
                    header = archive.extractfile(entry).read(64)
                    check(header[56:60] == b"ARM\x64", "invalid ARM64 Image header")
                if name.endswith("-pciefix.dtb"):
                    check(archive.extractfile(entry).read(4) == b"\xd0\x0d\xfe\xed", "invalid DTB header")
                if name == prefix + "pkgbase":
                    check(archive.extractfile(entry).read().strip() == b"linux-opiarch", "bad pkgbase")
                if name in (prefix + "modules.dep", prefix + "modules.dep.bin"):
                    check(entry.size > 0, f"empty dependency index: {name}")
                if name in required:
                    check(entry.mode & 0o777 == 0o644, f"unexpected file mode: {name}")
        # Drain trailing tar padding before waiting for the producer.
        while proc.stdout.read(1024 * 1024):
            pass
        check(proc.wait() == 0, "zstd decompression failed")
    except BaseException:
        proc.kill()
        raise

check(required <= seen, f"missing required files: {required - seen}")
check(modules > 0, "no kernel modules")
print(f"Package checks passed: {modules} kernel modules, {len(seen)} entries; installation not tested")
