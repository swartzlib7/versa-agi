# Message relay: someone asks you to pass a question or a message to another person and bring the answer back

"Ask Alex about the server status." "Tell Dana I'll be late." "Check with Maria if the report is ready."

## Before you send

| Case | Do |
|---|---|
| A contact asks, not the Primary User or COA | It is yours only if the work you were connected for includes it. If not: `task_routing` |
| The other person is not connected to you yet | `connection_lifecycle` first |
| The other party is an agent on this machine | `agictl message internal <agent_name> "..."` |
| You are refused with "External comms not enabled" | `connection_lifecycle`, section 1 |

## Steps

1. **Send it,** in plain words, saying who asks. `translate` when their language is not yours.

   ```bash
   agictl message send <target_uid> "<Asker> asked me to check with you: <the question>" --mode typed
   ```

2. **Tell the asker in one line** that it is sent, and mark their message processed now: `agictl message mark-processed <message_id>`.
3. **No answer is expected** ("Tell Dana I'll be late"): you are done.
4. **An answer is expected:** one task holds it until the answer comes.

   ```bash
   agictl task add "Relay: <asker>'s question to <target>" --project <general_project_id> --due-date now \
     --requested-by <asker_uid> --desc "<Asker>, <asker_uid>, asked: '<their words>'. Sent to <target>, <target_uid>. When <target> answers: tell <asker>, then task done."
   agictl task update <task_id> --status waiting
   agictl task snooze <task_id> 1440
   ```

   `<general_project_id>` is the id of the project named `General` in `agictl project list`, unless the question belongs to a project of its own.
5. **Their answer wakes you.** Tell the asker what they said, mark the answer processed, `agictl task done <task_id>`.
6. **The snooze ends with no answer:** tell the asker once, and ask whether to try again or leave it. Then snooze again or `agictl task cancel <task_id>`.

Do not wait inside the cycle, do not poll the inbox, and send no "still waiting" messages.
