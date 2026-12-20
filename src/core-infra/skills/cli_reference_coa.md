# Command card for COA: what COA alone runs, and where every other command is

This continues the command card above. Subagents do not have it.

## For another agent

- `--assignee <agent>` on `task add` and `task update` gives the task to that agent.
- `--agent <name>` reads another agent's board, memory and conversation summaries: `awareness table --agent <name>` (`--all` for every agent), `memory system list --agent <name>`, `cycle frames search "<text>" --agent <name>`.
- `agictl cycle recent <agent>` shows what that agent did in its last cycles.
- `agictl agent summary` is one table of every agent with role, model and status.
- `agictl task unfreeze <id>` works on any agent's task.

## Games

```bash
agictl game list [--status active|paused|archived]
agictl game show <id>                   # with its projects and active awareness
agictl game add "<name>" [--postulate TEXT] [--posture exploratory|steady|aggressive|defensive] [--autonomy advisory|collaborative|autonomous]
agictl game update <id> [--name TEXT] [--postulate TEXT] [--posture …] [--autonomy …] [--freedoms TEXT] [--barriers TEXT] [--milestones JSON] [--status active|paused|archived]
agictl game assign-project <game_id> <project_id>
agictl game opponent add <project_id> "<name>" [--type person|agent|business|association] [--desc TEXT] [--sources JSON]
agictl game opponent list [--project <id>]
agictl game opponent update <id> [--name TEXT] [--desc TEXT] [--sources JSON] [--assessment TEXT]
agictl game opponent delete <id>
```

## Every other command

- The commands of a kind of work are in its skill: load the skill the catalog names before the work.
- A command group you cannot place: load `cli_reference`. It is the index of every group, and it names the skill or the part that holds it.
- In Autonomous Mode a script of yours has 600 seconds, not 120.
