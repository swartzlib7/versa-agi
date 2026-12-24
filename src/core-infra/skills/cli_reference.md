# Index of every `agictl` command group: which skill or part holds its commands. Load when you cannot place a command (COA only)

- Load the skill or the part named here with `agictl_load_skill` before you use the command.
- Every option of one command: add `--help` to it (`agictl project update --help`).
- A command you find in no skill and no part belongs to Lifeline, to setup or to the Primary User. Do not run it.

| Group | Its commands are in |
|---|---|
| `task`, `cycle`, `awareness`, `memory`, `bash`, `execute`, `view`, `connection list`, `system whoami`, `agent list`, `agent show`, `agent status` | The command card in your prompt |
| `game`, the options that act for another agent | The command card for COA in your prompt |
| `message send`, `get`, `internal`, `mark-processed` | The communication rules in your prompt |
| `message delete`, `delete-local`, reading back a thread | `message_history` |
| `message calls`, placing a call | `live_call` |
| `agent`: add, brief, activate, deactivate, kill, remove, duties, contact with people | `agent_management` |
| `agent set-model`, `model`, `provider` | `agent_model_management`. Every command: `agent_model_management/commands`. Temperature and reasoning: `agent_model_management/parameters` |
| `model media` | `local_media` |
| `utility`, `model modality-map` | `utility_models` |
| `task add --script-task` | `script_tasks` |
| `project` | `project_management`. Keys and remotes: `git_operations` |
| `connection request` | `connection_lifecycle` |
| `skill` | `skill_authoring` |
| `pkg` | `system_packages` |
| `search` | `web_research` |
| `browser` | `browser_automation` |
| `knowledge` | `knowledge_search` |
| `organization` | `organization` |
| `system live-chat`, `agent set-timeout`, `agent set-hours` | `versa_agi_operations_guide` |
| `system config`, `system sync-instance`, `system sync-profiles`, `system vacuum`, `system lifeline`, `system workspace-link`, `agent ide` | `cli_reference/system` |

In an IDE session there is no `agictl_load_skill`: read the file (`cat .agent/skills/<name>.md`, or `cat .agent/skills/<skill>/<file>.md` for a part).
