# Task Scheduling: due dates, snooze, block, work over several cycles, reporting back, frozen tasks. Load when you create, re-plan or split a task

The task protocol in your prompt says what each status does and what to do at the end of a cycle. The command card in your prompt has the syntax. This skill is about planning.

## Rules

1. **One task, one purpose.** Before you add a task, look for one that already covers the work: `agictl task list --all`. Update that one. A task that a newer one replaces is closed.
2. **Every task has a due date and a project.** `--due-date` and `--project` are both required. Work that belongs to no project goes in the project named `General` (`agictl project list` shows the ids).
3. **A due date is a commitment.** Set it from what the work really takes.
4. **A task is yours unless you say otherwise.** `--assignee <name>` gives it to another agent.
5. **The task's progress journal holds how far this task is:** what was done, what comes next. The plan and the results of the work, where you stand on the project and how the project is worked each have their own home (**project_management**).

## Times

- The current time is in your wake prompt, in local time. `date '+%Y-%m-%d %H:%M %Z'` shows it again.
- Every time you are shown, and every time you type, is local time. Do not convert it and do not add an offset.

  ```bash
  agictl task add "..." --project <id> --due-date "2026-11-13 11:30"
  agictl task add "..." --project <id> --due-date now
  ```
- The reply shows the time that was understood. Check it.
- A word in place of a date (`tomorrow`, `in 2 hours`) is refused. Work out the date, or use `agictl task snooze <id> <minutes>`.
- Never leave a due date in the past: move it forward.
- Plan a deliverable for the person's waking hours. The machine's time zone is the Primary User's unless their PROFILE says otherwise.

## How long things take

| Work | Give it at least |
|---|---|
| A short reply | 2 minutes |
| Looking something up | 10 to 30 minutes |
| Writing a document | 1 to 4 hours |
| Coordinating several people | 1 to 2 days |
| Waiting for someone outside | 1 to 7 days |

A task due in two minutes for thirty minutes of work wakes you, cannot be finished, and wakes you again.

## Work that repeats

One task, not one per occurrence. After each occurrence set the next one:

```bash
agictl task update <id> --status planned --due-date "YYYY-MM-DD HH:MM"
```

A fixed script on a schedule needs no agent at all: **script_tasks**.

## Tasks for other agents

- Give a task only to an agent that is active (`agictl agent list --all`). An agent that waits for approval or for removal cannot work.
- Work you hand to another agent gets its own task. Your own tracking task goes to `waiting` with a snooze, not to `done`.

## Blocked

Block a task at once when you lack a permission, a tool is missing, or the system cannot do what is needed. Waiting for a person is `waiting`, not `blocked`.

```bash
agictl task update <id> --status blocked
agictl task snooze <id> 1440        # minutes until you look again; here one day
```

Report the blocker to the COA or the Primary User. Always snooze: a blocked task whose due date has passed wakes you on every pass, and it is never frozen for you. A message about it wakes you sooner.

## Snooze

`agictl task snooze <id> <minutes>` moves the due date and clears the count of wakes that leads to a freeze.

- At least 5 minutes, at most 10080 (seven days). A number outside that range is changed to the limit without a warning.
- For a longer wait, set the date: `agictl task update <id> --due-date "YYYY-MM-DD HH:MM"`.
- A `waiting` task with nothing new is snoozed before the cycle ends.

## Work that takes more than one cycle

You start each cycle without the steps of the last one. What you did not write down is gone.

1. **Will it fit?** Your step budget is in CYCLE PARAMETERS. Work that needs more steps, an answer from someone, or several rounds of building and checking is split.
2. **Split it** into parts that each fit one cycle:

   ```bash
   agictl task update <parent_id> --status waiting --desc "Split into parts: #<id>, #<id>"
   agictl task snooze <parent_id> 1440
   agictl task add "Part 1: ..." --project <project_id> --due-date now --desc "Part of #<parent_id>. ..."
   agictl task add "Part 2: ..." --project <project_id> --due-date "YYYY-MM-DD HH:MM" --desc "Part of #<parent_id>. After part 1."
   ```

   On a project with a plan table the parts are its rows: one task per row in work, and the task id in the row (**production_statefold**). Never drop the plan table and keep the plan only in tasks.
3. **Write down where you are** before the cycle ends:
   - `agictl task progress <id> "DONE: ... NEXT: ... BLOCKERS: ..."` on each task you touched. Entries are added, never overwritten. The last ten of the past seven days are shown at your next wake, each cut at 300 characters.
   - Save or commit partial work in the project.
   - `--desc` says what the task is. How far you got goes in the journal, never in `--desc`.
4. **Set the next wake:** snooze or re-date each open part with a date you can keep. Then end the cycle.

## Work someone asked for

1. Acknowledge, add the task, do the work: the order is in the task protocol. `--source-msg <message_id>` on `task add` records which message started it.
2. If it will take more than one cycle, say so once. After that, no "still working" messages.
3. Before `agictl task done <id>`, in this order:
   1. Is it finished and checked by you, not only described?
   2. Must the requester confirm? Then `waiting` and a snooze, not `done`.
   3. Is the journal written?
   4. Are the results sent to whoever waits for them?
   5. Is the message that started it marked processed?

## Frozen tasks

Lifeline freezes a task that came due several times in a row (three, unless the Primary User changed it) without being finished, snoozed or re-dated. It freezes all your open tasks when your cycles failed repeatedly and you were paused. A frozen task does not wake you. Messages still do.

1. `agictl task list --all` shows them. `agictl task get <id>` shows the status a task had before, as `pre_freeze_status`.
2. Close the duplicates: `agictl task cancel <id>`.
3. Unfreeze what is still needed: `agictl task unfreeze <id>`, or all of yours with `agictl task unfreeze-all <your_agent_name>`.
4. In the same cycle, snooze or re-date each one. Unfreezing keeps the old due date, so a task left as it was wakes you on the next pass.
