#!/bin/bash
b=$(command -v helium || command -v helium-browser || command -v chromium || command -v google-chrome) || { notify-send "Browser not found"; exit 1; }
d=$(mktemp -d)
"$b" --incognito --user-data-dir="$d" --class=private-window --no-first-run
rm -rf "$d"
