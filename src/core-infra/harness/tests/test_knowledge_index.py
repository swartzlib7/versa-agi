"""Knowledge collections: documents added one file at a time, searched by words and by meaning
(state_knowledge_search.md, KNOW-01, KNOW-03, KNOW-04)."""

import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.dirname(CORE_INFRA)
sys.path.insert(0, CORE_INFRA)

from agictl import knowledge_embed as ke  # noqa: E402
from agictl import knowledge_index as k  # noqa: E402
from harness import knowledge_block  # noqa: E402

LEAVE = ("# Leave policy\n\nEmployees accrue 15 days of paid time off each year.\n\n"
         "## Carry over\n\nUp to five unused days carry over to the next year.\n")
BILLING = "The client prefers invoices at month end.\n\nExpenses are reimbursed within 30 days of a receipt.\n"

# A stand-in for an embedding model: a text becomes counts of a few ideas, so
# two texts about the same idea in different words get close vectors.
IDEAS = (("vacation", "holiday", "paid time off", "leave", "days off"),
         ("invoice", "bill", "billing", "charge"),
         ("travel", "flight", "trip"),
         ("expense", "reimburse", "receipt"))


def fake_vector(text: str) -> list:
    lower = text.lower()
    return [float(sum(lower.count(word) for word in idea)) + 0.01 for idea in IDEAS]


def fake_embed(model, texts, *, provider="openrouter", **_):
    return [fake_vector(text) for text in texts], 7 * len(texts)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = os.path.join(self.tmp.name, "library")
        os.makedirs(self.folder)
        self.leave = self.write("leave.md", LEAVE)
        self.billing = self.write("billing.txt", BILLING)
        self.conn = k.connect(os.path.join(self.tmp.name, "store"))
        self.addCleanup(self.conn.close)

    def write(self, name, text):
        path = os.path.join(self.folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def demo(self, share=""):
        k.create(self.conn, "demo", "Made-up policies.", share)
        k.add_file(self.conn, "demo", self.leave, "leave.md")
        k.add_file(self.conn, "demo", self.billing, "billing.txt")

    def fake_pdftotext(self, pages):
        path = os.path.join(self.tmp.name, "pdftotext")
        body = "\\f".join(p.replace("\n", "\\n") for p in pages) + "\\f"
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(f"#!/bin/bash\nprintf '{body}'\n")
        os.chmod(path, 0o755)
        return path


class TestOneFileAtATime(Base):
    def test_a_named_file_becomes_a_document_and_is_searchable(self):
        k.create(self.conn, "demo", "  Made-up policies.\n Look here for leave and billing. ")
        added = k.add_file(self.conn, "demo", self.leave, "leave.md")
        self.assertEqual(added, {"document": "leave.md", "kind": "markdown", "passages": 2, "replaced": False})
        listed = k.list_collections(self.conn)[0]
        self.assertEqual((listed["documents"], listed["passages"]), (1, 2))
        self.assertEqual(listed["about"], "Made-up policies. Look here for leave and billing.")
        hit = k.search(self.conn, "How many days carry over?")[0]
        self.assertEqual((hit["collection"], hit["document"], hit["page"], hit["matched"]),
                         ("demo", "leave.md", 2, "words"))

    def test_only_what_was_named_is_in_the_collection(self):
        """Other files in the same folder are not indexed: nothing gets in by accident."""
        self.write("draft.md", "# Draft\n\nUnfinished zebra policy.\n")
        k.create(self.conn, "demo", "About.")
        k.add_file(self.conn, "demo", self.leave, "leave.md")
        self.assertEqual([d["document"] for d in k.documents(self.conn, "demo")], ["leave.md"])
        self.assertEqual(k.search(self.conn, "zebra"), [])

    def test_a_folder_is_refused_and_says_what_is_in_it(self):
        self.write("photo.png", "x")
        self.write("old.doc", "x")
        self.assertIn("this is a folder", k.file_problem(self.folder))
        preview = k.folder_preview(self.folder)
        self.assertEqual(preview["can_be_added"], ["billing.txt", "leave.md"])
        self.assertEqual(preview["cannot_be_added"], ["old.doc", "photo.png"])

    def test_a_file_that_cannot_be_indexed_is_refused_with_what_to_do(self):
        for name, part in (("deck.pptx", "save it as a PDF"), ("sheet.xlsx", ".csv file or as a PDF"),
                           ("old.doc", "save it as .docx or as a PDF"), ("photo.png", "a picture has no text"),
                           ("memo.mp3", "written transcript"), ("thing.xyz", "`knowledge formats`")):
            problem = k.file_problem(self.write(name, "x"))
            self.assertIn("cannot be indexed", problem, name)
            self.assertIn(part, problem, name)
            self.assertIn(".pdf, .docx, .md", problem, name)             # what is read is always said
        self.assertIn("the file is empty", k.file_problem(self.write("empty.txt", "")))
        self.assertIn("no file at this path", k.file_problem(os.path.join(self.folder, "missing.pdf")))
        self.assertEqual(k.file_problem(self.leave), "")
        k.create(self.conn, "demo", "About.")
        with self.assertRaises(k.KnowledgeError):
            k.add_file(self.conn, "demo", self.write("deck.pptx", "x"), "deck.pptx")
        self.assertEqual(k.documents(self.conn, "demo"), [])

    def test_formats_lists_every_kind_the_reader_takes(self):
        shown = k.formats()
        self.assertEqual({row["ending"] for row in shown["read"]}, set(k.KINDS))
        self.assertTrue(any("folder" in line.lower() for line in shown["also"]))
        self.assertTrue(any(row["ending"] == ".xlsx" for row in shown["not_read"]))

    def test_adding_a_file_again_replaces_it_and_drop_takes_one_out(self):
        self.demo()
        self.write("billing.txt", BILLING + "\nLate invoices carry a surcharge.\n")
        again = k.add_file(self.conn, "demo", self.billing, "billing.txt")
        self.assertTrue(again["replaced"])
        self.assertEqual(len(k.search(self.conn, "invoices month end", limit=25)), 1)   # not indexed twice
        self.assertEqual(k.drop_file(self.conn, "demo", "leave"), "leave.md")            # by name without ending
        self.assertEqual(k.search(self.conn, "accrue"), [])
        self.assertTrue(os.path.isfile(self.leave))                                       # the file is untouched

    def test_refresh_reads_changed_files_and_reports_a_missing_one_without_dropping_it(self):
        self.demo()
        self.assertEqual(k.refresh(self.conn, "demo")["unchanged"], 2)
        path = self.write("billing.txt", BILLING + "\nA surcharge applies.\n")
        os.utime(path, (2_000_000_000, 2_000_000_000))
        os.remove(self.leave)
        report = k.refresh(self.conn, "demo")
        self.assertEqual([d["document"] for d in report["indexed"]], ["billing.txt"])
        self.assertEqual(report["problems"], [{"document": "leave.md", "reason": "there is no file at this path."}])
        self.assertEqual(k.search(self.conn, "surcharge")[0]["document"], "billing.txt")
        self.assertEqual(k.search(self.conn, "accrue")[0]["document"], "leave.md")       # kept until COA drops it

    def test_names_descriptions_and_duplicates(self):
        for about in ("", "   ", "x" * (k.ABOUT_MAX_CHARS + 1)):
            with self.assertRaises(k.KnowledgeError):
                k.create(self.conn, "demo", about)
        for name in ("My Docs", "../x", "-a", "A", "x" * 41, ""):
            with self.assertRaises(k.KnowledgeError):
                k.create(self.conn, name, "About.")
        k.create(self.conn, "demo", "About.")
        with self.assertRaises(k.KnowledgeError) as twice:
            k.create(self.conn, "demo", "About.")
        self.assertIn("already exists", str(twice.exception))

    def test_remove_forgets_the_index_and_leaves_the_documents(self):
        self.demo()
        self.assertEqual(k.remove(self.conn, "demo"), 2)
        self.assertEqual(k.list_collections(self.conn), [])
        self.assertTrue(os.path.isfile(self.leave))

    def test_the_store_is_private(self):
        store = os.path.join(self.tmp.name, "store")
        self.assertEqual(os.stat(store).st_mode & 0o777, 0o700)
        self.assertEqual(os.stat(os.path.join(store, k.DB_NAME)).st_mode & 0o777, 0o600)


class TestLookingAfterTheStore(Base):
    """What agitop's Knowledge tab shows and does (KNOW-09)."""

    def test_status_counts_sizes_and_says_which_files_changed_or_went(self):
        self.demo(share="all")
        rows = k.pending(self.conn, "m1")
        k.store_vectors(self.conn, "m1", rows[:2], [fake_vector(r["body"]) for r in rows[:2]])
        status = k.store_status(self.conn, "m1")
        self.assertGreater(status["store"]["bytes"], 0)
        self.assertEqual(status["store"]["vector_bytes"], 2 * 4 * len(IDEAS))
        self.assertGreater(status["store"]["text_bytes"], 0)
        totals = status["totals"]
        self.assertEqual((totals["collections"], totals["documents"], totals["passages"], totals["embedded"]),
                         (1, 2, 3, 2))
        self.assertEqual(totals["files"], {"unchanged": 2, "changed": 0, "missing": 0, "problem": 0})
        col = status["collections"][0]
        self.assertEqual((col["name"], col["shared_with"], col["embedded"]), ("demo", "all agents", 2))
        self.assertEqual([d["file"] for d in col["files"]], ["unchanged", "unchanged"])
        with open(self.leave, "a", encoding="utf-8") as handle:
            handle.write("\nA new line.\n")
        os.remove(self.billing)
        files = {d["document"]: d for d in k.store_status(self.conn, "m1")["collections"][0]["files"]}
        self.assertEqual((files["leave.md"]["file"], files["billing.txt"]["file"]), ("changed", "missing"))
        self.assertEqual(k.store_status(self.conn, "other")["totals"]["embedded"], 0)

    def test_status_says_how_much_text_embed_and_re_read_would_send(self):
        self.demo()
        rows = k.pending(self.conn, "m1")
        everything = sum(len(r["body"]) for r in rows)
        status = k.store_status(self.conn, "m1")
        self.assertEqual(status["totals"]["to_embed_chars"], everything)
        self.assertEqual(sum(d["chars"] for d in status["collections"][0]["files"]), everything)
        k.store_vectors(self.conn, "m1", rows[:1], [fake_vector(rows[0]["body"])])
        self.assertEqual(k.store_status(self.conn, "m1")["totals"]["to_embed_chars"], everything - len(rows[0]["body"]))
        self.assertEqual(k.store_status(self.conn, "")["totals"]["to_embed_chars"], 0)

    def test_vacuum_gives_back_the_space_of_a_removed_collection(self):
        self.demo()
        big = self.write("big.txt", "\n\n".join(f"Paragraph {i} " + "word " * 400 for i in range(60)))
        k.add_file(self.conn, "demo", big, "big.txt")
        k.drop_file(self.conn, "demo", "big.txt")
        self.assertGreater(k.store_status(self.conn, "")["store"]["free_bytes"], 0)
        result = k.vacuum(self.conn)
        self.assertGreater(result["given_back"], 0)
        self.assertEqual(k.store_status(self.conn, "")["store"]["free_bytes"], 0)
        self.assertEqual(k.search(self.conn, "carry over")[0]["document"], "leave.md")


class TestALinkIsNeverRead(Base):
    """agictl reads as watchdog. A link must never carry it to a file the agent cannot read."""

    def test_a_linked_file_is_refused_and_its_text_is_not_found(self):
        secret = os.path.join(self.tmp.name, "secret.txt")
        with open(secret, "w", encoding="utf-8") as handle:
            handle.write("api_token = TOPSECRETVALUE\n")
        link = os.path.join(self.folder, "notes.txt")
        os.symlink(secret, link)
        self.assertIn("a link is not read", k.file_problem(link))
        k.create(self.conn, "demo", "About.")
        with self.assertRaises(k.KnowledgeError):
            k.add_file(self.conn, "demo", link, "notes.txt")
        self.assertEqual(k.search(self.conn, "TOPSECRETVALUE"), [])

    def test_a_document_that_later_becomes_a_link_is_not_read_again(self):
        self.demo()
        secret = os.path.join(self.tmp.name, "secret.txt")
        with open(secret, "w", encoding="utf-8") as handle:
            handle.write("TOPSECRETVALUE\n")
        os.remove(self.billing)
        os.symlink(secret, self.billing)
        report = k.refresh(self.conn, "demo")
        self.assertIn("a link is not read", report["problems"][0]["reason"])
        self.assertEqual(k.search(self.conn, "TOPSECRETVALUE"), [])

    def test_a_folder_preview_does_not_list_links_or_hidden_files(self):
        os.symlink("/etc/hostname", os.path.join(self.folder, "host.txt"))
        self.write(".hidden.md", "x")
        self.assertEqual(k.folder_preview(self.folder)["can_be_added"], ["billing.txt", "leave.md"])


class TestKindsOfDocument(Base):
    def test_a_pdf_is_one_passage_per_page(self):
        pdf = self.write("guide.pdf", "%PDF stand-in")
        fake = self.fake_pdftotext(["Cover page", "Parental leave is sixteen weeks.", "Index"])
        k.create(self.conn, "demo", "About.")
        added = k.add_file(self.conn, "demo", pdf, "docs/guide.pdf", pdftotext_bin=fake)
        self.assertEqual((added["kind"], added["passages"]), ("pdf", 3))
        hit = k.search(self.conn, "parental leave", collection="demo")[0]
        self.assertEqual((hit["document"], hit["page"]), ("docs/guide.pdf", 2))
        page = k.pages(self.conn, "demo", "guide", "2-3")              # by file name, without folder or ending
        self.assertEqual([p["page"] for p in page["pages"]], [2, 3])
        self.assertIn("sixteen weeks", page["pages"][0]["text"])

    def test_a_pdf_with_no_text_and_a_broken_one_are_refused_by_name(self):
        pdf = self.write("scan.pdf", "%PDF stand-in")
        k.create(self.conn, "demo", "About.")
        with self.assertRaises(k.KnowledgeError) as scanned:
            k.add_file(self.conn, "demo", pdf, "scan.pdf", pdftotext_bin=self.fake_pdftotext(["   ", ""]))
        self.assertIn("scan.pdf: no text in it (a scanned document?)", str(scanned.exception))
        with self.assertRaises(k.KnowledgeError) as missing_tool:
            k.add_file(self.conn, "demo", pdf, "scan.pdf", pdftotext_bin=os.path.join(self.tmp.name, "nope"))
        self.assertIn("poppler-utils", str(missing_tool.exception))
        self.assertEqual(k.documents(self.conn, "demo"), [])

    @unittest.skipUnless(shutil.which("pdftotext"), "pdftotext is not installed here")
    def test_a_real_pdf_through_the_real_pdftotext(self):
        def pdf(lines_per_page):
            objects, kids = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
                             b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"], []
            for text in lines_per_page:
                stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
                objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
                objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                               b"/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % len(objects))
                kids.append(len(objects))
            objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
                b" ".join(b"%d 0 R" % kid for kid in kids), len(kids))
            out, offsets = b"%PDF-1.4\n", []
            for number, body in enumerate(objects, 1):
                offsets.append(len(out))
                out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
            xref = len(out)
            out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
            out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
            return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)

        path = os.path.join(self.folder, "handbook.pdf")
        with open(path, "wb") as handle:
            handle.write(pdf(["Welcome to the handbook", "Sabbatical leave is granted after seven years"]))
        k.create(self.conn, "demo", "About.")
        self.assertEqual(k.add_file(self.conn, "demo", path, "handbook.pdf")["passages"], 2)
        hit = k.search(self.conn, "sabbatical")[0]
        self.assertEqual((hit["document"], hit["page"]), ("handbook.pdf", 2))

    def test_a_word_document(self):
        path = os.path.join(self.folder, "terms.docx")
        w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        xml = (f'<?xml version="1.0"?><w:document xmlns:w="{w}"><w:body>'
               '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Payment terms</w:t></w:r></w:p>'
               '<w:p><w:r><w:t>Invoices are due </w:t></w:r><w:r><w:t>within thirty days.</w:t></w:r></w:p>'
               '<w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr><w:r><w:t>Late fees</w:t></w:r></w:p>'
               '<w:p><w:r><w:t>A surcharge of two percent applies.</w:t></w:r></w:p></w:body></w:document>')
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("word/document.xml", xml)
        k.create(self.conn, "demo", "About.")
        self.assertEqual(k.add_file(self.conn, "demo", path, "terms.docx")["passages"], 2)   # one per heading
        hit = k.search(self.conn, "surcharge")[0]
        self.assertEqual((hit["document"], hit["heading"]), ("terms.docx", "Late fees"))
        self.assertIn("within thirty days", k.pages(self.conn, "demo", "terms", "1")["pages"][0]["text"])
        broken = self.write("broken.docx", "not a zip")
        with self.assertRaises(k.KnowledgeError) as bad:
            k.add_file(self.conn, "demo", broken, "broken.docx")
        self.assertIn("not a readable Word document", str(bad.exception))

    def test_a_saved_web_page_is_read_as_its_text(self):
        path = self.write("page.html", "<html><head><title>T</title><style>.x{color:red}</style>"
                                       "<script>var secretscript = 1;</script></head><body><h1>Returns</h1>"
                                       "<p>Goods can be returned within <b>fourteen</b> days.</p></body></html>")
        k.create(self.conn, "demo", "About.")
        k.add_file(self.conn, "demo", path, "page.html")
        self.assertEqual(k.search(self.conn, "returned fourteen days")[0]["document"], "page.html")
        self.assertEqual(k.search(self.conn, "secretscript"), [])
        self.assertEqual(k.search(self.conn, "color"), [])

    def test_a_long_text_is_split_into_passages(self):
        long_text = "\n\n".join(f"Paragraph {n} " + "word " * 200 for n in range(12))
        passages = k.text_passages(long_text)
        self.assertGreater(len(passages), 3)
        self.assertTrue(all(len(p) <= k.PASSAGE_CHARS + 2 for p in passages))
        self.assertEqual(len(k.text_passages("x" * (k.PASSAGE_CHARS * 2 + 10))), 3)


class TestWhoMayUseACollection(Base):
    def test_coa_shares_and_other_agents_see_only_what_is_shared_with_them(self):
        self.demo()                                                     # not shared
        k.create(self.conn, "open", "For everyone.", "all")
        k.add_file(self.conn, "open", self.write("travel.md", "# Travel\n\nBook flights through the agency.\n"), "travel.md")
        k.create(self.conn, "two", "For two agents.", "Clerk, web-dev")
        self.assertEqual([c["name"] for c in k.list_collections(self.conn)], ["demo", "open", "two"])          # PU
        self.assertEqual([c["name"] for c in k.list_collections(self.conn, "coa")], ["demo", "open", "two"])
        self.assertEqual([c["name"] for c in k.list_collections(self.conn, "clerk")], ["open", "two"])
        self.assertEqual([c["name"] for c in k.list_collections(self.conn, "outreach")], ["open"])
        self.assertEqual(k.search(self.conn, "invoices", agent="outreach"), [])       # demo is not theirs
        self.assertEqual(k.search(self.conn, "flights", agent="outreach")[0]["collection"], "open")
        for call in (lambda: k.search(self.conn, "invoices", collection="demo", agent="outreach"),
                     lambda: k.pages(self.conn, "demo", "billing", "1", agent="outreach"),
                     lambda: k.documents(self.conn, "demo", agent="outreach")):
            with self.assertRaises(k.KnowledgeError) as refused:
                call()
            # The same words as for a collection that does not exist, and no hint that it does.
            self.assertIn("There is no collection named 'demo'. Collections: open.", str(refused.exception))

    def test_share_values(self):
        self.assertEqual(k.clean_share("none"), "")
        self.assertEqual(k.clean_share("ALL"), "all")
        self.assertEqual(k.clean_share(" web-dev , clerk, coa "), "clerk,web-dev")
        with self.assertRaises(k.KnowledgeError):
            k.clean_share("clerk; rm -rf")
        self.demo()
        self.assertEqual(k.update(self.conn, "demo", share="all")["shared_with"], "all agents")
        self.assertEqual(k.update(self.conn, "demo", about="New line.")["about"], "New line.")
        self.assertEqual(k.list_collections(self.conn, "clerk")[0]["name"], "demo")


class TestSearchByMeaning(Base):
    def embed_all(self):
        return ke.embed_pending(self.conn, k, "test/model", embed_fn=fake_embed)

    def test_the_same_idea_in_other_words_is_found_once_vectors_exist(self):
        self.demo()
        self.assertEqual(k.search(self.conn, "vacation"), [])                       # by words: nothing
        report = self.embed_all()
        self.assertEqual((report["embedded"], report["remaining"], report["tokens"]), (3, 0, 21))
        hit = k.search(self.conn, "vacation", query_vector=fake_vector("vacation"), model="test/model")[0]
        self.assertEqual((hit["document"], hit["matched"]), ("leave.md", "meaning"))
        self.assertTrue(hit["found"])

    def test_a_passage_found_both_ways_comes_first(self):
        self.demo()
        self.embed_all()
        question = "when are invoices sent"
        hits = k.search(self.conn, question, query_vector=fake_vector(question), model="test/model")
        self.assertEqual((hits[0]["document"], hits[0]["matched"]), ("billing.txt", "words and meaning"))

    def test_only_missing_vectors_are_made_and_a_new_document_gets_its_own(self):
        self.demo()
        self.embed_all()
        self.assertEqual(self.embed_all()["embedded"], 0)
        k.add_file(self.conn, "demo", self.write("travel.md", "# Travel\n\nBook a flight early.\n"), "travel.md")
        self.assertEqual(self.embed_all()["embedded"], 1)
        self.assertEqual(k.embedding_counts(self.conn, "test/model"),
                         {"passages": 4, "embedded": 4, "to_embed": 0, "from_another_model": 0})
        self.assertEqual([d["embedded"] for d in k.documents(self.conn, "demo")], [1, 2, 1])

    def test_a_document_that_is_replaced_or_dropped_takes_its_vectors_with_it(self):
        self.demo()
        self.embed_all()
        k.add_file(self.conn, "demo", self.billing, "billing.txt")                  # read again
        self.assertEqual(k.embedding_counts(self.conn, "test/model")["to_embed"], 1)
        k.drop_file(self.conn, "demo", "leave.md")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM vectors").fetchone()[0], 0)

    def test_changing_the_model_removes_the_old_vectors(self):
        self.demo()
        self.embed_all()
        report = ke.embed_pending(self.conn, k, "other/model", embed_fn=fake_embed)
        self.assertEqual((report["removed_from_another_model"], report["embedded"]), (3, 3))
        self.assertEqual(self.conn.execute("SELECT DISTINCT model FROM vectors").fetchall()[0][0], "other/model")

    def test_running_out_of_time_says_what_is_left(self):
        self.demo()
        report = ke.embed_pending(self.conn, k, "test/model", embed_fn=fake_embed, budget_seconds=-1)
        self.assertEqual((report["embedded"], report["remaining"]), (0, 3))

    def test_meaning_search_respects_sharing(self):
        self.demo()
        self.embed_all()
        self.assertEqual(k.search(self.conn, "vacation", agent="clerk",
                                  query_vector=fake_vector("vacation"), model="test/model"), [])

    def test_the_comparison_gives_the_same_answer_with_and_without_the_extension(self):
        self.demo()
        self.embed_all()
        with_extension = k.nearest(self.conn, fake_vector("vacation"), "test/model", ["demo"], 3)
        original = k._load_vec
        k._load_vec = lambda conn: False
        try:
            in_python = k.nearest(self.conn, fake_vector("vacation"), "test/model", ["demo"], 3)
        finally:
            k._load_vec = original
        self.assertEqual(with_extension, in_python)
        self.assertEqual(len(in_python), 3)


class TestEmbeddingClient(unittest.TestCase):
    def test_a_request_and_its_answer(self):
        seen = {}

        def post(url, key, payload, timeout):
            seen.update(url=url, key=key, payload=payload)
            return {"data": [{"index": 1, "embedding": [0.0, 1.0]}, {"index": 0, "embedding": [1.0, 0.0]}],
                    "usage": {"total_tokens": 11}}

        vectors, tokens = ke.embed("mongodb/voyage-4-lite", ["first", "second"], key="KEY", post=post)
        self.assertEqual((vectors, tokens), ([[1.0, 0.0], [0.0, 1.0]], 11))      # put back in the order asked
        self.assertEqual(seen["url"], "https://openrouter.ai/api/v1/embeddings")
        self.assertEqual(seen["payload"], {"model": "mongodb/voyage-4-lite", "input": ["first", "second"]})

    def test_problems_are_said_in_plain_words_and_never_show_the_key(self):
        import io
        import urllib.error

        def failing(code, body=b'{"error": {"message": "nope"}}'):
            def post(url, key, payload, timeout):
                raise urllib.error.HTTPError(url, code, "x", {}, io.BytesIO(body))
            return post

        for code, part in ((401, "refused the API key"), (402, "no credit left"), (404, "no embedding model named"),
                           (429, "limiting requests"), (500, "answered 500")):
            with self.assertRaises(ke.EmbedError) as problem:
                ke.embed("m", ["x"], key="SECRETKEY123", post=failing(code))
            self.assertIn(part, str(problem.exception))
            self.assertNotIn("SECRETKEY123", str(problem.exception))
        policy = (b'{"error": {"message": "0 endpoints out of 1 requested are available matching your guardrail '
                  b'restrictions and data policy. ZDR violation (account settings): 1 endpoint excluded"}}')
        with self.assertRaises(ke.EmbedError) as blocked:
            ke.embed("mongodb/voyage-4-lite", ["x"], key="K", post=failing(404, policy))
        self.assertIn("privacy settings do not allow 'mongodb/voyage-4-lite'", str(blocked.exception))
        self.assertNotIn("has no embedding model named", str(blocked.exception))      # the model exists
        with self.assertRaises(ke.EmbedError) as no_key:
            ke.embed("m", ["x"], key="", post=failing(500))
        self.assertIn("There is no API key for openrouter", str(no_key.exception))
        with self.assertRaises(ke.EmbedError) as wrong_count:
            ke.embed("m", ["x", "y"], key="K", post=lambda *a: {"data": [{"index": 0, "embedding": [1.0]}]})
        self.assertIn("1 vectors for 2 texts", str(wrong_count.exception))
        with self.assertRaises(ke.EmbedError):
            ke.embed("m", ["x"], key="K", provider="elsewhere", post=lambda *a: {})

    def test_the_model_list_puts_the_shipped_one_first_then_open_weights_then_the_cheapest(self):
        listing = {"data": [
            {"id": "openai/text-embedding-3-large", "name": "Large", "context_length": 8192, "hugging_face_id": "",
             "pricing": {"prompt": "0.00000013"}, "architecture": {"input_modalities": ["text"]}},
            {"id": "cheap/model", "name": "Cheap", "context_length": 512, "pricing": {"prompt": "0.000000005"},
             "architecture": {"input_modalities": ["text", "image"]}},
            {"id": "baai/bge-m3", "name": "BGE", "context_length": 8192, "pricing": {"prompt": "0.00000001"},
             "hugging_face_id": "BAAI/bge-m3"},
            {"id": ke.SHIPPED_MODEL, "name": "Qwen", "context_length": 40960, "pricing": {"prompt": "0.00000001"},
             "hugging_face_id": "Qwen/Qwen3-Embedding-8B", "is_open_weight": True},
            {"name": "no id"}]}
        models = ke.available_models(get=lambda url, timeout: listing)
        self.assertEqual([m["model"] for m in models],
                         [ke.SHIPPED_MODEL, "baai/bge-m3", "cheap/model", "openai/text-embedding-3-large"])
        self.assertTrue(models[0]["shipped"])
        self.assertEqual((models[0]["open_weights"], models[0]["weights"]), (True, "Qwen/Qwen3-Embedding-8B"))
        self.assertEqual((models[1]["open_weights"], models[1]["weights"]), (True, "BAAI/bge-m3"))
        self.assertEqual((models[2]["usd_per_million_tokens"], models[2]["takes_images"]), (0.005, True))
        self.assertEqual((models[3]["open_weights"], models[3]["weights"]), (False, ""))
        self.assertEqual(models[3]["longest_passage_tokens"], 8192)
        with self.assertRaises(ke.EmbedError):
            ke.available_models("elsewhere", get=lambda url, timeout: listing)

    def test_the_shipped_model_is_qwen_and_the_stock_setting_names_it_but_stays_off(self):
        import configparser
        self.assertEqual(ke.SHIPPED_MODEL, "qwen/qwen3-embedding-8b")
        with open(os.path.join(SRC, "setup.ini.stock"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("qwen/qwen3-embedding-8b", text[text.index("[knowledge]"):])
        ini = configparser.ConfigParser()
        ini.read(os.path.join(SRC, "setup.ini.stock"))
        self.assertEqual(ini.get("knowledge", "embedding_model"), "")    # off until someone turns it on

    def test_a_very_long_passage_is_cut_before_it_is_sent(self):
        sent = {}

        def post(url, key, payload, timeout):
            sent["length"] = len(payload["input"][0])
            return {"data": [{"index": 0, "embedding": [1.0]}]}

        ke.embed("m", ["x" * (ke.MAX_TEXT_CHARS + 500)], key="K", post=post)
        self.assertEqual(sent["length"], ke.MAX_TEXT_CHARS)


class TestSearchWords(Base):
    def test_a_question_in_plain_words_can_never_be_a_syntax_error(self):
        self.demo()
        for question in ('what "is" the (policy) on AND/OR NEAR* leave?', "invoices: month-end!", "c++ & c#",
                         "NOT", "a - b", "días de vacaciones", "*", "leave^2"):
            try:
                k.search(self.conn, question)
            except k.KnowledgeError:
                pass
        self.assertEqual(k.fts_query("What is the policy on leave?"), '"policy" OR "leave"')
        with self.assertRaises(k.KnowledgeError):
            k.search(self.conn, "?!")

    def test_word_forms_match(self):
        self.demo()
        self.assertEqual(k.search(self.conn, "invoice")[0]["document"], "billing.txt")

    def test_pages_are_a_number_or_a_short_range(self):
        self.assertEqual(k.parse_pages(" 3 - 5 "), (3, 5))
        for bad in ("", "x", "0", "5-3", "1-30", "1,2"):
            with self.assertRaises(k.KnowledgeError):
                k.parse_pages(bad)


class TestPromptBlock(unittest.TestCase):
    ANSWER = json.dumps({"success": True, "count": 1, "collections": [
        {"name": "policies", "about": "Employee policies. Look here for any policy question.",
         "documents": 4, "passages": 205}]})

    def test_each_collection_is_one_line_with_what_it_is_for(self):
        text = knowledge_block.block(knowledge_block.collections_from(self.ANSWER))
        self.assertIn("## KNOWLEDGE COLLECTIONS", text)
        self.assertIn("- **policies** — Employee policies. Look here for any policy question. "
                      "(4 documents, 205 pages or sections)", text)
        self.assertIn("agictl_knowledge", text)

    def test_no_collection_adds_nothing_and_a_bad_answer_is_not_an_error(self):
        self.assertEqual(knowledge_block.block([]), "")
        for answer in ("", "ERROR: Command timed out", '{"success": false, "error": "x"}', "[1, 2]", '{"success": true}'):
            self.assertEqual(knowledge_block.collections_from(answer), [])


class TestWiring(unittest.TestCase):
    def _read(self, *parts):
        with open(os.path.join(*parts), encoding="utf-8") as handle:
            return handle.read()

    def test_the_store_is_made_for_watchdog_and_audited(self):
        self.assertIn('chown -R "${WATCHDOG_USER}:${WATCHDOG_USER}" /var/lib/versa-agi/knowledge && chmod 700',
                      self._read(SRC, "setup.sh"))
        self.assertIn('"/var/lib/versa-agi/knowledge"      "${WD_USER}:${WD_USER}"  "700"',
                      self._read(SRC, "audit_permissions.sh"))

    def test_coa_manages_and_every_agent_searches(self):
        cli = self._read(CORE_INFRA, "agictl", "cli.py")
        group = cli[cli.index('@knowledge.command("formats")'):cli.index("def browser():")]
        manage = ("create", "add", "drop", "refresh", "update", "remove", "embed")
        for command in manage:
            start = group.index(f'@knowledge.command("{command}")')
            body = group[start:group.index("\n@knowledge", start + 10)]
            self.assertIn("_knowledge_open(manage=True)", body, command)
        for command in ("status", "models", "set", "off"):
            start = group.index(f'@knowledge_embedding.command("{command}")')
            self.assertIn("_knowledge_open(manage=True)", group[start:start + 1400], command)
        for command in ("list", "files", "search", "page", "formats"):
            start = group.index(f'@knowledge.command("{command}")')
            body = group[start:group.index("\n@knowledge", start + 10)]
            self.assertIn("_knowledge_open()", body, command)
        # Who is asking comes from the account sudo recorded, not from a variable a caller could set.
        caller = cli[cli.index("def _knowledge_caller():"):cli.index("def _knowledge_open(")]
        self.assertIn('os.environ.get("AGICTL_AGENT_USER")', caller)
        self.assertNotIn("AGICTL_CONFIG", caller)
        self.assertNotIn("VERSA_AGENT_NAME", caller)
        harness = self._read(CORE_INFRA, "harness", "agent_harness.py")
        self.assertIn("_KNOWLEDGE_ON = _is_knowledge_enabled()\nif _KNOWLEDGE_ON:\n    ALL_TOOLS.append(agictl_knowledge)", harness)

    def test_stock_settings_and_shipped_tools(self):
        import configparser
        ini = configparser.ConfigParser()
        ini.read(os.path.join(SRC, "setup.ini.stock"))
        self.assertEqual(ini.get("knowledge", "enabled"), "true")
        self.assertEqual(ini.get("knowledge", "embedding_model"), "")           # nothing leaves the machine by default
        self.assertEqual(ini.get("knowledge", "embedding_provider"), "openrouter")
        tools = configparser.ConfigParser()
        tools.read(os.path.join(CORE_INFRA, "config", "shipped_tools.ini"))
        self.assertTrue(tools.get("apt", "poppler-utils"))
        self.assertTrue(tools.get("python.agictl", "sqlite-vec"))
        setup = self._read(SRC, "setup.sh")
        self.assertIn("apt-get install -y -qq poppler-utils", setup)
        self.assertIn('REQUIRED_PKGS="click rich textual psutil Pillow sqlite-vec"', setup)

    def test_the_skill_names_every_kind_of_document(self):
        skill = self._read(CORE_INFRA, "skills", "knowledge_search.md")
        for ending in k.KINDS:
            self.assertIn(f"`{ending}`", skill, ending)


try:
    import click  # noqa: F401
    HAVE_CLICK = True
except ImportError:
    HAVE_CLICK = False


@unittest.skipUnless(HAVE_CLICK, "click is not installed in this interpreter; the agictl interpreter runs this")
class TestCommands(Base):
    """The `agictl knowledge` commands, with the store and COA's workspace pointed at a temp folder."""

    def setUp(self):
        super().setUp()
        from unittest import mock
        from click.testing import CliRunner
        sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))
        import agictl.cli as cli
        self.cli = cli
        self.runner = CliRunner()
        store = os.path.join(self.tmp.name, "store")
        real_connect = k.connect
        self.model = ""
        self.written = {}
        self.fail_embed = None

        def embed(model, texts, *, provider="openrouter", **_):
            if self.fail_embed:
                raise ke.EmbedError(self.fail_embed)
            return fake_embed(model, texts)

        def write_setting(section, key, value):
            self.written[(section, key)] = value
            if key == "embedding_model":
                self.model = value
            return True, ""

        for patcher in (
            mock.patch.object(k, "connect", lambda store_dir=store: real_connect(store)),
            mock.patch.object(cli, "_knowledge_workspace_root", lambda: os.path.realpath(self.tmp.name)),
            mock.patch.object(cli, "_exec_env_root", lambda: self.tmp.name),
            mock.patch.object(cli, "_knowledge_enabled", lambda: self.enabled),
            mock.patch.object(cli, "_knowledge_model", lambda: ("openrouter", self.model)),
            mock.patch.object(cli, "_knowledge_caller", lambda: self.caller),
            mock.patch.object(cli, "_write_setup_ini_value", write_setting),
            mock.patch.object(ke, "embed", embed),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        # embed_pending and question_vector took `embed` as a default argument: point those at the stand-in too.
        for fn in (ke.embed_pending, ke.question_vector):
            saved = dict(fn.__kwdefaults__)
            fn.__kwdefaults__["embed_fn"] = embed
            self.addCleanup(lambda f=fn, s=saved: f.__kwdefaults__.update(s))
        self.enabled = True
        self.caller = "coa"

    def run_cmd(self, *args, user="coa"):
        res = self.runner.invoke(self.cli.cli, ["knowledge", *args], env={"AGICTL_AGENT_USER": user})
        self.assertTrue(res.output.strip().startswith("{"), res.output + repr(res.exception))
        return res.exit_code, json.loads(res.output)

    def test_create_add_by_file_search_page_files_drop_remove(self):
        code, out = self.run_cmd("create", "demo", "--about", "Made-up policies.")
        self.assertEqual((code, out["shared_with"]), (0, "COA only"))
        self.write("old.doc", "x")
        code, out = self.run_cmd("add", "demo", "library/leave.md", "library/billing.txt", "library/old.doc")
        self.assertEqual(code, 0)
        self.assertEqual([a["document"] for a in out["added"]], ["library/leave.md", "library/billing.txt"])
        self.assertEqual(out["refused"][0]["file"], "library/old.doc")
        self.assertIn("save it as .docx or as a PDF", out["refused"][0]["reason"])
        self.assertIn("off (search is by words)", out["embedding"])
        code, out = self.run_cmd("search", "days carry over", "--collection", "demo")
        self.assertEqual((out["results"][0]["document"], out["searched"]), ("library/leave.md", "by words"))
        code, out = self.run_cmd("page", "demo", "leave", "1-2")
        self.assertIn("=== library/leave.md · section 2 of 2 ===", out["content"])
        code, out = self.run_cmd("files", "demo")
        self.assertEqual(out["count"], 2)
        code, out = self.run_cmd("drop", "demo", "billing")
        self.assertEqual(out["dropped"], "library/billing.txt")
        code, out = self.run_cmd("remove", "demo")
        self.assertEqual((out["removed"], out["documents"]), (True, 1))

    def test_a_folder_is_refused_with_what_is_in_it_and_nothing_is_indexed(self):
        self.run_cmd("create", "demo", "--about", "About.")
        self.write("photo.png", "x")
        code, out = self.run_cmd("add", "demo", "library")
        self.assertEqual((code, out["success"]), (1, False))
        self.assertIn("this is a folder", out["refused"][0]["reason"])
        self.assertEqual(out["folders"]["library"]["can_be_added"], ["billing.txt", "leave.md"])
        self.assertEqual(out["folders"]["library"]["cannot_be_added"], ["photo.png"])
        code, out = self.run_cmd("files", "demo")
        self.assertEqual(out["count"], 0)

    def test_a_file_outside_the_workspace_or_through_a_link_is_refused(self):
        self.run_cmd("create", "demo", "--about", "About.")
        outside = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outside, True)
        with open(os.path.join(outside, "x.txt"), "w", encoding="utf-8") as handle:
            handle.write("outside words TOPSECRETVALUE")
        os.symlink(outside, os.path.join(self.tmp.name, "via-link"))
        os.symlink(os.path.join(outside, "x.txt"), os.path.join(self.folder, "linked.txt"))
        for given in (os.path.join(outside, "x.txt"), "/etc/hostname", "via-link/x.txt",
                      "library/../../" + os.path.basename(outside) + "/x.txt", "library/linked.txt"):
            code, out = self.run_cmd("add", "demo", given)
            self.assertEqual((code, out["success"]), (1, False), given)
            reason = out["refused"][0]["reason"]
            self.assertTrue("inside your own workspace" in reason or "a link is not read" in reason, reason)
        code, out = self.run_cmd("search", "TOPSECRETVALUE")
        self.assertEqual(out["count"], 0)

    def test_coa_sets_the_model_embeds_and_search_uses_meaning(self):
        self.run_cmd("create", "demo", "--about", "About.")
        self.run_cmd("add", "demo", "library/leave.md", "library/billing.txt")
        code, out = self.run_cmd("embedding", "status")
        self.assertEqual((out["embedding_model"], out["search"], out["to_embed"]), (None, "by words", 3))
        code, out = self.run_cmd("embedding", "set", "mongodb/voyage-4-lite")
        self.assertEqual((code, out["embedding_model"], out["vector_length"]), (0, "mongodb/voyage-4-lite", 4))
        self.assertEqual(self.written[("knowledge", "embedding_model")], "mongodb/voyage-4-lite")
        code, out = self.run_cmd("embed")
        self.assertEqual((code, out["embedded"], out["counts"]["to_embed"]), (0, 3, 0))
        code, out = self.run_cmd("search", "vacation")
        self.assertEqual((out["searched"], out["results"][0]["document"], out["results"][0]["matched"]),
                         ("by words and by meaning", "library/leave.md", "meaning"))
        # A document added now is embedded at once.
        self.write("travel.md", "# Travel\n\nBook a flight early.\n")
        code, out = self.run_cmd("add", "demo", "library/travel.md")
        self.assertEqual((out["embedded"], out["embedding_model"]), (1, "mongodb/voyage-4-lite"))
        code, out = self.run_cmd("embedding", "off")
        self.assertEqual((self.model, out["search"]), ("", "by words"))
        # With no name, `set` chooses the shipped model; any other can still be named.
        code, out = self.run_cmd("embedding", "set")
        self.assertEqual((code, out["embedding_model"], out["shipped"]), (0, ke.SHIPPED_MODEL, True))
        code, out = self.run_cmd("embedding", "set", "openai/text-embedding-3-small")
        self.assertEqual((code, out["embedding_model"], out["shipped"]), (0, "openai/text-embedding-3-small", False))
        code, out = self.run_cmd("embedding", "status")
        self.assertEqual(out["shipped_model"], ke.SHIPPED_MODEL)

    def test_a_provider_problem_never_loses_the_keyword_index(self):
        self.run_cmd("create", "demo", "--about", "About.")
        self.fail_embed = "The openrouter account has no credit left (402)."
        code, out = self.run_cmd("embedding", "set", "mongodb/voyage-4-lite")
        self.assertEqual(code, 1)
        self.assertIn("The model was not set", out["error"])
        self.assertNotIn(("knowledge", "embedding_model"), self.written)
        self.model = "mongodb/voyage-4-lite"                        # set earlier; the provider fails now
        code, out = self.run_cmd("add", "demo", "library/leave.md")
        self.assertEqual(code, 0)
        self.assertIn("not done: The openrouter account has no credit left", out["embedding"])
        code, out = self.run_cmd("search", "carry over")
        self.assertEqual(out["results"][0]["document"], "library/leave.md")

    def test_another_agent_searches_what_is_shared_and_manages_nothing(self):
        self.run_cmd("create", "demo", "--about", "About.", "--share", "clerk")
        self.run_cmd("add", "demo", "library/leave.md")
        self.caller = "clerk"
        code, out = self.run_cmd("search", "carry over", user="agi-clerk")
        self.assertEqual((code, out["count"]), (0, 1))
        code, out = self.run_cmd("page", "demo", "leave", "1", user="agi-clerk")
        self.assertEqual(code, 0)
        code, out = self.run_cmd("formats", user="agi-clerk")
        self.assertEqual(code, 0)
        for args in (("create", "x", "--about", "A."), ("add", "demo", "library/billing.txt"), ("drop", "demo", "leave"),
                     ("refresh", "demo"), ("update", "demo", "--share", "all"), ("remove", "demo"), ("embed",),
                     ("embedding", "status"), ("embedding", "set", "m"), ("embedding", "set"), ("embedding", "off"),
                     ("embedding", "models"), ("status",), ("vacuum",)):
            code, out = self.run_cmd(*args, user="agi-clerk")
            self.assertEqual((code, out["success"]), (1, False), args)
            self.assertIn("Permission denied", out["error"], args)
        self.caller = "outreach"
        code, out = self.run_cmd("list", user="agi-outreach")
        self.assertEqual(out["collections"], [])
        code, out = self.run_cmd("search", "carry over", "--collection", "demo", user="agi-outreach")
        self.assertEqual(code, 1)
        self.assertIn("There is no collection named 'demo'", out["error"])

    def test_status_and_vacuum_for_the_primary_user(self):
        self.caller = None
        self.run_cmd("create", "demo", "--about", "About.", user="")
        self.run_cmd("add", "demo", "library/leave.md", user="")
        code, out = self.run_cmd("status", user="")
        self.assertEqual(code, 0)
        self.assertEqual((out["totals"]["documents"], out["collections"][0]["files"][0]["file"]), (1, "unchanged"))
        self.assertEqual(out["embedding"]["shipped_model"], ke.SHIPPED_MODEL)
        self.assertIsNone(out["embedding"]["model"])
        self.run_cmd("remove", "demo", user="")
        code, out = self.run_cmd("vacuum", user="")
        self.assertEqual(code, 0)
        self.assertIn("given_back", out)

    def test_switched_off_in_the_settings(self):
        self.enabled = False
        code, out = self.run_cmd("list")
        self.assertEqual(code, 1)
        self.assertIn("switched off", out["error"])


if __name__ == "__main__":
    unittest.main()
