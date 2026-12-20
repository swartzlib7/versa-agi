#!/bin/bash
# List the mail of one mailbox.
#   bash check_email.sh <mailbox> [--unread] [--limit 20] [--folder INBOX] [--credential REFERENCE] [--json]
# Without --unread it lists the newest messages. Every other command of the
# library is in email_cli.py, in this folder: python3 email_cli.py --help
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${VERSA_HARNESS_VENV:-/usr/local/lib/versa-agi/venv}/bin/python"
[ -x "$PY" ] || PY="python3"

if [ $# -lt 1 ] || [ "${1#-}" != "$1" ]; then
    echo "ERROR: No mailbox was given." >&2
    echo "NEXT: bash check_email.sh <mailbox> [--unread] [--limit 20] [--folder INBOX]" >&2
    exit 2
fi
MAILBOX="$1"
shift

COMMAND="recent"
REST=()
for ARGUMENT in "$@"; do
    if [ "$ARGUMENT" = "--unread" ]; then
        COMMAND="unread"
    else
        REST+=("$ARGUMENT")
    fi
done

exec "$PY" -B "$HERE/email_cli.py" "$COMMAND" "$MAILBOX" ${REST[@]+"${REST[@]}"}
