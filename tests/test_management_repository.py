#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
from argparse import Namespace
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "desktop"), str(ROOT / "release")]
from management import packages, repository
from management.core import Error
import generations
from channels import Verifier, gpg, sha, write_json

SIGNED = "--sign" in sys.argv
if SIGNED:
    sys.argv.remove("--sign")


class Plans(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.config = self.root / "pacman.conf"
        self.original = "[options]\n[core]\nInclude = /etc/pacman.d/mirrorlist\n"
        self.config.write_text(self.original)
        for obj, attr, value in ((repository, "CONFIG", self.config),
                                 (repository, "trusted", Path.lstat),
                                 (repository.os, "geteuid", lambda: 0)):
            p = patch.object(obj, attr, value)
            p.start()
            self.addCleanup(p.stop)

    def test_signed_review_is_required_again_and_high_water_survives_disable(self):
        def target(channel, generation=None, **options):
            return {"channel": channel, "generation": generation or 6,
                    "snapshot_sha256": str(generation or 6)}
        with patch.object(repository, "inspect", side_effect=target), \
                patch.object(packages, "db_path", return_value=self.root), \
                patch.object(packages, "policy"), \
                patch.object(packages, "capture", side_effect=lambda *a: (
                    "core opiarch" if "[opiarch]" in self.config.read_text() else "core")), \
                patch.object(repository.snapshots, "lock", return_value=__import__("contextlib").nullcontext()):
            reviewed = repository.plan("testing")
            self.config.write_text("# local edit\n" + self.original)
            with self.assertRaisesRegex(Error, "STALE_PLAN"):
                repository.apply("testing", reviewed["plan_token"])
            plan = repository.plan("testing")
            result = repository.apply("testing", plan["plan_token"])
            self.assertEqual(Path(result["backup"]).read_text(), "# local edit\n" + self.original)
            self.assertTrue(self.config.read_text().startswith("# local edit\n" + self.original))
            self.assertIn("PackageRequired DatabaseRequired TrustedOnly", self.config.read_text())
            disable = repository.plan("disabled")
            repository.apply("disabled", disable["plan_token"])
            self.assertNotIn("[opiarch]", self.config.read_text())
            self.assertEqual(repository.status()["high_water"]["testing"]["generation"], 6)
            with self.assertRaises(Error) as error:
                repository.plan("testing", 5)
            self.assertEqual(error.exception.reason, "REPOSITORY_DOWNGRADE")
            self.assertTrue(repository.plan("testing", 5, True)["downgrade_allowed"])
            stable = repository.plan("stable", 2)
            repository.apply("stable", stable["plan_token"], 2)
            self.assertEqual(repository.status()["active"]["channel"], "stable")

    def test_bad_endpoint_and_redirect(self):
        for channel, generation in (("../stable", 1), ("stable", -1), ("testing", True)):
            with self.assertRaises(Error):
                repository.endpoint(channel, generation)
        handler = repository.HTTPSRedirects()
        with self.assertRaises(Error):
            handler.redirect_request(None, None, 302, "", {}, "https://127.0.0.1/repo")

    def test_unavailable_generation_cannot_change_configuration(self):
        with patch.object(repository, "inspect", side_effect=repository.failure("REPOSITORY_UNAVAILABLE")):
            with self.assertRaises(Error):
                repository.plan("stable")
        self.assertEqual(self.config.read_text(), self.original)

    def test_private_package_is_never_public(self):
        with self.assertRaisesRegex(ValueError, "Distribution mismatch"):
            generations.verify_package(generations.PRIVATE, {}, self.root / "firmware", "testing")


@unittest.skipUnless(SIGNED, "requires a disposable signing key and isolated Pacman root")
class SignedGeneration(unittest.TestCase):
    def fixture(self, target, name, version, depends):
        identity = {"version": version, "arch": "any", "source_commit": "a" * 40,
                    "ci_run_id": "1", "artifact_id": "2", "artifact_sha256": "b" * 64, "depends": depends,
                    "type": generations.TYPES[name], "private": False, "reboot": False,
                    "technical_acceptance": "ci", "physical_acceptance": "pending", "changelog": ""}
        filename = generations.package_filename(name, identity)
        archive = target / filename
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            lines = [f"pkgname = {name}", f"pkgver = {version}", "pkgdesc = isolated repository fixture",
                     "arch = any", "size = 1", "builddate = 1", "packager = CI Fixture",
                     *(f"depend = {item}" for item in depends)]
            (folder / ".PKGINFO").write_text("\n".join(lines) + "\n")
            (folder / name).write_text(version)
            subprocess.run(["bsdtar", "-caf", str(archive), ".PKGINFO", name], cwd=work, check=True)
        return identity | {"sha256": sha(archive)}

    def test_upgrade_promotion_and_tampering(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            home = path / "owner"
            home.mkdir(mode=0o700)
            gpg(home, "--pinentry-mode", "loopback", "--passphrase", "",
                "--quick-generate-key", "OpiArch CI fixture", "ed25519", "sign", "0")
            fp = next(row.split(":")[9] for row in gpg(home, "--with-colons", "--list-keys").splitlines()
                      if row.startswith("fpr:"))
            key = path / "key.asc"
            key.write_text(gpg(home, "--armor", "--export", fp))
            verifier = Verifier(path / "verify", key, fp)
            management = "opiarch-management"
            center = "opiarch-control-center"
            branding = "opiarch-branding"
            inputs = path / "inputs"
            inputs.mkdir()
            rows = {management: self.fixture(inputs, management, "1-1", []),
                    center: self.fixture(inputs, center, "1-1", [f"{management}>=1-1"]),
                    branding: self.fixture(inputs, branding, "1-1", [])}
            write_json(path / "catalog", {"schema": 1, "packages": rows})

            def stage(channel, generation, previous=None, approval=None):
                out = path / f"{channel}-{generation}"
                with patch.dict(os.environ, {"GNUPGHOME": str(home)}):
                    generations.stage(Namespace(channel=channel, generation=generation, previous=previous,
                                                 catalog=path / "catalog" if channel != "stable" else None,
                                                 inputs=inputs, approval=approval, output=out), verifier)
                return out

            first = stage("testing", 1)
            fp_file = path / "fingerprint"
            fp_file.write_text(fp + "\n")

            def fetch_fixture(url, limit):
                if url.startswith(repository.RELEASE_API):
                    if "/tags/" in url:
                        return b'{"immutable":true}'
                    return b'[{"tag_name":"opiarch-testing-000000001"}]'
                return (first / url.rsplit("/", 1)[1]).read_bytes()

            with patch.object(repository, "KEY", key), patch.object(repository, "FINGERPRINT", fp_file), \
                    patch.object(repository, "fetch", side_effect=fetch_fixture):
                review = repository.inspect("testing")
                self.assertEqual(review["generation"], 1)
                self.assertEqual(review["fingerprint"], fp)
                self.assertEqual(review["database_sha256"], sha(first / "opiarch.db"))

            root = path / "client"
            for directory in ("var/lib/pacman/local", "var/cache/pacman/pkg", "var/log"):
                (root / directory).mkdir(parents=True)
            cfg = path / "pacman.conf"

            def pacman(repo, *args):
                cfg.write_text(f"[options]\nArchitecture = auto\nSigLevel = Required TrustedOnly\n"
                               f"[opiarch]\nServer = file://{repo}\n")
                return subprocess.check_output(["pacman", "--config", str(cfg), "--root", str(root),
                                                "--gpgdir", str(home), "--noconfirm", *args], text=True)

            pacman(first, "-Syyu", management, center, branding)
            rows = {management: self.fixture(inputs, management, "2-1", []),
                    center: self.fixture(inputs, center, "2-1", [f"{management}>=2-1"])}
            write_json(path / "catalog", {"schema": 1, "packages": rows})
            second = stage("testing", 2, first)
            self.assertEqual(sha(first / generations.package_filename(branding, {"arch": "any", "version": "1-1"})),
                             sha(second / generations.package_filename(branding, {"arch": "any", "version": "1-1"})))
            pacman(second, "-Syyu")
            self.assertIn(f"{center} 2-1", pacman(second, "-Q"))
            with self.assertRaises(ValueError):
                stage("stable", 1, second)
            approval = path / "approval"
            allowed = generations.approval_template(second, 1)
            allowed["gates"] = dict.fromkeys(generations.GATES, True)
            write_json(approval, allowed)
            generations.sign(home, fp, approval)
            stable = stage("stable", 1, second, approval)
            expected = generations.verify(stable, verifier)
            for name in (management, center):
                filename = generations.package_filename(name, rows[name])
                self.assertEqual(expected["files"][filename], generations.verify(second, verifier)["files"][filename])
            with self.assertRaises(ValueError):
                Verifier(path / "wrong-key", key, "0" * 40)
            for name in ("snapshot.json", "opiarch.db.tar.gz", "opiarch.files.sig",
                         generations.package_filename(center, rows[center])):
                original = (stable / name).read_bytes()
                (stable / name).write_bytes(b"corrupt")
                with self.assertRaises((ValueError, subprocess.SubprocessError)):
                    generations.verify(stable, verifier)
                (stable / name).write_bytes(original)
            (stable / "snapshot.json.sig").unlink()
            with self.assertRaises(ValueError):
                generations.verify(stable, verifier)


if __name__ == "__main__":
    unittest.main()
