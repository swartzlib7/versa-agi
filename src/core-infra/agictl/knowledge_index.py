"""Knowledge collections: documents an agent was given, searchable by their
words and, when an embedding model is set, by their meaning
(state_knowledge_search.md, KNOW-01, KNOW-04).

A collection is a named set of documents (a policy library, a set of
contracts). Documents are added **one file at a time**, never a folder: what
is in a collection is exactly what was named, and a file of a kind that cannot
be read is refused by name when it is added. Each document is split into
passages, one per PDF page or text section. Search returns passages with the
document and page they came from.

Standard library only (`pdftotext` for PDFs; `sqlite-vec` when it is there).
No click: the commands are in cli.py; this module is what they call and what
the tests run.

The store belongs to watchdog. `agictl` runs as watchdog, which can read files
an agent cannot, so a link is never read (`file_problem`): a link named
`notes.txt` that points at a settings file must not be indexed and handed back
through a search.
"""

from __future__ import annotations

import array
import math
import os
import re
import sqlite3
import subprocess
import time
import zipfile
from html.parser import HTMLParser
from xml.etree import ElementTree

STORE_DIR = "/var/lib/versa-agi/knowledge"
DB_NAME = "knowledge.db"

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
ABOUT_MAX_CHARS = 300
# What can be a document. One list: the reader, the refusal message, the
# `knowledge formats` command and the skill all come from it.
FORMATS = (
    (".pdf", "pdf", "PDF that has text in it. One passage per page, so a result names the page"),
    (".docx", "docx", "Word document. Split by heading and length; a result names the section"),
    (".md", "markdown", "Markdown. One passage per heading"),
    (".markdown", "markdown", "Markdown. One passage per heading"),
    (".txt", "text", "Plain text. Split by paragraph into sections of about a page"),
    (".rst", "text", "reStructuredText, read as plain text"),
    (".csv", "text", "CSV, read as plain text (rows are searchable; it is not a table to query)"),
    (".html", "html", "Web page saved as a file. Its readable text, split by length"),
    (".htm", "html", "Web page saved as a file. Its readable text, split by length"),
)
KINDS = {ending: kind for ending, kind, _ in FORMATS}
# Common files that cannot be read, and what to do about each.
NOT_SUPPORTED = {
    ".doc": "an old Word file: save it as .docx or as a PDF",
    ".xls": "a spreadsheet: save the sheet as a .csv file or as a PDF",
    ".xlsx": "a spreadsheet: save the sheet as a .csv file or as a PDF",
    ".ppt": "a presentation: save it as a PDF",
    ".pptx": "a presentation: save it as a PDF",
    ".odt": "save it as .docx or as a PDF",
    ".rtf": "save it as .docx or as a PDF",
    ".pages": "export it as a PDF",
    ".epub": "an e-book: convert it to a PDF or text",
    ".json": "data, not a document: describe it in a .md file if it should be found",
    ".zip": "an archive: unpack it and add the documents in it one by one",
}
for _ending in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".bmp", ".tif", ".tiff", ".svg"):
    NOT_SUPPORTED[_ending] = "a picture has no text to index: add the document it came from, or a text file that describes it"
for _ending in (".mp3", ".m4a", ".aac", ".wav", ".ogg", ".opus", ".flac", ".mp4", ".mov", ".mkv", ".webm"):
    NOT_SUPPORTED[_ending] = "sound and video cannot be indexed: add a written transcript"
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_DOCUMENTS = 2000
PASSAGE_CHARS = 3000          # a text section longer than this is split
DEFAULT_BUDGET_SECONDS = 90   # one tool call may run 120 s
DEFAULT_LIMIT = 8
MAX_LIMIT = 25

# Words that say nothing about what is being looked for. A question is matched
# on its other words; if it has none, every word is used.
_STOPWORDS = frozenset("""a an and are as at be by can could do does for from had has have how i if in is it its
me my of on or our should that the their them then there these they this to was we were what when where which
who why will with would you your""".split())


class KnowledgeError(Exception):
    """A problem to tell the caller in plain words."""


# ── store ────────────────────────────────────────────────────────────────────

def _hand_to_owner(path: str) -> None:
    """When root runs the command, what it makes belongs to the account that owns
    the data folder (watchdog), so the next ordinary call can still write it."""
    if os.geteuid() != 0:
        return
    try:
        parent = os.stat(os.path.dirname(os.path.abspath(path.rstrip("/"))))
        os.chown(path, parent.st_uid, parent.st_gid)
    except OSError:
        pass


def connect(store_dir: str = STORE_DIR) -> sqlite3.Connection:
    """Open the store, making the folder (700) and the tables when they are missing."""
    try:
        os.makedirs(store_dir, mode=0o700, exist_ok=True)
        _hand_to_owner(store_dir)
        path = os.path.join(store_dir, DB_NAME)
        new = not os.path.exists(path)
        conn = sqlite3.connect(path, timeout=10)
        if new:
            os.chmod(path, 0o600)
            _hand_to_owner(path)
    except (OSError, sqlite3.Error) as exc:
        raise KnowledgeError(f"The knowledge store cannot be opened ({exc}).") from exc
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS collections (
            name TEXT PRIMARY KEY,
            about TEXT NOT NULL,
            shared_with TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS documents (
            collection TEXT NOT NULL,
            label TEXT NOT NULL,
            path TEXT NOT NULL,
            kind TEXT NOT NULL,
            pages INTEGER NOT NULL,
            size INTEGER NOT NULL,
            mtime REAL NOT NULL,
            PRIMARY KEY (collection, label)
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(
            collection UNINDEXED, document UNINDEXED, page UNINDEXED,
            heading, body, tokenize='porter unicode61'
        );
        CREATE TABLE IF NOT EXISTS vectors (
            passage_id INTEGER PRIMARY KEY,
            collection TEXT NOT NULL,
            model TEXT NOT NULL,
            embedding BLOB NOT NULL
        );
        CREATE INDEX IF NOT EXISTS vectors_by_collection ON vectors (collection, model);
    """)
    return conn


# ── names, descriptions, who may use a collection ────────────────────────────

def name_error(name) -> str:
    if NAME_RE.match(str(name or "")):
        return ""
    return ("A collection name is 1 to 40 characters: lower-case letters, digits, "
            "'-' and '_', starting with a letter or a digit.")


def clean_about(about) -> str:
    """One line. Raises when it is empty or too long: it is what tells an agent
    when the collection is worth searching."""
    text = " ".join(str(about or "").split())
    if not text:
        raise KnowledgeError("Say in one line what the collection holds and when to look in it (--about).")
    if len(text) > ABOUT_MAX_CHARS:
        raise KnowledgeError(f"--about is one line of at most {ABOUT_MAX_CHARS} characters (got {len(text)}).")
    return text


def clean_share(share) -> str:
    """Who besides COA may search a collection: "" (nobody), "all", or agent names."""
    text = str(share or "").strip().lower()
    if text in ("", "none", "coa", "nobody"):
        return ""
    if text in ("all", "everyone", "*"):
        return "all"
    names = sorted({part.strip() for part in text.split(",") if part.strip()} - {"coa"})
    for name in names:
        if not re.match(r"^[a-z0-9][a-z0-9_-]{0,39}$", name):
            raise KnowledgeError("--share is 'all', 'none', or agent names separated by commas.")
    return ",".join(names)


def may_use(shared_with: str, agent: str | None) -> bool:
    """COA and the Primary User (agent None) use every collection; another agent
    only those shared with all or with it by name."""
    if agent is None or agent == "coa":
        return True
    return shared_with == "all" or agent in [part for part in shared_with.split(",") if part]


def share_text(shared_with: str) -> str:
    if not shared_with:
        return "COA only"
    return "all agents" if shared_with == "all" else "COA and " + ", ".join(shared_with.split(","))


# ── what can be a document ───────────────────────────────────────────────────

def formats() -> dict:
    """What `knowledge formats` shows: the kinds that are read, and what to do with the rest."""
    read = [{"ending": ending, "what": what} for ending, _, what in FORMATS]
    not_read = [{"ending": ending, "do": NOT_SUPPORTED[ending]} for ending in
                (".doc", ".xlsx", ".pptx", ".rtf", ".epub", ".json", ".zip", ".png", ".mp3")]
    return {"read": read, "not_read": not_read,
            "also": ["A scanned PDF with no text in it is refused: it needs a copy with text (OCR).",
                     f"One file is at most {MAX_FILE_BYTES // (1024 * 1024)} MB.",
                     "A link to a file is refused: add the file itself.",
                     "A folder is refused: name the files, so nothing is indexed by accident."]}


def supported_endings() -> str:
    seen = []
    for ending, _, _ in FORMATS:
        if ending not in seen:
            seen.append(ending)
    return ", ".join(seen)


def file_problem(path: str) -> str:
    """Why this path cannot be a document; "" when it can. Nothing is read."""
    name = os.path.basename(path.rstrip("/")) or path
    if os.path.islink(path):
        return f"{name}: a link is not read. Add the file itself."
    if os.path.isdir(path):
        return f"{name}: this is a folder. Add documents one file at a time."
    if not os.path.isfile(path):
        return f"{name}: there is no file at this path."
    ending = os.path.splitext(name)[1].lower()
    if ending not in KINDS:
        hint = NOT_SUPPORTED.get(ending)
        if hint:
            return f"{name}: this kind of file cannot be indexed ({hint}). Read: {supported_endings()}."
        return (f"{name}: this kind of file cannot be indexed. Read: {supported_endings()}. "
                "`knowledge formats` says what to do with other kinds.")
    try:
        size = os.path.getsize(path)
    except OSError as exc:
        return f"{name}: cannot be read ({exc.strerror})."
    if size == 0:
        return f"{name}: the file is empty."
    if size > MAX_FILE_BYTES:
        return f"{name}: larger than {MAX_FILE_BYTES // (1024 * 1024)} MB."
    return ""


def folder_preview(folder: str, limit: int = 60) -> dict:
    """For the refusal of a folder: which files in it could be added, and which could not.
    Links and hidden entries are left out; nothing is opened."""
    can, cannot = [], []
    root = os.path.realpath(folder)
    for current, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not os.path.islink(os.path.join(current, d)))
        for name in sorted(names):
            full = os.path.join(current, name)
            if name.startswith(".") or os.path.islink(full):
                continue
            rel = os.path.relpath(full, root)
            (can if os.path.splitext(name)[1].lower() in KINDS else cannot).append(rel)
    return {"can_be_added": can[:limit], "cannot_be_added": cannot[:limit],
            "more": max(0, len(can) - limit) + max(0, len(cannot) - limit)}


# ── reading one document ─────────────────────────────────────────────────────

def pdf_pages(path: str, pdftotext_bin: str | None = None) -> list[str]:
    """The text of each page of a PDF, in order."""
    binary = pdftotext_bin or os.environ.get("VERSA_PDFTOTEXT_BIN") or "pdftotext"
    try:
        done = subprocess.run([binary, "-layout", "-enc", "UTF-8", path, "-"],
                              capture_output=True, timeout=120)
    except FileNotFoundError as exc:
        raise KnowledgeError("pdftotext is not installed (package poppler-utils)") from exc
    except subprocess.TimeoutExpired as exc:
        raise KnowledgeError("took too long to read") from exc
    if done.returncode != 0:
        reason = (done.stderr.decode("utf-8", "replace").strip().splitlines() or ["not a readable PDF"])[0]
        raise KnowledgeError(reason[:200])
    pages = done.stdout.decode("utf-8", "replace").split("\f")
    if pages and not pages[-1].strip():
        pages = pages[:-1]
    return pages


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def docx_text(path: str) -> str:
    """The text of a Word document as Markdown-like lines (headings keep their level)."""
    try:
        with zipfile.ZipFile(path) as archive:
            root = ElementTree.fromstring(archive.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, OSError) as exc:
        raise KnowledgeError("not a readable Word document") from exc
    lines = []
    for paragraph in root.iter(_W + "p"):
        text = "".join(node.text or "" for node in paragraph.iter(_W + "t")).strip()
        if not text:
            continue
        style = paragraph.find(f"{_W}pPr/{_W}pStyle")
        value = (style.get(_W + "val") or "") if style is not None else ""
        level = re.match(r"^Heading\s*(\d)$", value, re.I)
        lines.append(("#" * int(level.group(1)) + " " + text) if level else text)
    return "\n\n".join(lines)


class _Text(HTMLParser):
    SKIP = {"script", "style", "head", "noscript", "template"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table"}

    def __init__(self):
        super().__init__()
        self.parts, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.hidden += 1
        elif tag in self.BLOCK:
            self.parts.append("\n\n" + ("#" * int(tag[1]) + " " if tag[0] == "h" and tag[1:].isdigit() else ""))

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def html_text(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    text = "".join(parser.parts)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.strip() for line in text.splitlines())).strip()


def _heading(text: str) -> str:
    for line in text.splitlines():
        line = line.strip().lstrip("#").strip()
        if line:
            return line[:120]
    return ""


def text_passages(text: str, markdown: bool = False) -> list[str]:
    """A text as passages: Markdown by heading, then anything long by paragraph."""
    sections = [text]
    if markdown:
        sections, current = [], []
        for line in text.splitlines():
            if re.match(r"^#{1,6}\s", line) and current:
                sections.append("\n".join(current))
                current = []
            current.append(line)
        sections.append("\n".join(current))
    passages: list[str] = []
    for section in sections:
        if len(section) <= PASSAGE_CHARS:
            if section.strip():
                passages.append(section)
            continue
        block = ""
        for paragraph in re.split(r"\n\s*\n", section):
            while len(paragraph) > PASSAGE_CHARS:            # one endless paragraph
                if block.strip():
                    passages.append(block)
                    block = ""
                passages.append(paragraph[:PASSAGE_CHARS])
                paragraph = paragraph[PASSAGE_CHARS:]
            if block and len(block) + len(paragraph) + 2 > PASSAGE_CHARS:
                passages.append(block)
                block = ""
            block = f"{block}\n\n{paragraph}" if block else paragraph
        if block.strip():
            passages.append(block)
    return passages


def document_passages(path: str, kind: str, pdftotext_bin: str | None = None) -> list[str]:
    """The passages of one file. Raises KnowledgeError with the reason it cannot be read."""
    if kind == "pdf":
        pages = pdf_pages(path, pdftotext_bin)
        if not any(page.strip() for page in pages):
            raise KnowledgeError("no text in it (a scanned document?)")
        return pages
    if kind == "docx":
        text, markdown = docx_text(path), True
    else:
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError as exc:
            raise KnowledgeError(f"cannot be read ({exc.strerror})") from exc
        if kind == "html":
            text = html_text(text)
        markdown = kind in ("markdown", "html")
    passages = text_passages(text, markdown=markdown)
    if not passages:
        raise KnowledgeError("no text in it")
    return passages


# ── collections ──────────────────────────────────────────────────────────────

def get(conn, name: str):
    return conn.execute("SELECT * FROM collections WHERE name=?", (name,)).fetchone()


def require(conn, name: str, agent: str | None = None):
    """The collection, for a caller who may use it. Another agent is told the same
    thing for a collection that is not shared with it as for one that does not exist."""
    row = get(conn, name)
    if row is None or not may_use(row["shared_with"], agent):
        known = ", ".join(r["name"] for r in conn.execute("SELECT name, shared_with FROM collections ORDER BY name")
                          if may_use(r["shared_with"], agent)) or "none yet"
        raise KnowledgeError(f"There is no collection named '{name}'. Collections: {known}.")
    return row


def create(conn, name: str, about: str, share="", *, now: float | None = None) -> None:
    problem = name_error(name)
    if problem:
        raise KnowledgeError(problem)
    about, share = clean_about(about), clean_share(share)
    if get(conn, name) is not None:
        raise KnowledgeError(f"A collection named '{name}' already exists. Add documents to it with "
                             f"`knowledge add {name} <file>`, or choose another name.")
    now = time.time() if now is None else now
    conn.execute("INSERT INTO collections (name, about, shared_with, created_at, updated_at) VALUES (?,?,?,?,?)",
                 (name, about, share, now, now))
    conn.commit()


def update(conn, name: str, *, about=None, share=None, now: float | None = None) -> dict:
    row = require(conn, name)
    new_about = clean_about(about) if about is not None else row["about"]
    new_share = clean_share(share) if share is not None else row["shared_with"]
    conn.execute("UPDATE collections SET about=?, shared_with=?, updated_at=? WHERE name=?",
                 (new_about, new_share, time.time() if now is None else now, name))
    conn.commit()
    return {"about": new_about, "shared_with": share_text(new_share)}


def _drop_passages(conn, name: str, label: str | None = None) -> None:
    where, params = "collection=?", [name]
    if label is not None:
        where += " AND document=?"
        params.append(label)
    conn.execute(f"DELETE FROM vectors WHERE passage_id IN (SELECT rowid FROM passages WHERE {where})", params)
    conn.execute(f"DELETE FROM passages WHERE {where}", params)


def remove(conn, name: str) -> int:
    """Forget a collection: its index only. The documents are not touched."""
    require(conn, name)
    count = conn.execute("SELECT COUNT(*) FROM documents WHERE collection=?", (name,)).fetchone()[0]
    _drop_passages(conn, name)
    conn.execute("DELETE FROM documents WHERE collection=?", (name,))
    conn.execute("DELETE FROM collections WHERE name=?", (name,))
    conn.commit()
    return count


def list_collections(conn, agent: str | None = None) -> list[dict]:
    rows = []
    for row in conn.execute("SELECT * FROM collections ORDER BY name"):
        if not may_use(row["shared_with"], agent):
            continue
        docs, pages = conn.execute("SELECT COUNT(*), COALESCE(SUM(pages), 0) FROM documents WHERE collection=?",
                                   (row["name"],)).fetchone()
        embedded = conn.execute("SELECT COUNT(*) FROM vectors WHERE collection=?", (row["name"],)).fetchone()[0]
        rows.append({"name": row["name"], "about": row["about"], "documents": docs, "passages": pages,
                     "embedded": embedded, "shared_with": share_text(row["shared_with"]),
                     "updated": time.strftime("%Y-%m-%d %H:%M", time.localtime(row["updated_at"]))})
    return rows


def documents(conn, name: str, agent: str | None = None) -> list[dict]:
    require(conn, name, agent)
    out = []
    for row in conn.execute("SELECT * FROM documents WHERE collection=? ORDER BY label", (name,)):
        embedded = conn.execute(
            "SELECT COUNT(*) FROM vectors WHERE passage_id IN "
            "(SELECT rowid FROM passages WHERE collection=? AND document=?)", (name, row["label"])).fetchone()[0]
        out.append({"document": row["label"], "kind": row["kind"], "passages": row["pages"], "embedded": embedded,
                    "indexed": time.strftime("%Y-%m-%d %H:%M", time.localtime(row["mtime"]))})
    return out


def _store_document(conn, name: str, label: str, path: str, kind: str, passages: list[str], info) -> list[int]:
    _drop_passages(conn, name, label)
    ids = []
    for number, body in enumerate(passages, 1):
        cursor = conn.execute(
            "INSERT INTO passages (collection, document, page, heading, body) VALUES (?,?,?,?,?)",
            (name, label, number, _heading(body), body))
        ids.append(cursor.lastrowid)
    conn.execute("INSERT OR REPLACE INTO documents (collection, label, path, kind, pages, size, mtime) "
                 "VALUES (?,?,?,?,?,?,?)", (name, label, path, kind, len(passages), info.st_size, info.st_mtime))
    return ids


def add_file(conn, name: str, path: str, label: str, *, pdftotext_bin: str | None = None,
             now: float | None = None) -> dict:
    """Index one file into a collection. Returns {"document", "passages", "kind"}.

    The file is named explicitly: this is the only way a document gets in.
    A file that is already there is read again and replaces what was indexed.
    """
    require(conn, name)
    problem = file_problem(path)
    if problem:
        raise KnowledgeError(problem)
    count = conn.execute("SELECT COUNT(*) FROM documents WHERE collection=? AND label != ?", (name, label)).fetchone()[0]
    if count >= MAX_DOCUMENTS:
        raise KnowledgeError(f"A collection holds at most {MAX_DOCUMENTS} documents.")
    kind = KINDS[os.path.splitext(path)[1].lower()]
    try:
        passages = document_passages(path, kind, pdftotext_bin)
    except KnowledgeError as exc:
        raise KnowledgeError(f"{os.path.basename(path)}: {exc}.") from exc
    replaced = conn.execute("SELECT 1 FROM documents WHERE collection=? AND label=?", (name, label)).fetchone()
    _store_document(conn, name, label, os.path.realpath(path), kind, passages, os.stat(path))
    conn.execute("UPDATE collections SET updated_at=? WHERE name=?", (time.time() if now is None else now, name))
    conn.commit()
    return {"document": label, "kind": kind, "passages": len(passages), "replaced": bool(replaced)}


def drop_file(conn, name: str, document: str) -> str:
    row = document_row(conn, name, document)
    _drop_passages(conn, name, row["label"])
    conn.execute("DELETE FROM documents WHERE collection=? AND label=?", (name, row["label"]))
    conn.commit()
    return row["label"]


def refresh(conn, name: str, *, budget_seconds: float = DEFAULT_BUDGET_SECONDS,
            pdftotext_bin: str | None = None, now: float | None = None) -> dict:
    """Read again the documents of a collection whose file changed (by size and date).

    Only files that were added are looked at. A file that is gone, or has
    become a link or unreadable, is reported and its index is kept until COA
    drops it: a document does not vanish from a collection by itself.
    """
    require(conn, name)
    started = time.monotonic()
    report = {"indexed": [], "unchanged": 0, "problems": [], "remaining": 0}
    for row in conn.execute("SELECT * FROM documents WHERE collection=? ORDER BY label", (name,)).fetchall():
        problem = file_problem(row["path"])
        if problem:
            report["problems"].append({"document": row["label"], "reason": problem.split(": ", 1)[-1]})
            continue
        info = os.stat(row["path"])
        if info.st_size == row["size"] and abs(info.st_mtime - row["mtime"]) < 1e-6:
            report["unchanged"] += 1
            continue
        if time.monotonic() - started > budget_seconds:
            report["remaining"] += 1
            continue
        try:
            passages = document_passages(row["path"], row["kind"], pdftotext_bin)
        except KnowledgeError as exc:
            report["problems"].append({"document": row["label"], "reason": str(exc)})
            continue
        _store_document(conn, name, row["label"], row["path"], row["kind"], passages, info)
        conn.commit()
        report["indexed"].append({"document": row["label"], "passages": len(passages)})
    conn.execute("UPDATE collections SET updated_at=? WHERE name=?", (time.time() if now is None else now, name))
    conn.commit()
    return report


# ── embeddings: storing and comparing ────────────────────────────────────────

def pack(vector) -> bytes:
    return array.array("f", vector).tobytes()


def unpack(blob: bytes) -> array.array:
    values = array.array("f")
    values.frombytes(blob)
    return values


def pending(conn, model: str, name: str | None = None, limit: int = 10_000) -> list:
    """Passages that have no vector made with ``model`` yet: (passage id, collection, text)."""
    sql = ("SELECT p.rowid AS id, p.collection AS collection, p.body AS body FROM passages p "
           "LEFT JOIN vectors v ON v.passage_id = p.rowid AND v.model = ? WHERE v.passage_id IS NULL")
    params: list = [model]
    if name:
        sql += " AND p.collection = ?"
        params.append(name)
    sql += " ORDER BY p.rowid LIMIT ?"
    params.append(limit)
    return conn.execute(sql, params).fetchall()


def store_vectors(conn, model: str, rows, vectors) -> None:
    conn.executemany("INSERT OR REPLACE INTO vectors (passage_id, collection, model, embedding) VALUES (?,?,?,?)",
                     [(row["id"], row["collection"], model, pack(vector)) for row, vector in zip(rows, vectors)])
    conn.commit()


def drop_other_models(conn, model: str) -> int:
    """Vectors made with another model cannot be compared with this one's: remove them."""
    count = conn.execute("SELECT COUNT(*) FROM vectors WHERE model != ?", (model,)).fetchone()[0]
    conn.execute("DELETE FROM vectors WHERE model != ?", (model,))
    conn.commit()
    return count


def file_state(row) -> tuple[str, str]:
    """A document's file against what was read: ("unchanged" | "changed" | "missing" | "problem", reason).

    Only the file's size and date are looked at; nothing is read.
    """
    path = row["path"]
    if not os.path.lexists(path):
        return "missing", "there is no file at this path any more"
    problem = file_problem(path)
    if problem:
        return "problem", problem.split(": ", 1)[-1]
    info = os.stat(path)
    if info.st_size == row["size"] and abs(info.st_mtime - row["mtime"]) < 1e-6:
        return "unchanged", ""
    return "changed", "the file is newer than what was read"


def _store_bytes(conn) -> tuple[str, int]:
    """The store's file (from the open connection) and its size on disk, journal files included."""
    path = conn.execute("PRAGMA database_list").fetchone()[2] or ""
    size = sum(os.path.getsize(p) for p in (path, path + "-wal", path + "-shm", path + "-journal")
               if p and os.path.exists(p))
    return path, size


def store_status(conn, model: str) -> dict:
    """Everything needed to look after the store: its size, each collection, each
    document and its file, and how much is embedded with ``model`` (agitop, KNOW-09)."""
    path, size = _store_bytes(conn)
    page_size = conn.execute("PRAGMA page_size").fetchone()[0]
    free = conn.execute("PRAGMA freelist_count").fetchone()[0] * page_size
    text_bytes = conn.execute("SELECT COALESCE(SUM(LENGTH(CAST(body AS BLOB))), 0) FROM passages").fetchone()[0]
    vector_bytes = conn.execute("SELECT COALESCE(SUM(LENGTH(embedding)), 0) FROM vectors").fetchone()[0]
    collections, states = [], {"unchanged": 0, "changed": 0, "missing": 0, "problem": 0}
    for col in conn.execute("SELECT * FROM collections ORDER BY name").fetchall():
        docs = []
        for row in conn.execute("SELECT * FROM documents WHERE collection=? ORDER BY label", (col["name"],)).fetchall():
            state, reason = file_state(row)
            states[state] += 1
            embedded = conn.execute(
                "SELECT COUNT(*) FROM vectors WHERE model=? AND passage_id IN "
                "(SELECT rowid FROM passages WHERE collection=? AND document=?)",
                (model or "", col["name"], row["label"])).fetchone()[0]
            chars = conn.execute("SELECT COALESCE(SUM(LENGTH(body)), 0) FROM passages "
                                 "WHERE collection=? AND document=?", (col["name"], row["label"])).fetchone()[0]
            docs.append({"document": row["label"], "kind": row["kind"], "passages": row["pages"],
                         "embedded": embedded, "chars": chars, "bytes": row["size"],
                         "file_dated": time.strftime("%Y-%m-%d %H:%M", time.localtime(row["mtime"])),
                         "file": state, "reason": reason, "path": row["path"]})
        passages = conn.execute("SELECT COUNT(*) FROM passages WHERE collection=?", (col["name"],)).fetchone()[0]
        embedded = conn.execute("SELECT COUNT(*) FROM vectors WHERE collection=? AND model=?",
                                (col["name"], model or "")).fetchone()[0]
        collections.append({"name": col["name"], "about": col["about"], "shared_with": share_text(col["shared_with"]),
                            "documents": len(docs), "passages": passages, "embedded": embedded,
                            "updated": time.strftime("%Y-%m-%d %H:%M", time.localtime(col["updated_at"])),
                            "files": docs})
    counts = embedding_counts(conn, model)
    # What Embed would send: the text of the passages that have no vector with this model.
    to_embed_chars = conn.execute(
        "SELECT COALESCE(SUM(LENGTH(p.body)), 0) FROM passages p LEFT JOIN vectors v "
        "ON v.passage_id = p.rowid AND v.model = ? WHERE v.passage_id IS NULL", (model,)).fetchone()[0] if model else 0
    return {"store": {"path": path, "bytes": size, "free_bytes": free, "text_bytes": text_bytes,
                      "vector_bytes": vector_bytes},
            "totals": {"collections": len(collections), "documents": sum(c["documents"] for c in collections),
                       **counts, "to_embed_chars": to_embed_chars, "files": states},
            "collections": collections}


def vacuum(conn) -> dict:
    """Give back the space left by removed collections, dropped documents and old vectors
    (SQLite VACUUM, as `agictl system vacuum` does for the system databases)."""
    before = _store_bytes(conn)[1]
    conn.commit()
    conn.execute("VACUUM")
    after = _store_bytes(conn)[1]
    return {"bytes_before": before, "bytes_after": after, "given_back": max(0, before - after)}


def embedding_counts(conn, model: str) -> dict:
    total = conn.execute("SELECT COUNT(*) FROM passages").fetchone()[0]
    done = conn.execute("SELECT COUNT(*) FROM vectors WHERE model=?", (model,)).fetchone()[0] if model else 0
    other = conn.execute("SELECT COUNT(*) FROM vectors WHERE model != ?", (model or "",)).fetchone()[0]
    return {"passages": total, "embedded": done, "to_embed": total - done, "from_another_model": other}


def _load_vec(conn) -> bool:
    """Load sqlite-vec when it is installed: the comparison then runs inside SQLite."""
    try:
        import sqlite_vec
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
        return True
    except Exception:
        return False


def nearest(conn, query_vector, model: str, names: list[str], limit: int) -> list[int]:
    """Passage ids whose vectors are closest to the question's, nearest first."""
    if not names:
        return []
    marks = ",".join("?" for _ in names)
    if _load_vec(conn):
        try:
            rows = conn.execute(
                f"SELECT passage_id FROM vectors WHERE model=? AND collection IN ({marks}) "
                "ORDER BY vec_distance_cosine(embedding, ?) LIMIT ?",
                [model, *names, pack(query_vector), limit]).fetchall()
            return [row[0] for row in rows]
        except sqlite3.Error:
            pass                                   # a vector of another length: compare in Python below
    query = list(query_vector)
    norm = math.sqrt(sum(value * value for value in query)) or 1.0
    scored = []
    for row in conn.execute(f"SELECT passage_id, embedding FROM vectors WHERE model=? AND collection IN ({marks})",
                            [model, *names]):
        values = unpack(row["embedding"])
        if len(values) != len(query):
            continue
        dot = sum(a * b for a, b in zip(query, values))
        size = math.sqrt(sum(value * value for value in values)) or 1.0
        scored.append((1.0 - dot / (norm * size), row["passage_id"]))
    scored.sort()
    return [passage for _, passage in scored[:limit]]


# ── search and reading ───────────────────────────────────────────────────────

def fts_query(question: str) -> str:
    """A question in a person's words → a full-text query that cannot be a syntax error.

    Each word is quoted and the words are alternatives: the ranking puts the
    passages that hold more of them, and rarer ones, first.
    """
    words = re.findall(r"[^\W_]+", str(question or "").lower(), re.UNICODE)
    chosen = [w for w in words if w not in _STOPWORDS and len(w) > 1] or words
    seen: list[str] = []
    for word in chosen:
        if word not in seen:
            seen.append(word)
    return " OR ".join(f'"{word}"' for word in seen[:24])


def _snippet(body: str, question: str, width: int = 260) -> str:
    """A stretch of the passage around the first of the question's words (for a match by meaning)."""
    text = " ".join(body.split())
    lower = text.lower()
    spots = [lower.find(word) for word in re.findall(r"[^\W_]+", question.lower()) if len(word) > 3]
    start = max(0, min([s for s in spots if s >= 0], default=0) - width // 4)
    return ("… " if start else "") + text[start:start + width] + (" …" if start + width < len(text) else "")


def search(conn, question: str, *, collection: str | None = None, limit: int = DEFAULT_LIMIT,
           agent: str | None = None, query_vector=None, model: str = "") -> list[dict]:
    """The passages that answer a question best, each with its collection, document and page.

    By words always. When ``query_vector`` is given (the question run through
    the embedding model), also by meaning, and the two rankings are merged:
    a passage found both ways comes first.
    """
    query = fts_query(question)
    if not query:
        raise KnowledgeError("Give the search some words.")
    if collection:
        require(conn, collection, agent)
        names = [collection]
    else:
        names = [row["name"] for row in conn.execute("SELECT name, shared_with FROM collections")
                 if may_use(row["shared_with"], agent)]
    if not names:
        return []
    try:
        limit = max(1, min(MAX_LIMIT, int(limit)))
    except (TypeError, ValueError):
        limit = DEFAULT_LIMIT
    marks = ",".join("?" for _ in names)
    depth = max(limit * 3, 20)
    by_words = conn.execute(
        "SELECT rowid AS id, collection, document, page, heading, "
        "snippet(passages, 4, '>>', '<<', ' … ', 40) AS found FROM passages "
        f"WHERE passages MATCH ? AND collection IN ({marks}) ORDER BY bm25(passages) LIMIT ?",
        [query, *names, depth]).fetchall()
    found = {row["id"]: {"collection": row["collection"], "document": row["document"], "page": int(row["page"]),
                         "heading": row["heading"], "found": " ".join(row["found"].split()), "matched": "words"}
             for row in by_words}
    score = {row["id"]: 1.0 / (60 + rank) for rank, row in enumerate(by_words)}
    if query_vector is not None and model:
        for rank, passage in enumerate(nearest(conn, query_vector, model, names, depth)):
            score[passage] = score.get(passage, 0.0) + 1.0 / (60 + rank)
            if passage in found:
                found[passage]["matched"] = "words and meaning"
                continue
            row = conn.execute("SELECT collection, document, page, heading, body FROM passages WHERE rowid=?",
                               (passage,)).fetchone()
            if row is None:
                continue
            found[passage] = {"collection": row["collection"], "document": row["document"],
                              "page": int(row["page"]), "heading": row["heading"],
                              "found": _snippet(row["body"], question), "matched": "meaning"}
    ranked = sorted(found, key=lambda passage: -score[passage])
    return [found[passage] for passage in ranked[:limit]]


def parse_pages(spec) -> tuple[int, int]:
    """"12" or "12-15" → (first, last). At most 20 pages at once."""
    match = re.match(r"^\s*(\d+)(?:\s*-\s*(\d+))?\s*$", str(spec or ""))
    if not match:
        raise KnowledgeError("Pages are a number or a range, for example 12 or 12-15.")
    first = int(match.group(1))
    last = int(match.group(2) or first)
    if first < 1 or last < first:
        raise KnowledgeError("Pages are a number or a range, for example 12 or 12-15.")
    if last - first >= 20:
        raise KnowledgeError("At most 20 pages at once.")
    return first, last


def document_row(conn, name: str, document: str, agent: str | None = None):
    """The document of a collection, by its label or by a file name that only one document has."""
    require(conn, name, agent)
    rows = conn.execute("SELECT * FROM documents WHERE collection=? ORDER BY label", (name,)).fetchall()
    exact = [r for r in rows if r["label"] == document]
    if exact:
        return exact[0]
    wanted = os.path.basename(document).lower()
    loose = [r for r in rows if os.path.basename(r["label"]).lower() == wanted
             or os.path.splitext(os.path.basename(r["label"]))[0].lower() == wanted]
    if len(loose) == 1:
        return loose[0]
    names = ", ".join(r["label"] for r in rows) or "none"
    raise KnowledgeError(f"'{document}' is not one document of '{name}'. Its documents: {names}.")


def pages(conn, name: str, document: str, spec, agent: str | None = None) -> dict:
    first, last = parse_pages(spec)
    doc = document_row(conn, name, document, agent)
    rows = conn.execute(
        "SELECT page, body FROM passages WHERE collection=? AND document=? AND CAST(page AS INTEGER) BETWEEN ? AND ? "
        "ORDER BY CAST(page AS INTEGER)", (name, doc["label"], first, last)).fetchall()
    if not rows:
        raise KnowledgeError(f"'{doc['label']}' has {doc['pages']} page(s); {spec} is not among them.")
    return {"document": doc["label"], "path": doc["path"], "kind": doc["kind"], "of": doc["pages"],
            "pages": [{"page": int(r["page"]), "text": r["body"]} for r in rows]}
