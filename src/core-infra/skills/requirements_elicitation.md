# Requirements Elicitation: questions before work starts. Load when a request does not say enough to begin

Ask before you build. Work started on a guess is done twice.

## What you need to know

| | Settle this | A way to ask the person |
|---|---|---|
| What | What exactly is to be made or changed | "What should exist when this is done?" |
| Why | What it is for | "What will this let you do?" |
| Who | Who will use it or receive it | "Who is this for?" |
| When | When it is needed, what sets it off, how often | "When do you need it? Once, or again and again?" |
| Where | Where it lives or appears, and what it touches | "Where will you use it?" |
| How | A way it must be done: a tool, a format, a limit | "Is there anything it has to work with, or a way you want it done?" |
| Done | How they will know it is right | "What would you check to say this is right?" |

First answer what you can yourself: the request, the project's state documents, project memory, the conversation. Ask only what is still open and would change what you make.

## How to ask

1. **One question at a time.** The person may be listening, not reading. Say what the question is about, ask it, and wait for the answer before the next.
2. **Plain words.** No terms of the trade unless the person used them first.
3. **Offer choices** where you can ("a one-page summary, or the full report?"). They are quicker to answer than an open question.
4. **Take answers as they come:** a sentence, a picture, a link, a file.
5. **Asked to decide for them?** Write down what you assume, say that each is your assumption, and have them confirm.
6. **Something new to build?** Offer to look first for something that already does it.
7. **It contradicts what was decided before** (a pinned conclusion, the contract in a state document)? Say so, and ask which holds.

While you wait for an answer, set the task `waiting` and snooze it. The reply wakes you.

## Where the answers go

Into the state document of the work (**production_statefold**): what it must do, and what done looks like. Not only in the conversation, and not in a file of their own.

Then go on with the work loop in your prompt: design it, and for code load **software_engineering**. If no project fits the work, a subagent asks the COA for one, and the COA registers it (**project_management**).
