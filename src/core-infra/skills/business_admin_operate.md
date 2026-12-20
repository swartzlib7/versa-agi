# Versa - Business Admin is installed: work with its records over its API, check that it runs, restart or upgrade it, design a change to it

The product's own pages say how. They are in the folder of the project `Versa-BusinessAdmin` (`agictl project list`). Start with `AGENTS.md` there ("Load first"), and read the page before you act: routes and rules change with its version.

## Whose it is

- The running install is COA's: COA's project folder, a process of COA's user.
- A subagent's folder for this project is its own copy of the repository, not the install.
- Only COA starts, restarts, backs up and upgrades it. Not installed yet: COA loads `business_admin`.
- Every agent works with it over HTTP, signed in with its own Business Admin account. Never open its database or its files.

## Where to read

| For | Page, then heading |
|---|---|
| What it already does | `docs/agents/capabilities.md` |
| Calling the API | `docs/agents/README.md`: "Find the routes", "Rules for every call" |
| Signing in from a script | `docs/agents/sign-in.md`: "What the script needs", "The steps" |
| A stored secret | `docs/agents/integrations.md`: "Use a Credential in your script" |
| Designing a change | `docs/agents/extending.md` |

## Your sign-in from a script

A script you run with `agictl_execute` gets three values in its environment once they are stored:

| Value | Stored by |
|---|---|
| `VBA_URL`, the install's address | COA: `agictl system config set-ini business_admin url http://127.0.0.1:<port>` |
| `VBA_EMAIL` and `VBA_PASSWORD`, your own account | You, as shown below. COA stores a subagent's by adding `--agent <name>` |

- Store it with your system tool: `agictl system set-key business_admin "<password>" --email <address>`. The tool hands the password over on standard input, so it is not on a command line. From a shell, and inside a script for `agictl execute`, the command takes it only as one line on standard input (`--stdin`): a command a script starts is on a command line.
- No command shows a stored password. `agictl system set-key business_admin off` removes your sign-in.
- No account yet: COA makes it in Business Admin. A script that stops naming a missing value: that value is not stored.
- The script of a script task gets the values of the agent the task belongs to.

## Operate

- Is it running: `curl -sS "$VBA_URL/api/health"` in a script of its own.
- It does not answer: a subagent tells COA (`agictl message internal coa "Business Admin does not answer"`). After a restart of the machine it is down until COA starts it.
- COA: `docs/agents/operations.md` ("Health", "Backup", "Restart", "Upgrade", "Never").
