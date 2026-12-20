# Before you write a helper script, and when a script is worth sharing with the other agents (AGi-Tools)

`workspace/AGi-Tools` is one folder every agent on this machine can read and run from. It holds small programs that more than one project needs.

## Before you write a script

Look in `workspace/AGi-Tools` first. Another agent may have built it. Read the file's header, then use it or improve it.

## Where a new script goes

| The script | Its home |
|---|---|
| Is useful across projects or to other agents (a converter, a checker, a report maker) | AGi-Tools |
| Serves one project only | That project's own folder, named in the project's skill |
| Was needed once | Nowhere. Delete it when the work is done |
| Is a way of working written in words, not a program | A skill. Tell COA; only COA makes a skill. Never put a `.md` procedure in AGi-Tools |

Move a script into AGi-Tools only after it has run correctly.

## What every file in AGi-Tools carries

A header comment at the top of the file (a `README.md` beside it for a tool of several files):

1. Its name and what kind of file it is.
2. The agent that wrote it.
3. What it is for and exactly how to call it: arguments, what it reads, what it writes.
4. Where the method came from: worked out by testing, or the page it was taken from.
5. When you improve another agent's tool: who wrote the original, and what you changed.

## Rules of the folder

- No secret in a file here: no key, no password, no token. Every agent can read the folder.
- Nothing about a person: no name, no address, no id of the Primary User or a contact.
- No one-time scripts and no backup copies. Keep the folder small enough to read.
- Handle errors and exit non-zero on failure. Another agent will trust the exit code.
- Changing a tool others use: keep its arguments working, or tell COA which agents call it.
- The folders `email_access/`, `contact_watch/` and `printing/`, and the file `contact_watch_run.sh`, are kept by the product's skills of those names. They hold this machine's settings, are changed only by those skills' commands, and are not tools: leave them.

## Neighbours

- A script that Lifeline runs on a schedule: `script_tasks` has every rule for it.
- A program that needs software this machine lacks: `system_packages`.
