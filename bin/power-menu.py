#!/usr/bin/env python3
import subprocess
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GLib

def workarea():
    import subprocess, types
    out = subprocess.run(["xprop", "-root", "_NET_WORKAREA"], capture_output=True, text=True).stdout
    x, y, w, h = [int(v) for v in out.split("=")[1].split(",")[:4]]
    return types.SimpleNamespace(x=x, y=y, width=w, height=h)

CSS = b"""
window { background: transparent; }
#card { background: #000000; border: 1px solid #262429; border-radius: 20px; padding: 8px; }
button { background: transparent; border: none; box-shadow: none; border-radius: 14px; padding: 10px 14px; transition: background 120ms ease; }
button:hover, button:focus { background: #1c1b1f; }
button label, button image { color: #d9d7de; }
button.sure { background: #3b1d21; }
"""
ITEMS = [("Lock", "system-lock-screen-symbolic", "xflock4"),
         ("Sleep", "weather-clear-night-symbolic", "systemctl suspend"),
         ("Log out", "system-log-out-symbolic", "xfce4-session-logout --logout"),
         ("Restart", "system-reboot-symbolic", "systemctl reboot"),
         ("Shut down", "system-shutdown-symbolic", "systemctl poweroff")]

w = Gtk.Window()
w.set_decorated(False)
w.set_skip_taskbar_hint(True)
w.set_keep_above(True)
visual = w.get_screen().get_rgba_visual()
if visual:
    w.set_visual(visual)
w.set_app_paintable(True)
style = Gtk.CssProvider()
style.load_from_data(CSS)
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, 800)
box = Gtk.Box(orientation=1, spacing=2, name="card")
w.add(box)

def click(button, label, name, cmd):
    if name in ("Restart", "Shut down") and label.get_text() == name:
        label.set_text("Confirm?")
        button.get_style_context().add_class("sure")
        return
    subprocess.Popen(cmd.split())
    bye()

for name, icon, cmd in ITEMS:
    b = Gtk.Button()
    row = Gtk.Box(spacing=14)
    row.add(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))
    label = Gtk.Label(label=name, xalign=0, width_chars=10)
    row.add(label)
    b.add(row)
    b.connect("clicked", click, label, name, cmd)
    box.add(b)

import os, signal
closing = []

def bye(*_):
    if not closing:
        closing.append(1)
        start = GLib.get_monotonic_time()
        def leave():
            t = min(1, (GLib.get_monotonic_time() - start) / 120000)
            w.move(x, int(y + 10 * t ** 3))
            w.set_opacity(1 - t ** 3)
            if t >= 1:
                Gtk.main_quit()
            return t < 1
        GLib.timeout_add(16, leave)
    return True

# clicking the same icon again closes it
mine = open("/proc/self/cmdline").read()
for pid in subprocess.run(["pgrep", "-f", "[.]local/bin/(popup[.]py|power-menu[.]py|sysdrop[.]py (disk|ram))"], capture_output=True, text=True).stdout.split():
    if int(pid) != os.getpid():
        try:
            other = open("/proc/" + pid + "/cmdline").read()
            os.kill(int(pid), signal.SIGTERM)
            if other == mine:
                raise SystemExit
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            pass
GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, bye)

w.connect("key-press-event", lambda _, e: e.keyval == Gdk.KEY_Escape and bye())
w.connect("focus-out-event", lambda *a: bye())
d = Gdk.Display.get_default()
area = workarea()
w.set_opacity(0)
w.show_all()
h = w.get_size()[1]
x, y = area.x + 6, area.y + area.height - h - 6
start = GLib.get_monotonic_time()

def rise():
    t = min(1, (GLib.get_monotonic_time() - start) / 120000)
    e = 1 - (1 - t) ** 3
    w.move(x, int(y + 10 * (1 - e)))
    w.set_opacity(e)
    return t < 1

rise()
GLib.timeout_add(16, rise)
w.present()
Gtk.main()
