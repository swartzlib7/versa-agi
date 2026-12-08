"""agitop → Settings → Knowledge: the knowledge store at a glance, its upkeep, and
the embedding model (state_knowledge_search.md KNOW-09).

Everything goes through `agictl knowledge` as watchdog, like every other page that
shows one of watchdog's stores: agitop never opens knowledge.db itself. agitop runs
as root, so these calls count as the Primary User's.
"""

import json
import subprocess
import os
import sys
_CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _CORE_INFRA not in sys.path:
    sys.path.insert(0, _CORE_INFRA)
import system_accounts  # noqa: E402

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Select, Static

AGICTL = system_accounts.agictl_as_watchdog()
ACCENT = "#e879f9"
EMBED_ROUNDS = 20  # one `knowledge embed` works for at most 80 s

FILE_MARK = {
    "unchanged": "[green]✓ unchanged[/]",
    "changed": "[yellow]⚠ changed[/]",
    "missing": "[red]✗ missing[/]",
    "problem": "[red]✗ cannot be read[/]",
}


def run_agictl(*args: str, timeout: int = 60) -> dict:
    """`agictl knowledge <args>` as watchdog → its JSON answer (success False on any failure)."""
    try:
        proc = subprocess.run(AGICTL + ["knowledge", *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "agictl did not answer in time."}
    except Exception as exc:  # noqa: BLE001 — shown to the person as it is
        return {"success": False, "error": str(exc)}
    for line in reversed((proc.stdout or "").strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                break
    return {"success": False, "error": (proc.stderr or "").strip()[-300:] or f"agictl ended with {proc.returncode}."}


def human_bytes(n) -> str:
    n = float(n or 0)
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{int(n)} bytes" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def summary_text(status: dict) -> str:
    store, totals = status.get("store", {}), status.get("totals", {})
    files = totals.get("files", {})
    free = store.get("free_bytes", 0)
    lines = [
        f"[bold]Store[/] {human_bytes(store.get('bytes'))}  "
        f"[dim](text {human_bytes(store.get('text_bytes'))} · embeddings {human_bytes(store.get('vector_bytes'))})[/]"
        + (f" · [yellow]{human_bytes(free)} can be given back[/]" if free else ""),
        f"[bold]Collections[/] {totals.get('collections', 0)} · [bold]documents[/] {totals.get('documents', 0)} · "
        f"[bold]passages[/] {totals.get('passages', 0)} · [bold]files[/] "
        f"{files.get('unchanged', 0)} unchanged"
        + (f" · [yellow]{files['changed']} changed[/]" if files.get("changed") else "")
        + (f" · [red]{files['missing']} missing[/]" if files.get("missing") else "")
        + (f" · [red]{files['problem']} cannot be read[/]" if files.get("problem") else ""),
    ]
    return "\n".join(lines)


PROVIDER_NAMES = {"openrouter": "OpenRouter"}


def provider_name(embedding: dict) -> str:
    """The provider as people write it, from the setting's value."""
    value = embedding.get("provider") or ""
    return PROVIDER_NAMES.get(value, value or "the provider")


def cost_text(chars: int, price) -> str:
    """Roughly what sending ``chars`` characters costs: about 4 characters a token."""
    tokens = max(1, round((chars or 0) / 4))
    text = f"about {tokens:,} tokens"
    if isinstance(price, (int, float)):
        cost = tokens * price / 1_000_000
        text += f", about ${cost:.4f}" if cost < 0.01 else f", about ${cost:.2f}"
    else:
        text += " (the provider lists no price for this model)"
    return text


def model_label(item: dict) -> str:
    marks = []
    if item.get("shipped"):
        marks.append("shipped")
    if item.get("open_weights"):
        marks.append("open weights")
    price = item.get("usd_per_million_tokens")
    marks.append(f"${price:g} per M tokens" if isinstance(price, (int, float)) else "price not listed")
    return f"{item['model']}  ·  " + " · ".join(marks)


def model_info_text(status: dict, models: list[dict], chosen: str | None) -> str:
    """The line under the model picker: what is set, how much is embedded, and what the
    highlighted model is when it is not the one set."""
    emb, totals = status.get("embedding", {}), status.get("totals", {})
    current = emb.get("model")
    if current:
        line = (f"Set: [bold]{current}[/] · {totals.get('embedded', 0)} of {totals.get('passages', 0)} passages embedded"
                + (f" · [yellow]{totals.get('to_embed', 0)} to embed[/]" if totals.get("to_embed") else ""))
    else:
        line = "Set: [bold]none[/] · search is by words only, and nothing is sent to a provider"
    if totals.get("from_another_model"):
        line += f" · [yellow]{totals['from_another_model']} made with another model (Embed replaces them)[/]"
    if not emb.get("provider_key_set"):
        line += f"\n[red]There is no API key for {provider_name(emb)}.[/]"
    item = next((m for m in models if m.get("model") == chosen), None)
    if item and chosen != current:
        where = ("open weights: it also runs on your own machine, so the collections are not tied to one company"
                 if item.get("open_weights") else
                 "closed: only the company that made it runs it, so the collections are tied to it")
        line += f"\n[dim]{chosen}: {where}. Longest passage {item.get('longest_passage_tokens') or '?'} tokens.[/]"
    return line


class KnowledgeConfirmModal(ModalScreen[bool]):
    """Yes or no before something is sent out or removed."""

    DEFAULT_CSS = """
    KnowledgeConfirmModal { align: center middle; }
    #kn-confirm-dialog { width: 76; height: auto; padding: 1 2; background: $surface; border: thick #c026d3; }
    #kn-confirm-actions { height: auto; margin-top: 1; }
    #kn-confirm-actions Button { width: 1fr; margin: 0 1; }
    """

    def __init__(self, title: str, body: str, confirm: str, danger: bool = False, **kwargs):
        super().__init__(**kwargs)
        self._title, self._body, self._confirm, self._danger = title, body, confirm, danger

    def compose(self) -> ComposeResult:
        with Vertical(id="kn-confirm-dialog"):
            yield Static(f"[bold {ACCENT}]{self._title}[/]\n")
            yield Static(self._body)
            with Horizontal(id="kn-confirm-actions"):
                yield Button(self._confirm, variant="error" if self._danger else "primary", id="kn-confirm-yes")
                yield Button("Cancel", variant="default", id="kn-confirm-no")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.dismiss(event.button.id == "kn-confirm-yes")


class KnowledgePane(Vertical):
    """The Knowledge tab. ``runner`` is `run_agictl`; a test passes its own."""

    BUTTONS = ("kn-btn-model-set", "kn-btn-model-off", "kn-btn-refresh", "kn-btn-embed",
               "kn-btn-vacuum", "kn-btn-drop", "kn-btn-remove", "kn-btn-reload")

    def __init__(self, runner=None, **kwargs):
        super().__init__(**kwargs)
        self._run = runner or run_agictl
        self._status: dict = {}
        self._models: list[dict] = []
        self._collection: str | None = None
        self._document: str | None = None
        self._loaded = False

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="kn-scroll"):
            yield Static("", classes="modal-tab-spacer")
            yield Static(f"[bold {ACCENT}]Knowledge[/]")
            yield Static(
                "[dim]The documents COA made searchable: their text, word index and embeddings, kept on this "
                "machine in one store only the system account can read. One embedding model serves everything.[/]"
            )
            yield Static("Loading…", id="kn-summary")
            with Horizontal(id="kn-model-row"):
                yield Static(f"[{ACCENT}]Embedding model[/]", id="kn-model-label")
                yield Select([], prompt="Choose an embedding model", id="kn-model-select", allow_blank=True)
                yield Button("Set", variant="primary", id="kn-btn-model-set",
                             tooltip="Use the chosen model for search by meaning (asks first)")
                yield Button("Off", variant="warning", id="kn-btn-model-off",
                             tooltip="Search by words only; nothing more is sent (asks first)")
            yield Static("[dim]Loading the provider's models…[/]", id="kn-model-info")
            yield DataTable(id="kn-collections", cursor_type="row")
            yield DataTable(id="kn-documents", cursor_type="row")
            yield Static("[dim]Every button except Reload says what it will do and asks first.[/]", id="kn-message")
        with Horizontal(classes="settings-tab-actions"):
            yield Button("Re-read", variant="primary", id="kn-btn-refresh",
                         tooltip="Read again the documents of this collection whose file changed (asks first)")
            yield Button("Embed", variant="success", id="kn-btn-embed",
                         tooltip="Make the embeddings that are missing, with the model that is set (asks first)")
            yield Button("Vacuum", variant="default", id="kn-btn-vacuum",
                         tooltip="Give back the space left by what was removed (asks first)")
            yield Button("Drop", variant="error", id="kn-btn-drop",
                         tooltip="Take the highlighted document out of its collection (the file stays)")
            yield Button("Remove", variant="error", id="kn-btn-remove",
                         tooltip="Forget the highlighted collection (its documents stay)")
            yield Button("Reload", variant="default", id="kn-btn-reload", tooltip="Read the store and the model list again")
            yield Button("Close", variant="default", id="btn-settings-close-knowledge", classes="dismiss-btn")

    def on_mount(self) -> None:
        cols = self.query_one("#kn-collections", DataTable)
        cols.add_columns("Collection", "Docs", "Passages", "Embedded", "Shared with", "Updated")
        cols.border_title = "Collections"
        docs = self.query_one("#kn-documents", DataTable)
        docs.add_columns("Document", "Kind", "Passages", "Embedded", "Size", "File dated", "File")
        docs.border_title = "Documents"

    def on_show(self) -> None:
        """Load when the tab is first opened, not each time Settings opens."""
        if not self._loaded:
            self._loaded = True
            self.reload(with_models=True)

    # ── loading ───────────────────────────────────────────────────────────────
    def reload(self, with_models: bool = False, message: str | None = None) -> None:
        def work():
            status = self._run("status")
            models = None
            if with_models:
                answer = self._run("embedding", "models", timeout=45)
                models = answer.get("models", []) if answer.get("success") else []
            self.app.call_from_thread(self._show, status, models, message)

        self._busy(True)
        self.run_worker(work, thread=True, exclusive=True, group="knowledge")

    def _show(self, status: dict, models: list | None, message: str | None) -> None:
        self._busy(False)
        if message is not None:
            self._say(message)
        if not status.get("success"):
            self.query_one("#kn-summary", Static).update(f"[red]{status.get('error', 'The store could not be read.')}[/]")
            return
        self._status = status
        self.query_one("#kn-summary", Static).update(summary_text(status))
        if models is not None:
            self._models = models
            self._fill_models()
        self._fill_collections()
        self._show_model_info()

    def _fill_models(self) -> None:
        select = self.query_one("#kn-model-select", Select)
        current = self._status.get("embedding", {}).get("model")
        options = [(model_label(m), m["model"]) for m in self._models]
        if current and current not in {m["model"] for m in self._models}:
            options.insert(0, (f"{current}  ·  set now", current))
        if not options:
            options = [(self._status.get("embedding", {}).get("shipped_model", ""),) * 2]
        select.set_options(options)
        if current:
            select.value = current

    def _fill_collections(self) -> None:
        table = self.query_one("#kn-collections", DataTable)
        table.clear()
        names = []
        for col in self._status.get("collections", []):
            names.append(col["name"])
            table.add_row(col["name"], str(col["documents"]), str(col["passages"]), str(col["embedded"]),
                          col["shared_with"], col["updated"], key=col["name"])
        table.border_title = f"Collections ({len(names)})"
        if self._collection not in names:
            self._collection = names[0] if names else None
        if self._collection:
            table.move_cursor(row=names.index(self._collection))
        self._fill_documents()

    def _fill_documents(self) -> None:
        table = self.query_one("#kn-documents", DataTable)
        table.clear()
        col = next((c for c in self._status.get("collections", []) if c["name"] == self._collection), None)
        files = col["files"] if col else []
        for doc in files:
            table.add_row(doc["document"], doc["kind"], str(doc["passages"]), str(doc["embedded"]),
                          human_bytes(doc["bytes"]), doc["file_dated"], FILE_MARK.get(doc["file"], doc["file"]),
                          key=doc["document"])
        table.border_title = f"Documents of {self._collection} ({len(files)})" if col else "Documents"
        labels = [d["document"] for d in files]
        if self._document not in labels:
            self._document = labels[0] if labels else None

    def _show_model_info(self) -> None:
        select = self.query_one("#kn-model-select", Select)
        chosen = None if select.is_blank() else str(select.value)
        self.query_one("#kn-model-info", Static).update(model_info_text(self._status, self._models, chosen))

    # ── events ────────────────────────────────────────────────────────────────
    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if event.data_table.id not in ("kn-collections", "kn-documents"):
            return
        event.stop()
        key = event.row_key.value if event.row_key else None
        if event.data_table.id == "kn-collections":
            if key != self._collection:
                self._collection = key
                self._document = None
                self._fill_documents()
        else:
            self._document = key

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        if event.data_table.id in ("kn-collections", "kn-documents"):
            event.stop()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "kn-model-select":
            event.stop()
            if self._status:
                self._show_model_info()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button = event.button.id or ""
        if button == "btn-settings-close-knowledge":
            event.stop()
            self.app.pop_screen()
            return
        if not button.startswith("kn-btn-"):
            return
        event.stop()
        handler = getattr(self, "_on_" + button[len("kn-btn-"):].replace("-", "_"), None)
        if handler:
            handler()

    # ── actions ───────────────────────────────────────────────────────────────
    def _price(self, model: str | None):
        return next((m.get("usd_per_million_tokens") for m in self._models if m.get("model") == model), None)

    def _ask(self, title: str, body: str, confirm: str, then, danger: bool = False) -> None:
        self.app.push_screen(KnowledgeConfirmModal(title, body, confirm, danger=danger),
                             lambda yes: yes and then())

    def _on_reload(self) -> None:
        self.reload(with_models=True, message="")

    def _on_model_set(self) -> None:
        select = self.query_one("#kn-model-select", Select)
        if select.is_blank():
            self._say("[yellow]Choose a model first.[/]")
            return
        model = str(select.value)
        emb, totals = self._status.get("embedding", {}), self._status.get("totals", {})
        current = emb.get("model")
        if model == current:
            self._say(f"{model} is already set.")
            return
        item = next((m for m in self._models if m.get("model") == model), {})
        body = (f"From now on the text of every passage ({totals.get('passages', 0)} today) is sent to "
                f"{provider_name(emb)} once to make its numbers, and each question when it is asked.\n\n")
        body += ("This model has open weights: the same model can run on your own machine later, and the "
                 "numbers made now stay usable.\n" if item.get("open_weights") else
                 "This model is closed: only the company that made it runs it, so the collections are tied to it.\n")
        if current:
            body += (f"\nOne model serves everything: the numbers made with {current} cannot be compared with this "
                     "model's. Embed replaces them, and every passage is sent and paid for again.\n")
        if totals.get("passages"):
            body += (f"\nEmbed then sends {totals['passages']} passages: "
                     f"{cost_text(self._status.get('store', {}).get('text_bytes', 0), item.get('usd_per_million_tokens'))}.\n")
        body += "\nThe model is tried with one sentence before it is set. Nothing else is sent until you press Embed."
        self._ask(f"Set the embedding model: {model}", body, "Set the model",
                  lambda: self._act(("embedding", "set", model), self._said_model_set))

    def _said_model_set(self, answer: dict) -> str:
        left = answer.get("to_embed", 0)
        return (f"[green]Set {answer.get('embedding_model')}.[/] "
                + (f"Press Embed to make the numbers for {left} passages." if left else "Nothing to embed."))

    def _on_model_off(self) -> None:
        emb = self._status.get("embedding", {})
        current = emb.get("model")
        if not current:
            self._say("No embedding model is set: search is already by words only.")
            return
        body = (f"Search by meaning stops. COA and the agents search by words only, and nothing more is sent to "
                f"{provider_name(emb)}.\n\n"
                f"The numbers already made with {current} are kept: setting it again later costs nothing.")
        self._ask("Turn embeddings off", body, "Turn off",
                  lambda: self._act(("embedding", "off"),
                                    lambda a: "[green]Off.[/] Search is by words only; nothing more is sent to a provider."))

    def _on_refresh(self) -> None:
        if not self._collection:
            self._say("[yellow]There is no collection to read.[/]")
            return
        name = self._collection
        col = next((c for c in self._status.get("collections", []) if c["name"] == name), {})
        files = col.get("files", [])
        changed = [f for f in files if f["file"] == "changed"]
        gone = [f for f in files if f["file"] in ("missing", "problem")]
        if not changed:
            self._say(f"Every file of {name} is as it was read: nothing to read again."
                      + (f" [yellow]{len(gone)} missing or unreadable: Drop them, or COA adds them again "
                         "from where they are now.[/]" if gone else ""))
            return
        emb = self._status.get("embedding", {})
        body = (f"These files of {name} changed on disk and are read again; their old passages are replaced:\n"
                + "".join(f"  • {f['document']}\n" for f in changed[:8])
                + (f"  • and {len(changed) - 8} more\n" if len(changed) > 8 else "")
                + f"\nThe {len(files) - len(changed)} other files are not read.\n")
        if emb.get("model"):
            chars = sum(f.get("chars", 0) for f in changed)
            body += (f"\nWith {emb['model']} set, their text is then sent to {provider_name(emb)} "
                     f"for new numbers: {cost_text(chars, self._price(emb['model']))} (from what was read last time).\n")
        if gone:
            body += f"\n{len(gone)} missing or unreadable files keep their old index until you Drop them.\n"
        self._ask(f"Re-read {name}", body, "Re-read", lambda: self._do_refresh(name))

    def _do_refresh(self, name: str) -> None:
        def said(a):
            text = (f"[green]{name}:[/] {len(a.get('indexed', []))} read again, "
                    f"{a.get('unchanged', 0)} unchanged")
            if a.get("problems"):
                text += "; [red]" + "; ".join(f"{p['document']}: {p['reason']}" for p in a["problems"]) + "[/]"
            return text
        self._act(("refresh", name), said, timeout=150)

    def _on_embed(self) -> None:
        emb, totals = self._status.get("embedding", {}), self._status.get("totals", {})
        model = emb.get("model")
        if not model:
            self._say("[yellow]No embedding model is set. Choose one above and press Set.[/]")
            return
        left = totals.get("to_embed", 0)
        if not left:
            self._say(f"Every passage already has its numbers from {model}: nothing to send.")
            return
        body = (f"The text of {left} passages is sent to {provider_name(emb)} once, to make "
                f"their numbers with {model}: {cost_text(totals.get('to_embed_chars', 0), self._price(model))}.\n\n"
                "Passages that already have numbers are not sent again. The numbers are kept in the store on "
                "this machine.")
        if totals.get("from_another_model"):
            body += f"\n\n{totals['from_another_model']} numbers made with another model are deleted and replaced."
        self._ask(f"Embed {left} passages", body, "Embed", self._do_embed)

    def _do_embed(self) -> None:
        def work():
            made, tokens, answer = 0, 0, {}
            for _ in range(EMBED_ROUNDS):
                answer = self._run("embed", timeout=150)
                if not answer.get("success"):
                    break
                made += answer.get("embedded", 0)
                tokens += answer.get("embedding_tokens", 0)
                if not answer.get("counts", {}).get("to_embed") or not answer.get("embedded"):
                    break
            if answer.get("success"):
                text = f"[green]Embedded {made} passages[/]" + (f" ({tokens} tokens)." if tokens else ".")
            else:
                text = f"[red]{answer.get('error', 'Embedding failed.')}[/]" + (f" {made} were embedded first." if made else "")
            self.app.call_from_thread(self.reload, False, text)

        self._busy(True)
        self._say("Embedding… each round sends up to 80 seconds of passages.")
        self.run_worker(work, thread=True, exclusive=True, group="knowledge")

    def _on_vacuum(self) -> None:
        store = self._status.get("store", {})
        free = store.get("free_bytes", 0)
        if not free:
            self._say("There is no empty space in the store to give back.")
            return
        body = (f"The store is rewritten without its empty space: about {human_bytes(free)} goes back to the disk "
                f"(the store is {human_bytes(store.get('bytes'))} now).\n\n"
                "Nothing is deleted: every collection, document and number stays. While it runs, COA and the agents "
                "wait for the store; it takes a moment.")
        self._ask("Vacuum the knowledge store", body, "Vacuum",
                  lambda: self._act(("vacuum",), lambda a: f"[green]Gave back {human_bytes(a.get('given_back'))}.[/] "
                                                           f"The store is {human_bytes(a.get('bytes_after'))}.",
                                    timeout=300))

    def _on_drop(self) -> None:
        if not (self._collection and self._document):
            self._say("[yellow]Choose a document first.[/]")
            return
        name, doc = self._collection, self._document
        body = (f"{doc} is taken out of {name}: its passages and their numbers are deleted from the store. "
                "The file itself is not touched, and it can be added again later.")
        self._ask(f"Drop {doc}", body, "Drop document",
                  lambda: self._act(("drop", name, doc), lambda a: f"[green]Dropped {doc}.[/]"), danger=True)

    def _on_remove(self) -> None:
        if not self._collection:
            self._say("[yellow]Choose a collection first.[/]")
            return
        name = self._collection
        col = next((c for c in self._status.get("collections", []) if c["name"] == name), {})
        body = (f"{name} ({col.get('documents', 0)} documents) is forgotten: its index and its numbers are deleted. "
                "The documents themselves stay where they are. COA and the agents it was shared with can no "
                "longer search it.")
        self._ask(f"Remove {name}", body, "Remove collection",
                  lambda: self._act(("remove", name), lambda a: f"[green]Removed {name}.[/]"), danger=True)

    # ── helpers ───────────────────────────────────────────────────────────────
    def _act(self, args: tuple, said, timeout: int = 60) -> None:
        """Run one agictl command off the screen's thread, then reload and say what happened."""
        def work():
            answer = self._run(*args, timeout=timeout)
            text = said(answer) if answer.get("success") else f"[red]{answer.get('error', 'It did not work.')}[/]"
            self.app.call_from_thread(self.reload, False, text)

        self._busy(True)
        self._say("Working…")
        self.run_worker(work, thread=True, exclusive=True, group="knowledge")

    def _say(self, text: str) -> None:
        self.query_one("#kn-message", Static).update(text)

    def _busy(self, busy: bool) -> None:
        for button in self.BUTTONS:
            try:
                self.query_one(f"#{button}", Button).disabled = busy
            except Exception:  # noqa: BLE001 — not mounted yet
                pass
