#!/bin/bash
# Click through the real window with a real mouse, on a display of its own:
# tests/container.sh tests/window.sh. Pictures go to $1.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -e /dev/snd ]; then echo "Run this with tests/container.sh tests/window.sh" >&2; exit 1; fi
if [ -z "${AIR_POD_TEST_BUS:-}" ]; then exec env AIR_POD_TEST_BUS=1 dbus-run-session -- "$0" "$@"; fi
shots=${1:-$(mktemp -d)}
export DBUS_SYSTEM_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS DISPLAY=:97
XDG_RUNTIME_DIR=$(mktemp -d); HOME=$(mktemp -d); export XDG_RUNTIME_DIR HOME
trap 'echo "failed at line $LINENO" >&2' ERR
trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
Xvfb :97 -screen 0 1280x800x24 >/dev/null 2>&1 & sleep 1
xfwm4 --compositor=on >/dev/null 2>&1 &
convert -size 1280x800 gradient:'#ff9a76'-'#3d5afe' -swirl 120 "$HOME/bg.png"; hsetroot -fill "$HOME/bg.png" >/dev/null
stalonetray --geometry 1x1-20+4 --icon-size 24 --background '#22252b' >/dev/null 2>&1 & sleep 1
pipewire >/dev/null 2>&1 & sleep 0.5; wireplumber >/dev/null 2>&1 & pipewire-pulse >/dev/null 2>&1 &
for _ in $(seq 50); do pactl info >/dev/null 2>&1 && break; sleep 0.2; done
pactl load-module module-null-sink sink_name=speakers >/dev/null
python3 -m tests.scene & python3 -m airpodcontrol --daemon & sleep 1
python3 -m airpodcontrol --hidden & app=$!
sleep 3

panel() { xdotool search --onlyvisible --name '^Air Pod Control$' 2>/dev/null | head -1; }
phase() { python3 -m airpodcontrol --status | sed -n 's/.*"phase": "\(.*\)",/\1/p'; }
await() { for _ in $(seq 40); do [ "$(phase)" = "$1" ] && { echo "  ok $1"; return; }; sleep 0.2; done; echo "never got to $1, still $(phase)"; import -window root "$shots/failed.png"; exit 1; }
picture() { import -window root "$shots/$1.png"; }
icon() { xdotool mousemove 1248 16 click 1; sleep 0.8; }
press() { # a point inside the panel, from its top left corner
  eval "$(xdotool getwindowgeometry --shell "$(panel)")"; xdotool mousemove $((X + 30 + $1)) $((Y + 30 + $2)) click 1; }

[ -z "$(panel)" ] || { echo "opened without being asked"; exit 1; }
icon; [ -n "$(panel)" ] || { picture failed; echo "the icon did not open the window"; exit 1; }
picture 1-setup
await found; sleep 1; picture 2-found
press 174 461; await connecting || true; picture 3-connecting
await connected; sleep 2; picture 4-connected
[ "$(pactl get-default-sink)" = bluez_output.AA_BB_CC_DD_EE_FF.1 ]
icon; [ -z "$(panel)" ] || { picture failed; echo "the icon did not close the window"; exit 1; }
icon; press 174 468; await ready; sleep 0.5; picture 5-ready
[ "$(pactl get-default-sink)" = speakers ]
xdotool key Escape; sleep 0.8; [ -z "$(panel)" ] || { echo "Escape did not close it"; exit 1; }
kill -0 $app
echo "window ok"
