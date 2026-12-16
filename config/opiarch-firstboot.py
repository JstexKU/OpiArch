#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Restricted first-boot account creation and administrator configuration."""
import argparse
import contextlib
import fcntl
import getpass
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import subprocess
import sys
import tempfile

STATE = Path("/var/lib/opiarch")
ADMIN = STATE / "admin-ready"
PENDING = STATE / "pending-admin"
ARMED = STATE / "bootstrap-attempted"
COMPLETE = STATE / "setup-complete"
BOOT = Path("/boot")
SSH_CONFIG = Path("/etc/ssh/sshd_config")
SUDOERS = Path("/etc/sudoers.d/90-opiarch-admin")
MANIFEST = Path("/usr/share/opiarch/packages.json")
PACMAN_KEYRING = Path("/etc/pacman.d/gnupg")
VCONSOLE = Path("/etc/vconsole.conf")
CONSOLE_FONTS_DIR = Path("/usr/share/kbd/consolefonts")
CONSOLE_FONTS = (("latarcyrheb-sun32", "32 px"), ("ter-v32n", "32 px"),
                 ("ter-v28n", "28 px"), ("ter-v24n", "24 px"),
                 ("latarcyrheb-sun16", "16 px"), ("UniCyr_8x16", "16 px"),
                 ("LatArCyrHeb-16", "16 px"), ("cyr-sun16", "16 px"))


def run(*args, input=None, check=True):
    program, *arguments = args
    if not Path(program).is_absolute():
        program = "/usr/bin/" + program
    output = globals().get("_COMMAND_STDOUT")
    return subprocess.run([program, *arguments], input=input, text=True, check=check, stdout=output)


def atomic(path, content, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".opiarch-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            os.fchmod(f.fileno(), mode)
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
        dfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextlib.contextmanager
def locked():
    STATE.mkdir(mode=0o700, exist_ok=True)
    os.chmod(STATE, 0o700)
    with (STATE / "lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def username(value):
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,30}", value) or value in {"root", "alarm", "nobody"}:
        raise ValueError("invalid or reserved username")
    return value


def hostname(value):
    if not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", value):
        raise ValueError("invalid hostname")
    return value.lower()


def bootstrap_key(line):
    fields = line.strip().split(maxsplit=2)
    if len(fields) < 2 or fields[0] != "ssh-ed25519" or not re.fullmatch(r"[A-Za-z0-9+/]{68}", fields[1]):
        raise ValueError("use a single OpenSSH Ed25519 public key")
    import base64
    decoded = base64.b64decode(fields[1], validate=True)
    if not decoded.startswith(b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20") or len(decoded) != 51:
        raise ValueError("invalid Ed25519 public key")
    return " ".join(fields[:2]) + "\n"


def ssh_config(bootstrap, key_only=False):
    common = """Port 22
UsePAM yes
PasswordAuthentication yes
KbdInteractiveAuthentication no
PermitEmptyPasswords no
PermitUserEnvironment no
LoginGraceTime 30
MaxAuthTries 3
MaxStartups 3:50:6
X11Forwarding no
"""
    if bootstrap:
        policy = "prohibit-password" if key_only else "yes"
        return common + f"""PermitRootLogin {policy}
DisableForwarding yes
PermitTunnel no
AllowAgentForwarding no
Match User root
    ForceCommand /usr/bin/opiarch-firstboot ssh
    PermitTTY yes
""" + (f"    AuthorizedKeysFile {STATE / 'bootstrap-authorized-key'}\n" if key_only else "")
    return common + """PermitRootLogin no
Subsystem sftp internal-sftp
"""


def configure_ssh(bootstrap, key_only=False):
    # No Include or accepted client env in the bootstrap configuration.
    # Validate the candidate before replacing the active configuration.
    path = SSH_CONFIG.with_name(".opiarch-sshd-config")
    atomic(path, ssh_config(bootstrap, key_only), 0o600)
    try:
        run("/usr/bin/sshd", "-t", "-f", str(path))
        os.replace(path, SSH_CONFIG)
    finally:
        path.unlink(missing_ok=True)


def reload_ssh():
    if run("systemctl", "is-active", "--quiet", "sshd.service", check=False).returncode == 0:
        run("systemctl", "reload", "sshd.service")


def prepare():
    # systemd runs this before sshd; never regenerate existing host keys.
    run("systemd-machine-id-setup")
    run("ssh-keygen", "-A")
    with locked():
        if ADMIN.exists():
            if not COMPLETE.exists():
                run("usermod", "-p", "!", "root")
            # Do not overwrite administrator-customized SSH config after setup.
            if not COMPLETE.exists():
                configure_ssh(False)
            (STATE / "bootstrap-authorized-key").unlink(missing_ok=True)
            return
        shared = BOOT / "opiarch-bootstrap.allow-shared"
        hashed = BOOT / "opiarch-bootstrap.hash"
        key = BOOT / "opiarch-bootstrap.pub"
        if not ARMED.exists():
            if sum(path.exists() for path in (shared, hashed, key)) > 1:
                raise ValueError("choose only one bootstrap provisioning mode")
            if key.exists():
                if key.is_symlink() or not key.is_file() or key.stat().st_size > 1024:
                    raise ValueError("invalid bootstrap public key file")
                atomic(STATE / "bootstrap-authorized-key", bootstrap_key(key.read_text()))
                atomic(ARMED, "key\n")
                key.unlink()
            elif hashed.exists():
                value = hashed.read_text().strip()
                # Only precomputed SHA512-crypt or yescrypt hashes; no plaintext.
                if not re.fullmatch(r"\$(?:6|y)\$[./A-Za-z0-9$=,]{20,250}", value):
                    raise ValueError("invalid provisioned password hash")
                atomic(ARMED, "unique\n")
                hashed.unlink()
                run("chpasswd", "-e", input=f"root:{value}\n")
            elif shared.exists():
                if shared.read_text().strip() != "I ACCEPT TRUSTED LAN ONLY":
                    raise ValueError("shared bootstrap requires explicit trusted-LAN opt-in")
                atomic(ARMED, "shared\n")
                shared.unlink()
                run("chpasswd", input="root:opiarch\n")
        # A crash after ARMED but before chpasswd fails closed; console resumes.
        # Do not recreate or reset a bootstrap password on a later boot.
        if ARMED.exists() and ARMED.read_text().strip() == "key":
            configure_ssh(True, key_only=True)
        else:
            configure_ssh(ARMED.exists())


def validate_password(secret):
    if len(secret) < 4 or any(c in secret for c in ":\n\r\x00") or secret == "opiarch":
        raise ValueError("password rejected (minimum 4 characters)")
    if len(secret) < 12:
        print("Warning: use a longer unique password on untrusted networks.")


def normalize_timezone(value):
    match = re.fullmatch(r"UTC([+-])(\d{1,2})", value, re.IGNORECASE)
    if match:
        sign, digits = match.groups()
        hours = int(digits)
        if hours == 0:
            return "UTC"
        if hours > (14 if sign == "+" else 12):
            raise ValueError("UTC offset out of range; use an IANA timezone")
        return f"Etc/GMT{'-' if sign == '+' else '+'}{hours}"
    return value


def create_admin(*, continue_local=False, ask_name=None, ask_password=None):
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError("interactive terminal required")
    with locked():
        if ADMIN.exists():
            print("Administrator already created. Log in using the new account.")
            return
        print("OpiArch first boot — create your administrator.")
        print("Temporary root access is limited to this wizard. Use a trusted LAN.")
        if PENDING.exists():
            name = username(PENDING.read_text().strip())
            print(f"Resuming account setup for {name}.")
        else:
            name = username((ask_name() if ask_name else input("Administrator username: ")).strip())
            try:
                pwd.getpwnam(name)
            except KeyError:
                pass
            else:
                raise ValueError("account already exists")
            atomic(PENDING, name + "\n")
        secret = ask_password(False) if ask_password else getpass.getpass("New administrator password (minimum 4 characters; 12+ recommended): ")
        validate_password(secret)
        if secret != (ask_password(True) if ask_password else getpass.getpass("Confirm password: ")):
            raise ValueError("passwords do not match")
        try:
            account = pwd.getpwnam(name)
        except KeyError:
            run("useradd", "-m", "-G", "wheel", "-s", "/bin/bash", name)
            account = pwd.getpwnam(name)
        if account.pw_uid < 1000 or account.pw_dir != "/home/" + name or account.pw_shell != "/bin/bash":
            raise ValueError("pending account identity mismatch")
        # Fixed, validated rule; no NOPASSWD or arbitrary sudoers content.
        atomic(SUDOERS, f"{name} ALL=(ALL:ALL) ALL\n", 0o440)
        run("visudo", "-cf", str(SUDOERS))
        run("visudo", "-c")
        run("chpasswd", input=f"{name}:{secret}\n")
        del secret
        # The durable marker precedes locking root. Even after an interruption
        # the forced command cannot create another admin once this exists.
        atomic(ADMIN, name + "\n")
        run("usermod", "-p", "!", "root")
        configure_ssh(False)
        (STATE / "bootstrap-authorized-key").unlink(missing_ok=True)
        PENDING.unlink(missing_ok=True)
        reload_ssh()
        if continue_local:
            print(f"Administrator {name} created. Continuing local setup.")
        else:
            print(f"Administrator {name} created. Reconnect as {name}; run sudo opiarch-firstboot configure.")
        return name


def admin_identity():
    if not ADMIN.exists():
        raise ValueError("create administrator first")
    name = username(ADMIN.read_text().strip())
    if os.environ.get("SUDO_USER") != name:
        raise ValueError("run via sudo from the configured administrator")
    return name


def ensure_pacman_keyring():
    # Build-time private keys are removed from images. Initialize even for
    # offline setup without optional packages; do not mark a failed import.
    ready = STATE / "pacman-keyring-ready"
    if ready.is_file() and all((PACMAN_KEYRING / name).is_file()
                               for name in ("pubring.gpg", "trustdb.gpg")):
        return
    run("pacman-key", "--init")
    run("pacman-key", "--populate", "archlinuxarm")
    key = Path("/etc/opiarch/repository-owner.asc")
    if key.exists():
        import hashlib
        if hashlib.sha256(key.read_bytes()).hexdigest() != "4789d8fb8ca1c60fee8e7ff0537b5d3f2877d4eeca3980f0650c6991f9aca845":
            raise RuntimeError("Unexpected OpiArch release key")
        run("pacman-key", "--add", str(key))
        run("pacman-key", "--lsign-key", "A30BF37012B0B7661B338760BE1435946A58BC9B")
    atomic(ready, "1\n")


def console_font_choices():
    return [(name, size + " - " + name) for name, size in CONSOLE_FONTS
            if any(path.is_file() for path in CONSOLE_FONTS_DIR.glob(name + ".psf*"))]


def vconsole_value(key):
    try:
        for line in VCONSOLE.read_text().splitlines():
            if line.partition("=")[0].strip() == key:
                return line.partition("=")[2].strip().strip('"').strip("'")
    except FileNotFoundError:
        pass
    return None


def update_vconsole(values):
    try:
        lines = VCONSOLE.read_text().splitlines()
    except FileNotFoundError:
        lines = []
    lines = [line for line in lines if line.partition("=")[0].strip() not in values]
    lines.extend(f"{key}={value}" for key, value in values.items())
    atomic(VCONSOLE, "\n".join(lines) + "\n", 0o644)


def set_console_font(font):
    if font not in dict(console_font_choices()):
        raise ValueError("console font not installed or unsupported")
    update_vconsole({"FONT": font})


def validate_settings(host, locale, zone, keymap):
    host = hostname(host)
    zone = normalize_timezone(zone)
    if not re.fullmatch(r"[a-z]{2,3}_[A-Z]{2}\.UTF-8", locale):
        raise ValueError("locale must be a supported UTF-8 locale")
    locale_gen = Path("/etc/locale.gen")
    lines = locale_gen.read_text().splitlines()
    wanted = locale + " UTF-8"
    matches = [i for i, line in enumerate(lines) if line.lstrip("# ").strip() == wanted]
    if not matches:
        raise ValueError("locale not available")
    if not re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*", zone):
        raise ValueError("invalid timezone")
    zone_root = Path("/usr/share/zoneinfo")
    tz = zone_root / zone
    if not tz.is_file() or not tz.resolve().is_relative_to(zone_root):
        raise ValueError("unknown timezone")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", keymap):
        raise ValueError("invalid keymap")
    # Ensure it is a real installed keymap, not an arbitrary pathname.
    if not any(p.name in (keymap + ".map", keymap + ".map.gz", keymap + ".map.zst")
               for p in Path("/usr/share/kbd/keymaps").rglob("*")):
        raise ValueError("keymap not installed")
    return host, locale, zone, keymap, lines, matches[0]


def settings(host, locale, zone, keymap):
    host, locale, zone, keymap, lines, index = validate_settings(host, locale, zone, keymap)
    ensure_pacman_keyring()
    locale_gen = Path("/etc/locale.gen")
    lines[index] = locale + " UTF-8"
    atomic(locale_gen, "\n".join(lines) + "\n", 0o644)
    run("locale-gen")
    atomic(Path("/etc/locale.conf"), f"LANG={locale}\n", 0o644)
    atomic(Path("/etc/hostname"), host + "\n", 0o644)
    run("hostnamectl", "set-hostname", host)
    run("timedatectl", "set-timezone", zone)
    values = {"KEYMAP": keymap}
    fonts = console_font_choices()
    if not vconsole_value("FONT") and fonts:
        values["FONT"] = fonts[0][0]
    update_vconsole(values)


def install_groups(groups):
    data = json.loads(MANIFEST.read_text())
    if not set(groups) <= data["groups"].keys():
        raise ValueError("unknown package group")
    requested = list(dict.fromkeys(p for g in groups for p in data["groups"][g]))
    if not requested:
        return
    if any(not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9+_.-]*", p) for p in requested):
        raise ValueError("invalid package name in installed manifest")
    if shutil.disk_usage("/").free < 1024 ** 3:
        raise ValueError("less than 1 GiB free; defer packages")
    # Refuse updates when an expected separate boot volume is not mounted.
    if run("findmnt", "--fstab", "--mountpoint", "/boot", check=False).returncode == 0:
        run("mountpoint", "-q", "/boot")
    ensure_pacman_keyring()
    print("Selected optional packages: " + ", ".join(requested))
    # Coherent upgrade; Pacman performs dependency, signature and disk checks.
    # No custom config, no signature bypass, no arbitrary command arguments.
    run("pacman", "-Syu", "--needed", *requested)
    run("pacman", "-Q", *requested, *data["local"])


def configure():
    name = admin_identity()
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError("interactive terminal required")
    with locked():
        if COMPLETE.exists():
            print("First boot completed. Use opiarch-config for package plans.")
            return
        host = input("Hostname [opiarch]: ").strip() or "opiarch"
        locale = input("Locale [en_US.UTF-8]: ").strip() or "en_US.UTF-8"
        zone = normalize_timezone(input("Timezone (IANA or UTC+3) [UTC]: ").strip() or "UTC")
        keymap = input("Console keymap [us]: ").strip() or "us"
        data = json.loads(MANIFEST.read_text())
        print("CLI is available now; desktop activation follows OPI-006.")
        print("Optional groups: " + ", ".join(data["groups"]))
        groups = list(dict.fromkeys(input("Groups (space-separated, empty for offline CLI): ").split()))
        if not set(groups) <= data["groups"].keys():
            raise ValueError("unknown group")
        print(f"Apply {host}, {locale}, {zone}, {keymap}, groups={groups}?")
        if input("Type APPLY to continue: ").strip() != "APPLY":
            return
        settings(host, locale, zone, keymap)
        install_groups(groups)
        atomic(COMPLETE, json.dumps({"administrator": name, "profile": "cli",
                                    "groups": groups, "hostname": host, "locale": locale,
                                    "timezone": zone, "keymap": keymap}) + "\n")
        print("First boot complete. Root SSH is disabled.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "ssh", "console", "configure"])
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.exit(1, "Root privileges required.\n")
    # Do not accept client-supplied environment or commands for root SSH.
    try:
        if args.command == "prepare":
            prepare()
        elif args.command == "ssh":
            if os.environ.get("SSH_ORIGINAL_COMMAND") or not os.environ.get("SSH_TTY"):
                raise ValueError("only interactive first-boot setup is allowed")
            create_admin()
        elif args.command == "console":
            create_admin()
        else:
            configure()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError, EOFError, KeyboardInterrupt) as exc:
        # Never log password input or subprocess input.
        print(f"Setup stopped: {exc}. Resume from console or the administrator account.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
