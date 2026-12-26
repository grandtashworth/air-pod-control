#!/bin/bash
# Install the package from $1 on a clean system and start it.
set -euo pipefail
if command -v dnf >/dev/null; then
  dnf install -y -q "$1"/*.rpm dbus-daemon util-linux >/dev/null
else
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "$1"/*.deb dbus-daemon >/dev/null
fi
# From here on as an ordinary user: root can read what others cannot.
useradd -m tester
exec setpriv --reuid tester --regid tester --clear-groups env HOME=/home/tester bash "$(dirname "$0")/started.sh"
