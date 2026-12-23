#!/usr/bin/env bash
# Removes the switcher and gives Xfce its normal shortcuts back:  bash uninstall.sh
KS="xfce4-keyboard-shortcuts"
CONF="$HOME/.config/wsoverview"

pkill -f '[b]in/wsapps$' 2>/dev/null
pkill -f '[b]in/wsoverview daemon' 2>/dev/null

[ -f "$CONF/overview.key" ] && xfconf-query -c $KS -p "/commands/custom/$(cat "$CONF/overview.key")" -r 2>/dev/null
for key in "<Alt><Shift>w" "<Alt>w" "<Alt>q"; do
  xfconf-query -c $KS -p "/commands/custom/$key" -r 2>/dev/null
done

xfconf-query -c $KS -n -t string -p "/xfwm4/custom/<Alt>Tab" -s cycle_windows_key
xfconf-query -c $KS -n -t string -p "/xfwm4/custom/<Alt><Shift>Tab" -s cycle_reverse_windows_key
xfconf-query -c $KS -n -t string -p "/xfwm4/custom/<Super>Tab" -s switch_window_key

rm -f "$HOME/.local/bin/wsoverview" "$HOME/.local/bin/wsapps" "$HOME/.local/bin/wsopen"
rm -f "$HOME/.config/autostart/wsoverview-daemon.desktop" "$HOME/.config/autostart/wsapps.desktop"
rm -rf "$HOME/.cache/wsoverview" "$CONF"
echo "Removed. Alt+Tab is back to the normal Xfce switcher."
