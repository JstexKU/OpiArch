#!/usr/bin/python -I
# SPDX-License-Identifier: GPL-3.0-only
"""Install signed management packages over the accepted Alpha overlay."""
import argparse
from contextlib import contextmanager
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile

REQUIRED = {"opiarch-management", "opiarch-control-center"}
ALLOWED = REQUIRED | {"opiarch-branding"}
STATE = "var/lib/opiarch"
BACKUPS = f"{STATE}/management-migrations"
POLICY = """[options]
Architecture = auto
SigLevel = Required TrustedOnly
LocalFileSigLevel = Required TrustedOnly
"""
REPO = Path(__file__).resolve().parents[1]
MANIFEST = REPO / "packaging/management-alpha-overlays.json"
FIRMWARE = "opiarch-firmware-ap6256"


class MigrationError(Exception):
    pass


def fail(message):
    raise MigrationError(message)


def relative(path):
    parts = path.split("/")
    if not path or any(piece in {"", ".", ".."} or
                       not all(c.isprintable() for c in piece) for piece in parts):
        fail("Invalid package path")
    return PurePosixPath(path)


def tree_path(root, name):
    """Reject symlinks and untrusted existing ancestors, including the root."""
    rel = relative(name)
    for directory in (root, *(root / p for p in reversed(rel.parents) if p != PurePosixPath("."))):
        try:
            meta = directory.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISDIR(meta.st_mode) or meta.st_uid != 0 or meta.st_mode & 0o022:
            fail(f"Unsafe destination directory: {directory}")
    return root / rel


def file_info(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError as error:
        if error.errno == errno.ELOOP:
            fail(f"Unsafe overlay file: {path}")
        raise
    with os.fdopen(fd, "rb") as stream:
        meta = os.fstat(stream.fileno())
        if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != 0
                or meta.st_nlink != 1 or meta.st_mode & 0o7022):
            fail(f"Unsafe overlay file: {path}")
        return {"sha256": hashlib.file_digest(stream, "sha256").hexdigest(),
                "mode": format(stat.S_IMODE(meta.st_mode), "04o"), "gid": meta.st_gid}


def sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def mark(snapshot, status):
    fd = os.open(snapshot / status, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    sync(snapshot / status)
    sync(snapshot)


@contextmanager
def locked(root):
    state = tree_path(root, f"{STATE}/lock")
    state.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(state, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "rb") as lock:
        fs = os.fstat(lock.fileno())
        if not stat.S_ISREG(fs.st_mode) or fs.st_uid != 0 or fs.st_nlink != 1 or fs.st_mode & 0o022:
            fail("Unsafe OpiArch management lock")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def database_idle(root):
    lock = tree_path(root, "var/lib/pacman/db.lck")
    if lock.is_symlink() or lock.exists():
        fail("Pacman is busy. Retry after the transaction finishes.")


class Pacman:
    def __init__(self, config, root=Path("/"), keyring=None):
        self.argv = ["/usr/bin/pacman", "--config", str(config), "--root", str(root)]
        self.environment = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
        if keyring is not None:
            self.argv.extend(("--gpgdir", str(keyring)))

    def __call__(self, *args, empty_ok=False):
        result = subprocess.run([*self.argv, *map(str, args)], check=False, text=True,
                                capture_output=True, env=self.environment)
        if result.returncode and not (empty_ok and result.returncode == 1 and not result.stdout and not result.stderr):
            error = result.stderr.strip() or result.stdout.strip()
            fail(f"Pacman {args[0]} failed: {error}")
        return result.stdout


def copy_input(path, target):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            fail("Package and signature inputs must be regular files")
        with target.open("xb") as dest:
            shutil.copyfileobj(stream, dest)


def pacman_path(root, absolute):
    prefix = str(root).rstrip("/") + "/"
    if not absolute.startswith(prefix):
        fail("Pacman returned a path outside the installation root")
    path = absolute.removeprefix(prefix).rstrip("/")
    relative(path)
    return path


def package_files(root, pacman, files, firmware=False, console_only=False):
    required, allowed = ({FIRMWARE}, {FIRMWARE}) if firmware else (REQUIRED, ALLOWED)
    if console_only and not firmware:
        required, allowed = {"opiarch-management"}, {"opiarch-management", "opiarch-branding"}
    versions, payload = {}, {}
    for package in files:
        name, version = pacman("-Qp", "--", package).split()
        if name not in allowed or name in versions:
            fail(f"Unexpected or duplicate package: {name}")
        versions[name] = version
        for line in pacman("-Qlpq", "--", package).splitlines():
            path = pacman_path(root, line)
            is_dir = line.endswith("/")
            if path in payload and (not is_dir or not payload[path][1]):
                fail(f"Conflicting package payloads: {path}")
            payload[path] = (name, is_dir)
    if not required <= versions.keys():
        fail("Missing required migration package")
    return versions, payload


def ownership(root, pacman, names):
    owners = {}
    for line in pacman("-Ql", empty_ok=True).splitlines():
        package, _, absolute = line.partition(" ")
        if absolute == "[no files]":
            continue
        path = pacman_path(root, absolute)
        if path in names:
            owners.setdefault(path, set()).add(package)
    return owners


def conflicts(root, pacman, payload, expected, archive_modified):
    owners = ownership(root, pacman, payload)
    parked = {}
    modified = set()
    for path, (package, is_dir) in payload.items():
        dest = tree_path(root, path)
        if is_dir:
            try:
                meta = dest.lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISDIR(meta.st_mode) or meta.st_uid != 0 or meta.st_mode & 0o022:
                fail(f"Unsafe package directory: {path}")
            continue
        if owners.get(path):
            if owners[path] != {package}:
                fail(f"Path owned by another package: {path}")
            file_info(dest)
            continue
        info = file_info(dest)
        if info is None:
            continue
        if path not in expected:
            fail(f"Unrecognized unowned conflict: {path}")
        if any(info[key] != expected[path][key] for key in ("sha256", "mode")):
            modified.add(path)
        parked[path] = info
    if modified != archive_modified:
        denied = ", ".join(sorted(modified - archive_modified))
        extra = ", ".join(sorted(archive_modified - modified))
        if denied:
            fail(f"Modified overlay files retained: {denied}. Review and explicitly approve each with --archive-modified.")
        fail(f"--archive-modified does not match a modified conflict: {extra}")
    return parked


def snapshot_files(root, directory, parked):
    snapshot = Path(tempfile.mkdtemp(prefix="alpha-", dir=directory))
    for path, info in parked.items():
        dest = tree_path(root, path)
        saved = snapshot / path
        saved.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if file_info(dest) != info:
            fail(f"Overlay changed before backup: {path}")
        shutil.copy2(dest, saved)
        if saved.stat().st_gid != info["gid"]:
            os.chown(saved, 0, info["gid"])
        if file_info(saved) != info:
            fail(f"Backup verification failed: {path}")
        sync(saved)
        for parent in saved.parents:
            sync(parent)
            if parent == snapshot:
                break
    manifest = snapshot / "manifest.json"
    manifest.write_text(json.dumps(parked, indent=2) + "\n")
    sync(manifest)
    sync(snapshot)
    sync(directory)
    return snapshot


def restore(root, pacman, snapshot, expected):
    database_idle(root)
    if (snapshot / "completed").exists():
        fail("Migration committed; recovery cannot overwrite package-owned paths")
    manifest = snapshot / "manifest.json"
    if file_info(manifest) is None:
        fail("No completed backup manifest")
    entries = json.loads(manifest.read_text())
    if not entries.keys() <= expected.keys():
        fail("Backup contains unknown paths")
    owners = ownership(root, pacman, entries)
    conflicts_found = []
    for path, info in entries.items():
        dest = tree_path(root, path)
        original = tree_path(snapshot, path)
        if file_info(original) != info:
            fail(f"Backup verification failed: {path}")
        if owners.get(path):
            conflicts_found.append(path)
            continue
        current = file_info(dest)
        if current == info:
            continue
        if current is not None:
            conflicts_found.append(path)
            continue
        # Restore without replacing a file that appears after the existence check.
        fd, name = tempfile.mkstemp(prefix=".opiarch-restore-", dir=dest.parent)
        os.close(fd)
        temp = Path(name)
        try:
            shutil.copy2(original, temp)
            if temp.stat().st_gid != info["gid"]:
                os.chown(temp, 0, info["gid"])
            sync(temp)
            os.link(temp, dest, follow_symlinks=False)
            sync(dest.parent)
        finally:
            temp.unlink(missing_ok=True)
    if conflicts_found:
        fail("Backup retained; recovery did not replace these paths: " + ", ".join(conflicts_found))
    if not (snapshot / "restored").exists():
        mark(snapshot, "restored")


def firmware_manifest():
    result = {}
    for entry in (REPO / "firmware/confirmed.sha256").read_text().splitlines():
        checksum, name = entry.split()
        if not re.fullmatch(r"[a-zA-Z0-9._-]+", name):
            fail("Invalid firmware manifest entry")
        result["usr/lib/firmware/brcm/" + name] = {"sha256": checksum, "mode": "0644"}
    return result


def verify_firmware_payload(archive, payload, expected):
    if {path for path, (_, directory) in payload.items() if not directory} != expected.keys():
        fail("Private firmware package must contain the exact verified file set")
    for path, info in expected.items():
        result = subprocess.run(["/usr/bin/bsdtar", "-xOf", str(archive), path],
                                capture_output=True, check=True, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
        if hashlib.sha256(result.stdout).hexdigest() != info["sha256"]:
            fail(f"Private firmware hash mismatch: {path}")


def install(root, pacman, directory, files, expected, archive_modified, *, firmware=False, console_only=False):
    database_idle(root)
    for backup in sorted(directory.glob("alpha-*")):
        if (backup / "manifest.json").is_file() and not any(
                (backup / status).is_file() for status in ("restored", "completed")):
            fail(f"Interrupted migration needs review: {backup}. Use restore after reviewing the state.")
    with tempfile.TemporaryDirectory(prefix=".packages-", dir=directory) as work:
        source = []
        for index, file in enumerate(files):
            dst = Path(work) / f"{index}-{Path(file).name}"
            copy_input(Path(file), dst)
            copy_input(Path(str(file) + ".sig"), Path(str(dst) + ".sig"))
            source.append(dst)
        versions, payload = package_files(root, pacman, source, firmware, console_only)
        # Resolve the full transaction before making any overlay file unavailable.
        pacman("-U", "--print", "--print-format", "%n", "--", *source)
        if firmware:
            verify_firmware_payload(source[0], payload, expected)
            alternates = {path + suffix for path in expected for suffix in (".xz", ".zst", ".gz")}
            if any(os.path.lexists(tree_path(root, path)) for path in alternates):
                fail("A compressed firmware alternative already exists; review its package ownership")
        parked = conflicts(root, pacman, payload, expected, archive_modified)
        snapshot = snapshot_files(root, directory, parked) if parked else None
        try:
            database_idle(root)
            if parked and ownership(root, pacman, parked):
                fail("Overlay ownership changed before installing")
            for path, info in parked.items():
                database_idle(root)
                dest = tree_path(root, path)
                if file_info(dest) != info:
                    fail(f"Overlay changed before installing: {path}")
                dest.unlink()
                sync(dest.parent)
            pacman("-U", "--noconfirm", "--", *source)
            installed = dict(line.split() for line in pacman("-Q", *sorted(versions)).splitlines())
            owners = ownership(root, pacman, payload)
            if installed != versions or any(owners.get(path) != {package} or
                                            file_info(tree_path(root, path)) is None
                                            for path, (package, is_dir) in payload.items() if not is_dir):
                fail("Installed package version or file ownership could not be verified")
        except (Exception, KeyboardInterrupt) as error:
            if snapshot:
                try:
                    restore(root, pacman, snapshot, expected)
                except (MigrationError, OSError, ValueError) as recovery:
                    fail(f"{error}\nRecovery needs review ({snapshot}): {recovery}")
                fail(f"{error}\nOverlay restored from {snapshot}")
            raise
        if snapshot:
            mark(snapshot, "completed")
        return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    migrate = sub.add_parser("install")
    migrate.add_argument("packages", nargs="+", type=Path)
    migrate.add_argument("--snapshot-before", action="store_true")
    migrate.add_argument("--archive-modified", action="append", default=[], metavar="USR_RELATIVE_PATH")
    private = sub.add_parser("firmware-private")
    private.add_argument("archive", type=Path)
    recover = sub.add_parser("restore")
    recover.add_argument("backup", help="alpha-* snapshot directory name printed by a failed migration")
    args = parser.parse_args()
    root = Path("/")
    try:
        if os.geteuid() != 0:
            fail("An administrator must run the migration")
        expected = json.loads(MANIFEST.read_text())["files"]
        with locked(root):
            directory = tree_path(root, f"{BACKUPS}/entry").parent
            directory.mkdir(mode=0o700, exist_ok=True)
            if directory.stat().st_mode & 0o077:
                fail("Management backup directory must be private")
            with tempfile.TemporaryDirectory(prefix=".policy-", dir=directory) as work:
                policy = Path(work) / "pacman.conf"
                policy.write_text(POLICY)
                pacman = Pacman(policy)
                if args.action == "restore":
                    if not re.fullmatch(r"alpha-[a-z0-9_]{8}", args.backup):
                        fail("Invalid backup directory name")
                    snapshot = tree_path(root, f"{BACKUPS}/{args.backup}/manifest.json").parent
                    restore(root, pacman, snapshot, expected | firmware_manifest())
                    print(f"Overlay restored: {snapshot}")
                    return 0
                if args.action == "firmware-private":
                    snapshot = install(root, pacman, directory, [args.archive], firmware_manifest(),
                                       set(), firmware=True)
                else:
                    if len(args.packages) not in (2, 3):
                        fail("Provide the two management packages and optionally the branding update")
                    if args.snapshot_before:
                        # The distribution helper uses the same lock as this migration.
                        # Hold the real Pacman exclusion during creation of the recovery point.
                        sys.path.insert(0, "/usr/lib/opiarch")
                        try:
                            from management import snapshots
                            from management.core import Error as SnapshotError
                            with snapshots.pacman_idle():
                                point = snapshots.create(snapshots.store(create=True), snapshots.layout(),
                                                         "manual", "Before OpiArch candidate update")
                        except (ImportError, OSError, ValueError, RuntimeError) as error:
                            fail(f"Recovery point failed: {error}")
                        except SnapshotError as error:
                            fail(f"Recovery point failed: {error}")
                        print(f"Btrfs recovery point: {point['id']}")
                    snapshot = install(root, pacman, directory, args.packages, expected, set(args.archive_modified))
                print("Verified package versions and file ownership")
                if snapshot:
                    print(f"Overlay backup: {snapshot}")
        if args.action == "install" and (REPO / "spi-release").exists():
            subprocess.run(["/usr/bin/python3", "-I", "-c",
                            "import sys; sys.path.insert(0, '/usr/lib/opiarch'); "
                            "from management.spi_accept import install_materials, Path; "
                            "install_materials(Path(sys.argv[1]))", str(REPO / "spi-release")], check=True)
            print("Verified private SPI acceptance policy and installed candidate signature")
        return 0
    except (MigrationError, OSError, ValueError, subprocess.SubprocessError, KeyboardInterrupt) as error:
        print(f"Management migration stopped: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
