#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
exec python3 -B "$here/../../code/phase6/collect.py" "$@"
