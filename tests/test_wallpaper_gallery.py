# SPDX-License-Identifier: GPL-3.0-only
"""Exercise GTK selection and the actual project WebP preview."""
import importlib.util
from pathlib import Path
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("control031", ROOT / "desktop/opiarch-control-center.py")
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)


class View:
    tr = staticmethod(str)
    change_appearance = lambda self, setting, value: self.calls.append((setting, value))

    def wallpaper_collection(self):
        return {str(self.full): ("Abstract", str(self.preview))}


class Gallery(unittest.TestCase):
    def test_real_picture_and_selection_on_narrow_window(self):
        view = View()
        folder = ROOT / "branding/wallpapers/collection"
        view.full, view.preview = folder / "abstract.webp", folder / "previews/abstract.webp"
        view.calls = []
        box = ui.Gtk.Box(orientation=ui.Gtk.Orientation.VERTICAL)
        ui.App.appearance_controls(view, box, {"wallpaper": {"picture-uri": view.full.as_uri()}},
                                   {"wallpaper": {"available": True}})
        window = ui.Gtk.Window(default_width=320, default_height=400)
        window.set_child(box)
        window.present()
        context = ui.GLib.MainContext.default()
        deadline = time.monotonic() + 2
        flow = box.get_first_child().get_next_sibling()
        tile = flow.get_child_at_index(0).get_child()
        picture = tile.get_first_child()
        while picture.get_width() < 1 and time.monotonic() < deadline:
            while context.pending():
                context.iteration(False)
            time.sleep(.02)
        self.assertGreater(picture.get_width(), 0)
        self.assertIsInstance(picture.get_paintable(), ui.Gdk.Texture)
        self.assertEqual(picture.get_paintable().get_width(), 480)
        self.assertEqual(flow.get_selected_children()[0].get_index(), 0)
        flow.get_next_sibling().emit("clicked")
        self.assertEqual(view.calls, [("wallpaper", str(view.full))])
        window.destroy()


if __name__ == "__main__":
    unittest.main()
