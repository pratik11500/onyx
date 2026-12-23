#!/usr/bin/env python3
import sys, re, glob, subprocess
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GLib

CSS = b"""
window { background: transparent; }
#card { background: #000000; border: 1px solid #262429; border-radius: 20px; padding: 16px; }
label { color: #d9d7de; }
#big { font: bold 28px Sans; }
#dim { color: #8b8891; }
button { background: #141316; border: none; box-shadow: none; text-shadow: none; border-radius: 14px; padding: 9px 14px; transition: background 120ms ease; }
button:hover { background: #232226; }
scale trough, progressbar trough { background: #1f1e22; border: none; border-radius: 8px; min-height: 8px; }
scale highlight, progressbar progress { background: #d9d7de; border: none; border-radius: 8px; min-height: 8px; }
scale slider { background: #ffffff; border: none; box-shadow: none; min-width: 14px; min-height: 14px; margin: -4px; border-radius: 14px; }
entry { background: #141316; color: #ffffff; border: none; border-radius: 12px; }
switch { border-radius: 14px; }
calendar { background: #000000; color: #d9d7de; border: none; padding: 4px; }
calendar:selected { background: #d9d7de; color: #000000; border-radius: 8px; }
calendar.header, calendar.button { background: #000000; color: #d9d7de; border: none; }
calendar.highlight { color: #8b8891; }
calendar:indeterminate { color: #4a484f; }
"""

def out(*a):
    return subprocess.run(a, capture_output=True, text=True).stdout

def workarea():
    return [int(v) for v in out("xprop", "-root", "_NET_WORKAREA").split("=")[1].split(",")[:4]]

def label(text, name=None):
    return Gtk.Label(label=text, name=name or "", xalign=0)

def button(text, cmd):
    b = Gtk.Button(label=text)
    b.connect("clicked", lambda *_: (subprocess.Popen(cmd.split()), bye()))
    return b

def volume(box):
    now = re.search(r"(\d+)%", out("pactl", "get-sink-volume", "@DEFAULT_SINK@"))
    value = int(now.group(1)) if now else 0
    big = label(f"{value}%", "big")
    s = Gtk.Scale.new_with_range(0, 0, 100, 5)
    s.set_draw_value(False)
    s.set_value(value)
    def changed(w):
        big.set_text(f"{int(w.get_value())}%")
        out("pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{int(w.get_value())}%")
    s.connect("value-changed", changed)
    mute = Gtk.Button(label="Mute / unmute")
    mute.connect("clicked", lambda *_: out("pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"))
    for x in (label("Volume", "dim"), big, s, mute, button("Sound settings", "pavucontrol")):
        box.add(x)

def battery(box):
    def read():
        found = glob.glob("/sys/class/power_supply/BAT*")
        if not found:
            return 0, "No battery found", "", False
        pct = int(open(found[0] + "/capacity").read())
        status = open(found[0] + "/status").read().strip()
        plugged = any(open(p).read().strip() == "1" for p in glob.glob("/sys/class/power_supply/A*/online"))
        if status == "Charging":
            text = "Charging"
        elif status == "Full" or (plugged and pct >= 99):
            text = "Fully charged"
        elif plugged:
            text = "Plugged in"
        else:
            text = "On battery"
        span = ""
        if text in ("Charging", "On battery"):
            path = next((p for p in out("upower", "-e").split() if "battery_BAT" in p), "")
            hit = re.search(r"time to (full|empty):\s+([\d.,]+) (\w+)", out("upower", "-i", path)) if path else None
            if hit:
                value = float(hit.group(2).replace(",", "."))
                mins = int(value * {"days": 1440, "hours": 60}.get(hit.group(3), 1))
                span = f"{mins // 60} h {mins % 60} min" if mins >= 60 else f"{mins} min"
                span += " to full" if hit.group(1) == "full" else " left"
        return pct, text, span, text in ("Charging", "On battery") and not span

    big, when, info, bar = label("", "big"), label("", "dim"), label("", "dim"), Gtk.ProgressBar()
    skel = Gtk.DrawingArea()
    skel.set_size_request(86, 12)
    skel.set_valign(Gtk.Align.CENTER)
    skel.set_no_show_all(True)
    def shimmer(w, c):
        phase = (GLib.get_monotonic_time() / 1000000) % 1.2 / 1.2
        c.rectangle(0, 0, 86, 12)
        c.clip()
        c.set_source_rgba(1, 1, 1, 0.10)
        c.paint()
        for i in range(30):
            c.set_source_rgba(1, 1, 1, 0.16 * (1 - abs(i - 15) / 15))
            c.rectangle(phase * 116 - 30 + i, 0, 1, 12)
            c.fill()
    skel.connect("draw", shimmer)
    row = Gtk.Box(spacing=12)
    row.pack_start(big, False, False, 0)
    row.pack_end(when, False, False, 0)
    row.pack_end(skel, False, False, 0)

    def refresh():
        pct, text, span, waiting = read()
        big.set_text(f"{pct}%")
        bar.set_fraction(pct / 100)
        info.set_text(text)
        when.set_text(span)
        skel.set_visible(waiting)
        return True
    refresh()
    GLib.timeout_add(2000, refresh)
    GLib.timeout_add(40, lambda: skel.queue_draw() or True)
    for x in (label("Battery", "dim"), row, bar, info, button("Power settings", "xfce4-power-manager-settings")):
        box.add(x)

def calendar(box):
    box.add(label(GLib.DateTime.new_now_local().format("%A"), "dim"))
    box.add(label(GLib.DateTime.new_now_local().format("%d %B %Y"), "big"))
    box.add(Gtk.Calendar())

def later(cmd, done):
    import threading
    def work():
        r = subprocess.run(cmd, capture_output=True, text=True)
        GLib.idle_add(done, r.returncode == 0)
    threading.Thread(target=work, daemon=True).start()

def toggle(box, title, on, cmd):
    row = Gtk.Box(spacing=10)
    row.pack_start(label(title, "dim"), False, False, 0)
    sw = Gtk.Switch(active=on)
    sw.connect("notify::active", lambda w, _: later(cmd + ["on" if w.get_active() else "off"], lambda ok: None))
    row.pack_end(sw, False, False, 0)
    box.add(row)

def wifi(box):
    toggle(box, "Wi-Fi", "enabled" in out("nmcli", "radio", "wifi"), ["nmcli", "radio", "wifi"])
    info = label("Click a network to connect", "dim")
    secret = Gtk.Entry(visibility=False, placeholder_text="Password, then Enter", no_show_all=True)
    chosen = []
    def result(ok):
        info.set_text("Connected" if ok else "Needs a password, or it was wrong")
        if not ok:
            secret.show()
            secret.grab_focus()
    def connect(_, name):
        chosen[:] = [name]
        info.set_text("Connecting...")
        later(["nmcli", "dev", "wifi", "connect", name], result)
    secret.connect("activate", lambda e: later(["nmcli", "dev", "wifi", "connect", chosen[0], "password", e.get_text()], result))
    seen = set()
    for line in out("nmcli", "-t", "-f", "IN-USE,SIGNAL,SSID", "dev", "wifi").splitlines():
        use, signal, name = line.split(":", 2)
        name = name.replace(chr(92) + ":", ":")
        if name and name not in seen and len(seen) < 6:
            seen.add(name)
            b = Gtk.Button(label=("\u25cf  " if use == "*" else "") + name[:22] + "   " + signal + "%")
            b.connect("clicked", connect, name)
            box.add(b)
    box.add(info)
    box.add(secret)
    box.add(button("Network settings", "nm-connection-editor"))

def bluetooth(box):
    toggle(box, "Bluetooth", "Powered: yes" in out("bluetoothctl", "show"), ["bluetoothctl", "power"])
    info = label("Click a device to connect", "dim")
    def press(_, mac):
        on = "Connected: yes" in out("bluetoothctl", "info", mac)
        info.set_text("Please wait...")
        later(["bluetoothctl", "disconnect" if on else "connect", mac],
              lambda ok: info.set_text(("Disconnected" if on else "Connected") if ok else "Failed"))
    for line in out("bluetoothctl", "devices", "Paired").splitlines()[:6]:
        part = line.split(" ", 2)
        if len(part) == 3:
            on = "Connected: yes" in out("bluetoothctl", "info", part[1])
            b = Gtk.Button(label=("\u25cf  " if on else "") + part[2][:24])
            b.connect("clicked", press, part[1])
            box.add(b)
    box.add(info)
    box.add(button("Pair a new device", "blueman-manager"))

mode = sys.argv[1]
style = Gtk.CssProvider()
style.load_from_data(CSS)
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, 800)
w = Gtk.Window()
w.set_decorated(False)
w.set_skip_taskbar_hint(True)
w.set_keep_above(True)
visual = w.get_screen().get_rgba_visual()
if visual:
    w.set_visual(visual)
w.set_app_paintable(True)
box = Gtk.Box(orientation=1, spacing=10, name="card")
box.set_size_request(220, -1)
w.add(box)
{"wifi": wifi, "bluetooth": bluetooth, "volume": volume, "battery": battery, "calendar": calendar}[mode](box)
import os, signal
closing = []

def bye(*_):
    if not closing:
        closing.append(1)
        start = GLib.get_monotonic_time()
        def leave():
            t = min(1, (GLib.get_monotonic_time() - start) / 120000)
            w.move(x, int(y + shift * t ** 3))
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
ax, ay, aw, ah = workarea()
w.set_opacity(0)
w.show_all()
width, height = w.get_size()
if mode == "calendar":
    x, y, shift = ax - 14 + (aw + 28 - width) // 2, ay + 6, -10
elif mode == "wifi":
    x, y, shift = ax + aw - width - 8, ay + 6, -10
else:
    x, y, shift = ax + 6, ay + ah - height - 6, 10
start = GLib.get_monotonic_time()

def animate():
    t = min(1, (GLib.get_monotonic_time() - start) / 120000)
    e = 1 - (1 - t) ** 3
    w.move(x, int(y + shift * (1 - e)))
    w.set_opacity(e)
    return t < 1

animate()
GLib.timeout_add(16, animate)
w.present()
Gtk.main()
