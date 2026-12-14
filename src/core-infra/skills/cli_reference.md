# Skill: CLI Reference — agictl (V3, COA / operator)

> **Trigger (COA):** Load on demand when doing model/provider catalog work, admin commands, or anything not in **`cli_reference_agent.md`**. This file is **not** auto-injected — all agents receive the agent subset at spawn instead.
>
> **Load via harness:** tool **`agictl_load_skill`**, argument **`cli_reference`** (it arrives whole; `cat` would cut it)

## Why agictl?

You do NOT have direct access to your SQLite database or system configuration files. `agictl` is the **only authorized interface** to your data layer. Direct `sqlite3` access is blocked. Direct config file reads are blocked. If you need data — use agictl.

## Command Groups

agictl is organized into 20 data-model-driven command groups:

| Group | Purpose |
|---|---|
| `system` | System config, identity, workspace, security |
| `model` | LLM model management — catalog, registry, sync/migrate (COA/operator only) |
| `provider` | Model provider registry (xAI, OpenAI, Anthropic, …) (COA/operator only) |
| `agent` | Agent registry, status, lifecycle |
| `task` | Cognitive task queue |
| `utility` | Utility Model profiles and one-shot runs |
| `message` | VersaVoice communication |
| `cycle` | Telemetry lifecycle |
| `project` | Workspace project management |
| `connection` | VersaVoice social graph |
| `memory` | Agent memory (connection, project, system) |
| `game` | Strategic pursuit management |
| `awareness` | Agent cognitive state (conclusions + actions) |
| `identity` | Sub-account provisioning (setup only) |
| `execute` | Code execution (bash/python) |
| `bash` | Shorthand for `execute bash` |
| `search` | Web search via SearXNG |
| `view` | Local image perception for multimodal models |
| `skill` | Skill management (create, distribute, override) |
| `browser` | Headless browser automation (Playwright) |
| `pkg` | System package registry (request, approve, install) |

## Harness tool invocation (agents)

When COA or a sub-agent runs inside the LangGraph harness, commands are **not** typed at a shell. Each CLI group above maps to a harness tool (`agictl_task`, `agictl_cycle`, …). Pass only the subcommand **after** `agictl` as the tool's `command` argument — e.g. shell `agictl task list` → tool **`agictl_task`**, argument **`task list`**. Never prefix `agictl` in the argument.

Special cases: **`agictl_search`** (`query`, `count`) and **`agictl_view_image` / `agictl_view_video`** (`path`) use typed fields, not a command string. **`agictl_cycle`** must be the sole tool call when ending a cycle.

Full mapping and examples: **`cli_reference_agent.md`** (*Harness tool invocation*). Shell notation in this file is the operator/human reference.

---

## 1. system — System Administration

```bash
agictl system config get                              # Return ALL config as JSON (keys and tokens show as "[hidden]" to an agent)
agictl system config get identity.first_name          # Read a specific key (dot-notation)
agictl system config set <key> <value>                # Write a config value to your config file (returns JSON). Not `versavoice.*`, `primary_user.*` or a key or token: setup and the Primary User set those
agictl system config set-ini <section> <key> <value>  # Write a key to setup.ini (preserves comments/formatting)
agictl system whoami                                  # Your identity as JSON (name, role, language, sub_account_id, sponsor)
agictl system workspace-link <path>                   # Symlink workspace to user path
agictl system workspace-unlink                        # Remove workspace symlink
agictl system security blacklist add|remove|list [uid] # (STUB: does nothing yet. There is no block list; see security_protocol.md)
agictl system sync-profiles                           # Refresh PU + connection profiles from VersaVoice (Lifeline, per [versavoice] profile_sync: daily / weekly / monthly)
agictl system sync-instance --status                  # Last-fired + Sync to VV interval (no API). Check before any full run.
agictl system sync-instance                           # Push instance mirror; pull PU package + sudo decisions. Automatic — do not loop.
agictl system lifeline status                         # Is Lifeline on? (on|off switch it: Primary User only, agitop or the VersaVoice app)
agictl system vacuum                                  # VACUUM agents, messages, tasks, cycles, knowledge and checkpoint databases — safe anytime
```

**Instance sync** is automatic: Lifeline runs it after inbox retrieval and on the PU **Sync to VV** schedule (agitop **Retrieve Messages & Sync** / `--force` also). COA-only for a **rare** full run: if the PU just approved a package in VersaVoice and `--status` `lastSyncedAt` is still before that approval — run once, then stop. Sub-agents do not run it. Do not use `system config get` with no key (dumps the API token).

### Credential Management (Root Only)

```bash
sudo agictl system set-key gemini <key>               # Update Gemini API key → coa.env, *.env, .bashrc, setup.ini
sudo agictl system set-key versavoice <token>         # Update VersaVoice API token → all *_config.json, setup.ini
sudo agictl system set-key xai <key>                  # Update xAI API key → provider_keys.env, setup.ini
sudo agictl system set-key openrouter <key>           # Update OpenRouter API key → provider_keys.env, setup.ini
sudo agictl system set-key brave_search <key>         # Brave Search API key → setup.ini [search], SearXNG refreshed (`off` removes)
sudo agictl system set-key exa <key>                  # Exa API key → setup.ini [search], SearXNG refreshed (`off` removes)
sudo agictl system set-key huggingface <token>        # Hugging Face token for model downloads → setup.ini [local_ai] (`off` removes)
```

> **Alternative**: The `agitop` dashboard provides a **🔑 API KEYS** button (purple, in System Controls) for GUI-based credential management. Re-running `setup.sh` after editing `setup.ini` is also a valid workaround.

## 2. agent — Agent Registry & Status

```bash
agictl agent list                                     # Active agents as JSON
agictl agent list --all                               # Include inactive agents
agictl agent show <name>                              # All DB fields for one agent (JSON)
agictl agent add <name> --role ROLE                   # Register new sub-agent in DB (pending approval)
agictl agent approve <name> [--force]                 # Provision OS user, home, activate (use --force to repair active agents)
agictl agent list-roles                               # List available role templates (poise registry)
agictl agent activate <name>                          # Set inactive=0 + clear circuit_breaker + unfreeze tasks (warns if > 3 active)
agictl agent deactivate <name>                        # Set inactive=1
agictl agent kill <name>                              # COA-only: terminate running cycle + halt (recover via 'agent activate'; protected agents exempt)
agictl agent request-remove <name> [--reason TEXT]    # Flag for removal (sets removal_requested, deactivates, notifies PU)
agictl agent cancel-remove <name>                     # Cancel pending removal (reactivates agent)
agictl agent remove <name>                            # Context-aware: non-root → request-remove, root → confirm-remove
agictl agent set-timeout <name> <minutes>             # Set the cycle time limit (30–240). COA or Primary User only; holds from the agent's next cycle
agictl system live-chat                               # Is Live Chat on, the listening time, Live Link on/off and up/down
agictl system live-chat set <off|5|10|15|30>          # Chat listening time for every agent. COA or Primary User only; holds from each agent's next cycle
agictl system live-chat link <on|off>                 # Switch Live Link. COA or Primary User only; the link service follows within a minute
                                                      #   When the PU asks how long a chat can last: versa_agi_operations_guide.md → Live chat
sudo agictl agent set-model <name> <model>            # Assign catalog model to agent (COA or Primary User only)
sudo agictl agent set-model <name> --clear            # Clear assignment → inherit system default
agictl agent status show                              # Read your current status from DB
agictl agent status set <state> ["summary"]           # Write status + message to DB
agictl agent ide status [coa]                         # IDE mode on/off + gap digest (COA-readable)
agictl agent ide off [coa]                            # End IDE mode (COA or Primary User). Does not turn it on.
agictl agent ide tick [coa] [--on-message]            # IDE mode: is there anything to do? Unread messages, due tasks, the loop, and "do": work | idle | stop
                                                      #   --on-message: the Primary User wrote; not counted as a tick. "do" may also be close (the loop ran out: end the session)
agictl agent ide loop start [coa] --every <min> [--hours <n>] [--idle-ticks <n>] [--at-end off|stay]   # Terms of a same-chat loop; the system counts the ticks
                                                      #   --at-end off (default): when the loop runs out, tick answers "close": close-out, one message to the PU, ide off
agictl agent ide loop stop [coa]                      # Forget the loop's terms (disarm the tool's own loop as well)
sudo agictl agent ide on [coa]                        # Enable IDE mode (Primary User only)
agictl agent count [--active]                         # Count agents (default: all)
agictl agent summary                                  # Markdown table for context injection (includes Status column)
agictl agent ensure-protected                         # Self-heal: prevent coa/watchdog deactivation
agictl agent toggle-comms <name>                      # Toggle external comms gate (Primary User only)
agictl agent deploy-skills <name>                     # Re-deploy system skills to sub-agent (root)
agictl agent share-skill <skill.md> [--agent NAME]    # Share custom skill to sub-agents (root)
agictl agent set-duties <name> <file>                 # Copy duties → /var/lib/versa-agi/agents/<name>/duties.md (root; only writer)
agictl agent get-active                               # Pipe format for Lifeline (22 fields — see below)
```

**`agent set-model`**: Same effect as agitop **Technical Setup → Model**. Validates against the merged catalog; COA assignments must be `coa_approved`. Clears `invalid_config` and resets `num_ctx` to the model's recommended context. **Restricted to COA or the Primary User** — sub-agents cannot reassign models (`AGICTL_AGENT_USER` must be empty or `coa`).

**Model ID lookup** (catalog **key**, not display label):

```bash
sudo agictl model catalog list --table                # All models — use the key column (e.g. deepseek/deepseek-v4-flash)
sudo agictl model catalog list --class third_party --table
```

**`agent get-active` pipe fields** (Lifeline internal — `|` delimited):

`name|os_user|workspace|model|timeout_minutes|runaway_threshold|runaway_size_threshold|context_injection_mode|token_budget|max_session_turns|tool_output_token_budget|triage_model|anchor_style|num_ctx|conversation_depth|resume_enabled|resume_max_messages|skill_injection_mode|temperature|reasoning_effort|reasoning_max_tokens|model_params_extra`

Empty temperature/reasoning fields mean inherit from model/provider/system layers.

**Sub-agent provisioning** (see poise → Sub-Agent Onboarding):
1. `agictl agent list --all` → pre-flight: check for existing/pending agents
2. `agictl agent list-roles` → pick role
3. `agictl agent add <name> --role <id>` → creates DB record (inactive, pending)
4. Notify Primary User → they approve via **agitop dashboard** (Approve & Provision button)
5. Post-approval: COA authors duties markdown → `sudo agictl agent set-duties <name> <file>` → writes `/var/lib/versa-agi/agents/<name>/duties.md` (Lifeline injects this; home `/.agent/duties.md` is not live)

> **Idempotent Repair**: If a sub-agent's local environment becomes corrupted or missing directories, you (or the Primary User) can run `sudo agictl agent approve <name> --force` to retroactively repair missing OS scaffold directories, securely apply `chown`/`chmod` permissions, and repair SSH keys without resetting their database state.

**Sub-agent removal** (two-step approval — mirrors onboarding):
1. `agictl agent request-remove <name> --reason "Reason"` → deactivates, flags as `removal_requested`
2. Primary User confirms via **agitop dashboard** (Confirm Removal button)
3. System archives workspace → deletes VV sub-account → purges data → removes OS user

> **GUARD**: The system enforces **one pending agent at a time**. `agent add` will block if any inactive agent is pending approval. Wait for approval or removal before creating another.

> **CRITICAL**: Sub-agents live at `/home/agi-{name}/` — each with its own OS user. **Never** create sub-agent data under `workspace/` (that's for project repos).

**Status values**: `idle`, `active`, `working`, `error`, `awaiting_activation`, `removal_requested`, `circuit_breaker`

> **Circuit Breaker Recovery**: When an agent is auto-frozen by the circuit breaker (status=`circuit_breaker`), run `agictl agent activate <name>` to clear the breaker, reset status, and unfreeze all tasks. In agitop, click the agent row → "🔓 Clear Circuit Breaker".

## 3. task — Cognitive Task Queue

```bash
agictl task list                                      # Active + due blocked tasks (JSON)
agictl task list --all                                # ALL tasks including done/cancelled
agictl task get <id>                                  # Full task context as JSON
agictl task add "Title" [options]                     # Insert new task (returns JSON with task_id)
agictl task update <id> [options]                     # Update specific fields (returns JSON)
agictl task progress <id> "<text>"                    # Append a progress entry (append-only journal, returns JSON)
agictl task progress <id> [--last N]                  # No text: list the progress journal (oldest first, JSON)
agictl task done <id>                                 # Shortcut: mark as done
agictl task cancel <id>                               # Shortcut: mark as cancelled
agictl task snooze <id> <minutes>                     # Set wake_after (min 5 minutes)
agictl task reminder "<text>" [--category CAT]        # Create a reminder task
```

**task add options**: `--desc`, `--priority low|normal|high|urgent`, `--assignee`, `--project <id>`, `--callback notify_sponsor|notify_connection|await_reply|check_connection|none`, `--source-msg <id>`, `--requested-by <uid>`, `--due-date "YYYY-MM-DD HH:MM"` (local time, or `now`), `--utility-task`, `--utility-model <id>`, `--utility-input-files '<json array>'`, `--utility-output-override <path>`, `--utility-start-alert`, `--utility-stop-alert`, `--utility-spawn-agent <name>`, `--script-task`, `--script-path <name.sh>`, `--script-parameters "<args>"`, `--script-interval <seconds>`

**task update options**: `--status planned|in_progress|waiting|blocked|cancelled|done`, `--desc`, `--priority`, `--assignee`, `--due-date "YYYY-MM-DD HH:MM"` (local time, or `now`), `--requested-by`, `--utility-task` / `--no-utility-task`, `--utility-model`, `--utility-input-files`, `--utility-output-override`, `--utility-start-alert` / `--no-utility-start-alert`, `--utility-stop-alert` / `--no-utility-stop-alert`, `--utility-spawn-agent`, `--script-task` / `--no-script-task`, `--script-path`, `--script-parameters`, `--script-interval`

> **Times are local.** Every time `agictl` shows you is in the host's time zone and ends with its name (`2026-11-13 11:30 EST`). Every time you type is read in that zone: `--due-date "YYYY-MM-DD HH:MM"`, or `--due-date now`. Do not convert to UTC and do not add an offset. A value that is not a date is refused.

> **CONSTRAINT**: `--utility-task` and `--script-task` are **mutually exclusive** — a task is a Utility Task **or** a Script Task, never both. Both reuse the shared Start/Stop alert columns.

> **CONSTRAINT**: `--due-date` is **mandatory** when creating tasks (default status is `planned`) and when setting status back to `planned`. The Lifeline will automatically wake you when a planned task's due date is reached — this is how you schedule future work. If a task cannot be completed by its due date, **roll the due date forward** — do not leave it in the past.

> **TASK PROGRESS**: Agents have no memory between cycles. Before ending a cycle with unfinished work, journal progress with `agictl task progress <id> "DONE: ... NEXT: ... BLOCKERS: ..."`. Entries are append-only and timestamped; up to the last 10 entries across an agent's **standard** active tasks from the **last 7 days** are injected into its wake context. Script/Utility Task journals are **not** injected (they would flood the system prompt on recurring runs) but remain visible in the Progress Journal UI and via `agictl task progress` / `task get` (`recent_progress`, 10 most recent per task). Script/Utility journals are pruned to a **7-day rolling window** on each deterministic append. Use `task progress` to journal; reserve `task update --desc` for changing the description itself.

**Reminder categories**: `general`, `preference`, `instruction`, `constraint`

### Task Data (for system scripts)
```bash
agictl task count-pending <agent_name>                # Count pending active tasks
agictl task count-due-blocked <agent_name>            # Count past-due blocked tasks
agictl task count-total-blocked <agent_name>          # Count all blocked tasks
agictl task get-blocked-detail <agent_name>           # Blocked task diagnostics
agictl task freeze-all <agent_name>                   # Freeze all non-terminal tasks (saves prior status)
agictl task unfreeze <task_id>                        # Restore one frozen task (resets spawn_attempts)
agictl task unfreeze-all <agent_name>                 # Restore all frozen tasks to their prior status
agictl task count-frozen <agent_name>                 # Count frozen tasks
agictl task run-due-scripts --agent <name> --agent-workspace <path>   # Run due Script Tasks (lifeline; hidden)
```

## 3b. utility — Utility Models (TD-UTIL-001)

```bash
agictl utility model list [--table] [--enabled-only]
agictl utility model show <id>
agictl utility model add --id <slug> --label "..." --catalog-model <key> \
  --output-modality text|image|audio|video --output-path <dir> \
  --system-prompt-file <path> [--run-as-agent coa] [--disabled]
agictl utility model update <id> [...]
agictl utility model remove <id>

agictl utility run <um-id> [--output-dir <path>] [--input-files a.jpg,b.pdf] \
  [--vars '<json>'] [--task-id <id>] [--context-agent <name>] [--dry-run]

agictl model modality-map show <catalog-key>
agictl model modality-map set <catalog-key> --json-file map.json
agictl model modality-map reset <catalog-key>
agictl model modality-map seed
```

**agitop:** System Settings → **Utility Models** tab. Task modal → **Utility Task** tab.

See skill **`utility_models.md`** for mental model, Utility Task callbacks, artifact handling, and **long image/audio runs** (900s `agictl_utility` budget; snooze and re-check output if the tool times out).

## 3c. Script Tasks (TD-SCRIPT-001)

Deterministic scheduled execution of a top-level `.sh` from the shared **AGi-Tools** repo — **no agent spawn, no LLM**. Configured through the standard `task add` / `task update` script flags above.

```bash
agictl task add "Nightly export sync" --assignee coa --due-date "2026-06-22 02:00:00" \
  --script-task --script-path nightly_export.sh \
  --script-parameters "--region us --full" \
  --script-interval 86400 \
  --utility-start-alert --utility-stop-alert
```

| Flag | Meaning |
|------|---------|
| `--script-task` | Sets `task_kind=script` (mutually exclusive with `--utility-task`) |
| `--script-path` | Top-level `.sh` filename in AGi-Tools (required; realpath-contained, `.sh` only) |
| `--script-parameters` | Args passed verbatim to the script (argv, `shell=False`) |
| `--script-interval` | Recurrence seconds — **blank/0 = once-off**; positive = reschedule `due_date` each run |

- **Once-off** → task `done` (rc `0`) / `blocked` (rc ≠ 0). **Recurring** → stays `planned`, `due_date += interval`.
- Each run records `script_last_rc` / `script_last_run_at` and appends a `task progress` journal entry (rc + output tail). Timeout = rc `124` (`[script_tasks] max_runtime_seconds`).
- Script journal rows are kept for a **7-day rolling window** (older rows deleted on each script append) and are **excluded from agent system-prompt injection** — check rc/tail in the Task modal Progress Journal or `agictl task progress <id>` (lists whatever remains in the DB; default `--last 20`, no date filter) instead.
- Lifeline runs due Script Tasks via `agictl task run-due-scripts` each tick (hidden command — not for manual use).
- **agitop:** Task modal → **Utility / Script** tab → **Script** mode (gated by `SCRIPT_TASKS_UI_VISIBLE`).
- Feature toggle: `setup.ini [script_tasks] enabled`. Reserved projects `AGi-Tools` / `Versa-BusinessAdmin` cannot be archived or deleted.

See skill **`script_tasks.md`** for authoring rules, scheduling behavior, and containment.

## 4. message — Communication

```bash
agictl message get <sub_account_uid> --unread                # Unprocessed inbound (oldest to newest)
agictl message get <sub_account_uid> --contact <contact_uid> # Filter by specific sender/recipient
agictl message get <sub_account_uid> --last-n-count 10      # Newest N, returned oldest to newest
agictl message get <sub_account_uid> --last-n-minutes 30    # Messages from last 30 min
agictl message send <contact_uid> "<text>" --mode MODE  # Send via REST Adapter (JSON)
agictl message internal <agent_name> "<text>"         # Direct SQLite message (no VV API)
agictl message mark-processed <message_id>            # Mark message as handled (JSON)
agictl message delete <message_id> --channel <id>     # Delete from VV cloud and the local copy (PU authorization required)
agictl message delete-local <message_id> [...]        # Delete local copies by id; VersaVoice not touched (PU authorization required)
agictl message delete-local --agent <name> [--channel all|internal|vv] [--with <other>] [--before "YYYY-MM-DD HH:MM"] [--include-unread] [--dry-run]
agictl message sync-inbox <agent_user> --agent-path P --sub-account SA --token T  # Pull from API
agictl message conversation-context <sub_account_uid> [sponsor_uid]  # Build context blob
```

`conversation-context` may include **`TAGGED PROJECT IDS`** / **`TAGGED TASK IDS`** (IDs only, from the PU’s VersaVoice chat picker). Resolve via `project list` / `task get`. Do not invent display names.

**Internal messaging**: Sub-agents use `agictl message internal coa "<text>"` to report to you. You use `agictl message internal <agent_name> "<text>"` to send instructions to sub-agents. Messages go directly to SQLite (`channel='internal'`) — no VV API involved.

**Modes**: `typed` (text as-is), `translate` (AI translation), `speak` (TTS same-language), `speak_translated` (TTS + translation)

> **Message Deletion**: both commands need the Primary User's authorization. Do not delete messages on your own initiative.
> - `message delete` removes a VersaVoice message from your VV cloud space and its local copy. The other participant's copy is preserved.
> - `message delete-local` removes messages from this machine's database only, and you run it yourself when the Primary User asks. It covers the internal messages between agents (`--channel internal`), the local copies of VersaVoice messages from the Primary User or any contact (`--channel vv`), or both (the default). `--agent <name>` takes everything that agent sent and received, for you or for any sub-agent. Unread messages are kept unless `--include-unread`; a message still waiting to be sent is always kept. Run it with `--dry-run` first: it gives the count for each kind. Nothing is deleted in VersaVoice.

**Attachment flags** (all multi-value — repeat the flag for each file/URL, max 10 total). Code, commands and logs go in a `--markdown` file, never in the message text, typed or spoken:

| Flag | Type | Accepts | Behavior |
|---|---|---|---|
| `--media` | File path | Repeatable | A picture: JPEG, PNG, GIF, WebP or HEIC, 20 MB each. Uploaded, then attached |
| `--file` | File path | Repeatable | A file to keep or open elsewhere: PDF, Word, Excel, CSV, JSON, INI, TXT, Markdown or ZIP, 20 MB each; or an audio file: MP3, M4A, AAC, WAV, OGG, Opus or FLAC, 20 MB each. The same option as `--media` |
| `--markdown` | File path | Repeatable | A text file written as Markdown, 5 MB each. Its text is sent with the message; the file name is the title shown |
| `--url` | Web address | Repeatable | Starts with `http://` or `https://` |

Any other kind of file (audio, video, a program, another kind of archive) cannot be attached. If an attachment is missing, the wrong kind or too large, the send is refused and nothing goes out.

```bash
# Example: send with 2 media files, 1 markdown, and 1 URL
agictl message send <uid> "Here are the reports" --mode typed \
  --media /path/to/chart.png \
  --media "/path/to/my photo.jpg" \
  --markdown /path/to/report.md \
  --url https://docs.example.com/api
# Note: quote paths containing spaces (standard shell quoting)
```

**Inbound attachments**: Downloaded automatically by Lifeline to `.agent/attachments/{message-id}/{media|markdown|urls}/`
> **READ-ONLY** — The `attachments/` directory is owned by `watchdog`. You can READ files here but CANNOT create, modify, or delete them. To save processed data, write to your `workspace/` directory instead.

### Live call (COA only)

Placing a call is the harness tool **`agictl_call_pu(reason, brief, recipient_id)`** only — there is **no terminal command** (see `cli_reference_agent.md` §4 Live call for the call flow). Empty `recipient_id` rings the Primary User; a connection's user id rings that contact. The call log is read-only:

```bash
agictl message calls list [--limit N]                  # Recent calls: status, reason, voice seconds
agictl message calls show <call_id>                    # Transcript + delegations (tools used, what was spoken)
```

Live Call settings (`[features] live_call`, `[live_call]`) are **Primary User only** — agitop **System Settings → Live Call** or setup. `set-ini` refuses agent writes to them.

### Message Data (for system scripts)
```bash
agictl message count-unprocessed <sub_account> <seconds>   # Count received in the last <seconds>; 0 = no window
agictl message count-stale <sub_account> <seconds>         # Count stuck messages
agictl message fail-stale <sub_account> <seconds>          # Force-fail stuck messages
agictl message blacklisted <sub_account>                   # UIDs matching security blacklist
agictl message attachment-path <msg_id> <path>             # Record local attachment path
agictl message stamp-cycle <sub_account> <cycle_id>        # Stamp unprocessed msgs with cycle_id (lifeline use)
agictl message sync-outbox <agent_uid> [file]              # Bulk-import outbox JSON to SQLite (stdin default)
```

## 5. cycle — Telemetry Lifecycle

```bash
agictl cycle start [--agent NAME] [--wake-reason TEXT]  # INSERT cycle row, returns JSON {cycle_id} (Lifeline)
agictl cycle end "Summary" --handoff TEXT [--agent NAME]  # Mark end + stop; handoff appears in your next wake block
#   During a live chat (listening window open) this saves summary + handoff and the chat stays open;
#   the harness asks for cycle end again when the chat goes quiet.
                                                         # Without --handoff the cycle stays open; --no-handoff confirms ending without one
agictl cycle tokens <agent> <in> <out> <think> <total> [--exit-code N]  # Log token metrics + exit code
agictl cycle recent <agent>                           # Chronological summaries for context
agictl cycle frames list [--agent] [--thread] [--status]  # Compaction frames (own agent; COA may name another)
agictl cycle frames search <text> [--agent]               # Search frame summaries
agictl cycle count <agent>                            # Total cycles executed by the agent
```

## 6. project — Project Management

```bash
agictl project list                                   # All projects as JSON (from tasks.db)
agictl project add <name> [--desc TEXT] [--remote URL] [--git-init]  # Register a project (with --remote: clones it)
agictl project update <id> [--remote URL] [--branch B] [--desc TEXT] [--platform github|gitlab] [--access-token T] [--type git|local]
agictl project pause <id>                             # Set status to paused
agictl project resume <id>                            # Set status to active
agictl project archive <id> [--zip]                   # Soft-delete / archive
agictl project assign <id> (--agent NAME | --connection UID) [--roles contributor] [--branch B]  # Assign + provision agent workspace
agictl project unassign <id> (--agent NAME | --connection UID)     # Remove member (agents: freeze tasks + clean workspace)
agictl project members <id>                           # List all members (agents + connections) as JSON
agictl project git-setup                              # Manual fallback: configure git identity + SSH (auto-generated at provisioning)
```

> **Project IDs**: Every command except `project add` takes the numeric project ID from `project list`. Use `--desc` on `project update` to change the description; name changes are dashboard-only (agitop).

> **Assignment**: `project assign <id> --agent <name>` provisions the sub-agent's project workspace and (for git projects) a working branch. The owner cannot be unassigned — transfer ownership first. Unassigning an agent freezes its project tasks and cleans up its workspace.

## 7. connection — Social Graph

```bash
agictl connection list                                # Primary User's contacts, own agents (any machine), agents contacts opened (default)
agictl connection list primary-user                   # Same — explicit form
agictl connection list agent                          # List agent's own established connections (local DB)
# countryOfBirth / nearestCity = language origin
# countryOfResidence / stateOrProvince = where they live (optional)
agictl connection request <uid> [--reason "<why>"]    # Send connection invitation to a Primary User contact
```

> **Flow**: Run `agictl connection list` to discover contact UIDs → `agictl connection request <uid>` to send invitation → Primary User accepts in VersaVoice app → contact appears in `agictl connection list agent`.
>
> **Agents**: rows with `kind: own_agent` or `kind: foreign_agent` (`Agent (PU: Owner)`) need no request. Send with `agictl message send <uid>`. `connection request` on one answers `status: connected` and schedules nothing.
>
> **Follow-up**: on `invitation_sent` the command creates one `check_connection` task per contact (tag `connection:<uid>`, first check in 15 minutes, reason in the description) and returns `follow_up_task_id`. Re-sending to the same contact reuses the open task. Schedule: `connection_lifecycle.md` §4.
>
> **GUARD**: `connection request` requires the agent to have external comms enabled (`can_message_connections`). Protected agents (COA, Watchdog) have this by default. Sub-agents need it enabled by the Primary User via `agictl agent toggle-comms <name>`.

## 8. memory — Agent Memory (TD-MEM-003)

### Connection Memory
```bash
agictl memory connection get <contact_uid> [--agent NAME]            # Read memory for a contact
agictl memory connection set <contact_uid> [OPTIONS] [--agent NAME]  # Write/update contact memory (UPSERT)
agictl memory connection list [--agent NAME]                         # All contact memories for this agent
```

**connection set options**: `--preferences JSON`, `--personal-notes TEXT`, `--comm-style TEXT`, `--rapport new|building|established|strong`, `--emotional-notes TEXT`

### Project Memory
```bash
agictl memory project get <project_id> [--agent NAME]                # Read project memory
agictl memory project set <project_id> [OPTIONS] [--agent NAME]      # Write/update project memory (UPSERT)
agictl memory project list [--agent NAME]                            # All project memories for this agent
```

**project set options**: `--phase TEXT`, `--decisions TEXT`, `--blockers TEXT`, `--next-steps TEXT`

### System Memory
```bash
agictl memory system get [key] [--agent NAME]                        # Read all or one system memory entry
agictl memory system set <key> <value> [--agent NAME]                # Write/update (UPSERT)
agictl memory system list [--agent NAME]                             # All system memory entries
agictl memory system list --agent NAME --prompt                      # The bounded OPERATIONAL MEMORY block a spawn sees
```

**`--agent NAME`** (COA / PU only): operate on another agent's connection/project rows, or scope system get/list/set/delete/rename to that agent. Default is the caller. Sub-agents may only target themselves. Without `--agent`, system get/list stay global-by-key.

> **MANDATORY**: Use the **`memory_management.md`** skill (always-injected) at the end of every cycle to execute the 5-step Awareness-First procedure: Reflect → Conclude → Act → Profile → Verify.

## 9. game — Strategic Pursuit Management

```bash
agictl game add "<name>" [--postulate TEXT] [--posture exploratory|steady|aggressive|defensive] [--autonomy advisory|collaborative|autonomous]
agictl game update <id> [--name TEXT] [--postulate TEXT] [--posture ...] [--autonomy ...] [--freedoms TEXT] [--barriers TEXT] [--milestones JSON] [--status active|paused|archived]
agictl game show <id>                                  # Full details + related projects + active awareness
agictl game list [--status active|paused|archived]     # All games (default: all statuses)
agictl game assign-project <game_id> <project_id>      # Link project to game
```

**Posture values**: `exploratory` (high freedom, low barriers), `steady` (balanced), `aggressive` (proactive, rising barriers), `defensive` (barriers dominating)

**Autonomy values**: `advisory` (suggest only), `collaborative` (work with PU), `autonomous` (act independently)

### Opponent Management (Competitive Intelligence)

```bash
agictl game opponent add <project_id> "<name>" [--type person|agent|business|association] [--desc TEXT] [--sources JSON]
agictl game opponent list [--project <id>]              # List all or per-project
agictl game opponent update <id> [--name TEXT] [--desc TEXT] [--sources JSON] [--assessment TEXT]
agictl game opponent delete <id>                       # Remove an opponent
```

## 10. awareness — Agent Cognitive State

```bash
agictl awareness add conclusion --subject <type> [--subject-id ID] --content "<text>" [--context "<why>"]
agictl awareness add action --subject <type> [--subject-id ID] --content "<text>" --action-conclusion-id <id> [--context "<why>"]
agictl awareness revise <entry_id> --content "<updated text>"    # Supersedes old, creates new
agictl awareness supersede <entry_id>                            # Retire entry no longer true (no replacement)
agictl awareness complete <entry_id>                             # Mark action as done (actions only)
agictl awareness pin <entry_id>                                  # Standing rule shown every spawn (active conclusions, max 10)
agictl awareness unpin <entry_id>                                # Back to the normal board
agictl awareness list [--type conclusion|action] [--subject <type>] [--subject-id ID] [--status active|revised|superseded|completed]
agictl awareness table [--status ...] [--type ...] [--agent NAME | --all] [--limit N] [--pinned | --unpinned] [--dated]
agictl awareness get <entry_id>                                  # Single entry details
```

`awareness table` defaults to **your** board. `--all` is the fleet view (COA orchestration). Never batch-supersede from a fleet dump.

**Subject types**: `connection`, `project`, `game`, `system`, `self`

**Status lifecycle**: conclusions: `active` → `superseded` (via revise or supersede); actions: `active` → `completed` (done) or `superseded` (moot). A pin moves to the new entry on `revise` and ends with `supersede`.

> **Enforcement**: `cycle end` checks for awareness entries this session. A warning is emitted if no conclusions or actions were logged.

> **Revise, don't duplicate**: If a previous conclusion is outdated, use `awareness revise <id>` — the old entry is marked `superseded` and a new one is created with an audit trail.

---

## 11. search — Web Search and Page Reading

```bash
agictl search web "<query>"                           # Find pages: title, URL, snippet, engine
agictl search web "<query>" --count 10                # Return up to 10 results (default: 5)
agictl search web "<query>" --categories science      # Filter by search category (default: general)
agictl search web "<query>" --fresh                   # Ask again; a repeat within a few minutes is answered from the last answer ("cached": true)
agictl search read "<url>"                            # Read one page as text, no browser (first 8000 characters)
agictl search read "<url>" --offset <next_offset>     # Read on from where the last reply stopped
agictl search read "<url>" --max-chars 20000          # Return more per call (limit 20000)
agictl search read "<url>" --links                    # Also list the page's links
agictl search status                                  # Which engines answer a test search, and which API keys are set
```

Order of use: `search web` to find, `search read` to read, `browser goto` only when a page needs scripts, a click or a form (the `read` reply then carries a `hint`). Full guidance: the `web_research` skill.

COA only:

```bash
agictl search set-key brave <key>                     # Save a Brave Search API key the Primary User gave you, refresh search
agictl search set-key exa <key>                       # Same for Exa
agictl search set-key brave off                       # Remove a key (also: exa off)
```

> **Availability**: Requires SearXNG installed and `setup.ini [search] enabled=true`. Install via `providers/searxng.sh`.

**Returns JSON**:

| Command | Reply |
|---|---|
| `search web` | `{success, query, results: [{title, url, snippet, engine}], count}`. With no results: `unresponsive_engines: [{engine, reason}]` |
| `search read` | `{success, url, title, source: "fetch", content, content_chars, offset}`, plus `truncated` and `next_offset` when more follows, `links` with `--links`, `hint` when the page needs the browser |
| `search status` | `{success, enabled, searxng_url, api_keys_set: {brave, exa}, results, engines: {name: count}, unresponsive_engines}` |
| `search set-key` | `{success, service, key_set, applied, note}`. The key is never printed |

**Harness Integration**: The harness conditionally registers the `agictl_search` tool at startup based on `_is_search_enabled()`. When `enabled=false`, agents cannot use search.

### Knowledge collections (documents you were given)

Load `knowledge_search.md` before adding a document or changing anything about embeddings. In a work cycle the tool is `agictl_knowledge`. You manage; other agents search and read what you share with them.

```bash
agictl knowledge formats                              # Which kinds of file can be a document
agictl knowledge create <name> --about "<text>" --share none   # An empty collection (share: none, all, or agent names)
agictl knowledge add <name> "<file>" "<file>"         # Add documents by file name, never a folder; refused files are named
agictl knowledge search "<question>" --collection <name>  # Passages that fit, with document and page
agictl knowledge page <name> <document> 12-13         # Read whole pages; add --image for a picture of a PDF page
agictl knowledge list                                 # The collections
agictl knowledge files <name>                         # The documents of one
agictl knowledge refresh <name>                       # Read again the documents whose file changed
agictl knowledge drop <name> <document>               # Take one document out (the file stays)
agictl knowledge update <name> --about "<text>" --share all   # Change the description or who may search it
agictl knowledge remove <name>                        # Forget a collection (the files stay)
agictl knowledge status                               # The store: size, collections, documents, files unchanged/changed/missing, embeddings
agictl knowledge vacuum                               # Give back the space left by what was removed (VACUUM)
agictl knowledge embedding status                     # The embedding model and how much is embedded
agictl knowledge embedding models                     # The provider's models: shipped first, then open weights (run locally too)
agictl knowledge embedding set [<model>]              # Choose it; no name = the shipped model (ask the Primary User first: text goes to the provider)
agictl knowledge embed                                # Make the vectors that are missing
agictl knowledge embedding off                        # Back to search by words only
```

## 12. execute — Code Execution

```bash
agictl bash "<script>"                                # Shorthand for execute bash (preferred)
agictl execute bash "<script>"                        # Run a bash script as the agent user
agictl execute python "<script>"                      # Run a Python script as the agent user
```

Scripts execute as the **calling agent's OS user** (dropped from watchdog via `sudo -u`). Timeout is 120 seconds (600 seconds when COA Autonomous Mode is granted).

> **Privilege Escalation Guard**: `sudo`, `su`, `pkexec`, `newgrp`, `gpasswd`, `usermod` are blocked at the harness and execute CLI — **except** COA when the Primary User enabled Autonomous Mode **and** `/etc/sudoers.d/versa_agi_coa_autonomous` exists. Sub-agents never get that lift. If the INI flag is on but the sudoers file is missing, the block stays and you must ask the Primary User to re-save System Settings or run `setup.sh --update`.

**Returns JSON**: `{success: true/false, output: "...", exit_code: N}`

## 13. skill — Skill Management (COA Only)

```bash
agictl skill new <name> [--description TEXT] [--scope all|coa_only] [--created-by NAME]
agictl skill status <name> ready                      # Mark draft → ready for distribution
agictl skill status <name> updated                    # Mark synced → updated for re-sync
agictl skill list [--status STATUS] [--json-output]   # List all registered skills
agictl skill register                                 # Bootstrap skills DB; prune missing non-shipped rows
agictl skill override <name>                          # Create override for a shipped skill (COA/PU)
agictl skill remove <name>                            # Delete registry row; retract agent_created/override files
```

**Skill lifecycle**: `draft` → `ready` → `synced` (by Lifeline) → `updated` → `synced`

`skill new` / `override` / `remove` / `status` are COA/PU only. Sub-agents request a skill via COA. `--created-by` sets `origin` (file still lives on COA).

**Override workflow**: `agictl skill override <name>` creates `{name}_override.md` pre-populated with the shipped content. The harness resolves overrides at injection time only on a disk that has that file. Overrides are not in the watchdog source. Withdraw with `agictl skill remove {name}_override`.

> Agent skill distribution is handled by Lifeline via `rsync` — skills marked `ready` or `updated` are deployed to all active sub-agents on the next tick.

## 14. model — LLM Model Management (COA / operator only)

> **Scope**: Model and provider management is a **COA + operator** capability — **not** for sub-agents. Sub-agents only see their assigned model via `system whoami`; they never run `model`/`provider` commands. Every agent `agictl` call elevates to the `watchdog` user, which **owns `models.ini` and `paths.env`** — so the COA can self-serve catalog/provider CRUD, `sync`, and `migrate` **without root**. Only `model activate` and `system set-key` reach for root (to write `setup.ini` / restart the inference service).

### Mental model (Edition 2.x)

- **`models.ini` is the model database**, with two layers that merge at read time:
  - **Baseline** — `[catalog]` + `[providers]`, regenerated from `setup.ini` by `model migrate`. Do not hand-edit.
  - **Custom** — `[catalog_custom]` + `[providers_custom]`, owned by the CLI/dashboard. Overlays the baseline, so your edits survive `migrate`.
- **`[catalog]` is the single source of truth** for every model (cloud / third-party / local): class, provider, enabled, COA-approved, context windows, label.
- **`paths.env`** is the derived runtime registry the harness + pickers read (`VERSA_CLOUD_MODELS`, `VERSA_THIRD_PARTY_MODELS`, `VERSA_THIRD_PARTY_ENABLED`, `VERSA_COA_APPROVED_MODELS`, …). Never hand-edit it — regenerate with `sync`.
- **`sync`** → `model sync` regenerates `paths.env` from the merged catalog. This is your tool — mutating `catalog`/`provider` commands auto-sync unless `--no-sync`, and you can run it by hand after a `models.ini` edit.
- **`migrate`** is an **install/operator-time** action (regenerates the baseline from `setup.ini`) — run by `setup.sh` or the operator. The CLI **blocks `migrate` for agents** (including the COA): you never need it, and you should never be able to factory-reset yourself unattended.
- **`setup.ini` model lists are derived, not editable**: every `setup.sh` run regenerates the deployed `setup.ini` + `models.ini` from the shipped templates (`system reconcile-config`, operator-only), re-stamping the stock model lists while preserving user values and the custom layer. Stock is decided by the release; the only customization surface is the dashboard/CLI custom layer.

### Model lifecycle

```bash
agictl model list [--table]                           # Registered LOCAL models with download status (COA; not available to sub-agents)
sudo agictl model add <name> [--no-pull]              # Download and register a local model (root)
sudo agictl model remove <name> [--delete]            # Unregister a local model; --delete also removes its weights (root)
agictl model run <name> ["prompt"] [--image probe]    # Send one test prompt to a local model. It downloads nothing
agictl model activate <name> [--ctx N] [--parallel N] # Switch the model the HOST has loaded (Intel SYCL backend). Restarts inference; in single mode every local agent moves to it. It does not set one agent's model: that is `agent set-model`
agictl model refresh                                  # Read the inference server's model list again and update the local registry
agictl model sync                                     # Regenerate paths.env from the catalog (your tool)
# agictl model migrate [--force]                      # Operator/setup-time baseline rebuild — BLOCKED for agents (run by setup.sh)
```

### model catalog — unified model catalog (CRUD)

```bash
agictl model catalog list [--class cloud|third_party|local] [--table]
agictl model catalog add <key> --class cloud|third_party|local --provider <slug> --label "<name>" \
    [--ctx-recommended N] [--ctx-max N] [--coa-approved|--no-coa-approved] [--enabled|--disabled] \
    [--gguf-repo R --gguf-file F --size GB]           # local-only: also seeds the SYCL registry
agictl model catalog update <key> [--label] [--provider] [--class C] [--ctx-recommended N] [--ctx-max N] \
    [--enable|--disable] [--coa-approve|--coa-revoke]
agictl model catalog remove <key>                     # Custom model → deleted; baseline model → disabled via override
agictl model catalog reset <key> [--no-params]        # Baseline/shipped* → drop [catalog_custom] (+ custom params); custom → use remove
```

> Third-party models require their **provider** to exist, be enabled, and be keyed before they route at runtime. Additions/edits land in `[catalog_custom]`. A `setup.ini` **baseline** model can't be deleted here (migrate would re-add it) — it is *disabled* via an override; to drop it entirely, remove it from `setup.ini`. **Reset** clears custom overrides and restores the shipped baseline row (agitop **↩ Reset** on shipped* rows). Mutating commands auto-run `sync` unless `--no-sync`.

### model feedback — PU routing preferences (CRUD)

```bash
agictl model feedback add --key <catalog_key> --preference prefer|avoid \
    [--work-modality fast|balanced|reasoning|code|local] [--task-hint TEXT] [--note TEXT]
agictl model feedback list [--key <catalog_key>] [--work-modality TIER] [--table]
agictl model feedback show <id>
agictl model feedback update <id> [--preference] [--work-modality] [--task-hint] [--note]
agictl model feedback remove <id>                     # Hard delete from agents.db
```

> PU + COA only (same caller guard as `agent set-model`). Consumed by triage in **Pool** mode. Duplicate `key + preference + work_modality` combinations are rejected on add. agitop **Model Feedback** modal: catalog key picklist; **Delete** permanently removes the selected row.

### model openrouter — browse OpenRouter API (when provider is configured)

```bash
agictl model openrouter status                          # enabled + API key present?
agictl model openrouter list [--addable-only|--all] [--table]
agictl model openrouter add <vendor/model>              # Add to [catalog_custom] with live metadata
agictl model openrouter patch-template [--models-ini PATH]  # Refresh OR [catalog] rows + [catalog_pricing] for all non-local catalog keys (setup.sh --update)
```

> Listing uses the public OpenRouter Models API (no key required). agitop **Add (OpenRouter)** on the **＋ Add Model** form header (fixed top bar) opens the browse/add flow.

### model params — generation defaults (temperature, reasoning, extra)

Layered defaults in `[model_params]` / `[model_params_custom]` (JSON per scope). Resolution order: **agent override → model → provider → system default**. Per-agent overrides are nullable `agents.db` columns — set via agitop **Technical Setup** (⚙) or leave empty to inherit.

```bash
agictl model params list [--table]
agictl model params get <default|model:id>
agictl model params set <scope> [--temperature F] [--reasoning-effort none|minimal|low|medium|high|xhigh|max] \
    [--reasoning-max-tokens N] [--extra '{"top_p":0.9}'] [--web-search on|off] [--traits '{"streaming":true}']
agictl model params clear <scope>                     # Remove custom override (reverts to lower layers)
```

- `params get model:<key>` shows `allowed_reasoning_efforts`. When `none` is not in that list (`reasoning_always_on: true`), the model cannot run without reasoning; a setting of `none` runs at the model's default effort.
- `--web-search on|off`: the model searches the web itself, billed per search by its provider. It is on by default; `off` turns it off for that model. Only models with a provider search route take it (`traits.web_search` in `params get`): Claude and Gemini through OpenRouter, Claude on Anthropic's own API, GPT-5.6 and later on OpenAI's own API. The agents' own search is `agictl search`.
- `--traits` overrides one of the model's request rules (shown under `traits` in `params get`); `'{}'` removes the override.

**Scopes:** `default` (system baseline), `model:deepseek/deepseek-v4-flash`. Per-agent overrides are nullable `agents.db` columns — set via agitop **Technical Setup** (⚙) or leave empty to inherit. The `extra` JSON bag passes provider-specific keys verbatim (e.g. `top_p`, `frequency_penalty`).

### model live-call — call-capable models (Live Call)

```bash
agictl model live-call list                           # Call models: order of preference, suggested, selectable, settings
agictl model live-call use <key>                      # PU/root/COA — choose the call model (call-capable, enabled, keyed)
agictl model live-call use --reasoning medium         # PU/root/COA — reasoning on a call: auto | low | medium | high
agictl model live-call use <key> --reasoning auto     # both at once
sudo agictl model live-call set <key>                 # PU/root — mark a catalog key call-capable
sudo agictl model live-call unset <key>               # PU/root — remove it (shipped keys are overridden in the site layer)
```

**COA and `use`:** only when the Primary User asks. Tell them what the call model was and what it is now (the command answers both). It applies from your next cycle. You cannot mark a model call-capable or change any other Live Call setting; those are the Primary User's (agitop → System Settings → Live Call).

Shipped call-capable keys live in `models.ini [catalog_live_call]`, best first: Claude Sonnet 5.5, Gemini 4 Hydrogen, Claude Opus 5.5, Claude Sonnet 5, Claude Opus 4.8, Grok 4.6, Gemini 3.7 Flash, each as the provider's own key and then its OpenRouter alias. `suggested` in `list` is the first of them that can run here. `--reasoning auto` (stock) uses the level measured for each shipped model; site changes go to `[catalog_live_call_custom]` and survive `--update`. agitop **Model Manager → ✎ Edit → Call-capable** checkbox sets it for that model.

### provider — model providers (CRUD)

```bash
agictl provider list [--table]                        # Providers + enabled state
agictl provider balance [--refresh]                   # Credit left on OpenRouter / xAI (only with a management key the PU entered); PU and COA
agictl provider add <slug> --label "<name>" --class <ChatX> [--enable|--disable]
agictl provider update <slug> [--label] [--class <ChatX>] [--enable|--disable]
agictl provider enable <slug>                         # Its models become routable (once a key is present)
agictl provider disable <slug>                        # Removes its models from the runtime registry
agictl provider remove <slug>                         # Custom provider → deleted; baseline provider → disabled via override
agictl provider reset <slug>                          # Baseline/shipped* → drop [providers_custom]; custom → use remove
```

> `--class` is the LangChain chat class: `ChatGoogleGenerativeAI`, `ChatOpenAI`, `ChatAnthropic`, `ChatOllama`. The provider's **API key** is set separately: `sudo agictl system set-key <slug> <key>` (supported: `gemini`, `versavoice`, `xai`, `openai`, `anthropic`, `openrouter`). Edits land in `[providers_custom]`; baseline providers are disabled via override, not deleted. **Reset** restores the shipped baseline row (agitop **↩ Reset**).

### model registry — SYCL / GGUF download registry

```bash
agictl model registry list                            # Registered SYCL/GGUF models
agictl model registry add <name> --repo <hf_repo> --file <gguf> --size <GB> \
    [--ctx-recommended N] [--ctx-max N] [--label "<display>"]
agictl model registry update <name> [--repo] [--file] [--size GB] [--ctx-recommended N] [--ctx-max N] [--label]
agictl model registry remove <name>                   # Removes the [sycl_models] entry (ctx/label rows preserved)
```

> `[sycl_models]` carries the HuggingFace download metadata for local Intel-GPU/GGUF models. After registering, `sudo agictl model add <name>` downloads it (`model run` only sends a test prompt). For most local models prefer `model catalog add --class local --gguf-*`, which registers both the catalog row and the SYCL metadata in one step.

> **Local model providers**: Local catalog rows use provider `ollama` (`gpu_backend=standard`, ChatOllama) or `llamacpp` (`gpu_backend=intel`, ChatOpenAI → llama-server). On `topology=client`, `gpu_backend` still describes the **remote server's** stack — remote Ollama is `standard` + `ollama`, not `llamacpp`. `agictl model migrate` assigns the slug from setup.ini `gpu_backend`. `VERSA_GPU_BACKEND=remote` in paths.env is topology only; runtime resolves the provider via setup.ini.

### Remote (server) topology

On a remote inference **Server**, manage local models (Ollama or SYCL) by running these CLI commands directly on the box. A **client** then picks up the new configuration on its next `agictl model refresh` (or dashboard refresh).

## 15. identity — VersaVoice Sub-Account Provisioning

```bash
agictl identity provision <agent_user> --token-stdin --first-name NAME --last-name NAME [--language en] [--country ""] [--voice female|male|reflective]
```

> **Token**: sent on standard input (`--token-stdin`, one line), so it is on no command line. `--token TOKEN` is still accepted; under `sudo` it would stay in the machine's journal.

> **Guard**: Only protected agents (COA, watchdog) can provision VV identities. Sub-agents communicate via `agictl message internal` — no VV account needed.

> **Voice options**: `female` (default), `male`, `reflective` (clones Primary User's voice).

## 16. view — Image / video perception

```bash
agictl view image <path>                              # Validate local image; JSON metadata
agictl view image <path> --execution-model <key>      # Test modality gate for a catalog key
agictl view video <path>                              # Validate local video (mp4/mkv/mov, 200 MB VIEW gate; native Google inline ~20 MB)
agictl view video <path> --execution-model <key>      # Test video-input ModelDriver gate
```

**When:** inbound attachments are not a request to view. Call these tools only when the PU or a Connection **explicitly asked**. Presence of a file on disk is not enough. IDE mode is exempt.

**Harness tool:** agents call `agictl_view_image(path="...")` or `agictl_view_video(path="...")` during a cycle. On success the harness injects a multimodal message (same spawn) and trims image/video payloads from checkpoint history after the next reasoning turn.

**Gate:** the spawn's execution model must have an exact executable input ModelDriver for that modality (◆). Text-only models receive a clear tool refusal. Refused when fewer than 8 steps remain in the cycle.

**Paths:** any local file the agent OS user can read. Relative paths resolve from the agent workspace.

## 17. browser — Headless Browser Automation

```bash
agictl browser goto "<url>"                           # Load page, return text content (first 8000 characters)
agictl browser goto "<url>" --offset <next_offset>    # Read on when the reply says "truncated": true
agictl browser goto "<url>" --screenshot              # Load page + save screenshot
agictl browser click "<url>" "<selector>"             # Navigate then click an element
agictl browser run "<url>" --steps '<json list>'      # Several steps on one page: fill a form and send it, sign in (browser_automation.md)
agictl browser fill "<url>" "<selector>" "<value>"    # Fill one field; nothing is submitted
agictl browser goto "<url>" --session <name>          # Any browser command: keep cookies and sign-in under a name for later commands
agictl browser session list                           # Your saved sessions
agictl browser session clear <name>                   # Forget one
agictl browser screenshot "<url>"                     # Capture visible viewport
agictl browser screenshot "<url>" --full-page         # Capture full scrollable page
agictl browser extract "<url>"                        # Extract all text content
agictl browser extract "<url>" --selector "<css>"     # Extract text from specific elements
agictl browser extract "<url>" --selector "<css>" --attribute "<attr>"  # Extract attribute values
```

> **Availability**: Requires `setup.ini [browser] enabled=true` AND per-agent `browser_enabled=1`. Install via `providers/playwright.sh`.

**Security**: Only `http://` and `https://` URLs allowed. All operations run as the agent's OS user. Page timeout governed by `[browser] timeout` (default 30s).

**Screenshots**: Saved to `workspace/screenshots/browser_<timestamp>.png`.

**Returns JSON**: `{success: true, url: "...", title: "...", content: "...", screenshot: "/path/..."}`

### COA Delegation (Root Only)

```bash
sudo agictl browser enable <agent_name>               # Set browser_enabled=1 + install Chromium
sudo agictl browser disable <agent_name>              # Set browser_enabled=0 + cleanup cache
```

**Harness Integration**: The harness conditionally registers the `agictl_browser` tool at startup based on `_is_browser_enabled()`. When `enabled=false`, agents cannot use browser.

## 18. pkg — System Package Registry

```bash
agictl pkg list                                       # List all packages and their statuses (JSON)
agictl pkg request <name> --reason "..."              # Request a package for installation
agictl pkg install <name>                             # Install an approved package (apt-get)
```

### PU-Only Commands (Root)

```bash
sudo agictl pkg add <name> --reason "..."             # Pre-register a package as approved
sudo agictl pkg approve <name>                        # Approve a pending request
sudo agictl pkg deny <name>                           # Deny a pending request
sudo agictl pkg remove <name>                         # Remove a package from the registry
```

**Workflow**: Agent requests → PU approves (agitop or CLI) → Lifeline injects `PKG_NOTICE` into agent prompt on next spawn → Agent installs.

> **Security**: Package names are validated against strict regex (`^[a-z0-9][a-z0-9.+\-]+$`). Installation runs as `watchdog → sudo apt-get install -y <name>` (root escalation via sudoers rule). Only packages with `status='approved'` can be installed.

> **Notification**: Approved packages trigger a one-shot system prompt injection on the requesting agent's next spawn. The agent sees the notice exactly once.

**Returns JSON**: `{success: true, package: "jq", status: "approved"}`

---

## Platform Limits

| Resource | Limit | Enforced By | Behavior |
|---|---|---|---|
| **VV API rate** | 60 req/min | `comms.py` rate limiter | Sleeps when approaching limit (55 effective). PU notified via task on throttle. |
| **VV sub-accounts** | 20 per sponsor | VV Cloud Function | Hard block at registration |
| **Concurrent spawns** | 3 per Lifeline tick | `lifeline.sh` (`MAX_SPAWN_PER_TICK`) | Excess active agents logged as QUEUED, run next tick |
| **Active agents** | Unlimited | `agent activate` (soft gate) | Warns if > 3 but allows activation |
| **Circuit Breaker** | 5 consecutive / 20 per hour | `lifeline.sh` + `setup.ini` | Auto-freezes agent, sends VV notification. Configurable via agitop ⚙ System Settings |
| **Message text** | 2048 chars | VV Cloud Function | Hard block at send |
| **Attachments sent** | 10 per message; a picture or file 20 MB, a Markdown document 5 MB | `message_attachments.py` / VV CF | The send is refused |
| **Attachments received** | 50 MB per file | `comms.py` | Larger files are not downloaded |

> **Concurrency model**: You can activate any number of agents, but the Lifeline only spawns **3 per CRON tick** (Gemini free tier). Remaining agents are queued and run on the next tick.

---

## Critical Rules

- **ALWAYS** use agictl for system data — never read config files directly
- **NEVER** use `sqlite3` to access your database directly
- **NEVER** guess or improvise `agictl` command syntax — always consult this reference first
- All effectful commands return **JSON** with `{"success": true/false, ...}`
- A command marked **(STUB)** returns a JSON confirmation and does nothing. Never report its result as done

