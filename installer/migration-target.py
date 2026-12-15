#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Pure target policy and offline destination finalization; no raw device writes."""
import argparse
import gzip
import mmap
import importlib.machinery
import importlib.util
import json
import re
from pathlib import Path
import subprocess
import uuid

GIB = 1024**3
MIB = 1024**2
KERNEL_RELEASES = {
    "Image-opiarch-pciefix": "7.3.8-opiarch-pciefix",
    "Image": "7.3.8-1-aarch64-ARCH",
}
POLICY = {
    "sd": {"embed_loader": True, "boot_path": "SD loader in user area; actual boot path unverified"},
    "nvme": {"embed_loader": False, "boot_path": "compatible SPI U-Boot required"},
    "emmc": {"embed_loader": True, "boot_path": "SD/eMMC loader in user area; actual boot path unverified"},
}


def plan(medium, source_bytes, destination_bytes):
    if medium not in POLICY:
        raise ValueError("unsupported target medium")
    # Conservative: do not infer shrinkability from compressed used bytes.
    if source_bytes < 2*GIB or destination_bytes < source_bytes + 512*MIB:
        raise ValueError("target must exceed source image capacity by at least 512 MiB")
    return {"medium": medium, "source_bytes": source_bytes,
            "destination_bytes": destination_bytes, **POLICY[medium],
            "first_partition_sector": 32768, "root_start_sector": 2129920,
            "physical_write_available": False}


def load_layout():
    loader = importlib.machinery.SourceFileLoader("layout", str(Path(__file__).with_name("image-layout.py")))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def require_mount(path, fs, fsroot):
    if run("findmnt", "-n", "-o", "FSTYPE", "--mountpoint", str(path)) != fs:
        raise ValueError("unexpected destination filesystem")
    if run("findmnt", "-n", "-o", "FSROOT", "--mountpoint", str(path)) != fsroot:
        raise ValueError("unexpected destination subvolume")
    if "rw" not in run("findmnt", "-n", "-o", "OPTIONS", "--mountpoint", str(path)).split(","):
        raise ValueError("destination is not writable")
    return run("findmnt", "-n", "-o", "UUID", "--mountpoint", str(path))


def menu_for(config, old_root, old_boot, new_root, new_boot):
    layout = load_layout()
    config = re.sub(r" opiarch\.bootcfg=" + re.escape(old_boot) + r"$", "", config, flags=re.M | re.I)
    sections = re.split(r"(?m)(?=^LABEL )", config)
    header = sections[0]
    defaults = re.findall(r"^DEFAULT ([a-z0-9-]+)$", header, re.M | re.I)
    if len(defaults) != 1:
        raise ValueError("unexpected boot default")
    rows = {}
    for stanza in sections[1:]:
        label = stanza.splitlines()[0].removeprefix("LABEL ")
        if label in rows:
            raise ValueError("duplicate boot label")
        rows[label] = stanza
    if defaults[0] not in rows:
        raise ValueError("missing default boot entry")
    splash = "pciefix-text" in rows
    old_fstab, expected = layout.configs(old_root, old_boot, splash=splash, stock="arch" in rows)
    new_fstab, new_menu = layout.configs(new_root, new_boot, splash=splash, stock="arch" in rows)
    expected_rows = re.split(r"(?m)(?=^LABEL )", expected)[1:]
    labels = {row.splitlines()[0].removeprefix("LABEL "): row.strip() for row in expected_rows}
    for name in rows.keys() - labels.keys() - {"opiarch-edid"}:
        if re.fullmatch(r"recovery-[0-9a-f]{24}", name):
            continue
        if not re.fullmatch(r"nvme-[0-9a-f]{32}", name) or defaults[0] == name:
            raise ValueError("unsupported custom boot entry")
        suffix = name.removeprefix("nvme-")
        expected_assets = [f"  {field} /opiarch-nvme/{suffix}/{field.lower()}"
                           for field in ("LINUX", "INITRD", "FDT")]
        stanza = rows[name].strip().splitlines()
        prefix = ["LABEL " + name, "  MENU LABEL OpiArch on NVMe", *expected_assets]
        if (len(stanza) != 6 or stanza[:5] != prefix or
                not stanza[5].startswith("  APPEND root=UUID=" + str(uuid.UUID(hex=suffix)) + " rootflags=subvol=@ ")):
            raise ValueError("unexpected auxiliary NVMe boot entry")
    if any(rows.get(name, "").strip() != row for name, row in labels.items()):
        raise ValueError("custom base boot entry requires manual review")
    edid = rows.get("opiarch-edid")
    if edid:
        fields = {}
        for line in edid.splitlines()[1:]:
            key, _, value = line.strip().partition(" ")
            if key in {"LINUX", "INITRD", "FDT", "APPEND"}:
                if key in fields:
                    raise ValueError("duplicate EDID boot field")
                fields[key] = value
        custom = re.fullmatch(r"/opiarch-edid/([0-9a-f]{64})\.img", fields.get("INITRD", ""))
        options = [arg for arg in fields.get("APPEND", "").split() if arg.startswith("drm.edid_firmware=")]
        if (not custom or len(options) != 1 or not re.fullmatch(
                r"drm\.edid_firmware=[a-zA-Z0-9-]+:edid/opiarch-" + custom[1] + r"\.bin", options[0])
                or fields.get("LINUX") != "/Image-opiarch-pciefix" or fields.get("FDT") != layout.PATCH_DTB):
            raise ValueError("unexpected EDID boot entry")
        base_args = " ".join(arg for arg in fields["APPEND"].split() if arg != options[0])
        if base_args not in {line.strip().removeprefix("APPEND ") for name, row in labels.items()
                             if name.startswith("pciefix") for line in row.splitlines()
                             if line.strip().startswith("APPEND ")}:
            raise ValueError("unexpected EDID root arguments")
        new_menu += edid.replace("root=UUID=" + str(uuid.UUID(old_root)) + " ",
                                 "root=UUID=" + str(uuid.UUID(new_root)) + " ").rstrip() + "\n"
    if defaults[0] in labels.keys() | ({"opiarch-edid"} if edid else set()):
        new_menu = new_menu.replace("DEFAULT pciefix\n", "DEFAULT " + defaults[0] + "\n", 1)
    return old_fstab, new_fstab, new_menu


def validate_fstab(data, template):
    """Match only the stock mount roles and mount semantics."""
    def rows(content):
        result = {}
        for raw in content.splitlines():
            line = re.split(r"\s+#", raw, maxsplit=1)[0].strip()
            if not line or line.startswith("#"):
                continue
            fields = line.split()
            if not 4 <= len(fields) <= 6:
                raise ValueError("invalid fstab row")
            device, target, filesystem, options, *checks = fields
            if target in result or not re.fullmatch(r"UUID=[A-Fa-f0-9-]+", device):
                raise ValueError("unexpected fstab mount source or duplicate mount point")
            modes = options.split(",")
            keys = [mode.split("=", 1)[0] for mode in modes]
            if len(keys) != len(set(keys)) or not all(keys):
                raise ValueError("duplicate or empty fstab option")
            modes = [("subvol=" + mode.removeprefix("subvol=/") if mode.startswith("subvol=/@") else
                      "umask=" + mode[6:].zfill(4) if re.fullmatch(r"umask=[0-7]{1,4}", mode) else mode)
                     for mode in modes]
            if "defaults" in modes:
                modes.remove("defaults")
            if "rw" not in modes and "ro" not in modes:
                modes.append("rw")
            for index in range(len(checks), 2):
                checks.append("0")
            if any(not match.isascii() or not match.isdecimal() for match in checks):
                raise ValueError("invalid fstab check fields")
            result[target] = (device.lower(), filesystem, frozenset(modes), tuple(map(int, checks)))
        return result

    try:
        if len(data) > 32768 or "\x00" in data or rows(data) != rows(template):
            raise ValueError("mounts differ from the stock layout")
    except ValueError as exc:
        raise ValueError(f"custom source fstab requires manual review ({exc})") from None


def boot_release(archive, root, kernel):
    listing = run("lsinitcpio", "-l", str(archive))
    releases = set(re.findall(r"(?:^|\s)(?:usr/)?lib/modules/([a-zA-Z0-9_.+-]+)(?:/|\s|$)", listing, re.M))
    if len(releases) != 1:
        raise ValueError("could not identify the initramfs ABI: " + archive.name)
    release, = releases
    modules = root / "usr/lib/modules" / release
    if not (modules / "modules.dep").is_file() or not modules.resolve().is_relative_to(root):
        raise ValueError("initramfs does not match the available modules: " + archive.name)
    banner = b"Linux version " + release.encode("ascii") + b" "
    if kernel.stat().st_size > 256*MIB:
        raise ValueError("kernel file exceeds image verification bound")
    with kernel.open("rb") as stream:
        compressed = stream.read(2) == b"\x1f\x8b"
        stream.seek(0)
        if compressed:
            with gzip.GzipFile(fileobj=stream) as unpacked:
                matched = banner in unpacked.read(48*MIB)
        else:
            with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                matched = data.find(banner) >= 0
    if not matched:
        raise ValueError("kernel and initramfs releases do not match")



def finalize(top, boot, medium, source_root_uuid, source_boot_uuid, *, configured=True, verify_initramfs=False):
    """Only invoked by the disposable CI target harness until physical gates pass."""
    if medium not in POLICY:
        raise ValueError("unsupported medium")
    top, boot = Path(top).resolve(), Path(boot).resolve()
    if top == boot or top.is_relative_to(boot) or boot.is_relative_to(top):
        raise ValueError("overlapping destination mounts")
    root_uuid = require_mount(top, "btrfs", "/")
    boot_uuid = require_mount(boot, "vfat", "/")
    if uuid.UUID(root_uuid) == uuid.UUID(source_root_uuid) or boot_uuid.upper() == source_boot_uuid.upper():
        raise ValueError("destination UUID collision")
    root = top / "@"
    if (root / "var/lib/opiarch/setup-complete").is_file() != configured:
        raise ValueError("copied setup state does not match the scenario")
    for path in (root, root / "etc", root / "var", root / "var/lib", root / "var/lib/opiarch",
                 boot / "extlinux"):
        if not path.is_dir() or path.is_symlink():
            raise ValueError("unsafe destination configuration path")
    fstab = root / "etc/fstab"
    extlinux = boot / "extlinux/extlinux.conf"
    if fstab.is_symlink() or extlinux.is_symlink():
        raise ValueError("unsafe boot configuration")
    old_fstab, new_fstab, new_extlinux = menu_for(extlinux.read_text(), source_root_uuid, source_boot_uuid,
                                                root_uuid, boot_uuid)
    validate_fstab(fstab.read_text(), old_fstab)
    archives = set()
    kernel_path = None
    for key, name in re.findall(r"(?m)^  (LINUX|INITRD|FDT) /([a-zA-Z0-9./_-]+)$", new_extlinux):
        path = boot / name
        if (not path.resolve().is_relative_to(boot) or not path.is_file()
                or path.is_symlink() or not path.stat().st_size):
            raise ValueError("missing boot file: " + name)
        if key == "LINUX":
            kernel_path = path
        elif key == "INITRD":
            archives.add((path, kernel_path))
    # Derive required module trees from the validated, retained boot entries.
    # Older images still require both trees; OpiArch-only images require one.
    for path, kernel in archives:
        if kernel is None or kernel.name not in KERNEL_RELEASES:
            raise ValueError("unexpected kernel in retained boot entry")
        modules = root / "usr/lib/modules" / KERNEL_RELEASES[kernel.name]
        if (not modules.resolve().is_relative_to(root) or
                not (modules / "modules.dep").is_file()):
            raise ValueError("missing matching module tree")
        if verify_initramfs:
            boot_release(path, root, kernel)
    for directory in ("etc/systemd/system/multi-user.target.wants", "usr/share/opiarch"):
        parent = root / directory
        if parent.resolve() != parent:
            raise ValueError("unsafe destination configuration parent")
    (root / "etc/fstab").write_text(new_fstab)
    (boot / "extlinux/extlinux.conf").write_text(new_extlinux)
    marker = root / "usr/share/opiarch/sd-layout-v1"
    if medium != "sd" and marker.is_file() and not marker.is_symlink():
        marker.unlink()
    (root / "var/lib/opiarch/sd-expanded").unlink(missing_ok=True)
    # Remove only the known enable symlink, never an arbitrary service.
    link = root / "etc/systemd/system/multi-user.target.wants/opiarch-expand.service"
    if link.is_symlink():
        if str(link.readlink()) != "/etc/systemd/system/opiarch-expand.service":
            raise ValueError("unexpected expansion unit link")
        link.unlink()
    elif link.exists():
        raise ValueError("unexpected expansion unit file")
    record = {"medium": medium, "root_uuid": root_uuid, "boot_uuid": boot_uuid,
              "boot_path": POLICY[medium]["boot_path"], "physical_boot_verified": False}
    destination = root / "var/lib/opiarch/migration.json"
    if destination.is_symlink():
        raise ValueError("unsafe destination migration record")
    destination.write_text(json.dumps(record, indent=2) + "\n")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("medium", choices=POLICY)
    parser.add_argument("source_bytes", type=int)
    parser.add_argument("destination_bytes", type=int)
    args = parser.parse_args()
    print(json.dumps(plan(args.medium, args.source_bytes, args.destination_bytes), indent=2))


if __name__ == "__main__":
    main()
