#!/bin/bash
# Print the release page for version $1, from CHANGELOG.md. Fails if it has no entry.
set -euo pipefail
cd "$(dirname "$0")/.."
news=$(awk -v v="## $1" '$0 == v {on = 1; next} /^## / {on = 0} on && /^- /' CHANGELOG.md)
[ -n "$news" ] || { echo "CHANGELOG.md says nothing about $1" >&2; exit 1; }
at=https://github.com/grandtashworth/air-pod-control/releases/download/v$1
cat <<END
$news

### Install or update

[Add the repository once](https://grandtashworth.github.io/air-pod-control/) and new versions arrive with your system updates. Or take a single file:

| | |
|---|---|
| Debian 12+, Ubuntu 24.04+ | [air-pod-control.deb]($at/air-pod-control.deb), then \`sudo apt install ./air-pod-control.deb\` |
| Fedora | [air-pod-control.rpm]($at/air-pod-control.rpm), then \`sudo dnf install ./air-pod-control.rpm\` |

Run it from the folder you downloaded to. New here? [Start with the project page](https://github.com/grandtashworth/air-pod-control#readme).
END
