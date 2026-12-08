# Backup and restore

Uninstall one-liners stay on the [README](../README.md#uninstall). This page is the full backup / restore runbook.

## Backup

```bash
sudo versa-agi-backup
sudo versa-agi-backup --dry-run
sudo versa-agi-backup --output /path/to/backup.tar.gz
```

Archives land under `~/.versa-agi-backups/` unless `--output` is set. The archive captures databases, agent workspaces, and configuration. System binaries, CRON, sudoers, and Python venvs are excluded — restore re-provisions those.

Each archive embeds `restore.sh` and `manifest.json`.

### What happens to your agents during a backup

1. **Lifeline starts no agents.** The backup switches the schedule off, for the timer, new mail and the file monitor alike.
2. **Running cycles finish.** The backup waits for every agent that is in a cycle. It stops none of them. An agent that is only waiting in an open chat is asked to close the chat; it tells the person in one message and ends its cycle. A cycle's own time limit is the longest the wait can be.
3. **The schedule comes back.** When the backup ends, the schedule is as it was before: on if it was on, off if you had switched it off. This holds when the backup fails or is interrupted too.

Mail that arrives during a backup is answered at Lifeline's next pass after it.

| Option | What it does |
|---|---|
| `--wait-minutes N` | Give up after N minutes if a cycle is still running. Nothing is copied and no agent is stopped. Without it the backup waits until the cycles end. |
| `--keep-paused` | Leave the schedule off after a finished backup. For moving to new hardware, so the old machine's agents do not carry on. Switch it on again with `sudo agitop` → Controls → **LIFELINE**. |
| `--exclude PATTERN` | Leave a path or pattern out of the archive. Repeatable. |

### A backup every night

Run it from a timer that root owns, for example a line in root's crontab:

```bash
30 3 * * * /usr/local/bin/versa-agi-backup --wait-minutes 60 > /var/log/versa-agi-backup.log 2>&1
```

Archives are never removed for you. A nightly backup needs something that deletes old ones.

Do not have an agent start the backup inside its own cycle: the backup would wait for the cycle that is waiting for it, so it refuses.

## The backup an update makes

Separate from the archive above. Every `versa-agi-update` (or `setup.sh --update`) makes one before it deploys:

- **Where:** `/var/backups/versa-agi/update-<date and time>/`, readable by root only. It is not inside any account's folder, so it is not part of the archive above and agents cannot reach it.
- **What:** `core-infra/` (the code), `data/` (the databases and state from `/var/lib/versa-agi/`), `etc/` (settings and keys from `/etc/versa-agi/`), and `homes/<user>/` for the Chief Orchestrator Agent and every sub-agent. Caches, downloaded models and installed dependencies are left out, as in the archive.
- **How many:** one. Each update replaces the previous backup after the new one is complete.
- **Disk:** the room needed is measured first. If the disk is too full, the update goes ahead without a new backup, the earlier one stays, and you get a message from Lifeline with the numbers. Free some space and update again to get a current backup.

To put the code back after an update (the update prints these lines with the real folder name):

```bash
sudo rsync -a /var/backups/versa-agi/update-<date and time>/core-infra/ /home/watchdog/core-infra/
sudo rsync -a /var/backups/versa-agi/update-<date and time>/homes/coa/coa-env/ /home/coa/coa-env/
```

**An update to 3.13.0 from an earlier version is different.** It moves each sub-agent's folder, key file, config and poise into `agents/` folders, and code from before 3.13.0 does not look there. Putting only the code back leaves the sub-agents unable to run. To go back across that update, restore the whole backup (code, `data/` and `etc/`) with `restore.sh`.

Putting `data/` back is your decision: an update can change how the databases are laid out, so data from before the update belongs with the code from before it.

## Restore

```bash
sudo mkdir -p /tmp/restore
sudo tar -xzpf versa-agi-backup-*.tar.gz -C /tmp/restore && cd /tmp/restore
sudo ./restore.sh
sudo ./restore.sh --dry-run
sudo ./restore.sh --yes
```

Two phases:

1. **Data overlay** — databases, workspaces, and configuration back to original paths.
2. **Clean provisioning** — `setup.sh` (automatic with `--yes`, or run as instructed) re-creates OS users, groups, CRON, sudoers, venvs, and applies the permission model.

```bash
sudo bash /path/to/versa-agi/src/audit_permissions.sh
```

## Uninstall reminder

```bash
sudo versa-agi-uninstall
sudo versa-agi-uninstall --purge
sudo versa-agi-uninstall --dry-run
```

`--purge` is irreversible. Run `sudo versa-agi-backup` first.
