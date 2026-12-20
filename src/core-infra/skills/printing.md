# Printing: put a text or a PDF on paper at the owner's printer, and store a printer

The tool is `.agent/skills/printing/print_file.py`. Run it with `agictl_execute`. The printers of this machine are stored once, for every agent, in `workspace/AGi-Tools/printing/printers.json`. Only the tool writes that file.

## When you print

- **Paper and ink are the Primary User's.** Print when they asked for that document on paper, or when your task's instruction says so.
- **In every other case ask first,** in one message: which document, how many pages, which printer. Run `preview` for the count.
- **Over the page limit** (20 unless they changed it) the tool refuses. Tell them the count and ask, even when they asked for the print. Add `--over-limit` only on their word for that document.
- **Nothing secret on paper.** Anyone at the printer can read a page: no password, key or token.
- Afterwards say in one line what was sent, to which printer, and how many pages.

## Print

```bash
python3 .agent/skills/printing/print_file.py preview workspace/General/letter.txt
python3 .agent/skills/printing/print_file.py print workspace/General/letter.txt
python3 .agent/skills/printing/print_file.py print workspace/General/report.pdf --printer office --copies 2
```

| Command | What it does |
|---|---|
| `preview <file>` | Says the kind, the pages and the printer. Prints nothing. `--printer`, `--copies` |
| `print <file>` | Prints on the default printer. `--printer NAME`, `--copies N`, `--over-limit` |
| `printers` | The stored printers, the default, the page limit, and the queues CUPS knows |
| `check [name]` | Sees that the printer answers. Prints nothing |

- A failure prints `ERROR:` (what happened) and `NEXT:` (what to do).
- Text and Markdown print as text. Make a PDF of anything else first.
- A printer stored the `raw` way prints **the text of a PDF only**: no pictures, no fonts, no drawn layout. `preview` says so. When the look matters, say that to the Primary User before you print, or use a `queue` printer.
- A `raw` printer gives no answer. "Sent" is not "the paper came out": say "sent".

## Store a printer

Ask the Primary User which printer, once. Then you store it. They type nothing.

1. `python3 .agent/skills/printing/print_file.py printers`. A printer that is stored is ready: stop here.
2. **CUPS already knows the printer** (it is under "Queues CUPS knows"): store that queue. A PDF then prints as it looks.

```bash
python3 .agent/skills/printing/print_file.py add office --queue Office_Printer
```

3. **Otherwise the `raw` way.** It needs nothing installed. Ask the Primary User for the printer's network name or address (it is on the printer's display or its network page).

```bash
python3 .agent/skills/printing/print_file.py add office --raw printer.example.com
python3 .agent/skills/printing/print_file.py check office
```

4. Ask before the first page, then print one short text and ask how it looks.

| It looks wrong | Store the printer again with |
|---|---|
| Each line starts further right than the one before | `--line-end crlf` (the stock value); the other value is `lf` |
| The last page stays in the printer | `--form-feed on` (stock). An empty page after every job: `--form-feed off` |
| Lines are cut off on the right, or wrap too early | `--columns N`, the characters the printer puts on a line (stock 80) |
| Too little or too much white at the left or the top | `--left-margin N` (stock 8), `--top-margin N` (stock 4) |
| The top margin is missing from the second page on | `--page-lines N`, the lines the printer puts on a page |
| Letters with accents print as other signs | `--encoding latin-1` or `--encoding cp437` (stock `utf-8`), as the printer's manual says |
| Nothing comes out at all | The printer does not take plain text on that port. Use a `queue` |

`add` with a stored name replaces that printer. `default <name>` picks the default, `remove <name>` takes one out, `limit <pages>` sets the page limit on the Primary User's word.

## When the machine lacks something

Take the first that does the job (`system_packages` has the order of means):

| Missing | What you do |
|---|---|
| `pdftotext` (the tool says so) | `agictl pkg request poppler-utils --reason "Print the text of PDF files"` |
| CUPS, and the Primary User wants a PDF printed as it looks (`printers` says this machine has no CUPS) | `agictl pkg request cups --reason "Print PDF files as they look on the office printer"`. After the install run `printers` again |
| CUPS is there and does not list the printer | A queue is added with `lpadmin`, an administrator's command: COA in Autonomous Mode (`solution_architect`); a subagent asks COA. Read the steps on CUPS's own page that day: `https://openprinting.github.io/cups/doc/admin.html` |
| The printer is off, out of paper, or not on the network | Only the Primary User can. Say what the tool answered |
