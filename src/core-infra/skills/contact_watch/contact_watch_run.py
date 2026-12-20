"""One run of Contact Watch: read the watched mailboxes, compose what is to be told, deliver it.

No model is called. Mail is read through the email library (headers, and the
first lines of a flagged message); nothing in a mailbox is changed. Messages
and tasks go out through `agictl`.
"""
from __future__ import annotations

import datetime
import imaplib
import json
import shutil
import subprocess
import sys
import time

import contact_watch_rules as rules  # sets the search path for the email library
import contact_watch_store as store
import email_client
import email_sources as sources
from email_rules import EmailError

SENDING = "sending"
CONNECT_TRIES = 3
SENDS_PER_RUN = 6       # messages and tasks one run delivers; the rest wait for the next run
FETCH_GROUP = 200       # headers fetched per command
AGICTL_ELSEWHERE = "/usr/local/bin/agictl"     # where it is when the search path of a run lacks it


# ── Reading mail ─────────────────────────────────────────────────────────

class MailReader:
    """The headers of one mailbox, read through the email library. Leaves every mail unread."""

    def __init__(self, address, client=None):
        self.client = client or email_client.EmailClient(address)
        self._session = None
        self._box = None

    def __enter__(self):
        self._session = self.client.mailbox()
        self._box = self._session.__enter__()
        return self

    def __exit__(self, kind, value, trace):
        return self._session.__exit__(kind, value, trace)

    def folders(self):
        return {folder.name for folder in self._box.folder.list()}

    def headers(self, folder, since, before=None, sender=None):
        """The headers of the mail in a folder from `since` on (a date), oldest first."""
        wanted = {"date_gte": since}
        if before:
            wanted["date_lt"] = before
        if sender:
            wanted["from_"] = sender
        self._box.folder.set(folder)
        found = self._box.fetch(email_client._imap_tools().AND(**wanted), mark_seen=False,
                                headers_only=True, bulk=FETCH_GROUP)
        return [self._mail(message) for message in found]

    def text(self, folder, uid):
        """(text, html) of one message."""
        self._box.folder.set(folder)
        for message in self._box.fetch(email_client._imap_tools().AND(uid=str(uid)), mark_seen=False):
            return message.text or "", message.html or ""
        return "", ""

    @staticmethod
    def _mail(message):
        sender = getattr(message, "from_values", None)
        return {
            "uid": str(message.uid),
            "from": (message.from_ or "").lower(),
            "name": (getattr(sender, "name", "") or "").strip(),
            "to": [value.email.lower() for value in tuple(message.to_values) + tuple(message.cc_values)
                   if value.email],
            "subject": message.subject or "",
            "date": message.date,
            "headers": {name.lower(): (values[0] if values else "").strip()
                        for name, values in dict(message.headers).items()},
        }


def is_network_failure(failure):
    """True when a failure of the email library came from the connection, not from a refusal."""
    cause = failure.__context__ or failure.__cause__
    return isinstance(cause, (OSError, EOFError, imaplib.IMAP4.abort))


# ── Sending ──────────────────────────────────────────────────────────────

def run_agictl(arguments, timeout=120):
    """(exit code, reply, what was said) of one `agictl` command."""
    program = shutil.which("agictl") or AGICTL_ELSEWHERE
    try:
        done = subprocess.run([program, *arguments], capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return 127, {}, "the command agictl was not found"
    except subprocess.TimeoutExpired:
        return 124, {}, f"agictl did not answer in {timeout} seconds"
    reply = {}
    for candidate in [done.stdout.strip()] + list(reversed(done.stdout.strip().splitlines())):
        try:
            parsed = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            reply = parsed
            break
    said = " ".join(str(reply.get("error") or done.stderr or done.stdout).split())[:300]
    return done.returncode, reply, said


class Out:
    """Messages to people and tasks for agents, through `agictl`."""

    def __init__(self, run=None):
        self._run = run or run_agictl
        self._primary_user = None

    def recipient_id(self, recipient):
        """The VersaVoice id of a recipient. The Primary User's is asked for, never stored."""
        if recipient != rules.PRIMARY_USER:
            return recipient, ""
        if self._primary_user is None:
            code, reply, said = self._run(["system", "config", "get", "primary_user.uid"])
            value = str(reply.get("value") or "").strip()
            if code != 0 or not value:
                return "", said or "this machine has no Primary User set"
            self._primary_user = value
        return self._primary_user, ""

    def message(self, recipient, text):
        """Send one typed message. Returns what went wrong, or nothing."""
        uid, wrong = self.recipient_id(recipient)
        if not uid:
            return wrong
        code, reply, said = self._run(["message", "send", uid, text, "--mode", "typed"])
        return "" if code == 0 and reply.get("success") else (said or f"agictl ended with {code}")

    def task(self, entry):
        """Add one task for an agent, due now. Returns what went wrong, or nothing."""
        code, reply, said = self._run([
            "task", "add", entry["title"], "--desc", entry["text"], "--priority", "high",
            "--assignee", str(entry["assignee"]), "--project", str(entry["project"]), "--due-date", "now"])
        return "" if code == 0 and reply.get("success") else (said or f"agictl ended with {code}")


def deliver(state, out, dry_run, say):
    """Deliver the outbox in order. Returns what went wrong, or nothing.

    A message is kept until each of its recipients has it. Delivery stops at
    the first failure, so nothing overtakes what is still waiting.
    """
    sent = 0
    for entry in list(state["outbox"]):
        if dry_run:
            if entry["kind"] == "task":
                say(f"WOULD ADD a task for {entry['assignee']}: {entry['title']}\n{entry['text']}")
            else:
                say(f"WOULD SEND to {', '.join(entry['to'])}:\n{entry['text']}")
            continue
        if entry["kind"] == "task":
            if sent >= SENDS_PER_RUN:
                break
            wrong = out.task(entry)
            if wrong:
                return f"A task for {entry['assignee']} could not be added: {wrong}"
            sent += 1
            say(f"task added for {entry['assignee']}: {entry['title']}")
        else:
            for recipient in list(entry["to"]):
                if sent >= SENDS_PER_RUN:
                    break
                wrong = out.message(recipient, entry["text"])
                if wrong:
                    return f"A message to {recipient} could not be sent: {wrong}"
                sent += 1
                entry["to"].remove(recipient)
                say(f"message sent to {recipient}")
            if entry["to"]:
                break
        state["outbox"].remove(entry)
    return ""


# ── The passes over one mailbox ──────────────────────────────────────────

def _item(kind, box, folder, mail, when, reader, settings):
    snippet = ""
    if settings["snippet_chars"]:
        text, html = reader.text(folder, mail["uid"])
        snippet = rules.first_lines(text, html, settings["snippet_chars"])
    return {"kind": kind, "mb": box["label"], "address": box["address"], "folder": folder,
            "uid": mail["uid"], "from": mail["from"], "name": mail["name"], "subject": mail["subject"],
            "time": rules.utc_text(when), "snippet": snippet}


def _inbound_line(state, box, mail, key, when):
    rules.ledger_add(state, {"t": rules.utc_text(when), "mb": box["label"], "dir": "in", "addr": mail["from"],
                             "name": mail["name"] or mail["from"], "subject": mail["subject"], "key": key})


def watch_pass(settings, state, box, reader, have, now, quiet, say):
    """Mail from watched senders since this mailbox was last read."""
    since = rules.watch_since(state, box["address"], now)
    own = rules.own_addresses(settings)
    for folder in box["inbound_folders"]:
        if folder not in have:
            continue
        for entry in settings["watch"]:
            wanted = entry.get("address") or "@" + entry["domain"]
            for mail in reader.headers(folder, since, sender=wanted):
                if rules.watch_entry(settings, mail["from"]) is not entry:
                    continue
                if mail["from"] in own and not entry.get("address"):
                    continue        # the owner's own address in a watched domain
                when = rules.mail_time(mail["date"], now)
                key = rules.message_key(box["label"], mail, when)
                if key in state["alerted"]:
                    continue
                state["alerted"][key] = rules.utc_text(when)
                _inbound_line(state, box, mail, key, when)
                if not quiet:
                    state["pending"].append(_item(rules.WATCH, box, folder, mail, when, reader, settings))
                    say(f"watched sender {mail['from']} wrote to {box['label']} ({folder} {mail['uid']})")


def _learn(known, box, folder, mail, own):
    """Add to the known addresses what one header shows. True when it is mail this mailbox sent."""
    sent = folder in box["sent_folders"] and (mail["from"] == box["address"] or mail["from"] in own)
    if sent:
        known.update(address for address in mail["to"] if address not in own)
    elif mail["from"] and mail["from"] not in own:
        known.add(mail["from"])
    return sent


def baseline_steps(settings, state, box, reader, have, now, deadline, clock, say):
    """Read further months of the past into the known addresses, while the run's time lasts."""
    progress = state["baseline"].setdefault(box["address"], {})
    own, known = rules.own_addresses(settings), set(state["known"])
    while clock() < deadline:
        step = rules.baseline_window(progress, settings, now)
        if step is None:
            if not progress.get("done"):
                progress.clear()
                progress["done"] = True
                say(f"baseline of {box['label']} complete: {len(known)} known addresses")
            break
        start, end = step
        progress.setdefault("floor", (now.astimezone().date()
                                      - datetime.timedelta(days=settings["baseline_days"])).isoformat())
        for folder in dict.fromkeys(box["inbound_folders"] + box["sent_folders"]):
            if folder in have:
                for mail in reader.headers(folder, start, before=end):
                    _learn(known, box, folder, mail, own)
        progress["next_end"] = start.isoformat()
        state["known"] = sorted(known)
    state["known"] = sorted(known)


def scan_pass(settings, state, box, reader, have, now, quiet, blocked, say):
    """New mail in the inbound and sent folders: the ledger, new senders, every person."""
    own, known = rules.own_addresses(settings), set(state["known"])
    baseline_done = bool(state["baseline"].get(box["address"], {}).get("done"))
    since = rules.scan_since(state, now)
    flagged = []
    for folder in dict.fromkeys(box["inbound_folders"] + box["sent_folders"]):
        if folder not in have:
            continue
        mails = reader.headers(folder, since)
        for mail in sorted(mails, key=lambda one: rules.mail_time(one["date"], now)):
            when = rules.mail_time(mail["date"], now)
            key = rules.message_key(box["label"], mail, when)
            first_time = mail["from"] not in known
            if _learn(known, box, folder, mail, own):
                if key + "|out" not in state["seen"]:
                    state["seen"][key + "|out"] = rules.utc_text(when)
                    reply = bool(mail["headers"].get("in-reply-to")) or mail["subject"].lower().startswith("re:")
                    rules.ledger_add(state, {"t": rules.utc_text(when), "mb": box["label"], "dir": "out",
                                             "to": mail["to"], "reply": reply, "subject": mail["subject"],
                                             "key": key})
                continue
            if folder not in box["inbound_folders"] or mail["from"] in own or key in state["seen"]:
                continue
            state["seen"][key] = rules.utc_text(when)
            if not rules.is_person(mail["from"], mail["subject"], mail["headers"], settings, blocked):
                continue
            _inbound_line(state, box, mail, key, when)
            if rules.watch_entry(settings, mail["from"]) or key in state["alerted"]:
                continue        # the watch pass tells watched senders
            kind = None
            if box.get("every_person", rules.OFF) != rules.OFF:
                kind = rules.EVERY_PERSON
            elif first_time and baseline_done and settings["new_senders"] != rules.OFF:
                kind = rules.NEW_SENDER
            if kind:
                state["alerted"][key] = rules.utc_text(when)
                if not quiet:
                    flagged.append((kind, folder, mail, when))
    for kind, folder, mail, when in flagged:
        state["pending"].append(_item(kind, box, folder, mail, when, reader, settings))
        say(f"{kind.replace('_', ' ')}: {mail['from']} wrote to {box['label']} ({folder} {mail['uid']})")
    state["known"] = sorted(known)


def _open(reader_for, address, sleep, say):
    """A reader that is signed in. A network failure is tried again, twice."""
    for attempt in range(1, CONNECT_TRIES + 1):
        reader = reader_for(address)
        try:
            reader.__enter__()
            return reader
        except EmailError as failure:
            if attempt == CONNECT_TRIES or not is_network_failure(failure):
                raise
            say(f"{address}: sign-in try {attempt} failed ({failure.message}); trying again")
            sleep(10 * attempt)


# ── One run ──────────────────────────────────────────────────────────────

def run(folder, now=None, reader_for=None, out=None, dry_run=False, seconds=None,
        sleep=time.sleep, clock=time.monotonic, show=print):
    """One run. Returns the exit code: 0, or 1 when the run counts as failed."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    reader_for = reader_for or MailReader
    out = out or Out()
    lines = [f"{rules.utc_text(now)} run{' (dry)' if dry_run else ''}"]

    def say(text):
        lines.append(text)
        show(text)

    with store.lock(folder) as held:
        if not held:
            show("Another run of Contact Watch is going. Nothing was done.")
            return 0
        settings = store.read_settings(folder)
        if not settings["mailboxes"]:
            raise EmailError("Contact Watch has no mailbox to watch.",
                             "Set it up: skill contact_watch, section Set it up.")
        state = store.read_state(folder)
        deadline = clock() + (seconds or settings["run_seconds"])
        due = rules.what_is_due(settings, state, now)
        if dry_run:
            due = {"scan": rules.scan_needed(settings), "summary": bool(settings["daily_summary"]),
                   "weekly": False}
        blocked = set(sources.read_senders(sources.blocked_file(sources.data_folder())))

        problems, tried, every_mailbox_scanned = [], [], True
        for box in settings["mailboxes"]:
            if clock() >= deadline:
                say(f"the run's time is up: {box['label']} waits for the next run")
                every_mailbox_scanned = False
                continue
            address = box["address"]
            tried.append(address)
            quiet = address not in state["started"] and not dry_run
            failure = None
            try:
                reader = _open(reader_for, address, sleep, say)
            except EmailError as caught:
                failure = caught
            else:
                try:
                    try:
                        have = reader.folders()
                        watch_pass(settings, state, box, reader, have, now, quiet, say)
                        if rules.scan_needed(settings) and settings["new_senders"] != rules.OFF and not dry_run:
                            baseline_steps(settings, state, box, reader, have, now, deadline, clock, say)
                        if due["scan"]:
                            scan_pass(settings, state, box, reader, have, now, quiet, blocked, say)
                        state["started"].setdefault(address, rules.utc_text(now))
                        state["read"][address] = rules.utc_text(now)
                    except Exception as error:
                        # The email library turns a failure of the connection into one sentence.
                        if not reader.__exit__(type(error), error, error.__traceback__):
                            raise
                    else:
                        reader.__exit__(None, None, None)
                except EmailError as caught:
                    failure = caught
            if failure is not None:
                every_mailbox_scanned = False
                problems.append({"where": address, "transient": is_network_failure(failure),
                                 "message": f"{box['label']}: {failure.message}",
                                 "next_step": failure.next_step})
                say(f"{box['label']} failed: {failure.message}")
        if due["scan"] and every_mailbox_scanned:
            state["last_scan"] = rules.utc_text(now)

        released = rules.release(settings, state, now)
        if state["pending"]:
            say(f"{len(state['pending'])} alert(s) wait for the day window ({settings['day_window']})")
        today = now.astimezone().date().isoformat()
        made = rules.utc_text(now)
        if due["summary"]:
            text = rules.daily_text(settings, state, now)
            if text:
                state["outbox"].append({"kind": "message", "text": text, "to": list(settings["recipients"]),
                                        "made": made})
            else:
                say("daily summary: no mail from people and none sent today, nothing to send")
            state["last_daily"] = today
        if due["weekly"]:
            state["outbox"].append({"kind": "message", "text": rules.weekly_text(settings, state, now),
                                    "to": list(settings["recipients"]), "made": made})
            state["last_weekly"] = today

        for dropped in rules.prune(state, now):
            say(f"dropped after {rules.OUTBOX_DAYS} days undelivered: {dropped.get('title') or 'a message'}")
        if state["outbox"]:
            tried.append(SENDING)
            wrong = deliver(state, out, dry_run, say)
            if wrong:
                problems.append({"where": SENDING, "transient": True, "message": wrong,
                                 "next_step": "Check that agictl message send works from your own cycle. "
                                              "What could not be sent waits and goes with the next run."})
                say(wrong)

        watched = {box["address"] for box in settings["mailboxes"]} | {SENDING}
        state["streaks"] = {where: count for where, count in state["streaks"].items() if where in watched}
        failed = rules.settle(state["streaks"], tried, problems, settings["failure_runs"])
        state["last_run"] = {"at": rules.utc_text(now), "ok": not failed,
                             "problems": [problem["message"] for problem in problems]}
        say(f"done: {released} alert(s) released, {len(state['outbox'])} waiting to be sent, "
            f"{len(problems)} problem(s), {len(state['known'])} known addresses")
        if not dry_run:
            store.write_state(folder, state)
            store.add_to_log(folder, lines)
        else:
            show("Dry run: nothing was sent and nothing was saved.")
        if failed:
            # The error output is what a Script Task's progress note keeps.
            print(f"ERROR: {failed[0]['message']}", file=sys.stderr)
            print(f"NEXT: {failed[0]['next_step'] or 'Tell COA.'}", file=sys.stderr)
            return 1
        return 0
