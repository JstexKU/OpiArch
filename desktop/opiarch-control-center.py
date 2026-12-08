#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Unprivileged adaptive GTK4/Libadwaita profile front end."""
import json
import os
import subprocess
from pathlib import Path
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Gio, GLib

PROFILES = ["cli", "phosh", "plasma", "gnome", "xfce"]


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id="org.opiarch.ControlCenter")
        self.connect("activate", self.activate_window)

    def activate_window(self, app):
        if self.get_active_window():
            self.get_active_window().present()
            return
        window = Adw.ApplicationWindow(application=self, title="OpiArch Control Center")
        window.set_default_size(420, 650)
        layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        layout.append(Adw.HeaderBar())
        scroll = Gtk.ScrolledWindow(vexpand=True)
        layout.append(scroll)
        page = Adw.Clamp(maximum_size=640)
        scroll.set_child(page)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18,
                       margin_top=16, margin_bottom=16, margin_start=12, margin_end=12)
        page.set_child(body)
        status = Adw.PreferencesGroup(title="System")
        body.append(status)
        p = subprocess.run(["/usr/bin/opiarch-desktop", "status"], capture_output=True, text=True)
        data = json.loads(p.stdout) if p.returncode == 0 else {}
        status.add(Adw.ActionRow(title="Desktop profile", subtitle=data.get("profile", "unknown")))
        status.add(Adw.ActionRow(title="Kernel", subtitle=os.uname().release))
        status.add(Adw.ActionRow(title="Architecture", subtitle=os.uname().machine))
        status.add(Adw.ActionRow(title="Hostname", subtitle=os.uname().nodename))
        mem = Path("/proc/meminfo").read_text().splitlines()[0].split()[1]
        status.add(Adw.ActionRow(title="RAM", subtitle=f"{int(mem) / 1024**2:.2f} GiB"))
        inv = subprocess.run(["/usr/bin/opiarch-desktop", "inventory"], capture_output=True, text=True)
        if inv.returncode == 0:
            hardware = json.loads(inv.stdout)
            def value(v):
                return str(v) if v is not None else "Unknown"
            status.add(Adw.ActionRow(title="Board", subtitle=value(hardware["board"])))
            storage = Adw.PreferencesGroup(title="Storage and performance")
            body.append(storage)
            disk = hardware["root"]
            storage.add(Adw.ActionRow(title="Root filesystem", subtitle=value(disk["filesystem"])))
            storage.add(Adw.ActionRow(title="Free storage", subtitle=f'{disk["free_bytes"] / 1024**3:.2f} GiB'))
            storage.add(Adw.ActionRow(title="ZRAM", subtitle=", ".join(
                f'{z["device"]}: {z["bytes"] / 1024**2:.0f} MiB' for z in hardware["zram"]
                if z["bytes"] is not None) or "Not detected"))
            storage.add(Adw.ActionRow(title="CPU governor", subtitle=", ".join(
                sorted({g["current"] for g in hardware["governors"] if g["current"]})) or "Unknown"))
            for zone in hardware["thermal"]:
                storage.add(Adw.ActionRow(title=zone["zone"], subtitle=f'{zone["celsius"]:.1f} °C'))
            network = Adw.PreferencesGroup(title="Network and services")
            body.append(network)
            for interface in hardware["network"]:
                network.add(Adw.ActionRow(title=interface["interface"], subtitle=value(interface["state"])))
            for service, enabled in hardware["services_enabled"].items():
                network.add(Adw.ActionRow(title=service, subtitle=f'{value(enabled)} / {value(hardware["services_active"][service])}'))
        group = Adw.PreferencesGroup(title="Environment")
        body.append(group)
        self.choice = Adw.ComboRow(title="Choose desktop",
                                   model=Gtk.StringList.new(["CLI", "Phosh (experimental)", "Plasma (optional, experimental)",
                                                            "GNOME (optional, experimental)", "Xfce (recommended desktop, experimental)"]))
        self.choice.set_selected(PROFILES.index(data.get("profile", "cli")) if data.get("profile") in PROFILES else 0)
        group.add(self.choice)
        optional = Adw.PreferencesGroup(title="Optional packages")
        body.append(optional)
        manifest = json.loads(Path("/usr/share/opiarch/packages.json").read_text())
        self.groups = {}
        for name in manifest["groups"]:
            row = Adw.SwitchRow(title=name)
            row.set_active(name in data.get("groups", []))
            optional.add(row)
            self.groups[name] = row
        presets = subprocess.run(["/usr/bin/opiarch-desktop", "presets"], capture_output=True, text=True)
        self.presets = json.loads(presets.stdout) if presets.returncode == 0 else {}
        preset_group = Adw.PreferencesGroup(title="Quick presets (editable)")
        body.append(preset_group)
        for name, preset in self.presets.items():
            button = Gtk.Button(label=name.capitalize())
            button.connect("clicked", self.select_preset, preset)
            preset_group.add(button)
        self.summary = Gtk.Label(wrap=True, xalign=0, selectable=True)
        body.append(self.summary)
        preview = Gtk.Button(label="Preview plan")
        preview.connect("clicked", self.preview)
        body.append(preview)
        self.apply_button = Gtk.Button(label="Apply installed profile (next reboot)")
        self.apply_button.connect("clicked", self.apply_profile)
        body.append(self.apply_button)
        body.append(Gtk.Label(label="Network package installation: use sudo opiarch-desktop apply --install in a terminal. No packages are removed.", wrap=True, xalign=0))
        self.window = window
        window.set_content(layout)
        window.present()

    def select_preset(self, button, preset):
        self.choice.set_selected(PROFILES.index(preset["profile"]))
        for name, row in self.groups.items():
            row.set_active(name in preset["groups"])

    def selection(self):
        profile = PROFILES[self.choice.get_selected()]
        groups = [name for name, row in self.groups.items() if row.get_active()]
        return ["--profile", profile, *[v for group in groups for v in ("--group", group)]]

    def preview(self, button):
        result = subprocess.run(["/usr/bin/opiarch-desktop", "plan", *self.selection()],
                                capture_output=True, text=True)
        if result.returncode:
            self.summary.set_text(result.stderr)
            return
        plan = json.loads(result.stdout)
        missing = plan.get("missing_packages", [])
        self.summary.set_text("Profile: " + plan["profile"] + "\nPackages: " + ", ".join(plan["packages"]) +
                              "\nMissing: " + (", ".join(missing) or "none") +
                              "\nChanges apply on next reboot. Existing packages stay installed.")

    def apply_profile(self, button):
        selection = self.selection()
        dialog = Adw.MessageDialog(transient_for=self.window, heading="Apply desktop profile?",
                                   body="Authorization required. Only installed packages will be used. The current session and SSH will not be stopped.")
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("apply", "Apply")
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def response(d, result):
            if result != "apply":
                return
            self.apply_button.set_sensitive(False)
            try:
                # A fixed executable and validated profile/group identifiers only.
                process = Gio.Subprocess.new(["/usr/bin/pkexec", "/usr/lib/opiarch/apply-desktop", *selection],
                                             Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE)
                def finished(proc, res):
                    try:
                        _, stdout, stderr = proc.communicate_utf8_finish(res)
                        self.summary.set_text(stdout if proc.get_successful() else stderr)
                    except GLib.Error as exc:
                        self.summary.set_text(str(exc))
                    finally:
                        self.apply_button.set_sensitive(True)
                process.communicate_utf8_async(None, None, finished)
            except GLib.Error as exc:
                self.summary.set_text(str(exc))
                self.apply_button.set_sensitive(True)
        dialog.connect("response", response)
        dialog.present()


if __name__ == "__main__":
    if os.geteuid() == 0:
        raise SystemExit("Run Control Center as a normal user.")
    App().run()
