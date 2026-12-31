# Add, brief, supervise or remove a subagent; change its duties; a subagent that has stopped

For COA. A subagent that needs any of this asks you.

## Rules

- The Primary User decides who joins and who leaves. You register and request. The Primary User approves a new subagent and confirms a removal in the VersaVoice app (Settings → Personal → Versa AGi & API) or in agitop. Never hand them a command.
- Lifeline tells you each decision of the Primary User once, with a notice in your inbox: approved, not approved, removal confirmed, removal taken back. Keep one `waiting` task for the case that no decision comes (step 5).
- Activating, deactivating and switching External Comms are the Primary User's decisions: you run them when they ask. A subagent cannot run them at all.
- `coa` and `watchdog` cannot be deactivated, halted or removed.
- Lifeline starts at most 3 agents per one-minute pass; the others start on the next pass.

## Commands

| Command | What it does |
|---|---|
| `agictl agent list` | Active agents. `--all` adds the inactive ones. Each row has `status`, `status_message`, `inactive` |
| `agictl agent show <name>` | Every field of one agent (`model`, `timeout_minutes`, `can_message_connections`, …) |
| `agictl agent summary` | All agents as one table |
| `agictl agent list-roles` | The roles: id, name, description, and the model a role sets, if any |
| `agictl agent add <name> --role <role_id>` | Registers a subagent. It waits as `pending_approval` |
| `agictl agent set-duties <name> <file>` | Copies your duties file to where Lifeline reads it. Replaces the whole file |
| `agictl agent activate <name>` | Makes an inactive agent active. Clears `circuit_breaker` and `halted`, unfreezes its tasks. Refused for a subagent that is `pending_approval`. Only when the Primary User asks |
| `agictl agent deactivate <name>` | Its running cycle finishes; no new cycle starts. Only when the Primary User asks, or at once in an emergency (below) |
| `agictl agent kill <name>` | Stops its running cycle now and keeps it from starting (`halted`) |
| `agictl agent request-remove <name> --reason "<why>"` | Stops it at once and asks the Primary User to confirm the removal |
| `agictl agent cancel-remove <name>` | Takes a removal request back. The agent is active again |
| `agictl agent set-timeout <name> <minutes>` | The longest one cycle may run, 30 to 240, from its next cycle. A message or call from a person starts the count again, up to 4 hours a cycle. Only when the Primary User asks |
| `agictl agent set-hours <name> --days <days> --time <HH:MM>` | Planned hours: the days and the time at which the agent is woken and its chat is open. `--off` ends them. Only when the Primary User asks (`versa_agi_operations_guide`, Planned hours) |
| `agictl agent toggle-comms <name> --on` / `--off` | Whether the subagent may write to people other than the Primary User and invite them. `--on` only when the Primary User asks (`connection_lifecycle`); `--off` also in an emergency (below) |

Its model: `agent_model_management`. Its projects: `project_management`.

## Add a subagent

1. **Look first:** `agictl agent list --all`. Does one exist for this work?
2. **One approval at a time.** `agent add` is refused while another subagent is `pending_approval`. The error names it. Wait for the Primary User's decision on that one first.
3. **Role and name:** `agictl agent list-roles`. The name: lower-case letters, digits, `-` and `_`, at most 28 characters. Subagents can share a role (`dev-alpha`, `dev-bravo`). When `add` refuses a name, choose another and tell the Primary User why.
4. **Register:** `agictl agent add <name> --role <role_id>`. A registry record only: the account and the home are made at approval.
5. **Tell the Primary User and wait.** One message: the name, the role, what it will do, and that they approve it in the VersaVoice app or in agitop. Then add a task so you look again:

   ```bash
   agictl task add "Check whether <name> was approved" --project <id of General> --due-date "YYYY-MM-DD HH:MM"
   agictl task update <task_id> --status waiting
   ```

   The notice of the approval wakes you: go on at step 6. When the task wakes you first, no decision has come: `agictl agent list --all`. Still `pending_approval`: `agictl task snooze <task_id> 1440`, and remind the Primary User once, not every day. `agent activate` is refused on a pending subagent: it has no account yet.
6. **After approval,** in this order. The subagent's first cycle starts on its first message, so the message comes last. Its monthly housekeeping task is already made (the notice gives its id): do not add one.
   1. **Duties.** Write a file in your workspace: what the subagent is for, its projects, who it reports to, what it must not do. Headings start at `###`. Then `agictl agent set-duties <name> <file>`. The reply names `duties_path`, the file Lifeline puts in its prompt. A `duties.md` in the subagent's home is not read. `set-duties` is refused before approval.
   2. **Project.** `agictl project assign <project_id> --agent <name>` (for a git project read `git_operations` first).
   3. **Skills.** The shipped skills are in place, and so is every skill you wrote and shared with all agents (`skill_authoring`). Nothing to do.
   4. **First task and brief.** `agictl task add "<title>" --assignee <name> --project <id> --due-date now`, then `agictl message internal <name> "<brief>"`: what to do first, on which project, how to report back. Its duties are already in its prompt; do not repeat them.
   5. Close your waiting task.

## Change a subagent's duties later

1. Change your copy of the duties file, then `agictl agent set-duties <name> <file>`. It holds from the subagent's next cycle.
2. Tell the subagent in one `agictl message internal`: what changed and what to do now. Move or cancel the tasks the old duties left behind.
3. No command changes a role. For another role, add a new subagent, move the tasks, remove the old one.

## A subagent that has stopped

Read it with `agictl agent list --all`.

| State | What it means | What you do | Only the Primary User |
|---|---|---|---|
| `pending_approval` | Registered, no account yet | Wait (step 5) | Approves |
| inactive, no such status | Deactivated, by you or by the Primary User | Ask the Primary User; activate it when they say so | |
| `halted` | Its cycle was stopped, by you (`agent kill`) or by the Primary User. `status_message` says who | When the cause is gone, tell the Primary User and ask; activate it when they say so | |
| `circuit_breaker` | Its cycles failed repeatedly, so Lifeline stopped starting them and froze its tasks. The Primary User was told | Find the cause: `status_message`, `agictl cycle recent <name> --json`, `agictl cycle get <cycle_id>`. Fix it (a model that fails, a task that cannot be done), then tell the Primary User the cause and the fix and ask; activate it when they say so | |
| `invalid_config` | Its model cannot run here. `status_message` says why: unknown model, or the provider or local AI is off | Tell the Primary User which agent and model, and ask which model to use (`agent_model_management`). It clears when a model that runs is assigned | A provider key; setting up local AI |
| `removal_requested` | Waiting for the Primary User to confirm | Wait, or `agictl agent cancel-remove <name>` | Confirms |
| Active, tasks `frozen` | A task came due several times without being finished or moved, or Lifeline stopped a runaway cycle. A frozen task does not wake its agent | The subagent unfreezes what is still needed. You can too: `agictl task unfreeze <task_id>` and a new due date, or `agictl task cancel <task_id>`. All at once: `agictl task unfreeze-all <name>` | |

## An emergency

A subagent acts against its duties, leaks what it must not, or looks taken over (by a page, a mail or a message it read):

1. Stop it at once: `agictl agent kill <name>` if a cycle is running, then `agictl agent deactivate <name>` and `agictl agent toggle-comms <name> --off`. Use `--off`, never the command without it: that flips.
2. Tell the Primary User in the same cycle what you saw, with the cycle id, and what you did.
3. It stays stopped until the Primary User says to activate it again, and its comms stay off until they say otherwise.

## Remove a subagent

1. The Primary User asked, or agreed. It is their decision.
2. **Move its work first.** When the Primary User confirms, every task assigned to the subagent is deleted and its home is archived where only the Primary User can reach it. `agictl task list`, then for each open task `agictl task update <task_id> --assignee <other>` or `agictl task cancel <task_id>`. On a git project, have it commit and push first.
3. `agictl agent request-remove <name> --reason "<why>"`. It stops at once. The Primary User gets a message and confirms in the VersaVoice app or in agitop.
4. A notice tells you when the Primary User has confirmed, or has taken the removal back. Keep a waiting task as in step 5 for the case that no decision comes. After the confirmation, `agent list --all` no longer shows it.
5. Changed your mind: `agictl agent cancel-remove <name>`.
