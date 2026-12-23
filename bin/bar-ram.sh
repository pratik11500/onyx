#!/bin/bash
export LC_ALL=C.UTF-8
NUDGE=3
read used pct <<< $(free -m | awk '/^Mem:/{printf "%.1f %d", $3/1024, $3*100/$2}')
n=$(( (pct + 10) / 20 ))
full="▰▰▰▰▰"; empty="▱▱▱▱▱"
printf "<txt><span font_family='monospace'>%26s<span foreground='#d9d7de'>RAM  %s</span> <span foreground='#d9d7de'>%sG %2d%%</span>%${NUDGE}s</span></txt>\n" "" "${full:0:n}${empty:0:5-n}" "$used" "$pct" ""
echo "<tool>RAM in use</tool>"
echo "<txtclick>python3 $HOME/.local/bin/sysdrop.py ram</txtclick>"
