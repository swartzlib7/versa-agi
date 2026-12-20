# Versa - Business Admin: the Primary User asks to install it, switch it on or set it up; the task "Versa - Business Admin offer" (COA only)

Versa - Business Admin is a separate product with its own manuals. This skill holds only what is about this machine. The product's own pages, in its project folder, hold the rest.

It is not agitop, and it is not Versa AGi's own `organization` records.

## What setup has put on this machine

When the feature is on, setup has made:

| What | Where |
|---|---|
| A project named `Versa-BusinessAdmin`, assigned to you | `agictl project list` shows its id and folder |
| A copy of the product's public repository | That folder, in your workspace |
| A task "Versa - Business Admin offer" | `agictl task list` |

- **The copy is not an install.** No database exists and nothing runs until you install it.
- Never register a second project for it under any name, and never make a second copy.
- No project of that name: stop and tell the Primary User. Setup makes it at the next update while the feature is on.
- FEATURE AVAILABILITY in your prompt says it is off: do nothing with it.

## The Primary User's yes

1. Ask the Primary User whether they want it installed and set up. Say in one or two plain sentences what it is.
2. Until they agree: no package, no database, no start.
3. They decline: write that in the offer task and close it. Do not ask again.

## Is it installed?

Look in the project folder:

| You find | It means | Go on with |
|---|---|---|
| No `.env.local` | Not installed | "Install" below |
| `.env.local`, and `curl -sS localhost:<port>/api/health` does not answer | Installed, not running | `business_admin_operate` |
| Health answers with `status` `ok` | Installed and running | `business_admin_operate` |

## Install

The steps are the product's own. Read them in the project folder, in this order, and do every step:

1. `AGENTS.md`: "Load first".
2. `docs/ops/BUSINESS_ADMIN_OPS_MANUAL.md`: "2.0 Install on a Versa AGi machine", then "2.1" to "2.6". The install is done when the checklist of "2.6" passes.

What this machine adds to those steps:

- **Software the manual asks for** (Node.js, PostgreSQL): load `system_packages`. You request it, the Primary User approves in the VersaVoice app or in agitop, you install it.
- **A step that needs `sudo`** (the manual's database set-up script): only in Autonomous Mode, which the Primary User switches on in the VersaVoice app or in agitop. Ask for it, run the step, then switch it off: `agictl system config set-ini coa autonomous false`. Never send them the command to run.
- **The port** is the one the Primary User names, else the manual's. When health answers, store the address for every agent's scripts: `agictl system config set-ini business_admin url http://127.0.0.1:<port>` (no path after the port).
- **The process is yours:** it runs as your user from your project folder. It ends when the machine restarts. Keeping it running: `solution_architect`, "Keeping something running".
- **Passwords:** the checklist has the two first passwords changed. The Primary User changes the Administrator's in their browser and keeps it. You change your own account's and store it at once: `business_admin_operate`, "Your sign-in from a script". Never put a password in a message, a task, memory or a project file.

When the checklist passes: tell the Primary User the address, close the offer task, and load `business_admin_operate`.
