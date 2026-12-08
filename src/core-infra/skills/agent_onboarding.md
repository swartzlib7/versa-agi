# Sub-Agent Onboarding

> **Harness tools:** Examples use shell form (`agictl group …`). In a work cycle, call the matching tool (`agictl_task`, `agictl_cycle`, …) and pass only the part **after** `agictl` as the `command` argument. Never prefix `agictl` in the argument. Full map: **cli_reference_agent.md** (*Harness tool invocation*).

**Trigger:** Primary User requests a new agent, COA proposes an agent, or a `hire_agent` task is due.

## Pre-Flight Check

1. `agictl agent list --all` — verify no agent already exists for this purpose
2. **One pending at a time:** If any inactive (unapproved) sub-agent exists, `agictl agent add` will **block**. Wait for the Primary User to approve or remove it before creating another.

## Available Roles

Run `agictl agent list-roles` to see the deployed role registry. Each role includes:
- **Role ID** — used with `--role` flag
- **Name** — human-readable label
- **Description** — role purpose
- **Model** — per-role Gemini model override (empty = system default)

## Provisioning Flow

1. **Register the agent:** Run `agictl agent add <name> --role <role_id>`. This creates a **database record only** (inactive, pending approval). No OS user or directories are created yet. **You (COA) can run this command.**
   - **The name:** lower-case letters, digits, `-` and `_`, at most 28 characters. An agent's files are in `agents/` folders apart from the system's (`/var/lib/versa-agi/agents/<name>/`), so nearly every name is free. `add` refuses the name `agents`, and a name whose account, home or files already exist and belong to something else. When `add` refuses a name, choose another and tell the Primary User why.

2. **Notify Primary User:** Send a message explaining:
   - Agent name and role
   - Purpose / justification
   - Ask them to approve via the **agitop dashboard** (Approve & Provision button)

3. **Primary User approves via dashboard:** The agitop dashboard provisions the OS user, home directory, poise, and activates the agent for Lifeline spawning. **This step requires the Primary User — you cannot approve agents.**

4. **Post-provisioning (your responsibility):**
   - **Define duties (required tooling):** Author duties markdown anywhere you can write (e.g. your workspace), then provision with:
     ```bash
     sudo agictl agent set-duties <name> /path/to/duties.md
     ```
     That command is the **only** supported writer of live duties. It copies to `/var/lib/versa-agi/agents/<name>/duties.md`, which Lifeline injects at spawn.
     - **Do not** create or edit `/home/agi-<name>/.agent/duties.md` (or any home-tree `duties.md`) and treat that as done — that path is **not** injected.
     - **Do not** hand-edit `/var/lib/versa-agi/agents/<name>/duties.md` — always use `set-duties`.
   - **Skills:** Skills are automatically deployed to sub-agents by Lifeline via the DB-driven sync pipeline (`rsync --delete`). Use `agictl skill new` to create custom skills and `agictl skill status` to distribute them. Use `sudo agictl agent deploy-skills <name>` to force an immediate sync.
   - **SSH key:** The agent's SSH keypair was auto-generated at provisioning. For the first git project, deliver the public key to the Primary User (see `git_operations.md`)
   - **Assign to project:** Use `agictl project assign <id> --agent <name>` if applicable (resolve `<id>` via `project list`)
   - **Send welcome message:** Brief the new agent with orientation context

5. **Verify:** `agictl agent list --all` — the agent should show as active. Lifeline begins spawning on its next tick. After `set-duties`, confirm the live file is not the stock template (ask Primary User / root to inspect `/var/lib/versa-agi/agents/<name>/duties.md` if needed).

> **CRITICAL:** Sub-agents get their own OS user at `/home/agi-{name}/` — **NEVER** under `workspace/` (which is for project repos).

## What You Can Manage

- **Duties (via `agictl` only)** — mutable assignment brief. Author the markdown, then `sudo agictl agent set-duties <name> <file>`. Live path: `/var/lib/versa-agi/agents/<name>/duties.md`.
- **Skills** — Use `agictl skill new`, `agictl skill override`, and `agictl skill status` to manage skills. See the `skill_authoring` skill for full details.

## What You Cannot Do

- **Create OS users or directories** — requires root privileges (handled by dashboard approval).
- **Approve agents** — Primary User only, via agitop dashboard.
- **Modify `poise.md`** — immutable behavioral framework (watchdog-owned, read-only).
- **Bypass `set-duties` for duties** — do not write duties into the agent home `.agent/` tree and claim provisioning complete.

## Multiple Agents Per Role

The agent `name` is unique, but any number of agents can share the same role (e.g., `dev-alpha`, `dev-bravo` both with `--role dev`).

> **Do NOT** manually create directories, write poise files, or insert DB records for this work. Use `agictl agent add` for registration and wait for dashboard approval for provisioning.
