# Workspace housekeeping: a task to tidy, inspect or scan your own home and workspace for leftovers

> **Load this when:** you hold a housekeeping task (the monthly one, or a one-time "tidy up", "inspect" or "what is lying around"), or the Primary User asks what takes up room in your folders.
> **Not here:** another agent's home, system folders, and what is inside a project's own folder. Those are not yours to tidy.

For an `agictl` command, pass the part after `agictl` to the matching tool.

## 1. Who makes the task

- **The monthly task is made for you.** Setup makes one task "Workspace housekeeping" for COA and for each subagent that has none, and the approval of a new subagent makes that subagent's. It is in the project `General`, first due on the first Friday of next month at 03:00. Do not add a second one.
- It is a normal task that the agent moves on to next month itself (section 8). It is not a Script Task.
- To stop the monthly run for one agent, COA cancels that agent's task: `agictl task cancel <task_id>`. A cancelled one is not made again. A task that was closed as done is made again at the next update.
- A one-time tidy is a task COA adds: `agictl task add "Tidy up <what>" --assignee <agent> --project <id of General> --due-date "YYYY-MM-DD HH:MM"`. The project is the one named `General` (`agictl project list`).
- COA makes its own digest task for the same morning (section 7). Nothing makes that one.

## 2. The manifest: one for each agent

Your decisions live in `workspace/AGi-Tools/reports/HOUSEKEEPING_MANIFEST_<your agent name>.md`.

- If it does not exist, load the template with `agictl_load_skill` (`workspace_housekeeping/MANIFEST_TEMPLATE.md`) and write the file from it.
- It holds four lists: **Agreements** (decisions of the Primary User or COA that bind later runs), **Keep** (left on purpose, and why), **Cleaned** (what was removed or moved, by pattern, not file by file), **Open** (waiting for a decision).
- Work against it on every run. Do not flag a Keep or Agreement path again unless the tree changed. Write a decision into it in the cycle you receive it.
- Every agent can write in `reports/`. Do not change another agent's file there, or its owner.
- An older `HOUSEKEEPING_MANIFEST.md` with no agent name was shared by all. COA moves each agent's rows into that agent's file, then removes it.

## 3. What is yours to keep, and what is a leftover

| Keep, do not report | Why |
|---|---|
| Each project folder of yours under `workspace/` | Registered work (section 4 says which they are) |
| `workspace/AGi-Tools` | The shared tools folder. Its own rules are in section 6 |
| `workspace/screenshots/` | The browser and the knowledge tool save there. Files in it older than a month that no task names may go |
| A cloud folder such as `~/cloud/<remote>` | A person's cloud account, mounted (`cloud_storage.md`). It is on your manifest as Keep |
| `.agent/`, `.ssh/`, `.gitconfig`, `.git-credentials`, `.config/`, `.cache/`, `.local/` and the usual dot files | The system's and your tools' own |
| A path under Keep or Agreement on your manifest | Decided |

Everything else directly under `workspace/` or your home is a leftover: scratch, an old copy of a repository, a review tree, the folder of a project that no longer exists, a git worktree that is not a project's own checkout.

**Never through a mount or a link.** A cloud folder is the person's own files: measuring it reads their whole account, and removing through it deletes in their cloud. A local project and AGi-Tools are links into COA's workspace. Do not measure, follow or remove through either. `findmnt -rn -o TARGET | grep "^$HOME"` lists the mounts in your home; `find workspace -maxdepth 1 -type l` lists the links.

## 4. Scan

1. **Your project folders.** COA: the `workspace_path` of each project in `agictl project list`. A subagent: `agictl project members <project_id>` for each project, and the `workspace` in the row with your own name. A project you are not a member of gives none.
2. **Read your manifest.**
3. **List** the direct children of your workspace (its path is in your cycle parameters) and of your home, and set aside what section 3 keeps.
4. **Git worktrees:** `git worktree list` inside each git project. One whose path is not the project's own folder is a leftover.
5. **Size and age** of each leftover: `du -shx <path>` (the `x` stays out of mounts) and `ls -ld --time-style=long-iso <path>`.
6. Compare with the manifest. Carry Open rows forward when they are still on disk.

## 5. Act

**Remove now, and list under Cleaned:**

- An empty folder left by a project that no longer exists.
- Scratch you made yourself: `__tmp*`, a failed review worktree (`git worktree remove <path>` from the main checkout, never `rm -rf`).
- A second copy of a file whose first copy you have confirmed in its project.

**Put under Open and wait:**

- Anything that may still be the only copy: data, an unpublished text, a file that holds a key, a worktree a running program uses.
- Anything another agent made.
- Anything inside a project folder (`node_modules`, build output): it belongs to that project.

**Move** a leftover that still matters into the project it belongs to, then remove the old path. Record the move.

Before any removal: the path is not a mount, not a link, and not under one.

## 6. The shared tools folder (AGi-Tools)

AGi-Tools is for tools that more than one project uses (`shared_tooling.md`). Single-use scripts and backup copies do not belong there. On every run, each agent clears its own:

1. List what you put there: `find workspace/AGi-Tools/ -maxdepth 2 -type f -user "$(id -un)"`.
2. **A single-use script:** one written for one piece of work that is done, a check that was run once, a fix that has been applied. **A backup copy:** `*.bak`, `*.orig`, `*.old`, `*~`, a file with a date or `copy` added to a tool's name.
3. Before you remove one, make sure nothing calls it: no script task names it (`agictl task list`), and no other file in the folder does (`grep -rl "<file name>" workspace/AGi-Tools/`).
4. Remove it. A script that still serves one project moves into that project's folder.
5. A file like these that another agent made: do not remove it. Name it in your report. COA asks the agent in the file's header.

`reports/` in that folder holds the manifests and the dated reports. They stay.

`email_access/`, `contact_watch/`, `printing/` and `contact_watch_run.sh` are kept by the product's skills. They stay.

## 7. Report

1. Write this run's report to `workspace/AGi-Tools/reports/housekeeping-<date>-<your agent name>.md`, from the template `workspace_housekeeping/REPORT_TEMPLATE.md`.
2. Update the manifest: Cleaned, Keep, Open, last run, next due, the name of this report.
3. **A subagent** tells COA and nobody else: `agictl message internal coa "Housekeeping done. Report: <path>. Waiting for a decision: <number>."` Send it also when nothing was found.
4. **COA** does not wait inside a cycle. Its digest is a task of its own, due at an hour of the same day when the Primary User is awake. In it COA reads the reports that are there and sends one typed message with the digest as a Markdown attachment: `agictl message send <uid> "<one line>" --mode typed --markdown <digest file>`. The digest says what was removed, what was kept, what was already agreed, and what needs their decision. An agent with no report is named.
5. When the Primary User answers, COA writes the decision into that agent's manifest, or tells the agent to, before the next run.

## 8. Close the run

A one-time tidy task: mark it done after the report.

The monthly task: note what you did, then move it to the first Friday of next month and leave it `planned`.

```bash
agictl task progress <id> "DONE: <what was scanned, removed, moved>. Manifest updated. NEXT: first Friday of next month, 03:00."
d=$(date -d "$(date +%Y-%m-01) +1 month" +%F); date -d "$d +$(( (12 - $(date -d "$d" +%u)) % 7 )) days" +%F
agictl task update <id> --due-date "<that date> 03:00"
```

The second line prints the date. Times are read in this machine's own time zone: type 03:00 as it is.
