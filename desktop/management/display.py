# SPDX-License-Identifier: GPL-3.0-only
"""Per-user touchscreen output selection using the active Phoc session."""
import os
from pathlib import Path
import re

from .core import Error, digest, require_token, tool, unavailable

SCHEMA = "org.gnome.desktop.peripherals.touchscreen"
DEVICE = re.compile(r"[0-9a-f]{4}:[0-9a-f]{4}")


def properties(node):
    output = tool("udevadm", "info", "--query=property", "--name", node, optional=True)
    return dict(line.split("=", 1) for line in (output or "").splitlines() if "=" in line)


def touchscreens():
    devices = {}
    for path in sorted(Path("/dev/input").glob("event*")):
        data = properties(str(path))
        key = (data.get("ID_VENDOR_ID", "") + ":" + data.get("ID_MODEL_ID", "")).lower()
        if data.get("ID_INPUT_TOUCHSCREEN") == "1" and DEVICE.fullmatch(key):
            row = devices.setdefault(key, {"id": key, "name": data.get("ID_MODEL") or key, "nodes": 0})
            row["nodes"] += 1
    return list(devices.values())


def active_outputs(state):
    _, monitors, logical, _ = state
    active = {tuple(spec) for _, _, _, _, _, specs, _ in logical for spec in specs}
    return [{"connector": connector, "identity": [vendor, product, serial]}
            for spec, _, _ in monitors for connector, vendor, product, serial in [spec]
            if tuple(spec) in active and vendor and product]


def display_state():
    if os.geteuid() == 0:
        raise Error("NOT_AUTHORIZED")
    try:
        from gi.repository import Gio, GLib
    except ImportError:
        raise Error("NOT_INSTALLED") from None
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        state = bus.call_sync("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig",
                              "org.gnome.Mutter.DisplayConfig", "GetCurrentState", None, None,
                              Gio.DBusCallFlags.NONE, 3000, None)
    except GLib.Error:
        raise Error("UNSUPPORTED") from None
    return Gio, state.unpack()



def session(state=None):
    if "phosh" not in os.environ.get("XDG_CURRENT_DESKTOP", "").casefold().split(":"):
        raise Error("UNSUPPORTED")
    gio, current = state if state is not None else display_state()
    schemas = gio.SettingsSchemaSource.get_default()
    schema = schemas.lookup(SCHEMA, True) if schemas else None
    if not schema or not schema.has_key("output"):
        raise Error("NOT_INSTALLED")
    return gio, schema, active_outputs(current)


def monitor_details(state):
    _, monitors, logical, _ = state
    active = {tuple(spec): (scale, transform, primary) for _, _, scale, transform, primary, specs, _ in logical
              for spec in specs}
    rows = []
    for spec, modes, props in monitors:
        scale, transform, primary = active.get(tuple(spec), (None, None, False))
        available = [{"mode_id": mode, "width": width, "height": height, "refresh_hz": refresh,
                      "preferred_scale": preferred, "scales": scales,
                      "current": settings.get("is-current", False)}
                     for mode, width, height, refresh, preferred, scales, settings in modes]
        rows.append({"connector": spec[0], "name": props.get("display-name") or spec[2] or spec[0],
                     "active": tuple(spec) in active, "primary": primary, "scale": scale,
                     "transform": transform, "modes": available})
    return rows


def settings(gio, schema, device):
    if not DEVICE.fullmatch(device):
        raise Error("INVALID_ARGUMENT")
    return gio.Settings.new_full(schema, None, f"/org/gnome/desktop/peripherals/touchscreens/{device}/")


def status():
    devices = touchscreens()
    monitors = []
    try:
        state = display_state()
        monitors = monitor_details(state[1])
        gio, schema, outputs = session(state)
    except Error:
        return {"touchscreens": devices, "outputs": [], "monitors": monitors,
                "capabilities": {"map_touch": unavailable(
                    "Mapping needs a local Phosh session with DisplayConfig.",
                    "Для привязки нужна локальная сессия Phosh с DisplayConfig.")}}
    for device in devices:
        device["current"] = settings(gio, schema, device["id"]).get_strv("output")
    return {"touchscreens": devices, "outputs": outputs, "monitors": monitors,
            "suggestion": {"device": devices[0]["id"], "output": outputs[0]["connector"]}
            if len(devices) == len(outputs) == 1 and devices[0]["nodes"] == 1 and not any(devices[0]["current"]) else None,
            "capabilities": {"map_touch": {"available": bool(devices and outputs)}}}


def proposed(outputs, connector):
    if connector == "automatic":
        return ["", "", ""]
    match = next((row["identity"] for row in outputs if row["connector"] == connector), None)
    if match is None or sum(row["identity"] == match for row in outputs) != 1:
        raise Error("PRECONDITION_FAILED")
    return match


def plan(device, output):
    gio, schema, outputs = session()
    if device not in {row["id"] for row in touchscreens()}:
        raise Error("PRECONDITION_FAILED")
    preference = settings(gio, schema, device)
    current = preference.get_strv("output")
    target = proposed(outputs, output)
    data = {"device": device, "output": output, "current": current, "proposed": target}
    return data | {"plan_token": digest(data), "authorization": "user", "requires_reboot": False}


def apply(device, output, token):
    require_token(token)
    review = plan(device, output)
    if review["plan_token"] != token:
        raise Error("STALE_PLAN")
    gio, schema, outputs = session()
    preference = settings(gio, schema, device)
    if (device not in {row["id"] for row in touchscreens()} or
            preference.get_strv("output") != review["current"] or proposed(outputs, output) != review["proposed"]):
        raise Error("STALE_PLAN")
    if not preference.set_strv("output", review["proposed"]):
        raise Error("NOT_AUTHORIZED")
    gio.Settings.sync()
    if preference.get_strv("output") != review["proposed"]:
        raise Error("OPERATION_FAILED")
    return {"mapping": review["proposed"], "verified": True}
