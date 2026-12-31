# Roadmap

## Implemented

### Agent engine

- **LangGraph harness** — typed Pydantic tools, `stream()` execution, structured telemetry.
- **System prompt hierarchy** — WHO→WHY→WHAT→OPERATIONAL→MEMORY→HISTORY.
- **Cross-cycle checkpointing** — SQLite `SqliteSaver`; rolling chat history is on by default for a new agent (`resume_enabled=1`).
- **Task triage** — pre-graph classification, skill selection, behavioral directives (not prescribed CLI).
- **Hybrid skill injection** — `hybrid` / `full` / `lazy` per agent.
- **Context window** — `pre_model_hook` trim; conversation depth per agent.
- **Budget warnings** — 80% / 95% HumanMessage; hard stop at 100%.
- **Time limit** — per agent, 30–240 min (default 90). At the limit the harness closes the cycle with a summary and a handoff, and the next spawn resumes the same thread. A message or call from a person starts the count again, so a chat in use is not cut; a cycle is never longer than 4 hours.
- **Time warnings** — at 15 and 8 minutes before the time limit, earlier when the agent's steps are slow.
- **Check-in** — every 30 minutes of a cycle: a line in the cycle log and a prompt to journal task progress.
- **Local AI** — three runtimes: Ollama chat (NVIDIA/AMD), Docker SYCL chat (Intel ARC), `sd-cli` media (`local_media` paint). LTX video is **experimental** (parked; **>64 GB VRAM**). Matrix: [Local AI support](local-ai-support.md).
- **Cloud providers** — vendor-agnostic catalog (`class=cloud`) via `provider_runtime` (Google, xAI, OpenAI, Anthropic, OpenRouter). Exact ModelDriver bindings for non-text (◆ / ◇).
- **Web search** — local SearXNG (`agictl search web`) over Google, Bing, DuckDuckGo, Brave, Qwant and Yahoo; optional Brave and Exa API keys from the dashboard or through COA ([Credentials](credentials.md)).
- **Local time everywhere** — times are stored in UTC and shown and typed in the machine's zone, for people and agents alike.
- **Update notes for COA** — after an update COA gets a one-time note per release: the maintenance the update needs, and what to tell the Primary User.
- **Page reading** — `agictl search read` returns the readable text of a page without starting a browser; agents search, then read, and use the browser only when a page needs it.
- **Headless browser** — Playwright Chromium (`agictl browser`). Returns the whole page text and pages long text, waits for scripts to settle, presents as desktop Chrome.

### Infrastructure

- Subagent OS isolation (`agictl agent add/remove`).
- Skill lifecycle in `agents.db` (`scope` `all` | `coa_only`); Lifeline distribute; overrides.
- Skill asset directories via `rsync --delete`.
- File Monitor (parked `inotifywait`).
- Spawn prompt task injection.
- Poise templates in `/etc/versa-agi/poise/`.

### Safety

- Circuit breaker, halt, flood guard, overdue auto-freeze.
- Runaway monitor — output growth in the last 15 minutes.
- Stall timer — a cycle with no model reply for 10 minutes (20 on a local model) is stopped.
- Repeated-call stop — the same tool call with the same result: agent told at 3, cycle closed at 6.
- Privilege escalation guard at the harness.
- **COA model hold** until first-login assign (catalog `coa` flag — not a setup.ini allowlist).
- COA autonomous mode (`[coa] autonomous=true`) — off by default.

### Observability and comms

- agitop Mission Control; token totals; thread manager; live cycle log.
- Per-agent history reset in agitop — drain threads with their summary frames; purge one agent's cycle logs and cycle history.
- VV rate limiter; VV-gated routing; local messaging; message delete; two-step removal.
- 403 / quota Provider alerts to the Primary User.
- **Live voice calls** — COA calls the Primary User in the VersaVoice app (OpenAI GPT-Live voice; the harness answers every request with COA's tools). Ringing in foreground and background, missed calls, transcript + summary in `messages.db calls`, agitop Settings → Live Call. Setup: [README](../README.md#optional-live-voice-calls). Call length 5 / 10 / 15 / 25 / 45 / 60 min with a spoken 5-minute notice.
- **Live chat** — after a person writes, the agent's cycle stays open and answers new messages within seconds until the chat is quiet (agitop Settings → Live Chat: Off / 5 / 10 / 15 / 30 / 45 min, default 30). Primary User first; several people per agent; at most 20 listening agents per Primary User with the link up, 5 without it; a task that comes due is handed to the agent between its replies; graceful **End chat** (agitop or `agictl agent chat-close`). Setup: [README](../README.md#live-chat).
- **Agent status and activity in VersaVoice** — every cycle reports start and end; chat status line (resting / waking / working / here); status icon and ACTIVITY on agent cards (all-time cycles, 48-hour busy graph, outcomes, last 20 cycles), with past cycles filled in once from the machine's history.

### Operations

- `versa-agi-backup` / restore; `agictl system set-key` + API Keys modal.
- Skills hardening; local concurrency gate; database vacuum; system package registry.
- **Email for agents** — read, send, answer and file the mail of a mailbox over IMAP and SMTP; the mailbox's settings in a credential record of Organization or Versa Business Admin.
- **Contact Watch** — a program with no model that tells the Primary User when named people write, flags first-time senders, and sends a daily and a weekly summary.
- **Printing** — text and PDF to a network printer; the agent asks first, with a page limit.
- **GitHub** — an agent signs in to the Primary User's GitHub account with a token or a one-time code (`gh`, installed by setup); projects are cloned from or linked to a repository; agents commit and push on their own branch, open pull requests, and read issues and build results.
- **Project skills** — each project carries an index of its state documents and a project skill, given to the agent that works on it; a `General` project holds tasks that belong to no project.
- **Decision notices** — the agent that asked is told when the Primary User approves or denies a package or a subagent, and when a script task fails.

Catalog layers (shipped / presets / live / site overlays) shipped 2026-08. Operator page: [Models](models.md).
