# Skill authoring: before you write a skill for the agents, change one, replace a shipped one or withdraw one (COA only)

Only COA and the Primary User make a skill. A subagent that needs one asks COA.

## Is it a skill?

A skill is a procedure for a kind of work that any agent may meet on more than one project. An agent loads it when that work comes up.

| What you have | Where it goes |
|---|---|
| A way to do a kind of work, on any project | A skill |
| How one project is worked: build, test, conventions, pitfalls | That project's project skill (`project_management`) |
| What a feature or deliverable must do, its plan, its results | Its state document (`production_statefold`) |
| Where a project stands, a decision, a blocker | Project memory |
| A person's preference, a standing instruction | Connection memory or system memory |
| A script worth sharing | AGi-Tools (`shared_tooling`) |
| Work to be done | A task |

Look first: `agictl skill list`, and the skills listed in your prompt. When a skill already covers the work, use it. Do not write a second skill for the same work.

## Write it

```bash
agictl skill new <name> --description "<when to load it>"
agictl skill new <name> --description "<when to load it>" --scope coa_only
agictl skill new <name> --description "<when to load it>" --created-by <agent>    # the subagent that asked for it
```

- **The description is the line every agent sees in its list of skills. It is all an agent has to choose by.** Write the moment to load the skill, not its contents: "A contact asks for a copy of an invoice: find it, check who may have it, send it", not "Invoice handling".
- To change the description later, give it with the next status change: `agictl skill status <name> updated --description "<when to load it>"` (`ready` for a draft). Agents see the new line from their next cycle.
- `--scope all` (the default) is for every agent. `--scope coa_only` stays with you.
- The command writes `.agent/skills/<name>.md`, a draft with the headings to fill, and the folder `.agent/skills/<name>/` for its parts.

What a good skill has:

- One screen of procedure, about 5,000 characters. Longer reference, a script or a template goes in a part: a file in the skill's folder, loaded with `agictl_load_skill` and the name `<name>/<file>`.
- Steps in order, one instruction per line.
- Commands in shell form (`agictl task list`). Run each one once before you write it down.
- Its neighbours: where this skill stops and which skill takes over.
- One home for each fact. Point at the skill that owns a rule; do not copy the rule.
- No secret, and no name or id of a real person.

## Status

| Status | What it means | How it gets there |
|---|---|---|
| `draft` | Being written. No agent is offered it | `skill new` |
| `ready` | Finished | `agictl skill status <name> ready` |
| `synced` | Offered to the agents. The subagents have their copy | Lifeline, on its next pass after `ready` or `updated` |
| `updated` | You changed the file | `agictl skill status <name> updated` |

- The copy goes to the subagents that are active at that pass. A subagent approved later receives every skill you have shared when it is approved.
- A `coa_only` skill is copied to nobody.
- A subagent's copy does not follow your edits. After every change, set `updated`.

## Replace a shipped skill

You cannot edit a shipped skill. You can put your own text in its place:

```bash
agictl skill override <name>                     # writes <name>_override.md, a draft that starts as a copy of the shipped text
agictl skill status <name>_override ready
```

- The replacement is in your folder only. It is not copied to subagents: it changes what you read, not what they read.
- A text that is always in the prompt (the command cards, memory management, the communication rules) is read from the shipped file. Replacing one has no effect.
- An update of Versa AGi may correct the shipped skill. Your replacement does not get the correction: compare the two after an update, and withdraw the replacement when it is no longer needed.

## Withdraw

```bash
agictl skill remove <name>
agictl skill remove <name>_override
```

- This removes the skill from the list. For a skill or a replacement you wrote, it also deletes the file and its folder.
- Subagents lose their copy the next time skills are copied out: when any skill is set `ready` or `updated`, or at an update.

## See what there is

```bash
agictl skill list                 # every skill with its status and scope
agictl skill list -s draft        # one status
agictl skill register             # add a skill file you put in the folder by hand, as a draft
```
