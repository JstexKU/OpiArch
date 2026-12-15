# SPDX-License-Identifier: GPL-3.0-only
"""Private acceptance only. Never change the production or engineering backend."""
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import time

from . import repository, snapshots as s, spi_manager, spi_owner, spi_policy as p
from .core import Error, digest, require_token

RELEASE = s.STATE / "spi-acceptance"
PLAN = s.STATE / "spi-review.json"
GRANT = s.STATE / "spi-confirmed.json"
STOP = s.STATE / "spi-interrupted.json"
SCOPE = "opiarch-owner-acceptance-v1"


def check(ok):
    if not ok:
        raise spi_manager.reason("SPI_ACCEPTANCE")


def media(path, mode):
    source, opts, uid = subprocess.check_output(
        ["/usr/bin/findmnt", "-rn", "-M", str(path), "-o", "SOURCE,OPTIONS,UUID"],
        text=True, timeout=10).split()
    check(re.fullmatch(r"/dev/sd[a-z]+[0-9]+", source) and mode in opts.split(","))
    transport = subprocess.check_output(["/usr/bin/lsblk", "-snro", "TRAN", source], text=True, timeout=10)
    check(set(transport.split()) == {"usb"})
    return source, uid


def export(device, name):
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    check(isinstance(name, str) and re.fullmatch("backup-[a-f0-9]{32}", name))
    with s.lock():
        spi = spi_owner.backend()
        with spi.spi_lock():
            target = spi.spi_target(device)
            spi.qualified_target(target)
            board = p.hardware(spi)
            src = s.STATE / "spi-backups" / name
            info, raw = spi.backup_snapshot(src, target, private=True)
            check(spi.current_bytes(target) == raw == spi.current_bytes(target))
            check(s.json_read(src.parent / ("verified-" + info["sha256"] + ".json")) ==
                  {"board": board, "sha256": info["sha256"]})
            spi.trusted_path(p.EXTERNAL, directory=True)
            mount = media(p.EXTERNAL, "rw")
            dest = p.EXTERNAL / "original"
            dest.mkdir(mode=0o700)
            with (dest / "spi-backup.bin").open("xb") as output:
                os.fchmod(output.fileno(), 0o600)
                output.write(raw)
                output.flush()
                os.fsync(output.fileno())
            spi.publish_json(dest, "backup.json", info)
            spi.sync_directory(p.EXTERNAL)
            check(spi.backup_snapshot(dest, target, private=True) == (info, raw))
            check(media(p.EXTERNAL, "rw") == mount)
            return {"verified": True, "bytes": len(raw), "sha256": info["sha256"]}


def release(spi, target, directory, *, scope=SCOPE):
    _, payload = spi.spi_layout_snapshot(spi.INSTALLED)
    policy = p.signed_release(spi, payload, directory)
    check(isinstance(policy, dict) and policy.get("scope") == scope)
    rules = {k: v for k, v in policy.items() if k != "scope"}
    sources = p.validate(spi, rules, target, payload)
    return policy, payload, sources


def install_materials(directory):
    spi = spi_owner.backend()
    target = spi.spi_target("mtd0")
    spi.qualified_target(target)
    with s.lock(), tempfile.TemporaryDirectory(dir=s.STATE) as work:
        staging = Path(work)
        for name in (p.POLICY, p.POLICY + ".sig", spi.IMAGES["spi"] + ".sig"):
            path = directory / name
            check(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= 65536)
            with path.open("rb") as source:
                (staging / name).write_bytes(source.read(65537))
        release(spi, target, staging)
        RELEASE.mkdir(mode=0o700, exist_ok=True)
        s.trusted(RELEASE, directory=True, mode_mask=0o077)
        for item in staging.iterdir():
            item.replace(RELEASE / item.name)
        s.flush_directory(RELEASE)
        release(spi, target, RELEASE)


def inspect(spi, device, action):
    if os.path.lexists(STOP):
        raise spi_manager.reason("SPI_STOP")
    spi.local_console()
    spi.recovery_runtime()
    target = spi.spi_target(device)
    spi.qualified_target(target)
    state = spi.inventory()
    check(state["v2_1_detected"] and p.COMPATIBLE in state["compatible"] and "rockchip,rk3566" in state["compatible"])
    board = p.hardware(spi)
    policy, payload, sources = release(spi, target, RELEASE)
    original = p.external(spi, target, board)
    external = media(p.EXTERNAL, "ro")
    ledger = media(spi.SPI_LEDGER_MOUNT, "rw")
    check(ledger[1] != external[1] and re.sub(r"\d+$", "", ledger[0]) != re.sub(r"\d+$", "", external[0]))
    spi.SPI_LEDGER_UUID = ledger[1]
    with spi.approval_ledger():
        pass
    spi.runtime_storage(spi.SPI_SNAPSHOT_PARENT)
    spi.runtime_isolation()
    before = spi.current_bytes(target)
    check(before == spi.current_bytes(target))
    step = p.transition(spi, action, original, before, payload, sources)
    desired = original if action == "restore" else payload + original[len(payload):]
    erase = target["erasesize"]
    changed = sum(before[i:i+erase] != desired[i:i+erase] for i in range(0, step["extent"], erase))
    check(changed > 0)
    return p.binding(spi, board, target, step, policy) | {
        "ledger": ledger, "external": external, "changed": changed}


def seal(spi, work, fresh):
    """Adapt local consent to schema 3 in a fresh process-private backend instance."""
    home = work / "key"
    home.mkdir(mode=0o700)
    try:
        repository.run_gpg(home, "--pinentry-mode", "loopback", "--passphrase", "",
                           "--quick-generate-key", "Local SPI <spi@localhost.invalid>", "ed25519", "sign", "1d")
        keys = repository.run_gpg(home, "--with-colons", "--list-secret-keys")
        signer = next(line.split(":")[9] for line in keys.splitlines() if line.startswith("fpr:"))
        public = subprocess.check_output(["/usr/bin/gpg", "--no-options", "--homedir", str(home),
                                          "--batch", "--export", signer], timeout=15)
        check(public and re.fullmatch("[0-9A-F]{40}", signer))
        step, board, target = fresh["transition"], fresh["board"], fresh["target"]
        clock = spi.clock_sample() | {"utc": int(time.time())}
        data = {"schema": 3, "purpose": "first-write", "target": target, "board_id": board,
                "original_sha256": step["backup"], "candidate_sha256": spi.SPI_SHA256,
                "recovery_version": fresh.get("runtime", spi.RECOVERY_VERSION), "operation": step["action"],
                "before_sha256": step["before"], "desired_sha256": step["after"],
                "erase_start": step["start"], "erase_extent": step["extent"],
                "layout_reviewed": True, "offboard_backup_verified": True,
                "id": secrets.token_hex(16), "clock": clock, "expires_at": clock["utc"] + 300}
        path = work / "approval.json"
        s.save(path, data)
        repository.run_gpg(home, "--local-user", signer + "!", "--digest-algo", "SHA256",
                           "--detach-sign", str(path))
    finally:
        subprocess.run(["/usr/bin/gpgconf", "--homedir", str(home), "--kill", "all"], check=True, timeout=15)
    spi.SPI_KEYRING = work / "transaction.gpg"
    spi.SPI_KEYRING.write_bytes(public)
    spi.SPI_KEYRING_SHA256 = spi.sha(public)
    spi.SPI_KEYRING_REVIEWED_AT = clock["utc"]
    spi.SPI_KEYRING_VALID_UNTIL = data["expires_at"]
    spi.SPI_FIRST_WRITE_SIGNERS = (signer,)
    spi.QUALIFIED_SPI_BOARD_IDS = (board,)
    spi.SPI_FIRST_WRITE_CASES = ((board, step["backup"], spi.SPI_SHA256),)
    spi.APPROVED_SPI_LAYOUTS = ((target["name"], target["size"], target["erasesize"], target["offset"]),)
    spi.SPI_FIRST_WRITE_ENABLED = True
    check(spi.signed_approval(work, qualification=True) == data)


def execute(spi, fresh, deadline, *, sd_check=None):
    action = fresh["transition"]["action"]
    device = fresh["target"]["device"]
    backup = spi.SPI_LEDGER_MOUNT / "sd-original" if sd_check else p.EXTERNAL / "original"

    def recheck():
        check((sd_check() if sd_check else inspect(spi, device, action)) == fresh)
        check(time.clock_gettime(time.CLOCK_BOOTTIME) < deadline)
        s.save(STOP, {"snapshot": str(destination), "operation": action})

    destination = spi.SPI_SNAPSHOT_PARENT / ("accept-" + secrets.token_hex(16))
    with tempfile.TemporaryDirectory(prefix="opi-spi-", dir="/run") as tmp:
        work = Path(tmp)
        seal(spi, work, fresh)
        report, _, _ = spi.transaction_plan(action, device, backup, work, qualification=True)
        check(report["ready"] and report["plan"]["desired_sha256"] == fresh["transition"]["after"])
        result = spi.execute_transaction(action, device, backup, work, destination, report["confirmation"],
                                         qualification=True, pre_open=recheck)
        check(result["readback"] == "pass" and result["sha256"] == fresh["transition"]["after"]
              and result["changed_sectors"] == fresh["changed"])
        STOP.unlink()
        s.flush_directory(STOP.parent)
        return result


def authorize(operation, device, action, token, value):
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    if not RELEASE.exists():
        raise spi_manager.reason("SPI_ALPHA_READ_ONLY")
    from . import live_install
    require_token(token)
    check(action in ("update", "restore") and operation in ("local-authorize", "local-execute"))
    with s.lock(), s.pacman_idle():
        try:
            spi = live_install.load_backend("acceptance_backend", "opiarch-boot.py")
            with spi.spi_lock():
                fresh = inspect(spi, device, action)
                if operation == "local-authorize":
                    check(value == "verified-offboard-backup")
                    p.consume(PLAN, token, fresh)
                    record = p.challenge(fresh)
                    s.save(GRANT, record)
                    return {"confirmation": digest(record), "operation": action, "expires_seconds": 300}
                check(value == "CONFIRM-" + action.upper())
                deadline = s.json_read(GRANT)["issued"] + 300
                p.consume(GRANT, token, fresh)
            return execute(spi, fresh, deadline)
        except p.FAILURES as exc:
            if os.path.lexists(STOP):
                raise spi_manager.reason("SPI_STOP") from exc
            if isinstance(exc, Error):
                raise
            raise spi_manager.reason("SPI_ACCEPTANCE") from exc
