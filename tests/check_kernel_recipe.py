# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import subprocess
import sys
root = Path(__file__).resolve().parents[1]
kernel = root / "kernel"
for name in ("PKGBUILD", "linux-opiarch.preset"):
    subprocess.run(["bash", "-n", str(kernel / name)], check=True)
recipe = (kernel / "PKGBUILD").read_text()
assert "arch=('aarch64')" in recipe
assert "conflicts=" not in recipe and "replaces=" not in recipe
assert "SKIP" not in recipe
assert "/boot/Image-opiarch-pciefix" in recipe
assert "/usr/lib/initcpio/$release" in recipe
preset = (kernel / "linux-opiarch.preset").read_text()
assert 'ALL_kver="/boot/Image-opiarch-pciefix"' in preset
assert 'default_image="/boot/initramfs-opiarch-pciefix.img"' in preset
inputs = [kernel / n for n in ("config-final", "rockchip-pcie-fix.patch", "sources.sha256")]
if any(p.exists() for p in inputs):
    subprocess.run([sys.executable, str(kernel / "check_inputs.py")], check=True)
else:
    result = subprocess.run([sys.executable, str(kernel / "check_inputs.py")], capture_output=True, text=True)
    assert result.returncode != 0 and "Reference inputs missing" in result.stderr
    print("Reference inputs absent: build deliberately blocked")
print("Recipe static checks passed; no kernel build or installation tested")
