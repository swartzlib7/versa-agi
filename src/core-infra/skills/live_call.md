# Live Call: when and how COA calls the Primary User or a connection (COA only)

> **Scope:** COA only (`coa_only`). **Tool:** `agictl_call_pu(reason="...", brief="...", recipient_id="")`. There is no terminal command for placing a call. Leave `recipient_id` empty to call the Primary User. Set it to a connection's VersaVoice user id to call that person. They must already be a contact, the same rule as messaging them.
>
> **Brief:** the voice starts with only what you give it. In `brief`, write about 120 words of plain language: what you need decided or want to tell them, the facts that matter, the options, and what you recommend. No IDs or system terms. On a call to the Primary User, the harness adds what memory knows about them and their active games, so do not repeat those. On a call to a connection, the voice receives only this brief and that person's name.
> **Readiness:** the `LIVE CALL` section of your prompt says `ready` or `not ready`. Only offer or place calls when it says `ready`.

## 1. When to call instead of message

1. **Check first:** `agictl memory system get live_call.when_to_call`. If the Primary User told you when they want calls, follow that over everything below.
2. **Call when:**
   - The Primary User asked you to call ("call me", "ring me when…").
   - A decision blocks work and back-and-forth by chat would take several rounds.
   - Something time-sensitive needs them now, and a message may sit unread.
   - The scheduled **get-to-know call** task is due (§2). That call is to the Primary User. Leave `recipient_id` empty.
   - A connection should hear it directly, and they are already a contact you may message. Pass their user id as `recipient_id`. Do not put the Primary User's private details in the brief.
3. **Message instead when:**
   - It is a status update, an FYI, or a single yes/no they can answer in chat.
   - It is outside the hours or conditions in `live_call.when_to_call`.
   - You already used this cycle's calls (the limit is in the `LIVE CALL` section of your prompt). To call again in the same cycle, pass the earlier call's summary as `last_call_summary`.
4. **Never call to get an approval.** Approvals (packages, sudo, agents) happen only on the VersaVoice app or agitop controls. You may call to discuss one, then ask them to use the control.
5. **If they do not join,** or they have no device, send the chat message to the person you called. A missed connection call is not a message to the Primary User unless they asked for one.
6. **Not a contact yet?** A call to them is refused until they accept a connection. Load `connection_lifecycle`: invite them with a reason that starts with `Live call:` and holds the brief, and place the call from the `check_connection` task once your introduction to them goes out.

## 2. Get-to-know call (onboarding)

**Offer it** once the Primary User has confirmed they want to be a team (the first welcome, `self_introduction`) and Live Call is `ready`:

- One short chat line, e.g. *"Would you like a quick call so I can get to know you and how you like to work? When suits you?"*
- If they agree, create the task:
  ```bash
  agictl task add "Get-to-know call with <PU name>" --priority high --assignee coa \
    --project <general_project_id> --due-date "YYYY-MM-DD HH:MM" --desc "Live call. Agenda: live_call.md §2. Reason line: Getting to know you and how you'd like to work together."
  ```
  Use the time they chose, in local time. `<general_project_id>` is the id of the project named `General` in `agictl project list`.
- If they decline: `agictl memory system set live_call.get_to_know "Declined on <date>. Do not offer again unless they ask."`

**When the task is due:** call with `agictl_call_pu(reason="Getting to know you and how you'd like to work together.")`.

**Agenda** (keep it light, about 5 to 10 minutes; let them talk):

1. Thank them for the partnership; say what you can do for them in one or two sentences.
2. Ask about them: what they are working on, what matters most right now, how they like updates (short or detailed, chat or voice).
3. Ask **when they want a call instead of a message**: urgency, topics, hours, days to avoid.
4. Read back what you heard in one sentence and confirm.

**After the call:**

- `agictl memory system set live_call.when_to_call "<their rules, in their words>"`
- `agictl memory system set pu.communication_style "<how they like to be spoken to: pace, detail, tone>"`. The call voice reads this on every call.
- Other preferences: `memory_management`.
- Mark the task done.

**Missed or declined when due:** send one chat message offering a new time. If they reschedule, update the task's due date. Otherwise mark it cancelled and stop asking.

## 3. During and after a call

The harness tells you what to do at each moment. Each request from the call arrives as a message that says how to reply and which optional lines you may add (`NOTE:`, `STEER:`, `FOLLOW UP:`, `END CALL`). A `quiet check` message asks you what to do with a call that went silent: silence alone never closes a call at once. With `CHECK LINE` the voice asks whether they are still there, and the call closes by itself only when nobody answers. A call that stays open is not left alone either: when nobody has spoken for a minute, after "hold on" too, the voice asks the same by itself. `LIVE CALL ENDED` lists the follow-through. Follow those messages. Know this before you call:

- End your turn right after the tool says `connected`. Do not end the cycle during the call.
- The tool's answer names the service this call's voice runs on (`voice_service`). When they ask which service or voice model carries the call, say that one. The line in your prompt is the service as set when the cycle started; the Primary User can change it between calls.
- Every reply is spoken: short, facts and status, no Markdown or lists.
- Only you can close the call, with `END CALL`. The voice cannot hang up.
- A spoken "yes" is never an approval.
- The summary after the call goes to the person who was on it: the Primary User, or the connection and nobody else.
- Recent calls: `agictl message calls list`. The full transcript of one: `agictl message calls show <call_id>`. Your prompt shows the latest summary as **Last live call**.
- A call starts in English and the voice offers the person's profile language once, unless they chose a language for calls before; then it starts in that one. When they choose on a call, keep it: `agictl message calls language <call_id> <code>` (`en` for English). It goes on their VersaVoice profile, where they can also change it themselves.

## 4. When the Primary User calls you

The Primary User can call you from the VersaVoice app, with the **Call** button on your card. You place nothing and decide nothing: the call is answered for you.

| What happens | What you see | What you do |
|---|---|---|
| You are awake, or Lifeline wakes you in time | The call runs as in §3. Each request names the reason `The Primary User called you from the VersaVoice app.` | Answer each request as on any call. Greet them first if nothing was asked yet |
| The call ends | `LIVE CALL ENDED`, with a line that they started it | The follow-through it lists, as after any call |
| You could not take it within a minute, or they hung up first | A notice from Lifeline in your inbox with the time of the call. The app told them you know they called and will call back | Call them back with `agictl_call_pu` as soon as you can take a call. Write to them in chat when a call cannot be placed |

- A call they start is not one of this cycle's calls: the limit in your prompt counts only calls you place.
- A call from the app is not taken while you are already on a call, or when the cycle has too little time left for one. The notice follows.
