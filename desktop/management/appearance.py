# SPDX-License-Identifier: GPL-3.0-only
"""User-session appearance settings. No privileged operations."""
import fcntl
import json
import os
from pathlib import Path

from . import violet
from .core import Error, digest, localized, require_token, text, tool, unavailable

ASSETS = Path("/usr/share/backgrounds/opiarch")
WALLPAPERS = ("desktop-dark", "desktop-light", "touch-portrait", "touch-landscape")
SCHEMA = "org.gnome.desktop.background"
KEYS = ("picture-uri", "picture-uri-dark")


def config():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "opiarch"


def supported_session():
    sessions = os.environ.get("XDG_CURRENT_DESKTOP", "").casefold().split(":")
    if os.geteuid() == 0 or not set(sessions) & {"gnome", "phosh"}:
        return False
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return False
    schemas = tool("gsettings", "list-schemas", optional=True)
    return bool(schemas and SCHEMA in schemas.splitlines())


def current_wallpaper():
    return {key: tool("gsettings", "get", SCHEMA, key) for key in KEYS}


def greeting_supported():
    profile = text("/etc/profile.d/opiarch-branding.sh") or ""
    fish = text("/usr/share/fish/vendor_conf.d/opiarch-branding.fish") or ""
    return "quiet-login" in profile and "quiet-login" in fish


def motd():
    try:
        import branding_motd
    except ImportError:
        raise Error("NOT_INSTALLED") from None
    return branding_motd


def greeting_plan(setting, value):
    api = motd()
    system = setting == "greeting-system"
    if value not in (api.MODES if system else ("inherit", *api.MODES)):
        raise Error("INVALID_ARGUMENT")
    record = {"setting": setting, "current": api.settings()["system" if system else "user"],
              "proposed": value}
    return record | {"plan_token": digest(record), "authorization": "admin" if system else "user",
                     "requires_reboot": False, "affected": [setting]}


def greeting_system(value, token):
    from . import snapshots
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    with snapshots.lock():
        if greeting_plan("greeting-system", value)["plan_token"] != token:
            raise Error("STALE_PLAN")
        setting = motd().SYSTEM
        setting.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        snapshots.trusted(setting.parent, directory=True)
        snapshots.atomic(setting, value + "\n", 0o644)
    return {"setting": "greeting-system", "verified": True, "requires_reboot": False}


def status():
    graphic = supported_session()
    try:
        greeting = motd().settings()
    except Error:
        greeting = None
    ui_theme = tool("gsettings", "get", "org.gnome.desktop.interface", "color-scheme",
                    optional=True) if graphic else None
    return {
        "session": os.environ.get("XDG_CURRENT_DESKTOP"), "wallpaper": current_wallpaper() if graphic else None,
        "wallpapers": {name: str(ASSETS / (name + ".svg")) for name in WALLPAPERS
                       if (ASSETS / (name + ".svg")).is_file()},
        "theme_preference": ui_theme,
        "text_scale": tool("gsettings", "get", "org.gnome.desktop.interface", "text-scaling-factor",
                           optional=True) if graphic else None,
        "cursor_size": tool("gsettings", "get", "org.gnome.desktop.interface", "cursor-size",
                            optional=True) if graphic else None, "fastfetch_installed": Path("/usr/bin/fastfetch").is_file(),
        "violet_components": {name: (config() / ("violet-" + name + ".json")).is_file()
                              for name in violet.COMPONENTS} if os.geteuid() != 0 and violet.ASSETS.is_dir() else {},
        "greeting_modes": greeting,
        "local_greeting_enabled": not (config() / "quiet-login").exists() if os.geteuid() != 0 else None,
        "console_current": [line for line in (text("/etc/vconsole.conf") or "").splitlines()
                            if line.startswith("FONT=")],
        "console_fonts": [p.name.removesuffix(".gz").removesuffix(".psfu").removesuffix(".psf")
                          for p in sorted(Path("/usr/share/kbd/consolefonts").glob("*.psf*"))],
        "capabilities": {
            "wallpaper": {"available": True} if graphic else unavailable(
                "Select a wallpaper through your desktop settings in this session.",
                "В этой сессии выберите обои в настройках рабочего окружения."),
            "greeting": {"available": True} if os.geteuid() != 0 and greeting_supported() else unavailable(
                "The local greeting setting requires branding 0.1.0-4 and a user session.",
                "Для настройки приветствия нужны оформление 0.1.0-4 и пользовательская сессия."),
            "console_font": unavailable("The existing console setting is available from a Linux VT.",
                                        "Настройка доступна в opiarch-config из Linux VT."),
        },
    }


def plan(setting, value):
    if setting in {"greeting-system", "greeting-user"}:
        return greeting_plan(setting, value)
    if os.geteuid() == 0:
        raise Error("NOT_AUTHORIZED")
    if setting == "greeting":
        if not greeting_supported():
            raise Error("NOT_INSTALLED")
        if value not in ("on", "off"):
            raise Error("INVALID_ARGUMENT")
        current = "off" if (config() / "quiet-login").exists() else "on"
    elif setting == "violet":
        _path, _journal, saved, proposed = violet.state(config(), value)
        current, value = violet.checksum(saved), violet.checksum(proposed)
    elif setting == "wallpaper":
        if not supported_session():
            raise Error("UNSUPPORTED")
        file = Path(value) if value not in WALLPAPERS else ASSETS / (value + ".svg")
        try:
            if not file.is_absolute() or not file.is_file():
                raise Error("INVALID_ARGUMENT")
            value = file.resolve(strict=True).as_uri()
        except OSError:
            raise Error("INVALID_ARGUMENT") from None
        current = current_wallpaper()
    else:
        raise Error("INVALID_ARGUMENT")
    record = {"setting": setting, "current": current, "proposed": value}
    return record | {"plan_token": digest(record), "authorization": "user", "requires_reboot": False,
                     "rollback": {"available": False}, "affected": [setting], "warnings": (
                         [localized("The change applies to new login sessions.", "Изменение применяется при новом входе.")]
                         if setting == "greeting" else [])}


def apply(setting, value, token, polkit=False):
    require_token(token)
    if setting == "greeting-system":
        if polkit:
            from .packages import authorize
            return authorize(["/usr/bin/pkexec", "/usr/lib/opiarch/manage-greeting", value, token])
        return greeting_system(value, token)
    if polkit:
        raise Error("INVALID_ARGUMENT")

    if os.geteuid() == 0:
        raise Error("NOT_AUTHORIZED")
    folder = config()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(folder / "management.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Error("BUSY") from None
        planned = plan(setting, value)
        if planned["plan_token"] != token:
            raise Error("STALE_PLAN")
        if setting == "greeting-user":
            from . import violet
            violet.atomic(folder / "greeting", (value + "\n").encode())
            (folder / "quiet-login").unlink(missing_ok=True)
            verified = motd().settings()["user"] == value
        elif setting == "greeting":
            flag = folder / "quiet-login"
            if value == "off":
                fd = os.open(flag, os.O_CREAT | os.O_NOFOLLOW | os.O_WRONLY, 0o600)
                os.close(fd)
            else:
                flag.unlink(missing_ok=True)
            verified = flag.exists() == (value == "off")
        elif setting == "violet":
            violet.apply(folder, value)
            verified = True
        else:
            uri = json.dumps(planned["proposed"])
            # GSettings prints quoted strings in GVariant notation.
            changed = []
            try:
                for key in KEYS:
                    tool("gsettings", "set", SCHEMA, key, uri)
                    changed.append(key)
                verified = all(value.strip("'\"") == planned["proposed"] for value in current_wallpaper().values())
                if not verified:
                    raise Error("OPERATION_FAILED")
            except Error:
                for key in reversed(changed):
                    tool("gsettings", "set", SCHEMA, key, planned["current"][key], optional=True)
                raise
        if not verified:
            raise Error("OPERATION_FAILED")
    return {"setting": setting, "verified": True, "requires_reboot": False}
