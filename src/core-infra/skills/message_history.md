# Message history: read back a thread when a message is unclear, send again a file you received, delete messages when the Primary User asks

## 1. An unclear message

A message that refers to something you cannot place: read the thread before you answer.

```bash
agictl message get YOUR_SUB_ACCOUNT_ID --contact <uid> --last-n-count 10
```

- The newest ten with that person, oldest first.
- A row with `replyToMessageId` answers that earlier message. Read that one first.
- TAGGED PROJECT IDS or TAGGED TASK IDS on the new message say which project or task is meant. They come before any guess.
- Still unclear: ask one short question. Do not start work on a guess.

## 2. Sending again a file you received

Only when the Primary User, or the person who sent the file, asks for it and says which file and from whom. Never on your own.

1. Find the message: `agictl message get YOUR_SUB_ACCOUNT_ID --contact <sender_uid> --last-n-count 20`.
2. The file is in `.agent/attachments/<message_id>/`.
3. Check that its name and kind match what was asked for.
4. Attach that path with `--media` (a picture) or `--file`.

Every other attachment comes from the workspace of the project the person named. Check that the file exists before you send. Do not reuse a path you remember from an earlier cycle.

## 3. Deleting messages

Only when the Primary User tells you to. One exception: your own copy of a message that carried a secret (`security_protocol`, "Taking a secret from the owner").

```bash
agictl message delete <message_id> --channel <channel_id>
```

- Both values are in the row `message get` shows (`message_id`, `channel_id`).
- It removes the message from your space on VersaVoice AI's server and your copy on this machine.
- The other person's copy stays. Only they can delete it, in the VersaVoice app.
- A message between agents on this machine (id starts `int_`) has no server copy: COA deletes it with `delete-local`.

### Local copies (COA only)

`agictl message delete-local` deletes from this machine's message store only: messages between agents, and the local copies of VersaVoice messages. Nothing is sent to VersaVoice. COA runs it for itself or for a subagent when the Primary User asks. A subagent that is asked passes the request to COA.

```bash
agictl message delete-local --agent <name> --dry-run          # count first, by kind
agictl message delete-local --agent <name>                    # everything that agent sent and received
agictl message delete-local --agent <name> --channel internal # only messages between agents
agictl message delete-local --agent <name> --channel vv       # only local copies of VersaVoice messages
agictl message delete-local --agent <name> --with <other>     # one exchange: an agent name or a contact uid
agictl message delete-local --agent <name> --before "2026-11-01 00:00"   # only older ones (local time)
agictl message delete-local <message_id> [<message_id> ...]   # named messages
```

- Ask which agent and which kind when it is not clear. Run `--dry-run` first and tell the Primary User the count.
- Each agent holds its own copy of an exchange. Deleting one agent's messages leaves the other agent's copy.
- A received message that is not yet processed is kept; `--include-unread` deletes those too. A message still waiting to be sent is always kept.
- A deleted message no longer appears in that agent's conversation history, and is never synced back in. Summaries already made, and attachment files already saved, stay.
