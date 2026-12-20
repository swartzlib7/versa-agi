#!/bin/bash
# Send one message from a mailbox.
#   bash send_email.sh <mailbox> --to <address> --subject "Subject" (--body "Text" | --body-file FILE)
#        [--cc <address>] [--bcc <address>] [--attach FILE] [--html] [--credential REFERENCE] [--json]
# Text of more than a line goes in a file: --body-file. Every other command of
# the library is in email_cli.py, in this folder: python3 email_cli.py --help
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${VERSA_HARNESS_VENV:-/usr/local/lib/versa-agi/venv}/bin/python"
[ -x "$PY" ] || PY="python3"

if [ $# -lt 1 ] || [ "${1#-}" != "$1" ]; then
    echo "ERROR: No mailbox was given." >&2
    echo "NEXT: bash send_email.sh <mailbox> --to <address> --subject \"Subject\" --body-file FILE" >&2
    exit 2
fi
MAILBOX="$1"
shift

exec "$PY" -B "$HERE/email_cli.py" send "$MAILBOX" "$@"
