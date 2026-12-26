#!/bin/bash
# The second half of installed.sh: start the installed program.
set -euo pipefail
cd /
air-pod-control --version
XDG_RUNTIME_DIR=$(mktemp -d); export XDG_RUNTIME_DIR
export QT_QPA_PLATFORM=offscreen
# D-Bus has to start the service by itself; with no bluetoothd it must say so.
dbus-run-session -- bash -euc '
  export DBUS_SYSTEM_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS
  dbus-update-activation-environment DBUS_SYSTEM_BUS_ADDRESS
  air-pod-control --status | tee /tmp/status
  grep -q "\"phase\": \"no-bluetooth\"" /tmp/status
  air-pod-control --hidden & pid=$!
  sleep 3
  timeout 10 air-pod-control # asks the first one to open its window
  sleep 2
  kill $pid
  for _ in $(seq 20); do kill -0 $pid 2>/dev/null || exit 0; sleep 0.2; done
  echo "did not quit when asked"; kill -9 $pid; exit 1
'
echo "installed and running"
