#!/bin/bash
# tests/container.sh unit | flow | pulse | <command>   runs it in Debian 13
set -euo pipefail
cd "$(dirname "$0")/.."
docker build -q -t air-pod-control-test - < tests/Containerfile >/dev/null
case "${1:-}" in
  unit) set -- python3 -m unittest -v tests.test_unit ;;
  flow) set -- tests/flow.sh ;;
  pulse) set -- tests/pulse.sh ;;
esac
exec docker run --rm --init -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/src:ro" -w /src air-pod-control-test "$@"
