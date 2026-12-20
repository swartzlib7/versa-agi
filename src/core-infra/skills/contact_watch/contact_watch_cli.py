#!/usr/bin/env python3
"""Commands of Contact Watch: set it up, look at it, and run it once.

    contact_watch.sh mailbox add jo@example.com --label work
    contact_watch.sh watch add ada@example.com --name "Ada"
    contact_watch.sh set summary_time 20:45
    contact_watch.sh install
    contact_watch.sh run --dry-run
    contact_watch.sh status

Exit code 0: done. 1: failed, with a line `ERROR:` (what) and a line `NEXT:`
(what to do) on the error output. 2: the arguments were not understood.
"""
from __future__ import annotations

import argparse
import datetime
import os
import sys
import traceback

# The skill's folder is replaced whole on every update: leave no cache files in it.
sys.dont_write_bytecode = True
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:
    import contact_watch_rules as rules
    import contact_watch_run as runs
    import contact_watch_store as store
    import email_sources as sources
    from email_rules import EmailError, require_address
except ImportError as missing:
    print(f"ERROR: Contact Watch could not load the email library ({missing}).", file=sys.stderr)
    print("NEXT: Tell COA: the skill folders contact_watch and email_access belong side by side.",
          file=sys.stderr)
    sys.exit(1)

ENTRY_SCRIPT = os.path.join(_HERE, "contact_watch.sh")
WAYS = (rules.OFF, rules.NOTIFY, rules.TASK)


def _today():
    return datetime.date.today().isoformat()


def _changed(folder, settings, said):
    rules.check(settings)
    store.write_settings(folder, settings)
    print(said)


# ── Mailboxes ────────────────────────────────────────────────────────────

def _folders_of(address):
    """The folder names of a mailbox, or None when its server cannot be reached now."""
    try:
        reader = runs.MailReader(address)
        reader.__enter__()
    except EmailError as failure:
        if runs.is_network_failure(failure):
            return None
        raise
    try:
        return reader.folders()
    finally:
        reader.__exit__(None, None, None)


def cmd_mailbox_add(args, folder, settings):
    address = require_address(args.address, "mailbox address")
    reference = sources.resolve(address, folder=sources.data_folder())
    if reference.store != sources.ORGANIZATION:
        raise EmailError(
            f"The record of {address} is kept in Versa - Business Admin. Contact Watch reads a mailbox's "
            "record from the Organization credentials only.",
            "Keep this mailbox's record in the Organization credentials and register it "
            "(skill email_access, section Set up a mailbox). Then add it here again.")
    box = rules.mailbox_of(settings, address)
    if box is None:
        box = {"address": address, "label": address, "inbound_folders": ["INBOX"], "sent_folders": ["Sent"],
               "every_person": rules.OFF}
        settings["mailboxes"].append(box)
    if args.label:
        box["label"] = rules.one_line(args.label, 40)
    if args.inbound:
        box["inbound_folders"] = list(dict.fromkeys(args.inbound))
    if args.sent:
        box["sent_folders"] = list(dict.fromkeys(args.sent))
    if args.every_person:
        box["every_person"] = args.every_person
    if sum(1 for other in settings["mailboxes"] if other["label"] == box["label"]) > 1:
        raise EmailError(f"Another watched mailbox already has the label '{box['label']}'.",
                         "Give this one its own: --label NAME")
    have = _folders_of(address)
    if have is None:
        note = " Its server was not reached now, so its folders were not checked."
    else:
        absent = [name for name in box["inbound_folders"] + box["sent_folders"] if name not in have]
        if absent:
            raise EmailError(
                f"The mailbox {address} has no folder {', '.join(absent)}.",
                "Its folders: " + ", ".join(sorted(have)) + ". Name the right ones with --inbound and --sent.")
        note = ""
    _changed(folder, settings,
             f"{address} is watched as '{box['label']}': inbound {', '.join(box['inbound_folders'])}; "
             f"sent {', '.join(box['sent_folders'])}; every person {box['every_person']}.{note}")


def cmd_mailbox_remove(args, folder, settings):
    address = require_address(args.address, "mailbox address")
    if rules.mailbox_of(settings, address) is None:
        raise EmailError(f"{address} is not a watched mailbox.", "List them: contact_watch.sh status")
    with store.lock(folder) as held:
        if not held:
            raise EmailError("A run of Contact Watch is going.", "Give the command again in a few minutes.")
        settings["mailboxes"] = [box for box in settings["mailboxes"] if box["address"] != address]
        state = store.read_state(folder)
        for name in ("started", "read", "baseline", "streaks"):
            state[name].pop(address, None)
        state["pending"] = [item for item in state["pending"] if item["address"] != address]
        store.write_state(folder, state)
        _changed(folder, settings, f"{address} is no longer watched.")


# ── Watched and ignored senders ──────────────────────────────────────────

def _without(entries, kind, value):
    return [entry for entry in entries if entry.get(kind) != value]


def cmd_watch_add(args, folder, settings):
    kind, value = rules.sender_pattern(args.sender)
    name = rules.one_line(args.name, 60)
    if not name:
        raise EmailError("A watched sender needs a name.", "Give the Primary User's name for it: --name NAME")
    entry = {kind: value, "name": name, "action": args.action or rules.NOTIFY,
             "instructions": rules.one_line(args.instructions, 600), "added": _today()}
    settings["watch"] = _without(settings["watch"], kind, value) + [entry]
    lifted = kind == "address" and any(one.get("address") == value for one in settings["ignore"])
    if lifted:
        settings["ignore"] = _without(settings["ignore"], "address", value)
    _changed(folder, settings, f"Mail from {args.sender.lower()} ({name}) is told as it comes: {entry['action']}."
             + (" It was on the ignore list and is taken off it." if lifted else ""))


def cmd_watch_remove(args, folder, settings):
    kind, value = rules.sender_pattern(args.sender)
    kept = _without(settings["watch"], kind, value)
    if len(kept) == len(settings["watch"]):
        raise EmailError(f"{args.sender} is not a watched sender.", "List them: contact_watch.sh status")
    settings["watch"] = kept
    _changed(folder, settings, f"{args.sender.lower()} is no longer watched.")


def cmd_ignore_add(args, folder, settings):
    address = require_address(args.address, "sender address")
    entry = {"address": address, "name": rules.one_line(args.name, 60), "added": _today()}
    settings["ignore"] = _without(settings["ignore"], "address", address) + [entry]
    lifted = any(one.get("address") == address for one in settings["watch"])
    if lifted:
        settings["watch"] = _without(settings["watch"], "address", address)
    _changed(folder, settings, f"Mail from {address} is ignored: not told and not counted."
             + (" It was a watched sender and is no longer one." if lifted else ""))


def cmd_ignore_remove(args, folder, settings):
    address = require_address(args.address, "sender address")
    kept = _without(settings["ignore"], "address", address)
    if len(kept) == len(settings["ignore"]):
        raise EmailError(f"{address} is not on the ignore list.", "List it: contact_watch.sh status")
    settings["ignore"] = kept
    _changed(folder, settings, f"{address} is no longer ignored.")


# ── Single settings, the start script, a run ─────────────────────────────

def cmd_set(args, folder, settings):
    stored = rules.set_value(settings, args.setting, args.value)
    shown = ", ".join(map(str, stored)) if isinstance(stored, list) else \
        {True: "on", False: "off"}.get(stored, stored)
    _changed(folder, settings, f"{args.setting} = {shown}")


def cmd_install(args, folder, settings):
    path = store.install_start_script(folder, ENTRY_SCRIPT)
    print(f"The start script is written: {path}")
    print(f"A Script Task runs it by its name: {store.START_SCRIPT}")


def cmd_run(args, folder, settings):
    return runs.run(folder, dry_run=args.dry_run, seconds=args.seconds)


def _baseline_words(state, address, settings):
    progress = state["baseline"].get(address) or {}
    if progress.get("done"):
        return "baseline complete"
    if settings["new_senders"] == rules.OFF:
        return "no baseline (new senders are off)"
    if progress.get("next_end"):
        return f"baseline has read back to {progress['next_end']}, goes to {progress.get('floor')}"
    return "baseline not started"


def cmd_status(args, folder, settings):
    state = store.read_state(folder)
    print(f"Contact Watch ({folder})")
    if not settings["mailboxes"]:
        print("No mailbox is watched. Set it up: skill contact_watch, section Set it up.")
    for box in settings["mailboxes"]:
        print(f"Mailbox {box['label']} ({box['address']}): inbound {', '.join(box['inbound_folders'])}; "
              f"sent {', '.join(box['sent_folders'])}; every person {box['every_person']}; "
              f"{_baseline_words(state, box['address'], settings)}")
    for entry in settings["watch"]:
        sender = entry.get("address") or "@" + entry["domain"]
        print(f"Watched: {sender} ({entry['name']}), {entry.get('action') or rules.NOTIFY}"
              + (f", do: {entry['instructions']}" if entry.get("instructions") else ""))
    for entry in settings["ignore"]:
        print(f"Ignored: {entry['address']}" + (f" ({entry['name']})" if entry.get("name") else ""))
    print("Settings:")
    for name in rules.SETTABLE:
        value = settings[name]
        if isinstance(value, list):
            value = ", ".join(map(str, value)) or "(none)"
        elif isinstance(value, bool):
            value = "on" if value else "off"
        print(f"  {name} = {'(not set)' if value is None else value}")
    print(f"Known addresses: {len(state['known'])}")
    print(f"Waiting: {len(state['pending'])} alert(s) for the day window, {len(state['outbox'])} to be sent")
    last = state["last_run"]
    if not last:
        print("Last run: none yet")
    else:
        print(f"Last run: {rules.shown(last.get('at'))}, {'ok' if last.get('ok') else 'FAILED'}")
        for problem in last.get("problems") or []:
            print(f"  problem: {problem}")
        at = rules.moment_of(last.get("at"))
        if at and datetime.datetime.now(datetime.timezone.utc) - at > datetime.timedelta(hours=6):
            print("  No run for more than 6 hours: check the Script Task (skill contact_watch).")
    for where, count in sorted(state["streaks"].items()):
        print(f"Failures in a row, {where}: {count}")
    print(f"Last scan: {rules.shown(state['last_scan']) or 'none yet'}; last daily summary: "
          f"{state['last_daily'] or 'none yet'}; last weekly summary: {state['last_weekly'] or 'none yet'}")
    target = store.start_script_target(folder)
    if target is None:
        print("Start script: missing. Write it: contact_watch.sh install")
    elif target != ENTRY_SCRIPT:
        print(f"Start script: runs another copy ({target or 'not readable'}). Write it again: "
              "contact_watch.sh install")
    elif store.start_script_open_to_others(folder):
        print("Start script: other accounts can write it, so a Script Task does not start it. "
              "Write it again: contact_watch.sh install")
    else:
        print(f"Start script: in place ({store.start_script_path(folder)})")


# ── The command line ─────────────────────────────────────────────────────

def build_parser():
    parser = argparse.ArgumentParser(prog="contact_watch.sh", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    def add(into, name, run, text):
        sub = into.add_parser(name, help=text, description=text)
        sub.set_defaults(run=run)
        return sub

    add(commands, "status", cmd_status, "Show the settings, the last run and what is waiting.")

    mailbox = commands.add_parser("mailbox", help="The watched mailboxes.").add_subparsers(
        dest="mailbox_command", required=True)
    sub = add(mailbox, "add", cmd_mailbox_add, "Watch a mailbox, or change how it is watched.")
    sub.add_argument("address")
    sub.add_argument("--label", help="A short name for the mailbox in messages.")
    sub.add_argument("--inbound", action="append", metavar="FOLDER", help="A folder mail arrives in. May repeat.")
    sub.add_argument("--sent", action="append", metavar="FOLDER", help="A folder of sent mail. May repeat.")
    sub.add_argument("--every-person", choices=WAYS, help="Tell every mail from a person in this mailbox.")
    add(mailbox, "remove", cmd_mailbox_remove, "Stop watching a mailbox.").add_argument("address")

    watch = commands.add_parser("watch", help="The watched senders.").add_subparsers(
        dest="watch_command", required=True)
    sub = add(watch, "add", cmd_watch_add, "Watch a sender: an address, or @domain for a whole domain.")
    sub.add_argument("sender")
    sub.add_argument("--name", required=True, help="The Primary User's name for this sender.")
    sub.add_argument("--action", choices=(rules.NOTIFY, rules.TASK))
    sub.add_argument("--instructions", default="", help="What the agent does with such a mail (task way).")
    add(watch, "remove", cmd_watch_remove, "Stop watching a sender.").add_argument("sender")

    ignore = commands.add_parser("ignore", help="Senders that are never told and never counted.").add_subparsers(
        dest="ignore_command", required=True)
    sub = add(ignore, "add", cmd_ignore_add, "Ignore a sender.")
    sub.add_argument("address")
    sub.add_argument("--name", default="")
    add(ignore, "remove", cmd_ignore_remove, "Stop ignoring a sender.").add_argument("address")

    sub = add(commands, "set", cmd_set, "Set one setting: " + ", ".join(rules.SETTABLE) + ".")
    sub.add_argument("setting")
    sub.add_argument("value")

    add(commands, "install", cmd_install, "Write the start script a Script Task runs.")

    sub = add(commands, "run", cmd_run, "One run: read the mailboxes, send what is due.")
    sub.add_argument("--dry-run", action="store_true",
                     help="Read mail and print what would be sent. Sends nothing, saves nothing.")
    sub.add_argument("--seconds", type=int, help="The time this run may take.")
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        # Mail holds any character; a terminal that cannot show one must not stop the command.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = build_parser().parse_args(argv)
    try:
        folder = store.data_folder()
        return args.run(args, folder, store.read_settings(folder)) or 0
    except EmailError as failure:
        print(f"ERROR: {failure.message}", file=sys.stderr)
        if failure.next_step:
            print(f"NEXT: {failure.next_step}", file=sys.stderr)
        return 1
    except Exception as fault:
        # The last lines of the error output are what a Script Task's progress note keeps.
        traceback.print_exc()
        print(f"ERROR: Contact Watch stopped on a fault of its own ({type(fault).__name__}).", file=sys.stderr)
        print("NEXT: Tell COA, with the lines above. Nothing was sent twice: a run saves its state at its end.",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
