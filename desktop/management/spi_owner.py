# SPDX-License-Identifier: GPL-3.0-only
"""Load board-local owner enrollment for the qualified installed SPI executor."""
from contextlib import contextmanager
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import uuid

from . import physical_approval, repository, snapshots, spi_manager
from .core import Error

BACKEND = Path("/usr/bin/opiarch-boot")
ORIGINAL = Path("/var/lib/opiarch/spi-original")
TRANSACTION = physical_approval.DIRECTORY / "spi-transaction"


def backend():
    snapshots.trusted(BACKEND)
    spec = spec_from_loader("qualified_spi", SourceFileLoader("qualified_spi", str(BACKEND)))
    spi = module_from_spec(spec)
    spec.loader.exec_module(spi)
    return spi


def board(spi):
    serial = spi.read_text(Path("/sys/firmware/devicetree/base/serial-number"))
    if not serial or not re.fullmatch(r"[a-f0-9]{16}", serial):
        raise ValueError("SPI board identity unavailable")
    return spi.sha(serial.encode())


def registration(spi, device, ledger_uuid):
    """Prepare the owner-signed registration from a verified original backup."""
    if not isinstance(ledger_uuid, str) or str(uuid.UUID(ledger_uuid)) != ledger_uuid:
        raise ValueError("invalid ledger UUID")
    target = spi.spi_target(device)
    spi.qualified_target(target)
    current = board(spi)
    spi.QUALIFIED_SPI_BOARD_IDS = (current,)
    spi.qualified_board_id()
    backup, original = spi.backup_snapshot(ORIGINAL, target, private=True)
    observed = spi.current_bytes(target)
    if spi.current_bytes(target) != observed:
        raise ValueError("SPI changed between registration reads")
    if observed != original:
        # The owner may renew enrollment after a verified update to authorize
        # rollback. A partial write or an unknown image still fails closed.
        _, payload = spi.spi_layout_snapshot(spi.INSTALLED)
        _, expected = spi.plan_bytes(original, payload, target["erasesize"])
        if observed != expected:
            raise ValueError("SPI must match the verified original or the exact qualified candidate")
    start = int(time.time())
    return {"schema": 1, "purpose": "opiarch-owner-spi", "board_id": current, "original_sha256": backup["sha256"],
            "candidate_sha256": spi.SPI_SHA256, "ledger_uuid": ledger_uuid,
            "reviewed_at": start, "valid_until": start + 86400}


@contextmanager
def enrolled(spi, device):
    try:
        claim = physical_approval.read_signed("spi")
        if not isinstance(claim, dict):
            raise ValueError("invalid owner SPI enrollment")
        begin, end = claim["reviewed_at"], claim["valid_until"]
    except (Error, OSError, ValueError, KeyError, subprocess.SubprocessError):
        raise spi_manager.reason("SPI_ENROLLMENT") from None
    target = spi.spi_target(device)
    spi.qualified_target(target)
    try:
        info, _ = spi.backup_snapshot(ORIGINAL, target, private=True)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        raise spi_manager.reason("SPI_BACKUP") from None
    if (set(claim) != {"schema", "purpose", "board_id", "original_sha256", "candidate_sha256",
                       "ledger_uuid", "reviewed_at", "valid_until"}
            or claim["schema"] != 1 or claim["purpose"] != "opiarch-owner-spi"
            or claim["board_id"] != board(spi) or claim["original_sha256"] != info["sha256"]
            or claim["candidate_sha256"] != spi.SPI_SHA256
            or not isinstance(claim["ledger_uuid"], str)
            or not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", claim["ledger_uuid"])
            or type(begin) is not int or type(end) is not int
            or not begin <= time.time() < end or not 0 < end - begin <= 86400):
        raise spi_manager.reason("SPI_ENROLLMENT")
    # Keep the qualified first-write envelope and every runtime requirement.
    # These settings are scoped to this process. No automatic production authorization.
    with tempfile.TemporaryDirectory(prefix=".spi-owner-", dir=snapshots.STATE) as work:
        key_id = repository.owner_key(work)
        path = Path(work) / "spi-release.gpg"
        keyring = subprocess.check_output(["/usr/bin/gpg", "--no-options", "--homedir", work,
                                          "--batch", "--export", key_id], timeout=15)
        if not keyring:
            raise ValueError("could not export the enrolled owner key")
        path.write_bytes(keyring)
        spi.SPI_KEYRING = path
        spi.SPI_KEYRING_SHA256 = hashlib.sha256(keyring).hexdigest()
        spi.SPI_KEYRING_REVIEWED_AT, spi.SPI_KEYRING_VALID_UNTIL = begin, end
        spi.SPI_FIRST_WRITE_ENABLED = True
        spi.SPI_FIRST_WRITE_SIGNERS = (key_id,)
        spi.QUALIFIED_SPI_BOARD_IDS = (claim["board_id"],)
        spi.SPI_FIRST_WRITE_CASES = ((claim["board_id"], claim["original_sha256"], spi.SPI_SHA256),)
        spi.SPI_LEDGER_UUID = claim["ledger_uuid"]
        spi.APPROVED_SPI_LAYOUTS = ((target["name"], target["size"], target["erasesize"], target["offset"]),)
        yield


def review_transaction(spi, action, device):
    approval_dir = TRANSACTION if all((TRANSACTION / file).is_file()
                                      for file in ("approval.json", "approval.json.sig")) else None
    try:
        report, _, _ = spi.transaction_plan(action, device, ORIGINAL, approval_dir, qualification=True)
    except (OSError, ValueError) as error:
        # The installed qualified backend exposes diagnostic strings rather
        # than reason codes. Match only errors scoped to approval or its ledger.
        message = str(error).lower()
        filename = getattr(error, "filename", None)
        if ("ledger" in message or "receipt" in message
                or filename and Path(filename).is_relative_to(spi.SPI_LEDGER_MOUNT)):
            raise spi_manager.reason("SPI_LEDGER") from None
        if ("approval" in message
                or filename and Path(filename).is_relative_to(TRANSACTION)):
            raise spi_manager.reason("SPI_APPROVAL") from None
        raise
    blockers = report["blockers"]
    if "SPI_CONSOLE" in (spi_manager.BLOCKERS.get(message) for message in blockers):
        # The executor checks the console before Recovery. Review can safely
        # report both facts without making either check optional at execution.
        try:
            spi.recovery_runtime()
        except ValueError as error:
            if str(error) in spi_manager.BLOCKERS:
                blockers.append(str(error))
        except (OSError, subprocess.SubprocessError):
            blockers.append("boot the physically qualified RAM Recovery first")
    return report | {"blocker_details": [spi_manager.blocker_detail(message) for message in blockers]}


def request(operation, device, action=None, value=None, token=None):
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    spi = backend()
    if operation == "register":
        return registration(spi, device, value)
    if action not in {"update", "restore"}:
        raise Error("INVALID_ARGUMENT")
    with enrolled(spi, device):
        if operation == "authorization":
            if value != "verified-offboard-backup":
                raise Error("INVALID_ARGUMENT")
            report, before, desired = spi.transaction_plan(action, device, ORIGINAL, None, qualification=True)
            plan = report["plan"]
            clock = spi.clock_sample() | {"utc": int(time.time())}
            return {"schema": 3, "purpose": "first-write", "target": report["target"],
                    "board_id": board(spi), "original_sha256": spi.sha(before if action == "update" else desired),
                    "candidate_sha256": spi.SPI_SHA256, "recovery_version": spi.RECOVERY_VERSION,
                    "operation": action, "before_sha256": plan["before_sha256"],
                    "desired_sha256": plan["desired_sha256"], "erase_start": plan["erase_start"],
                    "erase_extent": plan["erase_extent"], "layout_reviewed": True,
                    "offboard_backup_verified": True, "id": uuid.uuid4().hex,
                    "clock": clock, "expires_at": clock["utc"] + spi.SPI_APPROVAL_MAX_AGE}
        if operation == "transaction-plan":
            return review_transaction(spi, action, device)
        if operation == "execute":
            if not isinstance(token, str) or not re.fullmatch("SPI-FIRST-" + action.upper() + "-[a-f0-9]{64}", token):
                raise Error("INVALID_ARGUMENT")
            destination = spi.SPI_SNAPSHOT_PARENT / ("owner-" + uuid.uuid4().hex)
            return spi.execute_transaction(action, device, ORIGINAL, TRANSACTION, destination, token, qualification=True)
    raise Error("INVALID_ARGUMENT")
