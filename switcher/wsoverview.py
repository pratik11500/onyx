#!/usr/bin/env python3
"""
wsoverview - Windows-style Task View for Xfce

  wsoverview show     open / close the overview (bind this to a key)
  wsoverview ring     open / close the window ring (bind this to Alt+W)
  wsoverview daemon   background helper that snapshots windows (autostart)
  wsoverview warmup   capture previews for windows on other desktops (one-time)

If something misbehaves, errors are written to ~/.cache/wsoverview/error.log
"""
import os, sys, re, math, time, subprocess, fcntl, signal, configparser
import cairo  # noqa: F401  (needed so GTK draw handlers get a cairo context)
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gtk, Gdk, GdkX11, GdkPixbuf, GLib, Pango, PangoCairo

CACHE = os.path.expanduser("~/.cache/wsoverview")
os.makedirs(CACHE, exist_ok=True)
TITLE = "wsoverview"

# Your choices live here. After changing them, run  bash install.sh  again.
SETTINGS_FILE = os.path.expanduser("~/.config/wsoverview/settings.ini")


def load_settings():
    cfg = dict(apps="<Alt>Tab", workspaces="<Alt>w", overview="<Alt><Shift>w",
               theme="black", spin_speed=28.0, add_remove_ms=280.0, open_ms=170.0,
               card_size=1.0, tilt=0.30)
    limits = dict(spin_speed=(4, 60), add_remove_ms=(1, 2000), open_ms=(1, 2000),
                  card_size=(0.5, 1.4), tilt=(0.0, 0.8))
    ini = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    try:
        ini.read(SETTINGS_FILE)
    except (configparser.Error, UnicodeError) as err:
        print("settings file ignored:", err, file=sys.stderr)
    for section in ini.sections():
        for key, value in ini.items(section):
            if key not in cfg or not value:
                continue
            if key in limits:
                try:
                    cfg[key] = min(limits[key][1], max(limits[key][0], float(value)))
                except ValueError:
                    pass
            else:
                cfg[key] = value
    return cfg


CFG = load_settings()
SNAP_W, SNAP_H = 800, 500      # max size of stored window snapshots
LIVE_W, LIVE_H = 1920, 1200    # max size of live captures kept in memory
BG_BLUR = 20                   # higher = blurrier (and less clear) background
THEME = CFG["theme"]           # "black" = pure #000 boxes, "frost" = bright frosted glass
BG_FROST = 0.38                # frost theme: white veil over the blurred background (0-1)
BG_DARK = 0.45                 # black theme: dark veil over the blurred background (0-1)
IGNORE = ("xfce4-panel", "xfdesktop", "wsoverview")
MAX_DESKTOPS = 20
ZOOM = 0.06                    # how much the overview grows while opening (0 = fade only)
OPEN_MS, CLOSE_MS = int(CFG["open_ms"]), 110
AUTO_WARMUP = True             # briefly visit desktops whose windows have no preview yet
INTERP = GdkPixbuf.InterpType.BILINEAR
GLIDE_MS = 180                 # selection highlight gliding between desktops
SWAP_MS = 180                  # window grid + background cross-fade

THEMES = {
    "frost": dict(
        box="rgba(255,255,255,0.74)", boxh="rgba(255,255,255,0.96)", line="rgba(20,30,50,0.16)",
        txt="#17202e", sub="#475269", acc="#2f6bff", glow="rgba(47,107,255,0.22)",
        drop="rgba(47,107,255,0.30)", xcol="rgba(23,32,46,0.6)", entryf="#ffffff",
        badgebg="#17202e", badgefg="#ffffff", hnumbg="rgba(255,255,255,0.92)",
        newbg="rgba(255,255,255,0.45)", newline="rgba(20,30,50,0.35)",
        accrgb=(0.184, 0.42, 1.0), txtrgb=(0.09, 0.125, 0.18), mono=False,
        selbg="#17202e", selfg="#ffffff", selsub="#c7d0e0", hborder="#2f6bff", tint=(1, 1, 1, BG_FROST), fade=(0.05, 0.08, 0.15, 0.22),
        solid=(0.84, 0.88, 0.94), panel=(1, 1, 1, 0.92), thumb=(0.08, 0.12, 0.20, 0.10),
        dragfade=(1, 1, 1, 0.65), minirect=(0, 0, 0, 0.16), miniline=(0, 0, 0, 0.28),
        surfrect=(1, 1, 1, 0.8)),
    "black": dict(
        box="#000000", boxh="#000000", line="rgba(255,255,255,0.20)",
        txt="#ffffff", sub="#b3b3b3", acc="#ffffff", glow="rgba(255,255,255,0.22)",
        drop="rgba(255,255,255,0.20)", xcol="rgba(255,255,255,0.7)", entryf="#000000",
        badgebg="#ffffff", badgefg="#000000", hnumbg="#000000",
        newbg="#000000", newline="rgba(255,255,255,0.35)",
        accrgb=(1, 1, 1), txtrgb=(1, 1, 1), mono=True,
        selbg="#ffffff", selfg="#000000", selsub="#555555", hborder="rgba(255,255,255,0.30)", tint=(0, 0, 0, BG_DARK), fade=(0, 0, 0, 0.30),
        solid=(0.08, 0.09, 0.12), panel=(0, 0, 0, 0.94), thumb=(1, 1, 1, 0.07),
        dragfade=(0, 0, 0, 0.65), minirect=(1, 1, 1, 0.20), miniline=(1, 1, 1, 0.35),
        surfrect=(0, 0, 0, 0.8)),
}
T = THEMES.get(THEME, THEMES["black"])
TEAL = T["accrgb"]

CSS_TEMPLATE = """
window, window.background { background: none; background-color: transparent; }
.tile   { transition: all 120ms cubic-bezier(0.22, 1, 0.36, 1);
          background-image: none; background-color: @box@; border: 2px solid @line@;
          border-radius: 20px; box-shadow: none; padding: 13px; }
.tile:hover, .tile.hover { background-color: @boxh@; border-color: @acc@; }
.wtitle { color: @txt@; font-size: 13px; font-weight: bold; }
.wsub   { color: @sub@; font-size: 11px; }
.xbtn   { background-image: none; background-color: transparent; border: none;
          box-shadow: none; color: @xcol@; border-radius: 6px;
          min-width: 22px; min-height: 22px; padding: 0; }
.xbtn:hover { background-color: #d93025; color: #ffffff; }
.rail   { padding: 19px 15px; }          /* background is drawn by draw_rail */
.rhead  { color: @sub@; font-size: 11px; font-weight: bold; letter-spacing: 2px; }
.rcount { background-color: @line@; color: @txt@; border-radius: 10px; padding: 1px 9px; font-size: 11px; }
.rw     { transition: background-color 110ms ease, border-color 110ms ease; border-radius: 16px; border: 1px solid transparent; padding: 8px 6px 8px 6px; }
.rw .xbtn label { color: @xcol@; }
.rw.on .xbtn label { color: @selfg@; }
.rw .xbtn:hover label, .rw.on .xbtn:hover label { color: #ffffff; }
.rw.drop { background-color: @drop@; border-color: @acc@; }
.rw label { color: @txt@; transition: color 120ms ease; }
.rw.on label { color: @selfg@; }
.rw .rsub { color: @sub@; font-size: 11px; }
.rw.on .rsub { color: @selsub@; }
.rw .grip { color: @sub@; font-size: 14px; }
.nu     { transition: all 120ms ease; border: 1px solid @line@; border-radius: 12px; font-size: 20px; font-weight: bold; }
.rw.on .nu { background-color: @selfg@; color: @selbg@; border-color: @selfg@; }
.dname  { transition: color 120ms ease; background-image: none; background-color: transparent; color: @txt@;
          border: 1px solid transparent; border-radius: 6px; box-shadow: none;
          font-size: 14px; font-weight: bold; padding: 2px 4px; }
.rw.on .dname { color: @selfg@; }
.dname:focus { background-color: @entryf@; border-color: @acc@; }
.rw.on .dname:focus { background-color: rgba(128,128,128,0.25); border-color: @selfg@; }
.newbtn { background-image: none; background-color: @newbg@; color: @txt@;
          border: 1px dashed @newline@; border-radius: 16px; box-shadow: none; font-size: 13px; }
.newbtn:hover { background-color: @glow@; border-color: @acc@; }
.newbtn.drop  { background-color: @drop@; border-color: @acc@; border-style: solid; }
.hnum   { background-color: @hnumbg@; color: @txt@; border: 1px solid @hborder@;
          border-radius: 16px; font-size: 32px; font-weight: bold; padding: 4px 20px; }
.hnum.here { border: 2px solid @acc@; }
.htext  { color: @txt@; }
.cpill  { background-color: @box@; color: @txt@; border: 1px solid @line@;
          border-radius: 17px; padding: 6px 16px; font-size: 13px; font-weight: bold; }
"""
CSS = CSS_TEMPLATE
for _k in ("box", "boxh", "line", "txt", "sub", "acc", "glow", "drop", "xcol", "entryf",
           "hnumbg", "newbg", "newline", "selbg", "selfg", "selsub", "hborder"):
    CSS = CSS.replace("@%s@" % _k, T[_k])
CSS = CSS.encode()


# ----------------------------------------------------------------- helpers
def sh(*a):
    try:
        return subprocess.check_output(a, text=True, stderr=subprocess.DEVNULL)
    except Exception:
        return ""


def get_data():
    """Return (spaces, names, current). spaces[i] = list of window dicts."""
    spaces, names, cur = [], [], 0
    for i, line in enumerate(sh("wmctrl", "-d").splitlines()):
        p = line.split()
        spaces.append([])
        nm = " ".join(p[9:]).strip()
        names.append(nm if nm and nm != "N/A" else f"Workspace {i + 1}")
        if p[1] == "*":
            cur = int(p[0])
    for line in sh("wmctrl", "-lGx").splitlines():
        p = line.split(None, 8)
        if len(p) < 9:
            continue
        wid, d, x, y, w, h, cls, _host, title = p
        try:
            d = int(d)
        except ValueError:
            continue
        if title == TITLE or any(k in cls.lower() for k in IGNORE):
            continue
        if 0 <= d < len(spaces):
            spaces[d].append(dict(wid=wid, cls=cls, title=title,
                                  x=int(x), y=int(y), w=int(w), h=int(h)))
    return spaces, names, cur


def set_names(names):
    cmd = ["xfconf-query", "-c", "xfwm4", "-p", "/general/workspace_names", "-n", "-a"]
    for nm in names:
        cmd += ["-t", "string", "-s", nm]
    subprocess.call(cmd, stderr=subprocess.DEVNULL)


def set_count(n):
    subprocess.call(["xfconf-query", "-c", "xfwm4", "-p", "/general/workspace_count",
                     "-n", "-t", "int", "-s", str(n)], stderr=subprocess.DEVNULL)
    subprocess.call(["wmctrl", "-n", str(n)], stderr=subprocess.DEVNULL)


def wall_paths():
    """Wallpaper files from xfdesktop: ({workspace_index: path}, any_path)."""
    res, anyp = {}, None
    for line in sh("xfconf-query", "-c", "xfce4-desktop", "-lv").splitlines():
        if "last-image" not in line:
            continue
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        prop, val = parts[0], parts[1].strip()
        if not os.path.isfile(val):
            continue
        m = re.search(r"/workspace(\d+)/", prop)
        if m:
            res.setdefault(int(m.group(1)), val)
        anyp = anyp or val
    return res, anyp


def ease_out(p):
    return 1 - (1 - p) ** 3 * (1 + 0.6 * p)        # quick start, long soft landing


def rgb(spec):
    c = Gdk.RGBA()
    c.parse(spec)
    return c.red, c.green, c.blue


def rrect(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    cr.close_path()


def icon_name(cls):
    theme = Gtk.IconTheme.get_default()
    for n in [p.lower() for p in cls.split(".")][::-1]:
        if theme.has_icon(n):
            return n
    return "application-x-executable"


def smooth_up(small, W, H):
    """Enlarge in 2x steps so the result is smooth instead of blocky."""
    pb = small
    while pb.get_width() < W or pb.get_height() < H:
        pb = pb.scale_simple(min(W, pb.get_width() * 2), min(H, pb.get_height() * 2), INTERP)
    return pb


def gray(pb):
    """Single-colour theme: make the background monochrome."""
    if not T.get("mono"):
        return pb
    out = pb.copy()
    pb.saturate_and_pixelate(out, 0.0, False)
    return out


def blur(pb):
    w, h = pb.get_width(), pb.get_height()
    small = pb.scale_simple(max(2, w // BG_BLUR), max(2, h // BG_BLUR),
                            GdkPixbuf.InterpType.HYPER)
    return gray(smooth_up(small, w, h))


# --------------------------------------------------------------- snapshots
def cpath(wid):
    return os.path.join(CACHE, f"{int(wid, 16)}.png")


def capture(wid, keep=False):
    """Save a snapshot to the cache. With keep=True also return a full-size pixbuf."""
    try:
        disp = Gdk.Display.get_default()
        gw = GdkX11.X11Window.foreign_new_for_display(disp, int(wid, 16))
        if gw is None:
            return None
        w, h = gw.get_width(), gw.get_height()
        if w < 20 or h < 20:
            return None
        pb = Gdk.pixbuf_get_from_window(gw, 0, 0, w, h)
        if pb is None:
            return None
        s = min(SNAP_W / w, SNAP_H / h, 1.0)
        thumb = pb.scale_simple(max(1, int(w * s)), max(1, int(h * s)), INTERP)
        try:
            thumb.savev(cpath(wid), "png", [], [])
        except Exception:
            pass
        if not keep:
            return None
        s = min(LIVE_W / w, LIVE_H / h, 1.0)
        if s < 1.0:
            pb = pb.scale_simple(max(1, int(w * s)), max(1, int(h * s)), INTERP)
        return pb
    except Exception:
        return None


def snapshot(wins):
    for w in wins:
        capture(w["wid"])


def cleanup(spaces):
    alive = {f"{int(w['wid'], 16)}.png" for s in spaces for w in s}
    for f in os.listdir(CACHE):
        if f.endswith(".png") and f not in alive:
            try:
                os.remove(os.path.join(CACHE, f))
            except OSError:
                pass


def daemon():
    lock = open(os.path.join(CACHE, "daemon.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit(0)
    state = {"n": 0}

    def tick():
        spaces, _n, cur = get_data()
        if not spaces:
            return True
        now = time.time()
        for w in spaces[cur]:          # new windows at once, others every ~3 s
            try:
                age = now - os.path.getmtime(cpath(w["wid"]))
            except OSError:
                age = 1e9
            if age >= 3:
                capture(w["wid"])
        state["n"] += 1
        if state["n"] % 10 == 0 and any(spaces):
            cleanup(spaces)
        return True

    tick()
    GLib.timeout_add(1000, tick)
    GLib.MainLoop().run()


def active_window():
    m = re.search(r"0x[0-9a-fA-F]+", sh("xprop", "-root", "_NET_ACTIVE_WINDOW"))
    return m.group(0) if m and int(m.group(0), 16) else None


def warmup():
    """Visit desktops whose windows have no preview yet, capture them, come back."""
    spaces, _n, cur = get_data()
    missing = []
    for d, ws in enumerate(spaces):
        if d == cur:
            continue
        ws = [w for w in ws if not os.path.exists(cpath(w["wid"]))]
        if ws:
            missing.append((d, ws))
    if not missing:
        return False
    act = active_window()
    for d, ws in missing:
        sh("wmctrl", "-s", str(d))
        time.sleep(0.45)
        for w in ws:
            capture(w["wid"])
    sh("wmctrl", "-s", str(cur))
    time.sleep(0.2)
    if act:
        sh("wmctrl", "-ia", act)
    return True


# ---------------------------------------------------------------- overview
_CSS_LOADED = []
_SHARP = {}    # wallpapers already scaled and blurred, reused on the next opening


class Overview(Gtk.Window):
    def __init__(self, bg, geo, live):
        super().__init__(title=TITLE)
        self.bg, self.geo, self.live = bg, geo, live
        self.action = None
        self.pbs, self.icons, self.walls, self.mini_cache = {}, {}, {}, {}
        self.bg_cache = {}
        self.wall_map, self.wall_any = wall_paths()
        self.view = None
        self.query = ""              # type to search all desktops
        self.rebuilding = False
        self.cards, self.entries, self.tiles = [], [], []
        self.cols = 1
        self.hover = None
        self.press = None            # mouse-down state on a window tile (click / drag)
        self.drop_target = None
        self.peek_w, self.peek_pb, self.peek_alpha = None, None, 1.0
        self.peek_clear_id = 0
        self.closing, self.anim_id = False, 0
        self.tweens = {}                       # name -> tick callback id
        self.old_view, self.mix = None, 1.0    # background cross-fade
        self.pill = None                       # current y of the gliding highlight
        self.grips, self.grip_hover = [], None # drag handles on the desktop cards

        self.set_decorated(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.stick()                       # stays on screen while the desktop switches underneath
        self.set_opacity(0.0)              # faded in by animate(True)
        self.set_app_paintable(True)
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_MOTION_MASK
                        | Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
        self.set_default_size(geo.width, geo.height)
        self.move(geo.x, geo.y)
        self.fullscreen()
        self.connect("draw", self.on_draw)                  # background + hover preview
        self.connect_after("draw", self.draw_ghost)         # dragged window, on top of all
        self.connect("key-press-event", self.on_key)
        self.connect("motion-notify-event", self.on_motion)
        self.connect("button-press-event", self.on_press)
        self.connect("button-release-event", self.on_release)
        self.connect("destroy", Gtk.main_quit)

        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        if not _CSS_LOADED:
            Gtk.StyleContext.add_provider_for_screen(
                Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            _CSS_LOADED.append(prov)

        self.root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=24)
        self.root.set_can_focus(True)
        self.root.set_margin_top(36)
        self.root.set_margin_bottom(28)
        self.root.set_margin_start(28)
        self.root.set_margin_end(48)
        self.zoom = 1.0
        self.root.connect("draw", self.zoom_content)
        self.add(self.root)
        self.refresh()

    # ---- wallpaper / images
    def load_wall(self, path):
        try:
            W, H = self.geo.width, self.geo.height
            pb = GdkPixbuf.Pixbuf.new_from_file(path)
            s = max(W / pb.get_width(), H / pb.get_height())
            nw, nh = math.ceil(pb.get_width() * s), math.ceil(pb.get_height() * s)
            sc = pb.scale_simple(nw, nh, INTERP)
            sharp = sc.new_subpixbuf((nw - W) // 2, (nh - H) // 2, W, H)
            return sharp, blur(sharp)
        except Exception:
            return None, None

    def wall_for(self, i):
        """(path, sharp, blurred) wallpaper for desktop i, or (None, None, None)."""
        p = self.wall_map.get(i, self.wall_any)
        if not p:
            return None, None, None
        if p not in self.walls:
            key = (p, os.path.getmtime(p), self.geo.width, self.geo.height)
            if key not in _SHARP:
                _SHARP[key] = self.load_wall(p)
            self.walls[p] = _SHARP[key]
        s, b = self.walls[p]
        return p, s, b

    def get_snap(self, wid):
        p = cpath(wid)
        try:
            m = os.path.getmtime(p)
        except OSError:
            return None
        c = self.pbs.get(p)
        if c and c[0] == m:
            return c[1]
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file(p)
        except Exception:
            return None
        self.pbs[p] = (m, pb)
        return pb

    def get_full(self, wid):
        pb = self.live.get(wid)
        return pb if pb is not None else self.get_snap(wid)

    def icon_pb(self, cls, size=64):
        n = icon_name(cls)
        if n not in self.icons:
            try:
                self.icons[n] = Gtk.IconTheme.get_default().load_icon(n, size, 0)
            except Exception:
                self.icons[n] = None
        return self.icons[n]

    # ---- drawing
    def desktop_surface(self, i):
        """Wallpaper + that desktop's windows, drawn small then enlarged = blurred pixbuf."""
        if i >= len(self.spaces):           # a new desktop that is not listed yet
            return None
        if i in self.bg_cache:
            return self.bg_cache[i]
        W, H, k = self.geo.width, self.geo.height, BG_BLUR
        surf = cairo.ImageSurface(cairo.FORMAT_RGB24, max(1, W // k), max(1, H // k))
        cr = cairo.Context(surf)
        cr.scale(1.0 / k, 1.0 / k)
        _p, sharp, _b = self.wall_for(i)
        if sharp is not None:
            Gdk.cairo_set_source_pixbuf(cr, sharp, 0, 0)
        else:
            cr.set_source_rgb(0.10, 0.11, 0.14)
        cr.paint()
        for w in self.spaces[i]:
            x, y = w["x"] - self.geo.x, w["y"] - self.geo.y
            pb = self.get_snap(w["wid"])
            cr.save()
            if pb is not None:
                cr.translate(x, y)
                cr.scale(w["w"] / pb.get_width(), w["h"] / pb.get_height())
                Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
                cr.paint()
            else:
                cr.set_source_rgba(*T["surfrect"])
                cr.rectangle(x, y, w["w"], w["h"])
                cr.fill()
            cr.restore()
        small = Gdk.pixbuf_get_from_surface(surf, 0, 0, surf.get_width(), surf.get_height())
        out = gray(smooth_up(small, W, H)) if small is not None else None
        self.bg_cache[i] = out
        return out

    def tween(self, name, ms, step, done=None):
        """Run step(0..1) once per screen frame. A new tween replaces one of the same name."""
        if name in self.tweens:
            self.remove_tick_callback(self.tweens.pop(name))
        t0 = [None]

        def tick(_w, clock):
            now = clock.get_frame_time()
            if t0[0] is None:
                t0[0] = now
            p = min(1.0, (now - t0[0]) / (ms * 1000.0))
            step(ease_out(p))
            if p < 1.0:
                return True
            self.tweens.pop(name, None)
            if done:
                done()
            return False

        self.tweens[name] = self.add_tick_callback(tick)

    def prewarm(self):
        """Build the blurred backgrounds while idle, so the first hover doesn't stutter."""
        for i in range(len(self.spaces)):
            if i != self.cur and i not in self.bg_cache:
                self.desktop_surface(i)
                return True
        return False

    def paint_bg(self, cr, view, alpha):
        a = self.get_allocation()
        pb = self.bg if view is None or (view == self.cur and self.bg is not None) \
            else self.desktop_surface(view)
        cr.save()
        if pb is None:
            cr.set_source_rgb(*T["solid"])
        else:
            cr.scale(a.width / pb.get_width(), a.height / pb.get_height())
            Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
        cr.paint_with_alpha(alpha)
        cr.restore()

    def on_draw(self, w, cr):
        if self.old_view is not None and self.mix < 1.0:
            self.paint_bg(cr, self.old_view, 1.0)
            self.paint_bg(cr, self.view, self.mix)
        else:
            self.paint_bg(cr, self.view, 1.0)
        cr.set_source_rgba(*T["tint"])                 # veil over the blurred screen
        cr.paint()
        if self.peek_w is not None:                    # others fade back while one is highlighted
            f = T["fade"]
            cr.set_source_rgba(f[0], f[1], f[2], f[3] * self.peek_alpha)
            cr.paint()
        self.draw_peek(cr)
        return False

    def draw_rail(self, rail, cr):
        """Panel background plus the highlight that glides between desktops."""
        a = rail.get_allocation()
        box = Gdk.RGBA()
        box.parse(T["box"])
        line = Gdk.RGBA()
        line.parse(T["line"])
        rrect(cr, 0.5, 0.5, a.width - 1, a.height - 1, 24)
        cr.set_source_rgba(box.red, box.green, box.blue, box.alpha)
        cr.fill_preserve()
        cr.set_source_rgba(line.red, line.green, line.blue, line.alpha)
        cr.set_line_width(1)
        cr.stroke()
        if self.pill is None or self.view >= len(self.cards):
            return False
        card = self.cards[self.view]
        r = card.translate_coordinates(rail, 0, 0)
        if r is None:
            return False
        x, y = r[-2], self.pill
        c = card.get_allocation()
        sel = rgb(T["selbg"])
        rrect(cr, x, y, c.width, c.height, 16)
        cr.set_source_rgb(*sel)
        cr.fill()
        return False

    def card_y(self, i):
        r = self.cards[i].translate_coordinates(self.strip, 0, 0)
        return None if r is None else r[-1]

    def place_pill(self, *_):
        """Keep the highlight on its card after layout changes (open, rebuild, reorder)."""
        if "pill" not in self.tweens and self.view < len(self.cards):
            y = self.card_y(self.view)
            if y is not None and y != self.pill:
                self.pill = y
                self.strip.queue_draw()

    def draw_marker(self, da, cr, i):
        """Drag handle on a desktop card. A solid bar marks the current desktop until
        the pointer is over the handle, then it turns into the same grip as the others."""
        w, h = da.get_allocated_width(), da.get_allocated_height()
        col = rgb(T["selfg"]) if i == self.view else T["txtrgb"]
        held = bool(self.press and self.press.get("kind") == "card" and self.press["i"] == i)
        hot = held or self.grip_hover == i
        cx, cy = w / 2, h / 2
        if hot:                                         # button face
            rrect(cr, 0, 0, w, h, 7)
            cr.set_source_rgba(*col, 0.26 if held else 0.13)
            cr.fill()
        if i == self.cur and not hot:
            rrect(cr, cx - 2, cy - 14, 4, 28, 2)
            cr.set_source_rgb(*col)
            cr.fill()
            return False
        cr.set_source_rgba(*col, 1.0 if hot else 0.45)
        for dx in (-3.5, 3.5):
            for dy in (-7, 0, 7):
                cr.arc(cx + dx, cy + dy, 1.8, 0, 2 * math.pi)
                cr.fill()
        return False

    def grip_at(self, px, py):
        for i, g in enumerate(self.grips):
            r = self.rect_of(g)
            if r and r[0] - 6 <= px <= r[0] + r[2] + 4 and r[1] - 6 <= py <= r[1] + r[3] + 6:
                return i
        return None

    def set_cursor_name(self, name):
        win = self.get_window()
        if win:
            win.set_cursor(Gdk.Cursor.new_from_name(self.get_display(), name) if name else None)

    def set_grip_hover(self, i):
        if i != self.grip_hover:
            self.grip_hover = i
            self.set_cursor_name("grab" if i is not None else None)
            self.strip.queue_draw()

    def start_card_drag(self, p):
        p["active"] = True
        self.set_hover(None)
        self.cards[p["i"]].set_opacity(0.35)             # the empty slot, shifts live
        self.set_cursor_name("grabbing")
        self.queue_draw()

    def draw_peek(self, cr):
        w, pb = self.peek_w, self.peek_pb
        if not w or (self.press and self.press["active"]):
            return
        x, y = w["x"] - self.geo.x, w["y"] - self.geo.y
        ww, hh = w["w"], w["h"]
        if ww < 10 or hh < 10:
            return
        a = self.peek_alpha
        rrect(cr, x, y + 6, ww, hh, 8)
        cr.set_source_rgba(0, 0, 0, 0.35 * a)
        cr.fill()
        if pb is None:                      # no preview yet: dark panel with the app icon
            rrect(cr, x, y, ww, hh, 8)
            cr.set_source_rgba(T["panel"][0], T["panel"][1], T["panel"][2], T["panel"][3] * a)
            cr.fill()
            ico = self.icon_pb(w["cls"])
            if ico is not None:
                Gdk.cairo_set_source_pixbuf(cr, ico, x + (ww - ico.get_width()) / 2,
                                            y + (hh - ico.get_height()) / 2)
                cr.paint_with_alpha(a)
            return
        cr.save()
        cr.translate(x, y)
        cr.scale(ww / pb.get_width(), hh / pb.get_height())
        Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
        cr.paint_with_alpha(a)
        cr.restore()

    def draw_ghost(self, _w, cr):
        d = self.press
        if not d or not d["active"]:
            return False
        if d.get("kind") == "card":
            return self.draw_card_ghost(cr, d)
        over = self.drop_target is not None
        gw = 150 if over else 230
        gh = int(gw / 1.6)
        x, y = d["px"] - gw / 2, d["py"] - gh / 2
        rrect(cr, x + 3, y + 10, gw, gh, 10)
        cr.set_source_rgba(0, 0, 0, 0.4)
        cr.fill()
        cr.save()
        rrect(cr, x, y, gw, gh, 10)
        cr.clip()
        cr.set_source_rgba(*T["panel"])
        cr.paint()
        pb, ico = d["pb"], d["ico"]
        if pb is not None:
            s = min(gw / pb.get_width(), gh / pb.get_height())
            cr.translate(x + (gw - pb.get_width() * s) / 2, y + (gh - pb.get_height() * s) / 2)
            cr.scale(s, s)
            Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
            cr.paint()
        elif ico is not None:
            Gdk.cairo_set_source_pixbuf(cr, ico, x + (gw - ico.get_width()) / 2,
                                        y + (gh - ico.get_height()) / 2)
            cr.paint()
        cr.restore()
        rrect(cr, x, y, gw, gh, 10)
        cr.set_source_rgb(*TEAL)
        cr.set_line_width(2)
        cr.stroke()
        return False

    # ---- hover peek
    def on_peek(self, w):
        if self.peek_clear_id:
            GLib.source_remove(self.peek_clear_id)
            self.peek_clear_id = 0
        if self.peek_w is None or self.peek_w["wid"] != w["wid"]:
            self.peek_alpha = 0.0

            def step(v):
                self.peek_alpha = v
                self.queue_draw()

            self.tween("peek", 220, step)
        self.peek_w = w
        self.peek_pb = self.get_full(w["wid"])
        self.queue_draw()

    def off_peek(self):
        if not self.peek_clear_id and self.peek_w is not None:
            self.peek_clear_id = GLib.timeout_add(90, self._clear_peek)

    def _clear_peek(self):
        self.peek_clear_id = 0
        self.peek_w, self.peek_pb = None, None
        self.queue_draw()
        return False

    def clear_peek_now(self):
        if self.peek_clear_id:
            GLib.source_remove(self.peek_clear_id)
            self.peek_clear_id = 0
        self.peek_w, self.peek_pb = None, None

    def set_hover(self, i):
        if i == self.hover:
            return
        if self.hover is not None and self.hover < len(self.tiles):
            self.tiles[self.hover][0].get_style_context().remove_class("hover")
        self.hover = i
        if i is None:
            self.off_peek()
        else:
            self.tiles[i][0].get_style_context().add_class("hover")
            self.on_peek(self.tiles[i][1])

    # ---- build UI
    def refresh(self):
        if self.closing:
            return False
        self.rebuilding = True
        self.press = None
        for name in list(self.tweens):
            self.remove_tick_callback(self.tweens.pop(name))
        self.old_view, self.mix = None, 1.0
        self.bg_cache = {}
        self.clear_peek_now()
        for c in self.root.get_children():
            c.destroy()
        self.spaces, self.names, self.cur = get_data()
        n = len(self.spaces)
        if self.view is None or self.view >= n:
            self.view = self.cur

        strip = self.build_strip()
        self.root.pack_start(strip, False, False, 0)

        self.gridholder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.gridholder.set_vexpand(True)
        self.gridholder.set_hexpand(True)
        self.root.pack_start(self.gridholder, True, True, 0)
        self.fill_grid()

        self.root.show_all()
        self.rebuilding = False
        self.root.grab_focus()
        self.queue_draw()
        return False

    def build_strip(self):
        """The vertical desktop list on the left."""
        n = len(self.spaces)
        PW = 72
        PH = int(PW * self.geo.height / self.geo.width)
        self.PW, self.PH = PW, PH
        self.mini_fallback = self.bg.scale_simple(PW, PH, INTERP) if self.bg else None
        self.cards, self.entries, self.badges = [], [], []
        self.grips, self.grip_hover = [], None

        rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        rail.get_style_context().add_class("rail")
        rail.set_size_request(340, -1)
        rail.set_hexpand(False)
        rail.connect("draw", self.draw_rail)
        rail.connect("size-allocate", lambda *_: GLib.idle_add(self.place_pill))
        self.pill = None
        self.strip = rail

        head = Gtk.Box()
        head.set_margin_start(6)
        head.set_margin_end(6)
        head.set_margin_bottom(10)
        lab = Gtk.Label(label="DESKTOPS", xalign=0)
        lab.get_style_context().add_class("rhead")
        cnt = Gtk.Label(label=str(n))
        cnt.get_style_context().add_class("rcount")
        head.pack_start(lab, True, True, 0)
        head.pack_end(cnt, False, False, 0)
        rail.pack_start(head, False, False, 0)

        for i in range(n):
            row = Gtk.Box(spacing=10)
            row.set_size_request(-1, 78)
            row.get_style_context().add_class("rw")
            if i == self.view:
                row.get_style_context().add_class("on")

            grip = Gtk.DrawingArea()
            grip.set_size_request(18, 44)
            grip.set_valign(Gtk.Align.CENTER)
            grip.connect("draw", self.draw_marker, i)
            num = Gtk.Label(label=str(i + 1))
            num.get_style_context().add_class("nu")
            num.set_size_request(44, 44)
            num.set_valign(Gtk.Align.CENTER)

            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            text.set_hexpand(True)
            text.set_valign(Gtk.Align.CENTER)
            ent = Gtk.Entry()
            ent.set_has_frame(False)
            ent.set_text(self.names[i])
            ent.set_width_chars(8)
            ent.idx = i
            ent.get_style_context().add_class("dname")
            ent.add_events(Gdk.EventMask.POINTER_MOTION_MASK)
            ent.connect("motion-notify-event", lambda _e, _ev, i=i: (self.on_card_hover(i), False)[1])
            ent.connect("activate", self.on_rename, i)
            ent.connect("focus-out-event", lambda e, ev, i=i: (self.on_rename(e, i), False)[1])
            k = len(self.spaces[i])
            text.pack_start(ent, False, False, 0)
            if k:                                       # empty desktops show just their name
                sub = Gtk.Label(xalign=0, label=f"{k} app{'s' if k != 1 else ''}")
                sub.get_style_context().add_class("rsub")
                text.pack_start(sub, False, False, 4)

            ov = Gtk.Overlay()
            ov.set_valign(Gtk.Align.CENTER)
            da = Gtk.DrawingArea()
            da.set_size_request(PW, PH)
            da.connect("draw", self.draw_mini, i)
            ov.add(da)
            corner = Gtk.Overlay()                      # puts ✕ in the card's top-right corner
            if n > 1:
                x = Gtk.Button(label="✕")
                x.set_relief(Gtk.ReliefStyle.NONE)
                x.set_can_focus(False)
                x.get_style_context().add_class("xbtn")
                x.set_halign(Gtk.Align.END)
                x.set_valign(Gtk.Align.START)
                x.set_tooltip_text("Delete desktop (windows move to the previous one)")
                x.connect("clicked", lambda _b, i=i: self.delete_desktop(i))
                corner.add_overlay(x)

            self.grips.append(grip)
            inner = Gtk.Box(spacing=10)
            inner.set_hexpand(True)
            inner.pack_start(grip, False, False, 0)
            inner.pack_start(num, False, False, 0)
            inner.pack_start(text, True, True, 0)
            inner.pack_start(ov, False, False, 0)
            ov.set_margin_end(24)                       # room for ✕, clear of the thumbnail
            corner.add(inner)
            row.pack_start(corner, True, True, 0)
            self.cards.append(row)
            self.entries.append(ent)
            self.badges.append(num)
            rail.pack_start(row, False, False, 0)

        rail.pack_start(Gtk.Box(), True, True, 0)       # pushes "New desktop" to the bottom
        self.newbtn = Gtk.Button(label="+   New desktop")
        self.newbtn.set_relief(Gtk.ReliefStyle.NONE)
        self.newbtn.set_can_focus(False)
        self.newbtn.get_style_context().add_class("newbtn")
        self.newbtn.set_size_request(-1, 62)
        self.newbtn.connect("clicked", lambda _b: self.new_desktop())
        rail.pack_start(self.newbtn, False, False, 0)
        return rail

    def draw_mini(self, da, cr, i):
        W, H = self.PW, self.PH
        rrect(cr, 0, 0, W, H, 8)
        cr.clip()
        p, sharp, _b = self.wall_for(i)
        mini = None
        if sharp is not None:
            key = (p, W, H)
            if key not in self.mini_cache:
                self.mini_cache[key] = sharp.scale_simple(W, H, INTERP)
            mini = self.mini_cache[key]
        elif self.mini_fallback is not None:
            mini = self.mini_fallback
        if mini is not None:
            Gdk.cairo_set_source_pixbuf(cr, mini, 0, 0)
        else:
            cr.set_source_rgb(0.1, 0.1, 0.12)
        cr.paint()
        cr.set_source_rgba(0, 0, 0, 0.15)
        cr.paint()
        s = W / self.geo.width
        for w in self.spaces[i]:
            x, y = (w["x"] - self.geo.x) * s, (w["y"] - self.geo.y) * s
            ww, hh = w["w"] * s, w["h"] * s
            if ww < 4 or hh < 4:
                continue
            pb = self.get_snap(w["wid"])
            cr.save()
            if pb is not None:
                cr.translate(x, y)
                cr.scale(ww / pb.get_width(), hh / pb.get_height())
                Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
                cr.paint()
            else:
                cr.set_source_rgba(*T["minirect"])
                cr.rectangle(x, y, ww, hh)
                cr.fill()
            cr.restore()
            cr.set_source_rgba(*T["miniline"])
            cr.set_line_width(1)
            cr.rectangle(x + 0.5, y + 0.5, ww - 1, hh - 1)
            cr.stroke()
        return False

    def fit(self, n, cap, ratio=1.6):
        aw = self.geo.width - 470
        ah = self.geo.height - 190
        best = (0, 1)
        for c in range(1, n + 1):
            r = math.ceil(n / c)
            tw = min(cap, aw / c - 30, (ah / r - 80) * ratio)
            if tw > best[0]:
                best = (tw, c)
        return int(max(best[0], 140)), best[1]

    def fill_grid(self):
        self.clear_peek_now()
        self.tiles, self.hover = [], None
        for c in self.gridholder.get_children():
            c.destroy()
        wins = self.matches() if self.query else self.spaces[self.view]
        self.gridholder.pack_start(self.make_header(wins), False, False, 0)
        grid = Gtk.Grid(column_spacing=22, row_spacing=22)
        grid.set_halign(Gtk.Align.CENTER)
        grid.set_valign(Gtk.Align.START)
        grid.set_hexpand(True)
        if wins:                                        # empty desktop: show nothing
            n = len(wins)
            tw, self.cols = self.fit(n, 560)
            th = int(tw / 1.6)
            for k, w in enumerate(wins):
                grid.attach(self.make_tile(w, tw, th), k % self.cols, k // self.cols, 1, 1)
        self.gridholder.pack_start(grid, True, True, 0)
        self.gridholder.show_all()
        self.queue_draw()

    def matches(self):
        """Windows on any desktop whose title or app name holds every typed word."""
        words = self.query.lower().split()
        return [w for space in self.spaces for w in space
                if all(t in (w["title"] + " " + w["cls"]).lower() for t in words)]

    def set_query(self, text):
        self.query = text
        self.fill_grid()
        if text and self.tiles:
            self.set_hover(0)

    def make_header(self, wins):
        if self.query:
            lab = Gtk.Label(xalign=0)
            lab.get_style_context().add_class("htext")
            lab.set_margin_bottom(22)
            found = "%d found, Enter opens" % len(wins) if wins else "nothing found"
            lab.set_markup('<span size="x-large" weight="bold">Search: %s</span>\n<span size="small">%s</span>'
                           % (GLib.markup_escape_text(self.query), found))
            return lab
        n, v, k = len(self.spaces), self.view, len(wins)
        box = Gtk.Box(spacing=16)
        box.set_margin_bottom(22)
        num = Gtk.Label(label=str(v + 1))
        num.get_style_context().add_class("hnum")
        txt = Gtk.Label()
        txt.set_xalign(0)
        txt.get_style_context().add_class("htext")
        if v == self.cur:
            num.get_style_context().add_class("here")
        txt.set_markup('<span size="x-large" weight="bold">%s</span>\n<span size="small">Desktop %d of %d</span>'
                       % (GLib.markup_escape_text(self.names[v]), v + 1, n))
        pill = Gtk.Label(label=f"{k} app{'s' if k != 1 else ''}")
        pill.get_style_context().add_class("cpill")
        pill.set_valign(Gtk.Align.CENTER)
        box.pack_start(num, False, False, 0)
        box.pack_start(txt, False, False, 0)
        if k:
            box.pack_end(pill, False, False, 0)
        return box

    def make_tile(self, w, tw, th):
        """A window tile. It's a plain box: all mouse handling is done by the window."""
        wid = w["wid"]
        ov = Gtk.Overlay()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.get_style_context().add_class("tile")

        row = Gtk.Box(spacing=10)
        ic = Gtk.Image.new_from_icon_name(icon_name(w["cls"]), Gtk.IconSize.LARGE_TOOLBAR)
        ic.set_pixel_size(24)
        tv = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        tv.set_hexpand(True)
        app = w["cls"].split(".")[-1].replace("-", " ").replace("_", " ").title()
        l1 = Gtk.Label(label=app, xalign=0)
        l1.set_ellipsize(Pango.EllipsizeMode.END)
        l1.set_width_chars(8)
        l1.get_style_context().add_class("wtitle")
        l2 = Gtk.Label(label=w["title"], xalign=0)
        l2.set_ellipsize(Pango.EllipsizeMode.END)
        l2.set_width_chars(8)
        l2.set_max_width_chars(max(10, tw // 7))
        l2.get_style_context().add_class("wsub")
        tv.pack_start(l1, False, False, 0)
        tv.pack_start(l2, False, False, 0)
        spacer = Gtk.Box()
        spacer.set_size_request(30, 1)
        row.pack_start(ic, False, False, 0)
        row.pack_start(tv, True, True, 0)
        row.pack_start(spacer, False, False, 0)
        box.pack_start(row, False, False, 0)

        pb = self.get_snap(wid)
        ico = None if pb is not None else self.icon_pb(w["cls"])
        da = Gtk.DrawingArea()
        da.set_size_request(tw, th)
        da.set_halign(Gtk.Align.CENTER)

        def draw(_da, cr):
            rrect(cr, 0, 0, tw, th, 8)
            cr.clip()
            cr.set_source_rgba(*T["thumb"])
            cr.paint()
            if pb is not None:
                s = min(tw / pb.get_width(), th / pb.get_height())
                cr.save()
                cr.translate((tw - pb.get_width() * s) / 2, (th - pb.get_height() * s) / 2)
                cr.scale(s, s)
                Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
                cr.paint()
                cr.restore()
            elif ico is not None:
                Gdk.cairo_set_source_pixbuf(cr, ico, (tw - ico.get_width()) / 2,
                                            (th - ico.get_height()) / 2)
                cr.paint()
            if self.press and self.press["active"] and self.press.get("wid") == wid:
                cr.set_source_rgba(*T["dragfade"])      # fade the tile being dragged
                cr.paint()
            return False

        da.connect("draw", draw)
        box.pack_start(da, False, False, 0)
        ov.add(box)

        x = Gtk.Button(label="✕")
        x.set_relief(Gtk.ReliefStyle.NONE)
        x.set_can_focus(False)
        x.get_style_context().add_class("xbtn")
        x.set_halign(Gtk.Align.END)
        x.set_valign(Gtk.Align.START)
        x.set_margin_top(8)
        x.set_margin_end(8)
        x.set_tooltip_text("Close window")
        x.connect("clicked", lambda _b: self.close_window(wid))
        ov.add_overlay(x)

        self.tiles.append((box, w))
        return ov

    # ---- hit testing
    def rect_of(self, widget):
        r = widget.translate_coordinates(self, 0, 0)
        if r is None:
            return None
        x, y = r[-2:]
        a = widget.get_allocation()
        return x, y, a.width, a.height

    def inside(self, widget, px, py):
        r = self.rect_of(widget)
        return bool(r and r[0] <= px <= r[0] + r[2] and r[1] <= py <= r[1] + r[3])

    def tile_at(self, px, py):
        for i, (box, _w) in enumerate(self.tiles):
            if self.inside(box, px, py):
                return i
        return None

    def hit_target(self, px, py):
        for i, c in enumerate(self.cards):
            if self.inside(c, px, py):
                return i
        if self.inside(self.newbtn, px, py):
            return "new"
        return None

    def ptr(self, e):
        return e.x_root - self.geo.x, e.y_root - self.geo.y

    # ---- mouse: hover, click, drag
    def on_motion(self, _w, e):
        px, py = self.ptr(e)
        p = self.press
        if p:                                           # button held: dragging
            if p.get("kind") == "card":
                return self.card_drag_motion(p, e, px, py)
            if not p["active"]:
                if math.hypot(e.x_root - p["sx"], e.y_root - p["sy"]) < 8:
                    return True
                p["active"] = True
                self.set_hover(None)
                self.clear_peek_now()
                win = self.get_window()
                if win:
                    win.set_cursor(Gdk.Cursor.new_from_name(self.get_display(), "grabbing"))
            p["px"], p["py"] = px, py
            t = self.hit_target(px, py)
            if t == p["src"]:
                t = None
            if t != self.drop_target:
                self.set_drop_target(t)
            self.queue_draw()
            return True
        if not self.rebuilding:
            self.set_hover(self.tile_at(px, py))
            ci = self.card_at(px, py)
            if ci is not None:
                self.on_card_hover(ci)
            self.set_grip_hover(self.grip_at(px, py))
        return False

    def on_press(self, _w, e):
        if self.closing:
            return True
        if isinstance(self.get_focus(), Gtk.Entry):
            self.root.grab_focus()                      # commits a rename in progress
        px, py = self.ptr(e)
        i = self.tile_at(px, py)
        if i is not None:
            w = self.tiles[i][1]
            if e.button == 2:
                self.close_window(w["wid"])
            elif e.button == 1:
                pb = self.get_snap(w["wid"])
                src = next((d for d, s in enumerate(self.spaces) if w in s), self.view)
                self.press = dict(kind="tile", i=i, wid=w["wid"], src=src, sx=e.x_root, sy=e.y_root,
                                  active=False, px=px, py=py, pb=pb,
                                  ico=None if pb is not None else self.icon_pb(w["cls"]))
            return True
        gi_ = self.grip_at(px, py)
        if gi_ is not None and e.button == 1:           # drag handle: press and hold to drag
            self.on_card_hover(gi_)
            self.press = dict(kind="card", i=gi_, sx=e.x_root, sy=e.y_root, active=False,
                              px=px, py=py, order=list(range(len(self.cards))))
            self.start_card_drag(self.press)
            return True
        ci = self.card_at(px, py)
        if ci is not None:                              # desktop card: click, drag to reorder, menu
            if e.button == 1:
                self.press = dict(kind="card", i=ci, sx=e.x_root, sy=e.y_root, active=False,
                                  px=px, py=py, order=list(range(len(self.cards))))
            elif e.button == 3:
                self.card_menu(ci, e)
            return True
        if e.button == 1:                               # click on empty space closes
            self.close()
        return False

    def on_release(self, _w, e):
        p = self.press
        self.press = None
        if not p:
            return False
        if p.get("kind") == "card":
            if p["active"]:
                self.commit_reorder(p)
            elif self.card_at(*self.ptr(e)) == p["i"]:
                self.pick(["wmctrl", "-s", str(p["i"])])
            return True
        if p["active"]:
            t = self.drop_target
            self.end_drag()
            if t == "new":
                self.new_desktop(move_wid=p["wid"])
            elif t is not None:
                sh("wmctrl", "-ir", p["wid"], "-t", str(t))
                GLib.timeout_add(250, self.refresh)
            return True
        px, py = self.ptr(e)
        if self.tile_at(px, py) == p["i"]:              # plain click: jump to the window
            self.pick(["wmctrl", "-ia", p["wid"]])
        return True

    def target_widget(self, t):
        if t == "new":
            return self.newbtn
        if isinstance(t, int) and 0 <= t < len(self.cards):
            return self.cards[t]
        return None

    def set_drop_target(self, t):
        old = self.target_widget(self.drop_target)
        if old is not None:
            old.get_style_context().remove_class("drop")
        new = self.target_widget(t)
        if new is not None:
            new.get_style_context().add_class("drop")
        self.drop_target = t

    def end_drag(self):
        self.set_drop_target(None)
        win = self.get_window()
        if win:
            win.set_cursor(None)
        self.queue_draw()

    # ---- actions
    def pick(self, cmd):
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.close()          # the switch happens now, behind the fade-out

    def close(self):
        if self.closing:
            return
        self.closing = True
        self.press = None
        self.clear_peek_now()
        self.animate(False)

    def zoom_content(self, root, cr):
        """Scale while drawing: far smoother than moving widgets, which re-lays out every frame."""
        if self.zoom != 1.0:
            cx, cy = root.get_allocated_width() / 2, root.get_allocated_height() / 2
            cr.translate(cx, cy)
            cr.scale(self.zoom, self.zoom)
            cr.translate(-cx, -cy)
        return False

    def animate(self, opening):
        """Short, frame-synced fade and zoom when opening or closing."""
        dur = (OPEN_MS if opening else CLOSE_MS) * 1000.0     # microseconds
        t0 = [None]

        def tick(_w, clock):
            now = clock.get_frame_time()
            if t0[0] is None:
                t0[0] = now
            p = min(1.0, (now - t0[0]) / dur)
            v = 1 - (1 - p) ** 3 if opening else 1 - p * p
            self.set_opacity(max(0.0, min(1.0, v)))
            self.zoom = 1.0 - (ZOOM if opening else ZOOM / 2) * (1 - v)
            self.queue_draw()
            if p >= 1.0:
                self.anim_id = 0
                if not opening:
                    self.destroy()
                return False
            return True

        if self.anim_id:
            self.remove_tick_callback(self.anim_id)
        self.anim_id = self.add_tick_callback(tick)

    def close_window(self, wid):
        sh("wmctrl", "-ic", wid)
        GLib.timeout_add(450, self.refresh)

    def new_desktop(self, move_wid=None):
        spaces, names, _cur = get_data()
        n = len(spaces)
        if n >= MAX_DESKTOPS:
            return
        names.append(f"Workspace {n + 1}")
        set_names(names)
        set_count(n + 1)
        if not move_wid:
            self.view = n

        def finish():
            if move_wid:
                sh("wmctrl", "-ir", move_wid, "-t", str(n))
            self.refresh()
            return False

        GLib.timeout_add(450, finish)

    def raise_again(self):
        """Switching desktops can focus a window over the overview; take the front back."""
        if not self.closing:
            self.present_with_time(GdkX11.x11_get_server_time(self.get_window()))
        return False

    def delete_desktop(self, k):
        spaces, names, cur = get_data()
        n = len(spaces)
        if n < 2 or k >= n:
            return
        tgt = k - 1 if k > 0 else 0
        for d, wins in enumerate(spaces):
            if d < k:
                continue
            new = tgt if d == k else d - 1
            if new == d:
                continue
            for w in wins:
                sh("wmctrl", "-ir", w["wid"], "-t", str(new))
        names.pop(k)
        set_names(names)
        set_count(n - 1)
        newcur = cur - 1 if cur > k else (tgt if cur == k else cur)
        self.view = newcur

        def finish():
            sh("wmctrl", "-s", str(newcur))
            self.refresh()
            GLib.timeout_add(150, self.raise_again)
            return False

        GLib.timeout_add(500, finish)

    def on_rename(self, ent, i):
        if self.rebuilding or i >= len(self.names):
            return False
        t = " ".join(ent.get_text().split()) or f"Workspace {i + 1}"
        ent.set_text(t)
        if t != self.names[i]:
            self.names[i] = t
            set_names(self.names)
        if ent.has_focus():
            self.root.grab_focus()
        return False

    # ---- desktop cards
    def on_card_hover(self, i):
        if self.press or self.view == i or self.rebuilding:
            return
        old, self.view = self.view, i
        for j, c in enumerate(self.cards):
            ctx = c.get_style_context()
            (ctx.add_class if j == i else ctx.remove_class)("on")
        self.fill_grid()
        self.strip.queue_draw()

        start, end = self.pill, self.card_y(i)
        if start is not None and end is not None:
            def glide(v):
                self.pill = start + (end - start) * v
                self.strip.queue_draw()

            self.tween("pill", GLIDE_MS, glide)

        self.old_view, self.mix = old, 0.0
        slide = 22 if i > old else -22                  # content follows the direction of travel
        holder = self.gridholder

        def swap(v):
            self.mix = v
            holder.set_opacity(v)
            off = int(round((1 - v) * slide))
            holder.set_margin_top(max(0, off))
            holder.set_margin_bottom(max(0, -off))
            self.queue_draw()

        holder.set_opacity(0.0)
        self.tween("swap", SWAP_MS, swap)

    def card_at(self, px, py):
        for i, c in enumerate(self.cards):
            if self.inside(c, px, py):
                return i
        return None

    def card_menu(self, i, e):
        m = Gtk.Menu()
        r = Gtk.MenuItem(label="Rename")
        r.connect("activate", lambda _m: (self.entries[i].grab_focus(),
                                          self.entries[i].select_region(0, -1)))
        m.append(r)
        if len(self.spaces) > 1:
            d = Gtk.MenuItem(label="Delete desktop")
            d.connect("activate", lambda _m: self.delete_desktop(i))
            m.append(d)
        m.show_all()
        m.popup_at_pointer(e)

    # ---- reorder desktops by dragging their cards
    def card_drag_motion(self, p, e, px, py):
        if not p["active"]:
            if math.hypot(e.x_root - p["sx"], e.y_root - p["sy"]) < 8:
                return True
            self.start_card_drag(p)
        p["px"], p["py"] = px, py
        src, order = p["i"], p["order"]
        pos = 0
        for orig in order:                              # slot = cards whose centre is left of the pointer
            if orig == src:
                continue
            r = self.rect_of(self.cards[orig])
            if r and r[1] + r[3] / 2 < py:
                pos += 1
        if pos != order.index(src):
            order.remove(src)
            order.insert(pos, src)
            self.strip.reorder_child(self.cards[src], pos + 1)   # +1: header row is first
            for k, orig in enumerate(order):
                self.badges[orig].set_text(str(k + 1))
        self.queue_draw()
        return True

    def cancel_card_drag(self, p):
        for k in range(len(self.cards)):
            self.strip.reorder_child(self.cards[k], k + 1)
        for k, b in enumerate(self.badges):
            b.set_text(str(k + 1))
        self.cards[p["i"]].set_opacity(1.0)

    def commit_reorder(self, p):
        order = p["order"]
        self.end_drag()
        self.cards[p["i"]].set_opacity(1.0)
        n = len(order)
        if order == list(range(n)):
            return
        spaces, names, cur = get_data()
        if len(spaces) != n:
            self.refresh()
            return
        newidx = {orig: k for k, orig in enumerate(order)}
        for d, wins in enumerate(spaces):               # windows follow their desktop
            if newidx[d] != d:
                for w in wins:
                    sh("wmctrl", "-ir", w["wid"], "-t", str(newidx[d]))
        set_names([names[o] for o in order])
        newcur = newidx[cur]
        self.view = newidx.get(self.view, newcur)

        def finish():
            sh("wmctrl", "-s", str(newcur))
            self.refresh()
            GLib.timeout_add(150, self.raise_again)
            return False

        GLib.timeout_add(450, finish)

    def draw_card_ghost(self, cr, d):
        gw, gh = 170, 96
        x, y = max(8, d["px"] - gw / 2), d["py"] - gh / 2
        rrect(cr, x + 3, y + 10, gw, gh, 12)
        cr.set_source_rgba(0, 0, 0, 0.4)
        cr.fill()
        rrect(cr, x, y, gw, gh, 12)
        cr.set_source_rgba(*T["panel"])
        cr.fill_preserve()
        cr.set_source_rgb(*TEAL)
        cr.set_line_width(2)
        cr.stroke()
        cr.set_source_rgb(*T["txtrgb"])
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        num = str(d["order"].index(d["i"]) + 1)
        cr.set_font_size(36)
        ext = cr.text_extents(num)
        cr.move_to(x + (gw - ext.width) / 2 - ext.x_bearing, y + 46)
        cr.show_text(num)
        name = self.names[d["i"]] if d["i"] < len(self.names) else ""
        cr.set_font_size(13)
        ext = cr.text_extents(name)
        cr.move_to(x + (gw - ext.width) / 2 - ext.x_bearing, y + 76)
        cr.show_text(name)
        return False

    # ---- keyboard
    def on_key(self, _w, e):
        name = Gdk.keyval_name(e.keyval) or ""
        if self.closing:
            return True
        if self.press and self.press["active"]:         # Esc cancels a drag
            if name == "Escape":
                p, self.press = self.press, None
                if p.get("kind") == "card":
                    self.cancel_card_drag(p)
                self.end_drag()
            return True
        foc = self.get_focus()
        if isinstance(foc, Gtk.Entry):
            if name == "Escape":
                foc.set_text(self.names[foc.idx])
                self.root.grab_focus()
                return True
            return False
        n = len(self.spaces)
        ctrl = e.state & Gdk.ModifierType.CONTROL_MASK
        if name == "Escape":
            if self.query:
                self.set_query("")
            else:
                self.close()
        elif name == "BackSpace" and self.query:
            self.set_query(self.query[:-1])
        elif not self.query and name.isdigit() and name != "0" and int(name) <= n:
            self.pick(["wmctrl", "-s", str(int(name) - 1)])
        elif ctrl and name in ("n", "N"):
            self.new_desktop()
        elif name == "F2" and self.view < len(self.entries):
            self.entries[self.view].grab_focus()
            self.entries[self.view].select_region(0, -1)
        elif name in ("Left", "Right", "Up", "Down") and self.tiles:
            cur = self.hover if self.hover is not None else -1
            step = {"Left": -1, "Right": 1, "Up": -self.cols, "Down": self.cols}[name]
            idx = 0 if cur < 0 else cur + step
            if 0 <= idx < len(self.tiles):
                self.set_hover(idx)
        elif name in ("Return", "KP_Enter"):
            if self.hover is not None:
                self.pick(["wmctrl", "-ia", self.tiles[self.hover][1]["wid"]])
            elif self.query:
                if self.tiles:
                    self.pick(["wmctrl", "-ia", self.tiles[0][1]["wid"]])
            elif not self.tiles:
                self.pick(["wmctrl", "-s", str(self.view)])
        elif not ctrl:                                  # any other typing searches
            code = Gdk.keyval_to_unicode(e.keyval)
            ch = chr(code) if code else ""
            if ch.isprintable() and (ch.strip() or self.query):
                self.set_query(self.query + ch)
        return True


# -------------------------------------------------------------------- ring
CARD_W = 480                   # resolution of each carousel card
STRIPS = 14                    # vertical slices for a turned card (a flat one needs just 1)
SPRING = CFG["spin_speed"]     # carousel response: higher = snappier, lower = floatier
TILT = CFG["tilt"]             # how far the ring is seen from above (0 = level)


class Ring(Gtk.Window):
    """3D carousel of the workspaces over a clear background.
    Hold the left button and drag to spin it, click a card to enter it."""

    def __init__(self, geo, items):
        super().__init__(title=TITLE)
        self.geo = geo
        self.rot = self.target = 0.0
        self.vel = 0.0
        self.drag, self.moved_at = None, 0             # drag: left button is held
        self.shown, self.closing = 0.0, False          # open/close progress 0..1
        self.tick_id, self.last_frame = 0, None
        self.scroll_sum = 0.0
        self.set_items(items)

        W, H = geo.width, geo.height
        # real transparency needs a compositor; without one, show a copy of the screen
        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        self.clear = bool(visual and screen.is_composited())
        self.backdrop = None
        if self.clear:
            self.set_visual(visual)
        else:
            self.backdrop = Gdk.pixbuf_get_from_window(Gdk.get_default_root_window(),
                                                       geo.x, geo.y, W, H)

        self.set_decorated(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.stick()
        self.set_opacity(0.0)
        self.set_app_paintable(True)
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_PRESS_MASK
                        | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
        self.set_default_size(W, H)
        self.move(geo.x, geo.y)
        self.fullscreen()
        self.connect("draw", self.on_draw)
        self.connect("motion-notify-event", self.on_motion)
        self.connect("button-press-event", self.on_press)
        self.connect("button-release-event", self.on_release)
        self.connect("scroll-event", self.on_scroll)
        self.connect("key-press-event", self.on_key)
        self.connect("destroy", Gtk.main_quit)

    def set_items(self, items):
        """Lay out the cards. Also used to change them while the carousel is open."""
        geo, n = self.geo, len(items)
        self.items = items
        self.step = 2 * math.pi / n
        self.area = None                              # part of the screen that animates
        self.quads = []
        W, H = geo.width, geo.height
        cw = min(W * 0.24, H * 0.42) * CFG["card_size"]
        R = max(cw * 1.1, n * cw * 1.04 / (2 * math.pi))    # small gaps between cards
        if R > W * 0.34:                               # many workspaces: smaller cards
            R = W * 0.34
            cw = 2 * math.pi * R / (n * 1.04)
        self.cw, self.R = max(80, cw), R
        self.D = max(3.0 * R, 3.6 * cw)                # camera distance
        self.ch = self.cw * H / W                      # same shape as the screen
        self.face_h = int(CARD_W * H / W)
        for it in items:
            it["face"] = self.make_face(it["pb"])
        self.on_server = False

    def make_face(self, pb):
        """Rounded card with the workspace preview filling it."""
        fh = self.face_h
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, CARD_W, fh)
        cr = cairo.Context(surf)
        rrect(cr, 0, 0, CARD_W, fh, 30)
        cr.clip()
        cr.scale(CARD_W / pb.get_width(), fh / pb.get_height())
        Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
        cr.paint()
        return surf

    def selected(self, angle):
        return int(round(-angle / self.step)) % len(self.items)

    # ---- animation
    def wake(self):
        if not self.tick_id:
            self.last_frame = None
            self.tick_id = self.add_tick_callback(self.tick)

    def tick(self, _w, clock):
        now = clock.get_frame_time()
        dt = 0.016 if self.last_frame is None else min(0.05, (now - self.last_frame) / 1e6)
        self.last_frame = now
        idle = self.drag is None and GLib.get_monotonic_time() - self.moved_at > 80000
        if idle:                                       # mouse stopped: settle on one card
            self.target = round(self.target / self.step) * self.step
        e, decay = self.rot - self.target, math.exp(-SPRING * dt)   # critically damped spring:
        push = (self.vel + SPRING * e) * dt                         # starts and stops gently
        self.vel = (self.vel - SPRING * push) * decay
        self.rot = self.target + (e + push) * decay
        goal = 0.0 if self.closing else 1.0
        self.shown += (goal - self.shown) * (1 - math.exp(-dt * (22 if self.closing else 9)))
        self.set_opacity(max(0.0, min(1.0, self.shown * 1.4)))
        self.queue_draw_area(*self.ring_area())     # redraw the ring only, not the whole screen
        if self.closing and self.shown < 0.05:
            self.destroy()
            return False
        if (idle and abs(self.target - self.rot) < 0.0008 and abs(self.vel) < 0.004
                and abs(goal - self.shown) < 0.002):
            self.rot, self.vel, self.shown, self.tick_id = self.target, 0.0, goal, 0
            self.set_opacity(goal)
            return False
        return True

    def ring_area(self):
        """Rectangle that holds every card position and the name label."""
        if self.area is None:
            pts = [self.project(k * math.pi / 36, u, v, self.R) for k in range(72)
                   for u in (-self.cw / 2, self.cw / 2) for v in (-self.ch / 2, self.ch / 2)]
            x0 = min(min(p[0] for p in pts), self.geo.width / 2 - 240)
            x1 = max(max(p[0] for p in pts), self.geo.width / 2 + 240)
            y0 = min(p[1] for p in pts)
            y1 = max(p[1] for p in pts) + 64
            self.area = (int(x0) - 8, int(y0) - 8, int(x1 - x0) + 17, int(y1 - y0) + 17)
        return self.area

    def animate(self, _opening):
        self.wake()

    def close(self):
        if not self.closing:
            self.closing = True
            self.wake()

    def enter(self, i):
        subprocess.Popen(self.items[i]["cmd"])
        self.close()

    # ---- input
    def turn(self, delta):
        self.target += delta
        self.moved_at = GLib.get_monotonic_time()
        self.wake()

    def step_by(self, k):
        self.target = (round(self.target / self.step) - k) * self.step
        self.moved_at = 0
        self.wake()

    def card_under(self, e):
        px, py = e.x_root - self.geo.x, e.y_root - self.geo.y
        for i, quad in reversed(self.quads):           # nearest card first
            inside = False
            for (x0, y0), (x1, y1) in zip(quad, quad[1:] + quad[:1]):
                if (y0 > py) != (y1 > py) and px < x0 + (py - y0) * (x1 - x0) / (y1 - y0):
                    inside = not inside
            if inside:
                return i
        return None

    def cursor(self, name):
        win = self.get_window()
        if win:
            win.set_cursor(Gdk.Cursor.new_from_name(self.get_display(), name) if name else None)

    def on_motion(self, _w, e):
        if self.closing:
            return True
        d = self.drag
        if d is None:                                  # just moving: only show what is clickable
            self.cursor("pointer" if self.card_under(e) is not None else None)
            return True
        if not d["moved"]:
            if abs(e.x_root - d["start"]) < 8:         # a shaky click is still a click
                return True
            d["moved"] = True
            self.cursor("grabbing")
        self.turn((e.x_root - d["x"]) * 2 * math.pi / (self.geo.width * 0.9))
        d["x"] = e.x_root
        return True

    def on_press(self, _w, e):
        if self.closing or e.type != Gdk.EventType.BUTTON_PRESS:
            return True
        if e.button == 1:
            self.drag = dict(start=e.x_root, x=e.x_root, moved=False, card=self.card_under(e))
        elif e.button == 3:
            self.close()
        return True

    def on_release(self, _w, e):
        d = self.drag
        if e.button != 1 or d is None:
            return True
        self.drag = None
        self.cursor(None)
        if self.closing:
            return True
        if d["moved"]:
            self.wake()                                # settle on the nearest card
        elif d["card"] is not None:
            self.enter(d["card"])
        else:
            self.close()                               # click on empty space
        return True

    def on_scroll(self, _w, e):
        if e.direction == Gdk.ScrollDirection.UP:
            self.step_by(-1)
        elif e.direction == Gdk.ScrollDirection.DOWN:
            self.step_by(1)
        elif e.direction == Gdk.ScrollDirection.SMOOTH:
            self.scroll_sum += e.delta_y
            if abs(self.scroll_sum) >= 1:
                self.step_by(1 if self.scroll_sum > 0 else -1)
                self.scroll_sum = 0.0
        return True

    def on_key(self, _w, e):
        name = Gdk.keyval_name(e.keyval) or ""
        if self.closing:
            return True
        if name == "Escape":
            self.close()
        elif name in ("Right", "Tab"):
            self.step_by(1)
        elif name in ("Left", "ISO_Left_Tab"):
            self.step_by(-1)
        elif name in ("Return", "KP_Enter", "space"):
            self.enter(self.selected(self.target))
        return True

    # ---- drawing
    def project(self, theta, u, v, R):
        """Point (u across, v down) on the card standing at angle theta -> screen."""
        yaw = 0.6 * math.sin(theta)                    # turn only part way: previews stay readable
        x = R * math.sin(theta) + u * math.cos(yaw)
        z = R * math.cos(theta) - u * math.sin(yaw)
        f = self.D / (self.D - z)
        return (self.geo.width / 2 + x * f,
                self.geo.height * 0.46 + (TILT * z + v) * f)

    def card(self, cr, surf, theta, R, alpha):
        hw, hh = self.cw / 2, self.ch / 2
        n = 1 if abs(math.sin(theta)) < 0.02 else STRIPS
        edge = [self.project(theta, -hw + self.cw * k / n, -hh, R) for k in range(n + 1)]
        foot = [self.project(theta, -hw + self.cw * k / n, hh, R) for k in range(n + 1)]
        src = CARD_W / n
        for k in range(n):
            (x0, y0), (x1, y1) = edge[k], edge[k + 1]
            (x2, y2), (x3, y3) = foot[k + 1], foot[k]
            dx = x1 - x0
            if abs(dx) < 0.05:
                continue
            cr.save()
            cr.set_antialias(cairo.ANTIALIAS_NONE)     # no seams between slices
            cr.move_to(x0, y0)
            cr.line_to(x1, y1)
            cr.line_to(x2, y2)
            cr.line_to(x3, y3)
            cr.close_path()
            cr.clip()
            tall = ((y3 - y0) + (y2 - y1)) / 2
            slope = ((y1 - y0) + (y2 - y3)) / 2
            cr.transform(cairo.Matrix(dx / src, slope / src, 0, tall / self.face_h,
                                      x0 - k * dx, (y0 + y1) / 2 - slope / 2 - k * slope))
            cr.set_source_surface(surf, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_BILINEAR)
            cr.paint_with_alpha(alpha)
            cr.restore()
        return [edge[0], edge[-1], foot[-1], foot[0]]

    def scene(self, spin, R):
        """What to draw: (angle, picture, index, radius, scale, opacity, card size)."""
        size = (self.cw, self.ch, self.D)
        return [(i * self.step + spin, it["face"], i, R, 1.0, 1.0, size)
                for i, it in enumerate(self.items)]

    def on_draw(self, _w, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        if self.backdrop is not None:
            Gdk.cairo_set_source_pixbuf(cr, self.backdrop, 0, 0)
        else:
            cr.set_source_rgba(0, 0, 0, 0)             # see-through
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        if not self.on_server:                         # copy the cards to the display once
            for it in self.items:
                face = cr.get_target().create_similar(cairo.CONTENT_COLOR_ALPHA, CARD_W, self.face_h)
                fc = cairo.Context(face)
                fc.set_source_surface(it["face"], 0, 0)
                fc.paint()
                it["face"] = face
            self.on_server = True

        R = self.R * (0.6 + 0.4 * self.shown)          # ring opens outwards
        spin = self.rot - (1 - self.shown) * 0.9
        self.quads = []
        for theta, surf, i, radius, grow, alpha, size in sorted(
                self.scene(spin, R), key=lambda c: math.cos(c[0])):      # back to front
            keep = self.cw, self.ch, self.D
            self.cw, self.ch, self.D = size[0] * grow, size[1] * grow, size[2]
            quad = self.card(cr, surf, theta, radius, alpha)
            self.cw, self.ch, self.D = keep
            if i is not None:
                self.quads.append((i, quad))

        it = self.items[self.selected(self.rot)]       # name of the card in front
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(Pango.FontDescription("Sans Bold 10"))
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_width(420 * Pango.SCALE)
        layout.set_single_paragraph_mode(True)
        layout.set_text(it["title"], -1)
        tw, th = layout.get_pixel_size()
        layout.set_width(tw * Pango.SCALE + Pango.SCALE)
        icon = it.get("icon")                          # app icon, left of the name
        gap = icon.get_width() + 7 if icon else 0
        x = (self.geo.width - tw - gap) / 2
        y = self.project(0, 0, self.ch / 2, self.R)[1] + 20
        rrect(cr, x - 14, y - 6, tw + gap + 28, th + 12, (th + 12) / 2)
        cr.set_source_rgba(0, 0, 0, 0.75)
        cr.fill()
        if icon:
            rrect(cr, x - 2, y + (th - icon.get_height()) / 2 - 2,
                  icon.get_width() + 4, icon.get_height() + 4, 4)
            cr.set_source_rgba(1, 1, 1, 0.9)           # so dark icons show on the black label
            cr.fill()
            Gdk.cairo_set_source_pixbuf(cr, icon, x, y + (th - icon.get_height()) / 2)
            cr.paint()
        cr.set_source_rgb(1, 1, 1)
        cr.move_to(x + gap, y)
        PangoCairo.show_layout(cr, layout)
        return False


_WALLS = {}    # wallpapers already loaded (kept by the background helper)


def ring_items(geo, spaces, names, cur, keep=None):
    """One card per workspace with a live-looking preview. The current one comes first."""
    walls, anyw = wall_paths()
    order = [int(x, 16) for x in re.findall(r"0x[0-9a-fA-F]+",
                                            sh("xprop", "-root", "_NET_CLIENT_LIST_STACKING"))]
    W, H = geo.width, geo.height
    items = []
    for d, wins in enumerate(spaces):
        pb = keep.get(d) if keep else None
        if d == cur and keep is None:                  # the screen exactly as it is
            pb = Gdk.pixbuf_get_from_window(Gdk.get_default_root_window(), geo.x, geo.y, W, H)
        if pb is None:                                 # wallpaper + that workspace's windows
            surf = cairo.ImageSurface(cairo.FORMAT_RGB24, W // 2, H // 2)
            cr = cairo.Context(surf)
            cr.scale(0.5, 0.5)
            cr.set_source_rgb(0.10, 0.11, 0.14)
            cr.paint()
            path = walls.get(d, anyw)
            if path:
                try:
                    if path not in _WALLS:
                        _WALLS[path] = GdkPixbuf.Pixbuf.new_from_file(path)
                    wall = _WALLS[path]
                    k = max(W / wall.get_width(), H / wall.get_height())
                    cr.save()
                    cr.translate((W - wall.get_width() * k) / 2, (H - wall.get_height() * k) / 2)
                    cr.scale(k, k)
                    Gdk.cairo_set_source_pixbuf(cr, wall, 0, 0)
                    cr.paint()
                    cr.restore()
                except Exception:
                    pass
            for w in sorted(wins, key=lambda w: order.index(int(w["wid"], 16))
                            if int(w["wid"], 16) in order else 0):
                x, y = w["x"] - geo.x, w["y"] - geo.y
                try:
                    snap = GdkPixbuf.Pixbuf.new_from_file(cpath(w["wid"]))
                except Exception:
                    snap = None
                cr.save()
                cr.translate(x, y)
                if snap is None:
                    cr.set_source_rgb(0.16, 0.17, 0.2)
                    cr.rectangle(0, 0, w["w"], w["h"])
                    cr.fill()
                else:
                    cr.scale(w["w"] / snap.get_width(), w["h"] / snap.get_height())
                    Gdk.cairo_set_source_pixbuf(cr, snap, 0, 0)
                    cr.paint()
                cr.restore()
            pb = Gdk.pixbuf_get_from_surface(surf, 0, 0, surf.get_width(), surf.get_height())
        items.append(dict(pb=pb, title=names[d], cmd=["wmctrl", "-s", str(d)]))
    return items[cur:] + items[:cur]


# -------------------------------------------------------------------- main
def grab_screen(geo):
    try:
        root = Gdk.get_default_root_window()
        pb = Gdk.pixbuf_get_from_window(root, geo.x, geo.y, geo.width, geo.height)
        return blur(pb) if pb is not None else None
    except Exception:
        return None


def single_instance():
    """A second key press closes whatever is already open. Also starts the error log."""
    pidf = os.path.join(CACHE, "show.pid")
    try:  # toggle: second press closes the running overview
        pid = int(open(pidf).read())
        cmd = open(f"/proc/{pid}/cmdline", "rb").read()
        if pid != os.getpid() and (b"wsoverview" in cmd or b"wsapps" in cmd) and b"daemon" not in cmd:
            os.kill(pid, signal.SIGUSR1)       # ask it to close with its animation
            sys.exit(0)
    except (OSError, ValueError):
        pass
    open(pidf, "w").write(str(os.getpid()))
    holder = {}
    GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGUSR1,
                         lambda: (holder["w"].close() if "w" in holder else holder.update(early=True), True)[1])

    try:  # keep errors so they can be inspected
        log = open(os.path.join(CACHE, "error.log"), "w", buffering=1)
        os.dup2(log.fileno(), 2)
        sys.stderr = log
    except OSError:
        pass
    return holder


def current_monitor():
    disp = Gdk.Display.get_default()
    try:
        _s, px, py = disp.get_default_seat().get_pointer().get_position()
        mon = disp.get_monitor_at_point(px, py)
    except Exception:
        mon = disp.get_primary_monitor() or disp.get_monitor(0)
    return mon.get_geometry()


def open_overview():
    """Show the overview first; take the sharp hover previews afterwards, one at a time."""
    geo = current_monitor()
    bg = grab_screen(geo)                     # fallback background if no wallpaper found
    live = {}
    w = Overview(bg, geo, live)
    w.show_all()
    w.present_with_time(GdkX11.x11_get_server_time(w.get_window()))
    w.root.grab_focus()
    w.animate(True)
    todo = list(w.spaces[w.cur])

    def later():
        if w.closing:
            return False
        if todo:
            wid = todo.pop()["wid"]
            pb = capture(wid, keep=True)
            if pb is not None:
                live[wid] = pb
            return True
        return w.prewarm()

    GLib.timeout_add(OPEN_MS + 50, lambda: GLib.idle_add(later) and False)
    return w


def show(mode="show"):
    holder = single_instance()

    if AUTO_WARMUP:
        warmup()

    if mode == "ring":
        geo = current_monitor()
        spaces, names, cur = get_data()
        items = ring_items(geo, spaces, names, cur)
        if not items:
            return
        w = Ring(geo, items)
        w.show_all()
        w.present()
        w.animate(True)
    else:
        w = open_overview()
    holder["w"] = w
    if holder.get("early"):
        w.destroy()
    Gtk.main()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    if cmd == "daemon":
        daemon()
    elif cmd == "warmup":
        warmup()
    else:
        show("ring" if cmd == "ring" else "show")
