# SPDX-License-Identifier: GPL-3.0-only
"""Exercise Recovery button wiring with GTK and an inert backend."""
import importlib.util
from pathlib import Path
import unittest

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ui", root / "desktop/opiarch-control-center.py")
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)

IDENT = "a" * 24
TOKEN = "b" * 64


class View:
    busy = False
    snapshot_selection = None
    tr = staticmethod(lambda key: key)
    local_time = staticmethod(lambda value: value)
    bytes_label = staticmethod(str)
    format_data = staticmethod(str)

    def __init__(self):
        self.buttons = {}
        self.calls = []
        self.confirm = None
        self.notices = []
        self.refreshed = []
        self.error = None

    def label(self, value):
        return ui.Gtk.Label(label=value)

    def row(self, *args):
        pass

    def module_button(self, page, title, callback):
        button = ui.Gtk.Button(label=title)
        button.connect("clicked", lambda _: callback())
        page.append(button)
        self.buttons[title] = button
        return button

    def set_busy(self, active):
        self.busy = active

    def notice(self, message):
        self.notices.append(message)

    def refresh_module(self, module):
        self.refreshed.append(module)

    def prompt(self, title, body, callback):
        self.confirm = callback

    def query(self, args, callback):
        self.calls.append(args)
        if args[1] == "plan":
            callback({"active_root": "@", "default": "pciefix", "original_default": "pciefix",
                      "point": {"id": IDENT}, "plan_token": TOKEN}, None)
        else:
            callback(None if self.error else {"requires_reboot": False}, self.error)


def build_view(action=None, pending=None):
    view = View()
    page = ui.Gtk.Box()
    pending = pending or {}
    review = {"default": "pciefix", "state": "prepared", "actions": [action]} if action else None
    ui.App.snapshot_controls(view, page, {"available": True, "free_bytes": 10, "root_volume": "@",
        "pending": pending, "boot_review": review,
        "prepare_review": {"state": "scheduled"} if pending and not pending.get("staged") else None,
        "snapshots": [{"id": IDENT, "protected": False, "title": "Fixture", "created_at": "2026-01-01"}]})
    return view


class RecoveryButtons(unittest.TestCase):
    def test_confirmation_and_polkit_arguments(self):
        rows = (
            ("restore", "Schedule offline recovery", {}),
            ("cancel", "Cancel scheduled recovery", {"id": IDENT}),
            ("prepare-recovery", "Prepare recovery on this device", {"id": IDENT}),
            ("boot-recovery", "Boot recovery on next restart", {"id": IDENT, "staged": True}),
            ("confirm-boot", "Confirm recovered system", {"id": IDENT, "staged": True}),
            ("boot-original", "Boot original system on next restart", {"id": IDENT, "staged": True}),
            ("finish-recovery", "Finish recovery", {"id": IDENT, "staged": True}),
            ("cancel-prepared", "Cancel prepared recovery", {"id": IDENT, "staged": True}),
        )
        for action, title, pending in rows:
            with self.subTest(action=action):
                view = build_view(action if pending.get("staged") else None, pending)
                self.assertTrue(view.buttons[title].get_sensitive())
                view.buttons[title].emit("clicked")
                args = ["--action", action, "--snapshot", IDENT]
                self.assertEqual(view.calls, [["snapshots", "plan", *args]])
                view.confirm()
                self.assertEqual(view.calls[-1], ["snapshots", "apply", *args, "--confirm", TOKEN, "--polkit"])
                self.assertEqual(view.refreshed, ["snapshots"])
                self.assertFalse(view.busy)

    def test_refresh_and_polkit_error(self):
        view = build_view("boot-recovery", {"id": IDENT, "staged": True})
        view.error = "Authorization denied"
        view.buttons["Refresh recovery boot details"].emit("clicked")
        self.assertEqual(view.calls, [["snapshots", "refresh-recovery", "--polkit"]])
        self.assertEqual(view.notices, [view.error])
        self.assertEqual(view.refreshed, ["snapshots"])
        self.assertFalse(view.busy)


if __name__ == "__main__":
    unittest.main()
