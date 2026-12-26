#!/usr/bin/env bash
# Historical entry point. See tests/lab.py --help.
set -eu
exec python3 -I "$(dirname "$0")/lab.py" "$@"
