# Project Management: register a project, agree how it is worked, change its members or details, and decide where a piece of project knowledge goes. Load for any of these

## Who does what

- **The COA registers projects.** A subagent that needs one asks: `agictl message internal coa "<what the project is for>"`.
- **The lead** of a project is its member with the `owner` role (`agictl project members <id>`): the agent that registered it, normally the COA. The lead writes the project skill and the index, and on a Git project merges the members' branches.
- **A member** works on what it is given and writes the state document of that work. What the lead's files should gain (a pitfall, a new index row) it writes in the task journal or sends to the lead.

## Three homes for what is known about a project

| Home | Holds | Changes | Where |
|---|---|---|---|
| **Project skill** | How to work on this project: what it is and who it is for, how to build, run and check it, conventions, pitfalls, how you and the Primary User work together, who releases | Slowly | A file in the project's doc home. You are given it when your cycle is on the project; at any other time, `agictl project skill <id>` |
| **State document** | What one feature or deliverable must do, its design, its plan, its results | With that work | `state_*.md` in the doc home, found through the index (**production_statefold**) |
| **Project memory** | Where you stand right now: phase, decisions in play, blockers, next steps | Every cycle | `agictl memory project set <id> …` (the memory procedure in your prompt) |

- One fact has one home. A step you had to find out twice is a line for the project skill. A decision about what the work must do goes in the state document. How far one task is goes in that task's journal.
- On a Git project every member has its own clone. For the project skill the lead's copy is the one that counts, and it is the one you are given.
- Knowledge that holds for any project is not project knowledge. Tell the COA, who may write a skill for all agents.

## Starting a project (COA)

1. **Check that it is new:** `agictl project list`. If it exists, say so and work there.
2. **Ask the Primary User:** a Git repository, or a folder on this machine?
3. **Register it.**

   | Kind | Command | What you get |
   |---|---|---|
   | A folder on this machine | `agictl project add "<name>" --desc "<one line>"` | A folder in your workspace, with `_project.yml`, the index and the project skill in `docs/production/state/` |
   | A new Git repository | `agictl project add "<name>" --git-init --desc "<one line>"` | The same, as the first commit. It has no remote yet, and a subagent cannot be assigned until it has one (**git_operations**) |
   | A repository that exists | `agictl project add "<name>" --remote <ssh-url>` | A clone in your workspace. No documents are written: see the next section |

   The reply gives the project's `project_id`. Every other project command takes that number.
4. **Add a task that brings you back** if this cycle ends before the set-up is done:

   ```bash
   agictl task add "Project setup: how we work, project skill, first plan" \
     --project <project_id> --due-date "YYYY-MM-DD HH:MM" \
     --desc "Agree the pattern and the checker, write them into the project skill, fill in the project skill, start the first state document."
   ```

   Set the due date about thirty minutes ahead. Look first (`agictl task list --all`) so you do not add it twice.
5. **Agree how the work is done** (below).
6. **Fill in the project skill:** what the project is and who it is for, how the work is done, and what you already know about how to build, run and check it.
7. **Tell the Primary User** in plain words: the project's name, what kind it is, and what happens next. No folder path and no command in the message.
8. **The first piece of work** gets a state document and a plan (**production_statefold**). Then close the set-up task.

### A repository that exists

1. Your public key is `~/.ssh/versa_agi_ed25519.pub`, made with your account. If it is missing, `agictl project git-setup` makes it.
2. Ask which platform it is on (GitHub or GitLab). Send the public key as a Markdown attachment, and ask the Primary User to add it to the repository as a deploy key, with write access if you are to push (**git_operations**).
3. When they confirm, ask for the SSH clone URL and run `agictl project add "<name>" --remote <url>`.
4. `agictl project scaffold <project_id>` writes `_project.yml`, the index and the project skill where they are missing. It changes no file that is there and commits nothing. If the project already has a file that says how it is worked (its own `AGENTS.md`, a contributor guide), set `project_skill` in `_project.yml` to that file and delete the empty one.
5. If the repository is public, or not the Primary User's own, ask before you commit any of these documents into it (**git_operations**).

## How the work is done on this project

Ask the Primary User these three things, one at a time, and write the answers into the project skill, under "Who decides what, and who to ask". If they are already there, do not ask again.

| Question | Choices | If they do not choose |
|---|---|---|
| Does anything already depend on this? | **Building:** not released, nothing depends on it; restructure freely. **Maintaining:** in use; keep what exists working, change in small steps, and say so before anything that cannot be undone | Ask. Do not assume |
| How is the work delivered? | **Staged:** one unit at a time, checked before the next. **Milestone:** several units, checked at agreed points. **Continuous:** you work until it is done, checked at the end | Staged for work of several steps; continuous for a small fix |
| Who checks it? | The Primary User, or a person they name | The Primary User |

- **A person they name** must be a connection. Find the uid with `agictl connection list`, add them with `agictl project assign <project_id> --connection <uid>`, and write their name and uid into the project skill. When a unit is ready, tell that person and wait for their word.
- **On a staged or milestone project the checker also agrees the design before you build** (the work loop in your prompt).
- When the Primary User changes how they want to work, change it in the project skill.

## Changing a project

| Command | Effect |
|---|---|
| `agictl project update <id> [--name N] [--desc TEXT] [--remote URL] [--branch B] [--platform github\|gitlab] [--type git\|local]` | Change its details. `--name` changes the name shown; the folder keeps its name |
| `agictl project assign <id> --agent <name>` | Add a subagent. Local: a link to the one shared folder. Git: its own clone on branch `agent/<name>`, so its key must be on the repository first (**git_operations**) |
| `agictl project unassign <id> --agent <name>` | Remove a subagent: its open tasks on the project are frozen and left with no assignee, and its copy of the project is deleted. The lead cannot be removed |
| `agictl project assign <id> --connection <uid>` · `agictl project unassign <id> --connection <uid>` | Add or remove a person as a member, for example the checker |
| `agictl project members <id>` | Members and their roles |
| `agictl project pause <id>` · `agictl project resume <id>` | Pause and resume. A paused project's memory is no longer shown at spawn. Its tasks still wake their agents: snooze or cancel them yourself |
| `agictl project archive <id>` | Take the project out of use. Close or cancel its open tasks first. The system's own projects (`AGi-Tools`, `General`) cannot be archived or renamed |

Keys and tokens for a repository: **git_operations**.

## Rules

1. Register a project before work on it starts. Never create a project folder by hand.
2. Project files go inside the project's folder in `workspace/`, never beside it.
3. `agictl project list` shows every project and its `id`.
