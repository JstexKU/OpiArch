# SPDX-License-Identifier: GPL-3.0-only
"""Public SPI preflight. Alpha has no route from this module to a writable MTD."""
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import time

from . import repository, snapshots, spi_manager, spi_owner
from .core import Error, digest, localized

ARMBIAN = "b5b22e669a3c911abbdc210bbe1380eb2a955c079389f01e85c1644d36dab84f"
COMPATIBLE = "xunlong,orangepi-3b-v2.1"
EXTERNAL = Path("/mnt/opiarch-spi-backup")
POLICY = "spi-policy.json"
FAILURES = (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, Error)
ADVICE = localized(
    "Keep a working compatible bootloader. Armbian U-Boot 2026.01 booted NVMe without microSD on the reference board. SPI update is optional. SPI installation requires the separate local console.",
    "Можно оставить рабочий совместимый загрузчик. На эталонной плате Armbian U-Boot 2026.01 загрузил NVMe без microSD. Обновлять SPI необязательно. Установка SPI требует отдельной локальной консоли.")


def installed(spi, current):
    prefix = spi.sha(current[:spi.SPI_BYTES])
    if prefix == ARMBIAN:
        return "Armbian U-Boot 2026.01"
    if prefix == spi.SPI_SHA256:
        return "OpiArch U-Boot 2026.01"
    return None


def signed_release(spi, payload, directory=None):
    """Verify signatures over the same snapshots evaluated by the planner."""
    directory = directory or spi.INSTALLED
    with tempfile.TemporaryDirectory() as home:
        signer = repository.owner_key(home)
        for name in (spi.IMAGES["spi"], POLICY):
            path = Path(home) / name
            path.write_bytes(payload if name != POLICY else spi.read_privileged_file(directory / name, 65536))
            (Path(home) / (name + ".sig")).write_bytes(
                spi.read_privileged_file(directory / (name + ".sig"), 65536))
            repository.verify(home, signer, path)
        return spi.unique_json((Path(home) / POLICY).read_bytes())


def validate(spi, policy, target, payload):
    expected = {"schema": 1, "purpose": "opiarch-spi-release", "version": "2026.01",
                "compatible": COMPATIBLE, "soc": "rockchip,rk3566", "nor": "spi4.0",
                "capacity": 16777216, "erase_size": 4096, "erase_start": 0,
                "erase_extent": spi.SPI_UPDATE_EXTENT, "candidate_sha256": spi.SPI_SHA256,
                "candidate_bytes": spi.SPI_BYTES, "recovery": spi.RECOVERY_VERSION}
    if not isinstance(policy, dict):
        raise ValueError("invalid policy")
    sources = policy.get("original_sha256")
    if (digest(policy) != digest(expected | {"original_sha256": sources})
            or not isinstance(sources, list) or not sources or len(sources) > 256
            or not all(isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h) for h in sources)
            or len(set(sources)) != len(sources)
            or (target["name"], target["size"], target["erasesize"], target["type"]) !=
               (expected["nor"], expected["capacity"], expected["erase_size"], "nor")
            or len(payload) != spi.SPI_BYTES or spi.sha(payload) != spi.SPI_SHA256
            or (len(payload) + 4095) // 4096 * 4096 != spi.SPI_UPDATE_EXTENT):
        raise ValueError("unsupported release or hardware")
    return sources


def hardware(spi):
    # Reuse the installed two-read OTP probe without enrolling a serial in the executor.
    board = spi_owner.board(spi)
    code = spi.read_privileged_file(spi.SPI_EVIDENCE, 262144)
    result = subprocess.run(["/usr/bin/python3", "-I", "-S", "-B", "-", "otp"],
                            input=code, capture_output=True, timeout=30,
                            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    if (result.returncode or result.stderr or result.stdout.splitlines() != [
            b"D.otp | PASS | Two cell reads agree and reproduce the expected U-Boot DT derivation."]
            or board != spi_owner.board(spi)):
        raise ValueError("OTP mismatch")
    return board


def external(spi, target, board):
    # Only a separate, read-only USB filesystem with a previously observed backup.
    source, opts = subprocess.check_output(
        ["/usr/bin/findmnt", "-rn", "-M", str(EXTERNAL), "-o", "SOURCE,OPTIONS"],
        text=True, timeout=10).split()
    if not re.fullmatch(r"/dev/sd[a-z]+[0-9]+", source) or "ro" not in opts.split(","):
        raise ValueError("external backup mount")
    transport = subprocess.check_output(["/usr/bin/lsblk", "-snro", "TRAN", source], text=True, timeout=10)
    if set(transport.split()) != {"usb"}:
        raise ValueError("external backup transport")
    info, original = spi.backup_snapshot(EXTERNAL / "original", target, private=True)
    receipt = snapshots.STATE / "spi-backups" / ("verified-" + info["sha256"] + ".json")
    snapshots.trusted(receipt.parent, directory=True, mode_mask=0o077)
    if not board or snapshots.json_read(receipt) != {"board": board, "sha256": info["sha256"]}:
        raise ValueError("no board-bound backup")
    return original


def transition(spi, action, original, current, payload, sources):
    if (action not in ("update", "restore") or len(original) != 16777216 or len(current) != len(original)
            or spi.sha(original) not in sources or spi.sha(original[:spi.SPI_BYTES]) != ARMBIAN):
        raise ValueError("unknown original")
    plan, updated = spi.plan_bytes(original, payload, 4096)
    before, desired = (original, updated) if action == "update" else (updated, original)
    if (current != before or current == desired or current[len(payload):] != desired[len(payload):]
            or (plan["erase_start"], plan["erase_extent"]) != (0, spi.SPI_UPDATE_EXTENT)):
        raise ValueError("unapproved transition")
    return {"action": action, "before": spi.sha(before), "after": spi.sha(desired),
            "backup": spi.sha(original), "start": 0, "extent": spi.SPI_UPDATE_EXTENT}


def binding(spi, board, target, transition_data, policy):
    if not board or not transition_data:
        raise ValueError("unverified board or state")
    return {"board": board, "target": target, "transition": transition_data,
            "release": digest(policy), "boot": spi.clock_sample()["boot_id"]}


def challenge(binding):
    """Pure authorization contract for qualification. No public grants in Alpha."""
    return {"binding": digest(binding), "nonce": secrets.token_hex(32),
            "issued": time.clock_gettime(time.CLOCK_BOOTTIME)}


def consume(pending, token, fresh):
    # Called with a private pending record under the management lock.
    saved = snapshots.json_read(pending)
    if (not isinstance(token, str) or not re.fullmatch("[0-9a-f]{64}", token) or not secrets.compare_digest(digest(saved), token)
            or saved["binding"] != digest(fresh)
            or not 0 <= time.clock_gettime(time.CLOCK_BOOTTIME) - saved["issued"] < 300):
        raise Error("STALE_PLAN")
    pending.unlink()
    snapshots.flush_directory(pending.parent)


def inspect(spi, device, action):
    state = spi.inventory()
    target = spi.spi_target(device)
    spi.qualified_target(target)
    if not state["v2_1_detected"] or COMPATIBLE not in state["compatible"] or "rockchip,rk3566" not in state["compatible"]:
        raise ValueError("wrong board revision")
    current = spi.current_bytes(target)
    if len(current) != target["size"] or current != spi.current_bytes(target):
        raise ValueError("unstable NOR")
    checks = {}

    def probe(key, func):
        try:
            value = func()
        except FAILURES:
            checks[key] = False
            return None
        checks[key] = True
        return value

    board = probe("otp", lambda: hardware(spi))
    candidate = probe("candidate", lambda: spi.spi_layout_snapshot(spi.INSTALLED)[1])
    sources = None
    if candidate is not None:
        from . import spi_accept as acceptance
        if acceptance.RELEASE.exists():
            policy = probe("signatures", lambda: signed_release(spi, candidate, acceptance.RELEASE))
            if isinstance(policy, dict) and policy.get("scope") == acceptance.SCOPE:
                policy = {k: v for k, v in policy.items() if k != "scope"}
            else:
                policy = None
        else:
            policy = probe("signatures", lambda: signed_release(spi, candidate))
        if policy is not None:
            sources = probe("policy", lambda: validate(spi, policy, target, candidate))
    backup = probe("external_backup", lambda: external(spi, target, board))
    probe("local_vt", spi.local_console)
    probe("ram_recovery", spi.recovery_runtime)
    if checks["ram_recovery"] and checks["local_vt"]:
        probe("isolation", spi.runtime_isolation)
    if sources:
        source = current if action == "update" else backup
        checks["source"] = bool(source and spi.sha(source) in sources and
                                spi.sha(source[:spi.SPI_BYTES]) == ARMBIAN)
    if sources and backup is not None and board:
        step = probe("transition", lambda: transition(spi, action, backup, current, candidate, sources))
        if step:
            # Exercise the qualification binding without issuing a grant in Alpha.
            probe("binding", lambda: binding(spi, board, target, step, policy))
    for key in ("signatures", "policy", "source", "transition", "isolation"):
        checks.setdefault(key, False)
    return {"release_verified": checks["signatures"] and checks["policy"],
            "installed_spi": installed(spi, current), "running_uboot": state["bootloader_version"],
            "board": target["board"], "device": device, "operation": action,
            "candidate_version": "2026.01" if candidate is not None else None,
            "candidate_sha256": spi.SPI_SHA256 if candidate is not None else None,
            "checks": checks, "advice": ADVICE, "update_required": False, "ready": False,
            "can_authorize": False, "writes_enabled": False,
            "blockers": ["SPI_ALPHA_READ_ONLY"] + [k for k, ok in checks.items() if not ok]}


def request(operation, device, action):
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    if action not in ("update", "restore"):
        raise Error("INVALID_ARGUMENT")
    if operation != "local-plan":
        raise spi_manager.reason("SPI_ALPHA_READ_ONLY")
    with snapshots.lock():
        try:
            spi = spi_owner.backend()
            with spi.spi_lock():
                from . import spi_accept as acceptance
                report = inspect(spi, device, action)
                if acceptance.RELEASE.exists():
                    if os.path.lexists(acceptance.STOP):
                        raise spi_manager.reason("SPI_STOP")
                    report["advice"] = localized(
                        "SPI update is optional. Private acceptance requires an active local VT in RAM Recovery.",
                        "Обновление SPI необязательно. Для закрытой приёмки нужна активная локальная VT в RAM Recovery.")
                    report["checks"]["storage"] = False
                    if all(ok for k, ok in report["checks"].items() if k != "storage"):
                        try:
                            fresh = acceptance.inspect(spi, device, action)
                        except FAILURES:
                            report["blockers"].append("storage")
                        else:
                            record = challenge(fresh)
                            snapshots.save(acceptance.PLAN, record)
                            report["checks"]["storage"] = True
                            report.update(can_authorize=True, plan_token=digest(record),
                                          plan=fresh["transition"], changed_sectors=fresh["changed"])
                return report
        except Error:
            raise
        except FAILURES:
            raise spi_manager.reason("SPI_REVIEW") from None


def summary(report, lang):
    ru = lang == "ru"
    unknown = "Не определено" if ru else "Unknown"
    titles = {"update": ("Совместимость обновления", "Update compatibility"),
              "restore": ("Готовность к восстановлению", "Recovery readiness")}
    lines = [titles[report["operation"]][0 if ru else 1], report["advice"][lang], ""]
    for key, en, label in (("installed_spi", "Installed in NOR", "Установлен в NOR"),
                           ("running_uboot", "Running U-Boot", "Запущенный U-Boot"),
                           ("candidate_version", "OpiArch candidate", "Кандидат OpiArch")):
        lines.append(f"{label if ru else en}  {report[key] or unknown}")
    for key, en, label in (
            ("otp", "Hardware identity", "Аппаратная идентификация"),
            ("candidate", "Image and layout", "Образ и разметка"),
            ("signatures", "Release signatures", "Подписи выпуска"),
            ("policy", "Hardware policy", "Политика совместимости"),
            ("source", "Approved original", "Допустимый оригинал"),
            ("external_backup", "External backup", "Внешняя копия"),
            ("local_vt", "Local console", "Локальная консоль"),
            ("ram_recovery", "RAM Recovery", "RAM Recovery"),
            ("isolation", "Isolation", "Изоляция"),
            ("transition", "Operation and range", "Операция и диапазон")):
        status = "OK" if report["checks"][key] else ("Не подтверждено" if ru else "Unverified")
        lines.append(f"{label if ru else en}  {status}")
    if report.get("candidate_sha256"):
        lines.append("SHA256  " + report["candidate_sha256"])
    if "storage" in report["checks"]:
        status = "OK" if report["checks"]["storage"] else ("Не подтверждено" if ru else "Unverified")
        lines.append(("Журнал USB, хранилище снимков и повторная проверка" if ru
                      else "USB ledger, snapshot storage and final checks") + "  " + status)
    if report.get("can_authorize"):
        plan = report["plan"]
        lines.extend([("Приёмка владельцем, 5 минут" if ru else "Owner acceptance, 5 minutes"),
                      ("До  " if ru else "Before  ") + plan["before"],
                      ("После  " if ru else "After  ") + plan["after"],
                      ("Оригинал  " if ru else "Original  ") + plan["backup"],
                      ("Изменяемые секторы" if ru else "Changed sectors") +
                      f'  {report["changed_sectors"]}  [0, {plan["extent"]:#x})'])
    return "\n".join(lines)
