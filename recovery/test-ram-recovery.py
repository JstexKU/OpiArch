# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the actual candidate and ensure common unsafe substitutions fail."""
from pathlib import Path
import hashlib
import shutil
import subprocess
import sys
import struct
import runpy
import tempfile

source = Path(sys.argv[1]).resolve()
crc = runpy.run_path(str(Path(__file__).with_name("check-ram-recovery.py")))["rockchip_crc"]
checker = Path(__file__).with_name("check-ram-recovery.py")
def run(path, expect):
    result = subprocess.run([sys.executable, str(checker), str(path)],
                            capture_output=True, text=True)
    if (result.returncode == 0) != expect:
        raise AssertionError(result.stdout + result.stderr)

def refresh(root):
    with (root / "SHA256SUMS").open("w") as manifest:
        for path in sorted(root.iterdir()):
            if path.name != "SHA256SUMS":
                manifest.write(hashlib.sha256(path.read_bytes()).hexdigest() + "  " + path.name + "\n")

run(source, True)
with tempfile.TemporaryDirectory() as work:
    root = Path(work) / "candidate"
    for case in ("tamper", "extra", "wrong-boot", "wrong-marker", "wrong-fit", "wrong-container", "wrong-entry", "wrong-usb-payload", "wrong-crc"):
        shutil.copytree(source, root)
        if case == "tamper":
            with (root / "u-boot-rockchip-usb472.bin").open("ab") as f:
                f.write(b"x")
        elif case == "extra":
            (root / "u-boot-rockchip-spi.bin").write_bytes(b"not allowed")
        elif case == "wrong-boot":
            p = root / "uboot.config"
            p.write_text(p.read_text().replace("bootflow scan -b mmc1", "bootflow scan -b"))
            refresh(root)
        elif case == "wrong-marker":
            (root / "version-marker.txt").write_text("-wrong\n")
            refresh(root)
        elif case == "wrong-fit":
            p = root / "u-boot-rockchip-usb472.bin"
            p.write_bytes(b"\0" * p.stat().st_size)
            refresh(root)
        elif case == "wrong-container":
            p = root / "opiarch-rk3566-ram-loader.bin"
            p.write_bytes(b"BOOT" + b"\0" * p.stat().st_size)
            refresh(root)
        elif case in ("wrong-entry", "wrong-usb-payload", "wrong-crc"):
            p = root / "opiarch-rk3566-ram-loader.bin"
            data = bytearray(p.read_bytes())
            entry = struct.unpack_from("<I", data, 32)[0]
            if case == "wrong-entry":
                struct.pack_into("<I", data, entry + 45, len(data))
            elif case == "wrong-usb-payload":
                payload = struct.unpack_from("<I", data, entry + 45)[0]
                data[payload] ^= 1
            if case == "wrong-crc":
                data[-1] ^= 1
            else:
                # A valid outer CRC must not mask corrupt entries/payloads.
                struct.pack_into("<I", data, len(data) - 4, crc(data[:-4]))
            p.write_bytes(data)
            refresh(root)
        run(root, False)
        shutil.rmtree(root)
print("Recovery artifact validation: positive and nine negative cases PASS")
