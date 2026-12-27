#!/usr/bin/env python3
import os, sys, math, glob, subprocess, threading, re
import gi, cairo
for n, v in (("Gtk", "3.0"), ("Gdk", "3.0"), ("Wnck", "3.0")):
    gi.require_version(n, v)
from gi.repository import Gtk, Gdk, GLib, Gio, Wnck

BAR, R = 28, 16
ACC = (0.80, 0.75, 1.0)
ME = __file__
CSS = b"""
#upcard { background: #000000; border: 1px solid #333333; border-radius: 22px; padding: 16px; }
#upcard label { color: #ffffff; }
window { background: transparent; }
#card { background: #000000; border: 1px solid #2c2838; border-radius: 22px; padding: 16px; }
#card label { color: #e6e0e9; }
entry { background: #17141f; color: #ffffff; border: none; border-radius: 18px; padding: 8px 14px; }
button { background: transparent; border: none; box-shadow: none; border-radius: 14px; padding: 8px; }
button:hover, button:focus { background: #2b2640; }
"""

def win(kind):
    w = Gtk.Window(type=kind)
    v = w.get_screen().get_rgba_visual()
    if v:
        w.set_visual(v)
    w.set_app_paintable(True)
    return w

def workarea():
    import subprocess, types
    out = subprocess.run(["xprop", "-root", "_NET_WORKAREA"], capture_output=True, text=True).stdout
    x, y, w, h = [int(v) for v in out.split("=")[1].split(",")[:4]]
    return types.SimpleNamespace(x=x, y=y, width=w, height=h)

def area():
    return workarea()

def clear(c):
    c.set_operator(cairo.OPERATOR_SOURCE)
    c.set_source_rgba(0, 0, 0, 0)
    c.paint()
    c.set_operator(cairo.OPERATOR_OVER)

def slide(w, x, y):
    start = GLib.get_monotonic_time()
    def step():
        t = min(1, (GLib.get_monotonic_time() - start) / 160000)
        e = 1 - (1 - t) ** 3
        w.move(int(x - 20 * (1 - e)), y)
        w.set_opacity(e)
        return t < 1
    step()
    w.show_all()
    GLib.timeout_add(16, step)

# ---------- uptime card ----------
def uptime_seconds():
    with open("/proc/uptime") as f:
        return int(float(f.read().split()[0]))

def uptime_card():
    sec = uptime_seconds()
    boot = GLib.DateTime.new_now_local().add_seconds(-sec).format("%a, %d %b  %I:%M %p")
    box = Gtk.Box(orientation=1, spacing=6, name="upcard")
    for text in ("Running for", '<span size="xx-large" weight="bold">%d h %d min</span>' % (sec // 3600, sec % 3600 // 60), "Booted " + boot):
        label = Gtk.Label(xalign=0)
        label.set_markup(text)
        box.add(label)
    w = popup(box)
    a = area()
    slide(w, a.x + 8, a.y + a.height - 170)
    w.present()

# ---------- app launcher and power menu ----------
def popup(box):
    w = win(Gtk.WindowType.TOPLEVEL)
    w.set_decorated(False)
    w.set_skip_taskbar_hint(True)
    w.set_keep_above(True)
    w.add(box)
    w.connect("key-press-event", lambda _, e: e.keyval == Gdk.KEY_Escape and Gtk.main_quit())
    w.connect("focus-out-event", lambda *a: Gtk.main_quit())
    return w

def apps():
    box = Gtk.Box(orientation=1, spacing=10, name="card")
    search = Gtk.SearchEntry(placeholder_text="Search apps")
    grid = Gtk.FlowBox(max_children_per_line=4, min_children_per_line=4, selection_mode=0, valign=1)
    scroll = Gtk.ScrolledWindow()
    scroll.set_size_request(400, 430)
    scroll.add(grid)
    box.add(search)
    box.add(scroll)
    found = sorted((a for a in Gio.AppInfo.get_all() if a.should_show()), key=lambda a: a.get_name().lower())
    def launch(app):
        app.launch([], None)
        Gtk.main_quit()
    for app in found:
        b = Gtk.Button()
        inner = Gtk.Box(orientation=1, spacing=6)
        img = Gtk.Image.new_from_gicon(app.get_icon(), Gtk.IconSize.DIALOG) if app.get_icon() else Gtk.Image()
        img.set_pixel_size(40)
        inner.add(img)
        inner.add(Gtk.Label(label=app.get_name(), ellipsize=3, max_width_chars=10))
        b.add(inner)
        b.app = app
        b.connect("clicked", lambda _, a=app: launch(a))
        grid.add(b)
    match = lambda name: search.get_text().lower() in name.lower()
    grid.set_filter_func(lambda child: match(child.get_child().app.get_name()))
    search.connect("changed", lambda *a: grid.invalidate_filter())
    search.connect("activate", lambda *a: [launch(x) for x in found if match(x.get_name())][:1])
    w = popup(box)
    a = area()
    slide(w, a.x + 8, a.y + 8)
    w.present()
    search.grab_focus()

def power():
    box = Gtk.Box(orientation=1, spacing=4, name="card")
    armed = []
    def click(b, label, cmd):
        if label in ("Restart", "Shut down") and label not in armed:
            armed.append(label)
            b.set_label("Click again to " + label.lower())
            return
        subprocess.Popen(cmd.split())
        Gtk.main_quit()
    for label, cmd in (("Lock", "xflock4"), ("Sleep", "systemctl suspend"), ("Log out", "xfce4-session-logout --logout"),
                       ("Restart", "systemctl reboot"), ("Shut down", "systemctl poweroff")):
        b = Gtk.Button(label=label)
        b.set_size_request(180, -1)
        b.connect("clicked", click, label, cmd)
        box.add(b)
    w = popup(box)
    a = area()
    slide(w, a.x + 8, a.y + 8)
    w.present()

# ---------- background: corners, dots, sliders ----------
def overlay(x, y, w, h, draw, through=True):
    o = win(Gtk.WindowType.POPUP)
    o.set_size_request(w, h)
    d = Gtk.DrawingArea()
    d.connect("draw", draw)
    o.add(d)
    o.move(x, y)
    o.show_all()
    if through:
        o.input_shape_combine_region(cairo.Region())
    return o

def daemon():
    a = area()
    screen = Wnck.Screen.get_default()
    screen.force_update()
    def corner(ix, iy):
        def draw(_, c):
            clear(c)
            c.set_source_rgb(0, 0, 0)
            c.rectangle(0, 0, R, R)
            c.new_sub_path()
            c.arc(R if ix == 0 else 0, R if iy == 0 else 0, R, 0, math.tau)
            c.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
            c.clip_preserve()
            c.new_path()
            c.rectangle(0, 0, R, R)
            c.new_sub_path()
            c.arc(R if ix == 0 else 0, R if iy == 0 else 0, R, 0, math.tau)
            c.fill()
        return overlay(a.x + ix * (a.width - R), a.y + iy * (a.height - R), R, R, draw)
    corners = [corner(x, y) for x in (0, 1) for y in (0, 1)]

    opened = [""]
    def draw_tray(_, c):
        clear(c)
        spot = {"volume": (2, 23), "battery": (29, 25), "power": (68, 23)}.get(opened[0])
        if spot:
            top, tall = spot
            c.set_source_rgba(1, 1, 1, 0.14)
            c.new_sub_path()
            for cx, cy, start in ((BAR - 9, top + 7, -1), (BAR - 9, top + tall - 7, 0), (9, top + tall - 7, 1), (9, top + 7, 2)):
                c.arc(cx, cy, 7, start * math.pi / 2, (start + 1) * math.pi / 2)
            c.fill()
            c.set_source_rgb(*ACC)
            c.rectangle(0, top + 3, 3, tall - 6)
            c.fill()
        c.set_source_rgb(0.85, 0.84, 0.87)
        c.set_line_width(2)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        m = BAR / 2
        # speaker with 3 level bars
        def vol(*a):
            return subprocess.run(["pactl", *a], capture_output=True, text=True).stdout
        found = re.search(r"(\d+)%", vol("get-sink-volume", "@DEFAULT_SINK@"))
        level = int(found.group(1)) if found else 0
        muted = "yes" in vol("get-sink-mute", "@DEFAULT_SINK@")
        c.move_to(m - 9, 10.5); c.line_to(m - 6, 10.5); c.line_to(m - 2, 7); c.line_to(m - 2, 19)
        c.line_to(m - 6, 15.5); c.line_to(m - 9, 15.5); c.close_path(); c.fill()
        c.set_line_width(1.5)
        if muted or level == 0:
            c.move_to(m + 2, 10); c.line_to(m + 8, 16); c.move_to(m + 8, 10); c.line_to(m + 2, 16); c.stroke()
        else:
            for i, radius in enumerate((3.5, 6.5, 9.5)):
                c.set_source_rgb(*((0.85, 0.84, 0.87) if level > i * 33 else (0.28, 0.27, 0.31)))
                c.new_sub_path(); c.arc(m - 1, 13, radius, -0.85, 0.85); c.stroke()
        c.set_source_rgb(0.85, 0.84, 0.87)
        # battery
        found = glob.glob("/sys/class/power_supply/BAT*")
        level = int(open(found[0] + "/capacity").read()) / 100 if found else 0
        status = open(found[0] + "/status").read().strip() if found else ""
        plugged = any(open(p).read().strip() == "1" for p in glob.glob("/sys/class/power_supply/A*/online"))
        charging = plugged or status == "Charging"
        def body(x, y, w, h, r):
            c.new_sub_path()
            for cx, cy, q in ((x+w-r, y+r, -1), (x+w-r, y+h-r, 0), (x+r, y+h-r, 1), (x+r, y+r, 2)):
                c.arc(cx, cy, r, q * math.pi / 2, (q+1) * math.pi / 2)
            c.close_path()
        c.set_line_width(1.4)
        body(m - 5, 35, 10, 15, 2.5); c.stroke()
        body(m - 2, 32, 4, 2, 0.8); c.fill()
        if charging:
            c.set_source_rgb(0.45, 0.80, 0.55)
        elif level <= 0.2:
            c.set_source_rgb(0.90, 0.38, 0.40)
        tall = max(1.5, 11 * level)
        body(m - 3, 48 - tall, 6, tall, 1); c.fill()
        if charging:
            for i, (px, py) in enumerate(((1.5, 36.5), (-3.5, 43.5), (-0.4, 43.5), (-1.5, 49), (3.5, 41.5), (0.4, 41.5))):
                (c.line_to if i else c.move_to)(m + px, py)
            c.close_path()
            c.set_source_rgb(0, 0, 0); c.set_line_width(2); c.stroke_preserve()
            c.set_source_rgb(1, 1, 1); c.fill()
        # divider, with space on both sides
        c.set_source_rgb(0.28, 0.27, 0.31)
        c.set_line_width(1)
        c.move_to(m - 7, 61.5); c.line_to(m + 7, 61.5); c.stroke()
        # power
        c.set_source_rgb(0.85, 0.84, 0.87)
        c.set_line_width(1.8)
        c.arc(m, 80, 6, -1.0, math.pi + 1.0); c.stroke()
        c.move_to(m, 72); c.line_to(m, 78); c.stroke()
    btn = overlay(0, a.y + a.height - 94, BAR, 92, draw_tray, False)
    btn.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
    def press(_, e):
        here = os.path.expanduser("~/.local/bin/")
        y = e.y
        if y < 27:
            subprocess.Popen(["python3", here + "popup.py", "volume"])
        elif y < 62:
            subprocess.Popen(["python3", here + "popup.py", "battery"])
        else:
            subprocess.Popen(["python3", here + "power-menu.py"])
    btn.connect("button-press-event", press)
    GLib.timeout_add(2000, lambda: btn.queue_draw() or True)

    def draw_up(_, c):
        clear(c)
        sec = uptime_seconds()
        h, m = sec // 3600, sec % 3600 // 60
        c.set_source_rgb(0.3, 0.3, 0.3)
        c.set_line_width(1)
        for y in (3.5, 66.5):
            c.move_to(7, y); c.line_to(21, y); c.stroke()
        c.set_source_rgb(1, 1, 1)
        c.set_line_width(1.5)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.arc(14, 18, 6, 0, math.tau)
        c.stroke()
        c.move_to(14, 15); c.line_to(14, 18); c.line_to(16.5, 19.5); c.stroke()
        def text(t, y, size, bold, shade):
            c.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, bold)
            c.set_font_size(size)
            c.set_source_rgb(shade, shade, shade)
            c.move_to(14 - c.text_extents(t)[4] / 2, y)
            c.show_text(t)
        text("%dh" % h if h < 100 else "%dd" % (h // 24), 42, 11, cairo.FONT_WEIGHT_BOLD, 1)
        text("%dm" % m, 56, 9.5, cairo.FONT_WEIGHT_NORMAL, 0.65)
    up = overlay(0, a.y + a.height - 94 - 70, BAR, 70, draw_up, False)
    up.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
    up.connect("button-press-event", lambda *x: subprocess.Popen(["python3", ME, "uptime"]))
    def tip(_, x, y, key, box):
        sec = uptime_seconds()
        box.set_text("Running for %d h %d min" % (sec // 3600, sec % 3600 // 60))
        return True
    up.set_has_tooltip(True)
    up.connect("query-tooltip", tip)
    GLib.timeout_add(10000, lambda: up.queue_draw() or True)

    def draw_none(_, c):
        clear(c)
    total = Gdk.Screen.get_default().get_width()
    cover = overlay(total // 2 - 95, 0, 190, max(a.y - 1, 24), draw_none, False)
    cover.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
    cover.connect("button-press-event", lambda *x: subprocess.Popen(
        ["python3", os.path.expanduser("~/.local/bin/popup.py"), "calendar"]))
    def draw_line(_, c):
        # fixed clock, always at the exact screen centre
        high = max(a.y - 1, 24)
        c.set_source_rgb(0, 0, 0)
        c.paint()
        now = GLib.DateTime.new_now_local().format("%a, %d %b  \u2022  %I:%M %p")
        c.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        c.set_font_size(14.5)
        c.set_source_rgb(0.93, 0.92, 0.95)
        c.move_to(95 - c.text_extents(now)[4] / 2, high / 2 + 5)
        c.show_text(now)
        if opened[0] == "calendar":
            c.set_source_rgb(*ACC)
            c.rectangle(55, high - 3, 80, 2)
            c.fill()
    GLib.timeout_add(1000, lambda: cover.queue_draw() or True)
    line = cover.get_child()
    line.connect_after("draw", draw_line)

    def watch_open():
        found = subprocess.run(["pgrep", "-af", "[.]local/bin/(popup|power-menu)[.]py"], capture_output=True, text=True).stdout.split("\n")
        found = [x.split() for x in found if x]
        now = ""
        if found:
            last = found[-1]
            now = "power" if "power-menu" in last[-1] else last[-1]
        if now != opened[0]:
            opened[0] = now
            btn.queue_draw()
            cover.queue_draw()
        return True
    GLib.timeout_add(200, watch_open)

    def moved():
        now = workarea()
        if (now.x, now.y, now.height) != (a.x, a.y, a.height):
            os.execv(sys.executable, [sys.executable, ME])
        return True
    GLib.timeout_add(3000, moved)

    state = {"v": 0, "name": "", "timer": 0}
    def draw_osd(_, c):
        clear(c)
        c.set_source_rgb(0, 0, 0)
        c.arc(22, 22, 22, math.pi / 2, 3 * math.pi / 2)
        c.arc(238, 22, 22, -math.pi / 2, math.pi / 2)
        c.fill()
        c.set_source_rgb(0.9, 0.88, 0.94)
        c.set_font_size(11)
        c.move_to(16, 26)
        c.show_text(state["name"])
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.set_line_width(7)
        for colour, val in (((0.2, 0.18, 0.28), 100), (ACC, min(state["v"], 100))):
            c.set_source_rgb(*colour)
            c.move_to(84, 22)
            c.line_to(84 + max(1, val * 1.5), 22)
            c.stroke()
    osd = overlay(a.x + (a.width - 260) // 2, a.y + a.height - 80, 260, 44, draw_osd)
    osd.hide()
    def hide():
        osd.hide()
        state["timer"] = 0
        return False
    def show(name, v):
        state.update(v=v, name=name)
        btn.queue_draw()
        osd.show()
        osd.queue_draw()
        if state["timer"]:
            GLib.source_remove(state["timer"])
        state["timer"] = GLib.timeout_add(1400, hide)

    def volume():
        out = lambda *x: subprocess.run(["pactl", *x], capture_output=True, text=True).stdout
        def read():
            m = re.search(r"(\d+)%", out("get-sink-volume", "@DEFAULT_SINK@"))
            return (int(m.group(1)) if m else 0, "yes" in out("get-sink-mute", "@DEFAULT_SINK@"))
        last = read()
        for line in subprocess.Popen(["pactl", "subscribe"], stdout=subprocess.PIPE, text=True).stdout:
            if "on sink #" in line:
                now = read()
                if now != last:
                    last = now
                    GLib.idle_add(show, "Muted" if now[1] else "Volume", now[0])
    threading.Thread(target=volume, daemon=True).start()

    lights = glob.glob("/sys/class/backlight/*")
    if lights:
        read = lambda: round(int(open(lights[0] + "/brightness").read()) * 100 / int(open(lights[0] + "/max_brightness").read()))
        last = [read()]
        def watch_light():
            now = read()
            if now != last[0]:
                last[0] = now
                show("Brightness", now)
            return True
        GLib.timeout_add(300, watch_light)

    def fullscreen():
        w = screen.get_active_window()
        full = bool(w and w.is_fullscreen())
        for o in corners + [btn, cover, up]:
            o.set_visible(not full)
        return True
    GLib.timeout_add(700, fullscreen)

style = Gtk.CssProvider()
style.load_from_data(CSS)
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, 800)
{"apps": apps, "power": power, "uptime": uptime_card}.get(sys.argv[1] if len(sys.argv) > 1 else "", daemon)()
Gtk.main()
