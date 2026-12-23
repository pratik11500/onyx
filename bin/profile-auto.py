#!/usr/bin/env python3
import os, json, math, cairo, gi
gi.require_version('Atspi', '2.0')
from gi.repository import Atspi, GLib
from Xlib import display, X, Xatom

d = display.Display()
atom = d.intern_atom
root = d.screen().root
BROWSERS = {"Helium": "net.imput.helium", "Chromium": "chromium", "Google Chrome": "google-chrome",
            "Brave Browser": "BraveSoftware/Brave-Browser"}
owner = {}  # profile name -> (browser, settings folder)
known, done = {}, {}

def get(w, name):
    p = w.get_full_property(atom(name), X.AnyPropertyType)
    return p.value if p else None

def browser_titles():
    out = []
    desk = Atspi.get_desktop(0)
    for i in range(desk.get_child_count()):
        try:
            app = desk.get_child_at_index(i)
            kind = app.get_name()
            if kind not in BROWSERS:
                continue
            for j in range(app.get_child_count()):
                w = app.get_child_at_index(j)
                w.clear_cache()
                t = w.get_name() or ""
                out.append(t)
                if " – " in t:
                    owner[t.rpartition(" – ")[2]] = (kind, os.path.expanduser("~/.config/" + BROWSERS[kind]))
        except Exception:
            pass
    return out

def badge(orig, name):
    w, h = orig[0], orig[1]
    r = w * 0.34
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    c = cairo.Context(s)
    c.arc(w - r, h - r, r, 0, 2 * math.pi)
    c.set_source_rgb(1, 1, 1)
    c.fill()
    c.arc(w - r, h - r, r - 1.5, 0, 2 * math.pi)
    c.clip()
    base = owner[name][1]
    info = json.load(open(base + "/Local State"))["profile"]["info_cache"]
    folder = next((k for k, v in info.items() if v.get("name") == name), "Default")
    pic = os.path.expanduser("~/Pictures/" + name + ".png")
    if not os.path.exists(pic):
        pic = os.path.expanduser("~/.cache/profile-avatars/" + name + ".png")
    if not os.path.exists(pic):
        pic = os.path.join(base, folder, "Google Profile Picture.png")
    if os.path.exists(pic):
        img = cairo.ImageSurface.create_from_png(pic)
        c.translate(w - 2*r, h - 2*r)
        c.scale(2*r / img.get_width(), 2*r / img.get_height())
        c.set_source_surface(img, 0, 0)
        c.paint()
    else:
        c.set_source_rgb(.45, .35, .8)
        c.paint()
        c.set_source_rgb(1, 1, 1)
        c.select_font_face("Sans", 0, 1)
        c.set_font_size(r * 1.3)
        e = c.text_extents(name[:1].upper())
        c.move_to(w - r - e[2]/2 - e[0], h - r - e[3]/2 - e[1])
        c.show_text(name[:1].upper())
    s.flush()
    raw, out = bytes(s.get_data()), list(orig)
    for i in range(w * h):
        b, g, red, a = raw[i*4:i*4+4]
        if a > 127:
            out[i+2] = 0xff000000 | (red*255//a) << 16 | (g*255//a) << 8 | (b*255//a)
    return out

waiting = {}

def grab_avatar(i, win, title, name):
    path = os.path.expanduser("~/.cache/profile-avatars/" + name + ".png")
    active = get(root, "_NET_ACTIVE_WINDOW")
    # the toolbar position below was measured on Helium only
    if os.path.exists(path) or owner.get(name, ("",))[0] != "Helium":
        return
    if active is None or active[0] != i:
        waiting.pop(i, None)
        return
    waiting[i] = waiting.get(i, 0) + 1
    if waiting[i] < 2:
        return
    import subprocess, gi
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk
    out = subprocess.run(["xdotool", "getwindowgeometry", "--shell", str(i)], capture_output=True, text=True).stdout
    g = dict(line.split("=") for line in out.split())
    x, y = int(g["X"]) + int(g["WIDTH"]) - 59, int(g["Y"]) + 39
    pix = Gdk.pixbuf_get_from_window(Gdk.get_default_root_window(), x, y, 18, 18)
    if pix:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        pix.savev(path, "png", [], [])
        done.pop(i, None)
        print("Saved picture for", name, flush=True)

def tick():
    try:
        titles = browser_titles()
        for i in get(root, "_NET_CLIENT_LIST"):
            try:
                win = d.create_resource_object("window", i)
                raw = get(win, "_NET_WM_NAME")
                title = bytes(raw).decode("utf-8", "ignore") if raw else ""
                names = {t.rpartition(" – ")[2] for t in titles
                         if " – " in t and title in (t, t.rpartition(" – ")[0])}
                if len(names) == 1:
                    known[i] = names.pop()
                if i not in known:
                    continue
                grab_avatar(i, win, title, known[i])
                icon = list(get(win, "_NET_WM_ICON") or [])
                if done.get(i) == (known[i], icon):
                    continue
                orig = get(win, "_PROFILE_ORIG")
                if orig is None:
                    sizes, p = [], 0
                    while p + 2 < len(icon):
                        n = 2 + icon[p] * icon[p+1]
                        sizes.append(icon[p:p+n])
                        p += n
                    orig = min(sizes, key=lambda s: abs(s[0] - 48))
                    win.change_property(atom("_PROFILE_ORIG"), Xatom.CARDINAL, 32, orig)
                new = badge(list(orig), known[i])
                win.change_property(atom("_NET_WM_ICON"), Xatom.CARDINAL, 32, new)
                done[i] = (known[i], new)
            except Exception as e:
                print(e, flush=True)
        d.sync()
    except Exception as e:
        print(e, flush=True)
    return True

GLib.timeout_add(2000, tick)
GLib.MainLoop().run()
