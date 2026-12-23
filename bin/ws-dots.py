#!/usr/bin/env python3
import math, subprocess
import gi
gi.require_version("Gtk", "3.0"); gi.require_version("Gdk", "3.0"); gi.require_version("Wnck", "3.0")
from gi.repository import Gtk, Gdk, GLib, Wnck

BAR, STEP, TOP = 28, 18, 2
FAINT = 0
screen = Wnck.Screen.get_default()
screen.force_update()

def workarea_y():
    out = subprocess.run(["xprop", "-root", "_NET_WORKAREA"], capture_output=True, text=True).stdout
    return int(out.split("=")[1].split(",")[1])

win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
win.set_title("ws-dots")
win.set_type_hint(Gdk.WindowTypeHint.DOCK)
win.set_decorated(False)
win.set_accept_focus(False)
win.set_skip_taskbar_hint(True)
win.set_keep_above(True)
win.stick()
win.set_app_paintable(True)
visual = win.get_screen().get_rgba_visual()
if visual:
    win.set_visual(visual)

state = {"pos": None, "used": set(), "now": 0, "count": 0, "y": None}

def pill(c, cx, cy, w, h):
    r = w / 2
    c.new_sub_path()
    c.arc(cx, cy - h / 2 + r, r, math.pi, 2 * math.pi)
    c.arc(cx, cy + h / 2 - r, r, 0, math.pi)
    c.close_path()
    c.fill()

def draw(_, c):
    c.set_operator(0); c.paint(); c.set_operator(2)
    for i in range(state["count"]):
        if i != state["now"]:
            c.set_source_rgba(1, 1, 1, FAINT)
            pill(c, BAR / 2, i * STEP + STEP / 2, 6, 6)
    if state["pos"] is not None:
        stretch = min(abs(state["now"] - state["pos"]) * 12, 10)
        c.set_source_rgb(1, 1, 1)
        pill(c, BAR / 2, state["pos"] * STEP + STEP / 2, 7, 13 + stretch)

def check():
    spaces = screen.get_workspaces()
    active = screen.get_active_workspace()
    if not spaces or not active:
        return True
    used = {w.get_workspace().get_number() for w in screen.get_windows()
            if w.get_workspace() and not w.is_skip_tasklist() and not w.is_pinned()}
    now, count, y = active.get_number(), len(spaces), workarea_y() + TOP
    if state["pos"] is None:
        state["pos"] = now
    if (count, y) != (state["count"], state["y"]):
        win.set_size_request(BAR, count * STEP)
        win.resize(BAR, count * STEP)
        win.move(0, y)
    state.update(used=used, now=now, count=count, y=y)
    front = screen.get_active_window()
    win.set_visible(not (front and front.is_fullscreen()))
    win.queue_draw()
    return True

def animate():
    if state["pos"] is not None and state["pos"] != state["now"]:
        gap = state["now"] - state["pos"]
        state["pos"] = state["now"] if abs(gap) < 0.02 else state["pos"] + gap * 0.28
        win.queue_draw()
    return True

def go(i):
    spaces = screen.get_workspaces()
    if 0 <= i < len(spaces):
        spaces[i].activate(Gtk.get_current_event_time())

def scroll(_, e):
    if e.direction == Gdk.ScrollDirection.UP:
        go(state["now"] - 1)
    elif e.direction == Gdk.ScrollDirection.DOWN:
        go(state["now"] + 1)

win.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.SCROLL_MASK)
win.connect("draw", draw)
win.connect("button-press-event", lambda w, e: go(int(e.y // STEP)))
win.connect("scroll-event", scroll)
win.show_all()
check()
GLib.timeout_add(150, check)
GLib.timeout_add(16, animate)
Gtk.main()
