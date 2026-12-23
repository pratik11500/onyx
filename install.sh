#!/usr/bin/env bash
# onyx installer
#   bash <(curl -fsSL https://raw.githubusercontent.com/pratik11500/onyx/main/install.sh)
# Options: --login  (also darken the login screen and use your wallpaper there)
set -euo pipefail
REPO="pratik11500/onyx"
BIN="$HOME/.local/bin"; AUTO="$HOME/.config/autostart"; DATA="$HOME/.local/share/onyx"
say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mxx\033[0m  %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || die "Run as your normal user, not root."
[ -n "${DISPLAY:-}" ] && command -v xfce4-panel >/dev/null || die "onyx needs a running Xfce (X11) desktop."

SRC="$(cd "$(dirname "${BASH_SOURCE[0]:-.}")" 2>/dev/null && pwd || true)"
if [ ! -f "$SRC/lib/panel.py" ]; then
  say "Downloading onyx"
  TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
  curl -fsSL "https://github.com/$REPO/archive/refs/heads/main.tar.gz" | tar -xz -C "$TMP" --strip-components=1
  SRC="$TMP"
fi

say "Installing packages"
sudo apt-get update -qq || true
sudo apt-get install -y wmctrl xdotool x11-utils x11-xserver-utils python3-gi python3-gi-cairo python3-cairo \
  python3-xlib gir1.2-gtk-3.0 gir1.2-wnck-3.0 gir1.2-atspi-2.0 gir1.2-keybinder-3.0 at-spi2-core \
  xfce4-genmon-plugin pulseaudio-utils pavucontrol upower flameshot

# back up only once, so a second run never overwrites your original desktop
if [ ! -d "$DATA/backup" ]; then
  say "Backing up your current desktop"
  mkdir -p "$DATA/backup"
  cp -r "$HOME/.config/xfce4" "$DATA/backup/xfce4"
  [ -f "$HOME/.config/gtk-3.0/gtk.css" ] && cp "$HOME/.config/gtk-3.0/gtk.css" "$DATA/backup/gtk.css"
fi

say "Copying scripts"
mkdir -p "$BIN" "$AUTO" "$HOME/.config/gtk-3.0"
install -m 755 "$SRC"/bin/* "$BIN/"
cp "$SRC/uninstall.sh" "$DATA/"; cp -r "$SRC/switcher" "$DATA/"

say "Theme and styling"
x() { xfconf-query -c "$1" -p "$2" -n -t "$3" -s "$4"; }
[ -d /usr/share/themes/Mint-Y-Dark-Aqua ] && x xsettings /Net/ThemeName string Mint-Y-Dark-Aqua \
  && x xfwm4 /general/theme string Mint-Y-Dark-Aqua && x xsettings /Net/IconThemeName string Mint-Y-Sand
x xfwm4 /general/use_compositing bool true
CSS="$HOME/.config/gtk-3.0/gtk.css"
touch "$CSS"; sed -i '/ONYX START/,/ONYX END/d' "$CSS"; cat "$SRC/config/gtk.css" >> "$CSS"
grep -q ACCESSIBILITY_ENABLED "$HOME/.xprofile" 2>/dev/null || echo 'export ACCESSIBILITY_ENABLED=1' >> "$HOME/.xprofile"

say "Building the bars"
xfce4-panel --quit || true; sleep 2
python3 "$SRC/lib/panel.py"

say "Autostart and shortcuts"
entry() { printf '[Desktop Entry]\nType=Application\nName=onyx %s\nExec=%s\n' "$1" "$2" > "$AUTO/$1.desktop"; }
entry desk-extras "sh -c \"sleep 4; exec python3 $BIN/desk-extras.py\""
for s in ws-dots dock-preview profile-auto mark-private; do entry "$s" "python3 $BIN/$s.py"; done
entry keep-off-bar "$BIN/keep-off-bar.sh"
key() { x xfce4-keyboard-shortcuts "/commands/custom/$1" string "$2"; }
key "<Super>space" "python3 $BIN/desk-extras.py apps"
key "<Primary><Alt>n" "$BIN/private-window.sh"
key "<Super><Shift>s" "flameshot gui"

say "Installing the Alt+Tab switcher and workspace overview"
bash "$SRC/switcher/install.sh"

say "Starting"
nohup xfce4-panel >/dev/null 2>&1 &
sleep 3
for s in desk-extras ws-dots dock-preview profile-auto mark-private; do
  pkill -f "[.]local/bin/$s[.]py" || true
  ACCESSIBILITY_ENABLED=1 nohup python3 "$BIN/$s.py" > "/tmp/onyx-$s.log" 2>&1 &
done
pkill -f '[k]eep-off-bar.sh' || true
nohup "$BIN/keep-off-bar.sh" >/dev/null 2>&1 &

if [ "${1:-}" = "--login" ]; then
  wall="$(xfconf-query -c xfce4-desktop -l | grep -m1 '/last-image$' | xargs -r xfconf-query -c xfce4-desktop -p || true)"
  if [ -f "$wall" ]; then
    conf=/etc/lightdm/slick-greeter.conf
    [ -f $conf ] && [ ! -f $conf.onyx-bak ] && sudo cp $conf $conf.onyx-bak
    sudo cp "$wall" /usr/share/backgrounds/onyx-login
    printf '[Greeter]\nbackground=/usr/share/backgrounds/onyx-login\ntheme-name=Mint-Y-Dark-Aqua\nicon-theme-name=Mint-Y-Sand\ndraw-grid=false\ndraw-user-backgrounds=false\n' | sudo tee $conf >/dev/null
  fi
fi
say "Done. Log out and back in once."
