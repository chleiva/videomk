#!/bin/bash
# Renders html/*.html (run python3 gen.py first) with headless Google Chrome at deviceScaleFactor 2, then jpg.py writes JPEGs under 300 KB into ..
# Needs Pillow: the repo .venv (PY env var overrides).
set -e
cd "$(dirname "$0")"
CH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PY="${PY:-$PWD/../../../../.venv/bin/python}"; [ -x "$PY" ] || PY=/Users/chleiva/code/videomk/.venv/bin/python
TMP=$(mktemp -d)
while read n w h; do
  [ -n "$n" ] && "$CH" --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=2 --window-size=$w,$h --screenshot="$TMP/$n.png" "file://$PWD/html/$n.html" >/dev/null 2>&1
done < html/phone.txt
"$PY" jpg.py "$TMP" ..
rm -rf "$TMP"
