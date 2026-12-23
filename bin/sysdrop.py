#!/usr/bin/env python3
"""DISK / RAM dropdown for the XFCE panel (genmon plugin).
  sysdrop.py scan             -> refresh the disk breakdown
  sysdrop.py disk|ram         -> open or close the dropdown
"""
import os, sys, math, time, signal

SELF = os.path.abspath(__file__)
RUN = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
PID, CLOSED = f"{RUN}/sysdrop.pid", f"{RUN}/sysdrop.closed"
GB = 1024 ** 3

def size(b):
    if b >= GB: return f"{b / GB:.1f} GB"
    return f"{b / 1024**2:.0f} MB"

def ram():
    m = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, v = line.split(":")
            m[k] = int(v.split()[0]) * 1024
    used = m["MemTotal"] - m["MemAvailable"]
    return dict(used=used, total=m["MemTotal"], free=m["MemAvailable"],
                pct=used * 100 / m["MemTotal"],
                cache=m["Cached"] + m["Buffers"] + m.get("SReclaimable", 0),
                swap=m["SwapTotal"] - m["SwapFree"], swaptotal=m["SwapTotal"])

def apps():
    total = {}
    for p in os.listdir("/proc"):
        if not p.isdigit(): continue
        try:
            with open(f"/proc/{p}/status") as f:
                d = dict(l.split(":", 1) for l in f if ":" in l)
            name = d["Name"].strip()
            total[name] = total.get(name, 0) + int(d["VmRSS"].split()[0]) * 1024
        except (OSError, KeyError):
            pass
    return sorted(total.items(), key=lambda x: -x[1])[:5]

def disk(path):
    s = os.statvfs(path)
    used = (s.f_blocks - s.f_bfree) * s.f_frsize
    free = s.f_bavail * s.f_frsize
    return dict(used=used, free=free, total=s.f_blocks * s.f_frsize,
                pct=used * 100 / max(used + free, 1))

CACHE = os.path.expanduser("~/.cache/sysdrop.scan")

def scan():
    import json, subprocess
    from concurrent.futures import ThreadPoolExecutor, as_completed
    def out(*cmd):
        return subprocess.run(cmd, capture_output=True, text=True).stdout
    def du(paths):
        paths = [p for p in map(os.path.expanduser, paths) if os.path.isdir(p)]
        if not paths: return 0
        return sum(int(l.split()[0]) * 1024 for l in out("du", "-skx", *paths).splitlines())
    def save(rows):
        with open(CACHE + ".tmp", "w") as f: json.dump(rows, f)
        os.replace(CACHE + ".tmp", CACHE)

    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    pk = [l.split() for l in out("dpkg-query", "-W", "-f=${Installed-Size} ${Package}\n").splitlines()]
    pk = sorted((int(p[0]) * 1024, p[1]) for p in pk if len(p) == 2)[::-1][:3]
    packages = [("Package: " + n, v) for v, n in pk]
    folders = {"System and apps": ["/usr", "/opt"], "Flatpak": ["/var/lib/flatpak"],
               "Downloads": ["~/Downloads"], "App cache": ["~/.cache"],
               "Personal files": ["~/Documents", "~/Pictures", "~/Videos", "~/Music", "~/Desktop"]}
    first = not os.path.exists(CACHE)  # later scans keep the old numbers until done
    if first: save([("Still counting folders...", 0)] + packages)
    done = []
    with ThreadPoolExecutor(3) as pool:
        jobs = {pool.submit(du, p): n for n, p in folders.items()}
        for job in as_completed(jobs):
            done.append((jobs[job], job.result()))
            if first: save([("Still counting folders...", 0)] + done + packages)
    done.append(("Everything else", max(disk("/")["used"] - sum(v for _, v in done), 0)))
    save(sorted(done, key=lambda r: -r[1]) + packages)

def drives():
    import json, subprocess
    mark = f"{RUN}/sysdrop.started"
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    if not os.path.exists(mark) or time.time() - os.path.getmtime(mark) > (1800 if os.path.exists(CACHE) else 120):
        open(mark, "w").close()
        subprocess.Popen(["nice", sys.executable, SELF, "scan"], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with open(CACHE) as f: rows = json.load(f)
    except (OSError, ValueError):
        rows = [["Scanning, please wait...", 0]]
    return (rows + [["", 0]] * 9)[:9]

def toggle(kind):
    """Close any open dropdown. Exit if this click was meant to close it."""
    try:
        pid, old = open(PID).read().split()
        with open(f"/proc/{pid}/cmdline") as f:
            if "sysdrop" not in f.read(): raise OSError
        os.kill(int(pid), signal.SIGTERM)
        os.remove(PID)
        if old == kind: sys.exit()
    except (OSError, ValueError):
        pass
    try:
        old, t = open(CLOSED).read().split()
        if old == kind and time.time() - float(t) < 0.4: sys.exit()
    except (OSError, ValueError):
        pass
    import subprocess  # close the volume, calendar and power popups
    subprocess.run(["pkill", "-f", "[.]local/bin/(popup|power-menu)[.]py"])
    with open(PID, "w") as f: f.write(f"{os.getpid()} {kind}")

def anchor(kind, px, geo, bottom):
    """Centre of the visible panel text that was clicked, read from the screen."""
    from gi.repository import Gdk
    x0 = max(geo.x, px - 600)
    w, h = min(geo.x + geo.width, px + 600) - x0, bottom - geo.y
    if h <= 0: return px
    img = Gdk.pixbuf_get_from_window(Gdk.get_default_root_window(), x0, geo.y, w, h)
    if img is None: return px
    data, step, n = img.get_pixels(), img.get_rowstride(), img.get_n_channels()
    groups = []
    for x in range(w):
        if any(data[y * step + x * n + 1] > 110 for y in range(img.get_height())):
            if groups and x0 + x - groups[-1][1] <= 28: groups[-1][1] = x0 + x
            else: groups.append([x0 + x, x0 + x])
    groups = [g for g in groups if g[1] - g[0] > 30]
    hit = [g for g in groups if g[0] - 8 <= px <= g[1] + 8]
    if not hit:  # clicked the blank gap: DISK text is on its left, RAM on its right
        side = [g for g in groups if (g[1] < px if kind == "disk" else g[0] > px)]
        hit = side[-1:] if kind == "disk" else side[:1]
    return (hit[0][0] + hit[0][1]) // 2 if hit else px

def show(kind):
    toggle(kind)
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk, Gdk, GLib
    import cairo

    W = 320
    WHITE, DIM, TRACK = (.87, .87, .9), (.55, .55, .6), (.16, .16, .18)

    def read():
        return (ram(), apps()) if kind == "ram" else (disk("/"), drives())

    data = read()
    H = (280 if kind == "ram" else 208) + len(data[1]) * 30
    S = 0.78
    WW = int(W * S)
    start = time.monotonic()

    def colour(p):
        if p >= 90: return (.96, .38, .40)
        if p >= 75: return (.98, .72, .30)
        return (.45, .66, 1.0) if kind == "disk" else (.45, .86, .66)

    def text(c, s, x, y, px=13, col=WHITE, bold=False, right=False):
        c.select_font_face("Ubuntu", cairo.FONT_SLANT_NORMAL,
                           cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        c.set_font_size(px)
        if right: x -= c.text_extents(s).x_advance
        c.set_source_rgb(*col)
        c.move_to(x, y)
        c.show_text(s)

    def box(c, x, y, w, h, r):
        c.new_sub_path()
        for cx, cy, a in ((x+w-r, y+r, -90), (x+w-r, y+h-r, 0),
                          (x+r, y+h-r, 90), (x+r, y+r, 180)):
            c.arc(cx, cy, r, math.radians(a), math.radians(a + 90))
        c.close_path()

    def bar(c, y, pct, grow, h=8):
        box(c, 20, y, W - 40, h, h / 2)
        c.set_source_rgb(*TRACK); c.fill()
        w = (W - 40) * min(pct, 100) / 100 * grow
        if w > 0:
            box(c, 20, y, max(w, h), h, h / 2)
            c.set_source_rgb(*colour(pct)); c.fill()

    def draw(_, c):
        t = time.monotonic() - start
        fade = 1 - (1 - min(t / .16, 1)) ** 3
        grow = 1 - (1 - min(t / .35, 1)) ** 3
        d, rows = data
        c.set_operator(cairo.OPERATOR_SOURCE)
        c.set_source_rgba(0, 0, 0, 0); c.paint()
        c.set_operator(cairo.OPERATOR_OVER)
        c.push_group()
        c.scale(S, S)
        c.translate(0, -10 * (1 - fade))
        box(c, .5, .5, W - 1, H - 1, 18)
        c.set_source_rgb(0, 0, 0); c.fill_preserve()
        c.set_source_rgb(*TRACK); c.set_line_width(1); c.stroke()

        text(c, "Memory" if kind == "ram" else "System disk", 20, 32, col=DIM)
        text(c, f"{size(d['used'])} used", 20, 68, 28, bold=True)
        text(c, f"{d['pct'] * grow:.0f}%", W - 20, 68, 18, colour(d["pct"]), True, True)
        bar(c, 84, d["pct"], grow, 10)
        second = ("Available" if kind == "ram" else "Free", size(d["free"]))
        for i, (label, val) in enumerate((second, ("Total", size(d["total"])))):
            text(c, label, 20, 118 + i * 22, col=DIM)
            text(c, val, W - 20, 118 + i * 22, right=True)
        y = 162
        if kind == "ram":
            swap = f"{size(d['swap'])} of {size(d['swaptotal'])}" if d["swaptotal"] else "Off"
            for label, val in (("Cache", size(d["cache"])), ("Swap", swap)):
                text(c, label, 20, y, col=DIM)
                text(c, val, W - 20, y, right=True)
                y += 22
        y += 18
        text(c, "Top apps" if kind == "ram" else "Space used by", 20, y, 14, bold=True)
        y += 28
        peak = max((v for _, v in rows), default=0) or 1
        for name, v in rows:
            if name:
                text(c, name[:28], 20, y)
                if v: text(c, size(v), W - 20, y, col=DIM, right=True)
                bar(c, y + 6, v * 70 / peak, grow, 3)
            y += 30
        c.pop_group_to_source()
        c.paint_with_alpha(fade)

    def close(*_):
        with open(CLOSED, "w") as f: f.write(f"{kind} {time.time()}")
        try:
            if open(PID).read().split()[0] == str(os.getpid()): os.remove(PID)
        except (OSError, IndexError):
            pass
        Gtk.main_quit()

    win = Gtk.Window(title="sysdrop")
    win.set_decorated(False)
    win.set_resizable(False)
    win.set_keep_above(True)
    win.set_skip_taskbar_hint(True)
    win.set_skip_pager_hint(True)
    win.set_type_hint(Gdk.WindowTypeHint.UTILITY)
    win.set_app_paintable(True)
    visual = win.get_screen().get_rgba_visual()
    if visual: win.set_visual(visual)

    area = Gtk.DrawingArea()
    area.set_size_request(WW, int(H * S))
    area.connect("draw", draw)
    win.add(area)

    display = Gdk.Display.get_default()
    _, px, py = display.get_default_seat().get_pointer().get_position()
    wa = display.get_monitor_at_point(px, py).get_workarea()
    x = max(wa.x + 6, min(anchor(kind, px, display.get_monitor_at_point(px, py).get_geometry(), wa.y) - WW // 2, wa.x + wa.width - WW - 6))
    win.move(x, wa.y + 6)

    def tick(*_):
        area.queue_draw()
        return time.monotonic() - start < .4

    def refresh():
        nonlocal data
        new = read()
        data = (new[0], new[1][:len(data[1])])
        area.queue_draw()
        return True

    win.connect("focus-out-event", close)
    win.connect("key-press-event",
                lambda _, e: close() if e.keyval == Gdk.KEY_Escape else None)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, close)
    area.add_tick_callback(tick)
    GLib.timeout_add(1000, refresh)
    win.show_all()
    win.present_with_time(Gtk.get_current_event_time())
    Gtk.main()

if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["scan"]: scan()
    elif a in (["disk"], ["ram"]): show(a[0])
    else: print(__doc__)
