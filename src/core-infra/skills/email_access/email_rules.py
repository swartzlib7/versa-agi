"""Rules of the email library that touch no network and no file.

The settings of a credential record, sender lists, the sorting classes of
closed mode, and the checks on text that goes into a header or a file name.
"""
from __future__ import annotations

import os
import re

OPEN = "open"
CLOSED = "closed"

APPROVED = "whitelist"
BLOCKED = "blacklisted"
SYSTEM = "system"
PROMOTIONAL = "promotional"
UNKNOWN = "unknown"

# Senders that are programs, not people: notices, alerts, bounces.
SYSTEM_MARKS = (
    "noreply", "no-reply", "notifications", "alert", "security",
    "accounts.google.com", "amazonaws.com", "cloudplatform",
    "googlecloud", "payments-noreply", "ads-noreply",
    "donotreply", "no_reply", "automated", "mailer",
    "postmaster", "bounce", "daemon",
)
# Marketing: looked for in the sender's address and in the subject.
PROMOTIONAL_MARKS = (
    "ads-noreply", "marketing", "newsletter", "promo",
    "offers", "deals", "campaign", "unsubscribe",
    "mailchimp", "sendgrid", "hubspot", "constantcontact",
)

_ADDRESS = re.compile(r"^[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)*$")
_ENCRYPTIONS = {"imap": ("ssl", "starttls", "none"), "smtp": ("starttls", "ssl", "none")}
_DEFAULT_ENCRYPTION = {"imap": "ssl", "smtp": "starttls"}
_DEFAULT_PORT = {"imap": 993, "smtp": 587}


class EmailError(Exception):
    """A failure the caller can act on: what happened, and what to do next."""

    def __init__(self, message, next_step=""):
        super().__init__(message)
        self.message = message
        self.next_step = next_step

    def __str__(self):
        return f"{self.message} {self.next_step}".strip()


def address_of(text):
    """The bare address in `Name <jo@example.com>` or `jo@example.com`, lower case."""
    value = str(text or "").strip()
    if "<" in value and ">" in value:
        value = value.split("<", 1)[1].split(">", 1)[0]
    return value.strip().strip("\"'").lower()


def name_of(text):
    """The display name in `Name <jo@example.com>`, or nothing."""
    value = str(text or "")
    if "<" not in value:
        return ""
    return value.split("<", 1)[0].strip().strip("\"'").strip()


def require_address(text, what="mail address"):
    """A well-formed address, lower case. Refuses anything that could name a path."""
    value = address_of(text)
    if not _ADDRESS.match(value) or ".." in value:
        raise EmailError(f"'{text}' is not a {what}.", "Give it as name@domain, for example jo@example.com.")
    return value


def setting(config, group, key, flat_key=None, default=None):
    """A value from the nested form (config[group][key]) or the flat form (config[flat_key])."""
    nested = config.get(group) if isinstance(config, dict) else None
    if isinstance(nested, dict):
        value = nested.get(key)
        return default if value is None else value
    if flat_key and isinstance(config, dict):
        value = config.get(flat_key)
        return default if value is None else value
    return default


def sign_in(config, mailbox):
    """(user name, password) of a record. The user name is the mailbox when none is set."""
    auth = config.get("auth") if isinstance(config.get("auth"), dict) else {}
    username = auth.get("username") or config.get("username") or mailbox
    password = auth.get("password") or config.get("password") or ""
    return str(username), str(password)


def server(config, kind):
    """Host, port, encryption and timeout of the IMAP or the SMTP server of a record."""
    encryption = setting(config, kind, "encryption")
    if encryption is None and kind == "smtp" and config.get("smtp_ssl") is True:
        encryption = "ssl"
    encryption = str(encryption or _DEFAULT_ENCRYPTION[kind]).lower()
    if encryption not in _ENCRYPTIONS[kind]:
        raise EmailError(
            f"The record's {kind}.encryption is '{encryption}'.",
            f"Set it to one of: {', '.join(_ENCRYPTIONS[kind])}.")
    try:
        port = int(setting(config, kind, "port", f"{kind}_port", _DEFAULT_PORT[kind]))
        timeout = float(setting(config, kind, "timeout", None, 30))
    except (TypeError, ValueError):
        raise EmailError(f"The record's {kind}.port or {kind}.timeout is not a number.",
                         "Correct it in the credential record.")
    if kind == "imap" and encryption == "starttls" and port == 993:
        raise EmailError("The record names imap.encryption starttls with port 993, the port for ssl.",
                         "Set imap.encryption to ssl, or imap.port to 143.")
    return {
        "host": str(setting(config, kind, "host", f"{kind}_host") or "").strip(),
        "port": port,
        "encryption": encryption,
        "timeout": timeout,
    }


def check_settings(config, mailbox, kinds=("imap", "smtp")):
    """Refuse a record that cannot work, naming every setting that is missing."""
    if not isinstance(config, dict):
        raise EmailError("The credential record's settings are not a JSON object.",
                         "Write the settings as the skill email_access shows, section Set up a mailbox.")
    own = address_of(config.get("email_address"))
    if own and own != mailbox:
        raise EmailError(
            f"This credential record is for {own}, not for {mailbox}.",
            "Use the record of the mailbox you named, or name the mailbox the record is for.")
    auth = config.get("auth") if isinstance(config.get("auth"), dict) else {}
    kind_of_sign_in = str(auth.get("type") or "basic").lower()
    if kind_of_sign_in not in ("basic", "password"):
        raise EmailError(
            f"The record asks for sign-in type '{kind_of_sign_in}'. Only a user name with a password is supported.",
            "Use an app password from the mail provider and set auth.type to basic.")
    missing = [f"{kind}.host" for kind in kinds if not server(config, kind)["host"]]
    if not sign_in(config, mailbox)[1]:
        missing.append("auth.password")
    if missing:
        raise EmailError(
            f"The credential record for {mailbox} has no {', '.join(missing)}.",
            "Add it to the record: skill email_access, section Set up a mailbox.")


def mode(config):
    """`open` (mail from anyone is handled) or `closed`. `open` when the record does not say."""
    value = setting(config, "processing", "mode", "processing_mode", OPEN)
    return CLOSED if str(value).lower() == CLOSED else OPEN


def record_list(config, key):
    """A sender list kept in the record itself (`processing.whitelist`, `processing.blacklist`)."""
    values = setting(config, "processing", key, None, []) or []
    if isinstance(values, str):
        values = [values]
    return [address_of(item) for item in values if address_of(item)]


def parse_sender_list(text):
    """Addresses of a sender list file: one per line, `#` starts a comment."""
    found = []
    for line in str(text or "").splitlines():
        value = address_of(line.split("#", 1)[0])
        if value and value not in found:
            found.append(value)
    return found


def classify(sender, subject, approved, blocked):
    """The sorting class of one message in closed mode.

    Blocked comes first, then approved, then what looks like a program's notice,
    then marketing. Everything else is a sender nobody has decided on.
    """
    address = address_of(sender)
    if address in blocked:
        return BLOCKED
    if address in approved:
        return APPROVED
    if any(mark in address for mark in SYSTEM_MARKS):
        return SYSTEM
    low_subject = str(subject or "").lower()
    if any(mark in address or mark in low_subject for mark in PROMOTIONAL_MARKS):
        return PROMOTIONAL
    return UNKNOWN


def safe_file_name(name, taken=()):
    """A file name for a saved attachment: no folder part, and not one already used."""
    base = os.path.basename(str(name or "").replace("\\", "/")).strip()
    base = re.sub(r"[\x00-\x1f\x7f]", "", base).lstrip(".")
    if not base:
        base = "attachment"
    stem, ext = os.path.splitext(base)
    candidate, count = base, 1
    while candidate in taken:
        count += 1
        candidate = f"{stem}-{count}{ext}"
    return candidate


def header_line(value, what):
    """Text for a mail header. A line break would start a new header, so there is none."""
    text = str(value or "")
    if what == "subject":
        return " ".join(text.split())
    if "\r" in text or "\n" in text:
        raise EmailError(f"The {what} holds a line break.", f"Give the {what} on one line.")
    return text.strip()


def split_addresses(text):
    """Recipients from `a@example.com, b@example.com`."""
    return [part.strip() for part in str(text or "").split(",") if part.strip()]


def shown_time(moment):
    """A mail's date in this machine's zone, with the zone's name. Text as given when it is no date."""
    try:
        local = moment.astimezone()
    except (AttributeError, ValueError, OverflowError, OSError):
        return str(moment or "")
    return local.strftime("%Y-%m-%d %H:%M %Z").strip()
