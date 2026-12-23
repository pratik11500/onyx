#!/usr/bin/env python3
"""Builds the two bars. Keeps your menu, launchers and tray on the top bar."""
import os, subprocess

def q(*a):
    return subprocess.run(["xfconf-query", "-c", "xfce4-panel", *a], capture_output=True, text=True).stdout

def put(path, kind, value):
    q("-p", path, "-n", "-t", kind, "-s", str(value))

def numbers(path):
    return [int(x) for x in q("-p", path).splitlines() if x.strip().isdigit()]

def array(path, kind, values):
    args = ["-p", path, "-n", "--force-array"]
    for v in values:
        args += ["-t", kind, "-s", str(v)]
    q(*args)

names, commands = {}, {}
for line in q("-l", "-v").splitlines():
    p = line.split()
    if len(p) > 1 and p[0].startswith("/plugins/plugin-"):
        parts = p[0].split("/")
        num = int(parts[2].split("-")[1])
        if len(parts) == 3:
            names[num] = p[1]
        elif parts[3] == "command":
            commands[num] = p[1]
last = max(names, default=0)

def add(name):
    global last
    last += 1
    names[last] = name
    put(f"/plugins/plugin-{last}", "string", name)
    return last

def sep(expand=False, line=False):
    i = add("separator")
    put(f"/plugins/plugin-{i}/expand", "bool", str(expand).lower())
    put(f"/plugins/plugin-{i}/style", "uint", int(line))
    return i

def meter(script):
    path = os.path.expanduser("~/.local/bin/" + script)
    num = next((i for i, c in commands.items() if c == path), None) or add("genmon")
    put(f"/plugins/plugin-{num}/command", "string", path)
    put(f"/plugins/plugin-{num}/use-label", "bool", "false")
    put(f"/plugins/plugin-{num}/update-period", "int", 1000)
    folder = os.path.expanduser("~/.config/xfce4/panel")
    os.makedirs(folder, exist_ok=True)
    with open(f"{folder}/genmon-{num}.rc", "w") as f:
        f.write(f"Command={path}\nUseLabel=0\nText=\nUpdatePeriod=1000\nFont=Sans 10\n")
    return num

panels = numbers("/panels") or [1]
left_id = 9
top_id = next(p for p in panels if p != left_id)
top = numbers(f"/panels/panel-{top_id}/plugin-ids")
old_left = numbers(f"/panels/panel-{left_id}/plugin-ids")

# keep menu and launchers at the start, tray and status icons at the end
start = [i for i in top if names.get(i) in ("applicationsmenu", "whiskermenu", "launcher", "showdesktop")]
end = [i for i in top if names.get(i) in ("systray", "statusnotifier", "indicator", "notification-plugin")]
disk, ram = meter("bar-disk.sh"), meter("bar-ram.sh")
array(f"/panels/panel-{top_id}/plugin-ids", "int",
      start + [sep(True), disk, ram, sep(True)] + end + [sep(line=True)])
put(f"/panels/panel-{top_id}/position", "string", "p=6;x=0;y=0")
for key, kind, value in (("length", "uint", 100), ("size", "uint", 28), ("icon-size", "uint", 16),
                         ("position-locked", "bool", "true"), ("background-style", "uint", 0)):
    put(f"/panels/panel-{top_id}/{key}", kind, value)

tasks = next((i for i in old_left + top if names.get(i) == "tasklist"), None) or add("tasklist")
for key, value in (("show-labels", "false"), ("grouping", "false"), ("show-handle", "false"),
                   ("show-tooltips", "false"), ("flat-buttons", "true")):
    put(f"/plugins/plugin-{tasks}/{key}", "bool", value)
array(f"/panels/panel-{left_id}/plugin-ids", "int",
      [sep(), sep(True), tasks, sep(True)] + [sep() for _ in range(5)])

# fit the left bar under the top bar on any screen
out = subprocess.run(["xrandr"], capture_output=True, text=True).stdout
height = next(int(l.split()[0].split("x")[1].rstrip("i")) for l in out.splitlines() if "*" in l)
usable = height - 28
p = f"/panels/panel-{left_id}"
put(p + "/position", "string", f"p=8;x=0;y={28 + usable // 2}")
for key, kind, value in (("mode", "uint", 1), ("size", "uint", 28), ("icon-size", "uint", 16),
                         ("length", "uint", -(-usable * 100 // height)), ("position-locked", "bool", "true"),
                         ("autohide-behavior", "uint", 0), ("enable-struts", "bool", "true"),
                         ("background-style", "uint", 1)):
    put(f"{p}/{key}", kind, value)
array(p + "/background-rgba", "double", [0, 0, 0, 1])
array("/panels", "int", [x for x in panels if x != left_id] + [left_id])
