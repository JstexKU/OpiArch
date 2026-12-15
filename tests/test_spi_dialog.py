# SPDX-License-Identifier: GPL-3.0-only
import runpy
import time
from pathlib import Path

ui = runpy.run_path(str(Path(__file__).resolve().parents[1] / "desktop/opiarch-control-center.py"), run_name="spi_ui")
Gtk, GLib = ui["Gtk"], ui["GLib"]
ui["Adw"].init()


def wait():
    for _ in range(50):
        while GLib.MainContext.default().iteration(False):
            pass
        time.sleep(.005)


for lang in ("ru", "en"):
    app = ui["App"](lang)
    app.window = Gtk.Window()
    dialog = app.notice(("SHA256 " + "x"*150 + "\n") * 80 + "END")
    wait()
    monitor = dialog.get_display().get_monitors().get_item(0).get_geometry()
    box = dialog.get_child()
    scroll = box.get_first_child()
    adj = scroll.get_vadjustment()
    assert dialog.get_width() <= monitor.width and dialog.get_height() <= monitor.height
    assert adj.get_upper() > adj.get_page_size() > 0
    for _ in range(3):
        adj.set_value(adj.get_upper())
        wait()
    assert adj.get_value() >= adj.get_upper() - adj.get_page_size() - 1
    assert box.get_last_child().get_mapped() and scroll.get_hadjustment().get_value() == 0
    assert app.field_title("board_bound") == ("Копия привязана к плате" if lang == "ru" else "Board bound")
    print("PASS", lang, monitor.width, monitor.height)
    dialog.close()
    app.window.close()
