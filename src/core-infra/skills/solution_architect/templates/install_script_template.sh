#!/bin/bash
# {STACK_NAME}: set-up script
#
# Purpose:      {PURPOSE}
# Written:      {DATE}
# Written for:  {OS_ID} {OS_VERSION} ({ARCH})
# Runs as:      {your own account | root}
# Installs:     {COMPONENT_1} {VERSION_1}, {COMPONENT_2} {VERSION_2}
# Take out:     see the end of this file
#
# It asks no question, can be run twice, and stops at the first error.

set -euo pipefail

ok()   { echo "OK    $1"; }
fail() { echo "FAIL  $1" >&2; exit 1; }

# --- The machine this was written for --------------------------------
. /etc/os-release
[ "${ID}" = "{OS_ID}" ] && [ "${VERSION_ID}" = "{OS_VERSION}" ] \
    || fail "Written for {OS_ID} {OS_VERSION}; this is ${ID} ${VERSION_ID}."
[ "$(uname -m)" = "{ARCH}" ] || fail "Written for {ARCH}; this is $(uname -m)."

# Only when a step below needs root. Leave it out otherwise.
# [ "$(id -u)" -eq 0 ] || fail "This script needs root."

AVAIL_MB=$(df -m "${HOME}" | awk 'NR==2 {print $4}')
[ "${AVAIL_MB}" -ge {NEEDED_MB} ] || fail "Free disk ${AVAIL_MB} MB, needed {NEEDED_MB} MB."
ok "Machine checked"

# --- Step 1: {COMPONENT_1} {VERSION_1} --------------------------------
# Skip when it is already there in the right version.
if command -v {program_1} >/dev/null 2>&1 && {program_1} --version | grep -q "{VERSION_1}"; then
    ok "{COMPONENT_1} {VERSION_1} already here"
else
    # A file from the web: download it, check it, then use it. Never pipe it into a shell.
    #   curl -fL -o "${HOME}/.cache/{file}" "{url}"
    #   echo "{sha256}  ${HOME}/.cache/{file}" | sha256sum -c -
    {install commands}
    {program_1} --version | grep -q "{VERSION_1}" || fail "{COMPONENT_1} did not install"
    ok "{COMPONENT_1} {VERSION_1} installed"
fi

# --- Step 2: {COMPONENT_2} {VERSION_2} --------------------------------
{same shape as step 1}

# --- Step 3: settings and start ---------------------------------------
{write settings files, set owners and modes, start the service}

# --- Check ------------------------------------------------------------
{one command per part that proves it answers, each followed by ok or fail}

echo "Done: {COMPONENT_1} {VERSION_1}, {COMPONENT_2} {VERSION_2}. Port: {port}."

# --- Take out (not run; the steps in order) ---------------------------
# {stop the service}
# {remove the packages or folders this script added}
# {remove the settings files it wrote}
