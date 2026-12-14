#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Exercise real ALPM transactions in disposable roots, with no system hooks."""
import argparse
import hashlib
import io
import json
import os
import re
from pathlib import Path
import runpy
import shutil
import stat
import subprocess
import tarfile
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
MODULE = runpy.run_path(str(REPO / "scripts/migrate-management.py"))
MigrationError = MODULE["MigrationError"]
Pacman = MODULE["Pacman"]
install = MODULE["install"]
restore = MODULE["restore"]
ownership = MODULE["ownership"]
METADATA = json.loads((REPO / "packaging/management-alpha-overlays.json").read_text())
OVERLAY = METADATA["files"]
OPTIONS = None


def command(*args, **kwargs):
    return subprocess.run(list(map(str, args)), check=True, **kwargs)


def package(archive, name, version, directory=None, depends=(), backup=()):
    info = f"pkgname = {name}\npkgbase = {name}\npkgver = {version}\npkgdesc = Migration test package\narch = any\n"
    info += "".join(f"depend = {dependency}\n" for dependency in depends)
    info += "".join(f"backup = {path}\n" for path in backup)
    metadata = info.encode()
    with tarfile.open(archive, "w:gz") as pkg:
        entry = tarfile.TarInfo(".PKGINFO")
        entry.size = len(metadata)
        entry.mode = 0o644
        pkg.addfile(entry, io.BytesIO(metadata))
        if directory:
            for path in sorted(directory.rglob("*")):
                pkg.add(path, arcname=str(path.relative_to(directory)), recursive=False)
    return archive


def recipe_entries(name, variable):
    recipe = REPO / f"packaging/{name}/PKGBUILD"
    result = command("bash", "-c", 'source "$1"; case "$2" in depends) printf "%s\\n" "${depends[@]}";; backup) printf "%s\\n" "${backup[@]}";; version) printf "%s-%s\\n" "$pkgver" "$pkgrel";; esac',
                     "bash", recipe, variable, capture_output=True, text=True)
    return [line for line in result.stdout.splitlines() if line]


class MigrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.geteuid() != 0:
            raise RuntimeError("Run these isolated ALPM tests with sudo or fakeroot")
        cls.workdir = tempfile.TemporaryDirectory(prefix="opiarch-migration-test-")
        cls.addClassCleanup(cls.workdir.cleanup)
        cls.work = Path(cls.workdir.name)
        cls.payload = cls.work / "payload"
        command("bash", REPO / "scripts/package-management.sh", "stage", cls.payload)
        cls.signing = cls.work / "keys" if OPTIONS.sign else None
        if cls.signing:
            cls.signing.mkdir(mode=0o700)
            cls.addClassCleanup(lambda: subprocess.run(
                ["gpgconf", "--homedir", str(cls.signing), "--kill", "all"], check=False))
            command("gpg", "--homedir", cls.signing, "--batch", "--pinentry-mode", "loopback",
                    "--passphrase", "", "--quick-generate-key",
                    "OpiArch disposable migration test <migration@example.invalid>", "ed25519", "sign", "1d",
                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        cls.policy = cls.work / "pacman.conf"
        cls.policy.write_text(MODULE["POLICY"] if cls.signing else """[options]
Architecture = auto
SigLevel = Never
LocalFileSigLevel = Never
""")
        names = sorted(MODULE["REQUIRED"])
        req = {name: recipe_entries(name, "depends") for name in names}
        owned_config = {name: recipe_entries(name, "backup") for name in names}
        # Dependency stubs exercise ALPM resolution. The management packages use
        # the real PKGBUILD payload and dependency metadata.
        deps = {re.split("[<>=]", dep, maxsplit=1)[0] for dep in sum(req.values(), [])}
        cls.deps = [cls.archive(name, "99-1") for name in sorted(deps - MODULE["ALLOWED"])]
        cls.deps += [cls.archive("opiarch-branding", "0.1.0-3")]
        branding_dep = next(dep for dep in req["opiarch-control-center"] if dep.startswith("opiarch-branding>="))
        cls.brand = cls.archive("opiarch-branding", branding_dep.partition(">=")[2])
        cls.versions = {name: recipe_entries(name, "version")[0] for name in names}
        cls.first = [cls.archive(name, cls.versions[name], cls.payload / name, req[name], owned_config[name])
                     for name in names]
        changed = cls.payload / "opiarch-management/usr/share/opiarch/dialogrc"
        changed.write_bytes(changed.read_bytes() + b"# New packaged defaults\n")
        cls.upgrade_versions = {}
        for name, version in cls.versions.items():
            pkgver, _, release = version.rpartition("-")
            cls.upgrade_versions[name] = f"{pkgver}-{int(release) + 1}"
        cls.second = [cls.archive(name, cls.upgrade_versions[name], cls.payload / name, req[name], owned_config[name])
                      for name in names]
        cls.alpha = {}
        for path, info in OVERLAY.items():
            raw = command("git", "-c", f"safe.directory={REPO}", "-C", REPO, "show", f"{OPTIONS.alpha_ref}:{info['source']}",
                          stdout=subprocess.PIPE).stdout
            if hashlib.sha256(raw).hexdigest() != info["sha256"]:
                raise AssertionError(f"Alpha source mismatch: {path}")
            cls.alpha[path] = raw

    @classmethod
    def archive(cls, name, version, directory=None, depends=(), backup=()):
        archive = package(cls.work / f"{name}-{version}-any.pkg.tar.gz", name, version, directory, depends, backup)
        signature = Path(str(archive) + ".sig")
        if cls.signing:
            command("gpg", "--homedir", cls.signing, "--batch", "--yes", "--detach-sign",
                    "--output", signature, archive, stderr=subprocess.PIPE)
        else:
            signature.touch()
        return archive

    def setUp(self):
        self.target = tempfile.TemporaryDirectory(dir=self.work)
        self.addCleanup(self.target.cleanup)
        self.root = Path(self.target.name)
        self.backups = self.root / MODULE["BACKUPS"]
        self.backups.mkdir(parents=True, mode=0o700)
        (self.root / "var/lib/pacman/local").mkdir(parents=True)
        self.pacman = Pacman(self.policy, self.root, self.signing)
        if not self.signing and "FAKEROOTKEY" in os.environ:
            self.pacman.environment.update({k: v for k, v in os.environ.items()
                                            if k.startswith("FAKEROOT") or k in {"LD_PRELOAD", "LD_LIBRARY_PATH"}})
        self.pacman("-U", "--noconfirm", "--", *self.deps)

    def write(self, name, data, mode=0o644):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(mode)
        return path

    def overlay(self):
        for path, data in self.alpha.items():
            self.write(path, data, int(OVERLAY[path]["mode"], 8))

    def apply(self, files=None, modified=(), pacman=None):
        with MODULE["locked"](self.root):
            return install(self.root, pacman or self.pacman, self.backups,
                           files or [*self.first, self.brand], OVERLAY, set(modified))

    def check_packages(self, versions):
        self.assertEqual(dict(line.split() for line in
                             self.pacman("-Q", *sorted(MODULE["REQUIRED"])).splitlines()),
                         versions)
        for path in OVERLAY:
            owners = ownership(self.root, self.pacman, {path})
            self.assertEqual(len(owners[path]), 1)
            self.assertIn(next(iter(owners[path])), MODULE["REQUIRED"])
        for name in sorted(MODULE["REQUIRED"]):
            self.pacman("-Qk", name)

    def test_clean_install_reinstall_upgrade(self):
        self.assertIsNone(self.apply())
        self.check_packages(self.versions)
        self.assertIsNone(self.apply(self.first))
        self.check_packages(self.versions)
        custom = self.root / "usr/share/opiarch/dialogrc"
        custom.write_bytes(custom.read_bytes() + b"# Local theme\n")
        previous = custom.read_bytes()
        self.assertIsNone(self.apply(self.second))
        self.check_packages(self.upgrade_versions)
        self.assertEqual(custom.read_bytes(), previous)
        self.assertEqual(custom.with_suffix(".pacnew").read_bytes(),
                         (self.payload / "opiarch-management/usr/share/opiarch/dialogrc").read_bytes())
        self.assertEqual(list(self.backups.iterdir()), [])

    def test_accepted_alpha_migration_and_reinstall(self):
        self.overlay()
        user = self.write("home/test/.config/opiarch/quiet-login", b"user state")
        self.write("var/lib/opiarch/setup-complete", b"existing setup")
        snapshot = self.apply()
        self.assertTrue((snapshot / "completed").is_file())
        self.assertEqual(set(json.loads((snapshot / "manifest.json").read_text())), set(OVERLAY))
        for path, data in self.alpha.items():
            self.assertEqual((snapshot / path).read_bytes(), data)
        self.assertEqual(user.read_bytes(), b"user state")
        self.assertEqual((self.root / "var/lib/opiarch/setup-complete").read_bytes(), b"existing setup")
        self.check_packages(self.versions)
        self.assertIsNone(self.apply(self.first))
        self.assertIsNone(self.apply(self.second))
        self.check_packages(self.upgrade_versions)

    def test_modified_files_are_left_active_unless_approved_and_preserved_in_backup(self):
        self.overlay()
        relative = "usr/share/opiarch/packages.json"
        custom = self.alpha[relative] + b"\n"
        destination = self.write(relative, custom, 0o640)
        with self.assertRaisesRegex(MigrationError, "Modified overlay files retained"):
            self.apply()
        self.assertEqual(destination.read_bytes(), custom)
        self.assertFalse(list(self.backups.iterdir()))
        snapshot = self.apply(modified=[relative])
        self.assertEqual((snapshot / relative).read_bytes(), custom)
        self.assertEqual(stat.S_IMODE((snapshot / relative).stat().st_mode), 0o640)
        self.check_packages(self.versions)

    def test_failed_real_pacman_transaction_restores_alpha(self):
        self.overlay()
        lock = self.root / "var/lib/pacman/db.lck"

        def fail_commit(*args, **kwargs):
            if args[:2] == ("-U", "--noconfirm"):
                self.assertFalse((self.root / "usr/bin/opiarch-config").exists())
                lock.touch()
                try:
                    return self.pacman(*args, **kwargs)
                finally:
                    lock.unlink()
            return self.pacman(*args, **kwargs)

        with self.assertRaisesRegex(MigrationError, "Overlay restored from"):
            self.apply(pacman=fail_commit)
        snapshot, = self.backups.iterdir()
        self.assertTrue((snapshot / "restored").is_file())
        for path, data in self.alpha.items():
            self.assertEqual((self.root / path).read_bytes(), data)
            self.assertEqual(stat.S_IMODE((self.root / path).stat().st_mode), int(OVERLAY[path]["mode"], 8))
        self.assertFalse(ownership(self.root, self.pacman, OVERLAY))
        self.assertTrue((self.apply() / "completed").is_file())

    def test_symlink_and_unknown_conflict_refused(self):
        self.overlay()
        target = self.write("root/unrelated", b"unrelated")
        path = self.root / "usr/bin/opiarch-config"
        path.unlink()
        path.symlink_to(target)
        with self.assertRaisesRegex(MigrationError, "Unsafe overlay file"):
            self.apply()
        self.assertEqual(target.read_bytes(), b"unrelated")
        path.unlink()
        self.write("usr/bin/opiarch-config", self.alpha["usr/bin/opiarch-config"], 0o755)
        self.write("usr/bin/opiarchctl", b"unrelated command", 0o755)
        with self.assertRaisesRegex(MigrationError, "Unrecognized unowned conflict"):
            self.apply()
        self.assertEqual((self.root / "usr/bin/opiarchctl").read_bytes(), b"unrelated command")

    def test_foreign_pacman_owner_refused(self):
        overlay = tempfile.TemporaryDirectory(dir=self.work)
        self.addCleanup(overlay.cleanup)
        path = Path(overlay.name) / "usr/bin/opiarch-config"
        path.parent.mkdir(parents=True)
        path.write_bytes(self.alpha["usr/bin/opiarch-config"])
        foreign = self.archive("other-config", "1-1", Path(overlay.name))
        self.pacman("-U", "--noconfirm", "--", foreign)
        with self.assertRaisesRegex(MigrationError, "Path owned by another package"):
            self.apply()
        self.assertEqual(ownership(self.root, self.pacman, {"usr/bin/opiarch-config"}),
                         {"usr/bin/opiarch-config": {"other-config"}})

    def test_restore_cannot_replace_installed_package(self):
        self.overlay()
        snapshot = self.apply()
        with self.assertRaisesRegex(MigrationError, "Migration committed"):
            restore(self.root, self.pacman, snapshot, OVERLAY)
        self.check_packages(self.versions)

    def test_resume_requires_recovery_of_interrupted_snapshot(self):
        self.overlay()
        path = "usr/bin/opiarch-config"
        dest = self.root / path
        info = MODULE["file_info"](dest)
        snapshot = MODULE["snapshot_files"](self.root, self.backups, {path: info})
        dest.unlink()
        with self.assertRaisesRegex(MigrationError, "Interrupted migration"):
            self.apply()
        restore(self.root, self.pacman, snapshot, OVERLAY)
        self.assertEqual(dest.read_bytes(), self.alpha[path])
        self.assertTrue((self.apply() / "completed").is_file())

    def test_private_firmware_parks_only_the_exact_bytes(self):
        with tempfile.TemporaryDirectory(dir=self.work) as scratch:
            payload = Path(scratch)
            rel = "usr/lib/firmware/brcm/synthetic.bin"
            file = payload / rel
            file.parent.mkdir(parents=True)
            file.write_bytes(b"synthetic firmware fixture")
            expected = {rel: {"sha256": hashlib.sha256(file.read_bytes()).hexdigest(), "mode": "0644"}}
            local = self.write(rel, file.read_bytes())
            archive = self.archive("opiarch-firmware-ap6256", "0.1-1", payload)
            snapshot = install(self.root, self.pacman, self.backups, [archive], expected, set(), firmware=True)
            self.assertEqual((snapshot / rel).read_bytes(), local.read_bytes())
            self.assertEqual(ownership(self.root, self.pacman, {rel}), {rel: {"opiarch-firmware-ap6256"}})
            file.write_bytes(b"unexpected alternative")
            alternate = self.archive("opiarch-firmware-ap6256", "0.2-1", payload)
            with self.assertRaisesRegex(MigrationError, "hash mismatch"):
                install(self.root, self.pacman, self.backups, [alternate], expected, set(), firmware=True)
            self.assertEqual(local.read_bytes(), b"synthetic firmware fixture")

    def test_opi015_touch_upgrade_and_adopt_four_unowned_firmware_files(self):
        names = {"opiarch-management": "0.1.0-8", "opiarch-control-center": "0.1.0-6"}
        old = []
        for name, version in names.items():
            previous = self.work / ("opi015-" + name)
            executable = "opiarch-config" if name == "opiarch-management" else "opiarch-control-center"
            binary = previous / "usr/bin" / executable
            binary.parent.mkdir(parents=True)
            binary.write_text("# Previous installed package payload\n")
            binary.chmod(0o755)
            old.append(self.archive(name, version, previous))
        branding = self.archive("opiarch-branding", "0.1.0-7")
        self.pacman("-U", "--noconfirm", "--", *old, branding)
        recovery_id = "ad8271390a204e79a7f39e60"
        journal = {"id": recovery_id, "staged": True, "boot_label": "recovery-" + recovery_id,
                   "root_volume": "@opiarch-restore-" + recovery_id}
        pending = self.write(".snapshots/opiarch/pending.json", json.dumps(journal).encode(), 0o600)
        saved_menu = (f"DEFAULT pciefix\nLABEL recovery-{recovery_id}\n"
                      f"  APPEND rootflags=subvol=@opiarch-restore-{recovery_id} rw\n").encode()
        boot = self.write("boot/extlinux/extlinux.conf", saved_menu)
        document = self.write("home/opiarch-test/document.txt", b"test user data")
        local_point = self.write(".snapshots/opiarch/existing-point/root/etc/opiarch-test", b"snapshot evidence")
        original = self.write("etc/opiarch-test", b"original user settings")
        sibling = Path(self.target.name).parent / ("recovered-" + self.root.name)
        sibling.write_bytes(b"recovered root evidence")
        self.addCleanup(sibling.unlink)
        self.pacman("-Rdd", "--noconfirm", "dialog")
        with self.assertRaisesRegex(MigrationError, "Pacman -U failed"):
            self.apply(self.first)
        self.assertEqual(boot.read_bytes(), saved_menu)
        self.assertEqual(self.pacman("-Q", "opiarch-management").strip(), "opiarch-management 0.1.0-8")
        dependency = next(path for path in self.deps if path.name.startswith("dialog-"))
        self.pacman("-U", "--noconfirm", "--", dependency)
        self.assertIsNone(self.apply(self.first))
        self.check_packages(self.versions)
        self.assertEqual(self.pacman("-Q", "opiarch-branding").strip(), "opiarch-branding 0.1.0-7")

        with tempfile.TemporaryDirectory(dir=self.work) as work:
            folder = Path(work)
            expected = {}
            for name in ("brcmfmac43456-sdio.bin", "brcmfmac43456-sdio.clm_blob",
                         "brcmfmac43456-sdio.txt", "BCM4345C5.hcd"):
                path = "usr/lib/firmware/brcm/" + name
                value = ("disposable CI data for " + name).encode()
                self.write(path, value)
                (folder / path).parent.mkdir(parents=True, exist_ok=True)
                (folder / path).write_bytes(value)
                expected[path] = {"sha256": hashlib.sha256(value).hexdigest(), "mode": "0644"}
            archive = self.archive(MODULE["FIRMWARE"], "0.16-1", folder)
            with MODULE["locked"](self.root):
                backup = install(self.root, self.pacman, self.backups, [archive], expected, set(), firmware=True)
            self.assertTrue((backup / "completed").is_file())
            self.assertEqual(ownership(self.root, self.pacman, expected), dict.fromkeys(expected, {MODULE["FIRMWARE"]}))
            for path in expected:
                self.assertEqual((backup / path).read_bytes(), (self.root / path).read_bytes())
        self.assertEqual(json.loads(pending.read_bytes()), journal)
        self.assertEqual(boot.read_bytes(), saved_menu)
        self.assertEqual(document.read_bytes(), b"test user data")
        self.assertEqual(local_point.read_bytes(), b"snapshot evidence")
        self.assertEqual(original.read_bytes(), b"original user settings")
        self.assertEqual(sibling.read_bytes(), b"recovered root evidence")

    def test_invalid_signature_keeps_overlay_present(self):
        if self.signing is None:
            self.skipTest("Signature failure acceptance runs with signed fixtures")
        self.overlay()
        file = Path(self.target.name) / self.first[0].name
        shutil.copyfile(self.first[0], file)
        shutil.copyfile(str(self.first[1]) + ".sig", str(file) + ".sig")
        with self.assertRaisesRegex(MigrationError, "Pacman -U failed"):
            self.apply([file, self.first[1], self.brand])
        self.assertEqual((self.root / "usr/bin/opiarch-config").read_bytes(), self.alpha["usr/bin/opiarch-config"])
        self.assertFalse(list(self.backups.iterdir()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--alpha-ref", default=METADATA["image_commit"])
    parser.add_argument("--sign", action="store_true", help="Require disposable OpenPGP signatures")
    OPTIONS, unittest_args = parser.parse_known_args()
    unittest.main(argv=[__file__, *unittest_args])
