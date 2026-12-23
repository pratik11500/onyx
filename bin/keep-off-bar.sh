#!/bin/bash
BAR=28
while sleep 0.5; do
    id=$(xdotool getactivewindow 2>/dev/null) || continue
    info=$(xprop -id "$id" _NET_WM_WINDOW_TYPE _NET_WM_STATE _GTK_FRAME_EXTENTS 2>/dev/null)
    echo "$info" | grep -qE 'TYPE_DESKTOP|TYPE_DOCK|STATE_FULLSCREEN|STATE_MAXIMIZED_HORZ' && continue
    edge=$(echo "$info" | awk -F'[=,]' '/_GTK_FRAME_EXTENTS.*=/{print $2+0}')
    edge=${edge:-0}
    eval "$(xdotool getwindowgeometry --shell "$id" 2>/dev/null)"
    if [ $((X + edge)) -lt $BAR ]; then
        wmctrl -i -r "$id" -e "0,$((BAR - edge)),-1,-1,-1"
    fi
done
