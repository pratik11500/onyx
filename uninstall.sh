#!/usr/bin/env bash
# Removes onyx and restores the desktop saved before the first install.
BIN="$HOME/.local/bin"; DATA="$HOME/.local/share/onyx"
[ -f "$DATA/switcher/uninstall.sh" ] && bash "$DATA/switcher/uninstall.sh"
for s in desk-extras ws-dots dock-preview profile-auto mark-private popup power-menu sysdrop; do
  pkill -f "[.]local/bin/$s[.]py"; rm -f "$BIN/$s.py" "$HOME/.config/autostart/$s.desktop"
done
pkill -f '[k]eep-off-bar.sh'
rm -f "$BIN"/{keep-off-bar.sh,private-window.sh,bar-disk.sh,bar-ram.sh} "$HOME/.config/autostart/keep-off-bar.desktop"
sed -i '/ACCESSIBILITY_ENABLED/d' "$HOME/.xprofile" 2>/dev/null
if [ -d "$DATA/backup/xfce4" ]; then
  xfce4-panel --quit; pkill xfconfd; sleep 1
  rm -rf "$HOME/.config/xfce4" && cp -r "$DATA/backup/xfce4" "$HOME/.config/xfce4"
  if [ -f "$DATA/backup/gtk.css" ]; then cp "$DATA/backup/gtk.css" "$HOME/.config/gtk-3.0/gtk.css"
  else rm -f "$HOME/.config/gtk-3.0/gtk.css"; fi
fi
c=/etc/lightdm/slick-greeter.conf
[ -f $c.onyx-bak ] && sudo mv $c.onyx-bak $c
rm -rf "$DATA" "$HOME/.cache/sysdrop.scan"
echo "Removed. Log out and back in."
