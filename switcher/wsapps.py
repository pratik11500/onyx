#!/usr/bin/env python3
"""
wsapps - fast Alt+Tab (apps) and Alt+W (workspaces) carousel switcher

Hold Alt and press Tab to move on (Shift+Tab goes back), let go of Alt to open
the window. A quick Alt+Tab jumps to the previous window. Esc cancels.
Press X (Alt still held) to close the window in front.
In the workspace carousel a quick tap goes back to where you came from,
1-9 jumps there, M takes your current window along, + adds a workspace and - removes the one in front
(its windows move to the one before it).
Alt+W does the same for workspaces (then Shift+W goes back). With Alt still
held you can also click a card, drag to spin, or scroll.
It stays running in the background so it opens at once. It uses the carousel
from wsoverview, so keep both files together. Errors: ~/.cache/wsoverview/apps.log
"""
import fcntl, math, os, re, signal, subprocess, sys
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader

sys.dont_write_bytecode = True


def load_wsoverview():
    here = os.path.dirname(os.path.realpath(__file__))
    for name in ("wsoverview", "wsoverview.py"):      # installed name, then source folder
        path = os.path.join(here, name)
        if os.path.isfile(path):
            loader = SourceFileLoader("wsoverview_lib", path)
            module = module_from_spec(spec_from_loader(loader.name, loader))
            loader.exec_module(module)
            return module
    sys.exit("wsapps: wsoverview must be in the same folder")


ws = load_wsoverview()
cairo, Gdk, Gtk, GdkPixbuf, GLib = ws.cairo, ws.Gdk, ws.Gtk, ws.GdkPixbuf, ws.GLib
ws.gi.require_version("Keybinder", "3.0")
from gi.repository import Keybinder

MORPH_MS = ws.CFG["add_remove_ms"]     # add / remove animation length


def parse_shortcut(name):
    """'<Alt>w' -> (key name, the modifier that has to stay held)."""
    keyval, mods = Gtk.accelerator_parse(ws.CFG[name])
    held_mod = 0
    for bit, real in ((Gdk.ModifierType.MOD1_MASK, Gdk.ModifierType.MOD1_MASK),
                      (Gdk.ModifierType.SUPER_MASK, Gdk.ModifierType.MOD4_MASK),
                      (Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.CONTROL_MASK)):
        if mods & bit:
            held_mod |= real
    if not keyval or not held_mod or mods & Gdk.ModifierType.SHIFT_MASK:
        print("bad shortcut in settings, using the default:", ws.CFG[name], file=sys.stderr)
        ws.CFG[name] = {"apps": "<Alt>Tab", "workspaces": "<Alt>w"}[name]
        return parse_shortcut(name)
    return Gdk.keyval_name(keyval), held_mod


class Held:
    """What both Alt-held carousels share: instant open and instant close."""

    def __init__(self, geo, items, start, on_close):
        super().__init__(geo, items)
        self.disconnect_by_func(Gtk.main_quit)         # closing must not stop the helper
        self.on_close = on_close
        self.busy = False                              # True while the cards are being changed
        self.size = None
        self.morph = None                              # running add / remove animation
        self.rot = self.target = -start * self.step    # previous window already in front
        self.shown = 1.0                               # no opening animation
        self.set_opacity(1.0)
        self.fit_to_cards()

    def fit_to_cards(self):
        """A fullscreen window makes panels, docks and compositor effects switch off,
        so only cover the middle of the screen, where the cards are."""
        x, y, w, h = self.ring_area()
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.geo.width, x + w), min(self.geo.height, y + h)
        if self.size:                                  # while open it only grows: no jumping
            x0, y0 = min(x0, self.size[0]), min(y0, self.size[1])
            x1, y1 = max(x1, self.size[2]), max(y1, self.size[3])
        self.size = (x0, y0, x1, y1)
        w, h = x1 - x0, y1 - y0
        self.origin = (x0, y0)
        self.unfullscreen()
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_keep_above(True)
        self.set_resizable(False)
        self.set_size_request(w, h)
        self.move(self.geo.x + x0, self.geo.y + y0)

    def swap_cards(self, items, start, source, gone):
        """Put new cards into the open carousel and animate the change.
        source[i] = the old index of new card i (None if it is new); gone = removed card."""
        old = [(j * self.step + self.rot, it["face"]) for j, it in enumerate(self.items)]
        before = (self.cw, self.ch, self.D, self.R)
        self.set_items(items)
        running = self.morph is not None
        self.morph = dict(t0=GLib.get_monotonic_time(), old=old, before=before,
                          source=source, gone=gone)
        if not running:
            self.add_tick_callback(self.morph_tick)
        self.rot = self.target = -start * self.step
        self.vel = 0.0
        self.fit_to_cards()
        self.queue_draw()

    def morph_tick(self, _w, _clock):
        self.queue_draw()
        if GLib.get_monotonic_time() - self.morph["t0"] >= MORPH_MS * 1000:
            self.morph = None
            return False
        return True

    def scene(self, spin, R):
        m = self.morph
        if m is None:
            return super().scene(spin, R)
        t = min(1.0, (GLib.get_monotonic_time() - m["t0"]) / (MORPH_MS * 1000.0))
        p = 1 - (1 - t) ** 3                           # quick start, soft landing
        pop = 1 + 2.7 * (t - 1) ** 3 + 1.7 * (t - 1) ** 2      # slight overshoot
        cw, ch, D, R0 = m["before"]
        size = (cw + (self.cw - cw) * p, ch + (self.ch - ch) * p, D + (self.D - D) * p)
        radius = R0 + (self.R - R0) * p
        cards = []
        for i, it in enumerate(self.items):
            angle, j = i * self.step + spin, m["source"][i]
            if j is None:                              # new card pops in
                cards.append((angle, it["face"], i, radius, 0.2 + 0.8 * pop, p, size))
            else:                                      # the others glide the short way round
                start = m["old"][j][0]
                turn = (angle - start + math.pi) % (2 * math.pi) - math.pi
                cards.append((start + turn * p, it["face"], i, radius, 1.0, 1.0, size))
        if m["gone"] is not None:                      # removed card shrinks and fades
            angle, face = m["old"][m["gone"]]
            cards.append((angle, face, None, radius, 1 - 0.8 * p, 1 - p, size))
        return cards

    def on_draw(self, widget, cr):                     # cards are laid out in screen positions
        cr.translate(-self.origin[0], -self.origin[1])
        return super().on_draw(widget, cr)

    def queue_draw_area(self, *_area):
        self.queue_draw()

    def close(self):                                   # gone at once, no fade
        if not self.closing:
            self.closing = True
            self.hide()
            self.on_close()
            GLib.idle_add(self.destroy)


class WorkspaceRing(Held, ws.Ring):
    """One card per workspace."""

    def __init__(self, geo, items, start, on_close, on_edit, on_go, key):
        super().__init__(geo, items, start, on_close)
        self.on_edit, self.on_go, self.key = on_edit, on_go, key.lower()

    def on_key(self, w, e):                            # W again moves on, Shift+W goes back
        typed = (Gdk.keyval_name(e.keyval) or "")
        digit = typed[3:] if typed.startswith("KP_") else typed
        if not self.closing and not self.busy:
            if len(digit) == 1 and digit in "123456789":   # straight to that workspace
                if int(digit) <= len(self.items):
                    self.on_go(int(digit) - 1, False)
                return True
            if typed.lower() == "m" and self.key != "m":    # take the window along
                self.on_go((self.cur + self.selected(self.target)) % len(self.items), True)
                return True
        if typed.lower() == self.key:
            self.step_by(-1 if e.state & Gdk.ModifierType.SHIFT_MASK else 1)
            return True
        name = Gdk.keyval_name(e.keyval) or ""
        if name in ("plus", "equal", "KP_Add", "minus", "underscore", "KP_Subtract"):
            if not self.closing:
                self.on_edit(name in ("plus", "equal", "KP_Add"), self.selected(self.target))
            return True
        return super().on_key(w, e)


class AppRing(Held, ws.Ring):
    """Same carousel, but each card holds one window, kept in its own shape."""

    def __init__(self, geo, items, start, on_close, on_kill):
        super().__init__(geo, items, start, on_close)
        self.on_kill = on_kill

    def on_key(self, w, e):
        typed = Gdk.keyval_name(e.keyval) or ""
        key = parse_shortcut("apps")[0]
        if key != "Tab" and typed.lower() == key.lower():   # shortcut changed in settings
            self.step_by(-1 if e.state & Gdk.ModifierType.SHIFT_MASK else 1)
            return True
        if typed in ("x", "X"):
            if not self.closing:
                self.on_kill(self.selected(self.target))
            return True
        return super().on_key(w, e)

    def make_face(self, pb):
        fw, fh = ws.CARD_W, self.face_h
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, fw, fh)
        cr = cairo.Context(surf)
        small = pb is None or (pb.get_width() <= 128 and pb.get_height() <= 128)   # an app icon
        w, h = (fw, fh) if pb is None else (pb.get_width(), pb.get_height())
        s = min(fw / w, fh / h, 2.0)                   # whole window, never cropped or stretched
        cw, ch = (fw, fh) if small else (w * s, h * s) # the card takes the window's own shape
        ws.rrect(cr, (fw - cw) / 2, (fh - ch) / 2, cw, ch, 26)
        cr.clip()
        if small:
            cr.set_source_rgb(0.07, 0.07, 0.09)
            cr.paint()
        if pb is not None:
            cr.translate((fw - w * s) / 2, (fh - h * s) / 2)
            cr.scale(s, s)
            Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
            cr.paint()
        cr.reset_clip()
        cr.identity_matrix()                           # thin edge: stands out from the window behind
        ws.rrect(cr, (fw - cw) / 2 + 2, (fh - ch) / 2 + 2, cw - 4, ch - 4, 24)
        cr.set_source_rgba(1, 1, 1, 0.9)
        cr.set_line_width(4)
        cr.stroke()
        return surf


def app_items(wins):
    """One card per window, most recently used first. Also says if you are in the first."""
    act = int(ws.active_window() or "0", 16)
    stack = [int(x, 16) for x in re.findall(r"0x[0-9a-fA-F]+",
                                            ws.sh("xprop", "-root", "_NET_CLIENT_LIST_STACKING"))]

    def rank(w):
        n = int(w["wid"], 16)
        return (n != act, -stack.index(n) if n in stack else 1)

    wins = sorted(wins, key=rank)
    items = []
    for w in wins:
        pb = None
        if int(w["wid"], 16) != act:                   # saved snapshot: instant
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file(ws.cpath(w["wid"]))
            except Exception:
                pass
        if pb is None:                                 # current window, or no snapshot yet
            pb = ws.capture(w["wid"], keep=True)
        if pb is None:
            try:
                pb = Gtk.IconTheme.get_default().load_icon(ws.icon_name(w["cls"]), 96, 0)
            except Exception:
                pass
        try:
            icon = Gtk.IconTheme.get_default().load_icon(
                ws.icon_name(w["cls"]), 16, Gtk.IconLookupFlags.FORCE_SIZE)
        except Exception:
            icon = None
        items.append(dict(pb=pb, icon=icon, wid=w["wid"], title=w["title"], cmd=["wmctrl", "-ia", w["wid"]]))
    return items, int(wins[0]["wid"], 16) == act


def held(mod):
    """Ask the X server directly, so a very quick release is never missed."""
    pointer = Gdk.Display.get_default().get_default_seat().get_pointer()
    mask = Gdk.get_default_root_window().get_device_position(pointer)[3]
    return (mask & mod) == mod


class Switcher:
    def __init__(self):
        self.ring, self.grabbed = None, False
        self.view = None                               # the Alt+Shift+W overview, when open
        self.mod, self.window = 0, None
        self.keys = {kind: parse_shortcut(kind if kind == "apps" else "workspaces")
                     for kind in ("apps", "spaces")}
        self.screen = Gdk.Screen.get_default()
        self.now, self.last = self.screen.get_current_desktop(), None
        GLib.timeout_add(200, self.watch)

    def watch(self):
        """Remember which workspace you came from, so a quick tap can go back."""
        cur = self.screen.get_current_desktop()
        if cur != self.now and not (self.ring and self.ring.busy):
            self.last, self.now = self.now, cur
        return True

    def go(self, d, take_window):
        """Jump to workspace d, taking the window you were in if asked."""
        self.ring.close()
        if take_window and self.window:
            ws.sh("wmctrl", "-ir", self.window, "-t", str(d))
        ws.sh("wmctrl", "-s", str(d))
        if take_window and self.window:
            subprocess.Popen(["wmctrl", "-ia", self.window])

    def overview(self):
        """Alt+Shift+W: open it, or close it if it is already open."""
        if self.view:
            self.view.close()
        elif not self.ring:
            self.view = ws.open_overview()
            self.view.disconnect_by_func(Gtk.main_quit)    # keep the helper running
            self.view.connect("destroy", self.overview_gone)
        return True                                    # keep listening for the signal

    def overview_gone(self, _w):
        self.view = None

    def press(self, _key, direction):
        if self.view:
            return
        if self.ring:                                  # already open: move on
            self.ring.step_by(direction[1])
            return
        kind, direction = direction
        self.mod = mod = self.keys[kind][1]
        spaces, names, cur = ws.get_data()
        if not spaces:
            return
        if kind == "apps":
            if not spaces[cur]:
                return
            items, in_first = app_items(spaces[cur])
            start = (direction if in_first or direction < 0 else 0) % len(items)
            if not held(mod):                          # quick tap: switch without drawing
                subprocess.Popen(items[start]["cmd"])
                return
        else:
            self.watch()
            back = self.last                           # the one you came from, else the next
            if back is None or back == cur or back >= len(spaces):
                back = (cur + 1) % len(spaces)
            start = (back - cur) % len(spaces)
            active = ws.active_window()
            known = {int(w["wid"], 16): w["wid"] for w in spaces[cur]}
            self.window = known.get(int(active, 16)) if active else None
            if not held(mod):
                subprocess.Popen(["wmctrl", "-s", str(back)])
                return
        disp = Gdk.Display.get_default()
        _s, px, py = disp.get_default_seat().get_pointer().get_position()
        geo = disp.get_monitor_at_point(px, py).get_geometry()
        if kind == "apps":
            self.show_apps(geo, items, start)
        else:
            items = ws.ring_items(geo, spaces, names, cur)
            self.show_spaces(geo, items, start, cur)

    def show_apps(self, geo, items, start):
        self.show_ring(AppRing(geo, items, start, self.closed, self.kill))

    def show_spaces(self, geo, items, start, cur):
        ring = WorkspaceRing(geo, items, start, self.closed, self.edit, self.go,
                             self.keys["spaces"][0])
        ring.cur = cur                                 # card 0 is this workspace
        self.show_ring(ring)

    def edit(self, add, i):
        """+ adds a workspace, - removes the one in front. The carousel stays open."""
        ring = self.ring
        spaces, names, cur = ws.get_data()
        n = len(spaces)
        if ring.busy or (add and n >= ws.MAX_DESKTOPS) or (not add and n < 2):
            return
        ring.busy = True
        keep = {(ring.cur + j) % len(ring.items): it["pb"] for j, it in enumerate(ring.items)}
        if add:
            ws.set_names(names + [f"Workspace {n + 1}"])
            ws.set_count(n + 1)
            front = n
        else:
            k = (ring.cur + i) % n
            front = max(k - 1, 0)
            for d, wins in enumerate(spaces):          # windows move before the count shrinks
                new = front if d == k else d - 1
                if d >= k and new != d:
                    for win in wins:
                        ws.sh("wmctrl", "-ir", win["wid"], "-t", str(new))
            names.pop(k)
            ws.set_names(names)
            ws.set_count(n - 1)
            cur = cur - 1 if cur > k else (front if cur == k else cur)
            ws.sh("wmctrl", "-s", str(cur))
            keep = {d if d < k else d - 1: pb for d, pb in keep.items() if d != k}
            keep.pop(front, None)                      # it gained windows: draw it again

        def update():                                  # the old cards stay up until this
            if not ring.closing:
                spaces, names, now = ws.get_data()
                items = ws.ring_items(ring.geo, spaces, names, now, keep)
                source = []
                for m in range(len(items)):            # which old card is each new one?
                    d = (now + m) % len(items)
                    if add:
                        was = d if d < n else None
                    else:
                        was = d if d < k else d + 1
                    source.append(None if was is None else (was - ring.cur) % n)
                ring.cur = now
                ring.swap_cards(items, (front - now) % len(items), source, None if add else i)
                ring.busy = False
                self.now, self.last = now, None        # numbers changed: forget the old one
            return False

        GLib.timeout_add(120, update)

    def kill(self, i):
        """Close the window in front and keep the carousel open with the others."""
        items = list(self.ring.items)
        subprocess.Popen(["wmctrl", "-ic", items.pop(i)["wid"]])
        if not items:
            self.ring.close()
            return
        source = [j for j in range(len(items) + 1) if j != i]
        self.ring.swap_cards(items, i % len(items), source, i)

    def show_ring(self, ring):
        self.ring = ring
        self.ring.show_all()
        self.ring.present_with_time(Keybinder.get_current_event_time())
        self.grabbed = False
        GLib.timeout_add(15, self.poll, self.ring)

    def poll(self, ring):
        if ring.closing:
            return False
        if ring.busy:                                  # finish the change before acting on Alt
            return True
        if not held(self.mod):                         # key released: open the front card
            ring.enter(ring.selected(ring.target))
            return False
        if not self.grabbed and ring.get_window():     # keys and Alt+click reach us
            seat = ring.get_display().get_default_seat()
            self.grabbed = seat.grab(ring.get_window(), Gdk.SeatCapabilities.ALL, True,
                                     None, None, None) == Gdk.GrabStatus.SUCCESS
        return True

    def closed(self):
        Gdk.Display.get_default().get_default_seat().ungrab()
        self.ring = None


def main():
    lock = open(os.path.join(ws.CACHE, "apps.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return                                         # already running
    log = open(os.path.join(ws.CACHE, "apps.log"), "w", buffering=1)
    os.dup2(log.fileno(), 2)
    sys.stderr = log

    Keybinder.init()
    switcher = Switcher()
    GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGUSR2, switcher.overview)
    pending = {ws.CFG["apps"]: ("apps", 1), ws.CFG["workspaces"]: ("spaces", 1)}
    if switcher.keys["apps"][0] == "Tab":              # ISO_Left_Tab = Tab with Shift
        pending[ws.CFG["apps"].replace("Tab", "ISO_Left_Tab")] = ("apps", -1)

    def bind():                                        # retry until the old shortcut lets go
        for key, direction in list(pending.items()):
            if Keybinder.bind(key, switcher.press, direction):
                del pending[key]
            else:
                print("could not grab", key, file=sys.stderr)
        return bool(pending)

    if bind():
        GLib.timeout_add(2000, bind)
    Gtk.main()


if __name__ == "__main__":
    main()
