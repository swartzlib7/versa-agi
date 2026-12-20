#!/bin/bash
# Contact Watch: the mailbox watcher with no model.
#   bash contact_watch.sh status
#   bash contact_watch.sh run [--dry-run]
# Every command: bash contact_watch.sh --help
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${VERSA_HARNESS_VENV:-/usr/local/lib/versa-agi/venv}/bin/python"
[ -x "$PY" ] || PY="python3"
exec "$PY" -B "$HERE/contact_watch_cli.py" "$@"
