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
        return {str(self.full): ("Abstract", str(self.preview)),
                str(self.other): ("Beach", str(self.other_preview))}


class Gallery(unittest.TestCase):
    def test_real_picture_and_selection_on_narrow_window(self):
        view = View()
        folder = ROOT / "branding/wallpapers/collection"
        view.full, view.preview = folder / "abstract.webp", folder / "previews/abstract.webp"
        view.other, view.other_preview = folder / "beach.webp", folder / "previews/beach.webp"
        view.calls = []
        box = ui.Gtk.Box(orientation=ui.Gtk.Orientation.VERTICAL)
        ui.App.appearance_controls(view, box, {"wallpaper": {"picture-uri": view.full.as_uri()}},
                                   {"wallpaper": {"available": True}})
        window = ui.Gtk.Window(default_width=320, default_height=400)
        window.set_child(box)
        window.present()
        context = ui.GLib.MainContext.default()
        deadline = time.monotonic() + 2
        current = box.get_first_child()
        picker = current.get_next_sibling()
        picture = picker.get_next_sibling()
        self.assertIsInstance(picker, ui.Gtk.DropDown)
        self.assertIn("Abstract", current.get_label())
        while picture.get_width() < 1 and time.monotonic() < deadline:
            while context.pending():
                context.iteration(False)
            time.sleep(.02)
        self.assertGreater(picture.get_width(), 0)
        self.assertIsInstance(picture.get_paintable(), ui.Gdk.Texture)
        self.assertEqual(picture.get_paintable().get_width(), 480)
        self.assertEqual(picker.get_selected(), 0)
        initial = picture.get_paintable()
        picker.set_selected(1)
        selected = picture.get_paintable()
        self.assertIsInstance(selected, ui.Gdk.Texture)
        self.assertNotEqual(initial.save_to_png_bytes().get_data(), selected.save_to_png_bytes().get_data())
        picture.get_next_sibling().emit("clicked")
        self.assertEqual(view.calls, [("wallpaper", str(view.other))])
        window.destroy()


if __name__ == "__main__":
    unittest.main()
