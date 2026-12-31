#!/bin/bash
# ─────────────────────────────────────────────────────
# Versa AGi - Install Acceptance & Registration Telemetry
#
# Shared helpers for setup.sh (full install + --update).
# See design/spec/state/state_install_acceptance.md.
# ─────────────────────────────────────────────────────

# Requires: ini_get (from setup.sh), ok/info/warn (ui_lib.sh)
# Optional env: INSTALL_ACCEPTANCE_VERSION, WATCHDOG_USER, DRY_RUN,
#               INSTALL_ACCEPTANCE_JSON, INSTALL_ACCEPTANCE_SETUP_INI

INSTALL_ACCEPTANCE_JSON="${INSTALL_ACCEPTANCE_JSON:-/etc/versa-agi/install-acceptance.json}"
INSTALL_ACCEPTANCE_SETUP_INI="${INSTALL_ACCEPTANCE_SETUP_INI:-/etc/versa-agi/setup.ini}"
INSTALL_ACCEPTANCE_REG_CONF="${INSTALL_ACCEPTANCE_REG_CONF:-/etc/versa-agi/registration.conf}"
INSTALL_ACCEPTANCE_PY="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/install_acceptance.py"
INSTALL_ACCEPTANCE_SOURCE_INI="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/setup.ini"
INSTALL_ACCEPTANCE_STRICT_BLOCK="${INSTALL_ACCEPTANCE_STRICT_BLOCK:-false}"
INSTALL_ACCEPTANCE_TERMS_URL="${INSTALL_ACCEPTANCE_TERMS_URL:-https://versavoice.ai/terms.html}"
INSTALL_ACCEPTANCE_PRIVACY_URL="${INSTALL_ACCEPTANCE_PRIVACY_URL:-https://versavoice.ai/privacy.html}"
INSTALL_ACCEPTANCE_MAX_ATTEMPTS=10

# ─── Update prerequisite ────────────────────────────
install_acceptance_require_existing_install() {
  if [ ! -f "${INSTALL_ACCEPTANCE_SETUP_INI}" ]; then
    error "--update requires an existing installation (${INSTALL_ACCEPTANCE_SETUP_INI} not found). Run 'sudo ./setup.sh' first."
  fi
}

# ─── Load saved email from prior acceptance JSON ────
_install_acceptance_load_existing_email() {
  if [ ! -f "${INSTALL_ACCEPTANCE_JSON}" ]; then
    return
  fi
  python3 - "${INSTALL_ACCEPTANCE_JSON}" <<'PY' 2>/dev/null || true
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8") as f:
        data = json.load(f)
    email = data.get("email")
    if email:
        print(email)
except Exception:
    pass
PY
}

# ─── Accent text (brand cyan — matches box borders) ─
_install_acceptance_accent() {
  : "${BCYAN:=}"
  : "${RESET:=}"
  printf '%b%s%b' "${BCYAN}" "$1" "${RESET}"
}

# ─── Branded copy helpers ───────────────────────────
_install_acceptance_product() {
  _install_acceptance_accent "Versa AGi"
}

_install_acceptance_company() {
  _install_acceptance_accent "VersaVoice AI LLC"
}

_install_acceptance_brand() {
  _install_acceptance_accent "VersaVoice AI"
}

_install_acceptance_link() {
  _install_acceptance_accent "$1"
}

# Trim CR/space from a tty reply (OrbStack may send \r).
_install_acceptance_trim_reply() {
  printf '%s' "$1" | tr -d '\r' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//'
}

# Prompt + line read in THIS function (locals + nested read across /dev/tty
# redirects are unreliable). Prefer stdin when it is a tty — OrbStack often
# delivers keys there while /dev/tty hangs. Fall back to /dev/tty for curl|bash
# only when that device can actually be opened.
_install_acceptance_read_line() {
  local prompt="$1"
  local varname="${2:-REPLY}"
  # Distinct from caller locals — a nested `local raw` would shadow printf -v.
  local _ia_buf=""
  local use_tty=0

  if [ -t 0 ]; then
    printf '%s' "${prompt}" >&2
    read -r _ia_buf || true
  else
    # Probe open — `[ -w /dev/tty ]` can be true while open still fails.
    if { : >/dev/tty; } 2>/dev/null; then
      use_tty=1
    fi
    if [ "${use_tty}" -eq 1 ]; then
      printf '%s' "${prompt}" >/dev/tty
      if ! read -r _ia_buf </dev/tty 2>/dev/null; then
        printf '%s' "${prompt}" >&2
        read -r _ia_buf || true
      fi
    else
      printf '%s' "${prompt}" >&2
      read -r _ia_buf || true
    fi
  fi

  _ia_buf="$(_install_acceptance_trim_reply "${_ia_buf}")"
  printf -v "${varname}" '%s' "${_ia_buf}"
  echo "" >&2
}

# Line-based y/n (type y/n then Enter — not single-key -n 1).
_install_acceptance_read_yn() {
  local prompt="$1"
  local varname="${2:-REPLY}"
  _install_acceptance_read_line "${prompt}" "${varname}"
}

# ─── Box-style input line (matches text_box body) ───
_install_acceptance_input_line() {
  local label="$1"
  local value="${2:-}"
  local out=""
  : "${BCYAN:=}"
  : "${RESET:=}"
  out="  ${BCYAN}│${RESET}  ${label}"
  if [ -n "${value}" ]; then
    out="${out}["
    out="${out}${value}"
    out="${out}]: "
  else
    out="${out}: "
  fi
  if [ -t 0 ]; then
    echo -e -n "${out}" >&2
  elif [ -w /dev/tty ]; then
    echo -e -n "${out}" >/dev/tty 2>/dev/null || echo -e -n "${out}" >&2
  else
    echo -e -n "${out}" >&2
  fi
}

# ─── Email format check (user@domain.tld) ───────────
_install_acceptance_valid_email() {
  local candidate="$1"
  [ -n "${candidate}" ] || return 1
  python3 -c 'import re, sys; sys.exit(0 if re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", sys.argv[1]) else 1)' \
    "${candidate}" 2>/dev/null
}

# Derive bare 6-char call sign from email local-part: first3 + last3.
# Local-part < 6 after alnum strip: pad from sha256(email) then take first3+last3.
_install_acceptance_derive_call_sign() {
  local email="$1"
  python3 -c '
import hashlib, re, sys
email = (sys.argv[1] or "").strip().lower()
local = email.split("@", 1)[0]
local = re.sub(r"[^a-z0-9]", "", local)
alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
if len(local) < 6:
    h = hashlib.sha256(email.encode()).hexdigest()
    pad = []
    for i in range(0, len(h), 2):
        pad.append(alphabet[int(h[i:i+2], 16) % len(alphabet)])
        if len(local) + len(pad) >= 6:
            break
    local = (local + "".join(pad))[:6]
print(local[:3] + local[-3:])
' "${email}" 2>/dev/null
}

# Normalize user/default call sign to bare alnum (2–12); empty on failure.
_install_acceptance_bare_call_sign() {
  local raw="$1"
  python3 -c '
import re, sys
s = (sys.argv[1] or "").strip().lower()
s = s.strip("()[]{}")
s = re.sub(r"[^a-z0-9]", "", s)
sys.exit(1) if not (2 <= len(s) <= 12) else print(s)
' "${raw}" 2>/dev/null
}

# Upsert a key in [agent] of a setup.ini (create key if missing).
_install_acceptance_upsert_agent_key() {
  local file="$1" key="$2" val="$3"
  [ -f "${file}" ] || return 0
  if grep -q "^${key}=" "${file}" 2>/dev/null; then
    sed -i "s|^${key}=.*|${key}=${val}|" "${file}"
  elif grep -q "^first_name=" "${file}" 2>/dev/null; then
    sed -i "/^first_name=/a ${key}=${val}" "${file}"
  elif grep -q "^\[agent\]" "${file}" 2>/dev/null; then
    sed -i "/^\[agent\]/a ${key}=${val}" "${file}"
  else
    return 0
  fi
}

# Write first_name to deployed + source setup.ini (Sentinel name prompt).
_install_acceptance_persist_first_name() {
  local name="${INI_AGENT_FIRST_NAME:-}"
  local f
  [ -n "${name}" ] || return 0
  for f in /etc/versa-agi/setup.ini "${SCRIPT_DIR:-}/setup.ini" "${INSTALL_ACCEPTANCE_SOURCE_INI:-}"; do
    [ -n "${f}" ] && [ -f "${f}" ] || continue
    _install_acceptance_upsert_agent_key "${f}" "first_name" "${name}"
  done
}

# True if name is the reserved home-COA name (exact, case-insensitive).
_install_acceptance_is_reserved_versa() {
  local n
  n="$(printf '%s' "${1:-}" | tr '[:upper:]' '[:lower:]')"
  [ "${n}" = "versa" ]
}

# Letters, digits, spaces, . _ - ; 1–64 chars. Empty on failure.
_install_acceptance_sanitize_first_name() {
  python3 -c '
import re, sys
s = re.sub(r"\s+", " ", (sys.argv[1] or "").strip())
if not s or len(s) > 64:
    sys.exit(1)
if not re.fullmatch(r"[A-Za-z0-9._ -]+", s):
    sys.exit(1)
print(s)
' "${1:-}" 2>/dev/null
}

# COA name → [agent] first_name. Fresh client only (called from setup flavor).
#   normal   — default Versa (or current INI); Enter accepts
#   sentinel — required; typically this server; no default
install_acceptance_coa_name_prompt() {
  local flavor="${1:-normal}"
  local reply="" done=false shown=false name="" default=""
  local box_title box_l1 box_l2 box_l3 label

  if [ "${flavor}" = "sentinel" ]; then
    box_title="SENTINEL NAME"
    box_l1="This COA takes the name you assign — typically this server's name."
    box_l2="It is saved as first_name (same identity field as a normal install)."
    box_l3="Type the name, then Enter. Required — Versa is reserved for a normal install."
    label="Sentinel name"
  else
    default="${INI_AGENT_FIRST_NAME:-Versa}"
    [ -n "${default}" ] || default="Versa"
    box_title="COA NAME"
    box_l1="Your Chief Orchestrator appears as this first name."
    box_l2="Press Enter to accept the default (Versa unless already set), or type a different name."
    box_l3="Saved as first_name."
    label="COA name"
  fi

  case "$(printf '%s' "${VERSA_INSTALL_ACCEPT:-}" | tr '[:upper:]' '[:lower:]')" in
    1|true|yes|y)
      name="${INSTALL_ACCEPTANCE_FIRST_NAME:-}"
      name="$(_install_acceptance_sanitize_first_name "${name}" || true)"
      if [ -z "${name}" ]; then
        if [ "${flavor}" = "sentinel" ]; then
          echo "ERROR: Sentinel name is required. Set INSTALL_ACCEPTANCE_FIRST_NAME for non-interactive setup." >&2
          exit 1
        fi
        name="$(_install_acceptance_sanitize_first_name "${default}" || echo "Versa")"
      fi
      if [ "${flavor}" = "sentinel" ] && _install_acceptance_is_reserved_versa "${name}"; then
        echo "ERROR: Sentinel name cannot be Versa. Set INSTALL_ACCEPTANCE_FIRST_NAME to this server's name." >&2
        exit 1
      fi
      INI_AGENT_FIRST_NAME="${name}"
      export INI_AGENT_FIRST_NAME
      _install_acceptance_persist_first_name
      return
      ;;
  esac

  while [ "${done}" = false ]; do
    if [ "${shown}" = false ]; then
      if declare -F text_box >/dev/null 2>&1; then
        text_box "${box_title}" \
          "${box_l1}" \
          "${box_l2}" \
          "" \
          "${box_l3}"
      else
        echo ""
        echo "${box_l1}"
        echo "${box_l3}"
      fi
      shown=true
    fi
    _install_acceptance_input_line "${label}" "${default}"
    _install_acceptance_read_line "" reply
    case "${reply}" in
      "")
        if [ -n "${default}" ]; then
          name="$(_install_acceptance_sanitize_first_name "${default}" || true)"
        else
          name=""
        fi
        ;;
      *)
        name="$(_install_acceptance_sanitize_first_name "${reply}" || true)"
        ;;
    esac
    if [ -z "${name}" ]; then
      warn "Name is required: letters, digits, spaces, . _ - (max 64)."
    elif [ "${flavor}" = "sentinel" ] && _install_acceptance_is_reserved_versa "${name}"; then
      warn "Versa is reserved for a normal install. Use this server's name."
    else
      done=true
    fi
  done

  INI_AGENT_FIRST_NAME="${name}"
  export INI_AGENT_FIRST_NAME
  _install_acceptance_persist_first_name
  echo ""
}

# Back-compat alias for the Sentinel branch.
install_acceptance_sentinel_name_prompt() {
  install_acceptance_coa_name_prompt sentinel
}

# male (XY) / female (XX) / reflective. Empty string when the reply is none of those.
# The voice line stores the words, the same values identity provision reads.
_install_acceptance_normalize_gender() {
  local raw
  raw="$(printf '%s' "${1:-}" | tr '[:upper:]' '[:lower:]')"
  case "${raw}" in
    m|male|x) printf '%s' "male" ;;
    f|female|y) printf '%s' "female" ;;
    r|reflective) printf '%s' "reflective" ;;
    *) printf '%s' "" ;;
  esac
}

# Shown default: the saved voice when it is already set, otherwise female.
_install_acceptance_gender_default() {
  local saved
  saved="$(_install_acceptance_normalize_gender "${INI_AGENT_VOICE:-}")"
  if [ -n "${saved}" ]; then
    printf '%s' "${saved}"
  else
    printf '%s' "female"
  fi
}

# Write [agent] voice to deployed + source setup.ini.
_install_acceptance_persist_voice() {
  local voice="${INI_AGENT_VOICE:-female}"
  local f
  [ -n "${voice}" ] || return 0
  for f in /etc/versa-agi/setup.ini "${SCRIPT_DIR:-}/setup.ini" "${INSTALL_ACCEPTANCE_SOURCE_INI:-}"; do
    [ -n "${f}" ] && [ -f "${f}" ] || continue
    _install_acceptance_upsert_agent_key "${f}" "voice" "${voice}"
  done
}

# Gender → [agent] voice. Fresh client only, right after the COA name prompt.
# Enter keeps female unless [agent] voice is already male, female, or reflective.
install_acceptance_coa_gender_prompt() {
  local reply="" done=false shown=false choice="" default=""
  default="$(_install_acceptance_gender_default)"

  case "$(printf '%s' "${VERSA_INSTALL_ACCEPT:-}" | tr '[:upper:]' '[:lower:]')" in
    1|true|yes|y)
      choice="$(_install_acceptance_normalize_gender "${INSTALL_ACCEPTANCE_VOICE:-}")"
      if [ -z "${choice}" ]; then
        if [ -n "${INSTALL_ACCEPTANCE_VOICE:-}" ]; then
          echo "ERROR: Gender must be male, female, or reflective. Set INSTALL_ACCEPTANCE_VOICE for non-interactive setup." >&2
          exit 1
        fi
        choice="${default}"
      fi
      INI_AGENT_VOICE="${choice}"
      export INI_AGENT_VOICE
      _install_acceptance_persist_voice
      return
      ;;
  esac

  while [ "${done}" = false ]; do
    if [ "${shown}" = false ]; then
      if declare -F text_box >/dev/null 2>&1; then
        text_box "COA GENDER" \
          "Choose male (XY), female (XX), or reflective (the Primary User's voice)." \
          "Press Enter to keep the default, or type male, female, or reflective." \
          "" \
          "Saved as voice."
      else
        echo ""
        echo "Choose male (XY), female (XX), or reflective (the Primary User's voice)."
        echo "Saved as voice."
      fi
      shown=true
    fi
    _install_acceptance_input_line "Gender" "${default}"
    _install_acceptance_read_line "" reply
    case "${reply}" in
      "") choice="${default}" ;;
      *) choice="$(_install_acceptance_normalize_gender "${reply}")" ;;
    esac
    if [ -z "${choice}" ]; then
      warn "Type male, female, or reflective."
    else
      done=true
    fi
  done

  INI_AGENT_VOICE="${choice}"
  export INI_AGENT_VOICE
  _install_acceptance_persist_voice
  echo ""
}

# Write call_sign + last_name to deployed + source setup.ini immediately so
# --update reconcile-config carries them forward (Step 13 also persists on update).
_install_acceptance_persist_call_sign() {
  local bare="${INSTALL_ACCEPTANCE_CALL_SIGN:-}"
  local last="${INI_AGENT_LAST_NAME:-}"
  local f
  [ -n "${bare}" ] || return 0
  [ -n "${last}" ] || last="(${bare})"
  for f in /etc/versa-agi/setup.ini "${SCRIPT_DIR:-}/setup.ini"; do
    [ -n "${f}" ] && [ -f "${f}" ] || continue
    _install_acceptance_upsert_agent_key "${f}" "call_sign" "${bare}"
    _install_acceptance_upsert_agent_key "${f}" "last_name" "${last}"
  done
}

# ─── Required email prompt (install + update) ───────
# Install email is siloed from the VersaVoice sponsor email — used for
# call-sign derivation, COA VV reuse (agiInstallEmail), and registration telemetry.
install_acceptance_email_prompt() {
  local existing reply done=false shown=false
  existing="$(_install_acceptance_load_existing_email)"

  # Non-interactive: keep prior email, or INSTALL_ACCEPTANCE_EMAIL if pre-set.
  case "$(printf '%s' "${VERSA_INSTALL_ACCEPT:-}" | tr '[:upper:]' '[:lower:]')" in
    1|true|yes|y)
      if [ -n "${INSTALL_ACCEPTANCE_EMAIL:-}" ] && _install_acceptance_valid_email "${INSTALL_ACCEPTANCE_EMAIL}"; then
        :
      elif [ -n "${existing}" ]; then
        INSTALL_ACCEPTANCE_EMAIL="${existing}"
      else
        echo "ERROR: Email is required. Set INSTALL_ACCEPTANCE_EMAIL=user@domain.tld for non-interactive setup." >&2
        exit 1
      fi
      export INSTALL_ACCEPTANCE_EMAIL
      return
      ;;
  esac

  while [ "${done}" = false ]; do
    if [ "${shown}" = false ]; then
      if declare -F text_box >/dev/null 2>&1; then
        if [ -n "${existing}" ]; then
          text_box "CONTACT EMAIL (REQUIRED)" \
            "Enter your email for release notes, community updates," \
            "and to identify this install's COA on VersaVoice." \
            "" \
            "Press Enter to keep the address on file, or enter a new address."
        else
          text_box "CONTACT EMAIL (REQUIRED)" \
            "Enter your email for release notes, community updates," \
            "and to identify this install's COA on VersaVoice." \
            "This email is kept separate from your VersaVoice account email."
        fi
      else
        echo ""
        echo "Required: Enter your email for release notes and COA identity"
        if [ -n "${existing}" ]; then
          echo "(press Enter to keep on file, or enter a new address)"
        fi
      fi
      shown=true
    fi

    if [ -n "${existing}" ]; then
      _install_acceptance_input_line "Email" "${existing}"
      _install_acceptance_read_line "" reply
      case "${reply}" in
        "") INSTALL_ACCEPTANCE_EMAIL="${existing}"; done=true ;;
        *)
          if _install_acceptance_valid_email "${reply}"; then
            INSTALL_ACCEPTANCE_EMAIL="${reply}"
            done=true
          else
            warn "Invalid email. Use user@domain.tld, or press Enter to keep current."
          fi
          ;;
      esac
    else
      _install_acceptance_input_line "Email"
      _install_acceptance_read_line "" reply
      case "${reply}" in
        "")
          warn "Email is required. Enter a valid user@domain.tld address."
          ;;
        *)
          if _install_acceptance_valid_email "${reply}"; then
            INSTALL_ACCEPTANCE_EMAIL="${reply}"
            done=true
          else
            warn "Invalid email. Use user@domain.tld."
          fi
          ;;
      esac
    fi
  done

  export INSTALL_ACCEPTANCE_EMAIL
  echo ""
}

# ─── COA call sign prompt (parenthesized last_name) ─
install_acceptance_call_sign_prompt() {
  local email="${INSTALL_ACCEPTANCE_EMAIL:-}"
  local derived default_bare current_last bare reply done=false shown=false

  if [ -z "${email}" ] || ! _install_acceptance_valid_email "${email}"; then
    echo "ERROR: Call sign requires a valid INSTALL_ACCEPTANCE_EMAIL." >&2
    exit 1
  fi

  derived="$(_install_acceptance_derive_call_sign "${email}")"
  [ -n "${derived}" ] || derived="versa0"

  current_last="${INI_AGENT_LAST_NAME:-}"
  default_bare="$(_install_acceptance_bare_call_sign "${current_last}" || true)"
  # Re-derive when unset, legacy (COA), or last_name still matches prior email's derived value.
  if [ -z "${default_bare}" ] || [ "${current_last}" = "(COA)" ] || [ "${current_last}" = "COA" ]; then
    default_bare="${derived}"
  elif [ -n "${INSTALL_ACCEPTANCE_PREV_EMAIL:-}" ] \
       && [ "${email}" != "${INSTALL_ACCEPTANCE_PREV_EMAIL}" ]; then
    local prev_derived
    prev_derived="$(_install_acceptance_derive_call_sign "${INSTALL_ACCEPTANCE_PREV_EMAIL}")"
    if [ "${default_bare}" = "${prev_derived}" ]; then
      default_bare="${derived}"
    fi
  fi

  case "$(printf '%s' "${VERSA_INSTALL_ACCEPT:-}" | tr '[:upper:]' '[:lower:]')" in
    1|true|yes|y)
      bare="${INSTALL_ACCEPTANCE_CALL_SIGN:-${default_bare}}"
      bare="$(_install_acceptance_bare_call_sign "${bare}" || echo "${derived}")"
      INSTALL_ACCEPTANCE_CALL_SIGN="${bare}"
      INI_AGENT_LAST_NAME="(${bare})"
      export INSTALL_ACCEPTANCE_CALL_SIGN INI_AGENT_LAST_NAME
      return
      ;;
  esac

  while [ "${done}" = false ]; do
    if [ "${shown}" = false ]; then
      if declare -F text_box >/dev/null 2>&1; then
        text_box "COA CALL SIGN" \
          "Your Chief Orchestrator appears externally as: ${INI_AGENT_FIRST_NAME:-Versa} (${default_bare})" \
          "The call sign is always shown in parentheses (replaces the old (COA) last name)." \
          "" \
          "Press Enter to accept the default, or type a custom 2–12 character call sign."
      else
        echo ""
        echo "COA call sign — external name will be: ${INI_AGENT_FIRST_NAME:-Versa} (${default_bare})"
        echo "(press Enter to accept, or type a custom 2–12 character call sign)"
      fi
      shown=true
    fi

    _install_acceptance_input_line "Call sign" "${default_bare}"
    _install_acceptance_read_line "" reply
    case "${reply}" in
      "") bare="${default_bare}"; done=true ;;
      *)
        bare="$(_install_acceptance_bare_call_sign "${reply}" || true)"
        if [ -n "${bare}" ]; then
          done=true
        else
          warn "Call sign must be 2–12 letters/digits (parentheses optional)."
        fi
        ;;
    esac
  done

  INSTALL_ACCEPTANCE_CALL_SIGN="${bare}"
  INI_AGENT_LAST_NAME="(${bare})"
  export INSTALL_ACCEPTANCE_CALL_SIGN INI_AGENT_LAST_NAME
  _install_acceptance_persist_call_sign
  echo ""
}

# ─── Welcome (full install only) ────────────────────
install_acceptance_welcome() {
  local hdr_line company_line intro_line terms_hdr cloud_line
  local link_terms link_privacy commercial_line

  hdr_line="$(_install_acceptance_product) — Agentic General infrastructure"
  company_line="by $(_install_acceptance_company)"
  intro_line="$(_install_acceptance_product) gives you a persistent, local AI team:"
  terms_hdr="$(_install_acceptance_brand) Terms of Service and Privacy Policy apply"
  cloud_line="when using $(_install_acceptance_brand) cloud features:"
  link_terms="  $(_install_acceptance_link "${INSTALL_ACCEPTANCE_TERMS_URL}")"
  link_privacy="  $(_install_acceptance_link "${INSTALL_ACCEPTANCE_PRIVACY_URL}")"
  commercial_line="  • Commercial production use: contact $(_install_acceptance_accent "business@versavoice.ai")"

  if declare -F text_box >/dev/null 2>&1; then
    text_box "INSTALL ACCEPTANCE" \
      "${hdr_line}" \
      "${company_line}" \
      "" \
      "${intro_line}" \
      "agents with memory, scheduling, and real execution" \
      "— working with you and your team, globally." \
      "" \
      "This setup will:" \
      "  • Provision your local AI agent infrastructure" \
      "  • Create dedicated OS users (per-agent sandboxes)" \
      "  • Store configuration under /etc and /var/lib/versa-agi" \
      "" \
      "Your agents run inside isolated OS-user sandboxes" \
      "— never as root." \
      "" \
      "Licensed under BSL-1.1 (LICENSE.md in this repository)." \
      "  • Personal / non-commercial production use: permitted" \
      "${commercial_line}" \
      "" \
      "${terms_hdr}" \
      "${cloud_line}" \
      "${link_terms}" \
      "${link_privacy}"
  else
    : "${BCYAN:=}"
    : "${RESET:=}"
    echo ""
    echo -e "$(_install_acceptance_product) — Agentic General infrastructure"
    echo -e "by $(_install_acceptance_company)"
    echo ""
    echo -e "$(_install_acceptance_product) gives you a persistent, local AI team: agents with memory,"
    echo "scheduling, and real execution — working with you and your team, globally."
    echo ""
    echo "This setup will:"
    echo "  • Provision your local AI agent infrastructure on this machine"
    echo "  • Create dedicated OS users so each agent runs in its own sandbox"
    echo "  • Store configuration under /etc/versa-agi and /var/lib/versa-agi"
    echo ""
    echo "Your agents run inside isolated OS-user sandboxes — never as root."
    echo ""
    echo "Licensed under BSL-1.1 (LICENSE.md in this repository)."
    echo "  • Personal and non-commercial production use: permitted"
    echo -e "  • Commercial production use: contact ${BCYAN}business@versavoice.ai${RESET}"
    echo ""
    echo -e "$(_install_acceptance_brand) Terms of Service and Privacy Policy apply when using"
    echo -e "$(_install_acceptance_brand) cloud features:"
    echo -e "  $(_install_acceptance_link "${INSTALL_ACCEPTANCE_TERMS_URL}")"
    echo -e "  $(_install_acceptance_link "${INSTALL_ACCEPTANCE_PRIVACY_URL}")"
    echo ""
  fi

  # Escape hatch when the OrbStack/session TTY cannot deliver keystrokes:
  #   VERSA_INSTALL_ACCEPT=yes sudo ./setup.sh
  case "$(printf '%s' "${VERSA_INSTALL_ACCEPT:-}" | tr '[:upper:]' '[:lower:]')" in
    1|true|yes|y)
      REPLY="y"
      info "VERSA_INSTALL_ACCEPT set — skipping interactive accept prompt"
      ;;
    *)
      _install_acceptance_read_yn "  Accept and continue? [y/N] (then Enter) "
      ;;
  esac
  if [[ ! $REPLY =~ ^[Yy]([Ee][Ss])?$ ]]; then
    info "Setup cancelled - no changes made."
    exit 0
  fi

  INSTALL_ACCEPTANCE_AT_UTC="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  export INSTALL_ACCEPTANCE_AT_UTC

  INSTALL_ACCEPTANCE_PREV_EMAIL="$(_install_acceptance_load_existing_email)"
  export INSTALL_ACCEPTANCE_PREV_EMAIL
  install_acceptance_email_prompt
  install_acceptance_call_sign_prompt
}

# ─── Feature flags (setup.ini [features]) ───────────
# The optional dashboard surfaces are prompted here (right after the license /
# update acceptance, D34). Each defaults DISABLED. Answers are captured into
# VERSA_FEATURE_* env vars now (near the license, where the Organization
# disclaimer belongs) and written to the deployed setup.ini [features] later by
# install_acceptance_persist_features (after the file is deployed + reconciled).

# Read one [features] key from the deployed setup.ini (default when absent).
_install_acceptance_features_get() {
  local key="$1" default="${2:-false}"
  local ini="${INSTALL_ACCEPTANCE_SETUP_INI}"
  [ -f "${ini}" ] || { echo "${default}"; return; }
  awk -F= -v section="features" -v key="${key}" -v def="${default}" '
    /^\[/ { gsub(/[][]/, "", $0); current=$0 }
    current == section && $1 == key { v=substr($0, index($0, "=") + 1); gsub(/[ \t]/,"",v); print v; found=1; exit }
    END { if (!found) print def }
  ' "${ini}" 2>/dev/null || echo "${default}"
}

# yes/true → "true", else "false". Whitespace/newline tolerant (the value may
# arrive with a stray newline from a command-substituted prompt).
_install_acceptance_norm_bool() {
  case "$(printf '%s' "$1" | tr -d '[:space:]' | tr '[:upper:]' '[:lower:]')" in
    1|true|yes|on|y) echo "true" ;;
    *) echo "false" ;;
  esac
}

# Echo true/false and return 0 when the installer already set this variable.
_install_acceptance_feature_supplied() {
  local var="$1" value
  value="${!var:-}"
  [ -n "${value}" ] || return 1
  _install_acceptance_norm_bool "${value}"
}

# Prompt [y/N] (or [Y/n] when current is enabled). Echoes true/false.
_install_acceptance_feature_ask() {
  local prompt="$1" current="$2" reply hint default_yes=false
  if [ "${current}" = "true" ]; then
    hint="[Y/n]"; default_yes=true
  else
    hint="[y/N]"
  fi
  # Line-based (y + Enter). Breaks MUST go to stderr — this runs in $().
  _install_acceptance_read_yn "  ${prompt} ${hint} " reply
  if [ -z "${reply}" ]; then
    [ "${default_yes}" = true ] && echo "true" || echo "false"
    return
  fi
  [[ ${reply} =~ ^[Yy]([Ee][Ss])?$ ]] && echo "true" || echo "false"
}

# The Organization EXPERIMENTAL + sudo-power disclaimer (second confirmation).
_install_acceptance_org_disclaimer() {
  if declare -F text_box >/dev/null 2>&1; then
    text_box "EXPERIMENTAL FEATURE — ORGANIZATION" \
      "Would you like to enable the Organization surface? It's a" \
      "read-write business/accounting workspace in agitop." \
      "" \
      "Heads-up:" \
      "  • This feature is EXPERIMENTAL and evolving." \
      "  • agitop runs as root, and the Organization writes" \
      "    go through the same tools your agents use." \
      "  • Anyone with \`sudo\` on this machine can therefore" \
      "    read and change this data — and, more broadly," \
      "    control Versa AGi, its agents, and all features." \
      "" \
      "Keep \`sudo\` access to people you trust. You can turn" \
      "this off any time by re-running setup."
  else
    echo ""
    echo "  EXPERIMENTAL FEATURE — ORGANIZATION"
    echo "  Would you like to enable the Organization surface? It's an"
    echo "  experimental read-write business/accounting workspace."
    echo "  agitop runs as root and Organization writes use the same tools your"
    echo "  agents use, so anyone with sudo on this machine can read/change this"
    echo "  data and control Versa AGi. Keep sudo access to people you trust."
    echo ""
  fi
}

# A short explanatory note shown above a plain feature prompt (matches the
# Organization pattern: explain what it is, then ask). First line gets a brand
# bullet; continuation lines are passed plainly and printed aligned underneath.
_install_acceptance_feature_note() {
  : "${BCYAN:=}"
  : "${RESET:=}"
  echo -e "  ${BCYAN}•${RESET} $1"
}

_install_acceptance_feature_cont() {
  echo -e "    $1"
}

# Prompt for every feature, capturing answers to VERSA_FEATURE_* env vars.
install_acceptance_feature_prompts() {
  if [ "${DRY_RUN:-false}" = true ]; then
    info "[DRY-RUN] Would prompt for optional feature flags"
    return 0
  fi

  if declare -F text_box >/dev/null 2>&1; then
    text_box "OPTIONAL FEATURES" \
      "Organization is experimental and defaults to OFF." \
      "Versa - Business Admin defaults to OFF." \
      "Utility Models, Script Tasks, and Output Routing default to ON." \
      "Live Call (COA voice calls to you) defaults to ON." \
      "Live Link (messages reach agents at once) defaults to OFF." \
      "You can change these any time by re-running setup."
  else
    echo ""
    echo "Optional features (Organization and Versa - Business Admin default OFF;"
    echo "Utility / Script / Routing / Live Call default ON):"
    echo ""
  fi

  # Fresh: Organization + Business Admin OFF; the three product surfaces ON.
  # --update carries.
  local org_current as_current util_current script_current output_current
  if [ "${UPDATE_MODE:-false}" = true ]; then
    org_current="$(_install_acceptance_features_get organization_ui false)"
    as_current="$(_install_acceptance_features_get business_admin false)"
    util_current="$(_install_acceptance_features_get utility_models_ui true)"
    script_current="$(_install_acceptance_features_get script_tasks_ui true)"
    output_current="$(_install_acceptance_features_get output_routing_ui true)"
  else
    org_current="false"
    as_current="false"
    util_current="true"
    script_current="true"
    output_current="true"
  fi

  # Organization — disclaimer first, then the gated prompt.
  # A value already on the command is the answer. A manual run still asks.
  local supplied=""
  if supplied="$(_install_acceptance_feature_supplied VERSA_FEATURE_ORGANIZATION_UI)"; then
    export VERSA_FEATURE_ORGANIZATION_UI="${supplied}"
    info "Organization supplied by the installer: ${supplied}"
  else
    _install_acceptance_org_disclaimer
    export VERSA_FEATURE_ORGANIZATION_UI="$(_install_acceptance_feature_ask \
      "Would you like to enable the Organization surface?" "${org_current}")"
  fi

  echo ""
  if supplied="$(_install_acceptance_feature_supplied VERSA_FEATURE_BUSINESS_ADMIN)"; then
    export VERSA_FEATURE_BUSINESS_ADMIN="${supplied}"
    info "Versa - Business Admin supplied by the installer: ${supplied}"
  else
    _install_acceptance_feature_note \
      "Versa - Business Admin — a shipped GitHub project (versa-business-admin) assigned to COA."
    _install_acceptance_feature_cont \
      "COA will ask whether you want it installed and configured. Change anytime via setup."
    export VERSA_FEATURE_BUSINESS_ADMIN="$(_install_acceptance_feature_ask \
      "Enable Versa - Business Admin?" "${as_current}")"
  fi

  # Plain features — a short note explaining each, then the prompt.
  echo ""
  if supplied="$(_install_acceptance_feature_supplied VERSA_FEATURE_UTILITY_MODELS_UI)"; then
    export VERSA_FEATURE_UTILITY_MODELS_UI="${supplied}"
    info "Utility Models supplied by the installer: ${supplied}"
  else
    _install_acceptance_feature_note \
      "Utility Models — run fixed-prompt AI models that produce artifacts (text,"
    _install_acceptance_feature_cont \
      "image, audio) on a schedule or on demand, without a full agent cycle."
    export VERSA_FEATURE_UTILITY_MODELS_UI="$(_install_acceptance_feature_ask \
      "Enable Utility Models UI?" "${util_current}")"
  fi

  echo ""
  if supplied="$(_install_acceptance_feature_supplied VERSA_FEATURE_SCRIPT_TASKS_UI)"; then
    export VERSA_FEATURE_SCRIPT_TASKS_UI="${supplied}"
    info "Script Tasks supplied by the installer: ${supplied}"
  else
    _install_acceptance_feature_note \
      "Script Tasks — schedule deterministic shell scripts from your AGi-Tools"
    _install_acceptance_feature_cont \
      "repo, run by lifeline on a cadence (no agent spawn, no LLM)."
    export VERSA_FEATURE_SCRIPT_TASKS_UI="$(_install_acceptance_feature_ask \
      "Enable Script Tasks UI?" "${script_current}")"
  fi

  echo ""
  if supplied="$(_install_acceptance_feature_supplied VERSA_FEATURE_OUTPUT_ROUTING_UI)"; then
    export VERSA_FEATURE_OUTPUT_ROUTING_UI="${supplied}"
    info "Output Routing supplied by the installer: ${supplied}"
  else
    _install_acceptance_feature_note \
      "Output Routing — route an agent's output generation (e.g. image/audio) to"
    _install_acceptance_feature_cont \
      "a chosen model per cycle (the Output Routing tab in Model Routing)."
    export VERSA_FEATURE_OUTPUT_ROUTING_UI="$(_install_acceptance_feature_ask \
      "Enable Output Routing UI?" "${output_current}")"
  fi

  # Live Call (state_live_voice_call.md §3.17). A new install is offered Yes (D55);
  # an update carries the machine's switch, its call model and the service its calls
  # run on. The stored service is empty on the update that brings the setting.
  local live_current live_model_current live_route_current
  if [ "${UPDATE_MODE:-false}" = true ]; then
    live_current="$(_install_acceptance_features_get live_call false)"
    live_model_current="$(_install_acceptance_section_get live_call call_model "")"
    live_route_current="$(_install_acceptance_section_get live_call voice_route "")"
  else
    live_current="true"
    live_model_current=""
    live_route_current=""
  fi
  echo ""
  if supplied="$(_install_acceptance_feature_supplied VERSA_FEATURE_LIVE_CALL)"; then
    export VERSA_FEATURE_LIVE_CALL="${supplied}"
    info "Live Call supplied by the installer: ${supplied}"
  else
    _install_acceptance_feature_note \
      "Live Call — COA can call you in the VersaVoice app, and you can call COA,"
    _install_acceptance_feature_cont \
      "when talking settles something faster than chat."
    _install_acceptance_feature_cont \
      "Calls run on VersaVoice AI, paid from your balance there. With an OpenAI"
    _install_acceptance_feature_cont \
      "API key you can run them on your own key instead."
    export VERSA_FEATURE_LIVE_CALL="$(_install_acceptance_feature_ask \
      "Enable Live Call?" "${live_current}")"
  fi
  if [ "${VERSA_FEATURE_LIVE_CALL}" = "true" ]; then
    if [ -n "${VERSA_LIVE_CALL_MODEL:-}" ]; then
      export VERSA_LIVE_CALL_MODEL
      info "Live Call model supplied by the installer: ${VERSA_LIVE_CALL_MODEL}"
    else
      VERSA_LIVE_CALL_MODEL="$(_install_acceptance_live_call_model_pick \
        "${live_model_current}" "${INI_SYSTEM_MODEL:-}")"
      export VERSA_LIVE_CALL_MODEL
    fi
    _install_acceptance_live_call_route "${live_route_current}"
    if [ "${UPDATE_MODE:-false}" = true ] && [ "${live_current}" = "true" ] \
       && [ -z "${live_route_current}" ] && [ "${VERSA_LIVE_CALL_VOICE_ROUTE}" != "openai" ]; then
      info "Live Call: calls now run on VersaVoice AI, paid from your VersaVoice AI balance."
      _install_acceptance_feature_cont \
        "To keep calls on your own OpenAI key, choose it in agitop under System Settings,"
      _install_acceptance_feature_cont \
        "Live Call, or in the VersaVoice app."
    fi
  else
    export VERSA_LIVE_CALL_MODEL=""
    # Live Call is off: nothing is asked. A service the installer named is still kept.
    case "${VERSA_LIVE_CALL_VOICE_ROUTE:-}" in
      versavoice|openai) export VERSA_LIVE_CALL_VOICE_ROUTE ;;
      *) export VERSA_LIVE_CALL_VOICE_ROUTE="" ;;
    esac
  fi

  # Live Link (state_realtime_link.md). An update carries the site's answer; a
  # site that ran the first link build has it under [versavoice] link.
  # A new install is offered Yes (stock is on from 3.14.0). An update that finds
  # no earlier answer is offered No, as before: the default changed for new installs only.
  local link_current="true"
  if [ "${UPDATE_MODE:-false}" = true ]; then
    link_current="$(_install_acceptance_features_get live_link "")"
    [ -n "${link_current}" ] || link_current="$(_install_acceptance_section_get versavoice link false)"
  fi
  echo ""
  if supplied="$(_install_acceptance_feature_supplied VERSA_FEATURE_LIVE_LINK)"; then
    export VERSA_FEATURE_LIVE_LINK="${supplied}"
    info "Live Link supplied by the installer: ${supplied}"
  else
    _install_acceptance_feature_note \
      "Live Link — a message reaches an agent at once instead of at the next fetch"
    _install_acceptance_feature_cont \
      "(up to a minute resting, 10 seconds in a chat). This machine keeps one"
    _install_acceptance_feature_cont \
      "outbound request open to VersaVoice AI; no port is opened."
    export VERSA_FEATURE_LIVE_LINK="$(_install_acceptance_feature_ask \
      "Enable Live Link?" "${link_current}")"
  fi

  # The lid (state_host_services.md §1.6.2). Versa AGi holds sleep while an
  # agent's cycle runs, but a shut lid ignores that hold unless the login
  # service is told otherwise. Asked on a laptop only; an update carries the
  # earlier answer.
  if ! declare -F machine_is_laptop >/dev/null 2>&1; then
    # shellcheck source=core-infra/scripts/sleep_hold.sh
    source "$(dirname "${BASH_SOURCE[0]}")/scripts/sleep_hold.sh" 2>/dev/null || true
  fi
  if declare -F machine_is_laptop >/dev/null 2>&1 && machine_is_laptop; then
    local lid_current="false"
    if [ "${UPDATE_MODE:-false}" = true ]; then
      lid_current="$(_install_acceptance_norm_bool "$(_install_acceptance_section_get agent lid_waits_for_agent false)")"
    fi
    echo ""
    if supplied="$(_install_acceptance_feature_supplied VERSA_FEATURE_LID_WAITS)"; then
      export VERSA_FEATURE_LID_WAITS="${supplied}"
      info "Laptop detected. Lid setting supplied by the installer: ${supplied}"
    else
      info "Laptop detected."
      _install_acceptance_feature_note \
        "Lid — this computer stays awake while an agent is working, but a shut lid"
      _install_acceptance_feature_cont \
        "still puts it to sleep and the agent's work stops until you open it."
      _install_acceptance_feature_cont \
        "Answer yes to keep it awake with the lid shut until the agent has finished"
      _install_acceptance_feature_cont \
        "(at most the agent's time limit). Mind the heat if it goes into a bag."
      export VERSA_FEATURE_LID_WAITS="$(_install_acceptance_feature_ask \
        "Keep the laptop awake with the lid shut while an agent works?" "${lid_current}")"
    fi
  else
    export VERSA_FEATURE_LID_WAITS="false"
  fi
}

# Read one key from any section of the deployed setup.ini (default when absent).
_install_acceptance_section_get() {
  local section="$1" key="$2" default="${3:-}"
  local ini="${INSTALL_ACCEPTANCE_SETUP_INI}"
  [ -f "${ini}" ] || { echo "${default}"; return; }
  awk -F= -v section="${section}" -v key="${key}" -v def="${default}" '
    /^\[/ { gsub(/[][]/, "", $0); current=$0 }
    current == section && $1 == key { v=substr($0, index($0, "=") + 1); gsub(/[ \t]/,"",v); print v; found=1; exit }
    END { if (!found) print def }
  ' "${ini}" 2>/dev/null || echo "${default}"
}

# Provider slugs that have an API key in setup.ini [third_party] (<slug>_api_key), one per
# line. The deployed file first (an update), then the source copy (a fresh install).
_install_acceptance_keyed_providers() {
  local ini
  for ini in "${INSTALL_ACCEPTANCE_SETUP_INI:-}" "${INSTALL_ACCEPTANCE_SOURCE_INI:-}"; do
    [ -n "${ini}" ] && [ -f "${ini}" ] || continue
    awk '
      /^\[/ { current=$0; gsub(/[][]/, "", current); next }
      current == "third_party" && /^[a-z0-9_]+_api_key[ \t]*=/ {
        eq = index($0, "="); k = substr($0, 1, eq - 1); v = substr($0, eq + 1)
        gsub(/[ \t]/, "", k); gsub(/^[ \t]+|[ \t]+$/, "", v)
        sub(/_api_key$/, "", k)
        if (v != "") print k
      }
    ' "${ini}" 2>/dev/null
    return 0
  done
}

# Call-capable keys shipped in models.ini.stock [catalog_live_call], as
# "Provider — Model name<TAB>key<TAB>provider slug" lines in the order of that section:
# best first, and for each model the provider's own key before its OpenRouter alias
# (state_live_voice_call.md §3.13).
_install_acceptance_live_call_keys() {
  local stock
  stock="$(dirname "${INSTALL_ACCEPTANCE_SOURCE_INI}")/models.ini.stock"
  [ -f "${stock}" ] || return 0
  awk '
    function trim(s) { gsub(/^[ \t]+|[ \t]+$/, "", s); return s }
    /^\[/ { current=$0; gsub(/[][]/, "", current); next }
    /^[[:space:]]*(#|$)/ { next }
    {
      eq = index($0, "="); if (!eq) next
      k = trim(substr($0, 1, eq - 1)); v = trim(substr($0, eq + 1))
      if (current == "provider_library") { split(v, p, "|"); plabel[k] = p[2] }
      else if (current == "catalog_library") {
        n = split(v, f, "|"); mprov[k] = f[2]
        name = f[n]; sub(/ — .*/, "", name); mname[k] = name
      }
      else if (current == "catalog_live_call" && v == "true") live[++count] = k
    }
    END {
      for (i = 1; i <= count; i++) {
        k = live[i]; prov = plabel[mprov[k]]; if (prov == "") prov = mprov[k]
        name = (k in mname) ? mname[k] : k
        printf "%s — %s\t%s\t%s\n", prov, name, k, mprov[k]
      }
    }
  ' "${stock}"
}

# Which service carries a call: VersaVoice AI, the standard, or the owner's own
# OpenAI key, the override of it (D56). Sets VERSA_LIVE_CALL_VOICE_ROUTE to versavoice
# or openai, or to "" when nothing is to be written (the stock value then stands).
# A value the installer supplied is the answer. Otherwise the question is asked only
# when an OpenAI key is set; with none, what is stored on the machine stays.
#   $1 = the service stored on this machine ("" when none)
_install_acceptance_live_call_route() {
  local current="$1" supplied answer on_openai=false
  supplied="$(printf '%s' "${VERSA_LIVE_CALL_VOICE_ROUTE:-}" | tr -d '[:space:]' | tr '[:upper:]' '[:lower:]')"
  case "${supplied}" in
    versavoice|openai)
      export VERSA_LIVE_CALL_VOICE_ROUTE="${supplied}"
      info "Live Call's service supplied by the installer: ${supplied}"
      return 0
      ;;
    "") ;;
    *) warn "VERSA_LIVE_CALL_VOICE_ROUTE must be versavoice or openai; \"${supplied}\" is not used" ;;
  esac
  if _install_acceptance_keyed_providers | grep -qx "openai"; then
    [ "${current}" = "openai" ] && on_openai=true
    answer="$(_install_acceptance_feature_ask \
      "Run live calls on your own OpenAI key instead?" "${on_openai}")"
    if [ "${answer}" = "true" ]; then
      export VERSA_LIVE_CALL_VOICE_ROUTE="openai"
    else
      export VERSA_LIVE_CALL_VOICE_ROUTE="versavoice"
    fi
  else
    export VERSA_LIVE_CALL_VOICE_ROUTE="${current}"
  fi
}

# Numbered pick of the call model. Echoes the chosen key ("" = choose later in agitop).
# Offered first: the model in use (an update); else the model chosen for COA when it
# can carry a call (D56); else the best model whose provider has a key.
#   $1 = the call model in use ("" on a new install)   $2 = the model chosen for COA
# Prompts go to stderr — this runs in $().
_install_acceptance_live_call_model_pick() {
  local current="$1" coa_model="${2:-}" coa_idx=0
  local keys=() labels=() slugs=() reply idx=1 default_idx=0 suggested_idx=0 k line slug keyed
  keyed="$(_install_acceptance_keyed_providers)"
  while IFS=$'\t' read -r line k slug; do
    [ -n "${k}" ] || continue
    labels+=("${line}")
    keys+=("${k}")
    slugs+=("${slug}")
  done < <(_install_acceptance_live_call_keys)
  if [ "${#keys[@]}" -eq 0 ]; then
    echo "${current}"
    return
  fi
  {
    echo ""
    echo "    Call model — COA thinks on this model while you talk. It starts as the"
    echo "    model chosen for COA where that model can carry a call."
    echo "    Listed best first. With a provider's own key and an OpenRouter key, the"
    echo "    provider's own version is suggested."
    for k in "${keys[@]}"; do
      slug="${slugs[$((idx - 1))]}"
      line="${labels[$((idx - 1))]}"
      [ "${k}" = "${current}" ] && default_idx="${idx}"
      [ -n "${coa_model}" ] && [ "${k}" = "${coa_model}" ] && coa_idx="${idx}"
      if [ -n "${keyed}" ]; then
        if printf '%s\n' "${keyed}" | grep -qx "${slug}"; then
          [ "${suggested_idx}" -eq 0 ] && suggested_idx="${idx}"
        else
          line="${line} (no API key yet)"
        fi
      fi
      echo "      ${idx}) ${line}"
      idx=$((idx + 1))
    done
    echo "      0) Choose later (agitop → System Settings → Live Call)"
  } >&2
  if [ "${default_idx}" -eq 0 ] && [ -z "${current}" ]; then
    default_idx="${coa_idx}"
    [ "${default_idx}" -eq 0 ] && default_idx="${suggested_idx}"
    [ "${default_idx}" -eq 0 ] && default_idx=1
  fi
  _install_acceptance_read_line "    Select [${default_idx}]: " reply
  reply="$(printf '%s' "${reply}" | tr -d '[:space:]')"
  reply="${reply:-${default_idx}}"
  if [[ "${reply}" =~ ^[0-9]+$ ]] && [ "${reply}" -ge 1 ] && [ "${reply}" -le "${#keys[@]}" ]; then
    echo "${keys[$((reply - 1))]}"
  elif [ "${reply}" = "0" ]; then
    echo ""
  else
    echo "${current}"
  fi
}

# Write one key into a section of the deployed setup.ini (create section if absent).
_install_acceptance_section_set() {
  local section="$1" key="$2" value="$3"
  local ini="${INSTALL_ACCEPTANCE_SETUP_INI}"
  [ -f "${ini}" ] || return 1
  if ! grep -q "^\[${section}\]" "${ini}" 2>/dev/null; then
    printf '\n[%s]\n' "${section}" >> "${ini}"
  fi
  if awk -v s="${section}" -v k="${key}" '
      /^\[/ { gsub(/[][]/,"",$0); sec=$0 }
      sec==s && $0 ~ "^"k"=" { found=1 }
      END { exit(found?0:1) }' "${ini}" 2>/dev/null; then
    sed -i "/^\[${section}\]/,/^\[/ s|^${key}=.*|${key}=${value}|" "${ini}"
  else
    sed -i "/^\[${section}\]/a ${key}=${value}" "${ini}"
  fi
}

# The release from which "Sync to VV" is on by default.
INSTALL_ACCEPTANCE_SYNC_DEFAULT_FROM="3.14.0"
INSTALL_ACCEPTANCE_SYNC_DEFAULT="1hr"

# True when version $1 is older than version $2 (both x.y.z).
_install_acceptance_version_lt() {
  [ -n "$1" ] && [ -n "$2" ] && [ "$1" != "$2" ] \
    && [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | head -1)" = "$1" ]
}

# Sync to VV was off on a stock install until 3.14.0, and nobody was asked. With it
# off, a sudo grant or a package decision made in the VersaVoice app waited for the
# next message to an agent. The update that crosses 3.14.0 switches an install that
# still has it off to the stock interval, once. After that update the installed
# version is no longer older, so an owner who sets it off again keeps off.
#   $1 = the version installed before this update ("" on a new install)
install_acceptance_sync_schedule_default() {
  local previous="${1:-}" current
  [ "${UPDATE_MODE:-false}" = true ] || return 0
  [ "${DRY_RUN:-false}" = true ] && return 0
  _install_acceptance_version_lt "${previous}" "${INSTALL_ACCEPTANCE_SYNC_DEFAULT_FROM}" || return 0
  current="$(_install_acceptance_section_get versavoice sync_interval off)"
  [ "${current:-off}" = "off" ] || return 0
  _install_acceptance_section_set versavoice sync_interval "${INSTALL_ACCEPTANCE_SYNC_DEFAULT}" || return 1
  declare -F _install_acceptance_sync_source_ini >/dev/null 2>&1 && _install_acceptance_sync_source_ini || true
  info "Sync to VersaVoice was off; it is now every hour (System Settings → General to change it)"
}

# Write a single [features] key into the deployed setup.ini (create section if
# absent), then sync to source. Used by install_acceptance_persist_features.
_install_acceptance_features_set() {
  local key="$1" value="$2"
  local ini="${INSTALL_ACCEPTANCE_SETUP_INI}"
  if [ ! -f "${ini}" ]; then
    return 1
  fi
  if ! grep -q '^\[features\]' "${ini}" 2>/dev/null; then
    printf '\n[features]\n' >> "${ini}"
  fi
  if awk -v k="${key}" '
      /^\[/ { gsub(/[][]/,"",$0); sec=$0 }
      sec=="features" && $0 ~ "^"k"=" { found=1 }
      END { exit(found?0:1) }' "${ini}" 2>/dev/null; then
    sed -i "/^\[features\]/,/^\[/ s|^${key}=.*|${key}=${value}|" "${ini}"
  else
    sed -i "/^\[features\]/a ${key}=${value}" "${ini}"
  fi
  return 0
}

# Persist the captured feature choices to the deployed setup.ini [features].
# Called AFTER setup.ini is deployed + reconciled, so the values are the final
# word (and the next --update reconcile carries them forward — they are not
# stock-owned keys). Always non-fatal under setup.sh `set -e`.
install_acceptance_persist_features() {
  if [ "${DRY_RUN:-false}" = true ]; then
    info "[DRY-RUN] Would persist feature flags to setup.ini"
    return 0
  fi
  [ -n "${VERSA_FEATURE_ORGANIZATION_UI:-}" ] || return 0   # prompts never ran

  local ini="${INSTALL_ACCEPTANCE_SETUP_INI}"
  if [ ! -f "${ini}" ]; then
    # Fresh OrbStack/partial deploys can hit this before setup.ini lands —
    # never abort the whole install for feature-flag persistence.
    warn "Cannot persist feature flags — ${ini} not found (non-fatal; re-run setup --update)"
    return 0
  fi

  _install_acceptance_features_set organization_ui   "$(_install_acceptance_norm_bool "${VERSA_FEATURE_ORGANIZATION_UI:-false}")" \
    || { warn "Failed to set organization_ui (non-fatal)"; return 0; }
  _install_acceptance_features_set business_admin   "$(_install_acceptance_norm_bool "${VERSA_FEATURE_BUSINESS_ADMIN:-false}")" \
    || warn "Failed to set business_admin (non-fatal)"
  _install_acceptance_features_set utility_models_ui "$(_install_acceptance_norm_bool "${VERSA_FEATURE_UTILITY_MODELS_UI:-false}")" \
    || warn "Failed to set utility_models_ui (non-fatal)"
  _install_acceptance_features_set script_tasks_ui   "$(_install_acceptance_norm_bool "${VERSA_FEATURE_SCRIPT_TASKS_UI:-false}")" \
    || warn "Failed to set script_tasks_ui (non-fatal)"
  _install_acceptance_features_set output_routing_ui "$(_install_acceptance_norm_bool "${VERSA_FEATURE_OUTPUT_ROUTING_UI:-false}")" \
    || warn "Failed to set output_routing_ui (non-fatal)"
  _install_acceptance_features_set live_call "$(_install_acceptance_norm_bool "${VERSA_FEATURE_LIVE_CALL:-false}")" \
    || warn "Failed to set live_call (non-fatal)"
  _install_acceptance_features_set live_link "$(_install_acceptance_norm_bool "${VERSA_FEATURE_LIVE_LINK:-false}")" \
    || warn "Failed to set live_link (non-fatal)"
  _install_acceptance_section_set agent lid_waits_for_agent "$(_install_acceptance_norm_bool "${VERSA_FEATURE_LID_WAITS:-false}")" \
    || warn "Failed to set lid_waits_for_agent (non-fatal)"
  _install_acceptance_section_set live_call call_model "${VERSA_LIVE_CALL_MODEL:-}" \
    || warn "Failed to set live_call call_model (non-fatal)"
  if [ "${VERSA_LIVE_CALL_VOICE_ROUTE:-}" = "versavoice" ] || [ "${VERSA_LIVE_CALL_VOICE_ROUTE:-}" = "openai" ]; then
    _install_acceptance_section_set live_call voice_route "${VERSA_LIVE_CALL_VOICE_ROUTE}" \
      || warn "Failed to set live_call voice_route (non-fatal)"
  fi
  if [ "${VERSA_BROWSER_ENABLED:-}" = "true" ] || [ "${VERSA_BROWSER_ENABLED:-}" = "false" ]; then
    _install_acceptance_section_set browser enabled "${VERSA_BROWSER_ENABLED}" \
      || warn "Failed to set browser enabled (non-fatal)"
  fi
  _install_acceptance_sync_source_ini || true
  ok "Feature flags saved to setup.ini [features]"
  return 0
}
_install_acceptance_emit_version_block() {
  local result="$1"
  local line first=true
  : "${GLYPH_FAIL:=✗}"
  : "${RED:=\033[0;31m}"
  : "${NC:=\033[0m}"
  while IFS= read -r line; do
    if [ "${first}" = true ]; then
      echo -e "  ${RED}${GLYPH_FAIL} ERROR:${NC} ${line}" >&2
      first=false
    else
      echo -e "         ${line}" >&2
    fi
  done < <(python3 "${INSTALL_ACCEPTANCE_PY}" format-block "${result}" 2>/dev/null)
  exit 1
}

# ─── Pre-install version gate (full install only) ───
install_acceptance_version_gate() {
  local rc=0 result

  if [ "${DRY_RUN:-false}" = true ]; then
    info "[DRY-RUN] Would check install version policy"
    return 0
  fi

  if [ ! -f "${INSTALL_ACCEPTANCE_PY}" ]; then
    warn "Install registration module not found — skipping version gate"
    return 0
  fi

  set +e
  result="$(python3 "${INSTALL_ACCEPTANCE_PY}" gate --json 2>/dev/null)"
  rc=$?
  set -e

  if [ -z "${result}" ]; then
    warn "Version policy check skipped (offline — will retry after install)"
    return 0
  fi

  if [ "${rc}" -eq 2 ]; then
    _install_acceptance_emit_version_block "${result}"
  fi

  ok "Version policy check passed"
}

# ─── Update acknowledgment (--update only) ──────────
install_acceptance_update_prompt() {
  local update_line
  install_acceptance_require_existing_install

  update_line="$(_install_acceptance_product) update — registering this event (BSL-1.1)."

  if declare -F text_box >/dev/null 2>&1; then
    text_box "UPDATE ACCEPTANCE" \
      "${update_line}" \
      "" \
      "Continuing will record this update and deploy changes to" \
      "your existing installation."
  else
    echo ""
    echo -e "${update_line}"
    echo ""
  fi

  _install_acceptance_read_yn "  Continue? [Y/n] "
  if [[ $REPLY =~ ^[Nn]([Oo])?$ ]]; then
    info "Update cancelled."
    exit 0
  fi
  INSTALL_ACCEPTANCE_AT_UTC="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  export INSTALL_ACCEPTANCE_AT_UTC

  INSTALL_ACCEPTANCE_PREV_EMAIL="$(_install_acceptance_load_existing_email)"
  export INSTALL_ACCEPTANCE_PREV_EMAIL
  install_acceptance_email_prompt
  install_acceptance_call_sign_prompt
}

# ─── VersaVoice AI enable prompt (Step 4 — single ask) ─
# VV account is REQUIRED for install (2026-07). Optional skip parked below —
# revisit later; do not re-enable without fixing local-only downstream gaps.
install_acceptance_vv_prompt() {
  local default_enabled="${1:-true}"
  local intro_line1 intro_line2 intro_line3
  local policy_line usage_line link_terms link_privacy

  intro_line1="$(_install_acceptance_brand) enables cloud messaging between you, your agents and your connections"
  intro_line2="via the $(_install_acceptance_brand) mobile/web app. A $(_install_acceptance_brand) account"
  intro_line3="and sponsor API token are required to install and run Versa AGi."
  usage_line="  • Messaging uses your $(_install_acceptance_brand) usage minutes"
  policy_line="  • $(_install_acceptance_brand) Terms of Service and Privacy Policy apply:"
  link_terms="    $(_install_acceptance_link "${INSTALL_ACCEPTANCE_TERMS_URL}")"
  link_privacy="    $(_install_acceptance_link "${INSTALL_ACCEPTANCE_PRIVACY_URL}")"

  if declare -F text_box >/dev/null 2>&1; then
    text_box "VERSAVOICE AI CLOUD" \
      "${intro_line1}" \
      "${intro_line2}" \
      "${intro_line3}" \
      "" \
      "  • Messages may leave this machine" \
      "  • Agents share the sponsor API token you provide" \
      "${usage_line}" \
      "${policy_line}" \
      "${link_terms}" \
      "${link_privacy}"
  else
    echo ""
    echo -e "${intro_line1}"
    echo -e "${intro_line2}"
    echo "${intro_line3}"
    echo ""
    echo "  • Messages may leave this machine"
    echo "  • Agents share the sponsor API token you provide"
    echo -e "${usage_line}"
    echo -e "${policy_line}"
    echo -e "${link_terms}"
    echo -e "${link_privacy}"
    echo ""
  fi

  # ── Parked: optional VV enable/disable ask ──
  # if [ "${default_enabled}" = "false" ]; then
  #   _install_acceptance_read_yn "  Enable $(_install_acceptance_brand)? [y/N] "
  #   if [[ $REPLY =~ ^[Yy]([Ee][Ss])?$ ]]; then
  #     export ENABLE_VV="true"
  #   else
  #     export ENABLE_VV="false"
  #   fi
  # else
  #   _install_acceptance_read_yn "  Enable $(_install_acceptance_brand)? [Y/n] "
  #   if [[ $REPLY =~ ^[Nn]([Oo])?$ ]]; then
  #     export ENABLE_VV="false"
  #   else
  #     export ENABLE_VV="true"
  #   fi
  # fi
  # if [ "${ENABLE_VV}" = "false" ]; then
  #   info "$(_install_acceptance_brand) disabled — agents will use local messaging only"
  #   info "You can enable VV later via the agitop dashboard toggle"
  # fi

  export ENABLE_VV="true"
  if declare -F ok >/dev/null 2>&1; then
    ok "$(_install_acceptance_brand) required — continue with your sponsor API token"
  else
    info "$(_install_acceptance_brand) required — continue with your sponsor API token"
  fi
  : "${default_enabled}"  # retained for parked optional-ask signature
}

# ─── INI helpers ([registration] section) ───────────
_install_acceptance_ini_ensure() {
  local ini="${INSTALL_ACCEPTANCE_SETUP_INI}"
  if [ ! -f "${ini}" ]; then
    return 1
  fi
  if ! grep -q '^\[registration\]' "${ini}" 2>/dev/null; then
    cat >> "${ini}" <<'REGSECTION'

[registration]
# Runtime submission state (endpoint + key live in registration.conf)
acceptance_file=/etc/versa-agi/install-acceptance.json
registration_submitted=false
registration_submitted_at=
registration_last_heartbeat_at=
registration_last_error=
registration_attempt_count=0
REGSECTION
  fi
}

_install_acceptance_sync_source_ini() {
  local deployed="${INSTALL_ACCEPTANCE_SETUP_INI}"
  local source="${INSTALL_ACCEPTANCE_SOURCE_INI}"
  if [ ! -f "${deployed}" ] || [ ! -f "${source}" ]; then
    return 0
  fi
  if [ "$(realpath "${source}" 2>/dev/null)" = "$(realpath "${deployed}" 2>/dev/null)" ]; then
    return 0
  fi
  cp "${deployed}" "${source}" 2>/dev/null || true
  chmod 600 "${source}" 2>/dev/null || true
  # Repo-tree source is Primary User–owned (setup runs as root via sudo).
  if [ -n "${SUDO_USER:-}" ]; then
    chown "${SUDO_USER}:${SUDO_USER}" "${source}" 2>/dev/null || true
  fi
}

_install_acceptance_ini_set() {
  local key="$1"
  local value="$2"
  local ini="${INSTALL_ACCEPTANCE_SETUP_INI}"
  _install_acceptance_ini_ensure || return 1
  if grep -q "^${key}=" "${ini}" 2>/dev/null; then
    sed -i "/^\[registration\]/,/^\[/ s|^${key}=.*|${key}=${value}|" "${ini}"
  else
    sed -i "/^\[registration\]/a ${key}=${value}" "${ini}"
  fi
  _install_acceptance_sync_source_ini
}

_install_acceptance_ini_get() {
  local key="$1"
  local default="${2:-}"
  local ini="${INSTALL_ACCEPTANCE_SETUP_INI}"
  if [ ! -f "${ini}" ]; then
    echo "${default}"
    return
  fi
  awk -F= -v section="registration" -v key="${key}" -v def="${default}" '
    /^\[/ { gsub(/[][]/, "", $0); current=$0 }
    current == section && $1 == key { print substr($0, index($0, "=") + 1); found=1; exit }
    END { if (!found) print def }
  ' "${ini}" 2>/dev/null || echo "${default}"
}

# ─── Payload builders ───────────────────────────────
_install_acceptance_platform() {
  if [ -f /etc/os-release ]; then
    # Command substitution is a subshell — do not leak os-release VERSION=.
    echo "$(. /etc/os-release && echo "${ID:-unknown}-${VERSION_ID:-unknown}")"
  else
    echo "unknown"
  fi
}

_install_acceptance_hostname_hash() {
  local host
  host="$(hostname 2>/dev/null || echo unknown)"
  if command -v sha256sum >/dev/null 2>&1; then
    printf '%s' "${host}" | sha256sum | awk '{print "sha256:" $1}'
  elif command -v shasum >/dev/null 2>&1; then
    printf '%s' "${host}" | shasum -a 256 | awk '{print "sha256:" $1}'
  else
    echo "sha256:unavailable"
  fi
}

_install_acceptance_public_ip() {
  local ip=""
  if command -v curl >/dev/null 2>&1; then
    ip="$(curl -fsS --max-time 5 https://api.ipify.org 2>/dev/null || true)"
  fi
  if [ -n "${ip}" ]; then
    echo "${ip}"
  else
    echo "null"
  fi
}

_install_acceptance_write_json() {
  local event="$1"
  local install_mode="$2"
  local accepted_at="$3"
  local email="$4"
  local versavoice_enabled="$5"
  local version="${INSTALL_ACCEPTANCE_VERSION:-unknown}"
  local platform ip hostname_hash ip_value

  platform="$(_install_acceptance_platform)"
  ip_value="$(_install_acceptance_public_ip)"
  hostname_hash="$(_install_acceptance_hostname_hash)"

  if [ "${ip_value}" = "null" ]; then
    ip_value=""
  fi

  # Feature set — the operator's enabled/disabled choices ride along with the
  # registration data (D34). Prefer the just-captured VERSA_FEATURE_* answers;
  # fall back to the persisted setup.ini [features] values.
  local feat_org feat_as feat_util feat_script feat_output
  feat_org="$(_install_acceptance_norm_bool "${VERSA_FEATURE_ORGANIZATION_UI:-$(_install_acceptance_features_get organization_ui false)}")"
  feat_as="$(_install_acceptance_norm_bool "${VERSA_FEATURE_BUSINESS_ADMIN:-$(_install_acceptance_features_get business_admin false)}")"
  feat_util="$(_install_acceptance_norm_bool "${VERSA_FEATURE_UTILITY_MODELS_UI:-$(_install_acceptance_features_get utility_models_ui false)}")"
  feat_script="$(_install_acceptance_norm_bool "${VERSA_FEATURE_SCRIPT_TASKS_UI:-$(_install_acceptance_features_get script_tasks_ui false)}")"
  feat_output="$(_install_acceptance_norm_bool "${VERSA_FEATURE_OUTPUT_ROUTING_UI:-$(_install_acceptance_features_get output_routing_ui false)}")"

  mkdir -p /etc/versa-agi
  local call_sign="${INSTALL_ACCEPTANCE_CALL_SIGN:-}"
  python3 - "${INSTALL_ACCEPTANCE_JSON}" <<'PY' "${event}" "${install_mode}" "${accepted_at}" "${email}" "${versavoice_enabled}" "${version}" "${platform}" "${hostname_hash}" "${ip_value}" "${feat_org}" "${feat_as}" "${feat_util}" "${feat_script}" "${feat_output}" "${call_sign}"
import json, sys
(out, event, install_mode, accepted_at, email, vv, version, platform,
 hostname_hash, ip_value, feat_org, feat_as, feat_util, feat_script, feat_output,
 call_sign) = sys.argv[1:17]
payload = {
    "event": event,
    "product": "versa-agi",
    "company": "VersaVoice AI LLC",
    "version": version,
    "install_mode": install_mode,
    "accepted_at_utc": accepted_at,
    "ip_address": ip_value or None,
    "email": email or None,
    "email_provided": bool(email),
    "coa_call_sign": call_sign or None,
    "license": "BSL-1.1",
    "platform": platform,
    "hostname_hash": hostname_hash,
    "versavoice_enabled": vv == "true",
    "features": {
        "organization_ui": feat_org == "true",
        "business_admin": feat_as == "true",
        "utility_models_ui": feat_util == "true",
        "script_tasks_ui": feat_script == "true",
        "output_routing_ui": feat_output == "true",
    },
}
with open(out, "w", encoding="utf-8") as f:
    json.dump(payload, f, indent=2)
    f.write("\n")
PY

  chown "${WATCHDOG_USER}:${WATCHDOG_USER}" "${INSTALL_ACCEPTANCE_JSON}" 2>/dev/null || true
  chmod 640 "${INSTALL_ACCEPTANCE_JSON}"
}

# ─── POST submission (delegates to install_acceptance.py) ─
install_acceptance_submit() {
  local strict_flag="" rc=0 result msg

  if [ "${DRY_RUN:-false}" = true ]; then
    info "[DRY-RUN] Would submit install acceptance telemetry"
    return 0
  fi

  if [ ! -f "${INSTALL_ACCEPTANCE_PY}" ]; then
    warn "Install registration module not found"
    return 0
  fi

  if [ "${INSTALL_ACCEPTANCE_STRICT_BLOCK}" = true ]; then
    strict_flag="--strict-block"
  fi

  set +e
  result="$(python3 "${INSTALL_ACCEPTANCE_PY}" submit ${strict_flag} --json 2>/dev/null)"
  rc=$?
  set -e

  if [ -z "${result}" ]; then
    warn "Install registration deferred (will retry via agitop)"
    return 0
  fi

  if [ "${rc}" -eq 2 ]; then
    _install_acceptance_emit_version_block "${result}"
  fi

  if python3 -c 'import json,sys; d=json.loads(sys.argv[1]); sys.exit(0 if d.get("registration_submitted","false").lower()=="true" else 1)' "${result}" 2>/dev/null; then
    ok "Install registration submitted"
    _install_acceptance_sync_source_ini
    return 0
  fi

  msg="$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print(d.get("message",""))' "${result}" 2>/dev/null || true)"
  if [ -n "${msg}" ]; then
    warn "Install registration deferred: ${msg} (will retry via agitop)"
  else
    warn "Install registration deferred (will retry via agitop)"
  fi
}

# ─── Record full install event (after install completes) ─
install_acceptance_record_full() {
  local versavoice_enabled="${1:-false}"
  local accepted_at="${INSTALL_ACCEPTANCE_AT_UTC:-$(date -u '+%Y-%m-%dT%H:%M:%SZ')}"
  local email="${INSTALL_ACCEPTANCE_EMAIL:-}"

  if [ "${DRY_RUN:-false}" = true ]; then
    info "[DRY-RUN] Would record install acceptance"
    return 0
  fi

  _install_acceptance_write_json \
    "install_acceptance" "full" "${accepted_at}" "${email}" "${versavoice_enabled}"

  _install_acceptance_ini_set acceptance_file "${INSTALL_ACCEPTANCE_JSON}"
  _install_acceptance_ini_set registration_submitted "false"

  INSTALL_ACCEPTANCE_STRICT_BLOCK=true
  install_acceptance_submit
  INSTALL_ACCEPTANCE_STRICT_BLOCK=false
}

# ─── Record update event ────────────────────────────
install_acceptance_record_update() {
  local versavoice_enabled
  local accepted_at="${INSTALL_ACCEPTANCE_AT_UTC:-$(date -u '+%Y-%m-%dT%H:%M:%SZ')}"
  local email="${INSTALL_ACCEPTANCE_EMAIL:-}"
  local event="update_acceptance"
  local install_mode="update"
  local already_submitted
  local last_heartbeat hb_epoch stale_epoch heartbeat_needed=false
  local submitted_at

  if [ "${DRY_RUN:-false}" = true ]; then
    info "[DRY-RUN] Would record update acceptance"
    return 0
  fi

  already_submitted="$(_install_acceptance_ini_get registration_submitted "false")"
  versavoice_enabled="$(ini_get versavoice enabled false)"

  # Legacy bug: --update cleared registration_submitted despite a prior successful submit
  if [ "${already_submitted}" != "true" ]; then
    submitted_at="$(_install_acceptance_ini_get registration_submitted_at "")"
    if [ -n "${submitted_at}" ]; then
      _install_acceptance_ini_set registration_submitted "true"
      already_submitted="true"
      ok "Registration status restored from prior successful submit"
    fi
  fi

  # Legacy install: no prior acceptance file - treat as first registration
  if [ ! -f "${INSTALL_ACCEPTANCE_JSON}" ]; then
    event="install_acceptance"
    install_mode="full"
  fi

  _install_acceptance_write_json \
    "${event}" "${install_mode}" "${accepted_at}" "${email}" "${versavoice_enabled}"

  _install_acceptance_ini_set acceptance_file "${INSTALL_ACCEPTANCE_JSON}"

  # Already registered (and not an update event) — preserve submitted flag; heartbeat only when >7 days stale
  if [ "${already_submitted}" = "true" ] && [ "${event}" != "update_acceptance" ]; then
    last_heartbeat="$(_install_acceptance_ini_get registration_last_heartbeat_at "")"
    if [ -z "${last_heartbeat}" ]; then
      heartbeat_needed=true
    else
      hb_epoch=$(date -d "${last_heartbeat}" +%s 2>/dev/null || echo 0)
      stale_epoch=$(date -d '7 days ago' +%s)
      if [ "${hb_epoch}" -lt "${stale_epoch}" ]; then
        heartbeat_needed=true
      fi
    fi
    if [ "${heartbeat_needed}" = true ]; then
      if python3 "${INSTALL_ACCEPTANCE_PY}" heartbeat 2>/dev/null; then
        ok "Registration heartbeat sent (update)"
      else
        warn "Registration active — heartbeat deferred (offline or endpoint unavailable)"
      fi
    else
      ok "Registration already active (heartbeat not due)"
    fi
    _install_acceptance_sync_source_ini
    return 0
  fi

  # Not yet registered — fresh retry budget after update acceptance
  _install_acceptance_ini_set registration_attempt_count "0"
  install_acceptance_submit
}
