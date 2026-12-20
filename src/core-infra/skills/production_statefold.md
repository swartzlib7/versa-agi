# Production Statefold: one state document per feature or deliverable, found through the project's index. Load before you create, update or fold one

A feature or deliverable (a part of a program, a report, a study, a plan, the books) has one living document, `state_<short_name>.md`. It holds what the work must do and what done looks like, the design, the plan, the results and the change log. Notes, specs and plans that say the same are folded into it and archived.

**Where this skill stops.** How to work on the project (build, run and check steps, conventions, pitfalls, how you and the Primary User work together) is the project skill. Where you stand right now is project memory. The three homes are set out in **project_management**.

## The project's documents

All are in the project's doc home: `docs/production/state/`, unless `_project.yml` there says otherwise. Paths in `_project.yml` are relative to the project root.

| File | What it is | Who writes it |
|---|---|---|
| `_project.yml` | Where the documents are: `doc_home`, `archive_home`, `shape_file` (the index), `project_skill` | The lead |
| The index (`shape_file`) | One row per state document with its status, and a row for each thing not built yet. Read first | The lead |
| The project skill (`project_skill`) | How this project is worked | The lead |
| `state_<short_name>.md` | One feature or deliverable | The agent that holds the work |

- **The lead** is the member with the `owner` role (`agictl project members <id>`): the agent that registered the project, normally the COA.
- `agictl project add` writes the first three for a local project and for `--git-init`. A cloned repository gets none, and neither did a project made before these files existed: the lead runs `agictl project scaffold <id>`, which writes what is missing and commits nothing.
- A project that already keeps `state_*.md` files in another folder: the lead records that folder as `doc_home`. Never open a second home.
- Not the lead, and one of the lead's files needs a change (a new index row, a pitfall)? Write it in the task journal, or send the lead an internal message.

## Several agents on one project

| Project | Where the files are | Rule |
|---|---|---|
| Local | One folder, which every member reaches by link | A change is seen by all at once |
| Git | One clone per member, each on its own branch `agent/<name>` | A member writes the state document of the work it holds, on its own branch. The lead keeps the index, the project skill and `_project.yml` on the default branch, and merges the members' branches into it. Before you start, bring the default branch into yours (**git_operations**) |

## A repository that is public, or not the Primary User's own

The documents stay inside the repository. Before the first commit of a state document, the index, `_project.yml` or the project skill into such a repository, ask the Primary User (a subagent asks the COA). The lead records the answer in the project skill, so it is asked once. Until there is a yes, leave these files out of every commit. What to tell the Primary User, and what to do on a no: **git_operations**.

## Procedure

1. **Read the index.** Find the row for this work, and the rows that come close.
   - A document that is the work, or a good match: extend it.
   - A row marked not built: create its document from `.agent/skills/production_statefold/templates/state_feature.md` and link it in the row.
   - Nothing holds it: create `state_<short_name>.md` from the template, and it gets a row.
   - No index in this project: the lead runs `agictl project scaffold <id>` and gives each state document that exists a row.
2. **Gather what already exists** on the subject in the project: notes, specs, plans. List the files you will fold in. Confirm the list with whoever gave you the work, unless the task named the sources.
3. **Other subjects in those files.** If they also describe a different feature or deliverable, do not create a document for it. Offer each as a choice (fold now, later, or ignore) with the file and section where you found it. Wait for the answer.
4. **Merge** the facts and rules into the state document. Check its "Current State" against the work itself, not against the notes.
5. **Archive** the folded files under `archive_home`, or delete them when told to. Leave no file behind that only points to the new place.
6. **Work from the plan** in the document. Update it when you deliver or learn something.
7. **Close every session that touched the work:** status, results, change log, the index row, and the contract if a rule changed.

## Status

Four symbols: in the status board at the top of a state document, in its plan rows, and in the index.

| Symbol | Meaning |
|---|---|
| 🟢 | Done |
| 🟡 | In progress |
| 🔴 | Not started |
| 🔵 | Needs the Primary User |

🔵 is how the COA finds what waits for the Primary User. Set it when you ask. Clear it when the answer is in the document.

## The plan

- Work of several steps, and all work on a staged or milestone project, has a plan table in the document. The template shows the columns: one row per unit, with what is delivered, what it depends on, what you checked, the checker's result, the status and the task id.
- A small one-off fix may have a single row.
- Each row in work has a task (`agictl task add … --project <id>`), and the task id goes in the row. The table is the plan people read. Tasks are what wake you (**task_scheduling**).
- Unfinished work is a row in the plan, never a note left in a file or in a message.

## One document, or a hub with parts

One document per feature or deliverable is the rule. Propose a hub (`state_<whole>.md`: the shared rules, the plan across the parts, links) with one document per part only when a single file would be too long to read and the parts are delivered separately. Ask first. A part gets its document when work on it starts, not before. A part does not repeat the hub.

## Work that touches another project

- **One state document.** It lives in the project that carries most of the work. The other project's index gets a row that points to it.
- **A link to another project** is the project's name and the path inside it (`Website: docs/production/state/state_checkout.md`), never a path on disk. Members reach a project in different places, and the reader may not be a member.
- **A fault you find in another project** goes to that project's lead: `agictl task add "<the fault>" --project <its id> --assignee <lead> --due-date now`, or an internal message. Do not build around it in yours.

## Rules

1. No `*_spec.md`, no `context_*.md`, no second plan beside a state document.
2. The contract is a section of the state document, not a file beside it.
3. No doc home, or a key missing in `_project.yml`: the lead settles it. Do not invent another home.
4. Check a state document against the work before you trust it.

## Neighbours

| For | Load |
|---|---|
| A new project, the three homes, how you and the Primary User work together | **project_management** |
| Changing code | **software_engineering** |
| Tasks for plan rows, work over several cycles | **task_scheduling** |
| Branches, merging, the remote | **git_operations** |
