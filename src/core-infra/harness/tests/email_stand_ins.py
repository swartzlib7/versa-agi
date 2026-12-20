"""Stand-ins for the tests of the email library (test_email_access.py).

Nothing here reaches a network: every server listens on this machine only
(127.0.0.1, a port the system picks) and lives for one test.

- StandInSmtp            an SMTP server that takes a sign-in and keeps what it is sent
- StandInImap            an IMAP server with folders and messages, for the real imap-tools package
- StandInBusinessAdmin   the sign-in and the Credential endpoint of Versa - Business Admin
- fake_imap_tools()      a module with the classes the library uses, for machines without the package
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import json
import re
import socketserver
import threading
import types
from email import message_from_bytes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def mail_bytes(sender, subject, text="Hello.", to="jo@example.com", date="Mon, 14 Dec 2026 09:30:00 +0000",
               extra_headers=()):
    lines = [f"From: {sender}", f"To: {to}", f"Subject: {subject}", f"Date: {date}",
             f"Message-ID: <{abs(hash((sender, subject))) % 10**8}@example.com>", *extra_headers,
             "MIME-Version: 1.0", "Content-Type: text/plain; charset=utf-8", "", text]
    return "\r\n".join(lines).encode("utf-8")


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def start(self):
        threading.Thread(target=self.serve_forever, args=(0.02,), daemon=True).start()
        return self

    def stop(self):
        if not getattr(self, "stopped", False):
            self.stopped = True
            self.shutdown()
            self.server_close()

    @property
    def port(self):
        return self.server_address[1]


# ── SMTP ─────────────────────────────────────────────────────────────────

class _SmtpSession(socketserver.StreamRequestHandler):
    def _say(self, text):
        self.wfile.write(text.encode() + b"\r\n")

    def handle(self):
        server = self.server
        self._say("220 stand-in ESMTP")
        signed_in, sender, recipients = False, None, []
        while True:
            line = self.rfile.readline()
            if not line:
                return
            text = line.decode("utf-8", "replace").rstrip("\r\n")
            verb = text.split(" ", 1)[0].upper()
            if verb in ("EHLO", "HELO"):
                self.wfile.write(b"250-stand-in\r\n250 AUTH PLAIN\r\n")
            elif verb == "AUTH":
                parts = text.split()
                given = base64.b64decode(parts[2]).split(b"\0") if len(parts) > 2 else []
                if len(given) == 3 and (given[1].decode(), given[2].decode()) == (server.user, server.password):
                    signed_in = True
                    self._say("235 2.7.0 accepted")
                else:
                    self._say("535 5.7.8 user name and password not accepted")
            elif verb == "MAIL":
                if not signed_in:
                    self._say("530 5.7.0 sign in first")
                    continue
                sender, recipients = text.split(":", 1)[1].strip().strip("<>"), []
                self._say("250 ok")
            elif verb == "RCPT":
                address = text.split(":", 1)[1].strip().strip("<>")
                if address.startswith("refused"):
                    self._say("550 5.1.1 no such user")
                else:
                    recipients.append(address)
                    self._say("250 ok")
            elif verb == "DATA":
                self._say("354 go on")
                body = b""
                while True:
                    part = self.rfile.readline()
                    if part in (b".\r\n", b""):
                        break
                    body += part[1:] if part.startswith(b"..") else part
                server.sent.append({"from": sender, "to": list(recipients), "data": body})
                self._say("250 queued")
            elif verb == "QUIT":
                self._say("221 bye")
                return
            else:
                self._say("250 ok")


class StandInSmtp(_Server):
    def __init__(self, user="jo@example.com", password="app-password-1"):
        super().__init__(("127.0.0.1", 0), _SmtpSession)
        self.user, self.password, self.sent = user, password, []

    def message(self, index=-1):
        return message_from_bytes(self.sent[index]["data"])


# ── IMAP ─────────────────────────────────────────────────────────────────

def _uid_set(text, known):
    wanted = set()
    for part in text.split(","):
        if ":" in part:
            low, high = part.split(":", 1)
            top = max(known, default=0) if high == "*" else int(high)
            wanted.update(uid for uid in known if int(low) <= uid <= top)
        elif part.isdigit() and int(part) in known:
            wanted.add(int(part))
    return sorted(wanted)


def _words(text):
    """IMAP words of a command's arguments: quoted strings and bare words, brackets dropped."""
    return [re.sub(r"\\(.)", r"\1", quoted) if quoted or not bare else bare
            for quoted, bare in re.findall(r'"((?:[^"\\]|\\.)*)"|([^\s()]+)', text)]


class _ImapSession(socketserver.StreamRequestHandler):
    def _say(self, text):
        self.wfile.write(text.encode("utf-8") + b"\r\n")

    def _matches(self, message, words):
        parsed = message_from_bytes(message["raw"])
        body = message["raw"].split(b"\r\n\r\n", 1)[-1].decode("utf-8", "replace").lower()
        index = 0
        while index < len(words):
            key = words[index].upper()
            value = words[index + 1] if index + 1 < len(words) else ""
            index += 1
            if key == "ALL":
                continue
            if key == "UNSEEN":
                ok = "\\Seen" not in message["flags"]
            elif key == "SEEN":
                ok = "\\Seen" in message["flags"]
            else:
                index += 1
                if key == "UID":
                    ok = message["uid"] in _uid_set(value, [message["uid"]])
                elif key in ("FROM", "TO", "SUBJECT"):
                    ok = value.lower() in str(parsed.get(key, "")).lower()
                elif key in ("BODY", "TEXT"):
                    ok = value.lower() in body
                elif key in ("SINCE", "BEFORE"):
                    day = datetime.datetime.strptime(value, "%d-%b-%Y").date()
                    sent = datetime.datetime.strptime(parsed["Date"][5:16], "%d %b %Y").date()
                    ok = sent >= day if key == "SINCE" else sent < day
                else:
                    ok = False
            if not ok:
                return False
        return True

    def handle(self):
        server = self.server
        self._say("* OK stand-in IMAP4rev1 ready")
        selected = None
        while True:
            line = self.rfile.readline()
            if not line:
                return
            text = line.decode("utf-8", "replace").rstrip("\r\n")
            tag, _, rest = text.partition(" ")
            verb, _, arguments = rest.partition(" ")
            verb = verb.upper()
            if verb == "UID":
                verb, _, arguments = arguments.partition(" ")
                verb = verb.upper()
            server.commands.append(verb)
            folder = server.folders.get(selected, [])
            known = [message["uid"] for message in folder]
            if verb == "CAPABILITY":
                self._say("* CAPABILITY IMAP4rev1" + (" MOVE" if server.server_move else ""))
                self._say(f"{tag} OK done")
            elif verb == "LOGIN":
                given = _words(arguments)
                if given == [server.user, server.password]:
                    self._say(f"{tag} OK signed in")
                else:
                    self._say(f"{tag} NO [AUTHENTICATIONFAILED] Invalid credentials")
            elif verb == "SELECT":
                name = _words(arguments)[0]
                if name not in server.folders:
                    self._say(f"{tag} NO no such folder")
                    continue
                selected = name
                self._say(f"* {len(server.folders[name])} EXISTS")
                self._say("* 0 RECENT")
                self._say("* OK [UIDVALIDITY 1] ok")
                self._say(f"{tag} OK [READ-WRITE] selected")
            elif verb == "LIST":
                for name in server.folders:
                    self._say(f'* LIST (\\HasNoChildren) "/" "{name}"')
                self._say(f"{tag} OK done")
            elif verb == "CREATE":
                server.folders.setdefault(_words(arguments)[0], [])
                self._say(f"{tag} OK made")
            elif verb == "SEARCH":
                words = _words(arguments)
                if words[:1] == ["CHARSET"]:
                    words = words[2:]
                found = [str(m["uid"]) for m in folder if self._matches(m, words)]
                self._say("* SEARCH " + " ".join(found))
                self._say(f"{tag} OK done")
            elif verb == "FETCH":
                uids, _, parts = arguments.partition(" ")
                for uid in _uid_set(uids, known):
                    message = next(m for m in folder if m["uid"] == uid)
                    if "BODY[" in parts and "PEEK" not in parts:
                        message["flags"].add("\\Seen")
                    head = (f"* {known.index(uid) + 1} FETCH (UID {uid} FLAGS ({' '.join(sorted(message['flags']))}) "
                            f"RFC822.SIZE {len(message['raw'])} BODY[] {{{len(message['raw'])}}}")
                    self.wfile.write(head.encode() + b"\r\n" + message["raw"] + b")\r\n")
                self._say(f"{tag} OK done")
            elif verb == "STORE":
                uids, how, flags = arguments.split(" ", 2)
                for uid in _uid_set(uids, known):
                    message = next(m for m in folder if m["uid"] == uid)
                    for flag in _words(flags):
                        (message["flags"].add if how.startswith("+") else message["flags"].discard)(flag)
                    self._say(f"* {known.index(uid) + 1} FETCH (UID {uid} FLAGS ({' '.join(sorted(message['flags']))}))")
                self._say(f"{tag} OK done")
            elif verb == "EXPUNGE":
                for message in [m for m in folder if "\\Deleted" in m["flags"]]:
                    self._say(f"* {folder.index(message) + 1} EXPUNGE")
                    folder.remove(message)
                self._say(f"{tag} OK done")
            elif verb in ("COPY", "MOVE"):
                uids, _, name = arguments.partition(" ")
                name = _words(name)[0]
                if name not in server.folders:
                    self._say(f"{tag} NO [TRYCREATE] no such folder")
                    continue
                for uid in _uid_set(uids, known):
                    message = next(m for m in folder if m["uid"] == uid)
                    server.add(name, message["raw"], message["flags"])
                    if verb == "MOVE":
                        folder.remove(message)
                self._say(f"{tag} OK done")
            elif verb == "APPEND":
                name = _words(arguments)[0]
                size = int(re.search(r"\{(\d+)\}$", arguments).group(1))
                self._say("+ go on")
                raw = self.rfile.read(size)
                self.rfile.readline()
                if name not in server.folders:
                    self._say(f"{tag} NO [TRYCREATE] no such folder")
                    continue
                flags = re.search(r"\(([^)]*)\)", arguments)
                server.add(name, raw, set(flags.group(1).split()) if flags else set())
                self._say(f"{tag} OK appended")
            elif verb == "LOGOUT":
                self._say("* BYE stand-in closing")
                self._say(f"{tag} OK bye")
                return
            else:
                self._say(f"{tag} OK done")


class StandInImap(_Server):
    def __init__(self, user="jo@example.com", password="app-password-1", server_move=True):
        super().__init__(("127.0.0.1", 0), _ImapSession)
        self.user, self.password, self.server_move = user, password, server_move
        self.folders, self.commands, self._next = {"INBOX": [], "Sent": []}, [], 1

    def add(self, folder, raw, flags=()):
        self.folders[folder].append({"uid": self._next, "raw": raw, "flags": set(flags)})
        self._next += 1
        return self._next - 1

    def subjects(self, folder):
        return [str(message_from_bytes(m["raw"])["Subject"]) for m in self.folders[folder]]


# ── Versa - Business Admin ───────────────────────────────────────────────

class _BusinessAdminRequest(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _answer(self, status, payload, cookie=None):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if cookie:
            self.send_header("Set-Cookie", f"session={cookie}; Path=/; HttpOnly")
        self.end_headers()
        self.wfile.write(body)

    def _refuse(self, status, code, message):
        self._answer(status, {"error": {"code": code, "message": message}})

    def do_GET(self):
        server = self.server
        server.calls.append(f"GET {self.path}")
        if self.path == "/api/auth/challenge":
            if server.answers_as_something_else:
                return self._answer(200, {"hello": "world"})
            return self._answer(200, {"data": {"nonce": "n-1", "issued": 1, "difficulty": server.difficulty,
                                               "sig": "s-1"}})
        found = re.fullmatch(r"/api/credentials/([^/]+)/secret", self.path)
        if not found:
            return self._refuse(404, "NOT_FOUND", "No such page.")
        account = server.sessions.get((self.headers.get("Cookie") or "").partition("=")[2])
        if not account:
            return self._refuse(401, "UNAUTHORIZED", "Sign in first.")
        if server.must_change_password:
            return self._refuse(403, "FORBIDDEN", "Change your password first.")
        record = server.credentials.get(found.group(1))
        if record is None:
            return self._refuse(404, "NOT_FOUND", "No such Credential.")
        if account not in record["users"]:
            return self._refuse(403, "NOT_ON_USERS_LIST", "You are not on this Credential's Users list.")
        text = json.dumps(record["settings"])
        return self._answer(200, {"data": {"id": found.group(1), "name": record["name"], "auth_type": "imap",
                                           "configuration": text, "values": record["settings"]}})

    def do_POST(self):
        server = self.server
        server.calls.append(f"POST {self.path}")
        sent = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.path != "/api/auth/login":
            return self._refuse(404, "NOT_FOUND", "No such page.")
        challenge = sent.get("challenge") or {}
        proof = hashlib.sha256(f"{challenge.get('nonce')}:{challenge.get('solution')}".encode()).hexdigest()
        if challenge.get("sig") != "s-1" or not proof.startswith("0" * server.difficulty):
            return self._refuse(400, "BAD_CHALLENGE", "The proof of work is not right.")
        if server.accounts.get(sent.get("email")) != sent.get("password"):
            return self._refuse(401, "UNAUTHORIZED", "Wrong address or password.")
        token = f"t{len(server.sessions) + 1}"
        server.sessions[token] = sent["email"]
        return self._answer(200, {"data": {"email": sent["email"],
                                           "must_change_password": server.must_change_password}}, cookie=token)


class StandInBusinessAdmin(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _BusinessAdminRequest)
        self.accounts, self.credentials, self.sessions, self.calls = {}, {}, {}, []
        self.difficulty, self.must_change_password, self.answers_as_something_else = 2, False, False

    def start(self):
        threading.Thread(target=self.serve_forever, args=(0.02,), daemon=True).start()
        return self

    def stop(self):
        if not getattr(self, "stopped", False):
            self.stopped = True
            self.shutdown()
            self.server_close()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"


# ── A module in place of imap-tools ──────────────────────────────────────

class FakeMessage:
    def __init__(self, uid, from_, subject, text="Hello.", to=("jo@example.com",), cc=(), reply_to=(),
                 flags=(), attachments=(), headers=None, html="", date=None):
        self.uid, self.from_, self.subject, self.text, self.html = str(uid), from_, subject, text, html
        self.to, self.cc, self.reply_to, self.flags = tuple(to), tuple(cc), tuple(reply_to), tuple(flags)
        self.attachments = list(attachments)
        self.headers = headers if headers is not None else {"message-id": (f"<m{uid}@example.com>",)}
        self.date = date or datetime.datetime(2026, 12, 14, 9, 30, tzinfo=datetime.timezone.utc)


class FakeAttachment:
    def __init__(self, filename, payload=b"data", content_type="application/octet-stream"):
        self.filename, self.payload, self.content_type = filename, payload, content_type


def fake_imap_tools(user="jo@example.com", password="app-password-1"):
    """A module object with the names the library takes from imap-tools.

    `module.folders` is the mailbox (folder name -> list of FakeMessage);
    `module.opened` lists every connection as (class name, host, port).
    """
    module = types.SimpleNamespace(folders={"INBOX": [], "Sent": []}, opened=[], appended=[], logouts=0)

    class ImapToolsError(Exception):
        pass

    class MailboxLoginError(ImapToolsError):
        pass

    class MailboxFolderSelectError(ImapToolsError):
        pass

    class MailboxMoveError(ImapToolsError):
        pass

    class _Folders:
        def __init__(self, box):
            self.box = box

        def list(self):
            return [types.SimpleNamespace(name=name, flags=()) for name in module.folders]

        def create(self, name):
            module.folders.setdefault(name, [])

    class _Box:
        def __init__(self, host="", port=0, timeout=None, ssl_context=None):
            module.opened.append((type(self).__name__, host, port))
            self.folder, self.current = _Folders(self), None

        def login(self, username, given, initial_folder="INBOX"):
            if (username, given) != (user, password):
                raise MailboxLoginError("NO [AUTHENTICATIONFAILED]")
            if initial_folder not in module.folders:
                raise MailboxFolderSelectError(initial_folder)
            self.current = initial_folder
            return self

        def logout(self):
            module.logouts += 1

        def _found(self, uids):
            wanted = [str(uid) for uid in ([uids] if isinstance(uids, str) else uids)]
            return [m for m in module.folders[self.current] if m.uid in wanted]

        def fetch(self, criteria="ALL", limit=None, mark_seen=True, reverse=False):
            found = list(module.folders[self.current])
            if isinstance(criteria, dict):
                if "seen" in criteria:
                    found = [m for m in found if ("\\Seen" in m.flags) == criteria["seen"]]
                if "uid" in criteria:
                    found = [m for m in found if m.uid == criteria["uid"]]
                if "from_" in criteria:
                    found = [m for m in found if criteria["from_"].lower() in m.from_.lower()]
                if "subject" in criteria:
                    found = [m for m in found if criteria["subject"].lower() in m.subject.lower()]
            if reverse:
                found.reverse()
            return iter(found[:limit] if limit else found)

        def flag(self, uids, flag, value):
            for message in self._found(uids):
                flags = set(message.flags)
                (flags.add if value else flags.discard)(flag)
                message.flags = tuple(sorted(flags))

        def move(self, uids, destination):
            if destination not in module.folders:
                raise MailboxMoveError(destination)
            for message in self._found(uids):
                module.folders[self.current].remove(message)
                module.folders[destination].append(message)

        def delete(self, uids):
            for message in self._found(uids):
                module.folders[self.current].remove(message)

        def append(self, raw, folder, flag_set=None):
            if folder not in module.folders:
                raise ImapToolsError(f"no folder {folder}")
            module.appended.append((folder, raw))

    module.ImapToolsError, module.MailboxLoginError = ImapToolsError, MailboxLoginError
    module.MailboxFolderSelectError = MailboxFolderSelectError
    module.MailBox = type("MailBox", (_Box,), {})
    module.MailBoxStartTls = type("MailBoxStartTls", (_Box,), {})
    module.MailBoxUnencrypted = type("MailBoxUnencrypted", (_Box,), {})
    module.AND = lambda **wanted: wanted
    module.MailMessageFlags = types.SimpleNamespace(SEEN="\\Seen")
    return module
