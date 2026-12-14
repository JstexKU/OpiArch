# SPDX-License-Identifier: GPL-3.0-only
"""Review and activate a signed OpiArch repository without refreshing Pacman."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, build_opener

from . import packages, snapshots
from .core import Error, digest, localized, require_token

BASE = "https://github.com/JstexKU/OpiArch/releases/download"
CONFIG = Path("/etc/pacman.conf")
KEY = Path("/etc/opiarch/repository-owner.asc")
FINGERPRINT = Path("/etc/opiarch/repository-owner.fingerprint")
MARK = "# OPIARCH MANAGED REPOSITORY "
END = "# END OPIARCH MANAGED REPOSITORY\n"
CHANNELS = {"testing", "stable"}
RELEASE_API = "https://api.github.com/repos/JstexKU/OpiArch/releases"
DATABASES = ("opiarch.db", "opiarch.files")
MAX_METADATA = 128 * 1024
MAX_DATABASE = 16 * 1024 * 1024
REASONS = {
    "REPOSITORY_CONFIG": ("Review the managed section and the Pacman configuration backup.",
                          "Проверьте управляемый раздел и резервную копию конфигурации Pacman."),
    "REPOSITORY_KEY": ("Install the verified owner public key and fingerprint, and explicitly trust that key in Pacman.",
                       "Установите проверенные публичный ключ владельца и отпечаток и явно доверьте ключу в Pacman."),
    "REPOSITORY_UNAVAILABLE": ("The signed HTTPS generation is unavailable. Check the network and publication status.",
                               "Подписанное поколение HTTPS недоступно. Проверьте сеть и состояние публикации."),
    "REPOSITORY_SIGNATURE": ("The generation, database or signature failed verification.",
                             "Проверка поколения, базы или подписи не пройдена."),
    "REPOSITORY_DOWNGRADE": ("The generation is older than the last accepted generation. Review Recovery before confirming it explicitly.",
                             "Поколение старше последнего принятого. Проверьте восстановление перед явным подтверждением."),
}


def failure(reason):
    return Error("PRECONDITION_FAILED", reason, localized(*REASONS[reason]))


def trusted(path):
    identity = path.lstat()
    if not stat.S_ISREG(identity.st_mode) or identity.st_uid != 0 or identity.st_mode & 0o022:
        raise failure("REPOSITORY_CONFIG")
    return identity


def config():
    trusted(CONFIG)
    raw = CONFIG.read_text()
    default = {"active": None, "high_water": {}}
    if MARK not in raw:
        return raw, raw, default
    base, _, suffix = raw.partition(MARK)
    line, _, block = suffix.partition("\n")
    try:
        state = json.loads(line)
        if set(state) != set(default) or not isinstance(state["high_water"], dict):
            raise ValueError()
        if block != stanza(state):
            raise ValueError()
    except (KeyError, TypeError, ValueError) as exc:
        raise failure("REPOSITORY_CONFIG") from exc
    return raw, base, state


def stanza(state):
    active = state["active"]
    if active is None:
        return END
    return ("[opiarch]\nSigLevel = PackageRequired DatabaseRequired TrustedOnly\n"
            f"Server = {endpoint(active['channel'], active['generation'])}\n{END}")


def endpoint(channel, generation):
    if channel not in CHANNELS or type(generation) is not int or not 1 <= generation <= 999999999:
        raise Error("INVALID_ARGUMENT")
    return f"{BASE}/opiarch-{channel}-{generation:09d}"


class HTTPSRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlparse(newurl)
        if (url.scheme != "https" or url.hostname not in
                {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
                or url.port not in (None, 443) or url.username or url.password):
            raise failure("REPOSITORY_UNAVAILABLE")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit):
    try:
        with build_opener(HTTPSRedirects()).open(url, timeout=15) as response:
            data = response.read(limit + 1)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise failure("REPOSITORY_UNAVAILABLE") from exc
    if not data or len(data) > limit:
        raise failure("REPOSITORY_SIGNATURE")
    return data


def run_gpg(home, *args):
    return subprocess.check_output(["/usr/bin/gpg", "--no-options", "--homedir", str(home),
                                    "--batch", "--no-auto-key-retrieve", *args],
                                   stderr=subprocess.DEVNULL, text=True, timeout=20)


def verify(home, fp, path, *, trusted_key=False):
    output = run_gpg(home, "--status-fd", "1", "--verify", str(path) + ".sig", str(path))
    valid = [row.split() for row in output.splitlines() if row.startswith("[GNUPG:] VALIDSIG ")]
    if (len(valid) != 1 or fp not in (valid[0][2], valid[0][-1])
            or re.search(r"^\[GNUPG:\] (?:EXPKEYSIG|REVKEYSIG|EXPSIG) ", output, re.M)
            or trusted_key and not re.search(r"^\[GNUPG:\] TRUST_(?:FULLY|ULTIMATE)\b", output, re.M)):
        raise failure("REPOSITORY_SIGNATURE")


def owner_key(home):
    try:
        trusted(KEY)
        trusted(FINGERPRINT)
        fp = FINGERPRINT.read_text().strip()
        if not re.fullmatch(r"[A-F0-9]{40}", fp):
            raise ValueError()
        rows = run_gpg(home, "--with-colons", "--show-keys", str(KEY)).splitlines()
        primaries = [line for line in rows if line.startswith("pub:")]
        fprs = [line.split(":")[9] for line in rows if line.startswith("fpr:")]
        if len(primaries) != 1 or not fprs or fprs[0] != fp:
            raise ValueError()
        run_gpg(home, "--import", str(KEY))
        return fp
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise failure("REPOSITORY_KEY") from exc


def inspect(channel, generation=None, *, verify_pacman=False):
    if channel not in CHANNELS:
        raise Error("INVALID_ARGUMENT")
    with tempfile.TemporaryDirectory(prefix="opiarch-repository-") as directory:
        folder = Path(directory)
        home = folder / "gpg"
        home.mkdir(mode=0o700)
        fp = owner_key(home)
        try:
            def download(source, name, limit):
                path = folder / name
                path.write_bytes(fetch(f"{source}/{name}", limit))
                (folder / (name + ".sig")).write_bytes(fetch(f"{source}/{name}.sig", 8192))
                verify(home, fp, path)
                return path

            if generation is None:
                rows = json.loads(fetch(RELEASE_API + "?per_page=50", 1024 * 1024))
                pattern = re.compile(rf"opiarch-{channel}-([0-9]{{9}})")
                candidates = [int(match[1]) for row in rows
                              if (match := pattern.fullmatch(row.get("tag_name", "")))]
                if not candidates:
                    raise failure("REPOSITORY_UNAVAILABLE")
                generation = max(candidates)
            source = endpoint(channel, generation)
            release = json.loads(fetch(f"{RELEASE_API}/tags/{source.rsplit('/', 1)[1]}", 256 * 1024))
            if release.get("immutable") is not True:
                raise failure("REPOSITORY_UNAVAILABLE")
            advertised = json.loads(download(source, "channel.json", MAX_METADATA).read_bytes())
            if (advertised["schema"], advertised["channel"], advertised["generation"],
                    advertised["fingerprint"]) != (1, channel, generation, fp):
                raise failure("REPOSITORY_SIGNATURE")
            manifest = download(source, "snapshot.json", MAX_METADATA)
            manifest_hash = hashlib.sha256(manifest.read_bytes()).hexdigest()
            data = json.loads(manifest.read_bytes())
            if ((data["schema"], data["channel"], data["generation"], data["fingerprint"]) !=
                    (2, channel, generation, fp)
                    or advertised["snapshot_sha256"] != manifest_hash
                    or not data["packages"] or "opiarch-firmware-ap6256" in data["packages"]):
                raise failure("REPOSITORY_SIGNATURE")
            for name in DATABASES:
                path = download(source, name, MAX_DATABASE)
                for asset in (path, folder / (name + ".sig")):
                    payload = asset.read_bytes()
                    if data["files"][asset.name] != {"sha256": hashlib.sha256(payload).hexdigest(),
                                                     "bytes": len(payload)}:
                        raise failure("REPOSITORY_SIGNATURE")
                if verify_pacman:
                    keyring = Path(packages.capture(packages.CONF, "GPGDir").strip())
                    verify(keyring, fp, path, trusted_key=True)
            releases = {name: {"version": row["version"], "reboot": row["reboot"],
                               "changelog": row["changelog"][:2048]}
                        for name, row in data["packages"].items()}
            return {"packages": releases, "channel": channel, "generation": generation, "fingerprint": fp,
                    "snapshot_sha256": manifest_hash, "database_sha256": data["files"]["opiarch.db"]["sha256"]}
        except (KeyError, TypeError, ValueError, subprocess.SubprocessError) as exc:
            raise failure("REPOSITORY_SIGNATURE") from exc


def sha256_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def status():
    _, _, state = config()
    return state | {"configured": state["active"] is not None,
                    "owner_key_present": KEY.is_file() and FINGERPRINT.is_file()}


def plan(channel, generation=None, allow_older=False, *, verify_pacman=False):
    raw, _, state = config()
    if channel == "disabled":
        if generation is not None or allow_older:
            raise Error("INVALID_ARGUMENT")
        target = None
    else:
        target = inspect(channel, generation, verify_pacman=verify_pacman)
        recorded = state["high_water"].get(channel, {})
        if target["generation"] == recorded.get("generation") and target["snapshot_sha256"] != recorded["snapshot_sha256"]:
            raise failure("REPOSITORY_SIGNATURE")
        if target["generation"] < recorded.get("generation", 0) and not allow_older:
            raise failure("REPOSITORY_DOWNGRADE")
    result = {"current": state["active"], "target": target,
              "downgrade_allowed": allow_older, "config_sha256": digest(raw)}
    return result | {"plan_token": digest(result)}


def apply(channel, token, generation=None, allow_older=False, polkit=False):
    require_token(token)
    if channel != "disabled":
        endpoint(channel, generation if generation is not None else 1)
    if polkit:
        return packages.authorize(["/usr/bin/pkexec", "/usr/lib/opiarch/apply-repository", channel,
                                   str(generation) if generation is not None else "-",
                                   "allow-older" if allow_older else "-", token])
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    with snapshots.lock():
        if (packages.db_path() / "db.lck").exists():
            raise Error("BUSY")
        packages.policy()
        reviewed = plan(channel, generation, allow_older, verify_pacman=True)
        if token != reviewed["plan_token"]:
            raise Error("STALE_PLAN")
        raw, base, state = config()
        if digest(raw) != reviewed["config_sha256"]:
            raise Error("STALE_PLAN")
        repos = packages.capture(packages.CONF, "--repo-list").split()
        if (repos.count("opiarch") != int(state["active"] is not None)
                or {"opiarch-testing", "opiarch-stable"}.intersection(repos)):
            raise failure("REPOSITORY_CONFIG")
        state["active"] = target = reviewed["target"]
        if target:
            watermark = state["high_water"].get(channel, {}).get("generation", 0)
            if target["generation"] > watermark:
                state["high_water"][channel] = target
        if not base.endswith("\n"):
            base += "\n"
        candidate = base + MARK + json.dumps(state, sort_keys=True) + "\n" + stanza(state)
        if candidate == raw:
            return status()
        mode = stat.S_IMODE(trusted(CONFIG).st_mode)
        backup = CONFIG.with_name(f"{CONFIG.name}.opiarch-{digest(raw)[:16]}.bak")
        if backup.exists() or backup.is_symlink():
            trusted(backup)
            if backup.read_text() != raw:
                raise failure("REPOSITORY_CONFIG")
        else:
            snapshots.atomic(backup, raw, 0o600)
        snapshots.atomic(CONFIG, candidate, mode)
        return status() | {"backup": str(backup)}
