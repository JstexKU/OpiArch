#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Acquire exact-version Arch source candidates for still-unindexed source groups."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid

SPEC = importlib.util.spec_from_file_location("acquire", Path(__file__).with_name("acquire-sourceballs.py"))
acquire = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(acquire)
MAX_SHARD = 3584 * 1024**2
MAX_SOURCE = 1792 * 1024**2
ARM_COMMIT = 'ee2be08f90d9796e4df99b4adae6fb5047dd1d94'
ARM_BASES = {'archlinuxarm-keyring', 'pacman-mirrorlist'}
MAX_RECIPE = 32 * 1024**2
IMAGE = "opiarch-source-acquire:ci"

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")

def run(args, log, timeout, **kwargs):
    try:
        with log.open("ab") as f:
            result = subprocess.run(args, stdout=f, stderr=subprocess.STDOUT,
                                    timeout=timeout, **kwargs)
        return result.returncode
    except subprocess.TimeoutExpired:
        return 124

def recipe_hash(path):
    with tarfile.open(path, "r:gz") as tf:
        members = [m for m in tf if m.isfile() and PurePosixPath(m.name).name == "PKGBUILD"
                   and len(PurePosixPath(m.name).parts) <= 2]
        if len(members) != 1 or members[0].size > 1048576:
            raise ValueError("ambiguous source recipe")
        return hashlib.sha256(tf.extractfile(members[0]).read()).hexdigest()

def regular(path):
    return stat.S_ISREG(path.lstat().st_mode)

def collect(row, dest, worker, budget, deadline):
    base, version = row["base"], row["version"]
    assert acquire.SAFE.fullmatch(base) and acquire.SAFE.fullmatch(version)
    assert all(acquire.SAFE.fullmatch(p) for p in row["packages"])
    result = {**row, "status": "RECIPE_TAG_UNAVAILABLE",
              "corresponding_arm_source_proven": False}
    dest.mkdir()
    log = dest / "acquisition.log"
    if budget <= 0 or time.monotonic() >= deadline:
        result["status"] = "SHARD_LIMIT"
        return result
    is_arm = base in ARM_BASES
    origin = "https://github.com/archlinuxarm/PKGBUILDs.git" if is_arm else f"https://gitlab.archlinux.org/archlinux/packaging/packages/{base}.git"
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": "/dev/null"}
    with tempfile.TemporaryDirectory(prefix="opiarch-source-") as temp:
        tmp = Path(temp)
        tree = tmp / "tree"
        archive = dest / "recipe.tar.gz"
        tag = None
        if is_arm:
            assert row["prior_status"] == "RECIPE_TAG_UNAVAILABLE"
            rc = run(["git", "init", "--quiet", str(tree)], log, 15, env=env)
            if rc == 0:
                rc = run(["git", "-C", str(tree), "-c", "protocol.file.allow=never", "fetch",
                          "--depth=1", origin, ARM_COMMIT], log, 120, env=env)
            if rc:
                result["status"] = "ARM_RECIPE_FETCH_FAILED"
                return result
            commit = subprocess.check_output(["git", "-C", str(tree), "rev-parse", "FETCH_HEAD"], text=True).strip()
            assert commit == ARM_COMMIT
            tag = "pinned-arm-tree"
            rc = run(["git", "-C", str(tree), "archive", "--format=tar.gz", "-o", str(archive),
                      f"{commit}:core/{base}"], log, 30, env=env)
        else:
            commit = row["prior_recipe_commit"]
            assert re.fullmatch(r"[0-9a-f]{40}", commit)
            tag = row["prior_recipe_tag"]
            rc = run(["git", "init", "--quiet", str(tree)], log, 15, env=env)
            if rc == 0:
                rc = run(["git", "-C", str(tree), "-c", "protocol.file.allow=never", "fetch",
                          "--depth=1", origin, commit], log, 90, env=env)
            if rc:
                result["status"] = "PINNED_RECIPE_FETCH_FAILED"
                return result
            assert subprocess.check_output(["git", "-C", str(tree), "rev-parse", "FETCH_HEAD"], text=True).strip() == commit
            rc = run(["git", "-C", str(tree), "archive", "--format=tar.gz", "-o", str(archive), commit],
                     log, 30, env=env)
        if rc or not archive.is_file() or archive.stat().st_size > MAX_RECIPE:
            archive.unlink(missing_ok=True)
            result["status"] = "RECIPE_ARCHIVE_ERROR"
            return result
        try:
            digest = recipe_hash(archive)
        except (ValueError, tarfile.TarError, OSError) as exc:
            result.update(status="RECIPE_ARCHIVE_ERROR", error=str(exc))
            return result
        if not is_arm and digest != row["prior_recipe_sha256"]:
            result["status"] = "PINNED_RECIPE_HASH_MISMATCH"
            return result
        result.update(recipe_url=origin, recipe_tag=tag, recipe_commit=commit,
                      recipe_sha256=digest, recipe_archive_sha256=sha(archive))
        # The container sees a single read-only recipe and disposable output only.
        # No token, checkout, Docker socket, host devices, or accepted source kit.
        payload = tmp / "output"
        payload.mkdir(mode=0o777)
        payload.chmod(0o777)
        scratch = tmp / "scratch"
        scratch.mkdir(mode=0o777)
        scratch.chmod(0o777)
        container = "opiarch-src-" + uuid.uuid4().hex
        timeout = min(1500, max(1, int(deadline - time.monotonic())))
        try:
            rc = run(["docker", "run", "--rm", "--name", container, "--platform", "linux/arm64",
                      "--user", "1000:1000", "--cap-drop", "ALL",
                      "--security-opt", "no-new-privileges", "--read-only",
                      "--memory", "8g", "--cpus", "2", "--pids-limit", "192",
                      "--mount", f"type=bind,source={scratch},target=/tmp",
                      "--mount", f"type=bind,source={archive.resolve()},target=/input/recipe.tar.gz,readonly",
                      "--mount", f"type=bind,source={worker},target=/worker.sh,readonly",
                      "--mount", f"type=bind,source={payload},target=/output",
                      IMAGE, "/usr/bin/bash", "/worker.sh", base, version, ",".join(row["packages"])],
                     log, timeout)
        finally:
            subprocess.run(["docker", "rm", "-f", container],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=15)
            # The container UID differs from the hosted runner. Remove only this private
            # temporary directory, without following symlinks or changing other paths.
            subprocess.run(["sudo", "rm", "-rf", "--", str(scratch)], check=True, timeout=120)
        result["source_command_exit"] = rc
        entries = list(payload.iterdir())
        if any(not regular(p) for p in entries):
            result["status"] = "UNEXPECTED_OUTPUT"
            return result
        info = payload / "SRCINFO"
        if info.exists() and info.stat().st_size <= 1048576:
            shutil.copyfile(info, dest / "SRCINFO")
        if rc:
            # Preserve the alternate upstream release archive and its provenance
            # only as evidence when the historical recipe checksum is unresolved.
            if base == "libnewt":
                alternate = payload / "alternate-upstream.tar.gz"
                report = payload / "alternate-source.json"
                if alternate.is_file() and report.is_file() and alternate.stat().st_size <= 16 * 1024**2 and report.stat().st_size <= 32768:
                    shutil.copyfile(alternate, dest / alternate.name)
                    shutil.copyfile(report, dest / report.name)
                    result["alternate_upstream_candidate_sha256"] = sha(dest / alternate.name)
                    result["alternate_upstream_candidate_only"] = True
            with log.open("rb") as f:
                f.seek(max(0, log.stat().st_size - 8192))
                result["diagnostic_tail"] = f.read().decode(errors="replace")[-4000:]
            result["status"] = {41: "RECIPE_IDENTITY_MISMATCH", 124: "SOURCE_TIMEOUT"}.get(rc, "SOURCE_ACQUISITION_FAILED")
            return result
        sources = [p for p in entries if p.name.endswith(".src.tar.gz")]
        expected_count = 4 if base == "libgcrypt" else 2
        if len(sources) != 1 or len(entries) != expected_count or not info.is_file():
            result["status"] = "UNEXPECTED_SOURCE_ARCHIVE"
            return result
        source, = sources
        size = source.stat().st_size
        if not 0 < size <= min(MAX_SOURCE, budget):
            result["status"] = "SOURCE_SIZE_LIMIT"
            return result
        try:
            detail = acquire.inspect(source, base, version)
            if detail["recipe_sha256"] != digest or detail["metadata"] != "SRCINFO_MATCH":
                raise ValueError("source archive recipe or version differs")
            if base == "libgcrypt":
                proof = payload / "upstream-verification.json"
                keyfile = payload / "upstream-signing-key.asc"
                assert proof.is_file() and keyfile.is_file()
                evidence = json.loads(proof.read_text())
                assert evidence["sha256"] == "d77f68f48879510e79a2f65977ccc68981781ea0923e5bdffac2a193ea3d660e"
                assert evidence["signer"] == "AC8E115BF73E2D8D47FA9908E98E9B2D19C6C8BD"
                assert evidence["original_recipe_key_allowlist_passed"] is False
                shutil.copyfile(proof, dest / proof.name)
                shutil.copyfile(keyfile, dest / keyfile.name)
                result.update(upstream_verification=evidence, verification_mode="INDEPENDENT_OFFICIAL_UPSTREAM_SIGNATURE_AND_ORIGINAL_SHA256")
            name = f"{base}-{version.replace(':', '_epoch_')}.src.tar.gz"
            shutil.copyfile(source, dest / name)
            result.update(detail, status="VERSIONED_SOURCE_ARCHIVE_OBTAINED_REVIEW_REQUIRED",
                          filename=name, original_filename=source.name, bytes=size,
                          sha256=sha(dest / name))
        except (ValueError, OSError, tarfile.TarError, UnicodeError) as exc:
            result.update(status="SOURCE_ARCHIVE_REVIEW_ERROR", error=str(exc))
        return result

def main():
    plan, out, worker = map(Path, sys.argv[1:4])
    shard, count = map(int, sys.argv[4:])
    assert count == 2 and 0 <= shard < count
    rows = json.loads(plan.read_text())[shard::count]
    out = out.resolve()
    out.mkdir()
    worker = worker.resolve()
    used, results = 0, []
    deadline = time.monotonic() + 65 * 60
    for i, row in enumerate(rows):
        dest = out / f"{i:03d}-{row['base']}"
        result = collect(row, dest, worker, MAX_SHARD - used, deadline)
        used += result.get("bytes", 0)
        write(dest / "result.json", result)
        results.append(result)
        print(json.dumps(result, sort_keys=True), flush=True)
        write(out / "RESULTS.json", {"shard": shard, "shards": count, "groups": len(rows),
              "processed": len(results), "downloaded_bytes": used, "results": results,
              "source_review_complete": False, "release_approved": False})
    assert len(results) == len(rows)

if __name__ == "__main__":
    main()
