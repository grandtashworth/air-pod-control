#!/bin/bash
# The same routing on a real PulseAudio, which restores choices by itself.
# Run it in a container: tests/container.sh pulse
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -e /dev/snd ]; then echo "This would take over your sound card. Use tests/container.sh pulse" >&2; exit 1; fi
XDG_RUNTIME_DIR=$(mktemp -d); HOME=$(mktemp -d); export XDG_RUNTIME_DIR HOME
trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
pulseaudio -n --daemonize=no --exit-idle-time=-1 -L module-native-protocol-unix -L module-stream-restore \
  -L "module-null-sink sink_name=dead" -L "module-null-sink sink_name=speakers" -L "module-null-sink sink_name=desk" \
  -L module-default-device-restore -L module-rescue-streams >"$HOME/pulse.log" 2>&1 &
for _ in $(seq 50); do pactl info >/dev/null 2>&1 && break; sleep 0.2; done
pactl info | grep -q "Server Name: pulseaudio" || { cat "$HOME/pulse.log"; exit 1; }
AIR_POD_TEST_PULSE=1 python3 -m unittest -v tests.test_pulse
