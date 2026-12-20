# You need software that is not on this machine: the order of means, and asking for a system package

## The order of means

Take the first that does the job. Never hand the Primary User a command, and never ask them to install something.

1. **Your own account.** Whatever installs without root, into your home or the project: a Python package in a virtual environment, a Node package in the project, a program you download into your own folder. No request is needed.
2. **A package request,** for software from the distribution's package list (apt). You ask, the Primary User approves, you install. This skill.
3. **COA's `sudo`,** only when COA's prompt says Autonomous Mode is on, and only for what a package cannot do: a service, a package source, a system setting. A subagent asks COA. The scripts for it: `solution_architect`.
4. **The Primary User,** only for what only they can do: approve a request, switch Autonomous Mode on, give a key, touch the hardware. Say what you need and why. They act in the VersaVoice app or in agitop.

## Ask for a package

```bash
agictl pkg list
agictl pkg request <name> --reason "<what you need it for>"
agictl pkg install <name>
```

1. **Look first.** Is the program already there (`command -v <program>`)? Then `agictl pkg list`: a table of every package ever asked for, with its status, who asked and why.
2. Read the package's row:

| Status in the list | What you do |
|---|---|
| Not in the list | `agictl pkg request <name> --reason "…"` |
| `approved` | `agictl pkg install <name>`, whoever asked for it |
| `requested` | It is waiting. Do not ask again |
| `denied` | It cannot be requested again. Find another way, or ask the Primary User whether they would reconsider. Only they can reopen it |

3. **The name** is the apt package name: lower-case letters, digits, `.`, `+` and `-`. The reason is one sentence the Primary User can decide on: what it is for, in their words.
4. **Tell them once,** in a message: which package, what for, and that they approve it in the VersaVoice app (Settings → Personal → Versa AGi & API, under your name) or in agitop.
5. **Wait.** Lifeline tells you the decision with a notice in your inbox, and the notice wakes you. Add one task for the case that no decision comes.

```bash
agictl task add "Check package <name>" --project <id of General> --due-date "YYYY-MM-DD HH:MM"
agictl task update <task_id> --status waiting
```

   Use the project the work belongs to; `General` when it belongs to none. Carry on with work that does not need the package.

6. **On the notice.**
   - Approved: install, check that the program runs, close the task.
   - Not approved: the notice carries the Primary User's reason when they gave one. Close the task and take the other way. `agictl pkg list` shows the reason in the column "Decision".
7. **When the task wakes you first,** no decision has come. `agictl pkg list`: still `requested`: `agictl task snooze <task_id> 1440`. Remind the Primary User once, not every day.
8. A line "SYSTEM NOTICE — APPROVED PACKAGES" in your prompt means the same as the notice of an approval.

## When it does not work

- **Approved, they say, but the list shows `requested`.** The decision travels from the app to this machine within seconds when Live Link is on, otherwise with the next mail check. `agictl system sync-instance --status` shows when the last sync ran. Was that before the approval: COA runs `agictl system sync-instance` once (a subagent asks COA). Never in a loop.
- **`pkg install` fails.** The reply carries the last lines of the installer's output. A wrong name: request the right one. Anything else: tell COA with those lines.
- **This machine is Linux inside Windows** (`host_class` in your prompt is `wsl2` or `wsl1`): ask only for Linux packages. Nothing can be installed on the Windows side from here.

## What you cannot do

- Approve, deny, add or remove a package. Those are the Primary User's.
- Install system software any other way. Without Autonomous Mode no agent has root.
