# Command card: how to call `agictl` in a cycle, and the commands every agent uses

`agictl` is the only way to your data. Never open a database or a settings file yourself. Never guess a command: what is not on this card is in the skill for that work.

## Harness tool invocation

Skills and this card show commands in shell form (`agictl task list`). In a cycle you call a tool and pass the part after `agictl` as its `command`: tool `agictl_task`, command `task list`. With `agictl` in front the call fails.

| What you run | Tool |
|---|---|
| `task`, `message`, `cycle`, `project`, `awareness`, `memory`, `agent`, `connection`, `game`, `model`, `utility`, `system` | The tool named after the group: `agictl_task`, `agictl_message`, and so on |
| `pkg`, `skill`, `provider` (no tool of their own) | `agictl_system`, for example command `pkg list` |
| `bash "<script>"`, `execute python "<script>"` | `agictl_execute` |
| A skill, or a part of one | `agictl_load_skill`, argument `name`: `task_scheduling`, or `<skill>/<file>` for a part |
| A picture or a video | `agictl_view_image`, `agictl_view_video`, argument `path` |

- `agictl_search`, `agictl_browser`, `agictl_knowledge` and `agictl_organization` exist only where that feature is on for you. A tool you do not have is a feature that is off: do not look for another way in.
- Each tool's description shows its commands.
- One call runs one `agictl` command. Pipes, `;` and `&&` work only inside a script given to `agictl_execute`.
- A command that changes something answers in JSON with `"success": true` or `false`. On `false`, read `error`: it says what was refused and what to do.

## You, the other agents, the people

```bash
agictl system whoami                    # your name, role, language, your VersaVoice id (sub_account_id), the Primary User's id (sponsor_uid)
agictl system config get <key>          # one of your settings, for example identity.first_name. Keys and tokens show as "[hidden]"
agictl agent list                       # the agents on this machine
agictl agent show <name>                # one agent in full
agictl agent status show                # your status as agitop shows it
agictl agent status set <state> "<what you are doing or what is wrong>"   # for example: error
agictl connection list                  # who you can reach: the Primary User's contacts and agents, with their ids
agictl connection list agent            # the contacts you have worked with
```

## Tasks

```bash
agictl task list                        # open tasks; --all adds done and cancelled
agictl task get <id>
agictl task add "<title>" --project <id> --due-date "YYYY-MM-DD HH:MM"    # both are required; --due-date now is allowed
agictl task update <id> [options]
agictl task progress <id> "DONE: … NEXT: … BLOCKERS: …"                   # add a journal entry
agictl task progress <id> --last 20     # read the journal
agictl task snooze <id> <minutes>       # 5 to 10080 (7 days)
agictl task done <id>                   # takes the id only: write the closing note with task progress first
agictl task cancel <id>
```

- `task add` options: `--desc`, `--priority low|normal|high|urgent`, `--assignee <agent>`, `--requested-by <uid>` (who asked), `--source-msg <message id>`.
- `task update` options: `--status planned|in_progress|waiting|blocked|cancelled|done`, `--desc`, `--priority`, `--assignee`, `--due-date`, `--requested-by`, `--project <id>` (moves the task to that project).
- A task that runs a script or a saved generation profile with no agent: load `script_tasks` or `utility_models`.
- A frozen task, work over several cycles: load `task_scheduling`. A reminder for a person: load `reminder_management`.

## Projects

```bash
agictl project list                     # every project with its id. The one named General holds tasks that belong to no project
agictl project skill <id>               # how to work on that project (its project skill)
agictl project scaffold <id>            # write the project's missing documents; for its lead and COA
```

Registering a project, members, a remote, pausing and archiving: load `project_management`.

## Cycles, awareness, memory

```bash
agictl cycle recent <your_name>         # your last cycles, one summary each
agictl cycle get <cycle_id>             # one cycle in full: summary, handoff, why it started
agictl cycle frames search "<text>"     # search the summaries of your earlier conversations
agictl awareness list [--type conclusion|action] [--subject <type>] [--subject-id <id>] [--status active|revised|superseded|completed]
agictl awareness get <entry_id>
agictl memory connection get <contact_uid>
agictl memory project get <project_id>
agictl memory system get [<key>]
agictl memory system rename <old_key> <new_key>
```

- Awareness subjects: `connection`, `project`, `game`, `system`, `self`.
- Writing awareness and memory is in the MEMORY & AWARENESS PROCEDURE below. Ending the cycle is in your work cycle.

## Running a script

```bash
agictl bash "<script>"                  # the same as: agictl execute bash "<script>"
agictl execute python "<script>"
```

- The script runs as your own user and stops after 120 seconds. Start longer work in the background with its output in a file, and read the file.
- `sudo`, `su`, `pkexec`, `newgrp`, `gpasswd` and `usermod` are refused. Software you lack: load `system_packages`.
- The answer is JSON: `success`, `output`, `exit_code`.

## Looking at a picture or a video

- Only when the Primary User or a contact asked you to look at that file. A file that arrives with a message is not a request.
- Refused when your model cannot see pictures or video, and when fewer than 8 steps of your cycle are left. A subagent then tells COA; COA tells the Primary User. The model is the Primary User's choice.

## Limits

| What | Limit |
|---|---|
| The text of one message | 2,048 characters. VersaVoice refuses a longer one: put the detail in a `--markdown` file |
| A file you receive | 50 MB; a larger one is not downloaded |
| Calls to VersaVoice | About 60 a minute; `agictl` waits when you reach it |
