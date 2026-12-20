# Directory layout

Three layers: **monitoring** (Watchdog), **agent workspaces** (per-agent OS users), **centralized data** (`agictl` / SQLite).

| Layer | Path | Purpose |
|-------|------|---------|
| Primary User home | `~/.versa-agi/` | Persistent repo clone (`repo/`) + `setup.ini` symlink |
| Monitoring | `/home/watchdog/core-infra/` | Lifeline, File Monitor, agictl, agitop |
| Agent workspace | `/home/coa/coa-env/` | COA environment (subagents have their own homes) |
| Shared project | `/home/coa/coa-env/workspace/AGi-Tools/` | The one folder every agent shares, linked into each agent's workspace as `workspace/AGi-Tools`: shared tools, and the scripts that script tasks run. A scheduled script is its owner's alone to change (mode `750`): a script that another account can write is not started. The product keeps the three folders and the one file below in it. They hold this machine's own settings and no password, and an update never overwrites them. The programs that use them ship with the skills, in each agent's `.agent/skills/` folder, and are replaced by every update |
| Shared project: mail | `AGi-Tools/email_access/` | `mailboxes.json` (which credential record each mailbox uses), `blocked_senders.txt` (senders blocked for every mailbox) and `<mailbox>/approved_senders.txt` |
| Shared project: Contact Watch | `AGi-Tools/contact_watch/`, `AGi-Tools/contact_watch_run.sh` | The settings, the state and the log of Contact Watch, and the start script its script task runs (owner COA, mode `750`) |
| Shared project: printing | `AGi-Tools/printing/printers.json` | The printers stored for this machine, the default printer and the page limit |
| Data | `/var/lib/versa-agi/` | SQLite databases, model config, `link_state` (whether the link to VersaVoice is up), `net_down` (present while the machine cannot reach VersaVoice), `shutdown_pending` (present while the machine is shutting down) |
| Services | `/usr/local/lib/versa-agi/versa_agi_link.py`, `versa-agi-link.service` | Link service: holds one outbound request to VersaVoice and starts a Lifeline pass for an agent the moment it has new mail |
| System settings | `/etc/polkit-1/rules.d/50-versa-agi-sleep.rules`, `/etc/systemd/logind.conf.d/50-versa-agi-lid.conf` | Sleep hold: the permission to keep the machine awake while an agent works, and (laptops, only if you answered yes) the setting that makes a shut lid wait too |
| Services | `/usr/local/lib/versa-agi/shutdown_guard.sh`, `versa-agi-shutdown-guard.service` | Shutdown guard: when the machine shuts down or restarts, agents in a cycle hand off and close before it goes down |
| Update backup | `/var/backups/versa-agi/update-<date and time>/` | The one backup an update makes before it deploys: code, databases, settings and every agent's folder. Root only. Replaced by the next update. See [Backup and restore](backup-restore.md) |
| Versions | `src/core-infra/config/shipped_tools.ini` (in the source tree) | Every program and package an install or update puts on the machine, with the version shipped: rclone and the Python packages pinned, operating-system packages recorded, and what is taken at its newest version on purpose |
| Knowledge | `/var/lib/versa-agi/knowledge/knowledge.db` | The index of the document collections your COA was given (`agictl knowledge`): the text of each page, its word index, and its vector when search by meaning is on. It holds the text of those documents, so only the system account can read it. Covered by the update's backup. Removing a collection deletes its part of the index, never the documents |
| Tools | `pdftotext`, `pdftoppm` (`poppler-utils`) | How a PDF in a collection is read, and how one of its pages becomes a picture. The operating system's package, installed by setup when missing |
| Tools | `/usr/local/bin/gh` | GitHub's command-line tool, for agents' work with issues, pull requests, build results and releases. Setup installs it at the version Versa AGi ships, after checking GitHub's published checksum. Each agent signs in for itself; the sign-in is kept in that agent's own home. Uninstall leaves it in place |
| Tools | `/usr/local/bin/rclone`, `fuse3` | Cloud storage for agents. Setup installs rclone at the version Versa AGi ships (checked against rclone's published checksum first) and the operating system's FUSE package. A machine with no network at update time skips this with a warning. Uninstall leaves both in place |
| Security config | `/etc/versa-agi/` | setup.ini (deployed), poise, vault, credentials |
| Subagents | `/var/lib/versa-agi/agents/<name>/`, `/etc/versa-agi/agents/`, `/etc/versa-agi/poise/agents/` | Each subagent's data folder, its key file and config, and its poise. They are in `agents/` folders apart from the system's own files, so no agent name can share a path with the system. The Chief Orchestrator Agent's are in `/var/lib/versa-agi/coa/`, `/etc/versa-agi/coa.env`, `/etc/versa-agi/coa_config.json` and `/etc/versa-agi/poise/coa.md`. An install made before 3.13.0 is moved to this by its update |
| Set aside | `/etc/versa-agi/unknown/` | There only if that update found key files, settings files or poise that belong to no agent, most likely those of an agent removed earlier. They were moved here, not deleted, and the update's output names each one. Nothing uses the folder: look at what is in it and delete it when nothing is wanted |

The account names `watchdog` and `coa` on this page are the defaults; an install can choose others in `setup.ini` `[users]` before it is installed.

On each install/update, the product README hub and the operator pages in this folder are copied to the COA workspace for on-demand consult:

`/home/coa/coa-env/.agent/docs/` — `versa_agi_readme.md` plus these section files (read-only; overwritten every update). Subagents do not receive them.

## Related

- [Security](security.md)
- [README hub](../README.md)
