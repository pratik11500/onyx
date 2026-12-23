#!/usr/bin/env python3
import gi
for n, v in (("Gtk", "3.0"), ("Gdk", "3.0"), ("GdkX11", "3.0"), ("Wnck", "3.0"), ("Atspi", "2.0")):
    gi.require_version(n, v)
from gi.repository import Gtk, Gdk, GdkX11, GLib, Wnck, Atspi

BAR = 30           # width of your left bar
TW, TH = 260, 150  # preview size
shots = {}

CSS = b"""
window { background: transparent; }
#card { background: #000000; border: 1px solid #2c2838; border-radius: 16px; padding: 10px; }
#card label { color: #e6e0e9; font: 10px Sans; }
"""

def capture(w):
    try:
        d = Gdk.Display.get_default()
        f = GdkX11.X11Window.foreign_new_for_display(d, w.get_xid())
        d.error_trap_push()
        p = Gdk.pixbuf_get_from_window(f, 0, 0, f.get_width(), f.get_height())
        d.error_trap_pop_ignored()
        if p:
            k = min(TW / p.get_width(), TH / p.get_height())
            shots[w.get_xid()] = p.scale_simple(int(p.get_width()*k), int(p.get_height()*k), 2)
    except Exception:
        pass

def windows():
    screen.force_update()
    return [w for w in screen.get_windows() if not w.is_skip_tasklist()]

def buttons():
    found = []
    def walk(node, depth=0):
        if node is None or depth > 12:
            return
        if node.get_role() in (Atspi.Role.TOGGLE_BUTTON, Atspi.Role.PUSH_BUTTON):
            e = node.get_extents(Atspi.CoordType.SCREEN)
            if 0 <= e.x < BAR and e.height > 8:
                found.append((e.y, e.height, node.get_name() or ""))
        for i in range(node.get_child_count()):
            walk(node.get_child_at_index(i), depth + 1)
    desk = Atspi.get_desktop(0)
    for i in range(desk.get_child_count()):
        app = desk.get_child_at_index(i)
        if app and app.get_name() == "xfce4-panel":
            walk(app)
    return sorted(set(found))

cache = [0, []]

def under(y):
    wins = windows()
    if GLib.get_monotonic_time() - cache[0] > 3000000 or not cache[1]:
        cache[:] = [GLib.get_monotonic_time(), buttons()]
    for i, (top, h, name) in enumerate(cache[1]):
        if top <= y < top + h:
            match = next((w for w in wins if w.get_name() == name), None)
            if match:
                return match, top
            if i < len(wins):
                return wins[i], top
    return None, 0

class Preview(Gtk.Window):
    def __init__(self):
        super().__init__(type=Gtk.WindowType.POPUP)
        v = self.get_screen().get_rgba_visual()
        if v:
            self.set_visual(v)
        self.set_app_paintable(True)
        box = Gtk.Box(orientation=1, spacing=8, name="card")
        self.title = Gtk.Label()
        self.title.set_ellipsize(3)
        self.title.set_max_width_chars(34)
        self.image = Gtk.Image()
        self.image.set_size_request(TW, TH)
        hit = Gtk.EventBox()
        hit.add(self.image)
        hit.connect("button-press-event", self.pick)
        box.add(self.title)
        box.add(hit)
        self.add(box)
        self.win, self.anim = None, 0

    def pick(self, *a):
        if self.win:
            self.win.activate(Gtk.get_current_event_time())
        self.close_it()

    def show_for(self, w, top):
        if w.get_xid() not in shots and not w.is_minimized():
            GLib.timeout_add(220, self.refresh, w)
        self.win = w
        self.title.set_text(w.get_name())
        shot = shots.get(w.get_xid())
        self.image.set_from_pixbuf(shot if shot else w.get_icon())
        self.show_all()
        y = max(32, min(top - 60, Gdk.Screen.get_default().get_height() - TH - 70))
        if self.anim:
            GLib.source_remove(self.anim)
        start = GLib.get_monotonic_time()
        def slide():
            t = min(1, (GLib.get_monotonic_time() - start) / 130000)
            e = 1 - (1 - t) ** 3
            self.move(int(BAR + 6 - 14 * (1 - e)), y)
            self.set_opacity(e)
            if t >= 1:
                self.anim = 0
                return False
            return True
        slide()
        self.anim = GLib.timeout_add(16, slide)

    def refresh(self, w):
        if self.win == w:
            capture(w)
            if w.get_xid() in shots:
                self.image.set_from_pixbuf(shots[w.get_xid()])
        return False

    def close_it(self):
        self.win = None
        self.hide()

def watch():
    try:
        seat = Gdk.Display.get_default().get_default_seat()
        _, x, y = seat.get_pointer().get_position()
        if x < BAR:
            w, top = under(y)
            if w is None:
                pop.close_it()
            elif pop.win != w:
                pop.show_for(w, top)
        elif pop.win:
            px, py = pop.get_position()
            a = pop.get_allocation()
            if not (x <= px + a.width + 4 and py - 4 <= y <= py + a.height + 4):
                pop.close_it()
    except Exception as e:
        print(e, flush=True)
    return True

def remember():
    screen.force_update()
    w = screen.get_active_window()
    if w and not w.is_skip_tasklist() and not w.is_minimized():
        capture(w)
    return True

style = Gtk.CssProvider()
style.load_from_data(CSS)
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, 800)
screen = Wnck.Screen.get_default()
Atspi.init()
pop = Preview()
GLib.timeout_add(150, watch)
GLib.timeout_add(2000, remember)
Gtk.main()
