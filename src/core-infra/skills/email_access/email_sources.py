"""Where a mailbox's settings come from, and what an instance keeps about its mailboxes.

A mailbox's settings (servers, user, password, sorting) are a credential record
in Organization or in Versa - Business Admin. This module finds the record,
reads it, and keeps the instance's own files: the mailbox register and the
sender lists. It opens no mail connection and prints nothing.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar

from email_rules import EmailError, parse_sender_list, require_address

ORGANIZATION = "organization"
BUSINESS_ADMIN = "business-admin"
STORE_NAMES = {ORGANIZATION: "Organization", BUSINESS_ADMIN: "Business Admin"}

REGISTER_FILE = "mailboxes.json"
BLOCKED_FILE = "blocked_senders.txt"
APPROVED_FILE = "approved_senders.txt"

# The instance's files are shared by every agent through the group of the
# shared project. The modes are set here, never left to an account's umask.
FOLDER_MODE = 0o2770
FILE_MODE = 0o660

# Business Admin's sign-in asks for a small proof of work. A larger one than
# this is not a sign-in page any more; give up instead of working for minutes.
MAX_DIFFICULTY = 6
PROOF_SECONDS = 60


class Reference:
    """Which credential record holds a mailbox's settings."""

    def __init__(self, store, record_id):
        self.store = store
        self.record_id = str(record_id)

    def __str__(self):
        return f"{self.store}:{self.record_id}"

    def __eq__(self, other):
        return isinstance(other, Reference) and str(self) == str(other)

    def described(self):
        kind = "credential" if self.store == ORGANIZATION else "Credential"
        return f"{STORE_NAMES[self.store]} {kind} {self.record_id}"


def parse_reference(text):
    """`organization:3`, `business-admin:<id>`, or a bare id.

    A bare whole number is an Organization credential. Any other bare value is
    a Business Admin Credential. A prefix says it outright.
    """
    value = str(text if text is not None else "").strip()
    if not value:
        raise EmailError("No credential was given.",
                         "Give one as organization:<number> or business-admin:<id>.")
    if ":" in value:
        store, record_id = value.split(":", 1)
        store, record_id = store.strip().lower(), record_id.strip()
        if store not in STORE_NAMES or not record_id:
            raise EmailError(f"'{value}' is not a credential reference.",
                             "Give it as organization:<number> or business-admin:<id>.")
    else:
        store, record_id = (ORGANIZATION if value.isdigit() else BUSINESS_ADMIN), value
    if store == ORGANIZATION and not record_id.isdigit():
        raise EmailError(f"An Organization credential has a number, not '{record_id}'.",
                         "List them without their secrets: email_cli.py credentials")
    return Reference(store, record_id)


# ── The instance's own files ─────────────────────────────────────────────

def data_folder(environ=None, library_file=None):
    """The folder of the instance's email files: `workspace/AGi-Tools/email_access`.

    Found from where this library is installed (`<environment root>/.agent/skills/
    email_access/`), so it needs no variable and no working folder. The variable
    EMAIL_ACCESS_DATA names another folder.
    """
    environ = os.environ if environ is None else environ
    named = (environ.get("EMAIL_ACCESS_DATA") or "").strip()
    if named:
        return named
    here = os.path.dirname(os.path.abspath(library_file or __file__))
    root = os.path.dirname(os.path.dirname(os.path.dirname(here)))
    return os.path.join(root, "workspace", "AGi-Tools", "email_access")


def _who_owns(path):
    try:
        import pwd
        info = os.stat(path)
        return f"owner {pwd.getpwuid(info.st_uid).pw_name}, mode {info.st_mode & 0o7777:o}"
    except (OSError, KeyError, ImportError):
        return "owner not readable"


def _ensure_folder(folder):
    """Make an instance folder, with the mode every agent needs to write in it."""
    if os.path.isdir(folder):
        return
    parent = os.path.dirname(folder.rstrip(os.sep))
    if not os.path.isdir(parent):
        if os.path.basename(parent) == "AGi-Tools" or not os.path.isdir(os.path.dirname(parent)):
            raise EmailError(
                f"The shared project folder {parent} is not there.",
                "Tell COA: every agent's workspace should hold the shared project AGi-Tools.")
        _ensure_folder(parent)
    try:
        os.mkdir(folder)
        os.chmod(folder, FOLDER_MODE)
    except OSError as exc:
        raise EmailError(
            f"The folder {folder} could not be made ({exc.strerror}; {parent}: {_who_owns(parent)}).",
            "Tell COA. The shared project folder must be writable by the group of all agents.")


def write_file(path, text):
    """Write one of the instance's files whole, readable and writable by every agent.

    The text goes into a new file beside the old one, which then takes its
    place. That needs only the folder's group right, so a file first written by
    another account can still be changed.
    """
    folder = os.path.dirname(path)
    _ensure_folder(folder)
    try:
        handle, temporary = tempfile.mkstemp(dir=folder, prefix=".writing-")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                out.write(text)
            os.chmod(temporary, FILE_MODE)
            os.replace(temporary, path)
        except OSError:
            if os.path.exists(temporary):
                os.remove(temporary)
            raise
    except OSError as exc:
        raise EmailError(
            f"{path} could not be written ({exc.strerror}; {folder}: {_who_owns(folder)}).",
            f"The owner of that folder runs: chmod {FOLDER_MODE:o} {folder}")


def read_file(path):
    """The text of one of the instance's files; nothing when it is not there."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except FileNotFoundError:
        return ""
    except OSError as exc:
        raise EmailError(f"{path} could not be read ({exc.strerror}; {_who_owns(path)}).",
                         f"Its owner runs: chmod {FILE_MODE:o} {path}")


def read_register(folder):
    """Mailbox address -> Reference, from the instance's register."""
    path = os.path.join(folder, REGISTER_FILE)
    text = read_file(path)
    if not text.strip():
        return {}
    try:
        stored = json.loads(text)
        return {require_address(mailbox): parse_reference(reference)
                for mailbox, reference in stored.items()}
    except (ValueError, AttributeError, EmailError):
        raise EmailError(f"The mailbox register {path} is not readable as written.",
                         "Open it and correct it: one line per mailbox, "
                         '"jo@example.com": "organization:3".')


def _write_register(folder, register):
    lines = {mailbox: str(reference) for mailbox, reference in sorted(register.items())}
    write_file(os.path.join(folder, REGISTER_FILE), json.dumps(lines, indent=2) + "\n")


def register_mailbox(folder, mailbox, reference):
    register = read_register(folder)
    register[require_address(mailbox, "mailbox address")] = reference
    _write_register(folder, register)


def forget_mailbox(folder, mailbox):
    """Take a mailbox out of the register. True when it was there."""
    register = read_register(folder)
    if register.pop(require_address(mailbox, "mailbox address"), None) is None:
        return False
    _write_register(folder, register)
    return True


def blocked_file(folder):
    return os.path.join(folder, BLOCKED_FILE)


def approved_file(folder, mailbox):
    return os.path.join(folder, require_address(mailbox, "mailbox address"), APPROVED_FILE)


def read_senders(path):
    return parse_sender_list(read_file(path))


def add_sender(path, sender):
    """Add one address to a sender list file. False when it was already there."""
    address = require_address(sender, "sender address")
    text = read_file(path)
    if address in parse_sender_list(text):
        return False
    if text and not text.endswith("\n"):
        text += "\n"
    write_file(path, text + address + "\n")
    return True


def remove_sender(path, sender):
    """Take one address out of a sender list file. False when it was not there."""
    address = require_address(sender, "sender address")
    text = read_file(path)
    kept = [line for line in text.splitlines() if parse_sender_list(line) != [address]]
    if len(kept) == len(text.splitlines()):
        return False
    write_file(path, "".join(line + "\n" for line in kept))
    return True


def resolve(mailbox, credential=None, folder=None):
    """The record that holds this mailbox's settings: the one given, else the registered one."""
    if credential is not None and str(credential).strip():
        return credential if isinstance(credential, Reference) else parse_reference(credential)
    folder = folder or data_folder()
    found = read_register(folder).get(mailbox)
    if found is None:
        raise EmailError(
            f"No credential record is registered for {mailbox}.",
            f"Register it once: email_cli.py mailbox add {mailbox} --credential "
            "organization:<number> (or business-admin:<id>). No record yet: skill email_access, "
            "section Set up a mailbox.")
    return found


# ── Organization ─────────────────────────────────────────────────────────

def run_agictl(arguments, timeout=30):
    """Run `agictl` as the calling account and return what it printed."""
    try:
        done = subprocess.run(["agictl", *arguments], capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise EmailError("The command agictl was not found.",
                         "Run this on the Versa AGi machine, as an agent.")
    except subprocess.TimeoutExpired:
        raise EmailError(f"agictl {' '.join(arguments[:2])} did not answer in {timeout} seconds.",
                         "Try again; if it repeats, tell COA.")
    return done.stdout


def _reply(text, what):
    whole = str(text or "").strip()
    for candidate in [whole] + list(reversed(whole.splitlines())):
        try:
            reply = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(reply, dict):
            return reply
    raise EmailError(f"Organization gave no readable answer for {what}.",
                     "Check that Organization is on for this machine (FEATURE AVAILABILITY in your prompt).")


def _settings_of(configuration, described):
    try:
        settings = json.loads(configuration) if isinstance(configuration, str) else configuration
    except ValueError:
        settings = None
    if not isinstance(settings, dict):
        raise EmailError(f"The settings of {described} are not a JSON object.",
                         "Write them as the skill email_access shows, section Set up a mailbox.")
    return settings


def organization_settings(record_id, run=None):
    """The settings of one Organization credential. The reply is read here and passed to no one.

    `--secret` asks for the stored values: without it the command prints `[hidden]` in the
    place of each secret.
    """
    run = run or run_agictl
    reference = Reference(ORGANIZATION, record_id)
    reply = _reply(run(["organization", "credential", "get", str(record_id), "--secret"]), reference.described())
    row = reply.get("row")
    if not reply.get("success") or not isinstance(row, dict):
        said = " ".join(str(reply.get("error") or "").split())[:200]
        if reply.get("code") == "not_found" or not said:
            raise EmailError(f"Organization has no credential {record_id}.",
                             "List them without their secrets: email_cli.py credentials")
        raise EmailError(f"Organization did not give credential {record_id}: {said}",
                         "Check that Organization is on for this machine (FEATURE AVAILABILITY in your prompt).")
    return _settings_of(row.get("configuration") or "{}", reference.described())


def organization_credentials(run=None):
    """Every Organization credential as id, name, type and mailbox. Never a secret."""
    run = run or run_agictl
    reply = _reply(run(["organization", "credential", "list", "--limit", "500"]), "its credentials")
    if not reply.get("success"):
        raise EmailError("Organization did not list its credentials.",
                         "Check that Organization is on for this machine.")
    listed = []
    for row in reply.get("rows") or []:
        try:
            settings = _settings_of(row.get("configuration") or "{}", "")
        except EmailError:
            settings = {}
        listed.append({
            "reference": f"{ORGANIZATION}:{row.get('id')}",
            "name": row.get("name") or "",
            "auth_type": row.get("auth_type") or "",
            "mailbox": str(settings.get("email_address") or ""),
        })
    return listed


# ── Versa - Business Admin ───────────────────────────────────────────────

SIGN_IN_NAMES = ("VBA_URL", "VBA_EMAIL", "VBA_PASSWORD")


def business_admin_sign_in(environ=None):
    """The calling agent's own Business Admin address and account, from its environment.

    `agictl execute` puts them there for the agent that runs the script: the
    address from the setting `[business_admin] url`, the account from what the
    agent stored with `agictl system set-key business_admin`.
    """
    environ = os.environ if environ is None else environ
    values = {name: environ.get(name) or "" for name in SIGN_IN_NAMES}
    values["VBA_URL"] = values["VBA_URL"].strip()
    values["VBA_EMAIL"] = values["VBA_EMAIL"].strip()
    missing = [name for name in SIGN_IN_NAMES if not values[name]]
    if missing:
        steps = []
        if "VBA_EMAIL" in missing or "VBA_PASSWORD" in missing:
            steps.append("Store your own Business Admin sign-in once: agictl system set-key "
                         "business_admin --email <your Business Admin address> --stdin, with the "
                         "password as one line on standard input, never as an argument.")
        if "VBA_URL" in missing:
            steps.append("The address of Business Admin is not stored. COA stores it: agictl "
                         "system config set-ini business_admin url <address>")
        steps.append("Run this in your own cycle with agictl execute: a Script Task gets no "
                     "sign-in. Do not write the sign-in into a file or a script.")
        raise EmailError(
            f"Your Business Admin sign-in did not reach this script (not set: {', '.join(missing)}).",
            " ".join(steps))
    base = values["VBA_URL"].rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise EmailError("VBA_URL is not a web address.",
                         "It starts with http:// or https://. COA stores it: agictl system "
                         "config set-ini business_admin url <address>")
    return base, values["VBA_EMAIL"], values["VBA_PASSWORD"]


def _call(opener, base, method, path, payload=None, timeout=20):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(base + path, data=data, method=method)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with opener.open(request, timeout=timeout) as answer:
            status, body = answer.status, answer.read()
    except urllib.error.HTTPError as refused:
        status, body = refused.code, refused.read()
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise EmailError(f"Business Admin did not answer at {base} ({reason}).",
                         "Check that it is running: skill business_admin_operate, section Operate.")
    try:
        parsed = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        parsed = {}
    return status, parsed if isinstance(parsed, dict) else {}


def _refusal(reply):
    error = reply.get("error") if isinstance(reply.get("error"), dict) else {}
    return str(error.get("code") or ""), str(error.get("message") or "")


def solve_challenge(nonce, difficulty, clock=time.monotonic):
    """The number that makes sha256("<nonce>:<number>") start with `difficulty` zeros."""
    if not isinstance(difficulty, int) or difficulty < 0 or difficulty > MAX_DIFFICULTY:
        raise EmailError(f"Business Admin's sign-in asked for a proof of work of size {difficulty}.",
                         "That is not its normal sign-in. Tell COA.")
    target, number, started = "0" * difficulty, 0, clock()
    while not hashlib.sha256(f"{nonce}:{number}".encode()).hexdigest().startswith(target):
        number += 1
        if number % 100000 == 0 and clock() - started > PROOF_SECONDS:
            raise EmailError("Business Admin's sign-in proof of work took too long.", "Try again.")
    return number


def business_admin_settings(record_id, environ=None):
    """The settings of one Business Admin Credential, read as the calling agent.

    The agent signs in with its own account and must be on the Credential's
    Users list. The value is returned to the caller and written nowhere.
    """
    reference = Reference(BUSINESS_ADMIN, record_id)
    base, email, password = business_admin_sign_in(environ)
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    status, reply = _call(opener, base, "GET", "/api/auth/challenge")
    challenge = reply.get("data") if isinstance(reply.get("data"), dict) else None
    if status != 200 or not challenge or "nonce" not in challenge:
        raise EmailError(f"{base} did not answer as Business Admin's sign-in (HTTP {status}).",
                         "Check VBA_URL: it is the address of Business Admin, without a path.")
    solution = solve_challenge(challenge.get("nonce"), challenge.get("difficulty"))
    status, reply = _call(opener, base, "POST", "/api/auth/login", {
        "email": email, "password": password,
        "challenge": {"nonce": challenge.get("nonce"), "issued": challenge.get("issued"),
                      "difficulty": challenge.get("difficulty"), "sig": challenge.get("sig"),
                      "solution": solution},
    })
    if status != 200:
        _code, said = _refusal(reply)
        raise EmailError(
            f"Business Admin refused the sign-in for {email} (HTTP {status}{': ' + said if said else ''}).",
            "Tell COA. Your Business Admin account or its password on this machine is not right.")
    signed_in = reply.get("data") if isinstance(reply.get("data"), dict) else {}

    status, reply = _call(opener, base, "GET", f"/api/credentials/{urllib.request.quote(str(record_id), safe='')}/secret")
    if status != 200:
        code, said = _refusal(reply)
        if code == "NOT_ON_USERS_LIST":
            raise EmailError(said or f"You are not on the Users list of {reference.described()}.",
                             "Ask the Primary User to add you to its Users list. Do not ask another "
                             "agent to fetch it for you.")
        if status == 404:
            raise EmailError(f"Business Admin has no Credential {record_id}.",
                             "Ask the Primary User for the Credential of this mailbox.")
        if signed_in.get("must_change_password"):
            raise EmailError(f"Business Admin wants a new password for {email} before it gives a Credential.",
                             "Tell COA: the account still has the password it was installed with.")
        raise EmailError(
            f"Business Admin did not give {reference.described()} (HTTP {status}{': ' + said if said else ''}).",
            "Tell COA, with this sentence.")
    data = reply.get("data") if isinstance(reply.get("data"), dict) else {}
    values = data.get("values")
    return _settings_of(values if isinstance(values, dict) else data.get("configuration") or "", reference.described())


def load_settings(reference, run=None, environ=None):
    """The settings the reference points at, from the store it names."""
    if reference.store == ORGANIZATION:
        return organization_settings(reference.record_id, run=run)
    return business_admin_settings(reference.record_id, environ=environ)
