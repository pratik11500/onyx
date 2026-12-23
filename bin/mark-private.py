import time
from Xlib import display, X, Xatom
d = display.Display()
root = d.screen().root
NET_ICON = d.intern_atom("_NET_WM_ICON")
done = {}
private = set()

def badge(data):
    icons, i = [], 0
    while i + 2 < len(data):
        w, h = data[i], data[i+1]
        icons.append((w, h, list(data[i+2:i+2+w*h])))
        i += 2 + w*h
    w, h, px = min(icons, key=lambda t: abs(t[0]-48))
    k = int(w * 0.74)
    small = [0] * (w * h)
    for y in range(k):
        for x in range(k):
            small[(h - k + y) * w + x] = px[(y * h // k) * w + x * w // k]
    px = small
    r = w * 0.26
    for y in range(h):
        for x in range(w):
            u, v = (x + .5 - (w - r)) / r, (y + .5 - r) / r
            if u*u + v*v > 1:
                continue
            hat = (-.45 < u < .45 and -.7 < v < -.1) or (abs(u) < .8 and -.15 < v < .08)
            glasses = any((u-c)**2 + (v-.45)**2 < .08 for c in (-.38, .38)) or (abs(u) < .3 and .34 < v < .46)
            px[y*w+x] = 0xffffffff if hat or glasses else 0xff202124
    return [w, h] + px

while True:
    try:
        for i in root.get_full_property(d.intern_atom("_NET_CLIENT_LIST"), X.AnyPropertyType).value:
            win = d.create_resource_object("window", i)
            if i not in private:
                t = win.get_full_property(d.intern_atom("_NET_WM_NAME"), X.AnyPropertyType)
                title = t.value.decode("utf-8", "ignore").lower() if t else ""
                if "incognito tab" in title or "private-window" in (win.get_wm_class() or ()):
                    private.add(i)
                else:
                    continue
            now = win.get_full_property(NET_ICON, X.AnyPropertyType)
            if now is None or list(now.value) == done.get(i):
                continue
            done[i] = badge(now.value)
            win.change_property(NET_ICON, Xatom.CARDINAL, 32, done[i])
        d.sync()
    except Exception as e:
        print(e)
    time.sleep(1)
