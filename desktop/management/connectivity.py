# SPDX-License-Identifier: GPL-3.0-only
"""NetworkManager session controls. Authorization is enforced by NetworkManager."""
import pwd
import os

from .core import Error

EDITOR = "/usr/bin/nm-connection-editor"


def bindings():
    try:
        import gi
        gi.require_version("NM", "1.0")
        from gi.repository import GLib, NM
    except (ImportError, ValueError):
        raise Error("NOT_INSTALLED") from None
    return NM, GLib


def wifi_devices(client, nm):
    return [dev for dev in client.get_devices() if isinstance(dev, nm.DeviceWifi)
            and dev.get_managed()]


def security(nm, ap):
    flags = ap.get_rsn_flags() | ap.get_wpa_flags()
    types = getattr(nm, "80211ApSecurityFlags")
    if flags & types.KEY_MGMT_PSK:
        return "wpa-psk"
    if flags & types.KEY_MGMT_SAE:
        return "sae"
    if flags or ap.get_flags() & getattr(nm, "80211ApFlags").PRIVACY:
        return "other"
    return "open"


def scan_rows(client, nm):
    rows = []
    for dev in wifi_devices(client, nm):
        for ap in dev.get_access_points():
            value = ap.get_ssid()
            if value is None:
                continue
            raw = bytes(value.get_data())
            name = raw.decode("utf-8", errors="replace")
            if not name or not name.isprintable():
                continue
            frequency = ap.get_frequency()
            band = "2.4 GHz" if 2400 <= frequency < 2500 else "5 GHz" if 4900 <= frequency < 5925 else (
                "6 GHz" if 5925 <= frequency <= 7125 else None)
            rows.append({"interface": dev.get_iface(), "ssid": name, "signal": ap.get_strength(),
                         "frequency_mhz": frequency, "band": band, "security": security(nm, ap),
                         "active": ap == dev.get_active_access_point(), "path": ap.get_path()})
    return sorted(rows, key=lambda row: (-row["signal"], row["ssid"], row["interface"]))


def scan():
    nm, glib = bindings()
    try:
        client = nm.Client.new(None)
    except glib.Error:
        raise Error("OPERATION_FAILED") from None
    if not client.get_nm_running():
        raise Error("PRECONDITION_FAILED")
    return {"wifi": scan_rows(client, nm)}


def build_connection(nm, glib, ssid, mode, password, hidden=False):
    if (not isinstance(ssid, bytes) or not 1 <= len(ssid) <= 32 or b"\0" in ssid or
            mode not in {"open", "wpa-psk", "sae"}):
        raise Error("INVALID_ARGUMENT")
    if mode == "wpa-psk" and not nm.utils_wpa_psk_valid(password):
        raise Error("INVALID_ARGUMENT")
    if mode == "sae" and not 1 <= len(password.encode()) <= 63:
        raise Error("INVALID_ARGUMENT")
    c = nm.SimpleConnection.new()
    conn = nm.SettingConnection.new()
    conn.props.id = ssid.decode("utf-8", errors="replace")
    conn.props.type = "802-11-wireless"
    conn.props.uuid = glib.uuid_string_random()
    conn.props.autoconnect = False
    if not conn.add_permission("user", pwd.getpwuid(os.getuid()).pw_name, None):
        raise Error("NOT_AUTHORIZED")
    c.add_setting(conn)
    wireless = nm.SettingWireless.new()
    wireless.props.ssid = glib.Bytes.new(ssid)
    wireless.props.mode = "infrastructure"
    wireless.props.hidden = hidden
    c.add_setting(wireless)
    if mode != "open":
        secure = nm.SettingWirelessSecurity.new()
        secure.props.key_mgmt = mode
        secure.props.psk_flags = nm.SettingSecretFlags.NOT_SAVED
        secure.props.psk = password
        c.add_setting(secure)
    return c


def completion_error(nm, error):
    if error.matches(nm.ManagerError.quark(), nm.ManagerError.PERMISSIONDENIED):
        return "NetworkManager denied authorization."
    return "NetworkManager could not complete the request."


def connect(client, nm, glib, interface, ssid, mode, password, access_point, done):
    if os.geteuid() == 0:
        raise Error("NOT_AUTHORIZED")
    device = next((dev for dev in wifi_devices(client, nm) if dev.get_iface() == interface), None)
    if device is None:
        raise Error("PRECONDITION_FAILED")
    if access_point:
        ap = next((row for row in device.get_access_points() if row.get_path() == access_point), None)
        if ap is None or ap.get_ssid() is None or security(nm, ap) != mode:
            raise Error("STALE_PLAN")
        ssid = bytes(ap.get_ssid().get_data())
    connection = build_connection(nm, glib, ssid, mode, password, hidden=not access_point)
    def finished(client, result):
        try:
            active, _ = client.add_and_activate_connection2_finish(result)
        except glib.Error as error:
            done(completion_error(nm, error))
            return
        done(None if active else "NetworkManager could not complete the request.")
    client.add_and_activate_connection2(connection, device, access_point,
            glib.Variant("a{sv}", {"persist": glib.Variant("s", "volatile")}),
            None, finished)
