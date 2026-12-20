#!/usr/bin/env python3
"""Print a text or a PDF on a printer of this machine's owner.

    print_file.py add office --raw printer.example.com
    print_file.py preview workspace/General/letter.txt
    print_file.py print workspace/General/letter.txt

A printer is stored once, under a name, in the shared project
(`workspace/AGi-Tools/printing/printers.json`). Two ways reach a printer:

    raw    the printer's own network port for plain print data. Text is laid
           out with margins; a PDF is printed as its text only.
    queue  a print queue of CUPS on this machine, through the command `lp`.
           CUPS prints a PDF as it looks.

Exit code 0: done. 1: failed, with a line `ERROR:` (what) and a line `NEXT:`
(what to do). 2: the arguments were not understood.

Needs only the Python standard library.
"""
from __future__ import annotations

import argparse
import codecs
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import textwrap

# The skill's folder is replaced whole on every update: leave no cache files in it.
sys.dont_write_bytecode = True

SETTINGS_FILE = "printers.json"
# The settings are shared by every agent through the group of the shared
# project. The modes are set here, never left to an account's umask.
FOLDER_MODE = 0o2770
FILE_MODE = 0o660

RAW = "raw"
QUEUE = "queue"
DEFAULT_PORT = 9100
DEFAULT_MAX_PAGES = 20
RAW_DEFAULTS = {
    "port": DEFAULT_PORT,
    "columns": 80,
    "left_margin": 8,
    "top_margin": 4,
    "page_lines": 0,
    "line_end": "crlf",
    "form_feed": True,
    "encoding": "utf-8",
}
# Lines on a page, used only to say how many pages a text will take on a
# printer that breaks the pages itself (page_lines 0).
ESTIMATE_LINES = 60
CONNECT_SECONDS = 10
SEND_SECONDS = 60

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,39}$")
_HOST = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
_QUEUE = re.compile(r"^[^\s/#-][^\s/#]{0,126}$")


class PrintError(Exception):
    """A failure the caller can act on: what happened, and what to do next."""

    def __init__(self, message, next_step=""):
        super().__init__(message)
        self.message = message
        self.next_step = next_step


# ── The instance's printers ──────────────────────────────────────────────

def data_folder(environ=None, tool_file=None):
    """The folder of the instance's printers: `workspace/AGi-Tools/printing`.

    Found from where this tool is installed (`<environment root>/.agent/skills/
    printing/`), so it needs no variable and no working folder. The variable
    PRINTING_DATA names another folder.
    """
    environ = os.environ if environ is None else environ
    named = (environ.get("PRINTING_DATA") or "").strip()
    if named:
        return named
    here = os.path.dirname(os.path.abspath(tool_file or __file__))
    root = os.path.dirname(os.path.dirname(os.path.dirname(here)))
    return os.path.join(root, "workspace", "AGi-Tools", "printing")


def read_settings(folder):
    """The stored printers. A file that is not there gives none."""
    path = os.path.join(folder, SETTINGS_FILE)
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except FileNotFoundError:
        text = ""
    except OSError as exc:
        raise PrintError(f"{path} could not be read ({exc.strerror}).",
                         f"Tell COA. Its owner runs: chmod {FILE_MODE:o} {path}")
    if not text.strip():
        return {"default": "", "max_pages": DEFAULT_MAX_PAGES, "printers": {}}
    try:
        stored = json.loads(text)
        printers = stored["printers"]
        if not isinstance(printers, dict) or not all(isinstance(p, dict) for p in printers.values()):
            raise ValueError
        return {"default": str(stored.get("default") or ""),
                "max_pages": int(stored.get("max_pages", DEFAULT_MAX_PAGES)),
                "printers": printers}
    except (ValueError, KeyError, TypeError):
        raise PrintError(f"The printer settings {path} are not readable as written.",
                         "Nothing was changed. Move the file aside and store each printer again "
                         "with: print_file.py add <name> --raw <host>")


def write_settings(folder, settings):
    """Write the settings whole: a new file beside the old one, which then takes its place."""
    parent = os.path.dirname(folder.rstrip(os.sep))
    try:
        if not os.path.isdir(folder):
            if not os.path.isdir(parent):
                raise PrintError(f"The shared project folder {parent} is not there.",
                                 "Tell COA: every agent's workspace should hold the shared project AGi-Tools.")
            os.mkdir(folder)
            os.chmod(folder, FOLDER_MODE)
        handle, temporary = tempfile.mkstemp(dir=folder, prefix=".writing-")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                json.dump(settings, out, indent=2, sort_keys=True)
                out.write("\n")
            os.chmod(temporary, FILE_MODE)
            os.replace(temporary, os.path.join(folder, SETTINGS_FILE))
        except OSError:
            if os.path.exists(temporary):
                os.remove(temporary)
            raise
    except OSError as exc:
        raise PrintError(f"The printer settings could not be written in {folder} ({exc.strerror}).",
                         "Tell COA. The shared project folder must be writable by the group of all agents.")


def require_name(name):
    if not _NAME.match(str(name or "")):
        raise PrintError(f"'{name}' cannot be a printer's name.",
                         "Use letters, digits, '-', '_' and '.', at most 40, starting with a letter or a digit.")
    return str(name)


def parse_host(text):
    """(host, port) from `printer.example.com` or `printer.example.com:9100`."""
    value = str(text or "").strip()
    host, port = value, DEFAULT_PORT
    if ":" in value:
        host, _, given = value.rpartition(":")
        if not given.isdigit() or not 0 < int(given) < 65536:
            raise PrintError(f"'{given}' is not a port.", "Give the printer as HOST or HOST:PORT, for example "
                             "printer.example.com:9100.")
        port = int(given)
    if not _HOST.match(host):
        raise PrintError(f"'{host}' is not a network name or address.",
                         "Give the printer's network name or its address, as the Primary User names it.")
    return host, port


def raw_printer(host, port, options=None):
    """A raw printer's settings, with every value checked."""
    made = {"way": RAW, "host": host, **RAW_DEFAULTS, "port": port}
    for key, value in (options or {}).items():
        if value is not None:
            made[key] = value
    for key, low, high in (("columns", 20, 400), ("left_margin", 0, 100), ("top_margin", 0, 50),
                           ("page_lines", 0, 400)):
        if not isinstance(made[key], int) or not low <= made[key] <= high:
            raise PrintError(f"{key} must be a whole number from {low} to {high}.", "Give it again.")
    if made["columns"] - made["left_margin"] < 20:
        raise PrintError("The left margin leaves fewer than 20 characters for a line.",
                         "Make left_margin smaller or columns larger.")
    if made["page_lines"] and made["page_lines"] - made["top_margin"] < 5:
        raise PrintError("The top margin leaves fewer than 5 lines on a page.",
                         "Make top_margin smaller or page_lines larger.")
    if made["line_end"] not in ("crlf", "lf"):
        raise PrintError(f"line_end is '{made['line_end']}'.", "Set it to crlf or lf.")
    try:
        made["encoding"] = codecs.lookup(str(made["encoding"])).name
    except LookupError:
        raise PrintError(f"'{made['encoding']}' is not an encoding Python knows.",
                         "Use utf-8, latin-1 or cp437, as the printer's manual says.")
    made["form_feed"] = bool(made["form_feed"])
    return made


def queue_printer(queue):
    if not _QUEUE.match(str(queue or "")):
        raise PrintError(f"'{queue}' is not the name of a CUPS queue.",
                         "List the queues CUPS knows: print_file.py printers")
    return {"way": QUEUE, "queue": str(queue)}


def pick(settings, name=None):
    """(name, printer) of the printer named, or of the default."""
    printers = settings["printers"]
    if not printers:
        raise PrintError("No printer is stored on this machine.",
                         "Ask the Primary User which printer to use, then store it: skill printing, "
                         "section Store a printer.")
    wanted = name or settings.get("default") or ""
    if not wanted:
        raise PrintError("No printer is the default.",
                         f"Name one with --printer, or set one: print_file.py default <name>. "
                         f"Stored: {', '.join(sorted(printers))}.")
    if wanted not in printers:
        raise PrintError(f"No printer named '{wanted}' is stored.",
                         f"Stored: {', '.join(sorted(printers))}.")
    return wanted, printers[wanted]


# ── Layout for a raw printer ─────────────────────────────────────────────

def lay_out(text, printer):
    """(bytes to send, pages) for a text on a raw printer.

    A form feed in the text starts a new page (a PDF's text has one between
    pages). A line longer than the printer's width is wrapped. With page_lines
    set, pages are also broken here and each gets the top margin.
    """
    left, top = printer["left_margin"], printer["top_margin"]
    width = printer["columns"] - left
    end = "\r\n" if printer["line_end"] == "crlf" else "\n"
    given = str(text).replace("\r\n", "\n").replace("\r", "\n").split("\f")
    while len(given) > 1 and not given[-1].strip():
        given.pop()

    pages = []
    for page in given:
        lines = []
        for line in page.split("\n"):
            line = line.expandtabs(8).rstrip()
            lines.extend(textwrap.wrap(line, width, replace_whitespace=False) if len(line) > width else [line])
        while lines and not lines[-1]:
            lines.pop()
        if printer["page_lines"]:
            room = printer["page_lines"] - top
            pages.extend(lines[start:start + room] for start in range(0, max(len(lines), 1), room))
        else:
            pages.append(lines)

    margin = " " * left
    sent = "\f".join(end * top + "".join((margin + line if line else "") + end for line in lines)
                     for lines in pages)
    sent += "\f" if printer["form_feed"] else end * 2
    if printer["page_lines"]:
        count = len(pages)
    else:
        count = sum(max(1, math.ceil((top + len(lines)) / ESTIMATE_LINES)) for lines in pages)
    return sent.encode(printer["encoding"], errors="replace"), count


# ── What is to be printed ────────────────────────────────────────────────

def _program(name):
    return shutil.which(name)


def _run(command, seconds=60):
    try:
        return subprocess.run(command, capture_output=True, timeout=seconds)
    except subprocess.TimeoutExpired:
        raise PrintError(f"{os.path.basename(command[0])} did not finish in {seconds} seconds.",
                         "Try again; if it repeats, tell COA.")
    except OSError as exc:
        raise PrintError(f"{os.path.basename(command[0])} could not be started ({exc.strerror}).", "Tell COA.")


def is_pdf(path):
    return path.lower().endswith(".pdf")


def read_text(path):
    """The text of a file that is text. Refuses anything else."""
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        raise PrintError(f"{path} could not be read ({exc.strerror}).", "Check the path.")
    try:
        if b"\x00" in data:
            raise ValueError
        return data.decode("utf-8")
    except ValueError:
        raise PrintError(f"{os.path.basename(path)} is not a text file and not a PDF.",
                         "A raw printer prints text and the text of a PDF. Make a PDF of it, or print "
                         "it through a CUPS queue: skill printing, section Store a printer.")


def pdf_text(path):
    """The text of a PDF, page by page, as `pdftotext -layout` gives it."""
    tool = _program("pdftotext")
    if not tool:
        raise PrintError("The program pdftotext is not on this machine.",
                         "Ask for the package poppler-utils with a package request: skill system_packages.")
    done = _run([tool, "-layout", path, "-"])
    if done.returncode != 0:
        said = " ".join(done.stderr.decode("utf-8", "replace").split())[:200]
        raise PrintError(f"pdftotext could not read {os.path.basename(path)}: {said or 'no reason given'}",
                         "Check that the file is a PDF and is not protected with a password.")
    text = done.stdout.decode("utf-8", "replace")
    if not text.strip():
        raise PrintError(f"{os.path.basename(path)} holds no text: its pages are pictures.",
                         "A raw printer cannot print it. Print it through a CUPS queue: skill printing, "
                         "section Store a printer.")
    return text


def pdf_pages(path):
    """The number of pages of a PDF, or None when it cannot be read."""
    tool = _program("pdfinfo")
    if not tool:
        return None
    done = _run([tool, path])
    found = re.search(r"^Pages:\s+(\d+)", done.stdout.decode("utf-8", "replace"), re.MULTILINE)
    return int(found.group(1)) if done.returncode == 0 and found else None


def prepare(path, printer):
    """What a print of this file on this printer sends: kind, pages, and for a raw printer the bytes."""
    if not os.path.isfile(path):
        raise PrintError(f"{path} is not a file.", "Check the path.")
    if printer["way"] == RAW:
        if is_pdf(path):
            data, pages = lay_out(pdf_text(path), printer)
            return {"kind": "the text of a PDF (no pictures, no fonts, no drawn layout)", "pages": pages,
                    "data": data}
        data, pages = lay_out(read_text(path), printer)
        return {"kind": "text", "pages": pages, "data": data}
    if is_pdf(path):
        return {"kind": "a PDF, as it looks", "pages": pdf_pages(path), "data": None}
    try:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8")
        return {"kind": "text", "pages": max(1, math.ceil(len(text.splitlines()) / ESTIMATE_LINES)),
                "data": None}
    except (OSError, ValueError):
        return {"kind": "a file CUPS will convert", "pages": None, "data": None}


def within_limit(pages, copies, max_pages, over_limit):
    """Refuse a job over the page limit unless the caller says the owner allowed it."""
    if over_limit:
        return
    if pages is None:
        raise PrintError("The number of pages could not be read, so the page limit cannot be checked.",
                         "Ask the Primary User before you print this. On their word for this document, "
                         "add --over-limit.")
    if pages * copies > max_pages:
        raise PrintError(
            f"This is {pages * copies} pages ({pages} x {copies}). The limit on this machine is {max_pages}.",
            "Tell the Primary User the count and ask. On their word for this document, add --over-limit.")


# ── Sending ──────────────────────────────────────────────────────────────

def _reach(host, port):
    try:
        return socket.create_connection((host, port), timeout=CONNECT_SECONDS)
    except OSError as exc:
        raise PrintError(f"The printer at {host}, port {port}, was not reached ({exc.strerror or exc}).",
                         "Ask the Primary User whether the printer is on and on the network, and whether "
                         "this is still its name or address.")


def check_raw(host, port):
    """Open the printer's port and close it. Nothing is sent, so nothing prints."""
    _reach(host, port).close()


def send_raw(host, port, data):
    """Send one job to a raw printer."""
    connection = _reach(host, port)
    sent = 0
    try:
        connection.settimeout(SEND_SECONDS)
        while sent < len(data):
            sent += connection.send(data[sent:sent + 65536])
        try:
            connection.shutdown(socket.SHUT_WR)
        except OSError:
            pass
    except OSError as exc:
        raise PrintError(
            f"The job was cut off after {sent} of {len(data)} bytes ({exc.strerror or exc}).",
            "Part of a page may have come out. Ask the Primary User what the printer shows before "
            "you send it again.")
    finally:
        connection.close()


def _lp(name="lp"):
    tool = _program(name)
    if not tool:
        raise PrintError(f"The command {name} is not on this machine: it has no CUPS.",
                         "Ask for the package cups with a package request (skill system_packages), "
                         "or store the printer the raw way.")
    return tool


def known_queues():
    """The queues CUPS knows, or None when this machine has no CUPS."""
    tool = _program("lpstat")
    if not tool:
        return None
    done = _run([tool, "-e"], seconds=20)
    return [line.strip() for line in done.stdout.decode("utf-8", "replace").splitlines() if line.strip()]


def check_queue(queue):
    done = _run([_lp("lpstat"), "-p", queue], seconds=20)
    said = " ".join((done.stdout or done.stderr).decode("utf-8", "replace").split())[:300]
    if done.returncode != 0:
        raise PrintError(f"CUPS has no usable queue '{queue}': {said or 'no reason given'}",
                         "List the queues CUPS knows: print_file.py printers")
    return said


def send_queue(queue, path, copies):
    """Hand a file to CUPS. Returns the job's id as `lp` reports it."""
    done = _run([_lp(), "-d", queue, "-n", str(copies), "--", path])
    said = " ".join((done.stdout + b" " + done.stderr).decode("utf-8", "replace").split())[:300]
    if done.returncode != 0:
        raise PrintError(f"CUPS did not take the job for '{queue}': {said or 'no reason given'}",
                         "Check the queue: print_file.py check")
    found = re.search(r"request id is (\S+)", said)
    return found.group(1) if found else said


# ── Commands ─────────────────────────────────────────────────────────────

def _describe(name, printer, default):
    mark = " (default)" if name == default else ""
    if printer.get("way") == RAW:
        return (f"{name}{mark}: raw, {printer['host']} port {printer['port']}, {printer['columns']} columns, "
                f"left margin {printer['left_margin']}, top margin {printer['top_margin']}, "
                f"page lines {printer['page_lines']}, line end {printer['line_end']}, "
                f"form feed {'on' if printer['form_feed'] else 'off'}, encoding {printer['encoding']}")
    return f"{name}{mark}: queue {printer.get('queue')}"


def cmd_printers(args):
    settings = read_settings(data_folder())
    if not settings["printers"]:
        print("No printer is stored on this machine.")
    for name in sorted(settings["printers"]):
        print(_describe(name, settings["printers"][name], settings["default"]))
    print(f"Page limit: {settings['max_pages']}")
    queues = known_queues()
    if queues is None:
        print("This machine has no CUPS (no lpstat): only the raw way works here.")
    else:
        print("Queues CUPS knows: " + (", ".join(queues) if queues else "none"))


def cmd_add(args):
    name = require_name(args.name)
    if bool(args.raw) == bool(args.queue):
        raise PrintError("Give one of --raw HOST[:PORT] and --queue QUEUE.", "skill printing, section Store a printer.")
    if args.raw:
        host, port = parse_host(args.raw)
        printer = raw_printer(host, port, {
            "columns": args.columns, "left_margin": args.left_margin, "top_margin": args.top_margin,
            "page_lines": args.page_lines, "line_end": args.line_end, "encoding": args.encoding,
            "form_feed": None if args.form_feed is None else args.form_feed == "on"})
    else:
        printer = queue_printer(args.queue)
    folder = data_folder()
    settings = read_settings(folder)
    replaced = name in settings["printers"]
    settings["printers"][name] = printer
    if args.default or not settings["default"]:
        settings["default"] = name
    write_settings(folder, settings)
    print(("Replaced. " if replaced else "Stored. ") + _describe(name, printer, settings["default"]))
    print(f"Nothing was sent to it. Check that it answers: print_file.py check {name}")


def cmd_default(args):
    folder = data_folder()
    settings = read_settings(folder)
    name, _printer = pick(settings, args.name)
    settings["default"] = name
    write_settings(folder, settings)
    print(f"{name} is the default printer.")


def cmd_remove(args):
    folder = data_folder()
    settings = read_settings(folder)
    if args.name not in settings["printers"]:
        print(f"No printer named '{args.name}' was stored.")
        return
    del settings["printers"][args.name]
    if settings["default"] == args.name:
        settings["default"] = sorted(settings["printers"])[0] if settings["printers"] else ""
    write_settings(folder, settings)
    print(f"{args.name} is removed." + (f" The default is now {settings['default']}." if settings["default"] else ""))


def cmd_limit(args):
    if args.pages < 1:
        raise PrintError("The page limit must be 1 or more.", "Give it again.")
    folder = data_folder()
    settings = read_settings(folder)
    settings["max_pages"] = args.pages
    write_settings(folder, settings)
    print(f"Page limit: {args.pages}")


def cmd_check(args):
    name, printer = pick(read_settings(data_folder()), args.name)
    if printer["way"] == RAW:
        check_raw(printer["host"], printer["port"])
        print(f"{name}: the port {printer['port']} of {printer['host']} answers. Nothing was sent.")
    else:
        print(f"{name}: {check_queue(printer['queue'])}")


def _copies(args):
    if args.copies < 1:
        raise PrintError("Copies must be 1 or more.", "Give it again.")
    return args.copies


def _job_line(path, name, job, copies):
    pages = "pages not known" if job["pages"] is None else f"{job['pages'] * copies} page(s)"
    return f"{os.path.basename(path)} as {job['kind']}, {pages}, on {name}"


def cmd_preview(args):
    settings = read_settings(data_folder())
    name, printer = pick(settings, args.printer)
    copies = _copies(args)
    job = prepare(args.file, printer)
    print(f"A print would send {_job_line(args.file, name, job, copies)}. Nothing was sent.")
    if job["pages"] is None or job["pages"] * copies > settings["max_pages"]:
        print(f"That is over the page limit of {settings['max_pages']}, or cannot be counted: "
              "ask the Primary User first.")


def cmd_print(args):
    settings = read_settings(data_folder())
    name, printer = pick(settings, args.printer)
    copies = _copies(args)
    job = prepare(args.file, printer)
    within_limit(job["pages"], copies, settings["max_pages"], args.over_limit)
    if printer["way"] == RAW:
        for _copy in range(copies):
            send_raw(printer["host"], printer["port"], job["data"])
        print(f"Sent {_job_line(args.file, name, job, copies)}.")
        print("This kind of printer gives no answer: that the paper came out is not confirmed.")
    else:
        job_id = send_queue(printer["queue"], os.path.abspath(args.file), copies)
        print(f"Handed {_job_line(args.file, name, job, copies)} to CUPS. Job: {job_id}")


# ── Arguments ────────────────────────────────────────────────────────────

def build_parser():
    parser = argparse.ArgumentParser(prog="print_file.py",
                                     description="Print a text or a PDF on a stored printer.")
    commands = parser.add_subparsers(dest="command", metavar="<command>")
    commands.required = True

    def add(name, function, text):
        sub = commands.add_parser(name, help=text, description=text)
        sub.set_defaults(run=function)
        return sub

    add("printers", cmd_printers, "List the stored printers, and the queues CUPS knows.")

    sub = add("add", cmd_add, "Store a printer under a name. An existing name is replaced.")
    sub.add_argument("name")
    sub.add_argument("--raw", metavar="HOST[:PORT]", help="the printer's network name or address; port 9100 when left out")
    sub.add_argument("--queue", metavar="QUEUE", help="the name of a CUPS queue on this machine")
    sub.add_argument("--default", action="store_true", help="make it the default printer")
    sub.add_argument("--columns", type=int, help="raw: characters per line of the printer (80)")
    sub.add_argument("--left-margin", type=int, help="raw: empty columns on the left (8)")
    sub.add_argument("--top-margin", type=int, help="raw: empty lines at the top of a page (4)")
    sub.add_argument("--page-lines", type=int, help="raw: lines per page; 0 lets the printer break pages (0)")
    sub.add_argument("--line-end", choices=("crlf", "lf"), help="raw: what ends a line (crlf)")
    sub.add_argument("--form-feed", choices=("on", "off"), help="raw: eject the last page (on)")
    sub.add_argument("--encoding", help="raw: how letters are sent (utf-8)")

    sub = add("default", cmd_default, "Make a stored printer the default.")
    sub.add_argument("name")
    sub = add("remove", cmd_remove, "Take a printer out of the settings.")
    sub.add_argument("name")
    sub = add("limit", cmd_limit, "Set the most pages one print may send without --over-limit.")
    sub.add_argument("pages", type=int)
    sub = add("check", cmd_check, "See that a printer answers. Nothing is printed.")
    sub.add_argument("name", nargs="?")

    for name, function, text in (
            ("preview", cmd_preview, "Say what a print would send. Nothing is printed."),
            ("print", cmd_print, "Print a file.")):
        sub = add(name, function, text)
        sub.add_argument("file")
        sub.add_argument("--printer", metavar="NAME", help="a stored printer; the default when left out")
        sub.add_argument("--copies", type=int, default=1)
        if name == "print":
            sub.add_argument("--over-limit", action="store_true",
                             help="print past the page limit: only on the Primary User's word for this document")
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = build_parser().parse_args(argv)
    try:
        args.run(args)
    except PrintError as failure:
        print(f"ERROR: {failure.message}", file=sys.stderr)
        if failure.next_step:
            print(f"NEXT: {failure.next_step}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
