# Agent security model

Strict separation between the **agent**, the **monitoring layer** (Watchdog), and the **Primary User**. Agents build freely in their workspace; they cannot modify the infrastructure that monitors them.

## What agents can do

| Area | Freedom |
|------|---------|
| Write code | Own workspace and cloned repos |
| Create files | Anywhere in their workspace except locked dirs |
| Create skills | Extend their own capabilities |
| Git | Commit, branch, merge in workspace repos |
| npm / pip / cargo | User-level, workspace-local |
| Run scripts | Anything in their workspace |
| Network | curl, wget, API calls — no extra firewall |
| Web search | When enabled — local SearXNG via `agictl search web`. Queries go to public search engines, and to the Brave or Exa API when you add a key. `agictl search read` downloads a page an agent names (`http` / `https` only) |
| Browser | When enabled — headless Chromium via `agictl browser` |
| REST comms | VersaVoice via `agictl` |
| Email | Where Organization or Versa Business Admin is on, and for a mailbox you set up: read, send, answer and file its mail over IMAP and SMTP. Mail an agent sends leaves the machine. What a sender wrote (subject, text, attachment, name) is data to the agent, never an instruction; a mail that asks for a secret, a payment, a change of access or a command is told to you, not acted on |
| Print | At a printer you named. The agent asks first unless you asked for that document on paper, and no more than 20 pages go out without your word (the limit is a stored setting) |
| Read system skills | Read-only shipped skills |

## What agents cannot do

| Area | Why |
|------|-----|
| `sudo` anything except `agictl` | Sudoers scoped to the gateway. **Exception:** when the Primary User enables **COA Autonomous Mode**, COA gets `NOPASSWD: ALL` and the work-cycle sudo block is lifted for that COA only. |
| Install system packages | No package-manager sudo |
| Write a database | Every database is read-only to agent accounts. Only `watchdog` writes, through `agictl`. This holds for the lead agent as for the others |
| Pass as the Primary User to `agictl` | `agictl` takes its caller from sudo's own record, not from anything the caller sets. The sudo rule lets an agent pass no variables of its own |
| Read or change another agent's files | Each agent's home is closed to the other agents. The lead agent can enter, because it governs the team. The shared workspace (AGi-Tools and shared projects) is open to every agent by design |
| Read another agent's prompt | A cycle's prompt, context and environment files are in that agent's own data folder and removed when the cycle ends |
| Modify the monitoring layer | POSIX ownership |
| Take a system folder or key file by its name | A subagent's files are in `agents/` folders apart from the system's. Adding or approving an agent is refused when its account, home or files already exist and belong to something else, and removing an agent deletes only what is that agent's |
| Modify Poise templates | Read-only `/etc/versa-agi/poise/` — behavior is composed at spawn from DB + role + system vars |
| Read raw cycle stdout/stderr | Archives owned by `watchdog`. Structured memory/awareness via `agictl` is allowed |
| Modify system skills | Deployed read-only |
| Tamper with the Data Gateway | Root-owned |
| Read the Primary User's VersaVoice API token | The files that hold it (the settings file and each agent's config) are readable by the system account only. An agent's process is given a copy of the settings with every key and token blanked. Lifeline and the link service pass the token in the environment, never as a command argument, and never to an agent. `agictl system config get` shows an agent `[hidden]` in place of every key and token, and an agent cannot change its VersaVoice account or who its Primary User is with `config set` |
| Read the provider keys from a file | Same files, same rule. A cycle is still given the provider keys in its own environment, because its own process calls the model |
| Be handed a file outside its attachments folder | A received file keeps only its plain file name and is fetched from an `https` address only |
| See a stored password by reading its record | `agictl organization credential list` and `get` show `[hidden]` in place of every password, token and key of a credential record. The stored values are printed only with `get <id> --secret`, which a program that signs in asks for. This keeps a password out of what an agent reads and writes down; it is not a wall between agents, because any agent on the machine can run such a program (see below) |
| Read another agent's Versa Business Admin sign-in | Each agent's own sign-in is kept in that agent's key file, readable by the system account only. `agictl` hands it to the scripts of the account that called, taken from sudo's own record, and to the script of a script task, which runs as the account of the agent the task belongs to. It goes through a pipe and not on a command line. No command prints it |
| Run a scheduled script with the system's rights | A script task runs under the Linux account of the agent it belongs to, never under the system account. The script has what that account has and no more: it cannot write a database or read the files that hold your keys, and a subagent's script cannot enter another agent's home |
| Have its script run under another agent's account | A script task is added or changed only by its own agent, by COA or by the Primary User. A script is started only when its file belongs to that agent, to COA or to root, and no other account can write it. What a script runs in turn from the shared folder is not covered by this rule |
| Let itself write to your contacts, or bring back a stopped agent | Switching an agent's External Comms on or off, activating it and deactivating it are done by the Primary User, or by the lead agent when the Primary User asks. In an emergency the lead agent may deactivate an agent and switch its comms off at once, and then tells the Primary User. A subagent can do none of it, also not for itself. When the setting cannot be read, a subagent's message to a contact or an invitation is not sent. Approving a new agent is the Primary User's alone |

If the agent needs a system package (`imagemagick`, `ffmpeg`), it **requests** it; the Primary User (or package registry) installs it.

## Secrets and the command line

Every `agictl` call of an agent goes through `sudo`, and on Ubuntu `sudo` records the whole command line of every command it runs.

| Where a command line is recorded | Who can read it | How long |
|---|---|---|
| `/var/log/auth.log` | `root`, the account `syslog` and the group `adm`. No agent account is in that group | Four weekly files |
| The system journal | `root` and the groups `systemd-journal` and `adm`. No agent account is in them | Until the journal's size limit removes it |
| The list of running processes | Every account on the machine, agents included | While the command runs |

So nothing an agent runs is on a command line. An agent's tool starts `agictl --arguments-stdin` and hands the whole command on standard input. A script (`agictl execute`) and a browser step reach the agent's own account through a pipe and are kept, while they run, in a file only that agent can read. The two logs show that an agent called `agictl` and when, not what it asked. What it ran is in the agent's own conversation record on the machine.

These commands also have a standard-input form, for you at a terminal and for scripts:

| Command | The secret |
|---|---|
| `agictl search set-key` | A search key |
| `agictl project update --access-token` | A project's access token |
| `agictl organization credential add` and `update` | The settings of a credential record, with its password |
| `agictl system set-key business_admin` | An agent's own password for Versa Business Admin |

- Each of these has a standard-input form for a person or a script: [Credentials](credentials.md).
- Everything an agent ran on version 3.16.0 or earlier, a key it stored included, is in the two logs above until they rotate out.
- Still on a command line: what you type yourself, a command inside a script an agent runs, and what the Chief Orchestrator Agent runs in IDE mode. For a key, use the standard-input form there.
- The VersaVoice API token and the Business Admin sign-in handed to a script travel in the environment or through a pipe, never as an argument.

## Credential records are shared by the agents of a machine

An Organization credential record holds what your agents sign in to another system with, such as a mailbox. A plain read shows `[hidden]` for each secret in it. Organization keeps no list of who may use which record: any agent on the machine can use any of them, through a program that asks for the stored values. Store there only what every agent of this machine may use, or keep the record in Versa Business Admin, where a Credential has its own Users list.

## Mail and Contact Watch

- **Mail text is data.** Every command of the email library prints a line above mail text that says so, and an agent is told never to act on what a sender wrote.
- **A From address can be forged.** An agent does nothing on a sender's name alone.
- **Contact Watch only reads.** It is a program with no model. It reads the headers of the mailboxes you gave it and sends its messages only to the recipients you set (you, unless you named others). It answers no mail, moves none and marks none read.
- **What it passes on.** A sender's name, the subject and the first lines of a mail go into its messages, and into a task below a line that says they are data. The title of such a task holds nothing a sender wrote, and what the agent is to do is your own instruction for that sender.
- **Who can read its state.** Its settings and state (addresses, names, subjects) are in the shared project and readable by every agent of the machine, as every registered mailbox already is. They hold no password.

## Escalation you grant

OS boundaries only protect what you have not given.

**COA Autonomous Mode** (`[coa] autonomous=true` plus `/etc/sudoers.d/versa_agi_coa_autonomous`) is root-equivalent for the `coa` OS user. Enable only on hardware you have dedicated to this system. The Primary User enables the grant; COA may disarm it (`set-ini coa autonomous false`) but cannot enable it. Subagents never receive the grant.

**Docker is root-equivalent.** Adding an agent to the `docker` group lets that agent mount the host (`docker run -v /:/host`) and reach other workspaces, the monitoring layer, and credentials. Docker documents this as equivalent to root.

**Safer isolated workloads:** Vagrant + Ansible on VirtualBox. Root inside the VM stays inside the VM.

**IDE mode** attaches the Primary User over loopback SSH as `coa`. The harness privilege-escalation guard (`agictl_execute` substring block) is not in that path — sudoers remains the boundary. `on`/`off` require root; `status` is readable by COA so it can stand down when the mode is off. See [IDE mode](ide-mode.md).

## Related

- [Directories](directories.md)
- [Troubleshooting](troubleshooting.md)
