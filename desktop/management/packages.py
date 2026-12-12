# SPDX-License-Identifier: GPL-3.0-only
"""Pacman operations shared by desktop installation and the update manager."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from .core import Error, digest, localized, require_token

PACMAN = "/usr/bin/pacman"
CONF = "/usr/bin/pacman-conf"
ENV = dict(os.environ, LC_ALL="C", PATH="/usr/bin:/bin")
LOCK = Path("/var/lib/pacman/db.lck")
GIB = 1024 ** 3
MESSAGES = {
    "FIRSTBOOT": ("Complete first-boot setup from the console before applying changes.",
                  "Завершите первоначальную настройку в консоли и повторите."),
    "SPACE": ("Free space on the system and package cache filesystems and retry.",
              "Освободите место в корневой ФС и кэше пакетов и повторите."),
    "NETWORK": ("Check the network and configured mirrors, then retry.",
                "Проверьте сеть и настроенные зеркала, затем повторите."),
    "SIGNATURE": ("Check the clock, trusted keyring and repository signatures before retrying.",
                  "Проверьте часы, доверенную связку ключей и подписи репозиториев."),
    "BOOT": ("Mount the configured /boot filesystem before updating.",
             "Смонтируйте настроенный раздел /boot перед обновлением."),
    "DEPENDENCIES": ("Resolve package dependencies or file conflicts reported by Pacman in the terminal.",
                     "Разрешите зависимости или конфликты файлов, указанные Pacman в терминале."),
    "SESSION": ("Check the profile's session files and display-manager service.",
                "Проверьте файлы сессии и службу диспетчера входа."),
    "SYSTEM_PACKAGES": ("Restore the mandatory system packages with Pacman before changing profiles.",
                        "Восстановите обязательные системные пакеты через Pacman перед сменой профиля."),
    "CONFIRM_UPGRADE": ("Review the plan and explicitly confirm a full system upgrade.",
                        "Проверьте план и явно подтвердите полное обновление системы."),
    "TRANSACTION": ("Inspect the Pacman log and retry after correcting the transaction error.",
                    "Проверьте журнал Pacman и повторите после устранения ошибки транзакции."),
}
STAGES = {"refresh", "download", "keyring", "signatures", "install", "hooks", "configure"}


def failure(reason, code="PRECONDITION_FAILED"):
    return Error(code, reason, localized(*MESSAGES[reason]))


def classified(message):
    lowered = message.lower()
    if any(x in lowered for x in ("lock database", "temporarily unavailable")):
        return Error("BUSY")
    for reason, markers in (
        ("SPACE", ("not enough free disk", "no space left", "disk space")),
        ("SIGNATURE", ("signature", "unknown trust", "keyring", "pgp")),
        ("NETWORK", ("failed retrieving", "could not resolve", "failed to synchronize", "connection timed out")),
        ("DEPENDENCIES", ("conflicting files", "conflict", "dependencies", "breaks dependency", "target not found")),
    ):
        if any(marker in lowered for marker in markers):
            return failure(reason, "OPERATION_FAILED")
    return failure("TRANSACTION", "OPERATION_FAILED")


def progress(stage):
    if stage in STAGES:
        print("OPIARCH_PROGRESS " + stage, file=sys.stderr, flush=True)


def marker(line):
    return next((stage for stage, phrases in (
        ("refresh", ("synchronizing package databases",)),
        ("download", ("retrieving packages", "downloading")),
        ("keyring", ("checking keys in keyring",)),
        ("signatures", ("checking package integrity",)),
        ("install", ("processing package changes", "upgrading ", "installing ")),
        ("hooks", ("running post-transaction hooks",)),
    ) if any(p in line.lower() for p in phrases)), None)


def capture(*args, accepted=(0,), timeout=90):
    proc = subprocess.run(args, capture_output=True, stdin=subprocess.DEVNULL,
                          text=True, errors="replace", timeout=timeout, env=ENV)
    if proc.returncode not in accepted:
        raise classified(proc.stderr)
    return proc.stdout


def db_path():
    return Path(capture(CONF, "DBPath").strip())


def policy():
    # Resolve inherited configuration through pacman-conf, including per-repo overrides.
    repos = capture(CONF, "--repo-list").split()
    if not repos:
        raise failure("SIGNATURE")
    for scope in ([], *[["--repo", repo] for repo in repos]):
        levels = capture(CONF, *scope, "SigLevel").split()
        if not ({"Required", "PackageRequired"} & set(levels)) or any(
                level in levels for level in ("Never", "PackageNever", "Optional", "PackageOptional",
                                                "TrustAll", "PackageTrustAll")):
            raise failure("SIGNATURE")


def preflight(required=None):
    if (db_path() / "db.lck").exists():
        raise Error("BUSY")
    caches = capture(CONF, "CacheDir").splitlines()
    cache = Path(caches[0] if caches else "/var/cache/pacman/pkg")
    while not cache.exists():
        cache = cache.parent
    if shutil.disk_usage("/").free < 2 * GIB or (required is not None and
            shutil.disk_usage(cache).free < required):
        raise failure("SPACE")
    mount = subprocess.run(["/usr/bin/findmnt", "--fstab", "--mountpoint", "/boot"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=ENV)
    if mount.returncode == 0 and not os.path.ismount("/boot"):
        raise failure("BOOT")


def inventory():
    return dict(line.split(maxsplit=1) for line in capture(PACMAN, "-Q", timeout=20).splitlines())


def parse_plan(output, installed):
    rows = []
    for line in output.splitlines():
        if not line.startswith("OPIARCH_PACKAGE\t"):
            continue
        name, version, repo, size = line.split("\t")[1:]
        rows.append({"package": name, "installed": installed.get(name), "available": version,
                     "repository": repo, "download_bytes": int(size) if size.isdigit() else None})
    return rows


def resolved(database, targets=()):
    output = capture(PACMAN, "--dbpath", str(database), "-Sup", "--needed", "--noconfirm",
                     "--print-format", "OPIARCH_PACKAGE\t%n\t%v\t%r\t%s", "--", *targets)
    return parse_plan(output, inventory())


def summarize(rows):
    sizes = [row["download_bytes"] for row in rows]
    return {"packages": rows, "count": len(rows),
            "download_bytes": sum(sizes) if None not in sizes else None,
            "plan_token": digest(rows)}


def checked_plan(targets=()):
    policy()
    database = db_path()
    with tempfile.TemporaryDirectory(prefix="opiarch-check-") as work:
        scratch = Path(work)
        # Reuse the official checkupdates implementation for safe unprivileged refresh.
        if not Path("/usr/bin/checkupdates").is_file():
            raise Error("NOT_INSTALLED", "PACMAN_CONTRIB", localized(
                "Install pacman-contrib in a full Pacman transaction to check updates.",
                "Установите pacman-contrib полной транзакцией Pacman для проверки обновлений."))
        progress("refresh")
        lookup = subprocess.run(["/usr/bin/checkupdates", "--nocolor"],
                                capture_output=True, text=True, timeout=120,
                                env=ENV | {"CHECKUPDATES_DB": work})
        if lookup.returncode not in (0, 2):
            raise failure("NETWORK", "OPERATION_FAILED")
        if not (scratch / "sync").is_dir():
            raise failure("NETWORK", "OPERATION_FAILED")
        if (database / "db.lck").exists():
            raise Error("BUSY")
        return summarize(resolved(scratch, targets))


def cached_plan(targets):
    database = db_path()
    if not (database / "sync").is_dir() or not list((database / "sync").glob("*.db")):
        return None
    try:
        return summarize(resolved(database, targets))["download_bytes"]
    except Error:
        return None


def transaction(targets=(), *, interactive=False):
    policy()
    preflight(cached_plan(targets) if targets else None)
    if not Path("/etc/pacman.d/gnupg/pubring.gpg").is_file() and not Path(
            "/etc/pacman.d/gnupg/pubring.kbx").is_file():
        progress("keyring")
        for args in (("--init",), ("--populate", "archlinuxarm")):
            capture("/usr/bin/pacman-key", *args)
    before = inventory()
    args = [PACMAN, "-Syu", "--needed", *([] if interactive else ["--noconfirm"]), "--", *targets]
    if interactive:
        status = subprocess.run(args, stdout=sys.stderr, env=ENV).returncode
        if status:
            raise failure("TRANSACTION", "OPERATION_FAILED")
    else:
        errors = []
        last_stage = None
        with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, errors="replace", env=ENV) as proc:
            for line in proc.stdout:
                stage = marker(line)
                if stage and stage != last_stage:
                    progress(stage)
                    last_stage = stage
                if any(tag in line.lower() for tag in ("error:", "failed", "error ")):
                    errors = (errors + [line.strip()])[-16:]
            if proc.wait():
                raise classified("\n".join(errors))
    after = inventory()
    changed = sorted(name for name, version in after.items() if before.get(name) != version)
    reboot = any(name in before and (name in {"systemd", "linux-opiarch", "linux-aarch64", "linux", "linux-lts"}
                                    or name.startswith("linux-opiarch-")) for name in changed)
    return {"changed": changed, "requires_reboot": reboot}


def cache_path():
    state = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
    return state / "opiarch" / "update-check.json"


def latest():
    try:
        data = json.loads(cache_path().read_text())
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def check():
    data = checked_plan()
    data["checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    path = cache_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            json.dump(data, out)
            out.flush()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    return data


def history(path=Path("/var/log/pacman.log")):
    transactions = []
    current = None
    try:
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 256 * 1024))
            for line in stream.read().decode(errors="replace").splitlines():
                match = re.match(r"^\[([^]]+)\] \[ALPM\] (.*)$", line)
                if not match:
                    continue
                stamp, event = match.groups()
                if event == "transaction started":
                    if current:
                        transactions.append(current)
                    current = {"started": stamp, "completed": None, "count": 0}
                elif current and event == "transaction completed":
                    current["completed"] = stamp
                    transactions.append(current)
                    current = None
                elif current and event.startswith(("upgraded ", "installed ", "removed ", "downgraded ", "reinstalled ")):
                    current["count"] += 1
    except OSError:
        return {"available": False, "history": []}
    return {"available": True, "history": ([current] if current else []) + transactions[-15:][::-1]}


def changelog(package):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9+_.@-]{0,127}", package):
        raise Error("INVALID_ARGUMENT")
    installed = capture(PACMAN, "-Qc", "--", package, accepted=(0, 1))[:16000]
    info = capture(PACMAN, "-Si", "--", package, accepted=(0, 1))
    urls = dict(line.split(" : ", 1) for line in info.splitlines() if " : " in line)
    return {"package": package, "changelog": installed, "upstream_url": next(
        (v for k, v in urls.items() if k.strip() == "URL" and v.startswith("https://")), None)}


def authorize(argv, progress_sink=None, interactive=False):
    """Relay only typed stages and structured results across the privilege boundary."""
    last = None
    result = None
    with subprocess.Popen(argv, stdin=None if interactive else subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors="replace") as proc:
        for line in proc.stdout:
            line = line.strip()
            if line.startswith("OPIARCH_PROGRESS "):
                stage = line.removeprefix("OPIARCH_PROGRESS ")
                if stage in STAGES:
                    (progress_sink or progress)(stage)
            elif line.startswith("OPIARCH_ERROR "):
                last = line.removeprefix("OPIARCH_ERROR ")
            elif line.startswith("OPIARCH_RESULT "):
                result = json.loads(line.removeprefix("OPIARCH_RESULT "))
            elif interactive:
                print(line, file=sys.stderr, flush=True)
        status = proc.wait()
    if status:
        if status in (126, 127):
            raise Error("CANCELLED" if status == 126 else "NOT_AUTHORIZED")
        if last in MESSAGES:
            raise failure(last)
        from . import performance, snapshots
        if last in snapshots.DETAILS:
            snapshots.fail(last)
        if last in performance.DETAILS:
            performance.fail(last)
        if last in {"STALE_PLAN", "BUSY", "NOT_AUTHORIZED", "CANCELLED", "NOT_INSTALLED", "TIMEOUT", "INVALID_ARGUMENT"}:
            raise Error(last)
        raise failure("TRANSACTION", "OPERATION_FAILED")
    return result or {}


def apply(token, polkit=False):
    require_token(token)
    if polkit:
        if latest().get("plan_token") != token:
            raise Error("STALE_PLAN")
        result = authorize(["/usr/bin/pkexec", "/usr/lib/opiarch/apply-updates", token])
        try:
            cache_path().unlink(missing_ok=True)
        except OSError:
            pass
        return result
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    return apply_privileged(token)


def apply_privileged(token):
    require_token(token)
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    preflight()
    reviewed = checked_plan()
    if reviewed["plan_token"] != token or not reviewed["count"]:
        raise Error("STALE_PLAN")
    preflight(reviewed["download_bytes"])
    from . import snapshots
    with snapshots.checkpoint("before_update") as audit:
        audit["status"] = "started"
        result = transaction()
        audit.update(status="completed", changed=result["changed"])
        return result
