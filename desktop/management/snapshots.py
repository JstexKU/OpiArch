# SPDX-License-Identifier: GPL-3.0-only
"""OpiArch recovery points and signed-transaction coordination."""
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import mmap
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import uuid

from .core import Error, digest, localized, require_token, tool

ROOT = Path("/")
BOOT = Path("/boot")
MOUNT = Path("/.snapshots")
STATE = Path("/var/lib/opiarch")
POLICY = Path("/etc/opiarch/snapshots.json")
DEFAULTS = {"before_update": True, "before_packages": True, "before_desktop": True,
            "periodic": True, "keep_automatic": 5, "minimum_free_mib": 512}
ID = re.compile(r"[0-9a-f]{24}")
ROOT_VOLUME = re.compile(r"@(?:opiarch-restore-[0-9a-f]{24})?")
BOOT_PATH = re.compile(r"/[A-Za-z0-9._/-]+")
CAPTURE_LIMIT = 512 * 1024**2
PACMAN_LOCK_MARKER = re.compile(r"opiarch-snapshot-lock [0-9]+\n")
REASONS = {"manual", "before_update", "before_packages", "before_desktop", "periodic"}
SEGMENTS = {"/home": "/@home", "/var/log": "/@log", "/var/cache": "/@cache", "/.snapshots": "/@snapshots"}
DETAILS = {
    "LAYOUT": ("The mounted root, snapshot and boot partitions do not match the OpiArch layout.",
               "Корень, снимки и загрузочный раздел не соответствуют схеме OpiArch."),
    "SNAPSHOT_SPACE": ("Free space on Btrfs before creating a recovery point.",
                       "Освободите место на Btrfs перед созданием точки восстановления."),
    "SNAPSHOT_HEALTH": ("Check the Btrfs device statistics and filesystem health.",
                        "Проверьте счётчики ошибок устройств и состояние Btrfs."),
    "SNAPSHOT_BOOT": ("The boot configuration, kernel modules or boot files cannot be paired safely.",
                       "Не удалось безопасно сопоставить конфигурацию загрузки, модули ядра и файлы /boot."),
    "SNAPSHOT_DATA": ("The selected recovery point has missing or inconsistent metadata.",
                       "У точки восстановления отсутствуют или несогласованы метаданные."),
    "SNAPSHOT_PROTECTED": ("Unprotect the snapshot before explicitly deleting it.",
                            "Снимите защиту перед явным удалением снимка."),
    "RECOVERY_ACTIVE": ("A recovery is already in progress. Finish it or cancel it before staging.",
                        "Восстановление уже выполняется. Завершите его или отмените до подготовки."),
    "RECOVERY_STATE": ("This action is unavailable in the current recovery state.",
                       "Действие недоступно на текущем этапе восстановления."),
    "SNAPSHOT_POLICY": ("Correct the root-owned snapshot policy before retrying.",
                         "Исправьте политику снимков, принадлежащую root, и повторите."),
    "SNAPSHOT_UNAVAILABLE": ("The required recovery point could not be saved. Check mounts, free space and Btrfs.",
                             "Обязательная точка восстановления не сохранена. Проверьте разделы, место и Btrfs."),
}


def fail(reason, code="PRECONDITION_FAILED"):
    raise Error(code, reason, localized(*DETAILS[reason]))


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def file_digest(path):
    if path.is_symlink() or not path.is_file():
        fail("SNAPSHOT_BOOT")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def trusted(path, directory=False, mode_mask=0o022):
    meta = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if not kind(meta.st_mode) or meta.st_uid != 0 or meta.st_mode & mode_mask:
        fail("SNAPSHOT_DATA")
    return path


def json_read(path):
    try:
        return json.loads(trusted(path).read_text())
    except (OSError, ValueError):
        fail("SNAPSHOT_DATA")


def flush_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic(path, value, mode=0o600):
    fd, temporary = tempfile.mkstemp(prefix=".opiarch-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            if mode is not None:
                os.fchmod(stream.fileno(), mode)
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        flush_directory(path.parent)
    finally:
        Path(temporary).unlink(missing_ok=True)


def save(path, data, mode=0o600):
    atomic(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n", mode)


def policy():
    if not os.path.lexists(POLICY):
        return DEFAULTS.copy()
    try:
        trusted(POLICY.parent, directory=True)
        data = json_read(POLICY)
        if not isinstance(data, dict) or data.keys() - DEFAULTS.keys():
            fail("SNAPSHOT_POLICY")
        for key, value in data.items():
            current = DEFAULTS[key]
            if type(value) is not type(current) or (key == "keep_automatic" and not 1 <= value <= 40) or (
                    key == "minimum_free_mib" and not 256 <= value <= 65536):
                fail("SNAPSHOT_POLICY")
        return DEFAULTS | data
    except (OSError, Error):
        fail("SNAPSHOT_POLICY")


def mounted(path):
    data = tool("findmnt", "-J", "-o", "TARGET,FSTYPE,UUID,FSROOT", "-M", str(path), optional=True)
    if not data:
        fail("LAYOUT")
    rows = json.loads(data)["filesystems"]
    if len(rows) != 1 or rows[0]["target"] != str(path):
        fail("LAYOUT")
    return rows[0]


def layout():
    root, boot = mounted(ROOT), mounted(BOOT)
    if (root["fstype"] != "btrfs" or not root["uuid"] or
            not ROOT_VOLUME.fullmatch(root["fsroot"].removeprefix("/")) or
            boot["fstype"] != "vfat" or not boot["uuid"]):
        fail("LAYOUT")
    for path, subvolume in SEGMENTS.items():
        expected = mounted(Path(path))
        if expected["fstype"] != "btrfs" or expected["uuid"] != root["uuid"] or expected["fsroot"] != subvolume:
            fail("LAYOUT")
    return {"root_uuid": root["uuid"].lower(), "boot_uuid": boot["uuid"].lower(),
            "root_volume": root["fsroot"].removeprefix("/")}


@contextmanager
def lock():
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    STATE.mkdir(mode=0o700, exist_ok=True)
    trusted(STATE, directory=True, mode_mask=0o077)
    fd = os.open(STATE / "lock", os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(fd, "r+") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Error("BUSY") from None
        yield


@contextmanager
def pacman_idle():
    from .packages import db_path
    database = db_path()
    if database != Path("/var/lib/pacman"):
        fail("LAYOUT")
    lock_path = database / "db.lck"
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600)
    except FileExistsError:
        from .packages import pacman_busy
        raise pacman_busy() from None
    with os.fdopen(fd, "w") as stream:
        identity = os.fstat(stream.fileno())
        try:
            stream.write(f"opiarch-snapshot-lock {os.getpid()}\n")
            stream.flush()
            yield
        finally:
            try:
                current = lock_path.lstat()
            except FileNotFoundError:
                pass
            else:
                if os.path.samestat(identity, current):
                    lock_path.unlink()


def extlinux(config):
    if len(config) > 32768 or not config.isascii():
        fail("SNAPSHOT_BOOT")
    defaults = re.findall(r"^DEFAULT ([a-z0-9-]+)$", config, re.M | re.I)
    if len(defaults) != 1:
        fail("SNAPSHOT_BOOT")
    entries = {}
    label = None
    for raw in config.splitlines():
        key, _, value = raw.strip().partition(" ")
        if key.upper() == "LABEL":
            label = value
            if label in entries or not re.fullmatch(r"[a-z0-9-]+", label):
                fail("SNAPSHOT_BOOT")
            entries[label] = {}
        elif label and key.upper() in {"LINUX", "INITRD", "FDT", "APPEND"}:
            if key.upper() in entries[label]:
                fail("SNAPSHOT_BOOT")
            entries[label][key.upper()] = value
    if defaults[0] not in entries:
        fail("SNAPSHOT_BOOT")
    return defaults[0], entries


def boot_entry(config, identity, label=None):
    default, entries = extlinux(config)
    if label is None:
        label = default if identity["root_volume"] == "@" else (
            "recovery-" + identity["root_volume"].removeprefix("@opiarch-restore-"))
    row = entries.get(label, {})
    if set(row) != {"LINUX", "INITRD", "FDT", "APPEND"}:
        fail("SNAPSHOT_BOOT")
    args = row["APPEND"].split()
    if ([a.lower() for a in args if a.startswith("root=")] != ["root=uuid=" + identity["root_uuid"]] or
            [a for a in args if a.startswith("rootflags=")] != ["rootflags=subvol=" + identity["root_volume"]] or
            any(not re.fullmatch(r"[a-zA-Z0-9_=,@.:+/-]+", a) for a in args) or "rw" not in args):
        fail("SNAPSHOT_BOOT")
    for key in ("LINUX", "INITRD", "FDT"):
        path = row[key]
        if not BOOT_PATH.fullmatch(path) or any(t in {"", ".", ".."} for t in path[1:].split("/")):
            fail("SNAPSHOT_BOOT")
    return row


def asset(root, name):
    if root.is_symlink():
        fail("SNAPSHOT_BOOT")
    rel = PurePosixPath(name.lstrip("/"))
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        fail("SNAPSHOT_BOOT")
    path = root
    for part in rel.parts:
        path /= part
        if path.is_symlink():
            fail("SNAPSHOT_BOOT")
    if not path.is_file():
        fail("SNAPSHOT_BOOT")
    return path


def boot_bundle(boot, source_root, identity):
    conf = asset(boot, "extlinux/extlinux.conf")
    entry = boot_entry(conf.read_text(), identity)
    files = [entry[key].lstrip("/") for key in ("LINUX", "INITRD", "FDT")]
    from .packages import capture
    initrd = asset(boot, entry["INITRD"])
    listing = capture("/usr/bin/lsinitcpio", "-l", str(initrd), timeout=30)
    releases = set(re.findall(r"(?:^|\s)(?:usr/)?lib/modules/([a-zA-Z0-9_.+-]+)(?:/|\s|$)", listing, re.M))
    modules = source_root / "usr/lib/modules"
    if len(releases) != 1:
        fail("SNAPSHOT_BOOT")
    release, = releases
    if not (modules / release / "modules.dep").is_file() or (modules / release).is_symlink():
        fail("SNAPSHOT_BOOT")
    # Standard OpiArch ARM images carry the kernel build banner in Image.
    image = asset(boot, entry["LINUX"])
    if not 0 < image.stat().st_size <= CAPTURE_LIMIT:
        fail("SNAPSHOT_BOOT")
    with image.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        if data.find(b"Linux version " + release.encode() + b" ") < 0:
            fail("SNAPSHOT_BOOT")
    files.append("extlinux/extlinux.conf")
    if sum(asset(boot, file).stat().st_size for file in files) > CAPTURE_LIMIT:
        fail("SNAPSHOT_BOOT")
    return entry, release, {file: file_digest(asset(boot, file)) for file in files}


def store(mount=None, create=False):
    place = (mount or MOUNT) / "opiarch"
    if create:
        place.mkdir(mode=0o700, exist_ok=True)
    return trusted(place, directory=True, mode_mask=0o077)


def entry_dir(base, ident):
    if not isinstance(ident, str) or not ID.fullmatch(ident):
        raise Error("INVALID_ARGUMENT")
    return trusted(base / ident, directory=True, mode_mask=0o077)


def metadata(place):
    result = json_read(place / "point.json")
    if (not isinstance(result, dict) or result.get("id") != place.name or
            result.get("type") not in REASONS or type(result.get("protected")) is not bool):
        fail("SNAPSHOT_DATA")
    return result


def entries(base):
    found = []
    for path in base.iterdir():
        if ID.fullmatch(path.name):
            found.append(metadata(entry_dir(base, path.name)))
    return sorted(found, key=lambda row: (row["created_at"], row["id"]), reverse=True)


def index(base, *, boot=None, identity=None):
    result = entries(base)
    pending = base / "pending.json"
    queued = json_read(pending) if os.path.lexists(pending) else None
    history_dir = base / "history"
    history = []
    if os.path.lexists(history_dir):
        trusted(history_dir, directory=True, mode_mask=0o077)
        history = sorted((json_read(path) for path in history_dir.glob("*.json")),
                         key=lambda item: item["recorded_at"], reverse=True)[:30]
    review = prepare_review = None
    if queued:
        from . import recovery
        if queued.get("staged"):
            review = recovery.review_online(queued, identity or layout(), boot or BOOT)
        else:
            try:
                prepare_review = recovery.preparation(queued, identity or layout(), boot or BOOT)
            except Error:
                pass
    save(base.parent / "opiarch-index.json",
         {"points": result, "pending": queued, "recovery_history": history, "boot_review": review,
          "prepare_review": prepare_review}, 0o644)


def archive_recovery(base, queued, state):
    directory = base / "history"
    directory.mkdir(mode=0o700, exist_ok=True)
    trusted(directory, directory=True, mode_mask=0o077)
    item = queued | {"state": state, "recorded_at": now()}
    save(directory / (digest(item) + ".json"), item)


def subvolume_id(source):
    trusted(source, directory=True)
    readonly = tool("btrfs", "property", "get", "-ts", str(source), "ro")
    output = tool("btrfs", "subvolume", "show", str(source))
    match = re.search(r"^\s*UUID:\s*([0-9a-f-]{36})\s*$", output, re.M)
    if readonly != "ro=true" or not match:
        fail("SNAPSHOT_DATA")
    return match.group(1)


def remove(base, ident):
    place = entry_dir(base, ident)
    point = metadata(place)
    if point["protected"]:
        fail("SNAPSHOT_PROTECTED")
    queued = base / "pending.json"
    if os.path.lexists(queued) and json_read(queued).get("id") == ident:
        fail("SNAPSHOT_PROTECTED")
    source = place / "root"
    if subvolume_id(source) != point.get("subvolume_uuid"):
        fail("SNAPSHOT_DATA")
    tool("btrfs", "subvolume", "delete", str(source), timeout=30)
    shutil.rmtree(place)
    flush_directory(base)


def retention(base, config, incoming):
    automatic = [p for p in entries(base) if p["type"] != "manual" and not p["protected"]]
    pending = base / "pending.json"
    if os.path.lexists(pending):
        queued_id = json_read(pending).get("id")
        automatic = [p for p in automatic if p["id"] != queued_id]
    allowed = config["keep_automatic"] - int(incoming)
    for point in reversed(automatic[max(0, allowed):]):
        remove(base, point["id"])
    index(base)


def check_health():
    output = tool("btrfs", "device", "stats", str(ROOT))
    counts = [int(value) for value in re.findall(r"^\[[^]]+\]\.\w+\s+(\d+)$", output, re.M)]
    if not counts or any(counts):
        fail("SNAPSHOT_HEALTH")


def clean_title(value, length):
    if not isinstance(value, str) or len(value) > length or not all(c.isprintable() for c in value):
        raise Error("INVALID_ARGUMENT")
    return value.strip()


def create(base, identity, reason, title="", description=""):
    title = clean_title(title, 80)
    description = clean_title(description, 240)
    check_health()
    config = policy()
    retention(base, config, reason != "manual")
    entry, release, files = boot_bundle(BOOT, ROOT, identity)
    free = shutil.disk_usage(MOUNT).free
    if free < config["minimum_free_mib"] * 1024**2 + sum(asset(BOOT, name).stat().st_size for name in files):
        fail("SNAPSHOT_SPACE")
    ident = uuid.uuid4().hex[:24]
    stage = Path(tempfile.mkdtemp(prefix=".point-", dir=base))
    try:
        copied = stage / "boot"
        for name, checksum in files.items():
            output = copied / name
            output.parent.mkdir(parents=True, exist_ok=True)
            with asset(BOOT, name).open("rb") as source, output.open("xb") as target:
                shutil.copyfileobj(source, target)
                target.flush()
                os.fsync(target.fileno())
            if file_digest(output) != checksum or file_digest(asset(BOOT, name)) != checksum:
                fail("SNAPSHOT_BOOT")
        tool("btrfs", "subvolume", "snapshot", "-r", str(ROOT), str(stage / "root"), timeout=60)
        from .system import image_commit
        from .packages import inventory
        data = identity | {"id": ident, "type": reason, "title": title, "description": description,
                           "created_at": now(), "kernel": release, "running_kernel": os.uname().release,
                           "system_build": image_commit(), "protected": False, "read_only": True,
                           "boot_bytes": sum(asset(copied, name).stat().st_size for name in files),
                           "boot_files": files, "boot_entry": entry, "packages_digest": digest(inventory()),
                           "subvolume_uuid": subvolume_id(stage / "root"), "transaction": None}
        save(stage / "point.json", data)
        stage.rename(base / ident)
        flush_directory(base)
        tool("btrfs", "filesystem", "sync", str(MOUNT), timeout=60)
        index(base)
        return data
    except Exception:
        if (stage / "root").is_dir():
            tool("btrfs", "subvolume", "delete", str(stage / "root"), timeout=30)
        if stage.exists():
            shutil.rmtree(stage)
        raise


def public_point(point):
    return {key: value for key, value in point.items() if key not in {
        "boot_entry", "boot_files", "packages_digest", "subvolume_uuid", "root_uuid", "boot_uuid"}}


def status():
    try:
        identity = layout()
        index_path = MOUNT / "opiarch-index.json"
        report = json_read(index_path) if os.path.lexists(index_path) else {"points": [], "pending": None}
        settings = policy()
        from . import recovery
        review = report.get("boot_review")
        if review and report["pending"]:
            state, actions = recovery.choices(report["pending"], identity["root_volume"], review["default"],
                                              review["original_default"])
            review |= {"state": state, "actions": actions, "active_root": identity["root_volume"]}
        return {"available": True, "root_volume": identity["root_volume"], "boot_review": review,
                "prepare_review": report.get("prepare_review"),
                "snapshots": [public_point(point) for point in report["points"]],
                "pending": report["pending"], "recovery_history": report.get("recovery_history", []), "free_bytes": shutil.disk_usage(MOUNT).free,
                "policy": settings, "filesystem": tool("btrfs", "filesystem", "usage", "-b", str(MOUNT), optional=True),
                "device_statistics": tool("btrfs", "device", "stats", str(ROOT), optional=True)}
    except Error as error:
        return {"available": False, "message": error.detail, "snapshots": []}


def plan(action, snapshot, value=None, *, report=None):
    from . import recovery
    if action in recovery.BOOT_ACTIONS and value is None:
        return recovery.plan_online(action, snapshot)
    if action not in {"delete", "protect", "restore", "cancel"}:
        raise Error("INVALID_ARGUMENT")
    if not isinstance(snapshot, str) or not ID.fullmatch(snapshot):
        raise Error("INVALID_ARGUMENT")
    if action == "protect" and value not in {"on", "off"}:
        raise Error("INVALID_ARGUMENT")
    if action != "protect" and value is not None:
        raise Error("INVALID_ARGUMENT")
    state = status() if report is None else report
    if not state["available"]:
        fail("LAYOUT")
    point = next((p for p in state["snapshots"] if p["id"] == snapshot), None)
    if point is None or (action == "cancel" and (state["pending"] or {}).get("id") != snapshot):
        fail("SNAPSHOT_DATA")
    pending = state["pending"]
    if action == "restore" and pending:
        fail("RECOVERY_ACTIVE")
    if action == "cancel" and pending and (pending.get("staged") or pending.get("state") == "preparing"):
        fail("RECOVERY_ACTIVE")
    if action == "delete" and (point["protected"] or (state["pending"] or {}).get("id") == snapshot):
        fail("SNAPSHOT_PROTECTED")
    result = {"action": action, "id": snapshot, "value": value, "point": point,
              "pending": state["pending"], "offline_only": action == "restore"}
    return result | {"plan_token": digest(result)}


def verify_point(place, identity):
    info = metadata(place)
    if (any(info.get(key) != identity[key] for key in ("root_uuid", "boot_uuid")) or
            subvolume_id(place / "root") != info.get("subvolume_uuid")):
        fail("SNAPSHOT_DATA")
    entry, release, checksums = boot_bundle(place / "boot", place / "root", info)
    if (info["boot_entry"] != entry or info["boot_files"] != checksums or info["kernel"] != release):
        fail("SNAPSHOT_BOOT")
    from .packages import capture
    db = place / "root/var/lib/pacman"
    trusted(db, directory=True)
    trusted(db / "local", directory=True)
    packages = capture("/usr/bin/pacman", "--dbpath", str(db), "-Q", timeout=30)
    if digest(dict(line.split(maxsplit=1) for line in packages.splitlines())) != info["packages_digest"]:
        fail("SNAPSHOT_DATA")
    return info


def change(action, snapshot, token, value=None):
    from . import recovery
    if action in recovery.BOOT_ACTIONS and value is None:
        return recovery.apply_online(action, snapshot, token)
    require_token(token)
    with lock(), pacman_idle():
        identity = layout()
        base = store(create=True)
        index(base)
        if plan(action, snapshot, value)["plan_token"] != token:
            raise Error("STALE_PLAN")
        place = entry_dir(base, snapshot)
        point = metadata(place)
        pending = base / "pending.json"
        if action == "delete":
            remove(base, snapshot)
        elif action == "protect":
            save(place / "point.json", point | {"protected": value == "on"})
        elif action == "restore":
            verify_point(place, identity)
            save(pending, {"id": snapshot, "scheduled_at": now(), "state": "scheduled"})
        else:
            archive_recovery(base, json_read(pending), "cancelled")
            pending.unlink()
        index(base)
    return {"id": snapshot, "action": action, "offline_only": action == "restore"}


def manual(title, description=""):
    with lock(), pacman_idle():
        return public_point(create(store(create=True), layout(), "manual", title, description))


@contextmanager
def checkpoint(reason, *, already_locked=False):
    if reason not in REASONS - {"manual"}:
        raise Error("INVALID_ARGUMENT")
    with (nullcontext() if already_locked else lock()):
        try:
            with pacman_idle():
                if policy()[reason]:
                    point = create(store(create=True), layout(), reason)
                else:
                    point = None
        except (OSError, ValueError, KeyError):
            fail("SNAPSHOT_UNAVAILABLE")
        outcome = {"snapshot_id": point["id"]} if point else {}
        if point and reason != "periodic":
            base = store()
            place = entry_dir(base, point["id"])
            save(place / "point.json", point | {"transaction": {"status": "started"}})
            index(base)
        try:
            yield outcome
        except Exception:
            outcome["status"] = "failed"
            raise
        finally:
            if point and reason != "periodic":
                save(place / "point.json", point | {"transaction": outcome or None})
                index(base)


def request(operation, *, polkit=False, **options):
    if operation == "refresh-recovery" and not options:
        if polkit:
            from .packages import authorize
            return authorize(["/usr/bin/pkexec", "/usr/lib/opiarch/manage-snapshots", operation])
        with lock():
            index(store())
        return status()
    if operation == "plan":
        return plan(**options)
    if polkit:
        from .packages import authorize
        if operation == "create":
            args = [clean_title(options["title"], 80), clean_title(options.get("description", ""), 240)]
        elif operation == "apply":
            require_token(options["token"])
            plan(options["action"], options["snapshot"], options.get("value"))
            args = [options["action"], options["snapshot"], options["token"], options.get("value") or "-"]
        else:
            raise Error("INVALID_ARGUMENT")
        return authorize(["/usr/bin/pkexec", "/usr/lib/opiarch/manage-snapshots", operation, *args])
    if operation == "create":
        return manual(**options)
    if operation == "apply":
        return change(**options)
    raise Error("INVALID_ARGUMENT")
