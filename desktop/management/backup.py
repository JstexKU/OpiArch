# SPDX-License-Identifier: GPL-3.0-only
"""Restic orchestration for external backups on OpiArch."""
from contextlib import contextmanager, nullcontext
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
from urllib.parse import urlsplit

from . import packages, snapshots as s
from .core import Error, digest, localized, require_token

CONFIG = Path("/etc/opiarch/backup.json")
SECRETS = Path("/etc/opiarch/backup-credentials")
WORK = Path("/.snapshots/opiarch-external")
STATE = Path("/var/lib/opiarch/backup")
STATUS = Path("/var/lib/opiarch-backup-status.json")
RESTIC = "/usr/bin/restic"
PROFILES = ("system", "home", "complete", "custom")
VOLATILE = ("dev", "proc", "sys", "run", "tmp", "var/tmp", "var/cache", "var/log", "mnt", "media",
            "lost+found", ".snapshots", "home", "boot", "swap", "swapfile")
EXCLUDE = (".cache", ".gnupg", "private-keys-v1.d", "secring.gpg")
SSH = ("-F /dev/null -o BatchMode=yes -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes "
       "-o ClearAllForwardings=yes -o ConnectTimeout=10 -o ServerAliveInterval=20 "
       "-o ServerAliveCountMax=3")
REASONS = {
    "BACKUP_TOOL_VERSION": ("Install Restic 0.20.0 or later through a full signed system update.",
                            "Установите Restic 0.20.0 или новее полным подписанным обновлением системы."),
    "BACKUP_CONFIGURATION": ("Review the administrator-owned backup configuration and credentials.",
                             "Проверьте конфигурацию и учётные данные резервирования от имени администратора."),
    "BACKUP_DESTINATION": ("The configured backup destination is unavailable or has changed.",
                           "Настроенное хранилище недоступно или изменилось."),
    "BACKUP_RECURSION": ("The repository overlaps a selected source or the backup workspace.",
                         "Репозиторий пересекается с источником или рабочим каталогом."),
    "BACKUP_REPOSITORY": ("Restic failed. Check the destination, available space, credentials and SSH host key.",
                          "Ошибка Restic. Проверьте хранилище, свободное место, учётные данные и ключ SSH-сервера."),
    "BACKUP_WORKSPACE": ("Backup workspace requires administrator review before use.",
                         "Перед использованием рабочего каталога требуется проверка администратора."),
    "BACKUP_RESTORE": ("Choose an archived file or directory and a fresh restore location.",
                       "Выберите архивный файл или каталог и свободное место восстановления."),
}


def fail(reason):
    raise Error("PRECONDITION_FAILED", reason, localized(*REASONS[reason]))


def absolute(value):
    if not isinstance(value, str) or not re.fullmatch(r"/[\w./ -]+", value):
        fail("BACKUP_CONFIGURATION")
    path = Path(value)
    if path == Path("/") or str(path) != value or ".." in path.parts:
        fail("BACKUP_CONFIGURATION")
    return path


def trusted(path, directory=False, private=False):
    """Reject symlinks and untrusted writable ancestors before privileged access."""
    for parent in reversed(path.parents):
        s.trusted(parent, directory=True)
    s.trusted(path, directory=directory, mode_mask=0o077 if private else 0o022)
    return path


def settings():
    try:
        if not CONFIG.exists() and not CONFIG.is_symlink():
            fail("BACKUP_CONFIGURATION")
        data = s.json_read(trusted(CONFIG, private=True))
        return validate(data)
    except (OSError, KeyError, TypeError, ValueError):
        fail("BACKUP_CONFIGURATION")


def validate(data):
    try:
        allowed = {"destination", "mount", "mount_identity", "password_file", "profile", "paths",
                   "exclude", "restore_directory", "retention", "schedule", "time", "before_changes"}
        if not isinstance(data, dict) or set(data) - allowed:
            fail("BACKUP_CONFIGURATION")
        if data.get("profile") not in PROFILES:
            fail("BACKUP_CONFIGURATION")
        data.setdefault("paths", [])
        data.setdefault("exclude", [])
        if (not isinstance(data["paths"], list) or not isinstance(data["exclude"], list)
                or len(data["paths"]) > 32 or len(data["exclude"]) > 64):
            fail("BACKUP_CONFIGURATION")
        for path in data["paths"]:
            p = absolute(path)
            if p.parts[1] in {"proc", "sys", "dev", "run", "tmp", ".snapshots"}:
                fail("BACKUP_CONFIGURATION")
        if any(not isinstance(item, str) or not re.fullmatch(r"[a-zA-Z0-9._/*? -]{1,160}", item)
               for item in data["exclude"]):
            fail("BACKUP_CONFIGURATION")
        policy = data.setdefault("retention", {"daily": 7, "weekly": 4, "monthly": 6})
        if (not isinstance(policy, dict) or set(policy) != {"daily", "weekly", "monthly"}
                or any(type(n) is not int or not 1 <= n <= 120 for n in policy.values())):
            fail("BACKUP_CONFIGURATION")
        data.setdefault("before_changes", [])
        if not isinstance(data["before_changes"], list) or any(
                n not in ("update", "desktop", "storage", "boot") for n in data["before_changes"]):
            fail("BACKUP_CONFIGURATION")
        data.setdefault("schedule", "off")
        data.setdefault("time", "03:00")
        if data["schedule"] not in ("off", "daily", "weekly", "monthly") or not re.fullmatch(
                r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", data["time"]):
            fail("BACKUP_CONFIGURATION")
        for key in ("restore_directory", "password_file"):
            absolute(data[key])
        if absolute(data["password_file"]).parent != SECRETS:
            fail("BACKUP_CONFIGURATION")
        return data
    except (KeyError, TypeError, ValueError):
        fail("BACKUP_CONFIGURATION")

def find_mount(path, *, exact=False):
    args = ["/usr/bin/findmnt", "--json", "--list",
            "--output", "TARGET,SOURCE,FSTYPE,UUID,MAJ:MIN"]
    result = subprocess.run([*args, "--mountpoint" if exact else "--target", str(path)],
                            capture_output=True, text=True, timeout=10)
    if result.returncode:
        fail("BACKUP_DESTINATION")
    rows = json.loads(result.stdout)["filesystems"]
    if len(rows) != 1:
        fail("BACKUP_DESTINATION")
    return rows[0]


def devices(row):
    major = row["maj:min"]
    if not re.fullmatch(r"[0-9]+:[0-9]+", major):
        return set()
    source = row["source"].split("[", 1)[0]
    if not source.startswith("/dev/"):
        return set()
    result = subprocess.run(["/usr/bin/lsblk", "--json", "--inverse", "--output",
                             "TYPE,MAJ:MIN", source], capture_output=True, text=True, timeout=10)
    if result.returncode:
        return set()

    def physical(rows):
        return {r["maj:min"] for r in rows if r["type"] in {"disk", "loop"}} | set().union(
            *(physical(r.get("children", [])) for r in rows))

    return physical(json.loads(result.stdout)["blockdevices"])



def overlaps(a, b):
    return a.is_relative_to(b) or b.is_relative_to(a)


def destination(data, sources):
    target = data.get("destination")
    if not isinstance(target, str):
        fail("BACKUP_CONFIGURATION")
    if target.startswith("sftp://"):
        url = urlsplit(target)
        if (not re.fullmatch(r"[a-zA-Z0-9_.-]+@[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", url.netloc)
                or not re.fullmatch(r"//?[a-zA-Z0-9_./-]+", url.path)
                or url.hostname.startswith("-") or url.username.startswith("-")
                or ".." in PurePosixPath(url.path).parts or url.query or url.fragment):
            fail("BACKUP_CONFIGURATION")
        return {"location": target, "type": "sftp", "separate_device": None}
    path = absolute(target)
    if any(overlaps(path, source) for source in [WORK, STATE, SECRETS, Path("/etc"), Path("/boot"), *sources]):
        fail("BACKUP_RECURSION")
    try:
        trusted(path, directory=True)
    except (OSError, Error):
        fail("BACKUP_DESTINATION")
    row = find_mount(path)
    if data.get("mount") or path.is_relative_to("/mnt") or path.is_relative_to("/media") or path.is_relative_to("/run/media"):
        mount = absolute(data["mount"])
        live = find_mount(mount, exact=True)
        if (not path.is_relative_to(mount) or row["target"] != str(mount)
                or not data.get("mount_identity")
                or (live["uuid"] or live["source"]) != data["mount_identity"]):
            fail("BACKUP_DESTINATION")
    elif row["fstype"] in {"nfs", "nfs4", "cifs", "smb3", "fuse.sshfs"}:
        fail("BACKUP_DESTINATION")
    target_disks = devices(row)
    src = [find_mount(source) for source in sources]
    source_disks = [devices(item) for item in src]
    same = any(row["maj:min"] == item["maj:min"] or target_disks & disks
               for item, disks in zip(src, source_disks))
    distinct = False if same else True if target_disks and all(source_disks) else None
    inode = path.stat()
    return {"location": target, "type": "local", "separate_device": distinct,
            "mount": row["target"], "identity": row["uuid"] or row["source"],
            "directory": [inode.st_dev, inode.st_ino]}


def source_paths(data, profile):
    if profile == "custom":
        sources = [absolute(value) for value in data["paths"]]
        if not sources or any(not p.is_dir() or p.resolve() != p for p in sources):
            fail("BACKUP_CONFIGURATION")
        return sources
    return {"system": [Path("/"), Path("/boot")], "home": [Path("/home")],
            "complete": [Path("/"), Path("/boot"), Path("/home")]}[profile]


def review(data, profile=None):
    if profile is None:
        profile = data["profile"]
    if profile not in PROFILES:
        raise Error("INVALID_ARGUMENT")
    sources = source_paths(data, profile)
    # A root snapshot excludes mountpoints and the on-disk Restic directory.
    location = destination(data, [p for p in sources if p != Path("/")])
    if location["type"] == "local" and overlaps(absolute(location["location"]),
                                                absolute(data["restore_directory"])):
        fail("BACKUP_RECURSION")
    if Path("/") in sources and location["type"] == "local":
        local_mount = find_mount(location["location"])
        root = find_mount("/")
        local_disks, root_disks = devices(local_mount), devices(root)
        if local_mount["maj:min"] == root["maj:min"] or local_disks & root_disks:
            location["separate_device"] = False
        elif not local_disks or not root_disks:
            location["separate_device"] = None
    result = {"profile": profile, "sources": [str(p) for p in sources],
              "destination": location, "encrypted": True,
              "consistency": "live-files" if profile == "custom" else "read-only-subvolumes",
              "schedule": data["schedule"], "retention": data["retention"]}
    return result | {"plan_token": digest([data, result])}


def require_restic():
    if not Path(RESTIC).is_file():
        raise Error("NOT_INSTALLED")
    result = subprocess.run([RESTIC, "version"], capture_output=True, text=True, timeout=10,
                            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    match = re.match(r"^restic ([0-9]+)\.([0-9]+)\.([0-9]+)(?:\s|$)", result.stdout)
    if result.returncode or not match or tuple(map(int, match.groups())) < (0, 20, 0):
        fail("BACKUP_TOOL_VERSION")


@contextmanager
def repo(data, location):
    require_restic()
    password = trusted(absolute(data["password_file"]), private=True)
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": "/root"}
    args = [RESTIC, "--no-cache", "--password-file", str(password)]
    if location["type"] == "sftp":
        key = trusted(SECRETS / "ssh-key", private=True)
        known = trusted(SECRETS / "known_hosts")
        args += ["-o", f"sftp.args={SSH} -o UserKnownHostsFile={known} -o GlobalKnownHostsFile=/dev/null -i {key}",
                 "-r", location["location"]]
        yield args, env, ()
    else:
        path = Path(location["location"])
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            status = os.fstat(fd)
            if [status.st_dev, status.st_ino] != location["directory"]:
                fail("BACKUP_DESTINATION")
            yield [*args, "-r", f"/proc/self/fd/{fd}"], env, (fd,)
        finally:
            os.close(fd)


def invoke(handle, *args, lines=False, allowed=(0,)):
    command, env, fds = handle
    p = subprocess.run([*command, *args], env=env, pass_fds=fds, stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=43200)
    if p.returncode not in allowed:
        fail("BACKUP_REPOSITORY")
    if not lines:
        return p.stdout
    return [json.loads(line) for line in p.stdout.splitlines() if line.startswith("{")]


def boot_files(location):
    result = {}
    for here, dirs, names in os.walk(location):
        folder = Path(here)
        dirs[:] = [name for name in dirs if name != "opiarch-recovery"]
        for name in sorted(names):
            p = folder / name
            if name in {"extlinux.opiarch.previous", "extlinux.before-edid",
                        "opiarch-bootstrap.hash", "opiarch-bootstrap.pub", "opiarch-bootstrap.allow-shared"}:
                continue
            if p.is_symlink() or not p.is_file():
                fail("BACKUP_WORKSPACE")
            result[str(p.relative_to(location))] = s.file_digest(p)
    return result


@contextmanager
def checkpoint(profile):
    identity = s.layout()
    try:
        WORK.mkdir(mode=0o700)
    except FileExistsError:
        fail("BACKUP_WORKSPACE")
    created = []
    try:
        def snapshot(source, name):
            target = WORK / name
            s.tool("btrfs", "subvolume", "snapshot", "-r", str(source), str(target), timeout=90)
            created.append(target)
        names = []
        if profile in {"system", "complete"}:
            with s.pacman_idle():
                s.boot_bundle(Path("/boot"), Path("/"), identity)
                before = boot_files(Path("/boot"))
                if not before:
                    fail("BACKUP_WORKSPACE")
                snapshot("/", "root")
                for name in before:
                    out = WORK / "boot" / name
                    out.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(Path("/boot") / name, out)
                if boot_files(WORK / "boot") != before or boot_files(Path("/boot")) != before:
                    fail("BACKUP_WORKSPACE")
                _, release, _ = s.boot_bundle(WORK / "boot", WORK / "root", identity)
                record = identity | {"schema": 1, "profile": profile, "kernel": release,
                                     "boot_files": before}
                s.save(WORK / "checkpoint.json", record)
            names.extend(WORK / name for name in ("root", "boot", "checkpoint.json"))
        if profile in {"home", "complete"}:
            snapshot("/home", "home")
            names.append(WORK / "home")
        yield names
    finally:
        for path in reversed(created):
            s.tool("btrfs", "subvolume", "delete", str(path), timeout=60)
        shutil.rmtree(WORK)


def journal(operation, result=None, error=None):
    STATE.mkdir(mode=0o700, exist_ok=True)
    s.trusted(STATE, directory=True, mode_mask=0o077)
    path = STATE / "history.json"
    previous = s.json_read(path) if path.exists() else []
    item = {"operation": operation, "time": s.now(), "ok": error is None,
            "error": error, "result": result}
    history = [item, *previous][:40]
    s.save(path, history)
    backup_runs = [row for row in history if row["operation"] in {"create", "scheduled"}]
    latest = next((row["time"] for row in backup_runs if row["ok"]), None)
    error_run = next((row for row in backup_runs if not row["ok"]), None)
    s.save(STATUS, {"last_success": latest, "last_error": error_run["time"] if error_run else None}, 0o644)


def create(data, reviewed, handle):
    profile = reviewed["profile"]
    with checkpoint(profile) if profile != "custom" else nullcontext(
            [Path(path) for path in reviewed["sources"]]) as paths:
        excludes = [*EXCLUDE, str(SECRETS), str(STATE)]
        excludes += [str(WORK / "root" / name) for name in VOLATILE]
        excludes += [str(WORK / "root" / str(SECRETS).lstrip("/")),
                     str(WORK / "root/var/lib/opiarch/backup")]
        if Path(reviewed["destination"]["location"]).is_absolute():
            target = Path(reviewed["destination"]["location"])
            excludes.append(str(WORK / "root" / target.relative_to("/")))
        if profile == "custom":
            excludes += data["exclude"]
            excludes += [str(Path("/") / name) for name in VOLATILE if name != "home"]
        flags = [flag for item in excludes for flag in ("--exclude", item)]
        packages.progress("backup_copy")
        events = invoke(handle, "backup", "--one-file-system", "--json",
                        "--tag", f"opiarch,{profile}", *flags, "--", *map(str, paths), lines=True)
    result = next((row for row in reversed(events) if row.get("message_type") == "summary"), {})
    if not result.get("snapshot_id"):
        fail("BACKUP_REPOSITORY")
    summary = {key: result[key] for key in ("snapshot_id", "total_bytes_processed", "data_added",
                                         "data_added_packed", "total_duration") if key in result}
    elapsed = summary.get("total_duration")
    if elapsed and "total_bytes_processed" in summary:
        summary["average_source_bytes_per_second"] = round(summary["total_bytes_processed"] / elapsed)
    packages.progress("backup_verify")
    if snapshot_id(summary["snapshot_id"]) not in {row["id"] for row in listing(handle)}:
        fail("BACKUP_REPOSITORY")
    return summary


def snapshot_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
        raise Error("INVALID_ARGUMENT")
    return value


def archive_path(value):
    if not isinstance(value, str) or not value.startswith("/") or value == "/":
        fail("BACKUP_RESTORE")
    path = PurePosixPath(value)
    if str(path) != value or ".." in path.parts or any(c in value for c in "*?[]\\\n\r\x00"):
        fail("BACKUP_RESTORE")
    if any(ord(c) < 32 for c in value):
        fail("BACKUP_RESTORE")
    return value


def extract(handle, ident, selected, target):
    path = PurePosixPath(selected)
    # Scope the snapshot to the archived parent. This preserves metadata for the
    # requested entry without applying unrelated ancestor ownership to the target.
    invoke(handle, "restore", f"{ident}:{path.parent}", "--target", str(target),
           "--include", f"/{path.name}", "--verify")


def listing(handle):
    rows = json.loads(invoke(handle, "snapshots", "--json", "--tag", "opiarch"))
    return [{"id": row["id"], "time": row["time"], "paths": row["paths"],
             "tags": row.get("tags", []), "summary": row.get("summary", {})} for row in rows]


def retained(data, handle):
    args = [f"--keep-{key}={value}" for key, value in data["retention"].items()]
    rows = json.loads(invoke(handle, "forget", "--dry-run", "--json", "--tag", "opiarch",
                             "--keep-tag", "opiarch-protected", *args))
    return sorted(snapshot_id(row["id"]) for group in rows or [] for row in group.get("remove") or [])


def operations(action, *, profile=None, token=None, snapshot=None, path=None, value=None, seconds=None,
               already_locked=False, configuration=None):
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    with nullcontext() if already_locked else s.lock():
        if action == "history":
            return {"history": s.json_read(STATE / "history.json") if (STATE / "history.json").exists() else []}
        if action == "configure":
            return configure(configuration, token)
        data = settings()
        if action == "schedule":
            return schedule(data, value, seconds, token)
        reviewed = review(data, profile)
        if action == "plan":
            return reviewed
        if action in {"create", "init"} and token != reviewed["plan_token"]:
            raise Error("STALE_PLAN")
        with repo(data, reviewed["destination"]) as handle:
            if action == "list":
                return {"snapshots": listing(handle)}
            if action == "verify":
                invoke(handle, "check", "--read-data")
                journal(action, {"integrity": "verified"})
                return {"integrity": "verified"}
            if action in {"browse", "restore-plan", "restore", "protect", "unprotect"}:
                ident = snapshot_id(snapshot)
                if ident not in {row["id"] for row in listing(handle)}:
                    fail("BACKUP_RESTORE")
                if action == "browse":
                    rows = invoke(handle, "ls", "--json", ident, *([archive_path(path)] if path else []), lines=True)
                    return {"entries": [{key: row.get(key) for key in ("path", "type", "size")}
                                        for row in rows if row.get("path")][:500]}
                if action in {"protect", "unprotect"}:
                    expected = digest([action, ident, reviewed["plan_token"]])
                    if token is None:
                        return {"snapshot": ident, "operation": action, "plan_token": expected}
                    require_token(token)
                    if token != expected:
                        raise Error("STALE_PLAN")
                    invoke(handle, "tag", "--add" if action == "protect" else "--remove", "opiarch-protected", ident)
                    return {"protected": action == "protect"}
                selected = archive_path(path)
                matching = invoke(handle, "ls", "--json", ident, selected, lines=True)
                if not any(row.get("path") == selected and row.get("type") in {"file", "dir"} for row in matching):
                    fail("BACKUP_RESTORE")
                target = trusted(absolute(data["restore_directory"]), directory=True, private=True) / ("restore-" + ident[:12] + "-" + digest(selected)[:8])
                if action == "restore-plan":
                    if target.exists() or target.is_symlink():
                        fail("BACKUP_RESTORE")
                    return {"target": str(target), "snapshot": ident, "path": selected,
                            "plan_token": digest([reviewed["plan_token"], selected, ident, str(target)])}
                require_token(token)
                if token != digest([reviewed["plan_token"], selected, ident, str(target)]):
                    raise Error("STALE_PLAN")
                if target.exists() or target.is_symlink():
                    fail("BACKUP_RESTORE")
                target.mkdir(mode=0o700)
                try:
                    extract(handle, ident, selected, target)
                except BaseException:
                    shutil.rmtree(target)
                    raise
                journal(action, {"target": str(target), "snapshot": ident})
                return {"target": str(target), "snapshot": ident}
            if action in {"retention-plan", "forget"}:
                ids = retained(data, handle)
                plan_token = digest([reviewed["plan_token"], ids])
                if action == "retention-plan":
                    return {"remove": ids, "prune": False, "plan_token": plan_token}
                if token != plan_token:
                    raise Error("STALE_PLAN")
                if ids:
                    invoke(handle, "forget", *ids)
                journal(action, {"removed": len(ids)})
                return {"removed": len(ids), "pruned": False}
            if action == "prune":
                expected = digest(["prune", reviewed["plan_token"]])
                if token is None:
                    return {"prune": True, "plan_token": expected}
                if token != expected:
                    raise Error("STALE_PLAN")
                invoke(handle, "prune")
                return {"pruned": True}
            if action == "init":
                invoke(handle, "init")
                return {"initialized": True}
            if action in {"create", "scheduled"}:
                result = create(data, reviewed, handle)
                journal(action, result)
                return result
    raise Error("INVALID_ARGUMENT")


def status():
    scheduled = Path("/etc/systemd/system/timers.target.wants/opiarch-backup.timer").is_symlink()
    history = {}
    if STATUS.exists():
        try:
            history = s.json_read(STATUS)
        except Error:
            pass
    next_run = None
    if scheduled:
        try:
            next_run = packages.capture("/usr/bin/systemctl", "show", "opiarch-backup.timer",
                                        "-p", "NextElapseUSecRealtime", "--value", timeout=5).strip() or None
        except (Error, OSError, subprocess.SubprocessError):
            pass
    return {"available": Path(RESTIC).is_file(), "configured": CONFIG.is_file(),
            "scheduled": scheduled, "next_run": next_run, **history}


def configure(changes, token):
    if not isinstance(changes, dict) or set(changes) & {"schedule", "time"}:
        raise Error("INVALID_ARGUMENT")
    previous = settings() if CONFIG.exists() or CONFIG.is_symlink() else {}
    proposed = validate(previous | changes)
    checked = review(proposed)
    expected = digest([previous, checked["plan_token"]])
    if token is None:
        return checked | {"plan_token": expected}
    if token != expected:
        raise Error("STALE_PLAN")
    trusted(CONFIG.parent, directory=True)
    s.save(CONFIG, proposed)
    return status()


def schedule(data, value, seconds, token):
    if value not in {"off", "daily", "weekly", "monthly"} or type(seconds) is not int or not 0 <= seconds < 86400 or seconds % 60:
        raise Error("INVALID_ARGUMENT")
    time = f"{seconds // 3600:02}:{seconds // 60 % 60:02}"
    expected = digest([data, value, time])
    if token is None:
        return {"schedule": value, "time": time, "plan_token": expected}
    if token != expected:
        raise Error("STALE_PLAN")
    drop = Path("/etc/systemd/system/opiarch-backup.timer.d")
    if value == "off":
        packages.capture("/usr/bin/systemctl", "disable", "--now", "opiarch-backup.timer")
    else:
        drop.mkdir(mode=0o755, exist_ok=True)
        trusted(drop, directory=True)
        day = {"daily": "*-*-*", "weekly": "Mon *-*-*", "monthly": "*-*-01"}[value]
        s.atomic(drop / "schedule.conf", f"[Timer]\nOnCalendar=\nOnCalendar={day} {time}:00\n", 0o644)
        packages.capture("/usr/bin/systemctl", "daemon-reload")
        packages.capture("/usr/bin/systemctl", "enable", "--now", "opiarch-backup.timer")
        packages.capture("/usr/bin/systemctl", "restart", "opiarch-backup.timer")
    s.save(CONFIG, data | {"schedule": value, "time": time})
    return {"schedule": value, "time": time}


def before_change(reason, *, already_locked=False):
    if not CONFIG.exists() and not CONFIG.is_symlink():
        return
    data = settings()
    if reason in data["before_changes"]:
        operations("scheduled", already_locked=already_locked)
        return True
    return False


@contextmanager
def guard(reason):
    before_change(reason, already_locked=True)
    yield


def timed():
    try:
        if settings()["schedule"] == "off":
            return {}
        return operations("scheduled")
    except (Error, OSError, subprocess.SubprocessError) as exc:
        # Keep the error visible even when the repository cannot be opened.
        with s.lock():
            journal("scheduled", error=getattr(exc, "reason", None) or "BACKUP_DESTINATION")
        raise


def request(action, *, polkit=False, **options):
    if action == "profiles" and not options:
        return {"profiles": list(PROFILES)}
    if action == "destinations":
        action = "plan"
    if action not in {"plan", "create", "list", "browse", "verify", "restore-plan", "restore",
                      "retention-plan", "forget", "schedule", "history", "init", "protect", "unprotect", "prune", "configure"}:
        raise Error("INVALID_ARGUMENT")
    if polkit:
        return packages.authorize(["/usr/bin/pkexec", "/usr/lib/opiarch/manage-backup", action,
                                   json.dumps(options, ensure_ascii=True)])
    try:
        return operations(action, **options)
    except (Error, OSError, ValueError, subprocess.SubprocessError) as exc:
        if action == "create" and os.geteuid() == 0:
            with s.lock():
                journal(action, error=getattr(exc, "reason", None) or "BACKUP_REPOSITORY")
        if isinstance(exc, Error):
            raise
        fail("BACKUP_REPOSITORY")
