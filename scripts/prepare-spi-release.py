#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Publisher-only scoped release. Never ship either private dump or signing key."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def create(original, image, fingerprint, destination, *, sd=False):
    if original.stat().st_size != 16777216 or image.stat().st_size != 1775104 or destination.exists():
        raise ValueError("unexpected SPI inputs or existing release")
    raw = original.read_bytes()
    candidate = image.read_bytes()

    def sha(data):
        return hashlib.sha256(data).hexdigest()

    if (len(raw) != 16777216 or len(candidate) != 1775104 or sha(raw) != os.environ["OPIARCH_SPI_EXPECTED"]
            or sha(raw[:1775104]) != "b5b22e669a3c911abbdc210bbe1380eb2a955c079389f01e85c1644d36dab84f"
            or sha(candidate) != "4bcba12431dbb8ed1c5140e8307b39b68f7e66a494e9f2670cf87107bcf07c12"):
        raise ValueError("unrecognized SPI state or candidate")
    policy = {"schema": 1, "purpose": "opiarch-spi-release", "scope": "opiarch-owner-acceptance-v1",
              "version": "2026.01", "compatible": "xunlong,orangepi-3b-v2.1", "soc": "rockchip,rk3566",
              "nor": "spi4.0", "capacity": len(raw), "erase_size": 4096, "erase_start": 0,
              "erase_extent": 0x1b2000, "candidate_sha256": sha(candidate), "candidate_bytes": len(candidate),
              "recovery": "2026.01-opiarch-ram-recovery-1c4495317d5c+", "original_sha256": [sha(raw)]}
    if sd:
        policy["scope"] = "opiarch-sd-owner-v1"
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        folder = Path(tmp) / "release"
        folder.mkdir(mode=0o700)
        manifest = folder / "spi-policy.json"
        manifest.write_text(json.dumps(policy, indent=2) + "\n")
        binary = Path(tmp) / "u-boot-rockchip-spi.bin"
        binary.write_bytes(candidate)
        for path in (manifest, binary):
            sig = folder / (path.name + ".sig")
            subprocess.run(["gpg", "--local-user", fingerprint, "--output", str(sig), "--detach-sign", str(path)], check=True)
            result = subprocess.check_output(["gpg", "--status-fd", "1", "--verify", str(sig), str(path)], text=True)
            valid = [line.split() for line in result.splitlines() if line.startswith("[GNUPG:] VALIDSIG ")]
            if len(valid) != 1 or fingerprint not in (valid[0][2], valid[0][-1]):
                raise ValueError("wrong release signer")
        folder.rename(destination)


if __name__ == "__main__":
    if len(sys.argv) != 4 and not (len(sys.argv) == 5 and sys.argv[4] == "--sd"):
        sys.exit("Expected ORIGINAL IMAGE RELEASE_FINGERPRINT [--sd]")
    sd = len(sys.argv) == 5
    create(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3],
           Path("spi-sd-release" if sd else "spi-release"), sd=sd)
