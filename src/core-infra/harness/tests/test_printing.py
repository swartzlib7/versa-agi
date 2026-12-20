"""The printing tool that ships in skills/printing/, and its skill.

No test reaches a network or a device. The raw printer is a stand-in on
127.0.0.1 that keeps the bytes it is sent. `lp`, `lpstat`, `pdftotext` and
`pdfinfo` are stand-in programs in a folder that is the whole search path of
the test, so no queue of this machine is ever read or printed on.

Run:  python3 -m unittest harness.tests.test_printing   (from core-infra)
"""

import contextlib
import io
import json
import os
import re
import shutil
import socket
import socketserver
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SKILL_DIR = os.path.join(CORE_INFRA, "skills", "printing")
SKILL_FILE = os.path.join(CORE_INFRA, "skills", "printing.md")
TOOL = os.path.join(SKILL_DIR, "print_file.py")
sys.path.insert(0, SKILL_DIR)

_wrote = sys.dont_write_bytecode
sys.dont_write_bytecode = True      # the shipped folder gets no cache files from a test run
import print_file  # noqa: E402
sys.dont_write_bytecode = _wrote

PrintError = print_file.PrintError
REAL_PDFTOTEXT = shutil.which("pdftotext")


class _Job(socketserver.BaseRequestHandler):
    def handle(self):
        received = b""
        while True:
            part = self.request.recv(65536)
            if not part:
                break
            received += part
        self.server.jobs.append(received)


class StandInPrinter(socketserver.ThreadingTCPServer):
    """A network printer's raw port: it keeps every job and answers nothing."""
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Job)
        self.jobs = []
        threading.Thread(target=self.serve_forever, args=(0.02,), daemon=True).start()

    @property
    def port(self):
        return self.server_address[1]

    def stop(self):
        self.shutdown()
        self.server_close()

    def job(self, index=-1, wait=2.0):
        import time
        until = time.monotonic() + wait
        while time.monotonic() < until and len(self.jobs) < (index + 1 if index >= 0 else 1):
            time.sleep(0.01)
        return self.jobs[index]


def closed_port():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


def small_pdf(path, pages=("First page.", "Second page.")):
    """A PDF with one line of text on each page, written by hand."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None,
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {len(objects)} 0 R "
                       "/Resources << /Font << /F1 3 0 R >> >> >>")
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    with open(path, "wb") as handle:
        handle.write(out)


class Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name
        os.mkdir(os.path.join(self.tmp, "AGi-Tools"))
        self.data = os.path.join(self.tmp, "AGi-Tools", "printing")
        self.bin = os.path.join(self.tmp, "bin")
        os.mkdir(self.bin)
        self.calls = os.path.join(self.tmp, "calls.txt")
        # The stand-in folder is the whole search path: nothing of this machine is found.
        patched = mock.patch.dict(os.environ, {"PRINTING_DATA": self.data, "PATH": self.bin,
                                               "CALLS": self.calls})
        patched.start()
        self.addCleanup(patched.stop)

    def program(self, name, body):
        path = os.path.join(self.bin, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\n" + body + "\n")
        os.chmod(path, 0o755)

    def called(self):
        if not os.path.exists(self.calls):
            return []
        with open(self.calls, encoding="utf-8") as handle:
            return handle.read().splitlines()

    def printer(self):
        made = StandInPrinter()
        self.addCleanup(made.stop)
        return made

    def file(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def run_tool(self, *arguments):
        """(exit code, output, error output) of one command, in this process."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = print_file.main(list(arguments))
            except SystemExit as stopped:
                code = stopped.code
        return code, out.getvalue(), err.getvalue()

    def ok(self, *arguments):
        code, out, err = self.run_tool(*arguments)
        self.assertEqual((code, err), (0, ""), out)
        return out

    def refused(self, *arguments):
        code, _out, err = self.run_tool(*arguments)
        self.assertEqual(code, 1, err)
        self.assertRegex(err, r"(?s)^ERROR: .+\nNEXT: .+")
        return err


# ── Layout ───────────────────────────────────────────────────────────────

class TestLayout(unittest.TestCase):
    def printer(self, **changes):
        return print_file.raw_printer("printer.example.com", 9100, changes)

    def test_margins_line_ends_and_the_page_eject(self):
        data, pages = print_file.lay_out("One\n\nTwo\n", self.printer(top_margin=2, left_margin=3))
        self.assertEqual(data, b"\r\n\r\n   One\r\n\r\n   Two\r\n\f")
        self.assertEqual(pages, 1)

    def test_a_line_feed_alone_and_no_page_eject_when_set_so(self):
        data, _pages = print_file.lay_out("One\n", self.printer(top_margin=0, left_margin=0, line_end="lf",
                                                              form_feed=False))
        self.assertEqual(data, b"One\n\n\n")

    def test_a_long_line_is_wrapped_at_the_width_left_of_the_margin(self):
        text = " ".join(["word"] * 30)
        data, _pages = print_file.lay_out(text, self.printer(columns=40, left_margin=10, top_margin=0))
        lines = data.decode().rstrip("\f").split("\r\n")[:-1]
        self.assertGreater(len(lines), 4)
        for line in lines:
            self.assertTrue(line.startswith(" " * 10))
            self.assertLessEqual(len(line), 40)
        self.assertEqual(" ".join(line.strip() for line in lines), text)

    def test_a_page_break_in_the_text_is_kept_and_each_page_has_the_top_margin(self):
        data, pages = print_file.lay_out("A\n\fB\n\f", self.printer(top_margin=1, left_margin=0))
        self.assertEqual(data, b"\r\nA\r\n\f\r\nB\r\n\f")
        self.assertEqual(pages, 2)

    def test_lines_per_page_breaks_the_pages_here(self):
        text = "\n".join(f"line {n}" for n in range(1, 13))
        data, pages = print_file.lay_out(text, self.printer(page_lines=7, top_margin=2, left_margin=0))
        self.assertEqual(pages, 3)                                   # 5 lines of text on each page
        first = data.split(b"\f")[0].decode().split("\r\n")
        self.assertEqual(first[:3], ["", "", "line 1"])
        self.assertEqual(len(first) - 1, 7)

    def test_pages_of_a_long_text_are_estimated_when_the_printer_breaks_them(self):
        _data, pages = print_file.lay_out("x\n" * 150, self.printer())
        self.assertEqual(pages, 3)                                   # 4 + 150 lines at 60 a page

    def test_a_letter_the_encoding_lacks_is_sent_as_a_question_mark(self):
        data, _pages = print_file.lay_out("Caf\u00e9 \u4e2d", self.printer(encoding="latin-1", top_margin=0,
                                                                         left_margin=0))
        self.assertEqual(data, b"Caf\xe9 ?\r\n\f")

    def test_settings_that_cannot_work_are_refused(self):
        for changes in ({"columns": 10}, {"left_margin": 70}, {"line_end": "cr"}, {"encoding": "klingon"},
                        {"page_lines": 6, "top_margin": 4}):
            with self.assertRaises(PrintError, msg=changes) as caught:
                self.printer(**changes)
            self.assertTrue(caught.exception.next_step)

    def test_a_host_and_a_port(self):
        self.assertEqual(print_file.parse_host("printer.example.com"), ("printer.example.com", 9100))
        self.assertEqual(print_file.parse_host("printer.example.com:515"), ("printer.example.com", 515))
        for text in ("", "a b", "printer.example.com:0", "printer.example.com:x", "$(id)", "-printer"):
            with self.assertRaises(PrintError, msg=text):
                print_file.parse_host(text)


# ── The stored printers ──────────────────────────────────────────────────

class TestSettings(Case):
    def test_no_printer_stored(self):
        self.assertIn("No printer is stored", self.ok("printers"))
        self.assertIn("No printer is stored", self.refused("print", self.file("a.txt", "x")))
        self.assertFalse(os.path.exists(self.data), "a look writes nothing")

    def test_add_default_replace_remove_and_limit(self):
        self.assertIn("office (default): raw, printer.example.com port 9100, 80 columns", self.ok(
            "add", "office", "--raw", "printer.example.com"))
        self.ok("add", "desk", "--queue", "Desk_Printer")
        with open(os.path.join(self.data, "printers.json"), encoding="utf-8") as handle:
            stored = json.load(handle)
        self.assertEqual(stored["default"], "office")
        self.assertEqual(stored["printers"]["office"], {"way": "raw", "host": "printer.example.com",
                                                        **print_file.RAW_DEFAULTS})
        self.assertEqual(stored["printers"]["desk"], {"way": "queue", "queue": "Desk_Printer"})

        self.assertIn("Replaced.", self.ok("add", "office", "--raw", "printer.example.com:515", "--columns", "96"))
        self.assertIn("desk is the default", self.ok("default", "desk"))
        listed = self.ok("printers")
        self.assertIn("desk (default): queue Desk_Printer", listed)
        self.assertIn("port 515, 96 columns", listed)
        self.assertIn("Page limit: 20", listed)
        self.assertIn("Page limit: 5", self.ok("limit", "5"))
        self.assertIn("The default is now office", self.ok("remove", "desk"))
        self.assertIn("No printer named 'desk'", self.ok("remove", "desk"))
        self.assertIn("No printer named 'desk'", self.refused("default", "desk"))

    def test_a_name_or_a_queue_that_cannot_be(self):
        self.refused("add", "../x", "--raw", "printer.example.com")
        self.refused("add", "office", "--queue", "a queue")
        self.refused("add", "office")
        self.refused("add", "office", "--raw", "printer.example.com", "--queue", "Q")

    def test_modes_of_what_is_written(self):
        self.ok("add", "office", "--raw", "printer.example.com")
        self.assertEqual(stat.S_IMODE(os.stat(self.data).st_mode), 0o2770)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.data, "printers.json")).st_mode), 0o660)
        self.assertEqual(os.listdir(self.data), ["printers.json"])

    def test_a_file_another_account_wrote_can_still_be_replaced(self):
        self.ok("add", "office", "--raw", "printer.example.com")
        os.chmod(os.path.join(self.data, "printers.json"), 0o440)
        self.ok("add", "desk", "--queue", "Desk_Printer")
        self.assertIn("desk", self.ok("printers"))

    def test_a_broken_settings_file_is_said_and_not_overwritten(self):
        os.mkdir(self.data)
        path = os.path.join(self.data, "printers.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        self.assertIn("not readable as written", self.refused("add", "office", "--raw", "printer.example.com"))
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "{not json")

    def test_the_shared_project_folder_is_not_made_by_the_tool(self):
        with mock.patch.dict(os.environ, {"PRINTING_DATA": os.path.join(self.tmp, "nowhere", "printing")}):
            self.assertIn("shared project folder", self.refused("add", "office", "--raw", "printer.example.com"))

    def test_the_folder_is_found_from_where_the_tool_is_installed(self):
        root = os.path.join(self.tmp, "env")
        installed = os.path.join(root, ".agent", "skills", "printing", "print_file.py")
        self.assertEqual(print_file.data_folder(environ={}, tool_file=installed),
                         os.path.join(root, "workspace", "AGi-Tools", "printing"))


# ── The raw way ──────────────────────────────────────────────────────────

class TestRaw(Case):
    def store(self, printer, *more):
        self.ok("add", "office", "--raw", f"127.0.0.1:{printer.port}", *more)

    def test_a_text_is_sent_laid_out(self):
        printer = self.printer()
        self.store(printer, "--top-margin", "1", "--left-margin", "2")
        out = self.ok("print", self.file("note.txt", "Hello.\nSecond line.\n"))
        self.assertEqual(printer.job(), b"\r\n  Hello.\r\n  Second line.\r\n\f")
        self.assertIn("Sent note.txt as text, 1 page(s), on office.", out)
        self.assertIn("not confirmed", out)

    def test_every_stored_setting_takes_effect(self):
        printer = self.printer()
        self.store(printer, "--top-margin", "0", "--left-margin", "0", "--line-end", "lf", "--form-feed", "off",
                   "--encoding", "latin-1", "--columns", "20")
        self.ok("print", self.file("note.txt", "\u00e9t\u00e9 " + "word " * 6))
        self.assertEqual(printer.job(), b"\xe9t\xe9 word word word\nword word word\n\n\n")

    def test_copies_are_separate_jobs(self):
        printer = self.printer()
        self.store(printer)
        self.assertIn("2 page(s)", self.ok("print", self.file("note.txt", "Hello."), "--copies", "2"))
        self.assertEqual(printer.job(1), printer.job(0))
        self.assertEqual(len(printer.jobs), 2)

    def test_preview_and_check_send_nothing(self):
        printer = self.printer()
        self.store(printer)
        self.assertIn("A print would send note.txt as text, 1 page(s), on office. Nothing was sent.",
                      self.ok("preview", self.file("note.txt", "Hello.")))
        self.assertIn("answers. Nothing was sent.", self.ok("check"))
        self.assertEqual([job for job in printer.jobs if job], [])

    def test_a_printer_that_is_not_there(self):
        self.ok("add", "office", "--raw", f"127.0.0.1:{closed_port()}")
        for command in (("check",), ("print", self.file("note.txt", "Hello."))):
            self.assertIn("was not reached", self.refused(*command))

    def test_what_is_not_text_is_refused(self):
        printer = self.printer()
        self.store(printer)
        path = os.path.join(self.tmp, "picture.png")
        with open(path, "wb") as handle:
            handle.write(b"\x89PNG\r\n\x1a\n\x00\x00")
        self.assertIn("not a text file and not a PDF", self.refused("print", path))
        self.assertIn("is not a file", self.refused("print", os.path.join(self.tmp, "missing.txt")))
        self.assertEqual(printer.jobs, [])

    def test_the_text_of_a_pdf_with_its_page_breaks(self):
        printer = self.printer()
        self.store(printer, "--top-margin", "0", "--left-margin", "0")
        self.program("pdftotext", 'echo "$@" >> "$CALLS"; printf "Page one\\n\\fPage two\\n\\f"')
        path = self.file("report.pdf", "%PDF-1.4 stand-in")
        out = self.ok("print", path)
        self.assertEqual(printer.job(), b"Page one\r\n\fPage two\r\n\f")
        self.assertIn("the text of a PDF (no pictures, no fonts, no drawn layout), 2 page(s)", out)
        self.assertEqual(self.called(), [f"-layout {path} -"])
        self.assertEqual(sorted(os.listdir(self.tmp)), ["AGi-Tools", "bin", "calls.txt", "report.pdf"],
                         "no file is written beside the PDF")

    def test_a_pdf_without_pdftotext_or_without_text(self):
        self.store(self.printer())
        path = self.file("report.pdf", "%PDF-1.4 stand-in")
        self.assertIn("package poppler-utils", self.refused("print", path))
        self.program("pdftotext", 'printf "\\f"')
        self.assertIn("its pages are pictures", self.refused("print", path))
        self.program("pdftotext", 'echo "Syntax Error: no pages" >&2; exit 1')
        self.assertIn("pdftotext could not read report.pdf: Syntax Error", self.refused("print", path))

    @unittest.skipUnless(REAL_PDFTOTEXT, "pdftotext is not installed")
    def test_the_real_pdftotext_on_a_pdf_made_here(self):
        printer = self.printer()
        self.store(printer, "--top-margin", "0", "--left-margin", "0")
        os.symlink(REAL_PDFTOTEXT, os.path.join(self.bin, "pdftotext"))
        path = os.path.join(self.tmp, "two pages.pdf")
        small_pdf(path)
        self.assertIn("2 page(s)", self.ok("print", path))
        self.assertEqual([page.strip() for page in printer.job().decode().split("\f")],
                         ["First page.", "Second page.", ""])


# ── The queue way ────────────────────────────────────────────────────────

class TestQueue(Case):
    def setUp(self):
        super().setUp()
        self.ok("add", "desk", "--queue", "Desk_Printer")

    def cups(self):
        self.program("lp", 'echo "lp $@" >> "$CALLS"; echo "request id is Desk_Printer-7 (1 file(s))"')
        self.program("lpstat", 'echo "lpstat $@" >> "$CALLS"; '
                               'if [ "$1" = "-e" ]; then echo Desk_Printer; else echo "printer $2 is idle."; fi')
        self.program("pdfinfo", 'echo "Pages:          3"')

    def test_a_pdf_is_handed_to_lp_as_it_is(self):
        self.cups()
        path = self.file("re port.pdf", "%PDF-1.4 stand-in")
        out = self.ok("print", path, "--copies", "2")
        self.assertIn("Handed re port.pdf as a PDF, as it looks, 6 page(s), on desk to CUPS. Job: Desk_Printer-7", out)
        self.assertEqual(self.called(), [f"lp -d Desk_Printer -n 2 -- {path}"])

    def test_printers_lists_what_cups_knows_and_check_asks_cups(self):
        self.cups()
        self.assertIn("Queues CUPS knows: Desk_Printer", self.ok("printers"))
        self.assertIn("desk: printer Desk_Printer is idle.", self.ok("check", "desk"))
        self.assertEqual(self.called(), ["lpstat -e", "lpstat -p Desk_Printer"])

    def test_a_machine_without_cups(self):
        self.assertIn("This machine has no CUPS", self.ok("printers"))
        self.assertIn("package cups", self.refused("print", self.file("note.txt", "Hello."), "--over-limit"))
        self.assertIn("package cups", self.refused("check"))

    def test_cups_refuses(self):
        self.program("lp", 'echo "lp: The printer or class does not exist." >&2; exit 1')
        self.program("lpstat", 'echo "lpstat: Invalid destination name in list" >&2; exit 1')
        self.assertIn("CUPS did not take the job for 'Desk_Printer': lp: The printer or class does not exist.",
                      self.refused("print", self.file("note.txt", "Hello.")))
        self.assertIn("no usable queue 'Desk_Printer'", self.refused("check"))

    def test_pages_that_cannot_be_counted_need_the_owners_word(self):
        self.cups()
        os.remove(os.path.join(self.bin, "pdfinfo"))
        path = self.file("report.pdf", "%PDF-1.4 stand-in")
        self.assertIn("cannot be checked", self.refused("print", path))
        self.assertIn("pages not known", self.ok("preview", path))
        self.assertIn("Handed report.pdf", self.ok("print", path, "--over-limit"))


# ── The page limit ───────────────────────────────────────────────────────

class TestLimit(Case):
    def test_a_job_over_the_limit_is_refused_with_the_count(self):
        printer = self.printer()
        self.ok("add", "office", "--raw", f"127.0.0.1:{printer.port}")
        self.ok("limit", "3")
        path = self.file("long.txt", "x\n" * 200)                    # 4 pages
        said = self.refused("print", path)
        self.assertIn("This is 4 pages (4 x 1). The limit on this machine is 3.", said)
        self.assertIn("--over-limit", said)
        self.assertIn("over the page limit of 3", self.ok("preview", path))
        self.assertEqual(printer.jobs, [])
        self.assertIn("Sent long.txt", self.ok("print", path, "--over-limit"))
        self.assertTrue(printer.job())
        self.assertEqual(len(printer.jobs), 1)

    def test_copies_count(self):
        printer = self.printer()
        self.ok("add", "office", "--raw", f"127.0.0.1:{printer.port}")
        self.ok("limit", "2")
        path = self.file("note.txt", "Hello.")
        self.assertIn("This is 3 pages (1 x 3)", self.refused("print", path, "--copies", "3"))
        self.ok("print", path, "--copies", "2")
        self.refused("print", path, "--copies", "0")

    def test_the_stock_limit(self):
        self.assertEqual(print_file.DEFAULT_MAX_PAGES, 20)
        print_file.within_limit(20, 1, 20, False)
        with self.assertRaises(PrintError):
            print_file.within_limit(21, 1, 20, False)


# ── As a program ─────────────────────────────────────────────────────────

class TestProgram(Case):
    def run_program(self, *arguments):
        env = {"PRINTING_DATA": self.data, "PATH": self.bin}
        return subprocess.run([sys.executable, TOOL, *arguments], capture_output=True, text=True, env=env,
                              cwd=self.tmp, timeout=60)

    def test_a_file_name_with_spaces_and_quotes(self):
        printer = self.printer()
        done = self.run_program("add", "office", "--raw", f"127.0.0.1:{printer.port}")
        self.assertEqual(done.returncode, 0, done.stderr)
        path = self.file("it's a \"note\" $(id).txt", "Hello.")
        done = self.run_program("print", path)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("Sent it's a \"note\" $(id).txt as text", done.stdout)
        self.assertIn(b"Hello.", printer.job())

    def test_exit_codes(self):
        self.assertEqual(self.run_program("printers").returncode, 0)
        failed = self.run_program("print", "missing.txt")
        self.assertEqual(failed.returncode, 1)
        self.assertTrue(failed.stderr.startswith("ERROR: "))
        self.assertEqual(self.run_program("fax").returncode, 2)
        self.assertEqual(self.run_program().returncode, 2)

    def test_no_cache_files_are_left_in_the_shipped_folder(self):
        self.run_program("printers")
        self.assertEqual(sorted(os.listdir(SKILL_DIR)), ["print_file.py"])


# ── The skill ────────────────────────────────────────────────────────────

class TestSkill(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(SKILL_FILE, encoding="utf-8") as handle:
            cls.text = handle.read()

    def test_the_first_line_is_the_catalog_line_and_the_skill_is_small(self):
        self.assertTrue(self.text.startswith("# Printing: "))
        self.assertLess(len(self.text), 5000)
        self.assertNotRegex(self.text, r"(?m)^\s*cat ")
        self.assertNotIn("\u2014", self.text)

    def test_every_command_the_skill_shows_is_understood(self):
        parser = print_file.build_parser()
        commands = parser._subparsers._group_actions[0].choices
        shown = re.findall(r"^python3 \.agent/skills/printing/print_file\.py (.+)$", self.text, flags=re.M)
        self.assertGreaterEqual(len(shown), 6)
        for line in shown:
            with contextlib.redirect_stderr(io.StringIO()):
                parser.parse_args(line.split())
        table = re.search(r"^\| Command \|.*?\n\n", self.text, flags=re.M | re.S).group(0)
        named = set(re.findall(r"^\| `([a-z]+)[ `]", table, flags=re.M))
        named |= set(re.findall(r"`(default|remove|limit|add) <", self.text))
        self.assertGreaterEqual(named, {"preview", "print", "printers", "check", "default", "remove", "limit"})
        self.assertEqual(sorted(name for name in named if name not in commands), [])
        every_help = "".join(sub.format_help() for sub in commands.values())
        for option in set(re.findall(r"`(--[a-z-]+)", self.text)) - {"--reason"}:
            self.assertIn(option, every_help, option)

    def test_every_stock_value_the_skill_states_is_the_tools(self):
        stock = print_file.RAW_DEFAULTS
        self.assertIn("20 unless they changed it", self.text)
        self.assertEqual(print_file.DEFAULT_MAX_PAGES, 20)
        self.assertIn("`--line-end crlf` (the stock value)", self.text)
        self.assertIn("`--form-feed on` (stock)", self.text)
        self.assertIn("(stock 80)", self.text)
        self.assertIn("`--left-margin N` (stock 8), `--top-margin N` (stock 4)", self.text)
        self.assertIn("(stock `utf-8`)", self.text)
        self.assertEqual((stock["line_end"], stock["form_feed"], stock["columns"], stock["left_margin"],
                          stock["top_margin"], stock["encoding"], stock["port"], stock["page_lines"]),
                         ("crlf", True, 80, 8, 4, "utf-8", 9100, 0))

    def test_what_the_skill_must_say(self):
        self.assertIn("In every other case ask first", self.text)
        self.assertIn("Only the tool writes that file", self.text)
        self.assertIn("the text of a PDF only", self.text)
        for other in ("system_packages", "solution_architect"):
            self.assertIn(f"`{other}`", self.text)
            self.assertTrue(os.path.isfile(os.path.join(CORE_INFRA, "skills", other + ".md")), other)


class TestNothingOfOneMachine(unittest.TestCase):
    """What ships holds no address, home folder, device or id of a real machine."""

    def test_added_files(self):
        files = [TOOL, SKILL_FILE, os.path.abspath(__file__)]
        address = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
        home = re.compile(r"/home/[A-Za-z0-9_.-]+")
        device = re.compile(r"(?<![0-9.])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![0-9.])")
        long_id = re.compile(r"(?<![A-Za-z0-9_])(?=[A-Za-z0-9]*[0-9])(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{20,}(?![A-Za-z0-9_])")
        found = []
        for path in files:
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            name = os.path.basename(path)
            found += [(name, hit.group(0)) for hit in address.finditer(text)
                      if not hit.group(1).lower().endswith("example.com")]
            found += [(name, hit) for hit in home.findall(text)]
            found += [(name, hit) for hit in device.findall(text) if hit != "127.0.0.1"]
            found += [(name, hit.group(0)) for hit in long_id.finditer(text)]
            found += [(name, hit) for hit in re.findall(r"[A-Za-z0-9-]+\.local\b", text)]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
