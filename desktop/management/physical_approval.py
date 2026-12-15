# SPDX-License-Identifier: GPL-3.0-only
"""Read signed owner authorizations from fixed, administrator-managed locations."""
import json
from pathlib import Path
import tempfile

from . import repository, snapshots

DIRECTORY = Path("/etc/opiarch/physical-approval")


def read_signed(name):
    """Use the locally enrolled OpiArch owner key, never a key in the approval."""
    path = DIRECTORY / (name + ".json")
    snapshots.trusted(DIRECTORY.parent, directory=True)
    snapshots.trusted(DIRECTORY, directory=True)
    with tempfile.TemporaryDirectory(prefix="opiarch-owner-") as home:
        local = Path(home) / "approval.json"
        for suffix in ("", ".sig"):
            original = Path(str(path) + suffix)
            snapshots.trusted(original)
            with original.open("rb") as stream:
                data = stream.read(16385)
            if not 0 < len(data) <= 16384:
                raise ValueError("invalid owner approval size")
            Path(str(local) + suffix).write_bytes(data)
        key = repository.owner_key(home)
        repository.verify(home, key, local)
        return json.loads(local.read_text())
