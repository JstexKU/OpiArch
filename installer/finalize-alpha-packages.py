#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Finalize only a disposable Alpha image in the existing isolated chroot."""
import hashlib
from pathlib import Path
import subprocess
import sys

PIPEWIRE = ("alsa-card-profiles", "libpipewire", "pipewire", "pipewire-audio", "pipewire-pulse")
TOUCH_REPLACEMENTS = {"ghostscript": "10.08.0-1.1", "ijs": "0.35-7.1", "gsfonts": "20200910-6.1", "libraw": "0.22.3-1.1"}
VERSIONS = {"wget": "1.25.0-6.1", "libnewt": "0.52.25-2.1", **dict.fromkeys(PIPEWIRE, "1:1.6.12-1.1"), **TOUCH_REPLACEMENTS}
PACMAN = ("/usr/bin/pacman", "--config", "/run/opiarch-build-pacman.conf",
          "--gpgdir", "/run/opiarch-build-gnupg")


def capture(*args):
    return subprocess.check_output([*PACMAN, *map(str, args)], text=True)


def transaction(*args):
    subprocess.run([*PACMAN, *map(str, args)], check=True)


def inventory():
    return dict(line.split() for line in capture("-Q").splitlines())


def expected_inventory(before, variant):
    if variant not in ("base", "touch") or before.get("linux-aarch64") != "7.3.8-1":
        raise ValueError("Invalid historical input or variant")
    selected = {"wget", "libnewt"} | (set(PIPEWIRE) | TOUCH_REPLACEMENTS.keys() if variant == "touch" else set(PIPEWIRE) & before.keys())
    if before.get("libnewt") != "0.52.25-2" or before.get("libxml2") != "2.15.4-1":
        raise ValueError("Unexpected historical Newt or libxml2 version")
    if variant == "base" and TOUCH_REPLACEMENTS.keys() & before.keys():
        raise ValueError("Unexpected Touch-only replacements in Base")
    expected = before | {name: VERSIONS[name] for name in selected}
    for name in ("linux-aarch64", "libfdk-aac"):
        expected.pop(name, None)
    return selected, expected


def boot_hashes():
    result = {}
    for path in Path("/boot").rglob("*"):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("Unexpected boot payload: " + str(path))
        if path.is_file():
            with path.open("rb") as stream:
                result[str(path).lstrip("/")] = hashlib.file_digest(stream, "sha256").hexdigest()
    return result


def unowned_cleanup(path):
    if not path.exists() and not path.is_symlink():
        return
    if path.is_symlink() or not path.is_file():
        raise ValueError("Unsafe residual stock file: " + str(path))
    owned = subprocess.run([*PACMAN, "-Qo", str(path)], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
    if owned.returncode != 1:
        raise ValueError("Residual stock file still owned or ownership check failed: " + str(path))
    path.unlink()


def finalize(variant):
    # The caller mounts private proc/sys/dev/run and enters the temporary root.
    if not Path("/run/opiarch-build-pacman.conf").is_file():
        raise ValueError("Missing isolated build configuration")
    before_text = capture("-Q")
    before = dict(line.split() for line in before_text.splitlines())
    selected, expected = expected_inventory(before, variant)
    directory = Path("/run/opiarch-packages/third-party")
    candidates = {}
    for path in sorted(directory.glob("*.pkg.tar.zst")):
        name, version = capture("-Qp", path).split()
        if name in candidates or VERSIONS.get(name) != version or not Path(str(path) + ".sig").is_file():
            raise ValueError("Unexpected verified binary: " + path.name)
        candidates[name] = path
    if candidates.keys() != VERSIONS.keys():
        raise ValueError("Incomplete third-party input bundle")
    old_boot = boot_hashes()
    owned = {path.lstrip("/") for path in capture("-Qlq", "linux-aarch64").splitlines()
             if path.startswith("/boot/") and path.lstrip("/") in old_boot}
    residual = {"boot/Image", "boot/initramfs-linux.img", "boot/initramfs-linux-fallback.img",
                "boot/dtbs/rockchip/rk3566-orangepi-3b-v2.1.dtb"}
    allowed = owned | residual
    protected = {name for name in old_boot if "opiarch" in name.lower() or "pciefix" in name.lower()
                 or "u-boot" in name.lower() or name.startswith("boot/extlinux/")}
    if allowed & protected:
        raise ValueError("Stock kernel owns protected boot payload")
    transaction("-U", "--noconfirm", *(candidates[name] for name in sorted(selected)))
    # Standard dependency checks and signed local package verification stay enabled.
    if "libfdk-aac" in inventory():
        transaction("-R", "--noconfirm", "libfdk-aac")
    transaction("-R", "--noconfirm", "linux-aarch64")
    for name in sorted(residual):
        unowned_cleanup(Path("/") / name)
    for name in ("boot/Image", "boot/initramfs-linux.img",
                 "boot/dtbs/rockchip/rk3566-orangepi-3b-v2.1.dtb",
                 "usr/lib/modules/7.3.8-1-aarch64-ARCH"):
        if (Path("/") / name).exists() or (Path("/") / name).is_symlink():
            raise ValueError("Residual stock kernel payload: " + name)
    new_boot = boot_hashes()
    removed = old_boot.keys() - new_boot.keys()
    if not removed <= allowed or new_boot != {name: value for name, value in old_boot.items() if name not in removed}:
        raise ValueError("Unexpected boot payload change")
    after_text = capture("-Q")
    if dict(line.split() for line in after_text.splitlines()) != expected:
        raise ValueError("Unexpected final Alpha package delta")
    transaction("-Dk")
    # Exercise the actual installed binaries in the isolated root, without
    # starting services or accessing audio devices.
    for binary in (["wget", "pipewire", "pipewire-pulse"] if variant == "touch" else ["wget"]):
        subprocess.run(["/usr/bin/" + binary, "--version"], check=True)
    subprocess.run(["/usr/bin/whiptail", "--version"], check=True)
    subprocess.run(["/usr/bin/python", "-I", "-B", "-c", 'import ctypes, _snack; ctypes.CDLL("libnewt.so.0.52")'], check=True)
    Path("/run/opiarch-final-before.txt").write_text(before_text)
    Path("/run/opiarch-final-after.txt").write_text(after_text)
    Path("/run/opiarch-stock-boot-removed.txt").write_text("".join(name + "\n" for name in sorted(removed)))


if __name__ == "__main__":
    finalize(sys.argv[1])
