#!/bin/bash
# The whole path, from finding AirPods to sound moving over, on a private bus
# and a private PipeWire. Run it in a container: tests/container.sh flow
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -e /dev/snd ]; then echo "This would take over your sound card. Use tests/container.sh flow" >&2; exit 1; fi
if [ -z "${AIR_POD_TEST_BUS:-}" ]; then exec env AIR_POD_TEST_BUS=1 dbus-run-session -- "$0"; fi
export DBUS_SYSTEM_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS
XDG_RUNTIME_DIR=$(mktemp -d); HOME=$(mktemp -d); export XDG_RUNTIME_DIR HOME
trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
pipewire >"$HOME/pw.log" 2>&1 & sleep 0.5
wireplumber >"$HOME/wp.log" 2>&1 &
pipewire-pulse >"$HOME/pulse.log" 2>&1 &
for _ in $(seq 50); do pactl info >/dev/null 2>&1 && break; sleep 0.2; done
for name in speakers other; do pactl load-module module-null-sink sink_name=$name >/dev/null; done
for name in webcam line-in; do pactl load-module module-null-sink sink_name=$name media.class=Audio/Source/Virtual >/dev/null; done
pactl set-default-source webcam
python3 -m unittest -v tests.test_players tests.test_flow
