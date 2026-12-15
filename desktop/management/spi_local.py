# SPDX-License-Identifier: GPL-3.0-only
"""Delegated local authorization for the existing first-write qualification only."""
import os
from pathlib import Path
import subprocess
import re
import tempfile
import time
import uuid

from . import physical_approval, repository, snapshots, spi_manager, spi_owner
from .core import Error, digest, require_token

HOME = physical_approval.DIRECTORY / "admin.gpg.d"
WORK = snapshots.STATE / "spi-local"
APPROVAL = "signed SPI authorization required"


def delegate(spi, owner):
    # This separate release signature never serves as a transaction signature.
    with tempfile.TemporaryDirectory() as home:
        if repository.owner_key(home) != owner:
            raise spi_manager.reason("SPI_ENROLLMENT")
        candidate = spi.trusted_path(spi.INSTALLED / spi.IMAGES["spi"])
        spi.trusted_path(candidate.with_name(candidate.name + ".sig"))
        repository.verify(home, owner, candidate)
        spi.spi_layout_snapshot(spi.INSTALLED)
    grant = physical_approval.read_signed("spi-admin")
    admin = grant.get("fingerprint") if isinstance(grant, dict) else None
    if (not isinstance(admin, str) or not re.fullmatch("[A-F0-9]{40}", admin) or admin == owner
            or grant != {"purpose": "opiarch-local-first-write-v1", "fingerprint": admin,
                         "case": list(spi.SPI_FIRST_WRITE_CASES[0]), "ledger_uuid": spi.SPI_LEDGER_UUID,
                         "reviewed_at": spi.SPI_KEYRING_REVIEWED_AT,
                         "valid_until": spi.SPI_KEYRING_VALID_UNTIL}):
        raise spi_manager.reason("SPI_ENROLLMENT")
    spi.trusted_path(HOME, directory=True)
    snapshots.trusted(HOME, directory=True, mode_mask=0o077)
    key = subprocess.check_output(["/usr/bin/gpg", "--no-options", "--homedir", str(HOME),
                                   "--batch", "--export", admin + "!"], timeout=15)
    if not key:
        raise spi_manager.reason("SPI_ENROLLMENT")
    spi.SPI_KEYRING.write_bytes(key)
    spi.SPI_KEYRING_SHA256 = spi.sha(spi.SPI_KEYRING.read_bytes())
    spi.SPI_FIRST_WRITE_SIGNERS = (admin,)
    return admin


def review(spi, device, action, admin):
    report, before, desired = spi.transaction_plan(action, device, spi_owner.ORIGINAL, None, qualification=True)
    case = spi.SPI_FIRST_WRITE_CASES[0]
    plan = report["plan"]
    data = {"schema": 3, "purpose": "first-write", "target": report["target"], "board_id": case[0],
            "original_sha256": case[1], "candidate_sha256": case[2], "recovery_version": spi.RECOVERY_VERSION,
            "operation": action, "before_sha256": spi.sha(before), "desired_sha256": spi.sha(desired),
            "erase_start": plan["erase_start"], "erase_extent": plan["erase_extent"]}
    binding = digest([data, admin, spi.clock_sample()["boot_id"], spi.SPI_LEDGER_UUID, spi.SPI_KEYRING_VALID_UNTIL])
    return report | {"release_verified": True, "administrator": admin, "plan_token": binding,
                     "can_authorize": report["blockers"] == [APPROVAL]}, data


def request(operation, device, action, value, token):
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    if action not in ("update", "restore"):
        raise Error("INVALID_ARGUMENT")
    spi = spi_owner.backend()
    with snapshots.lock(), spi_owner.enrolled(spi, device):
        admin = delegate(spi, spi.SPI_FIRST_WRITE_SIGNERS[0])
        if operation == "local-execute":
            if not isinstance(token, str) or not re.fullmatch("SPI-FIRST-" + action.upper() + "-[a-f0-9]{64}", token):
                raise Error("INVALID_ARGUMENT")
            destination = spi.SPI_SNAPSHOT_PARENT / ("local-" + uuid.uuid4().hex)
            return spi.execute_transaction(action, device, spi_owner.ORIGINAL, WORK, destination, token,
                                           qualification=True)
        report, data = review(spi, device, action, admin)
        if operation == "local-plan":
            return report
        require_token(token)
        if (operation != "local-authorize" or value != "verified-offboard-backup"
                or not report["can_authorize"] or report["plan_token"] != token):
            raise Error("STALE_PLAN")
        clock = spi.clock_sample() | {"utc": int(time.time())}
        data.update(layout_reviewed=True, offboard_backup_verified=True, id=uuid.uuid4().hex,
                    clock=clock, expires_at=clock["utc"] + spi.SPI_APPROVAL_MAX_AGE)
        WORK.mkdir(mode=0o700, exist_ok=True)
        snapshots.trusted(WORK, directory=True, mode_mask=0o077)
        with tempfile.TemporaryDirectory(dir=WORK) as tmp:
            path = Path(tmp) / "approval.json"
            snapshots.save(path, data)
            repository.run_gpg(HOME, "--local-user", admin + "!", "--digest-algo", "SHA256",
                               "--detach-sign", str(path))
            if spi.signed_approval(path.parent, qualification=True) != data:
                raise spi_manager.reason("SPI_APPROVAL")
            for item in (path, path.with_name("approval.json.sig")):
                item.replace(WORK / item.name)
            snapshots.flush_directory(WORK)
        return spi.transaction_plan(action, device, spi_owner.ORIGINAL, WORK, qualification=True)[0]
