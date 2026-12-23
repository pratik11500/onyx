#!/usr/bin/env bash
# Installs wsoverview (Windows-style Task View) for Xfce.
# Run from the folder that contains wsoverview.py and wsapps.py:  bash install.sh
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"

echo "==> Installing dependencies"
sudo apt install -y wmctrl python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-gdkpixbuf-2.0 x11-utils gir1.2-keybinder-3.0

echo "==> Installing script"
mkdir -p "$HOME/.local/bin" "$HOME/.config/autostart" "$HOME/.cache/wsoverview"
install -m 755 "$DIR/wsoverview.py" "$HOME/.local/bin/wsoverview"
install -m 755 "$DIR/wsapps.py" "$HOME/.local/bin/wsapps"
# Alt+Shift+W only pokes the running helper, so nothing has to start up
cat > "$HOME/.local/bin/wsopen" << 'EOF'
#!/bin/sh
pkill -USR2 -f '[p]ython3 .*bin/wsapps$' || exec "$HOME/.local/bin/wsoverview" show
EOF
chmod 755 "$HOME/.local/bin/wsopen"

SETTINGS="$HOME/.config/wsoverview/settings.ini"
if [ ! -f "$SETTINGS" ]; then
  mkdir -p "$(dirname "$SETTINGS")"
  cat > "$SETTINGS" << 'EOF'
# After changing anything here, run:  bash install.sh
[shortcuts]
# apps and workspaces need <Alt>, <Super> or <Control> (no <Shift>)
apps = <Alt>Tab
workspaces = <Alt>w
overview = <Alt><Shift>w

[look]
# theme: black or frost
theme = black
# card_size: 0.5 to 1.4     tilt: 0 (level) to 0.8
card_size = 1.0
tilt = 0.30

[speed]
# spin_speed: higher is faster. The other two are in milliseconds.
spin_speed = 28
add_remove_ms = 280
open_ms = 170
EOF
fi
OVERVIEW_KEY="$(python3 -c 'import configparser,sys
c=configparser.ConfigParser(interpolation=None,inline_comment_prefixes=("#",";"))
c.read(sys.argv[1])
print(c.get("shortcuts","overview",fallback="") or "<Alt><Shift>w")' "$SETTINGS" 2>/dev/null || echo "<Alt><Shift>w")"
OLD_KEY_FILE="$HOME/.config/wsoverview/overview.key"

echo "==> Stopping old helper"
pkill -f "wsoverview daemon" 2>/dev/null || true
pkill -f "bin/wsapps" 2>/dev/null || true

echo "==> Autostart at login"
cat > "$HOME/.config/autostart/wsoverview-daemon.desktop" << EOF
[Desktop Entry]
Type=Application
Name=Workspace Overview Snapshots
Exec=$HOME/.local/bin/wsoverview daemon
X-GNOME-Autostart-enabled=true
EOF
cat > "$HOME/.config/autostart/wsapps.desktop" << EOF
[Desktop Entry]
Type=Application
Name=Alt+Tab Switcher
Exec=$HOME/.local/bin/wsapps
X-GNOME-Autostart-enabled=true
EOF

echo "==> Shortcuts: Alt+Shift+W (overview), Alt+W (workspaces), Alt+Tab (apps)"
KS="xfce4-keyboard-shortcuts"
# undo the earlier Super+Tab / Super+W bindings so those keys work normally again
xfconf-query -c $KS -p "/commands/custom/<Super>Tab" -r 2>/dev/null || true
xfconf-query -c $KS -p "/commands/custom/<Super>w" -r 2>/dev/null || true
xfconf-query -c $KS -p "/xfwm4/custom/<Super>Tab" -r 2>/dev/null || true
[ -f "$OLD_KEY_FILE" ] && xfconf-query -c $KS -p "/commands/custom/$(cat "$OLD_KEY_FILE")" -r 2>/dev/null || true
xfconf-query -c $KS -n -t string \
  -p "/commands/custom/$OVERVIEW_KEY" -s "$HOME/.local/bin/wsopen"
echo "$OVERVIEW_KEY" > "$OLD_KEY_FILE"
# The helper grabs Alt+W itself, so free the old commands. Also take Alt+Tab away from the normal Xfce switcher
xfconf-query -c $KS -p "/commands/custom/<Alt>q" -r 2>/dev/null || true
xfconf-query -c $KS -p "/commands/custom/<Alt>w" -r 2>/dev/null || true
xfconf-query -c $KS -p "/xfwm4/custom/<Alt>Tab" -r 2>/dev/null || true
xfconf-query -c $KS -p "/xfwm4/custom/<Alt><Shift>Tab" -r 2>/dev/null || true
xfconf-query -c $KS -p "/xfwm4/custom/<Alt><Shift>ISO_Left_Tab" -r 2>/dev/null || true

echo "==> Starting helper"
nohup "$HOME/.local/bin/wsoverview" daemon >/dev/null 2>&1 &
sleep 1
nohup "$HOME/.local/bin/wsapps" >/dev/null 2>&1 &

echo "==> Capturing previews of windows on other desktops (screen may flick through your desktops once)"
sleep 1
"$HOME/.local/bin/wsoverview" warmup || true

echo
echo "Done. Wait ~5 seconds, then press Alt+Shift+W (overview), Alt+W (workspaces) or Alt+Tab (apps)."
