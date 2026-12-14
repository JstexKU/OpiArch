# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed per-session display changes with a user-systemd rollback timer."""
from contextlib import contextmanager
import fcntl
import json
import math
import os
from pathlib import Path
import tempfile
import uuid

from . import display
from .core import Error, digest, require_token, tool

BUS = "org.gnome.Mutter.DisplayConfig"
PATH = "/org/gnome/Mutter/DisplayConfig"
PREVIEW_SECONDS = 20


def state_rows(state):
    _, monitors, logical, properties = state
    available = {tuple(spec): modes for spec, modes, _ in monitors}
    rows = []
    for x, y, scale, transform, primary, specs, _ in logical:
        monitors = []
        for spec in specs:
            current = [mode[0] for mode in available[tuple(spec)] if mode[-1].get("is-current")]
            if len(current) != 1:
                raise Error("UNSUPPORTED")
            monitors.append([spec[0], current[0]])
        rows.append([x, y, scale, transform, primary, monitors])
    if not rows:
        raise Error("UNSUPPORTED")
    return rows, properties.get("layout-mode")


def compatible_scale(scale, supported):
    if not supported or any(type(value) not in (int, float) or not math.isfinite(value) or value <= 0
                            for value in supported):
        raise Error("UNSUPPORTED")
    return scale if scale in supported else min(supported)


def normalize_current(gio, state):
    current, layout_mode = state_rows(state)
    if len(current) != 1 or len(current[0][-1]) != 1:
        return
    name, mode_id = current[0][-1][0]
    supported = next(mode[5] for spec, modes, _ in state[1] for mode in modes
                     if spec[0] == name and mode[0] == mode_id)
    if current[0][2] not in supported:
        current[0][2] = compatible_scale(current[0][2], supported)
        send(gio, state[0], 0, current, layout_mode)
        send(gio, state[0], 1, current, layout_mode)


def proposed(state, settings):
    current, layout_mode = state_rows(state)
    if not isinstance(settings, dict) or not settings or len(settings) > 16:
        raise Error("INVALID_ARGUMENT")
    modes = {spec[0]: {mode[0]: mode[5] for mode in available} for spec, available, _ in state[1]}
    active = {name for row in current for name, _ in row[-1]}
    if not settings.keys() <= active:
        raise Error("INVALID_ARGUMENT")
    changed = []
    primary = None
    for row in current:
        x, y, scale, rotation, is_primary, outputs = row
        present = [settings[name] for name, _ in outputs if name in settings]
        if len(present) > 1 or present and len(outputs) != 1:
            raise Error("UNSUPPORTED")  # Leave cloned outputs to the desktop's native settings.
        if present:
            params = present[0]
            if not isinstance(params, dict) or params.keys() - {"mode", "x", "y", "scale", "rotation", "primary"}:
                raise Error("INVALID_ARGUMENT")
            name, old_mode = outputs[0]
            mode = params.get("mode", old_mode)
            x, y, scale, rotation = (params.get(k, v) for k, v in zip(
                ("x", "y", "scale", "rotation"), (x, y, scale, rotation)))
            if not isinstance(mode, str) or mode not in modes[name]:
                raise Error("INVALID_ARGUMENT")
            if "scale" not in params:
                scale = compatible_scale(scale, modes[name][mode])
            if (type(scale) not in (int, float)
                    or not math.isfinite(scale) or scale not in modes[name][mode]
                    or any(type(axis) is not int or not -32768 <= axis <= 32768 for axis in (x, y))
                    or type(rotation) is not int or not 0 <= rotation < 8):
                raise Error("INVALID_ARGUMENT")
            if "primary" in params:
                if params["primary"] is not True or primary is not None:
                    raise Error("INVALID_ARGUMENT")
                primary = len(changed)
            outputs = [[name, mode]]
        changed.append([x, y, float(scale), rotation, is_primary, outputs])
    if primary is not None:
        for index, row in enumerate(changed):
            row[4] = index == primary
    return {"current": current, "proposed": changed, "layout_mode": layout_mode, "serial": state[0]}


def send(gio, serial, method, rows, layout_mode):
    from gi.repository import GLib
    properties = {} if layout_mode is None else {"layout-mode": GLib.Variant("u", layout_mode)}
    monitors = [(*row[:5], [(name, mode, {}) for name, mode in row[5]]) for row in rows]
    request = GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})", (serial, method, monitors, properties))
    try:
        bus = gio.bus_get_sync(gio.BusType.SESSION)
        bus.call_sync(BUS, PATH, BUS, "ApplyMonitorsConfig", request, None, gio.DBusCallFlags.NONE, 4000, None)
    except GLib.Error:
        raise Error("OPERATION_FAILED") from None


def plan(settings):
    gio, state = display.display_state()
    review = proposed(state, settings)
    send(gio, state[0], 0, review["proposed"], review["layout_mode"])
    return review | {"plan_token": digest(review)}


@contextmanager
def locked():
    if os.geteuid() == 0:
        raise Error("NOT_AUTHORIZED")
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        raise Error("UNSUPPORTED")
    folder = Path(runtime) / "opiarch"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.geteuid() or folder.stat().st_mode & 0o077:
        raise Error("NOT_AUTHORIZED")
    fd = os.open(folder / "display.lock", os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(fd, "w") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield folder / "display-preview.json"


def record(path, review):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        try:
            json.dump(review, stream)
            stream.flush()
            os.replace(stream.name, path)
        finally:
            Path(stream.name).unlink(missing_ok=True)


def apply(settings, token):
    require_token(token)
    with locked() as pending:
        if pending.exists():
            raise Error("BUSY")
        gio, state = display.display_state()
        review = proposed(state, settings)
        if digest(review) != token:
            raise Error("STALE_PLAN")
        ticket = digest({"plan": token, "nonce": uuid.uuid4().hex})
        record(pending, review | {"ticket": ticket})
        try:
            tool("systemd-run", "--user", "--quiet", "--collect", "--on-active=20s",
                 "--timer-property=AccuracySec=1s", "--unit=opiarch-display-" + ticket[:20], "/usr/bin/opiarchctl",
                 "appearance", "revert-display", "--confirm", ticket)
            send(gio, state[0], 1, review["proposed"], review["layout_mode"])
        except Error:
            # Leave the timer responsible for any change that reached the compositor.
            if not tool("systemctl", "--user", "is-active", "opiarch-display-" + ticket[:20] + ".timer",
                        optional=True):
                pending.unlink(missing_ok=True)
            raise
        return {"preview_token": ticket, "expires_in": PREVIEW_SECONDS}


def finish(token, keep=False):
    require_token(token)
    with locked() as pending:
        if not pending.is_file():
            if keep:
                raise Error("STALE_PLAN")
            return {"reverted": False}
        review = json.loads(pending.read_text())
        if review["ticket"] != token:
            raise Error("STALE_PLAN")
        gio, state = display.display_state()
        current, mode = state_rows(state)
        if current == review["proposed"] and mode == review["layout_mode"]:
            send(gio, state[0], 2 if keep else 1, current if keep else review["current"], mode)
        elif keep:
            raise Error("STALE_PLAN")
        pending.unlink()
        return {"kept": keep, "reverted": not keep and current == review["proposed"]}
