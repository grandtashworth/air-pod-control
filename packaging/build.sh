#!/bin/bash
# Make the .deb and .rpm in dist/. Needs docker, or nfpm on the PATH.
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' airpodcontrol/__init__.py)
export VERSION
rm -rf build/airpodcontrol; mkdir -p build/airpodcontrol dist
cp airpodcontrol/*.py build/airpodcontrol/
rm -f dist/air-pod-control*
for kind in deb rpm; do
  args=(package --config packaging/nfpm.yaml --packager "$kind" --target dist/)
  if command -v nfpm >/dev/null; then
    nfpm "${args[@]}"
  else
    docker run --rm -u "$(id -u):$(id -g)" -e VERSION -v "$PWD:/w" -w /w goreleaser/nfpm:v2.49.2 "${args[@]}"
  fi
done
(cd dist && sha256sum air-pod-control* >SHA256SUMS)
ls -l dist
