# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
required = [
    "README.md", "README.ru.md", "ROADMAP.md", "ROADMAP.ru.md", "AGENTS.md", "LICENSE",
    "SECURITY.md", ".gitignore", "docs/architecture.md", "docs/licensing.md",
    ".github/workflows/ci.yml", "kernel/README.md", "bootloader/README.md",
    "firmware/README.md", "boards/orangepi-3b/README.md",
    "profiles/base/README.md", "profiles/touch/README.md",
    "overlays/README.md", "scripts/README.md", "installer/README.md",
]
for name in required:
    assert (root / name).is_file() and (root / name).stat().st_size, name
tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0")
for name in filter(None, tracked):
    p = Path(name)
    assert p.parts[0] not in {"private", "backups", "reference", "build", "dist", "out"}, name
    assert not p.name.endswith((".img", ".bin", ".pem", ".key", ".tar.gz", ".tar.zst", ".tar.xz")), name
assert "GNU GENERAL PUBLIC LICENSE" in (root / "LICENSE").read_text()
print("Foundation checks passed (not a security audit or build test).")
