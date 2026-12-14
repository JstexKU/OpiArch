#!/usr/bin/python -I
# SPDX-License-Identifier: GPL-3.0-only
"""Hand off a fresh password-authenticated GDM login to the Phosh shell once."""
import os
from pathlib import Path
import re
import subprocess
import sys
import time

SHELL = "/usr/lib/phosh/phosh"


def authenticated(session, uid, now_us):
    try:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", session):
            return False
        output = subprocess.check_output(
            ["/usr/bin/loginctl", "show-session", session, "--no-pager",
             "-p", "Service", "-p", "User", "-p", "Seat", "-p", "Class",
             "-p", "Type", "-p", "Active", "-p", "Remote", "-p", "LockedHint",
             "-p", "IdleHint", "-p", "TimestampMonotonic"], text=True, timeout=3,
            stderr=subprocess.DEVNULL)
        values = dict(line.split("=", 1) for line in output.splitlines())
        age = now_us - int(values.pop("TimestampMonotonic"))
        required = {"Service": "gdm-password", "User": str(uid), "Class": "user",
                    "Type": "wayland", "Active": "yes", "Remote": "no",
                    "LockedHint": "no", "IdleHint": "no"}
        return bool(values.get("Seat")) and 0 <= age < 90_000_000 and all(
            values.get(key) == value for key, value in required.items())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return False


def session_valid(session):
    return authenticated(session, os.getuid(), time.monotonic_ns() // 1000)


def handoff(action):
    uid = os.getuid()
    runtime = Path("/run/user") / str(uid)
    pending = runtime / "opiarch-phosh-login"
    if uid == 0:
        return False
    if action == "record":
        session = os.environ.get("XDG_SESSION_ID", "")
        if os.environ.get("GDMSESSION") != "opiarch-phosh" or not session_valid(session):
            return False
        try:
            fd = os.open(pending, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w") as stream:
                stream.write(session)
        except OSError:
            return False
        return True
    consumed = runtime / f".opiarch-phosh-login-{os.getpid()}"
    try:
        # Atomic consumption. A restarted shell never reuses a previous login.
        pending.rename(consumed)
        fd = os.open(consumed, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd) as stream:
            return session_valid(stream.read(49))
    except OSError:
        return False
    finally:
        consumed.unlink(missing_ok=True)


def normalize_display():
    # Phosh registers DisplayConfig after its shell starts. Repair a stale
    # scale in this session only, leaving the user's saved configuration intact.
    sys.path.insert(0, "/usr/lib/opiarch")
    from management import display, monitor_config
    from management.core import Error

    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        try:
            gio, state = display.display_state()
        except Error:
            time.sleep(0.25)
            continue
        try:
            monitor_config.normalize_current(gio, state)
        except (Error, StopIteration, KeyError, ValueError):
            pass
        return


if __name__ == "__main__":
    if sys.argv[1:] == ["record"]:
        handoff("record")
    elif sys.argv[1:] == ["normalize-display"] and os.getuid() != 0:
        normalize_display()
    elif sys.argv[1:] == ["shell"]:
        if os.getuid() != 0:
            try:
                subprocess.Popen([sys.executable, "-I", __file__, "normalize-display"],
                                 stdin=subprocess.DEVNULL)
            except OSError:
                pass
        os.execv(SHELL, [SHELL, *(["--unlocked"] if handoff("shell") else [])])
    else:
        sys.exit(2)
