# SPDX-License-Identifier: GPL-3.0-only
"""Register the signed snapshot already used by the installer."""
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0, "/usr/lib/opiarch")
from management import repository as repo

folder = Path("/payload/repository")
channel = json.loads((folder / "channel.json").read_bytes())
snapshot = (folder / "snapshot.json").read_bytes()
data = json.loads(snapshot)
if (channel["channel"] != "testing" or channel["generation"] != 3 or
        hashlib.sha256(snapshot).hexdigest() != channel["snapshot_sha256"] or
        channel["fingerprint"] != repo.FINGERPRINT.read_text().strip()):
    raise SystemExit("Incorrect snapshot")
active = {name: channel[name] for name in ("channel", "generation", "fingerprint", "snapshot_sha256")}
active["database_sha256"] = data["files"]["opiarch.db"]["sha256"]
active["packages"] = {name: {field: row[field] for field in ("version", "reboot", "changelog")}
                      for name, row in data["packages"].items()}
state = {"active": active, "high_water": {"testing": active}}
base, marker, old = repo.CONFIG.read_text().partition("[opiarch]\n")
if not marker or old.splitlines() != ["SigLevel = Required TrustedOnly", "Server = file:///payload/repository"]:
    raise SystemExit("Unexpected Pacman configuration")
repo.CONFIG.write_text(base + repo.MARK + json.dumps(state, sort_keys=True) + "\n" + repo.stanza(state))
if repo.status()["active"] != active:
    raise SystemExit("Cannot activate generation 3")
