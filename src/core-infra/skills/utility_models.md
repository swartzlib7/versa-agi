# Make an image, audio, video or text file from a saved profile, now or on a schedule (Utility Models)

A utility profile is a saved recipe: one model, one fixed system prompt, one kind of output. A run makes a file and nothing else: no tools, no memory, no judgment. Use one when the same kind of file is wanted again and again. Work that needs thought stays with an agent.

In a cycle the tool is `agictl_utility`. It waits up to 900 seconds.

## Look

```bash
agictl utility model list --table
agictl utility model show <profile_id>
```

A model on this machine that makes pictures or video: read `local_media` before the first run.

## Run now

```bash
agictl utility run <profile_id> --dry-run
agictl utility run <profile_id> --vars '{"topic":"Q1 review"}' --input-files reports/q1.pdf,notes.txt
```

| Option | Meaning |
|---|---|
| `--vars` | JSON. Each `{{name}}` in the profile's system prompt is replaced |
| `--input-files` | Paths, comma separated. Each must be a kind of file the model accepts |
| `--output-dir` | Another folder for this run |
| `--task-id` | Run it for a utility task, as that task's assignee |
| `--dry-run` | Checks profile, model and inputs. Makes nothing |

- The reply names `output_dir` and `artifacts`. Take the paths from the reply; do not guess the folder.
- Look at an image with `agictl_view_image` and a video with `agictl_view_video`. Read a text file with `agictl_execute`.
- A person gets the file itself, never a path: `agictl message send <uid> "<text>" --media <path>`.

## Run on a schedule: a utility task

```bash
agictl task add "Weekly hero image" --due-date "YYYY-MM-DD HH:MM" --utility-task --utility-model <profile_id> --utility-input-files '["brand/ref.jpg"]' --utility-spawn-agent <agent>
```

| Option | Meaning |
|---|---|
| `--utility-model` | The profile. Required |
| `--utility-input-files` | A JSON array of paths |
| `--utility-output-override` | Another output folder for this task |
| `--utility-spawn-agent` | After a successful run, wakes this agent with the file paths in its prompt. Use it to check or send the result |
| `--utility-start-alert` | Also tells the Primary User when the run starts |

- Lifeline runs it at the due date with no agent cycle. The task ends `done`, or `blocked` when the run failed.
- **The Primary User gets a message at the end of every run, success or failure.** That is the default. Switch it off for a task with `agictl task update <task_id> --no-utility-stop-alert`.
- When the run fails, the agent whose task it is gets a notice from Lifeline in its inbox and wakes for it. The error is in `agictl task progress <task_id>`. After the fix, set the task going again: `agictl task update <task_id> --status planned --due-date "YYYY-MM-DD HH:MM"`.
- When the Primary User has switched Utility Models off, the tasks are frozen and nothing runs. Tell them; do not unfreeze.

## A run that takes long

When the tool answers "timed out after 900 seconds", the run may still be going.

1. Do not start it again. A second start is refused (`running`) or collides.
2. Look in the profile's output folder for a new file. If one is there, the run succeeded.
3. Nothing yet: note the folder in the task, `agictl task snooze <task_id> 5`, end the cycle. Look again on waking.
4. Start again only when no run is going and no file came.

## When a run is refused

| `code` | What to do |
|---|---|
| `not_found`, `disabled` | The profile is missing or off. COA adds or enables it (below) |
| `invalid_model` | The profile's model is not in the catalog or is disabled. COA: `agent_model_management` |
| `input_invalid` | A file is missing or of a kind the model does not accept. `agictl model modality-map show <catalog_key>` lists what it accepts |
| `output_mismatch` | The model cannot make this kind of output. COA changes the profile's model or its `--output-modality` |
| `no_driver` | Versa AGi has no way yet to get this kind of output from this model. Use another model. Do not retry |
| `running` | A run of this profile is going. Wait |
| `empty_response`, `output_invalid` | The model returned nothing usable. Try once more, then report |

A subagent that cannot fix it tells COA in one internal message: the profile, the `code`, the error text.

## COA: add or change a profile

You do this yourself. Ask the Primary User only for what only they have: a provider key ("Taking a secret from the owner" in `security_protocol`), or their word on a model that costs money per file.

```bash
agictl utility model add --id <profile_id> --label "<name>" --catalog-model <catalog_key> --output-modality image --system-prompt-file <file> --run-as-agent <agent>
agictl utility model update <profile_id> --enabled
agictl utility model update <profile_id> --catalog-model <catalog_key> --output-path <folder>
agictl utility model remove <profile_id>
```

- `--output-modality` is `text`, `image`, `audio` or `video`. The model's catalog `output_modalities` must include it.
- `--system-prompt "<text>"` in place of the file for a short prompt. `--config-json '<JSON>'` for model settings `local_media` names. `--disabled` adds it switched off.
- `--run-as-agent` is whose workspace a manual run writes into. Default `coa`. A task writes into its assignee's.
- `--output-path` is a folder inside that workspace.
- What kinds of file a model accepts: `agictl model modality-map show <catalog_key>`. To change it, write the map to a file and `agictl model modality-map set <catalog_key> --json-file <file>`; `agictl model modality-map reset <catalog_key>` puts the shipped map back, and `agictl model modality-map seed` gives every model without a map the shipped one.

## Neighbours

- A script on a schedule, with no model: `script_tasks`.
- Tasks, due dates, snoozing: `task_scheduling`.
