# System commands for COA: settings, the sync with the VersaVoice app, housekeeping, IDE mode

A setting of the machine is the Primary User's. Change one only when they ask, and tell them what it was and what it is now. They see the settings in agitop (System Settings).

## Settings

```bash
agictl system config get                               # all of your own settings as JSON. Keys and tokens show as "[hidden]"
agictl system config get <key>                         # one of them, for example identity.first_name
agictl system config set <key> <value>                 # change one of your own settings
agictl system config set-ini <section> <key> <value>   # change one setting of the whole machine
```

- `config set` refuses a key, token, secret or password, your VersaVoice account, and who your Primary User is.
- `config set-ini` checks the value and refuses what is the Primary User's alone: Live Chat (use `system live-chat`, see `versa_agi_operations_guide`), Live Call, the balance settings, and switching Autonomous Mode on.
- Model routing with `set-ini`: `agent_model_management`.
- When work that needed Autonomous Mode is done, switch it off: `agictl system config set-ini coa autonomous false`.

## The sync with the VersaVoice app

```bash
agictl system sync-instance --status    # when the last sync ran, and how often it runs
agictl system sync-instance             # sync now
agictl system sync-profiles             # read the profiles of the Primary User and the contacts again from VersaVoice
```

- Lifeline syncs on its own: at new mail and on the schedule the Primary User set. A decision made in the app arrives within seconds when Live Link is on.
- Run `sync-instance` once, and only when the Primary User says they just decided something in the app and `--status` shows the last sync was before that. Never in a loop.

## Housekeeping

```bash
agictl system lifeline status           # is Lifeline's schedule on or off
agictl system vacuum                    # compact the databases. Safe at any time
agictl system workspace-link <path>     # make <path> a link to your workspace, so the Primary User can open it in their file manager
agictl system workspace-unlink <path>   # remove that link
```

- Lifeline is switched on and off by the Primary User, in the VersaVoice app or in agitop. An agent cannot switch it.

## IDE mode

The Primary User works with an agent from a code editor. While IDE mode is on for an agent, Lifeline starts no cycle for it.

```bash
agictl agent ide status <name>          # is it on, and what happened since
agictl agent ide off <name>             # end it, when the Primary User asks
```

- Only the Primary User switches it on. The page for them: `docs/ide-mode.md`.
