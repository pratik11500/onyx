#!/bin/bash
export LC_ALL=C.UTF-8
# storage meter
read used pct <<< $(df -BG --output=used,pcent / | awk 'NR==2{print $1+0, $2+0}')
n=$(( (pct + 10) / 20 ))
full="▰▰▰▰▰"; empty="▱▱▱▱▱"
printf "<txt><span font_family='monospace'><span foreground='#d9d7de'>DISK %s</span> <span foreground='#d9d7de'>%3sG %2d%%</span>%26s</span></txt>\n" "${full:0:n}${empty:0:5-n}" "$used" "$pct" ""
echo "<tool>$(df -h --output=avail / | tail -1 | tr -d ' ') free on system drive</tool>"
echo "<txtclick>python3 $HOME/.local/bin/sysdrop.py disk</txtclick>"
# disk breakdown is counted in the background, at most every 30 minutes
m="${XDG_RUNTIME_DIR:-/tmp}/sysdrop.started"
[ -n "$(find "$m" -mmin -30 2>/dev/null)" ] || { touch "$m"; nice python3 "$HOME/.local/bin/sysdrop.py" scan >/dev/null 2>&1 & }
