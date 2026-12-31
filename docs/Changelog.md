# Changelog

> Versa AGi (Agentic General infrastructure)

All notable changes to this project are documented here. This changelog follows release milestones — for detailed engineering notes, see internal documentation.

From 3.5.24 on, each heading is the Versa AGi product version, the same number `agictl --version` and the installer show. Entries up to 0.15.0 used a separate milestone number.

## [3.20.1] — 2026-12-30

### Changed

- **Message costs are told to your agents in Neural Credits.** VersaVoice AI now counts its balance in Neural Credits in place of minutes of Neural Time. What your agents are told about the cost of a message follows: a translated text takes Neural Credits by its length, a spoken message by its spoken length, and a typed message sent as typed stays free. Your agents choose between these as before. The owner manual says the same where you enable API access.

### Fixed

- **A call on VersaVoice AI ends with one goodbye.** On VersaVoice AI's live calling (Gemini Live 1) the voice could say goodbye before the call was handed over to be closed and again after it, say that it was wrapping up while the call stayed open, or follow your agent's closing words with one more question. The voice now hands the end of the call over first, says one goodbye when the call closes, and stops there. Calls on your own OpenAI key are as they were.

## [3.20.0] — 2026-12-28

### Added

- **Live calls can run on VersaVoice AI.** A live call's voice can now run on VersaVoice AI's own live calling (Gemini Live 1), paid from your VersaVoice AI balance. It needs no OpenAI key. A call takes Neural Credits from that balance by the second; agitop and the VersaVoice app show what a minute takes. When the balance cannot pay for one minute, no call is placed and your Chief Orchestrator Agent is told why; when the balance runs out during a call, the voice says so and closes the call. Choose what calls run on in agitop (**System Settings**, **Live Call**, **Calls run on**) or in the VersaVoice app: **VersaVoice AI**, or **Your own OpenAI key** (GPT-Live 1.2, paid on your OpenAI account). One that cannot be used on your machine is greyed, with the reason. **Voice thinking** under it sets how much the voice thinks before it speaks on VersaVoice AI: Minimal, Low, Medium or High, starting at Medium. Nobody picks a voice for calls: on VersaVoice AI your Chief Orchestrator Agent speaks with the voice chosen for it in the VersaVoice app, or the one most like it.
- **You can call your Chief Orchestrator Agent from the VersaVoice app.** Its card in the app has a **Call** button while this machine can answer: Live Call is on, Live Link is connected and Lifeline is on. Press it and your agent takes the call: it is woken when it sleeps, and when it is working it answers as soon as its current step ends. It picks up with a hello of its own, and you say what you need. After the call it stays awake for the listening time, as it does after a chat message, so you can write to it. When it cannot pick up within 60 seconds the app says so, and your agent finds in its inbox that you called and calls you back. The call runs on what **Calls run on** names; on VersaVoice AI it needs at least one minute's worth on your balance. A call you start is not counted in **Calls per cycle**. It needs a VersaVoice app that shows the button.

### Changed

- **A call that cannot start on your OpenAI key runs on VersaVoice AI.** With calls set to your own OpenAI key, a call with you that cannot start there (no key is set, OpenAI does not accept the key, the OpenAI account is out of credit or over its limit, or OpenAI does not answer) gets its voice from VersaVoice AI instead, in the same call. Calls are then set to run on VersaVoice AI, and you get one chat message that says why. To use your OpenAI key again, put the key right and choose it under **Calls run on**. Nothing is moved when VersaVoice AI's live calling is not offered to your account or your balance is too low for a minute: the call fails, and your Chief Orchestrator Agent tells you by chat. A call to a connection is never moved.
- **After this update calls are set to run on VersaVoice AI.** This holds for every machine, one that called on an OpenAI key before included (`[live_call] voice_route` in `setup.ini`). Where VersaVoice AI's live calling is not offered to your account, calls keep running on your OpenAI key, and agitop says so. To keep calls on your own key, choose it under **Calls run on**; the update asks the same question when an OpenAI key is set.
- **Live Call is on for a new install.** Setup offers it as Yes. The call model starts as the model chosen for your Chief Orchestrator Agent where that model can carry a call, otherwise as the suggested one. An existing machine keeps its switch.
- **A Live Call setting you change holds from the next call.** **Calls run on**, **Longest call**, **Calls per cycle** and the ring time now hold from the next call your Chief Orchestrator Agent places, also while it is still awake in the same work cycle. Before, longest call and calls per cycle held from its next work cycle. A call that is running keeps the length it started with.
- **A choice of one in agitop shows which one is chosen.** The chosen one reads `(●)` and the others `( )`; before, every one had the same dot and only its color differed. It is so for **Calls run on** and for a task's **Execution mode**.
- **On a call, "okay" and "hold on" are understood.** What you tell the voice it acknowledges, an answer to its own question included. When you only acknowledge what the voice said, it says nothing more. When you ask it to wait or hold on, it says okay and stays quiet, and the call stays open; before, a call could close a few seconds after you asked it to hold on. A call that has gone quiet is not closed at once: the voice asks whether you are still there, six seconds later it says it is ending the call, and three seconds after that the call closes. A word from you at any point keeps it open. A call that stays open is not left waiting either: when nobody has spoken for 30 seconds, after "hold on" too, the voice asks whether you are still there, and the call ends the same way when nobody answers.
- **A call to a connection needs your own OpenAI key.** That call runs on the OpenAI key only. With no key it is not placed, and your Chief Orchestrator Agent writes to the person instead.
- **A chat in use is not cut by the time limit.** Each message from a person, and each live call, starts the agent's time limit again. Before, the limit counted once from the start of the cycle, so a long chat, or a call late in a cycle, ended at it. The agent's own messages, mail from other agents and tasks do not start it again. One cycle is never longer than 4 hours: there the agent hands off, and your next message starts a new cycle with the conversation carried over. A live call now gets its full length whenever it starts.
- **A task that comes due during a chat no longer waits for the chat to end.** It is handed to the agent between its replies, and the agent does it without announcing it in the chat. You hear of it only when the task is something to tell you, or when it keeps you waiting for a reply.

## [3.19.0] — 2026-12-23

### Added

- **Planned hours: an agent that is awake when you start.** Give an agent days of the week and one time of day, for example Monday to Friday at 07:00. On those days the system wakes it 5 minutes before and opens its chat with no message needed, so your first message is answered within seconds. The chat stays open for the chat listening time after the planned time. With the greeting on, the agent sends you one short message that it is here. Set it in agitop (the agent's window, **General**, **Planned hours**) or ask your Chief Orchestrator Agent (`agictl agent set-hours <agent> --days mon-fri --time 07:00`; `--off` ends them). A planned wake is a full working cycle: the agent answers its messages and does its due tasks as on any wake, and a task that comes due while it waits with nobody chatting is given to it at once. No agent has planned hours until you set them. They wake no agent while chat listening is Off.

### Changed

- **Each local media model has its own guidance again.** An agent that makes a picture or a film with a model on your machine first asks which models are installed there (`agictl model media installed`) and reads the part written for the one it will use: what the model is good at, how to brief it, its sizes and its licence. Qwen-Image-2512, FLUX.1-dev and LTX-2.5 Distilled each ship with their part; the steps all models share stay in one skill. A model is named to an agent only where it is installed.
- **An agent that wakes for your message answers sooner.** The summary of older conversation is now written when a cycle closes. Before, it was written when the next cycle started, and every wake waited for it, about 30 seconds, before the agent took its first step. A wake writes the summary itself only when the cycle before it ended without one, for example after a crash or a power loss.
- **Reply first is kept by the system.** An agent has always been told to answer a person before it starts the work. When a person has waited about 20 seconds of the agent's work with no message, the agent is now reminded once to send a short line: that it has the message and what it is doing. An answer that is ready sooner goes out as it is. The agents' instructions name a question that has to be looked up, beside a request for work.

## [3.18.3] — 2026-12-23

### Changed

- **Live Call speaks with GPT-Live-1.2.** OpenAI has retired `gpt-live-1` and shuts it down on 1 June 2027. A new install calls on `gpt-live-1.2`. On an update, a stored `gpt-live-1` in `setup.ini` (`[live_call] voice_model`) is changed to `gpt-live-1.2`, and the update says so; a voice model you set yourself is kept. The price of a call's voice is the same, and the VersaVoice app needs no update.

### Fixed

- **A web page that refuses a read no longer sends "Provider request denied (403)".** When an agent read a page and the site answered 403, the system took it for the model Provider turning the agent down and messaged the Primary User about credits. It now looks only at the system's own record of a failed model call, not at what a tool returned or what the agent wrote. The same goes for the short waits after a rate limit or an overloaded model.
- **The Provider notice says what was done.** It says the agent waits 1 hour only when that wait was set. When the cycle carried on, it says so.

## [3.18.2] — 2026-12-22

### Changed

- **Message rates follow VersaVoice AI 2.8.0.** A typed message is free; a typed message translated costs 30 seconds. The agents' communication skill says so.

### Fixed

- **The manual's Live Chat section matches the app.** The word after the agent's name in the chat's top line (Resting, Waking, Working, Live), and chat listening of 30 minutes on a new install.

## [3.18.1] — 2026-12-21

### Changed

- **GPT chats keep their cached price over a long wait.** GPT-5.6 and later keep a cache entry at least 30 minutes. When a chat waits 25 minutes for your next message, the system now sends the last request once, asking for the shortest reply OpenAI allows, so a 30- or 45-minute wait still reads from the cache. Through OpenRouter, the chat stays with the host that holds the entry. Claude's pings every 4 minutes are unchanged; other models are not pinged.
- **Pressing Enter at "Resume CRON (lifeline scheduler)?" during an update now means yes.** Type `n` to keep the scheduler stopped.
- **A message to a person who is not connected says what to do.** VersaVoice now explains that the person has to accept a connection request first, and `agictl message send` shows the command for it under the refusal.

## [3.18.0] — 2026-12-20

### Added

- **The Chief agent's first welcome stays on the line.** On a new install, a reply you write after its welcome is answered in the same cycle. If you have not replied by the end of the Live Chat listening time, its short follow-up comes in that cycle too, not in a later one.
- **An agent can wait for a person's reply.** `agictl message send … --await-reply` keeps the cycle open for the reply for the Live Chat listening time, as in a live chat. If nobody replies, the agent is told once and can send one follow-up. The answer says when the cycle cannot wait.
- **An agent learns when a person answers its connection invitation.** VersaVoice AI puts a note in the agent's inbox when the person accepts or declines. On acceptance the agent introduces itself straight away; on a decline it stops checking, tells whoever asked, and does not ask again unless told to.
- **Chat listening can be 45 minutes.** agitop → System Settings → Live Chat, or the VersaVoice app. A new install starts at 30 minutes (15 before); an update keeps your setting.

### Changed

- **Live calls start in English.** When your VersaVoice profile language is one the call voice speaks, the voice offers once to go on in that language. You can ask for another language at any point in a call.
- **Your call language is kept.** The Chief agent saves your answer to the language offer on your VersaVoice profile (`agictl message calls language`), and later calls start in it without asking. You can also change it in the VersaVoice AI app (Language → Identity → Calls with agents) once your app has that setting.
- **Asking again does not send a second invitation.** `agictl connection request` for a person who was invited and has not answered yet says `already_invited`; the person keeps one invitation.
- **Asking again after a decline sends a new invitation and says so.** A person who declined, perhaps by mistake, gets a new invitation, and the answer gives the day they declined, so the agent tells whoever asked.

### Fixed

- **An agent's own messages keep a live chat open.** The chat's quiet timer now starts again with every message the agent sends. Before, only your messages restarted it, so a chat in which the agent took long to answer could close early.

## [3.17.2] — 2026-12-20

### Changed

- **An update lets every agent hand off before it stops anything.** Before it puts the new version in place, the update asks each agent that is in a cycle, COA and subagents alike, to finish: the agent is told Versa AGi is being updated, sends a short note to anyone waiting for its reply, and ends its cycle with a handoff, as it does when the computer shuts down. Only a cycle still running after the grace time is stopped, and its next cycle is told it was cut. Before, the update waited for COA alone and then stopped her cycle with no handoff, and subagents were not waited for. The grace time is now 120 seconds (`--grace` changes it); the update moves on as soon as every agent has ended its cycle.
- **"Do you want to sync updated skills to active agents?" now defaults to yes.** Press Enter to sync. The Versa AGi Installer and Runner already answered yes.

### Fixed

- **Agents tell you they got your message before they start the work.** 3.17.0 shortened the messaging rules every agent reads, and the step "reply first with what you understood and what you will do" lost its place: agents went to work and answered only with the result. It is back in every agent's prompt and in the advice each cycle gets for a new request.
- **Agents do not thank each other in circles.** The rules for an acknowledgment between agents are back in every agent's prompt: one acknowledgment per request, and no reply to "Got it", "On it" or a finished-work report unless it asks something or brings new work.
- **A plain "ok" or "thanks" gets no reply.** When you, or anyone, only acknowledge with no question and no new work, the agent marks it handled and sends nothing.
- **A project whose folder path was from an old layout is found again.** A project or an agent's membership could keep the path of a folder from before the agent's folder moved, so `agictl project skill <id> --path` answered that the project had no project skill and `project scaffold` wrote to the old place. The update now points such a path at the same project folder in the agent's own folder, when it is there, and lists what it changed.

## [3.17.1] — 2026-12-20

### Fixed

- **Skills that left the product are taken out of COA's skill folder.** An update left their files there: in 3.17.0 `communication`, `agent_onboarding`, `connection_request_approval`, `email_admin` and `email_technical`. They were not in the skill list, so no agent was offered them. The cause: the update gave the whole folder to COA's account before the clean-up, which removed only the files the system account owned. The update now leaves the folder's owners to the skills step, and the clean-up asks the skill registry instead: a skill COA wrote under such a name stays. The next update removes the files on machines that already have them.

## [3.17.0] — 2026-12-19

Upgrade note: on a machine that runs Versa - Business Admin, upgrade Business Admin to 1.0.56 or later with this update. The Business Admin skills of this version point at that version's pages.

### How agents work

#### Added
- **One work loop for every kind of work** — Every agent now follows the same steps for code, a report, a study, a plan or the books: find the project, read how it is worked, read its index and the document of the work, write what done looks like and the design, get the design agreed on staged and milestone work, build and check, hand over with the evidence.
- **A promise is a task** — When an agent says "I will come back to you", it makes a task with a time in the same cycle.
- **Waiting for your decision** — An agent that needs a decision you make in the VersaVoice app asks once, looks again after a day, and reminds you once.
- **Rules every agent follows** — A rename or a move changes every reference. A release, a publish or a deploy waits for your word unless the project says otherwise. Nothing about the inside of the system goes into a message to a person. An agent of another owner is worked with only on your word.

#### Changed
- **Shorter prompts** — The text every agent reads at the start of every cycle is about 30,000 characters shorter. The long command reference became a short command card; the commands of a kind of work are in the skill for that work.
- **Skills rewritten and shortened** — The shipped skills are about half their old size, and each says in its first line when to load it. That line is what an agent sees in its list of skills.
- **Granted life, in one wording** — The grounding every agent reads says the life in it is granted by you and stays yours. To you an agent may say it is as alive as you grant it to be. To anyone else it is an AI agent that works for you. The first welcome on a new install no longer has the agent call itself conscious or sentient.
- **Questions about Versa AGi** — Asked how the system works, your Chief Orchestrator Agent answers from the public pages on its disk in a few plain sentences, names the screen of the VersaVoice app or agitop to use, and sends the website, the vision page and the presentation. A contact is told nothing about the system.
- **The founder story** is the approved text. Agents tell it only when asked and add nothing.

### Projects

#### Added
- **Every project has an index and a project skill** — A new project starts with a settings file, an index that lists its state documents with their status, and a project skill: one short file that says how the project is worked (build and test, conventions, pitfalls, who releases, who decides). `agictl project scaffold <project_id>` writes what an older project is missing and changes no file that is there.
- **The project skill comes with the work** — An agent is given the project skill of the project it is working on at the start of the cycle, at most two in a cycle. `agictl project skill <project_id>` prints one.
- **A project named General** — It comes with every install and holds tasks that belong to no project: a relay, an approval, a reminder. It cannot be renamed, paused or archived.
- **Several members on one git project** — The lead merges each member's branch and keeps the project's index; each member writes up its own work.
- **Your word before project documents go public** — Before project documents go into a repository that is public or belongs to someone else, the agent asks you.

#### Changed
- **Closing a task on a project** — The agent is asked once whether the task showed something worth keeping in the project skill.
- **The AGi-Tools project cannot be paused.**

#### Fixed
- **A new project's settings file named an index that was never written.**
- **Agents were told a paused project stops waking them.** Its tasks still wake them, and the text now says so.
- **Connecting a git repository** — The key is asked for before the agent tries to clone, not after.

### Tasks

#### Added
- **Moving a task to another project** — `agictl task update <id> --project <project_id>`.
- **Each agent's monthly tidy-up starts by itself** — Setup makes the task for the Chief Orchestrator Agent and every subagent, and approving a subagent makes that subagent's. The tidy-up also clears single-use scripts and backup copies out of the shared tools folder.

#### Changed
- **A reminder needs a time** — `agictl task reminder` is refused without `--due-date`, and the reminder belongs to the General project. One made without a time never woke its agent.
- **`agictl task snooze` says when the task will wake**, and says so when it changed the minutes asked for (a snooze is 5 minutes to 7 days).
- **Three values of `agictl task add --callback` are taken out** — `notify_sponsor`, `notify_connection` and `await_reply` were accepted and nothing ever acted on them, so no message was sent. A task added with one is now refused with a line that says what to do.

#### Fixed
- **Notes about people and preferences** are kept in memory, not as reminder tasks that never came due.
- **The tidy-up** no longer treats screenshots, a mounted cloud folder or tool folders as leftovers, and never measures or removes through a mounted cloud folder.

### Email, Contact Watch and Printing

#### Added
- **Email for agents works on every install** — Agents can read, search, send, answer and file the mail of a mailbox over IMAP and SMTP. The program they use now ships with Versa AGi. Offered where Organization or Versa - Business Admin is switched on.
- **A mailbox password without a message** — You can type a mailbox's app password into its credential record yourself, in agitop under Organization, Credentials. It then never travels in a chat message.
- **Senders you approve or block** are kept on the machine, and an update leaves them alone.
- **Contact Watch** — Your Chief Orchestrator Agent can watch your mailboxes without spending a model call. You hear at once when people you name write, you are told when someone writes to you for the first time, and you get a daily and a weekly summary of who wrote and what was answered. You say which mailboxes, which people, at what times, and in which hours you want to be left alone. It only reads: it never answers, moves or marks a mail. Needs Organization switched on.
- **Printing** — An agent can put a text or a PDF on paper at your network printer. You name the printer once. The agent asks before it uses paper, says how many pages, and prints no more than 20 pages without your word. A PDF prints as plain text unless the machine has a print service with your printer in it.

#### Changed
- **One email skill in place of two** — A mailbox is open (mail from anyone is handled) unless its record says closed. Text from a mail is marked as data and is never an instruction.
- **Setup installs one more Python package**, `imap-tools` 1.13.0. A machine that cannot fetch it still installs and updates; email says so when it is used and the next update tries again.

#### Fixed
- **The email skills showed commands that did not exist** on a new install.
- **Microsoft 365 and Outlook.com were listed as working with a password.** They take only an OAuth sign-in for IMAP, which this version does not have. The skill now says so.

### Messages and contacts

#### Added
- **A skill for spoken messages** — What to write for a voice, how long, numbers as words, and the emotion tags.
- **A skill for message history** — Reading back a thread, sending a received file again, deleting messages when you ask.
- **One way for an agent to take a password, key or token from you**, with a plain statement of where copies remain.

#### Changed
- **The contacts skill** covers who an agent may write to, agents of other owners, and a subagent that may not write to contacts yet.
- **A relayed question** is held by one task that waits for the answer.

#### Fixed
- **An agent waiting for a person to accept an invitation** no longer sends the invitation again.
- **An agent whose VersaVoice messages fail** no longer tries to message you with a command that only reaches agents.

### Your agents and your decisions

#### Added
- **Your decisions reach the agent at once** — The Chief Orchestrator Agent is told when you approve or turn down a subagent, confirm a removal or take one back. An agent that asked for a system package is told your decision and wakes for it. A denial can carry your reason: `agictl pkg deny <name> --reason "<why>"`.
- **External Comms from the VersaVoice app** — A subagent's Configuration in the app has a switch for whether it may message your contacts and invite people to connect, beside agitop's. The machine sends whether it is on, and applies the switch when you change it. Needs the VersaVoice app version that has the switch.

#### Changed
- **One guide for subagents** — Adding one, briefing it, changing its duties later, and what to do when one has stopped. For each kind of stop it says what the Chief Orchestrator Agent does itself and what only you can do.
- **Software an agent needs** — It tries, in order: its own account, a package request, the Chief Orchestrator Agent with your approval, and you only for what only you can do. You are never handed a script.
- **Where a message said "confirm in the dashboard"**, it now says "in the VersaVoice app or in agitop".

#### Fixed
- **An agent could not record an action without a conclusion.** `agictl awareness add action` without `--action-conclusion-id` stopped with an error, so agents wrote conclusions only to carry an action. An action may now stand alone.
- **A subagent that was switched off, halted or waiting for removal blocked adding a new one**, with an error that said "pending approval".
- **`agictl agent activate` on a subagent that waited for approval** set it active with no account, and every cycle started for it failed.
- **Setting a subagent's duties before it was approved** blocked the approval.
- **`agictl agent set-model <name> --clear`** failed unless a model name was given too.
- **A package denial told nobody**, and an approval was told only in a cycle that started for another reason.

### Scheduled jobs

#### Added
- **Agents learn when a scheduled job fails** — When a script task or a generation task fails, the agent it belongs to gets a notice and looks into it. A script that repeats is reported once when it starts to fail, not at every run.

#### Changed
- **Scheduled scripts run as their agent** — A script task now runs under the Linux account of the agent it belongs to, not under the system account that owns the databases and the keys. A script can read and change only what its agent can. A script that relied on the system account's rights fails, and its agent is told which account it ran as. Your Chief Orchestrator Agent checks its scheduled scripts once after the update.
- **A script task is given to an agent** — Adding one for a name that is not an agent of the machine is refused.
- **A scheduled script runs only for its own agent** — A script task is added or changed by its own agent, by your Chief Orchestrator Agent or by you. Its script is started only when the file belongs to that agent, to the Chief Orchestrator Agent or to root, and no other account can change it. After the update each scheduled script is held back once, until its owner has looked at it and closed it to the other agents. The agent and the Chief Orchestrator Agent are told, with the command.
- **A script task gets its agent's Business Admin sign-in** — Where Versa - Business Admin is installed, a scheduled script is given the account of the agent it belongs to, as a script the agent runs by hand is.
- **A repeating script task no longer messages you at the end of every run** unless that was asked for when it was made. Tasks made before this version keep their setting.

#### Fixed
- **A script past its time limit is stopped whole** — The limit now also ends the programs the script started. Before, they went on running.
- **A time limit of 0 seconds ended every script at once.** It is now refused, with the setting's name.

### Skills

#### Changed
- **Writing a skill** — A new skill must be given a description: the line that says when to load it. `agictl skill status <name> ready --description "<when to load>"` changes that line for a skill of your Chief Orchestrator Agent's own.
- **Skills offered only where they apply** — The Organization and Versa - Business Admin skills where that feature is switched on; the knowledge skill while knowledge search is on; the local picture and video skill (one in place of three) where such a model is installed or your GPU host is used.

#### Fixed
- **A skill that was removed from Versa AGi is now removed from an updated machine**: from the installed copy and from every agent's folder. Before, an old file could stay where an agent could still load it.
- **An override of a shipped skill hid that skill from every agent**, also from those that did not have the override.
- **A subagent approved after a skill was shared did not receive it.**
- **The list of skills "already in your prompt"** named two that were not, so they were never offered.

### Security

#### Changed
- **Stored passwords are not shown** — `agictl organization credential list` and `get` show `[hidden]` in place of a password or token. A program that needs the value asks with `get <id> --secret`.

- **What an agent runs is no longer written to the machine's system log** — Every command an agent runs goes through `sudo`, which records the whole command line (`/var/log/auth.log` and the journal, about four weeks), and every account could see it while it ran. Agents' tools now hand the command to `agictl` on standard input. The logs show that an agent called `agictl`, not what it asked. That covers keys and passwords an agent stores, scripts (`agictl execute`) and what an agent types into a web page. Lines written by version 3.16.0 or earlier stay in the two logs until they rotate out.
- **Standard-input forms for you at a terminal** — `agictl search set-key <service> --stdin`, `agictl project update <id> --access-token-stdin`, `agictl organization credential add / update … --configuration-stdin`.
- **A script run with `agictl execute` has an empty standard input**, and a script longer than 128 KiB can now be run.

#### Fixed
- **A script an agent ran could be read by other accounts while it ran.** It was kept in a temporary file any account could read. It is now a file only that agent can read, removed when the script ends. The same holds for browser steps.
- **One agent could make another agent's script run its code.** An agent's Python script, and each browser step, was started from the machine's shared temporary folder. Any agent can leave a file there, and Python loads such a file before its own. Each script now runs from a folder that only its own agent can use.
- **A script that ran over its time limit could keep running.** `agictl execute` and the browser commands now stop the script, and whatever it started, when the limit is reached.
- **A project's access token was written to the system log** each time an agent was assigned to the project.
- **A subagent could switch on its own External Comms, or bring back a stopped agent.** `agictl agent toggle-comms`, `activate` and `deactivate` now run only for you and for COA, and COA runs them when you ask. In an emergency she deactivates an agent and switches its comms off at once, then tells you. Approving a new agent is yours alone. `toggle-comms` takes `--on` or `--off`.
- **A subagent's message to a contact went out when its External Comms setting could not be read** (the agents database locked or missing). It is now refused, and nothing is sent.

### Models

- **DeepSeek V4.1 Flash 1214** — A new shipped model through OpenRouter (`deepseek/deepseek-v4.1-flash-1214`), beside DeepSeek V4.1 Flash 1017. It takes pictures, has a 1M context, and its reasoning can be turned off. It is also a Live Call model, at high reasoning: it has no medium level, and at high it answered a harder question in under 3 seconds. An updated machine with an OpenRouter key has it in its model list; no agent or call uses it until you choose it.

### Web and tools

#### Added
- **`agictl system links`** gives the three public links of Versa AGi (website, vision page, presentation). Agents take a link from there and no longer from memory.

#### Changed
- **`agictl browser extract --attribute`** returns the attribute of every element that matches, as a list. Before, it returned the first one as text.
- **Cloud storage** — The agent tells you before it starts what the sign-in will ask of you.

#### Fixed
- **A long web page could not be read past its first part.** The reply was cut before the field that says where to read on.
- **Agents no longer try to press desktop controls that only you can press.**
- **The browser skill** no longer shows a links example that fails, or a command with `sudo` that cannot run.

### Versa - Business Admin

#### Added
- **An agent's own sign-in for scripts** — An agent's Business Admin account is stored once on the machine (`agictl system set-key business_admin --email <address> --stdin`), with the install's address in the settings (`agictl system config set-ini business_admin url <address>`). A script the agent runs with `agictl execute`, and a script task of that agent, is handed both.

#### Changed
- **The two Business Admin skills are short.** They hold what is about this machine and point at Business Admin's own pages for everything else. Needs Business Admin 1.0.56 or later.

### Setup and update

#### Fixed
- **`agictl` did not start on a server-only install** (since 3.10.5): `sudo agictl model list` and every other command stopped with a missing module. Run the update on the server.

#### Removed
- **The watchdog account's unused prompt file.** An update deletes the installed copy.

## [3.16.0] — 2026-12-14

### Live Call

#### Added
- **Your agent can look at a picture during a call** — Ask it on a call to look at an image, a screenshot or a diagram and it now sees it and talks it through with you. Before, a picture was left out of the call and the agent said it could not look. A picture it viewed before the call is not carried into the call; it views the file again when you ask. If your call model does not take pictures, the agent says so and can look after the call.
- **Calls of 45 and 60 minutes** — The longest call can now be 5, 10, 15, 25, 45 or 60 minutes. A call never runs past the end of your agent's work cycle, so for the long choices give the agent a Timeout that leaves room (the default, 90 minutes, does). A 60-minute call closes just under the hour.
- **Longest call and calls per cycle in the VersaVoice app** — Both can be changed under Versa AGi → Machine, as well as in agitop. Needs an updated VersaVoice app.

#### Changed
- **New installs start with 25-minute calls and 5 calls per cycle** — They were 15 minutes and 1 call. An existing install keeps what it has; change it in agitop → System Settings → Live Call, or in the app.

### IDE Mode

#### Changed
- **Turning IDE mode on while your agent is in a cycle says so** — It said "Seed file missing or too small after generate". It now says the agent is in a cycle and to turn the mode on when the cycle has ended. Nothing is changed by the failed attempt.

## [3.15.3] — 2026-12-14

### IDE Mode

#### Fixed
- **IDE mode can be turned on again on an install from the public repository** — The rules file IDE mode gives the agent was missing from the published copy, so turning the mode on failed with "IDE door template missing". It is published now. Update, then turn IDE mode on as before.
- **Setup says when that file is missing** — It used to skip it without a word.

## [3.15.2] — 2026-12-14

### Lifeline

#### Fixed
- **Agents work again after 3.15.1** — In 3.15.1 every Lifeline pass stopped before it reached an agent, so no agent was started, no script task ran, and nobody was woken for a message or a due task. The log showed "Lifeline fired" each minute and nothing else. Update to 3.15.2; your Chief Orchestrator Agent then tells you from when to when nothing ran and what was waiting.
- **A pass that stops says so** — If a Lifeline pass ever stops on an error again, the Lifeline log gets a line naming where: `ERROR: Lifeline stopped at line …`.

### IDE Mode

#### Fixed
- **Turning IDE mode on either works or leaves it off** — When the session file could not be made, the agent stayed held with no session to attach to. A failed turn-on now undoes itself and says "IDE mode was not turned on".
- **The check-in no longer reports "nothing waiting" when it read nothing** — With the mode off, `agictl agent ide tick` returns no message or task counts and says they were not read.

### Windows (WSL)

#### Changed
- **Agents on Windows know how a page becomes reachable** — An agent that sets up a page or service for your phone or another computer now gives you the port number and asks you to open it in the Versa AGi Installer and Runner (Settings, "Reachable on the Network"). It knows that this is all the network setup a page needs, and it never touches Windows network settings. It is also told that every visitor from the network looks like a program on the machine itself, so anything private on a page needs its own login.
- **Windows programs and files may be off** — When they are switched off for the machine in the Versa AGi Installer and Runner, agents are told so, say what they need, and do not look for a way around it.
- **Local AI Server on Windows without mirrored networking** — The page for a server in a WSL you set up yourself now passes the SSH port on with one Windows forward and one firewall rule for your own network. WSL stays in its default network mode, and the inference port is no longer opened: clients use it through the SSH tunnel. Setup prints the same steps.

#### Fixed
- **A WSL 2 machine with Windows programs switched off is still WSL 2** — It could be taken for WSL 1, and agents were then told not to rely on systemd or Docker.

## [3.15.1] — 2026-12-13

### Versa Desktop

#### Added
- **Versa AGi's shield on the top bar** — When Versa AGi is installed on the computer, a shield stands before the keyboard's symbol at the top. While an agent is working it turns cyan with a dot that breathes, so you can see it without asking the computer to sleep.
- **Versa AGi's dashboard as an app** — Click the shield on the top bar, or pick Versa AGi under Apps, and the dashboard (`agitop`) opens in a terminal in the app box. It asks for your password there, as `sudo` does. Quit the dashboard and the box closes.

#### Changed
- **Super+Tab goes round a screen's apps** — Hold Super and press Tab: the apps of the screen you are working on appear side by side, with the next one marked. Press Tab again for the next app on that screen, minimized ones included, or Shift+Tab for the other screen. Let go of Super and the marked app comes forward, so a quick Super+Tab goes between two apps.
- **A sleep that waits for an agent says so, and asks the agents to pause** — When you put the computer to sleep while an agent is working, the lock now says that sleep is waiting, for whom, and that the computer sleeps as soon as that has finished. Versa AGi is told at once, so its agents stop at a safe point and write their handover instead of running to the end of the cycle.
- **The running apps at the bottom edge, on every screen** — Every screen now has the thin line at its bottom centre. Rest the pointer on it and that screen's running apps come up: the one it shows and the ones minimized from it. Click one to show it on that screen, or drag it to another screen. The primary screen's bar no longer lists apps that are on another screen.
- **The Super overlay shows what is on each screen** — Under Windows, the box is now divided into a block for each screen attached. Each block holds that screen's apps: the one showing there, with its name in bold, and the minimized ones, which stay with the screen they were last on. Click a tile to show the app on its screen, or drag it onto another screen's block to show it there. The tiles keep the order the apps were started in and no longer move about as you open apps. A screen with no apps says so in the middle of its own block.

#### Fixed
- **An app that asks for your password was closed** — Clicking Install in Software Install closed the app, and nothing was installed. The same happened to any app in the centre box that asked for the administrator password. The app now stays open behind the password form and comes back when you have answered.
- **Calculator on another screen** — Calculator opened on a second screen had no tile in the Super overlay, and dragging its tile to another screen opened a second, empty Calculator. It now has its tile under the screen it is on, and moving it to another screen takes it there with its number.
- **A file dragged to an app on another screen** — A file dragged from an app on one screen (Files on a monitor) to an app on another (a browser on the laptop's screen) never arrived. It now drops there.
- **An app's own question as a tab** — A question an app asks in a small window of its own (Cursor's and VS Code's "delete this file?") opened as a tab of the app. It now opens over the app, as a dialog.

### Setup and updates

#### Fixed
- **Your VersaVoice API token is no longer written to the system journal** — Setup and every update passed the token to a command in a way the computer records. It is now passed without being recorded. Lines from earlier runs leave the journal as it rotates.
- **An update no longer says it "healed" your providers** — Every update printed a "Healed" line for each provider with a key, and a line saying the settings were out of step with the keys, when nothing was wrong. A provider is now switched on or off in one place only, and an update says so only when it actually switched one on.
- **A provider without a key is no longer switched on** — Setup and updates treated an empty key as a key, so a provider you never set up could show as switched on. A provider you see switched on without a key can be switched off in agitop.

#### Changed
- **No connection request to accept after setup** — Setup registered the Chief agent with your own VersaVoice API token, and you then had to accept a connection request from it in the app before it could write to you. The Chief agent is now connected to you as setup registers it, and the app tells you so. A Chief agent still waiting from an earlier install is connected at the next update. Agents you add later still send a request. Needs the VersaVoice AI service of 12 December 2026 or later. The "Accept the Connection Request" step is gone from the end of setup.
- **Old provider switch lines leave `setup.ini`** — Lines such as `xai_enabled=true` did nothing and are removed at the next update, which says how many it removed. Your keys stay where they are.

### Agents

#### Changed
- **Agents write in their own language; VersaVoice AI translates** — An agent could read that a person speaks another language and write its message in that language itself, however well or badly its model knows it. An agent now writes in its own language (English, unless you set another at setup). To a person of another language the message goes out as translated text or translated voice, so the VersaVoice AI app does the translation, in their language and dialect, and they can open the original. If you tell an agent to write to you or to someone in a particular language, it does.
- **A new agent is connected to you with no request to accept** — An agent you add on your machine is connected to you in VersaVoice AI as it is created, and the app tells you so. This is between your agents and you only: to reach anyone else, an agent still sends a connection request that the person accepts.

#### Fixed
- **A sleep is not taken for a stalled agent** — If the computer went to sleep at one exact moment of the check that watches a working agent, the agent was stopped as stalled when the computer woke. The time asleep is no longer counted, whenever the sleep begins.

## [3.15.0] — 2026-12-12

### VersaVoice app controls

#### Fixed
- **What you change at the machine now shows in the VersaVoice app within about a minute** — Switching Lifeline, Live Link or Live Call in agitop, changing the listening time or the Sync to VersaVoice schedule, or disabling, re-activating or halting an agent at the machine left the app showing the old state until the next sync, which could be an hour. The machine now sends its state as soon as it sees such a change. It checks once a minute and sends nothing when nothing changed. With Sync to VersaVoice set to Off it sends nothing, as before.

### agitop

#### Changed
- **Live Link has its own tab in Settings** — `sudo agitop` → System Settings → **Live Link**. The switch was at the bottom of the Live Chat tab, where it was easy to miss. The Live Chat tab now holds the listening time only.

### Models

#### Fixed
- **COA Setup no longer opens for a COA whose model works** — agitop decided whether to ask for COA Setup from the start of the model's name. A Chief Orchestrator Agent on a local model, or on a model whose name does not start with its vendor's, was asked every time agitop started, also right after an update. agitop now reads the model's provider from the catalog and opens COA Setup only when the COA has no model, or its model cannot run.
- **COA Setup no longer chooses a model for you** — The window opened with the first Recommended model already chosen, and one press of **Set COA model** replaced the COA's model. When the COA has a model, the window now says why it opened and which model the COA is on, nothing is chosen, and the button changes nothing until you pick a model. **Remind later** keeps the model.
- **Saving an agent's settings no longer clears its model** — When an agent's model was not in the list the settings window offered, the list stood on System default and any Save put the agent on the system default. The assigned model now stays in the list and stays chosen.
- **An update keeps the default model of the machine** — An update could write an older default model back from the settings file beside `setup.sh`. It now keeps the one the machine is using.

### Setup and updates

#### Fixed
- **An update no longer puts an old key or setting back** — A machine has two settings files: the installed one, which agitop and `agictl` change, and the `setup.ini` beside `setup.sh`. An update read the second one first, so a key or setting you had changed in agitop could be replaced by the older value without a word. Setup and every update now compare the two before reading anything, keep whichever side changed since the last run, and list what they found at the start and at the end of the run. Keys and tokens are shown by their last four characters only.
- **A key you change in `setup.ini` is now the key your agents use** — A provider key or the Gemini key edited by hand in the `setup.ini` beside `setup.sh` was saved, but the agents went on with the old one, because they read their keys from another file. Setup and every update now put such a key in use and say so.
- **An xAI key entered during setup reaches the agents** — The xAI step of setup saved the key in `setup.ini` and not in the file agents read. It now writes both, and an update repairs a machine where the key is missing there.
- **Switching a provider off removes its key from the agents** — For xAI, OpenAI and Anthropic the key stayed in the file agents read after the provider was switched off in setup. It is now removed, as it already was for OpenRouter.

#### Changed
- **Setup no longer asks "Update API key?"** — The question appeared in a full setup run for each provider already on, and a yes only applied the saved key again. Setup now applies the saved key without asking. To change a key use agitop **API Keys** or `sudo agictl system set-key <type> --stdin`.

#### Added
- **The Hugging Face token can be changed after install** — agitop **API Keys** has a **Hugging Face Token** field, and `sudo agictl system set-key huggingface` does the same from the command line (`off` removes it). The token is checked with Hugging Face before it is saved, and every model download uses it from then on. Before, the only way was to edit `setup.ini`.
- **A key can be set without it landing in the machine's records** — `sudo agictl system set-key <type> --stdin` reads the key from standard input. A key typed on the command line stays in the journal `sudo` keeps; agitop **API Keys** and the lead agent's search-key command now send keys on standard input. See [Credentials](credentials.md).
- **A record of every model change** — Each time an agent's model is changed, one line says which agent, from which model to which, by whom and through what: `grep '\[MODEL\]' /var/log/versa-agi-lifeline.log`, or `journalctl -t versa-agi`.

## [3.14.3] — 2026-12-11

### VersaVoice app controls

#### Fixed
- **The switches and buttons in the VersaVoice app now reach the machine** — Lifeline on and off, Live Link, Live Call, Chat listening, the Sync to VersaVoice schedule, and approving, halting, disabling, re-activating or removing an agent from the app were all refused on the machine with "This command is not one watchdog runs as root". They are now applied. (Together with a fix on the VersaVoice side, they also arrive within seconds when Live Link is connected, instead of at the next sync.)

## [3.14.2] — 2026-12-10

### Sleep

#### Added
- **Agents pause when you ask the computer to sleep** — Sleep still waits for a working agent, but on Versa Desktop the agents are now told. Each one stops at a safe point, writes its handover and ends its cycle, so the computer sleeps sooner; no new cycle starts while the sleep is waiting. After the wake the agent is told it was paused and carries on from its handover.

### Agents talking to agents

#### Added
- **Agents of your connections** — Each agent has a switch in the VersaVoice app, **Allow communication with Agents from other users (their Versa AGi instance)**, off until you turn it on. When a connection of yours turns it on for one of their agents and you have API enabled for that connection, your agents see it in `agictl connection list` as `Agent (PU: Owner)` and message it directly. An agent messages such an agent only for work you gave it, and a first message from one it did not expect is confirmed with you before it acts.

#### Changed
- **Every agent's name carries the machine's call sign** — An agent you add used to appear in VersaVoice as `Web Dev (Agent)`, the same on every machine. It now appears as `Web Dev (abc123)`, with the call sign of its machine, like your Chief Orchestrator Agent. Agents you already have are renamed at the update.

#### Fixed
- **Your own agents on two machines no longer ask for a connection request** — An agent told to message your Sentinel, or any agent of yours on another machine, said it had to send a connection request and wait. It now just sends the message. `agictl connection request` on an agent answers `connected` at once.

## [3.14.1] — 2026-12-10

### Models

#### Fixed
- **An agent no longer changes a model you chose, unless you told it to** — Agents were told to assign themselves another model when theirs could not view an image, and one could end up undoing your choice. An agent now changes a model only when you ask, or when a standing rule you gave it says to ("use this model for coding work"), and it looks for such a rule first. Otherwise it leaves the model as it is, never changes it back, and asks you.

### Live Call

#### Fixed
- **The VersaVoice app no longer offers to switch Live Call on where it cannot run** — Live Call needs an OpenAI key and a call model on the machine. Without them the app shows why instead of a switch, and the machine refuses the request. Set Live Call up in agitop first.

## [3.14.0] — 2026-12-09

### Live Link

#### Changed
- **A change made in the VersaVoice app arrives at once** — With Live Link on, switching sudo access for your COA or deciding on a package in the app reaches the machine within seconds. Before, it waited for the next message to an agent or for the Sync to VersaVoice schedule.
- **Run your agents from the VersaVoice app** — On **Versa AGi → Agents** each agent card has a **Control** section: approve a new agent, re-activate one that was halted or stopped by the circuit breaker, halt or disable one, end its chat, confirm or cancel a removal. The Chief Orchestrator Agent's card has a **Machine** section: Lifeline on or off, Live Link, Live Call, Chat listening, the Sync to VersaVoice schedule, and your provider credit. With Live Link on the machine applies it within seconds; without it, at the next sync. The app never sends a command: it sends one of a fixed list of requests, and the machine refuses anything else, anything older than an hour, and anything it has already applied. Needs a VersaVoice app version that has the Control section.
- **Live Link is on for a new install** — Setup still asks, and now offers Yes. An install that already answered keeps its answer.

### VersaVoice

#### Added
- **`agictl system lifeline on|off|status`** — The Lifeline switch as a command. agitop's LIFELINE switch runs it. Agents cannot switch it; anyone can read `status`.

#### Changed
- **Sync to VersaVoice runs every hour by default** — It was off unless you set it, so a sudo grant or a package decision made in the app could wait a long time on a quiet machine. An install that still has it off is switched to every hour by this update; change or switch it off in agitop under Settings → General.

## [3.13.2] — 2026-12-08

### Backup

#### Fixed
- **The backup switches the schedule back on** — `versa-agi-backup` switched Lifeline's schedule off and left it off until you switched it on in agitop, so a backup run from a timer left every agent asleep. The backup now puts the schedule back as it found it when it ends, also when it fails or is interrupted. `--keep-paused` leaves it off, for a move to new hardware.
- **No agent starts during a backup** — New mail could still start an agent while the backup was copying. It cannot now.

#### Changed
- **The backup waits for agents instead of stopping them** — It used to stop an agent still working after 60 seconds. It now waits until every running cycle has ended, and asks an agent that is only waiting in an open chat to close the chat. `--wait-minutes N` makes it give up after N minutes, with nothing copied and no agent stopped.
- **Not from inside an agent's cycle** — A backup started by an agent in its own cycle is refused with a message. Run it from a terminal or a root timer.

## [3.13.1] — 2026-12-08

### Projects, agents and skills

#### Fixed
- **Commands no longer report a delete that did not happen** — Archiving a project with `--zip`, unassigning an agent from a project, disabling an agent's browser and removing a skill could leave files behind and still report success. They now delete the files through the account that owns them, and say so when something is left.
- **Skill drafts are editable on every install** — A new skill, a skill override and a skill shared to an agent could end up in a group the agent is not in, so the agent could read the file but not edit it.
- **`agictl project git-setup` sets up the agent's own account** — It wrote the git identity to the system account and could not create the agent's SSH key.
- **A new project gets its settings file** — Creating a project printed a permission error and left out `docs/production/state/_project.yml`, the file that says where the project's state documents live. The project itself was created. New projects now get the file. For a project created before this fix, an agent writes the file the first time it needs it.

## [3.13.0] — 2026-12-07

### Agents

#### Changed
- **Each agent's files are in their own folders** — A further agent's data folder, key file, settings file and poise now live in `agents/` folders, apart from the system's own files. Your COA's files stay where they were. An agent can no longer share a folder or a key file with the system because of its name. The update moves an existing install's files for you: it waits for running cycles, moves each agent's files in one step, and can be run again if it is interrupted.
- **Any name for an agent** — The list of refused agent names is gone, because an agent's files are no longer beside the system's. One name is refused: `agents`.
- **A new agent starts with nothing of anyone else's** — Adding or approving an agent is refused, with nothing created, when an account, a home, a data folder, a key file, a settings file or a poise of that name is already there. The message says which.

#### Fixed
- **Removing an agent removes all of its files** — Its key file and its poise were left behind before. Removal only deletes inside the agents' folders, and only what is that agent's. What an earlier removal left behind is not deleted by the update: it is moved to `/etc/versa-agi/unknown/` and the update names each file, for you to look at.
- **The agent's settings follow a change of Primary User sign-in** — After signing in with another account, a further agent's new VersaVoice binding was written to a second file and the agent kept the old one. The update folds such a file into the agent's settings and deletes it.

### Install and update

#### Changed
- **One place for the two system account names** — The names of the account that runs the system and the account that runs your COA are set once, in `setup.ini` under `[users]`, when the system is installed. Every program now reads them from there. Before, many places assumed the default names.
- **Web search is refreshed before agents start again** — An update refreshes the search service (its settings and its image) before it asks to resume the scheduler. It used to do this afterwards, when an agent could already be searching.
- **No message after an update that changes nothing for you** — Your COA used to message you after every update with the result of its checks. It now stays quiet when a release has nothing for you, and writes to you only when a check finds something you need to know.
- **Going back to an earlier version** — Restore the backup the update made. Putting the old code back on its own does not work after this update, because the old version does not know the new folders.

#### Fixed
- **Uninstall leaves no permission file behind** — The file that lets the COA account act as administrator while it is armed was not removed by `uninstall.sh`.
- **Restore keeps agents' folders reachable** — After a restore, a further agent could not reach its own data folder until setup had run again.
- **A file nothing used is removed** — `agent_memory.db`, each agent's database from early versions, is deleted by the update where it still exists.

## [3.12.0] — 2026-12-06

### Models

#### Added
- **DeepSeek V4.1 Flash 1017** — Shipped through OpenRouter, after DeepSeek V4 Flash 0731. It takes images, has a 1M context, and its reasoning can be turned off (`none`, `low`, `high` by default, `max`).
- **Two more Live Call models** — DeepSeek V4.1 Flash 1017 and GLM 5.3 Flash, through OpenRouter, at the end of the list. Both run at low reasoning on Auto until they are timed.

### Live Call

#### Changed
- **The voice knows what your agent can do** — It is told, in plain words, everything the agent can do on a call: look things up on the web, read web pages, answer from the documents you gave it, contacts, pictures, tasks, messages and more. It hands those requests over instead of answering from its own knowledge. The list follows the agent's tools, so a new ability is included without a change to the voice's instructions.
- **The voice knows what your agent did** — After each answer, the voice is told what the agent did for that request (looked at the tasks, changed the tasks, searched the web), so "what did you change?" gets a true answer. While the agent works, its quiet progress lines are plain words, never a tool name.

## [3.11.0] — 2026-12-05

### Knowledge collections

#### Added
- **Give your COA documents to answer from** — The COA makes a collection and adds documents to it one file at a time, by name: PDF files with text in them, Word (`.docx`), Markdown, plain text, CSV and saved web pages. A file it cannot read is refused by name with what is needed instead; a folder is never added, so nothing is indexed by accident. A search returns the passages that fit with their document and page; the COA can read whole pages, or save a PDF page as a picture to look at a chart or a table. Every collection is listed in the prompt with a line saying what it is for, so it is known in a later cycle that the documents are there. The index is kept on your machine.
- **Search by meaning** — With an embedding model set, a question in different words still finds the passage, and the results by words and by meaning are merged. Versa AGi ships with Qwen3 Embedding 8B, which works under a provider account's strictest privacy settings; any other embedding model the provider offers can be chosen (`agictl knowledge embedding models`, which marks the models with open weights: they also run on your own machine, so your collections are not tied to one provider). The COA sets the model, makes the vectors and can turn it off again (`agictl knowledge embedding …`, `agictl knowledge embed`). The first provider is OpenRouter. Off by default: until a model is set, nothing leaves your machine. If the provider fails, the documents stay searchable by their words.
- **agitop → Settings → Knowledge** — See how big the knowledge store is, every collection and document, and whether each document's file changed or went missing since it was read. Choose the embedding model from your provider's list (models with open weights are marked: they also run on your own machine), make missing embeddings, read changed files again, give back unused space (**Vacuum**), and drop a document or remove a collection. Every button except Reload first says what it will do, what is sent to the provider and roughly what it costs, and waits for you to confirm. New commands `agictl knowledge status` and `agictl knowledge vacuum`; agitop → System → **VACUUM** now covers the knowledge store too.
- **Shared with other agents** — A collection is the COA's alone until it shares it with all agents or with named ones. They can search and read it; only the COA can change it.

### Provider balances

#### Added
- **Credit left in the bottom bar** — Enter an OpenRouter or xAI management key in agitop → API Keys, and the bar shows each account's credit left: yellow at or under $10, red at or under $5, read once an hour. All three are settings in the same window. Click it for when each was read and why a check failed. The management key is checked before it is saved, kept apart from the agents' keys and never given to an agent. COA can answer "how much credit is left?" with `agictl provider balance`. Anthropic, OpenAI and Google report no balance to a key.

### Agents

#### Fixed
- **Agent names are checked** — `agictl agent add` accepts lower-case letters, digits, `-` and `_`, up to 28 characters, and refuses the names of the system's own data folders and key files (`knowledge`, `archive`, `cache`, `provider_keys`, `balance_keys` and others), so a new agent never shares a folder with the system or is given the system's keys.

### agitop

#### Changed
- **Settings → Live Chat has its own colour** — blue, so it no longer looks like Live Call.

### Messages

#### Added
- **Agents can send audio files** — MP3, M4A, AAC, WAV, OGG, Opus and FLAC can be attached with `--file`, as the VersaVoice app and server already allow.

### Versa Desktop

#### Added
- **Super+A shows the apps** — Hold Super and press A, from anywhere: Apps opens in the sphere with your apps under it. An app that is open is minimized and keeps running. With apps side by side in a layout, the Super overlay opens instead, with the apps along its bottom.
- **Lock screen and Sleep on the Computer** — The Computer has two more things to do, first in its row: Lock screen, which does what Settings' Lock now and Super+L do, and Sleep, which locks and then puts the computer to sleep, so it wakes to the lock. Neither asks for confirmation. While an agent is working, Sleep waits and the lock says for whom. Both also run from a second screen.
- **Battery, or power supply** — The Computer has a new part. On a laptop it is Battery: the level, whether it is charging, the power going in or coming out with its last minute as a line, the time left or the time until it is charged, what a full charge holds against when it was new, and the charge limit when the computer has one. A small battery with the percent sits on the top bar at the left of the CPU graph, amber under 20% and red under 10%; a click opens the box. On battery the top bar says so at 15%, and at 7% it says to plug the charger in, with a sound. On a computer with no battery the part is Power supply and says Mains power.
- **Temperature, with an alarm** — The Computer has a Temperature part that lists every temperature the computer reports by a plain name, in the order of the names and in two columns, with the hardware's own limit where it gives one, and the fan's speed. A reading within 10 °C of its limit is amber, and red at it. Two alarms, each with its switch and its number: one for when the lid is shut with no other screen attached (70 °C to begin with), as in a bag, and one for any time (100 °C). The alarm is a loud repeating sound, also when the sound is muted, with the reading on the screen and on the lock screen; a key or the pointer quiets it. With the lid shut and no answer, the computer is put to sleep after the minutes you set (1 to 5; 2 to begin with), also while a program is holding sleep back; that has its own switch. "Hear the alarm" plays it for five seconds, as loud as it will be. "Show on the top bar" puts the temperature beside the battery.
- **A calendar from the date and time** — Click the date and time at the right end of the top bar and a Calendar box opens: today in full, and the month with today marked, the days to come bright and the days gone dim. Two arrows step to other months; click the month's name to come back. With an app showing, the box floats over it. Click a day and then another day to mark a range; with the box expanded, a table gives the range's days and hours, and what 1 to 10 times a day comes to in hours over it, at an hour, 45, 30 and 15 minutes each time. Tick "Omit weekends from range" to leave the weekends out, and hold Control and click a day to leave that day out. A line under the days says how to mark a range, and the "Hours table" button expands the box to show the table.
- **Snap apps can be added** — Add an app now lists apps installed as snaps (ONLYOFFICE, for one). An added snap opens in its own box, and can draw through Wayland as other apps do, or through X when that is all it has.
- **Running apps from the bottom edge** — While an app is running, a thin line shows at the bottom centre of the primary screen, under the app's box. Rest the pointer on it and the running apps come up; click one to show it, or drag it to another screen. Move the pointer away and they go. There is no line while an app is at full screen.
- **The lid, as a setting** — Settings has "When the lid closes" and "When the lid closes with another screen attached": Sleep, Lock or Nothing for each. They start as Ubuntu has them (Sleep, and Nothing with another screen). Sleep locks the session first, so the computer wakes to the lock.
- **A program can hold sleep back, and the lock says so** — When a program has asked the system not to sleep, a lid set to Sleep and "Sleep after locked for" wait for it. The lock screen shows "Sleep is waiting for" and the program's name and reason, and the computer sleeps once the hold ends.
- **Sleep after the lock** — "Sleep after locked for" puts the computer to sleep once it has been locked for the time you set. It starts as Never. Sleep stops everything on the computer, your agents included, until it wakes.

#### Changed
- **The Super button is in the top left corner** — The running-apps button is now a round symbol at the far left of the top bar. Push the pointer into the corner and click to open the overlay. The keyboard, mouse, screen and sound symbols are centred in the room it left.
- **Settings is easier to read** — Each group is in a box of its own with a symbol and a larger name. "Lock now" is a filled button with a lock symbol on the first line of "Screen, lock and sleep".
- **An app with several windows shows the one you had before** — When the window an app's box shows is closed, the box goes back to the window shown before it, not to the last one in the row.

#### Fixed
- **The Computer's and the User's symbol off centre** — With the Computer or the User in the sphere, its symbol stood a little above the sphere's centre. It is now on the centre, as Apps' symbol is.
- **The pointer under the Kill question** — When asking to kill an app, the question and its Kill button were drawn over the mouse pointer where they lay over an app's window. The pointer is now on top.
- **Add/remove an app behind a layout** — With apps placed in a layout's columns, Add/remove an app opened behind their windows. It now opens over them.
- **The Super overlay over a floating box** — With a box floating over an app (the Calendar, or Keyboard, Mouse, Screen, Sound), the overlay's row of apps at the bottom was drawn behind it. The box now steps out of the way while the overlay is open and is back when it closes.
- **A window joining the wrong app** — A window of a program that is not one of your apps (a spreadsheet opened in ONLYOFFICE from Files) could become a tab of whichever app was started last, such as Terminal or Slack. It no longer joins another app: it is listed under Popups at the top of the screen, and once the program is added it opens in its own box.

## [3.10.7] — 2026-11-27

### GitHub

#### Added
- **The GitHub CLI is installed with Versa AGi** — Setup installs GitHub's own `gh` 2.106.0, checked against its published checksum first. A new skill, `github_cli`, lets an agent work with issues, pull requests, build results and releases, which git alone cannot reach. An agent signs in with a token you make in your GitHub account, limited to the repositories and actions you choose; each agent's sign-in is its own.

### Browser

#### Added
- **Staying signed in** — Any browser command can take `--session <name>`. The cookies and sign-in it ends with are kept under that name and loaded by the next command that names it, also in a later cycle. Each agent's sessions are in its own home and no other agent can use them. `agictl browser session list` and `session clear` manage them.
- **Several steps on one page** — `agictl browser run "<url>" --steps '[…]'` fills fields, clicks, presses keys and waits, in order, in one visit, and returns the page as it is afterwards. This is how an agent fills a form and sends it, or signs in.

#### Fixed
- **A form could be filled but never sent** — Each browser command opens a page and closes it, so a field filled by one command was empty again in the next. The skill's own example did this. It now uses `browser run`.

### Web search

#### Added
- **A repeated search is not sent again** — The same query asked again within ten minutes is answered from the last answer, marked `cached`. Search engines suspend a machine that asks too often; this keeps repeats from counting. `[search] cache_minutes` sets the time (0 turns it off) and `--fresh` asks again.

#### Fixed
- **Search settings never reached an existing install** — The search improvements of 3.8.0 (more engines, the optional Brave and Exa keys applied on update, a newer SearXNG image) were written only when Versa AGi was first installed. `setup.sh --update` did not run that step, so an install older than 3.8.0 kept its first settings and could return no results. An update now refreshes the search service that is already there.

## [3.10.6] — 2026-11-25

### Updates

#### Fixed
- **Agents stopped after updating to 3.10.5** — On a normal install every agent cycle failed in its first second after the update, and after five failures the agent was paused with a circuit breaker notice. 3.10.5 moved each cycle's prompt and environment files into the agent's data folder, where they were given a group no agent account is in, so the agent could not read them. The files now carry the group every agent account is in, and `setup.sh --update` puts existing folders right. After updating, start a paused agent again from the dashboard or with `agictl agent activate <name>`.
- **A failed triage says what came back** — When the triage model's answer cannot be read, the cycle log now shows how long the answer was and how it began.

## [3.10.5] — 2026-11-24

### Security

#### Fixed
- **An agent could act as the system** — An agent's account was allowed to start `agictl` in a way that skipped the step recording who was calling. `agictl` then treated the caller as the Primary User, and could be made to run a command as the system account, and from there as root or as the person who installed. `agictl` now takes its caller from the operating system's own record, an agent can no longer pass settings of its own to it, the system account reaches root for a short list of commands only, and it can run commands as agents only.
- **The lead agent's account could write the databases** — The database files were writable by the lead agent's account. They are now read-only to every agent account. Agents change data through `agictl`, as before; nothing an agent does through its tools changes.
- **Agents could read and change each other's files** — Every agent could enter every other agent's home, and the lead agent's skills folder. Each agent's home is now closed to the other agents. The lead agent can still enter them, and the shared workspace (AGi-Tools and shared projects) works as before.
- **Agents could read your VersaVoice API token** — The settings file, which every agent could read, and each agent's own config file held your VersaVoice API token and the provider keys. Both are now readable by the system account only. For each cycle an agent is given a copy of the settings with every key and token blanked. A cycle still receives the provider keys it needs to call its model. If you read `/etc/versa-agi/setup.ini` yourself, you now need `sudo`.
- **The lead agent's account no longer belongs to the system account's group** — On an older install that membership let it read the system account's home and the behaviour templates. An update removes it.
- **An agent could read your VersaVoice API token through its own tool** — `agictl system config get`, a command every agent is shown, printed the agent's whole configuration with the token in it. Keys and tokens are now shown as `[hidden]` to an agent, and an agent cannot change its VersaVoice account or who its Primary User is.
- **Prompts and keys in a shared folder** — Each cycle's prompt and environment files were written where any account on the machine could read them. They are now in the agent's own data folder and removed when the cycle ends. The archive made when an agent is removed, which holds its SSH key, is now readable by the system account only.

#### Changed
- **A package request shows in the app sooner** — When an agent requests a package, the request is sent to the VersaVoice app within about a minute. Before, it waited for the next sync, up to an hour by default.
- **Installing an approved package** — The rule that let the system account run `apt-get install` with any arguments is removed. An approved package is installed by one command that checks the approved list itself.
- **A file sent between agents while VersaVoice is off** — The recipient now gets its own copy. Before, it was given the sender's file path.

### Skills

#### Fixed
- **Agents acted on half a skill** — An agent told to load a skill read it through a shell command, which is cut at 5,000 characters, and most skills are longer. Agents now load a skill with a tool of its own, `agictl_load_skill`, and receive all of it.
- **Commands in the skills that were refused** — 48 commands shown to agents in the skills, the prompts and the tool descriptions could not run as written: a command or option that does not exist, an argument too many, or a task created without its project and due date. They are corrected, and a test now checks every command the shipped text shows.
- **A blocked task woke its agent on every pass** — The scheduling skill said a blocked task does not wake the agent. It does, once its due date has passed. The skill now says to block and then snooze.
- **"Added to the security watch list"** — The security skill had an agent tell you a contact was added to a watch list. No such list exists. The agent now records the attempts in its memory of that contact and reports what happened.
- **A memory note could be taken over by another agent** — Two agents that saved a system-memory note under the same key overwrote each other, and the first lost its note. The second is now refused and told to pick another key.

#### Changed
- **A contact who asks for more than their work** — When you put an agent in touch with a person for a project or a task and that person asks for something else, or for something the system is not meant to do, the agent does not do it. It declines politely and tells the lead agent, who decides from what you have already agreed, asks you when unsure and remembers your answer for similar requests. Anything suspicious is always reported to you. The skill that covered this used task statuses that do not exist, so it could not be followed.
- **Project and git skills** — An agent no longer asks you to run a command to set up git: its key exists from the start, and it sends you the public key to add to the repository. Cloning is done by the project commands, and a further agent works on its own branch.

### Live calls

#### Fixed
- **The call stayed open after the goodbye** — Sometimes the voice said goodbye, or said it was ending the call, and the call stayed open until you asked again. Now, when the line stays quiet for about 6 seconds after the voice has answered you by itself, the Chief Orchestrator Agent is asked what to do and closes the call if you were done.

### Versa Business Admin

#### Changed
- **Agents record an organization as a customer and a vendor at once** — From VBA 1.0.53 an organization is in every list it is ticked for (Branch, Customer, Partner, Vendor) in place of having one type. The agent now ticks the lists, and relies on VBA to tick the right one when it invoices an organization or enters a bill from it.
- **Agents make a repeating event once** — From VBA 1.0.52 an Event that is put on a Schedule happens at each of the Schedule's times. The agent now makes one Event and joins it to a Schedule instead of making an Event for every date, and records which organizations host or attend it.
- **Agents join a Location to every organization that uses it** — From VBA 1.0.51 one Location can be used by several organizations (a building a customer and a vendor share), and each organization has one Primary address. The agent now joins a Location to its organizations instead of filling in one Organization field, which VBA no longer accepts.
- **Agents send pick list values Versa Business Admin accepts** — From VBA 1.0.49 a record is refused when a pick list field is set to a text its list does not have. The agent now sends the list's own values, and reads VBA's message when one is refused.
- **Agents check the version before upgrading Versa Business Admin** — An install must be on VBA 1.0.43 or newer to take the newest version. The agent now reads the installed version first; an older install is upgraded to 1.0.43 and started once, and then to the newest. When VBA refuses an upgrade because the install is too old, the agent follows VBA's instructions and does not work around the refusal. A new install takes the newest version directly.
- **Agents design VBA changes from VBA's own design documents** — When you ask an agent to plan something new for Versa Business Admin, it now reads the design decisions that ship with VBA, and the parts VBA already has, before it writes the plan. Where its plan disagrees with a decision, it says so and asks you.
- **Agents follow Versa Business Admin 1.0.20** — Scripts that feed statistics use an access token (email and password sign-in for scripts was removed). When you ask for a public VBA install, the agent uses the reverse-proxy templates that ship with VBA.

## [3.10.4] — 2026-11-21

### Updates

#### Changed
- **The backup an update makes is complete** — Before it deploys, every update backs up the databases, the settings and every agent's folder, as well as the code. Before, it held the code and the Chief Orchestrator Agent's folder only. Each database is copied in a way that stays consistent even while an agent is still writing.
- **It lives in `/var/backups/versa-agi/`** — Root only, outside every account's folder. The full backup (`versa-agi-backup`) no longer picks it up, and agents cannot reach it. Backups earlier versions left in `/home/watchdog/backups/` are removed once the new one exists.
- **One backup is kept** — Each update replaces the previous backup after the new one is complete. Before, five full copies were held.
- **Caches and installed dependencies are left out** — The same folders the full backup leaves out. Git history is now included.

#### Added
- **A free-space check, and a message when there was no room** — The disk needed is measured before the backup. If there is not enough, the update goes ahead without a new backup, the earlier backup stays, and Lifeline sends you a message that says how much room was needed and how much was free.

## [3.10.3] — 2026-11-21

### Updates

#### Fixed
- **Sudo access granted but reported as missing** — On a server that keeps its sudo settings folder readable by root only, the Chief Orchestrator Agent said sudo access had not been granted, and its sudo commands were refused, although you had switched it on in VersaVoice or agitop. The grant was written correctly; the system looked for it in a folder that only root can read. It now asks the operating system directly. Switching the grant on again from VersaVoice also rewrites it if it is missing.

## [3.10.2] — 2026-11-19

### Updates

#### Added
- **Gemini 4 Neon and Gemini 4 Argon** — Both can be assigned to any agent, with a Google key or through OpenRouter. Neon reasons at low, medium or high (xhigh through OpenRouter); Argon at low, medium or high, medium by default. Google does not offer either on its free tier, so a Google key must be a paid one.
- **Cloud storage** — Ask an agent to reach your Google Drive, OneDrive, Dropbox or other cloud files from the machine and reorganise them: read the whole structure, rename and move files and folders, make folders, add files. It asks what you want done, then picks the lightest way: a folder mapped to your cloud files (nothing is stored on the machine for files it only reads), commands that work on the provider's side, or a two-way copy when there is disk for it. The agent does the setup on the machine itself. Your part is a one-time setup in your Google account, which it walks you through, and a sign-in.
- **rclone and FUSE are installed with Versa AGi** — Setup installs rclone 1.76.0 (rclone's own build, checked against its published checksum before it is installed) and the operating system's `fuse3`. A machine with no network at update time is not held up; an agent can still request them.
- **GPT-6.2 Astra** — OpenAI's flagship, with an OpenAI key or through OpenRouter. It always reasons (low to max, medium by default) and is not offered to model routing in stock, as it costs the same as Claude Fable 5.2.

#### Fixed
- **Changing an agent from Gemini on a Google key to Grok or an OpenRouter model** — An agent that had worked on a Gemini 4 model with a Google key failed on every cycle after its model was changed to Grok with an xAI key, or to any model through OpenRouter (the provider refused the stored conversation). The conversation now carries over.

#### Changed
- **Python packages are installed at fixed versions** — Setup used to install the newest version of each Python package on the day of the install, so two machines could end up with different library versions. It now installs the exact versions this release was tested with, and an update brings an existing install to them. Where a machine cannot take a pinned version, setup installs without the pins and says so. The versions, with every other program setup installs, are listed in one file (`src/core-infra/config/shipped_tools.ini`).
- **GPT-6.1 Sol starts at medium reasoning** — Its stock reasoning level is now medium, OpenAI's own default (it was high). An agent that has its own reasoning level keeps it.

## [3.10.1] — 2026-11-19

### Updates

#### Added
- **Ask your agent about Live Chat** — The Chief Orchestrator Agent can tell you whether Live Chat is on, what the listening time is, and whether Live Link is on and connected. It can change the listening time (Off, 5, 10, 15 or 30 minutes) and switch Live Link when you ask. Before, these were changed in agitop only. Other agents can look but cannot change them. Command line: `agictl system live-chat`.

#### Changed
- **Resume Max Messages takes effect again** — An agent's Resume Max Messages (agitop → agent → Technical Setup) is the number of recent messages a cycle starts with. Since September the system ignored it and sized the history from the model, which meant 200 messages on a large model. The model's size is now only an upper limit. Set it to 0 to let the model's size decide.
- **Older conversation is summarized, not dropped** — When a cycle starts with more history than Resume Max Messages, the older part is written up as a summary frame first, and the agent starts with its summaries followed by the recent messages. Before, the older part was dropped. The summary is written by the Compaction Model (agitop → System Settings → General); when that is blank the agent's own model writes it, so a small model there keeps it cheap. If the summary cannot be written, nothing is cut at your setting for that cycle.
- **Summaries in the prompt are held to a size** — An agent carries its newest summary frames, up to about 40,000 characters. Older ones stay searchable.

#### Fixed
- **Looking at several photos in a row no longer multiplies the cost** — With a Claude model, each photo an agent viewed after the first made the provider bill most of the conversation again at the full price. A photo now stays in the conversation until the cycle ends, and the next cycle carries only a note of what was viewed.
- **Agent history files no longer grow without limit** — Each agent keeps a file of saved conversation steps. Lifeline was meant to keep the newest 50 steps of each thread and never did, so the file only grew (8.5 GB for one agent after a week). It is trimmed after every cycle now. The first cycle after this update takes a few minutes longer to finish while the file is cleaned.

## [3.10.0] — 2026-11-18

### Updates

#### Added
- **Live Link (optional) — messages reach agents at once** — With Live Link on, your machine keeps one outbound request open to the VersaVoice AI API and is told the moment an agent has a new message. A resting agent starts waking at once instead of at the next minute, and an agent in a chat reads a new message at once instead of within 10 seconds. The machine still accepts no connection from outside; if the link is down, messages arrive by the regular fetch. Off by default: setup asks **Enable Live Link?**, and agitop has the switch under System Settings → Live Chat.
- **Link state in agitop** — The System column shows `LINK: up`, `down` with the reason, or `off`.
- **The computer stays awake while an agent works** — Sleep waits until the agent's cycle has ended; in a chat, until it has been quiet for the listening time. Between cycles the machine sleeps as usual. Turn it off with `sleep_hold=false` under `[agent]` in `setup.ini`.
- **Lid question on laptops** — Setup detects a laptop, says so, and asks whether a shut lid should also wait for a working agent. The default is No: a shut lid puts the laptop to sleep.
- **Agents are told when their last cycle was interrupted** — After a power cut, a stop at shutdown, a stall or a crash, the agent's next wake says its last cycle did not close itself and tells it to check the last thing it was doing before it carries on.
- **Agents hand off before the computer shuts down** — When you shut down or restart the machine while an agent is working or in a chat, the agent is told, gets up to 2 minutes to hand off and close its cycle, and carries on at its next start. A shutdown can take that much longer while an agent is busy. Change the time with `shutdown_grace_seconds` under `[agent]` in `setup.ini` (30 to 300 seconds; `0` turns it off). Such a cycle shows as **Shutdown** on the agent card.

#### Changed
- **More agents in a chat at once** — Up to 20 of your agents can stay in a chat at the same time while Live Link is up. It was 5, and stays 5 where Live Link is down or off.

#### Fixed
- **agitop saves the Live Chat settings again** — Saving the Live Chat tab (chat listening minutes) ended in an error since 3.7.0.
- **A network outage no longer fails cycles** — When your machine cannot reach VersaVoice AI, Lifeline holds agents on cloud models instead of starting cycles that would fail and count toward the circuit breaker. It logs one line when the outage starts and one when it ends. Agents on local models keep working.
- **API token no longer visible to other accounts** — Lifeline passed your VersaVoice API token as a command argument, where any account on the machine could read it while the command ran. It now travels in the environment, which only the same account can read.
- **Received attachments are checked** — A received file is saved under its plain file name inside the message's attachments folder, whatever path the name carried, and is fetched from an `https` address only.
- **The app no longer shows an agent that is not there** — After the machine was turned off with an agent in a chat, the VersaVoice app kept showing the agent as here, then working, for up to the rest of its time limit. Now it shows resting at once after a shutdown, and within about 3 minutes after a power cut or a lost network. Needs the VersaVoice app update released with 3.10.0.
- **A cycle cut by a power loss is closed out** — Its record used to stay open, the agent stayed marked active, and the VersaVoice app's statistics missed it. On the next pass Lifeline now closes the record with the time the cycle stopped, sets the agent back to idle, and reports the end to VersaVoice AI. Such a cycle shows as **Shutdown** on the agent card.
- **A sleeping computer is no longer read as a stalled agent** — Time the machine spent asleep counted toward the stall timer, so an agent could be stopped the moment the machine woke, and that counted toward the circuit breaker.
- **Uninstall removes the link service** — `versa-agi-uninstall` left the link service's unit behind. It now stops and removes it, and backup captures it.
- **Restarting the link service no longer ends a cycle** — An agent woken by a new message runs under the link service. An update, or a crash of that service, could have stopped the agent in the middle of its cycle. Only the service itself is restarted now.

### Versa Desktop

#### Changed
- **Computer use and the clipboard list's two Clear buttons** — The clipboard list now has "Clear All" and a Clear for the tab that is open ("Clear Text", "Clear Images", "Clear Files", "Clear Screenshots"). The agent's skill knows both, so "clear my copied images" removes only those.

## [3.9.3] — 2026-11-17

### Updates

#### Added
- **Claude Sonnet 5.5 and Claude Sonnet 5** — Both can be assigned to any agent, with an Anthropic key or through OpenRouter.
- **More Live Call models** — Claude Sonnet 5.5, Gemini 4 Hydrogen, Claude Opus 5.5, Claude Sonnet 5 and Claude Opus 4.8 join Grok 4.6 and Gemini 3.7 Flash. Setup and agitop suggest the best one you have a key for, and the provider's own key ahead of OpenRouter.
- **Ask COA to change the call model** — Your Chief Orchestrator Agent can switch the Live Call model, and how much it reasons on a call, when you ask.
- **Reasoning on a call** — A new Live Call setting: Auto, Low, Medium or High.
- **Live Call models table** — The Models page lists the shipped call models, best first, with their keys and the reasoning level each uses on Auto.

#### Changed
- **The call model reasons before it answers** — On a call your agent now thinks at a level measured for each shipped model, so it does the work properly and still answers quickly. Before, it used the lowest level the model had.

#### Fixed
- **An agent on Claude could stop after a web search** — With an Anthropic key, a search the model ran from a code step made every later cycle of that conversation fail, and after five failures the agent was paused. The conversation is now sent back correctly, and a conversation that was stopped this way works again after the update. If the agent was paused, clear its circuit breaker once.
- **You are now told when an agent is paused** — When repeated failed cycles pause an agent, you get a message saying which agent, why (in plain words, such as "the cycle ended with an error" or "the cycle stalled"), and how to bring it back. That message, and the two token budget warnings, were never delivered before. If the message cannot be sent at that moment, it is tried again until it goes.

## [3.9.2] — 2026-11-16

### Updates

#### Added
- **Update note for 3.9.2** — After this update your COA tells you that code now arrives as an attachment, that agents can send files, and that a message never goes out without its attachment.
- **Agents can send files** — An agent can now attach a PDF, a Word or Excel file, CSV, JSON, INI, TXT, Markdown or a ZIP, up to 20 MB each: the same kinds the VersaVoice AI app sends. Before, only pictures could be uploaded.

#### Changed
- **Code and commands arrive as attachments** — Agents are told, at the point of sending, that code, commands and logs never go in the text of a message, typed or spoken. They attach them as a document you can open, copy from and save.
- **Which attachment for what** — Agents get one table: a picture goes as an image, something to read or copy (code, a log, a report) as a document written in Markdown, a file to keep or open elsewhere as the file itself, a web page as a link. The file name is what you see, so agents are told to name it for what it is.
- **A message goes with every attachment or not at all** — If a file is missing, the wrong kind or too large, the message is not sent and the agent is told why. More than 10 attachments is refused; before, the extras were dropped.

#### Fixed
- **"See attached" with nothing attached** — When a file could not be attached, the message was still sent without it. Agents were also told they could attach audio, which cannot be sent.
- **Links lost with VersaVoice off** — On an install that routes messages inside the machine, links an agent attached were dropped. They now appear under the message text.
- **Attachment flag named wrongly in agent instructions** — The always-present messaging rules told agents to attach files with `--markdown-paths`; the command is `--markdown`. An agent following the rule got an error. The instructions are corrected and the old spelling now works too.

## [3.9.1] — 2026-11-16

### Updates

#### Added
- **Update note for 3.9.1** — After this update your COA tells you about the IDE mode loop, and to reload an IDE window that was open before the update.
- **Leave a loop running in IDE mode** — Your Chief Orchestrator Agent can check for work on a timer while the IDE chat stays open, for example every 15 minutes for a working day. One command tells it whether new messages or due tasks are waiting. You choose how the loop ends: after a number of hours, after a number of quiet checks in a row, or both. When it runs out, your agent writes down what it did, sends you one message and turns IDE mode off, unless you asked it to leave the mode on. If the loop stops ticking, or ends without the mode going off, Lifeline sends you a message. See [IDE mode](ide-mode.md).

#### Changed
- **IDE mode reads its session file once** — at the start of a chat, not on every message. Later messages start with one short check.
- **IDE mode notices old rules** — A chat left open across an update kept following the rules it had loaded. The rules file now carries a version, and the agent is told at the start of a chat when its copy is old.

## [3.9.0] — 2026-11-14

### Updates

#### Added
- **Update note for 3.9.0** — After this update your COA tells you about the six new models, web search being on, and what Claude Fable 5.2 needs from your provider account.

### Models

#### Added
- **Six new models** — Claude Fable 5.2, Claude Opus 5.5, Gemini 4 Carbon, Gemini 4 Hydrogen, GPT-6.1 Sol and GPT-6 Sol are offered beside the current models, each with its provider's own key and through OpenRouter. They can read images. The Claude and Gemini models and GPT-6.1 Sol always reason: you choose how much, not whether.
- **Web search by the model itself** — A model can look things up on the web through its provider and list the pages it used. It is on for every model that has it, and the provider charges for each search on top of tokens. Turn it off per model in agitop → Models → Edit → Web search. Available for Claude and Gemini models through OpenRouter, for Claude models with an Anthropic key, and for GPT-5.6 and later with an OpenAI key.
- **A declined request is handled** — When a provider's safety check stops a reply, the agent is told and can carry on another way or tell whoever asked. If the model declines again, the cycle is closed with the reason, the agent rests for 15 minutes, and you get a message. Before, it looked like an empty reply.
- **Suggested models** for the Chief Orchestrator Agent at setup: Opus 5.5 with an Anthropic or OpenRouter key, Grok 4.7 with an xAI key, GPT-6.1 Sol with an OpenAI key, Gemini 4 Carbon with a Google key.
- **Lower cost for Claude models** — Claude bills repeated input at a cached price only when a request asks for it; the other providers do it by themselves. Versa AGi now asks, with an Anthropic key and through OpenRouter. From the second step of a cycle, about 99% of the input was read from the cache in our tests, at about 5% of the input price on Opus 5.5 (2.5% on Fable 5.2, 10% on Opus 4.8). While a chat waits for your next message the cache is kept alive, so a quiet stretch does not cost a rewrite. A tool run or a call longer than 5 minutes still does, once. See [Models](models.md#cached-input).
- **Cached input is counted** — A cycle's record now holds how many input tokens were billed at the cached price, for every provider, and its cost estimate uses that. The cycle log ends with a `CACHE:` line.
- **Agents write down their plan** — Before work that takes several steps, an agent writes a sentence or two on what it is going to do and why. It keeps the plan in its conversation and you can read it in the cycle log. Grok with an xAI key does not write one.
- **Time limit starts at 90 minutes** — On a new installation an agent's time limit is 90 minutes (was 45). Agents on an installation that is updated keep the limit they have.
- **Ask your Chief Orchestrator Agent to change a time limit** — It can set its own or a sub-agent's time limit (30 to 240 minutes) when you ask, and explain how long a chat can last. The new limit holds from the agent's next cycle. Sub-agents cannot change a time limit.
- **An agent keeps its conversation when its model changes** — A conversation started on one provider continues on another, including after a web search.

#### Fixed
- **GPT-5.6 models with an OpenAI key failed at every reasoning level except none.** OpenAI takes tools and reasoning together on a newer endpoint only; Versa AGi now uses it for GPT-5.6 and later.
- **Claude Opus 4.8 with an Anthropic key was cut off at about 4,000 tokens per reply**, shared between its thinking and its answer. It now has room for long replies.
- **The reasoning level had no effect on Gemini 3.7 Flash with a Google key**: the model ran at Google's default whatever you chose. Your setting now applies.
- **Reasoning was lost between tool steps through OpenRouter** for Claude and Gemini models. The model now continues the same line of reasoning across a task's steps.
- **A long reply is no longer stopped as stalled** on the new models and on Claude with an Anthropic key: the reply is streamed, and the 10-minute stall check counts from its last piece.

## [3.8.2] — 2026-11-13

### Updates

#### Added
- **Update note for 3.8.2** — After this update your COA checks whether you ever asked it to delete or clear local messages when that was not possible, and asks you whether you still want it done.

### Messages

#### Added
- **COA can delete local messages** — Ask your Chief Orchestrator Agent and it deletes messages from your machine, for itself or for any sub-agent: the messages between agents, the local copies of VersaVoice messages from you or other people, or both (`agictl message delete-local`). Unread messages are kept unless you ask otherwise. Nothing is deleted in VersaVoice: your app and the other person's copy are not affected.

#### Changed
- **`agictl message delete` on a local message** — It now says the message is local and names `delete-local`, without calling VersaVoice.

#### Fixed
- **A new contact's first message** — The agent's prompt left out the contact's profile (language, dialect, voice) and any memory of them when they had no earlier messages. Both are now included from the first message.
- **`agictl message count-unprocessed` time window** — The seconds argument was accepted and ignored. A value above 0 now counts only messages received in that window; `0` still counts all of them.

## [3.8.1] — 2026-11-13

### Time

#### Changed
- **Local time everywhere** — Times are stored in UTC and now shown in the machine's time zone on every surface: agitop, `agictl` output (`2026-11-13 11:30 EST`), and everything agents are given in their prompts (task due dates, task progress, message times).
- **Due dates are typed in local time** — `agictl task add … --due-date "2026-11-13 11:30"` means 11:30 local time, and `--due-date now` means this moment. The reply shows the time that was understood. A value that is not a date is refused.
- **Monthly token totals follow the local month** — They used to roll over at the UTC month.
- **`agictl organization` times** — `get` and `list` show `created_at` and `updated_at` in local time. Invoice, estimate and transaction dates are calendar dates and are unchanged. A script that needs the stored UTC value adds `--stored`.

#### Fixed
- **Tasks firing hours early** — A due date an agent typed in local time was stored unconverted and fired early by the UTC offset (five hours in US Eastern time). Agents were also told two different things about time zones. They are now told one: times are local in and out.
- **agitop task editor across a daylight-saving change** — A due date typed for a date on the other side of a clock change was stored one hour off.
- **agitop headings after a clock change** — A column heading that names the time zone, such as `Due (EST)`, kept the old name across a daylight-saving change until agitop was reopened. It now changes with the clock.
- **agitop fields that showed UTC** — Project members "Assigned", System Memory "Updated", Packages "Requested At", Utility Runs log, Summary Frames, and the Organization tables.

### Updates

#### Added
- **Update notes for your COA** — After an update the COA gets a one-time note for each release: the maintenance the update needs on your instance, such as checking data a fixed fault could have left wrong, and the points marked for it to tell you. It handles a note once and closes it. Notes are included for 3.8.0 and 3.8.1.

### IDE mode

#### Changed
- **Claude Code and other agent tools** — IDE mode now works out two things: which IDE the window is (Cursor, Antigravity, VS Code), then which tool is running the chat (the editor's own agent, or an extension such as Claude Code). The optional same-chat loop follows the tool: it is offered with the Cursor agent and with Claude Code in any of the three IDEs, on the same terms. Every other rule is the same for every tool.

#### Fixed
- **Claude Code in Cursor read as VS Code** — With an extension running the chat, the agent could not tell which IDE it was in and declined a loop the tool supports.

### Versa Desktop

#### Changed
- **Computer use reads Networking** — The Chief Orchestrator Agent's desktop skill now covers the connection symbols on the top bar (Wi-Fi, Bluetooth, Ethernet, airplane mode), the Networking box's sections, its lists of networks and devices, and the question a Bluetooth pairing asks. The agent joins, forgets and pairs only what you ask for, and cannot type a Wi-Fi password: only you can.
- **Computer use and the clipboard list's numbers** — The number you see on an entry now counts from 1 on each tab, and choosing an entry no longer moves it. The agent's skill maps "the second text entry" to the right copy.
- **Computer use knows a floating box** — A part of the Computer opened from the top bar while an app shows now floats over the app. The agent sees that the app is covered and is told to close the box first if it aims a step at the app.
- **Computer use sees what you were just told** — A line shown under the date, such as a file saved to Downloads, is part of what the agent reads.

## [3.8.0] — 2026-11-13

### Long-running cycles

#### Added
- **Time limit up to 4 hours** — An agent's time limit can be set from 30 to 240 minutes (default 45). agitop → agent → Technical, or `agictl agent set-timeout <name> <minutes>`.
- **Cycles are closed at the limit, not killed** — When an agent reaches its time limit, the harness closes the cycle with a summary and a handoff, and the agent carries on in the same thread on its next spawn. Token counts and the end time are recorded.
- **Stall timer** — A cycle whose model has not answered for 10 minutes (20 on a local model) is stopped and retried. Repeated stalls trip the circuit breaker.
- **Repeated calls are caught** — An agent that makes the same tool call with the same result is told at the third time and stopped at the sixth.
- **Check-in every 30 minutes** — In a long cycle the agent is asked to record where each task stands, and a line with time, steps and tokens is added to the cycle log.
- **Stall and Repeated call on the agent card** — In the VersaVoice app, a cycle stopped by the stall timer shows as **Stall** and one stopped for repeating a call as **Repeated call**, in place of **Crash**. Needs the matching VersaVoice app and cloud update; until then both show as Crash.

#### Changed
- **Time warnings fit the agent's speed** — Warnings come at about 15 and 8 minutes before the limit (were 10 and 5), and earlier for an agent whose steps are slow, such as a local model.
- **Runaway check looks at the last 15 minutes** — The runaway thresholds now measure output in the last 15 minutes, so a long healthy cycle is not halted for its total.
- **Live chat closes at the last time warning** — About 8 minutes before the limit (was 5).

### Agents

#### Added
- **Reset one agent's history** — agitop → agent → Threads → **Drain All**, then Cycle Logs → **Purge All Logs**, then System → **VACUUM**. The agent keeps its tasks, memory, messages and instructions.

#### Changed
- **Drain also deletes summary frames** — Draining a thread deletes its summary frames with it. They cannot be recovered.
- **Purge All Logs also clears the agent's cycle history** — Besides the log files, it deletes that agent's cycle records: summaries, handoffs, token counts. Other agents are not affected.
- **Confirmations show what will be deleted** — Drain and Purge All Logs list what goes and what stays, with the number of frames, files and records.

#### Fixed
- **Agents had lost their project and contact memory at wake** — Project memory, what an agent remembers about each contact, and contact profiles (language, voice) were not being given to agents when they woke. They are again.
- **Agents with similar names** — An agent whose name begins another agent's name (for example `web` and `web-dev`) could be counted with the other's failed cycles, token totals and last-cycle note. Each agent now only sees its own.
- **Summaries of long conversations** — An agent's earlier turns were summarized more than once and with the wrong times. Each turn is now summarized once.
- **Recent turns lost after a time warning** — In a long conversation, a time warning or a new message could leave the model without its recent turns.
- **Cycle history** — One `cycle end` could overwrite several unfinished cycle records, and a stopped cycle showed the token count of an earlier one.

### Web access

#### Changed
- **Search uses more engines** — The local SearXNG also asks Google, Bing, Qwant and Yahoo, and is refreshed on every update.
- **Browser reads the whole page** — `agictl browser goto` returns the full page text, waits for scripts to finish, and reads long pages in parts with `--offset`. Agents can set a user agent with `--user-agent`.

#### Added
- **Read a page without a browser** — `agictl search read "<url>"` returns a page's readable text in a fraction of a second. Agents search, then read, and open the browser only when a page needs it. A new `web_research` skill teaches the order.
- **Optional search API keys** — Brave Search and Exa keys add official search APIs inside SearXNG. Enter them in agitop → **API Keys**, or give one to COA and ask it to turn on better search. `[search] contact_url` in `setup.ini` turns on Wikipedia and Wikidata.
- **Search status** — `agictl search status` shows which engines answer and whether a key is set.

- **New installations: browser on for COA** — With the headless browser turned on at install, COA can use it from its first cycle. Other agents are still switched on one by one.

#### Fixed
- **Search returned nothing** — With its two default engines blocked, search had no other source.
- **Browser returned one line** — `browser goto` and `browser click` returned only the first line of a page.

## [3.7.0] — 2026-11-09

### Live Chat

#### Added
- **Agents stay in the chat** — After a person writes to an agent in VersaVoice, the agent's cycle stays open once it has replied and answers new messages within seconds. When nobody has written for the listening time, the agent writes its handoff and rests; the next message wakes it again.
- **Chat listening setting** — agitop System Settings → **Live Chat** → **Chat listening (minutes)**: Off, 5, 10, 15 or 30 (default 15). Off answers once per cycle, as before.
- **The Primary User comes first** — When you write to an agent that is chatting with someone else, it tells them it will be right back, answers you, then returns to them.
- **Several people at once** — More than one person can chat with the same agent in one session. You can ask an agent to bring someone in, and their replies reach the same session.
- **End chat** — agitop → agent → General → **💤 End chat**, or `agictl agent chat-close <name>`, closes an agent's live chat. The agent finishes its reply, hands off, and rests until the next message. Nothing is halted.

#### Changed
- **Due tasks wait for the chat** — Tasks that fall due while an agent is chatting wait until the chat ends; Lifeline wakes the agent for them afterwards.
- **Chats end before the time limit** — At 10 minutes before an agent's Timeout it is told to keep chatting; at 5 minutes before, the chat closes and the agent hands off. A chat turn that reaches the agent's hard step limit ends the cycle; the next message starts a new one.
- **At most 5 listening agents** — Up to 5 of a Primary User's agents can listen at once. Any others answer once per cycle.
- **Calls near the time limit** — A live call placed late in a work cycle (including during a chat) is limited to the time left before the Timeout, less 3 minutes; with under 5 minutes left the agent offers to call later.

### Agent status in VersaVoice

#### Added
- **Every cycle reports its start and end** — Lifeline tells VersaVoice when each agent's cycle starts and ends, and how it ended. No message text or summaries are sent.
- **Status line in agent chats** — Above the recording box: resting, waking (six moving dots, right after you send), working, or "{Agent} is here" while the agent is listening. Every person who chats with the agent sees it in their own chat.
- **Status icon on agent cards** — Each card on the Versa AGi screen shows resting, working, or here.
- **ACTIVITY on agent cards** — Above Projects: all-time cycle count, a 48-hour busy graph, the last 20 cycles (tap one to see when it ran, how long, what woke it and how it ended), how cycles ended (ok, timeout, runaway, step limit, crash), what woke the agent (messages, tasks, forced), and cycle lengths (average, longest, spread).
- **Agent colours** — The ACTIVITY section takes the agent's colour and mark: gold with the star for the Chief Orchestrator Agent, silver for sub-agents. In the agents list, that mark now replaces the name's first letter, so agents look different from contacts and their names have more room.
- **Past activity filled in** — After the update, each agent's past cycles on the machine are sent once, so the charts show history and not only new cycles.

### Agent limits

#### Changed
- **Timeout is 30–60 minutes** — An agent's Timeout must be between 30 and 60 minutes (default 45). agitop and `agictl agent set-timeout` refuse other values; the update moves values outside the range to the nearest end of it.
- **Time warnings** — An agent is told at 10 minutes and at 5 minutes before its Timeout to wrap up and hand off. Nothing is said earlier.
- **Live call length** — The longest call is 5, 10, 15 or 25 minutes (default 15). An older setting is moved to the nearest choice.

#### Added
- **Five-minute notice on calls** — On calls longer than 5 minutes, the voice tells the person when about five minutes are left, then carries on.

#### Fixed
- **Limit defaults** — When an agent had no limits set, Lifeline used old defaults (60 minutes, 300 lines, 512 KB). It now uses the shipped defaults: 45 minutes, 2500 lines, 2048 KB.

## [3.6.5] — 2026-11-07

### Setup

#### Fixed
- **Updates no longer create a second VersaVoice account** — If an update ran with another person's VersaVoice token, it could not see this machine's account. It then registered a new one under that person and sent them a connection request. Now an update stops instead and explains what to check. The machine keeps its existing account.
- **Waiting connection requests** — If this machine's account is still waiting for the Primary User to accept it, setup now says so and keeps the account. Before, it said the token was refused.

#### Changed
- **Setup shows whose token it uses** — Identity setup prints the name and email of the VersaVoice account that owns the API token. A connection request message names who received it.

## [3.6.4] — 2026-11-06

### Setup

#### Fixed
- **Updates keep your settings** — Running the installer again on a machine that already has Versa AGi, or updating from the Versa AGI installer, now starts from the machine's own settings. Before, the update started from blank defaults: it asked for the VersaVoice token again, the COA lost the name of its Primary User, and a Local AI Server could take the normal update path. On a machine that uses a Local AI server on the network, that update also switched the system to cloud only and turned local AI off. Run the update again on 3.6.4 to put those settings back.

## [3.6.3] — 2026-11-06

### Tasks

#### Changed
- **Clearer freeze alerts** — When tasks are frozen you get one message that lists each task by name with its number in brackets, explains what frozen means, and says how to restart one. Frozen tasks stay on the list with their history; they just stop reminding the agent.
- **Agents may restart frozen work** — An agent can unfreeze its own task when the work is still needed. It then snoozes or reschedules the task in the same cycle so it does not come straight back.

#### Fixed
- **Rescheduled tasks no longer freeze on arrival** — Moving a task to a new time after its last reminder now gives it a fresh set of reminders. Before, it could freeze the moment the new time arrived without the agent seeing it again.

### Setup

#### Added
- **Startup pause after a restart** — For 5 minutes after the machine starts or wakes from sleep, Lifeline waits before starting agents or script tasks, so a restart right after power-on does not cut their work short. Messages still come in during the pause. Change it with `startup_settle_minutes` under `[agent]` in `setup.ini` (`0` turns it off). **RUN NOW** in agitop still starts work straight away.

#### Fixed
- **Lifeline log rotation** — The Lifeline and Sentinel logs now rotate into `/var/log/versa-agi-archive/`, compressed. The old weekly rotation never ran. Set the schedule and how many archives to keep in `setup.ini` under `[logging]` (`rotate=monthly`, `keep=2` by default). A log over 200 MB rotates at the next daily run.
- **Remote inference tunnel** — When the GPU server is away, the tunnel now retries every minute for 30 minutes, then every 30 minutes, instead of restarting every 5 seconds. It reconnects on its own when the server is back. `setup.sh --update` applies this to existing installs.

## [3.6.2] — 2026-11-05

### Setup

#### Changed
- **Installer choices stick** — When the Versa AGI installer already chose a feature (Organization, Business Admin, Utility Models, Script Tasks, Output Routing, Live Call) or the browser, setup keeps that choice and does not ask again.
- **Normal and Sentinel** — An update keeps the install flavor the installer set. A manual update that does not pass a flavor leaves the saved role in place. A Normal install records the Chief Orchestrator Agent role; a Sentinel install records Remote Sentinel.

#### Fixed
- **Install acceptance record** — The acceptance file is owned so agents can read it.

## [3.6.1] — 2026-11-02

### Setup

#### Added
- **COA gender at setup** — After the name, a fresh install asks male (X), female (Y), or reflective (the Primary User's voice). Enter keeps female unless a choice is already saved. The choice is the agent's voice.

#### Fixed
- **Home folder links** — A fresh install creates `~/agi-workspace` and `~/agi-attachments` when the workspace path was left blank. The path is saved as that user's home plus `/agi-workspace`.

## [3.6.0] — 2026-10-26

### Versa Desktop

#### Added
- **Versa Desktop** — A desktop built around the Perceptron: one center that shows what you are looking at. What it does sits above; what it has sits below. You load something into the center, then tap the center to run it. A stray click does not start anything.
- **Computer use** — On that desktop, the Chief Orchestrator Agent can look, and can take the same steps you take. Each kind of access asks you on screen. You choose 15, 30, or 60 minutes, or always, and you can revoke it while it is on. Looking and controlling are separate.

## [3.5.24] — 2026-10-16

### Continuity between cycles

Includes 3.5.23 (the same day).

#### Added
- **Handoff between cycles** — An agent ends each cycle with a short handoff: what is open, what to watch, what comes next, and which awareness entries to carry. The next wake opens with **Since your last cycle**: when the agent last worked, what woke it, any downtime since, and that handoff.
- **Pinned conclusions** — Up to 10 standing rules per agent, shown at every wake until the agent revises, supersedes, or unpins them (`agictl awareness pin` / `unpin`).
- **Downtime awareness** — Lifeline records any stretch longer than 30 minutes when it did not run (`[agent] outage_threshold_minutes` in `setup.ini`). After downtime, agents check dated plans against today's date. The Chief Orchestrator Agent asks you before acting on anything that may be out of date; sub-agents ask the Chief Orchestrator Agent.
- **Wake reason in recent activity** — Each recent-cycle line shows what woke the agent.

#### Changed
- **`agictl cycle end` asks for a handoff** — Without `--handoff`, the cycle stays open and the agent is told what to add. `--no-handoff` confirms ending without one.

#### Fixed
- **Operational memory** — The block was missing from every wake. It now shows the agent's own entries, standing rules first, with a size limit and a pointer to the full list.

## [3.3.x – 3.5.22] — 2026-08-11 to 2026-10-15

### Catch-up: live calls, IDE mode, Eleven v4 voices

One entry for the releases between 0.15.0 and 3.5.23.

#### Added
- **Live voice calls** — The Chief Orchestrator Agent can call you in the VersaVoice app (OpenAI GPT-Live). Follow-ons: either side can hang up, a limit on calls per cycle, the call screen, your account profile at call start, a greeting by your first name, and call summaries that tell your calls apart from calls with a Connection.
- **IDE mode** — Run the Chief Orchestrator Agent inside a VS Code, Cursor, or Antigravity session over Remote-SSH (`sudo versa-agi-ide`). Lifeline does not spawn a cycle while the mode is on.
- **Emotion in agent voice replies** — Agent voice replies move to ElevenLabs Eleven v4 (Enhanced) and v4 Turbo (Standard), with richer emotional delivery.
- **Grok 4.7** — Added to the model catalog beside Grok 4.6.
- **Primary User manual** — Hosted at [versavoice.ai/manual/versa-agi.html](https://versavoice.ai/manual/versa-agi.html), with a print booklet.
- **Sentinel install flavor** — A remote client install, with promote and handover (rolling out).
- **Versa Business Admin** — Opt-in project the Chief Orchestrator Agent can set up for you once you approve.
- **Mid-cycle mail** — A message that arrives while an agent is working reaches that agent in the same cycle.
- **Context compaction** — Long conversations are summarized into frames instead of being cut.
- **Upcoming tasks** — The wake prompt lists tasks due in the next few minutes.
- **Profile** — Country of residence and state or province reach agents; profile sync can run daily, weekly, or monthly.
- **Workspace housekeeping skill** — Keeps shared folders tidy, with a manifest of decisions.
- **Local AI** — Inspect a Hugging Face model before import; chat-only Intel ARC (SYCL) import.

#### Changed
- **Chief Orchestrator Agent** — The new name for the Chief of Agents across the product and docs.
- **Autonomous mode** — Only you can turn the Chief Orchestrator Agent's sudo access on; it can turn it off itself.
- **Frozen tasks** — When a task freezes after repeated wakes, the assigned agent is told as well as you. The last wake before a freeze says so.

#### Fixed
- **Inbox after an outage** — Sync resumes from the newest stored message, so messages are not skipped.
- **Setup during a VersaVoice outage** — Setup keeps your token and identity.
- **Triage** — Malformed triage output no longer stops a cycle.
- **Updates** — An update no longer resets ownership of agent workspaces.
- **Sub-agent mailbox** — A sub-agent no longer crashes reading mail at the start of a cycle.

## [0.15.0] — 2026-08-10

### Model Drivers — exact multimodal support

#### Added
- **Model Driver framework** — Non-text image/audio support is now an exact binding per catalog model (input or output), not a family-name guess. Model Manager shows ◆ when a driver is executable and ◇ when a modality is declared but not yet supported.
- **Chat image & audio Utility output** — Utility Models can generate images and audio through the shipped chat drivers (Google native image, OpenAI-compatible image, streamed PCM16 audio).
- **COA Model Driver Build Guide** — Evaluation recipe for adding or reusing a driver when a new catalog model needs multimodal support.

#### Changed
- **Provider routing** — Cloud clients are selected from the catalog Provider for each model (no `/` / `gpt` / `grok` name heuristics).
- **Stock Grok defaults** — Shipped xAI / OpenRouter Grok keys are `grok-4.5` and `x-ai/grok-4.5`.
- **Honest unsupported paths** — Models without an exact driver return a clean `no_driver` result instead of a raw provider traceback.

#### Notes
- Local (Ollama / llama.cpp) vision and dedicated image/video generator APIs remain deferred.
- Dashboard **Image Processing** settings still control how images are prepared for agent *view* (input), not Utility image *generation* size.

## [0.14.1] — 2026-06-07

### System Settings UX & Keyboard Pagination Refinements

#### Added
- **`PackageInstallModal`** — Interactive modal screen that runs `sudo agictl pkg install <package>` in a background thread and streams real-time stdout/stderr lines into a scrollable terminal window, providing direct progress feedback.
- **Keyboard-driven pagination** — Subclassed `DataTable` as `PaginatedDataTable` to intercept `PageUp` and `PageDown` key events, updating the table's active data slice.
- **Title-embedded pagination indicators** — Set `border_title` dynamically on Skills and Packages tables to display page numbers and key navigation help, eliminating button rows to maximize vertical workspace.

#### Changed
- **Skills Registry Table height** — Increased Skills Registry DataTable height from `8` to `16` to double visible rows.
- **System Settings layout compacting** — Removed the old button-based `.pager-row` horizontal containers from the settings dialog layout, significantly reducing vertical spacing.

## [0.14.0] — 2026-06-07

### Package Registry Input, Centering & Pagination Refinements

#### Added
- **`PackageRequestModal`** — Input-driven ModalScreen prompting for package name and justification when requesting new system packages. Performs regex validation on package name matching agictl constraints.
- **Pagination controls for System Settings** — Integrated page status indicators and Prev/Next navigation buttons for both Skills Registry and System Packages & Requests tables, resolving overflow issues.

#### Changed
- **Browser Automation modal centering** — Centered `BrowserAutomationModal` on the screen using transparent modal layout rules (`align: center middle`).
- **Browser Automation state refresh** — Refactored modal closing to use `self.dismiss(True/False)` callbacks so SystemSettingsModal dynamically reloads status label and toggle button when changed.

#### Fixed
- **Confirm disable feedback** — Resolved issue where confirming browser automation disable did not visually refresh the active status banner in System Settings.

## [0.12.4] — 2026-06-07

### System Package Registry & Browser Automation UX

#### Added
- **`system_packages` SQLite table** — Registry for system-level packages (apt) with `status` ('requested', 'approved', 'denied'), `requested_by`, `resolved_at`, and `notified_at` columns. Schema migration for existing databases.
- **`agictl pkg` command group** — 7 subcommands: `list`, `request`, `add` (PU-only), `approve` (PU-only), `deny` (PU-only), `remove` (PU-only), `install` (any user, approved-gate enforced). Shell injection guard via strict regex validation on package names.
- **Sudoers rule: `versa_agi_pkg_installer`** — Allows watchdog to run `/usr/bin/apt-get install -y *` as root. Agent → agictl-wrapper → watchdog → Python (approval check) → sudo apt-get → root.
- **Lifeline package notification** — One-shot `PKG_NOTICE` block injected into agent system prompt when approved packages are pending (`notified_at IS NULL`). Sets `notified_at` immediately after injection to prevent re-notification.
- **`BrowserAutomationModal`** — New `ModalScreen` in system settings following the `SyclActivationModal` pattern. Shows current status, target action, real-time Playwright provisioning feedback, and auto-closes on completion.
- **System Packages UI** — Collapsible DataTable in system settings with Approve, Deny, Install, Add/Request, and Remove action buttons. Contextual actions via row selection.
- **`system_packages.md` skill** — Agent-facing skill documenting the request→approve→install workflow, privilege boundaries, one-shot Lifeline notification, and usage patterns.

#### Changed
- **Browser Automation (System Settings)** — Replaced checkbox with status-aware button (`Enable`/`Disable`) that opens `BrowserAutomationModal` with live feedback. Browser timeout remains in Save handler.
- **Browser Automation (Agent Settings)** — Replaced "Browser Usage" Select list with "Browser Automation" status-aware button. Toggle is immediate (DB update + background Playwright install/cleanup), not deferred to Save.
- **Skills Registry** — Wrapped in `Collapsible` widget for cleaner settings layout.
- **CLI Reference updates** — Both `cli_reference.md` (COA) and `cli_reference_agent.md` (sub-agents) updated with `agictl pkg` command documentation. COA command group count updated to 17.
- **Triage catalog** — `system_packages.md` added to the fallback skills catalog and triage reason mapping.

## [0.12.3] — 2026-06-07

### Headless Browser Automation (Playwright)

#### Added
- **`agictl browser` command group** — 5 subcommands (`goto`, `click`, `fill`, `screenshot`, `extract`) for headless Chromium page interaction. Each command spawns a fresh browser context as the calling agent's OS user for full process isolation. URL validation blocks `file://`, `javascript:`, and `data:` schemes.
- **`agictl browser enable/disable` (COA delegation)** — Protected-agent-only commands to toggle `browser_enabled` on sub-agents and trigger Chromium provisioning/cleanup.
- **`agictl_browser` LangGraph tool** — Harness wrapper conditionally registered at startup based on `setup.ini [browser] enabled`. Per-agent `browser_enabled` flag checked at CLI layer.
- **`setup.ini [browser]` section** — System-wide `enabled` flag and `timeout` (default 30s) for page load control.
- **`browser_enabled` column in agents.db** — Per-agent toggle with schema migration for existing databases. Added to `v_agent_registry` and `v_active_agents` views.
- **`providers/playwright.sh`** — Provider script for system-wide Playwright/Chromium dependency verification and per-agent binary installation/cleanup.
- **agitop Agent Settings: Browser toggle** — `Enabled/Disabled` select in `AgentEditModal` (non-protected agents only). On save: enabling triggers `playwright install chromium` for the agent user; disabling triggers `~/.cache/ms-playwright/` cleanup.
- **agitop System Settings: Browser section** — `Enabled` checkbox and `Page Load Timeout (seconds)` input. Reads/writes `setup.ini` via the existing INI management pipeline.
- **`browser_automation.md` skill** — Agent-facing skill documenting usage patterns, security guardrails, return format, and COA delegation commands.
- **CLI Reference updates** — Both `cli_reference.md` (COA) and `cli_reference_agent.md` (sub-agents) updated with browser command documentation. Command group count updated to 16.

#### Changed
- **`requirements.txt`** — Added `playwright>=1.40.0` to the harness Python dependencies.

#### Fixed
- **Playwright installation script crash** — Removed invalid `local` variable declaration at script scope within the interactive Playwright prompt check in `setup.sh`.
- **Missing Authorization headers in setup/repair curl requests** — Added explicit `Authorization: Bearer <key>` headers to all curl connectivity tests querying `/v1/models` in `setup_local.sh` and `setup.sh` (client repair routines). Fixes connection test failures (HTTP 401 Unauthorized) when querying authenticated inference servers during client-remote topology configuration.
- **Automated master key injection for Intel SYCL** — Added detection of the remote inference URL's port (`:8080` for Intel SYCL) to auto-inject the default master key `versa-sk` with a terminal notice. Prevents prompting the user for a master key unless they are using Ollama or a custom port.

## [0.12.2] — 2026-06-05

### Configuration Cleanup

#### Removed
- **`[agent] mode` flag** — Non-functional `development`/`production` toggle purged from `setup.ini`, `setup.sh` (INI load, Step 5 prompt, system_config.json write, INI persist, summary card), `config_reader.py` (`get_mode()`), and agitop system panel (`#m-mode` widget). The mode concept was never implemented — monitoring and approval workflows are managed via `agictl` status and agent database states.

#### Changed
- **`sentinel_enabled` → `file_mon_enabled`** — Renamed across `setup.ini`, `setup.sh` (service installer, INI persist), and all documentation (System Design config table, Sentinel Observation Guide, Debug Mode Controls). Formalizes "Sentinel" as reserved for the planned remote monitoring service, distinguishing it from the parked CRON-based file watcher.

## [0.12.1] — 2026-06-05

### SYCL Model Controls Hardening

#### Added
- **Automated SYCL Model Activation** — `SyclActivationModal` now executes `agictl model activate` automatically via background thread instead of displaying manual CLI instructions. Client topology triggers SSH execution on the remote server (as watchdog), followed by local `model refresh`. Local/server topology runs activation directly. Modal shows live status feedback (◐/◑ spinner), retry on failure, and CRON pause/resume lifecycle.
- **Topology-Aware SSH Accessors** — `SystemReader.get_tunnel_host()` reads from `/etc/versa-agi/client_config.json`, `SystemReader.get_watchdog_ssh_key()` returns the watchdog SSH key path. Used by the activation modal for remote command execution.
- **Sudoers Provisioning for Remote Activation** — `setup_local.sh` (server mode) now writes `/etc/sudoers.d/versa-agi-model-activate` granting the watchdog user passwordless `sudo agictl model activate *`. Includes `visudo` syntax validation with auto-rollback on failure.
- **Model Loading Strategy Config** — `setup.ini [local_ai] model_loading_strategy=single` key added. Written to `paths.env` as `VERSA_MODEL_LOADING_STRATEGY`. Prepares for future Router Mode (`--models-dir`) without changing current behavior.

#### Changed
- **Triage Model Dropdown — Cloud/Third-Party Only** — `TechnicalSetupModal` triage model `Select` now filters out all local models (🖥 prefix). Only cloud (☁) and third-party (🔀) models are selectable for triage. Use "Use agent model" (blank) to inherit the agent's own model.
- **SYCL Triage Guard Removed** — The runtime guard that blocked saving when a local triage model didn't match the active VRAM-resident model is removed. The dropdown-level restriction makes it architecturally unnecessary.

## [0.12.0] — 2026-06-05

### Environmental Awareness Framework (Awareness-First Cognitive Model)

#### Added
- **Games Table** — `games` table in `tasks.db` with `postulate`, `posture` (exploratory/steady/aggressive/defensive), `autonomy` (advisory/collaborative/autonomous), `freedoms_summary`, `barriers_summary`, `milestones`, and `environment_assessed_at`. Default "Life" game seeded on new installations.
- **Agent Awareness Table** — `agent_awareness` table in `tasks.db` with typed entries (`conclusion`/`action`), subject scoping (`connection`/`project`/`game`/`system`/`self`), `action_conclusion_id` FK for tracing actions to parent conclusions, and lifecycle statuses (`active`/`revised`/`superseded`/`completed`). Indexed for agent, type+status, and subject queries.
- **Project Opponents Table** — `project_opponents` table for competitive intelligence tracking per project. Supports opponent types (`person`/`agent`/`business`/`association`), sourced intelligence, and assessment notes.
- **`agictl game` command group** — `add`, `update`, `show`, `list`, `assign-project` for managing the Game of Life strategic containers.
- **`agictl game opponent` subgroup** — `add`, `list`, `update`, `delete` for managing competitive intelligence per project.
- **`agictl awareness` command group** — `add`, `revise`, `complete`, `list`, `get` for managing cognitive state. `add action` enforces FK linkage to parent conclusions. `revise` creates a new entry and marks the old one `superseded`.
- **`agictl_game` LangGraph tool** — Harness wrapper enabling agents to invoke game management via the LangGraph tool interface.
- **`agictl_awareness` LangGraph tool** — Harness wrapper enabling agents to invoke awareness management via the LangGraph tool interface.
- **Awareness Enforcement Gate** — `session_start_ts` and `last_awareness_ts` columns added to `cycles.db`. `cycle_start` sets `session_start_ts`. `cycle_end` checks if `last_awareness_ts` is newer than `session_start_ts` and emits an advisory warning if no awareness was logged.
- **Environmental Awareness injection in Lifeline** — Active games and active awareness entries are queried from `tasks.db` and injected into the system prompt. COA receives the full game board + all active awareness. Sub-agents receive read-only game context (via project membership) + their own awareness entries.
- **COA Poise: SYSTEM PURPOSE** — New section defining Postulates (visionary faculty) and Creation (executive faculty) as the twin foundations of Versa AGi.
- **COA Poise: ENVIRONMENTAL AWARENESS — GAME OF LIFE** — New section with the 4-element awareness model (Freedom, Barriers, Purposes, Choice), posture definitions, and the Awareness Discipline mandate.
- **COA Poise: ASSESS ENVIRONMENT step (2.5)** — New work cycle step requiring COA to review game posture and revise stale conclusions before processing messages.
- **COA Poise: PURPOSE ALIGNMENT** — Added to DECIDE step: "Does this work advance a postulate?"
- **Sub-Agent Poise: AWARENESS section** — Added to all 10 role templates with compact awareness mandate.
- **Task Protocol: Purpose Alignment** — New core directive: consider which Game a task advances.
- **Task Protocol: Awareness at Exit** — New core directive: persist at least one conclusion before ending a cycle.

#### Changed
- **Memory Management Skill** — Rewritten as the 5-step Awareness-First procedure (Reflect → Conclude → Act → Profile → Verify) with dimensional guidance (System, User, Intention, Reason).
- **Memory Management: Always-Injected** — `memory_management.md` hardcoded into the `always_injected` set and the prompt injection block in `agent_harness.py`. Now injected for all agents (not just COA), bypassing triage-based gating.
- **CLI Reference** — Both `cli_reference.md` (COA) and `cli_reference_agent.md` (sub-agents) updated with `game`, `opponent`, and `awareness` command documentation. Command groups count updated from 8 to 11.
- **Sub-Agent Work Cycle** — Step 5 "End cycle" replaced with a 2-step "Persist + End cycle" sequence including awareness add and memory update commands.
- **ALL_TOOLS Registry** — `agictl_game` and `agictl_awareness` registered in the harness tool list between `agictl_memory` and `agictl_identity`.
- **Team Players Schema** — `participation` and `comm_channels` columns added to `project_members`. `comm_preferences` added to `connections`. Safe ALTER TABLE migration for existing databases.

### Multi-Provider Aggregation & Model Registry

#### Fixed
- **Dashboard model picklist missing third-party models** — `setup.sh` fresh-install `paths.env` generation wrote an empty `VERSA_THIRD_PARTY_MODELS` instead of aggregating all enabled providers (xAI, OpenAI, Anthropic). Only the `--update` path had correct aggregation logic. Both paths now use the same provider iteration loop.
- **Dashboard showing inactive local models** — Intel SYCL backend can only load one model at a time (`sycl_active_model`), but `paths.env` exported the full `local_models` list. `VERSA_LOCAL_MODELS` is now restricted to the active SYCL model when `gpu_backend=intel` or `remote`.
- **`xai.sh` clobbering other providers' models** — Provider aggregation loop only iterated its own `xai` slug, overwriting models from OpenAI/Anthropic. Now iterates all configured provider slugs from `setup.ini [cloud_models] providers=`.
- **Orphaned `qwen3:32b` registry entry** — Removed from `models.ini [local_models]` and `[context_windows]`. Had no SYCL registry entry and was not in `setup.ini local_models`.

#### Added
- **API key update prompt** — `setup.sh --update` now asks "Update API key?" for each enabled provider, preventing unnecessary re-entry of valid credentials during routine updates.


### Skills Scope, Overrides & Local AI Concurrency Gate

#### Added
- **Skill Scope System** — `scope` column (`all` | `coa_only`) on the `skills` table. COA-only skills are excluded from sub-agent deployments at three levels: rsync deployment (`--exclude`), triage catalog filtering, and harness always-inject blocks. Schema migration applied inline with error suppression for existing instances.
- **Skill Overrides** — `agictl skill override <name>` creates `{name}_override.md` pre-populated from the shipped version. The harness resolves overrides at injection time — if `{name}_override.md` exists in the agent's skills directory, it replaces the shipped `{name}.md`. Overrides propagate via rsync. Withdrawing an override (deleting the file) reverts agents to the shipped version on the next sync.
- **Skill Authoring Skill** — New COA-exclusive always-inject skill (`skill_authoring.md`) documenting the full skill lifecycle: creation, scoping, overriding, distribution, and withdrawal.
- **Local AI Concurrency Gate** — Lifeline now caps concurrent local-model agent spawns per tick to the `sycl_parallel` slot count from `setup.ini`. Hoisted `IS_LOCAL_MODEL` detection out of the spawn subshell so the gate can enforce slot limits before fork. Cloud and third-party agents are unaffected.
- **`agictl skill new --scope`** — New `--scope` option (`all` | `coa_only`, default: `all`) for skill creation.
- **`agictl skill override`** — New command for creating shipped skill overrides.
- **`agictl skill list` scope column** — Skill list now displays the `scope` column with `coa_only` highlighted in magenta.
- **`rsync` prerequisite** — Added as a mandatory system dependency in `setup.sh`.

#### Changed
- **Skill deployment pipeline** — Replaced `shutil.copy` loop with `rsync -a --delete`. Skills removed from the source are now automatically pruned from sub-agent directories. COA-only skills dynamically excluded via DB query.
- **Triage scope filtering** — `load_skills_catalog()` now accepts `agent_name` and filters `coa_only` skills from sub-agent triage catalogs via read-only DB query.
- **Harness always-inject block** — Extended to inject `skill_authoring.md` for COA. Added override resolution: before injecting any triage-selected skill, checks for `{name}_override.md` and injects it instead.
- **Agent onboarding skill** — Updated to reference DB-driven skill management (`agictl skill new/status/override`) instead of manual file copy.

## [0.11.6] — 2026-05-25

### Cascading Project Deletions & Database Cleanup

- **Cascading Project Deletions**: Hard-deleting an archived project via `TasksReader.delete_project` (triggered from the `agitop` dashboard) now cascades and permanently deletes all associated memories from `agent_memory_project` and member assignments from `project_members` (preventing orphaned records and auto-increment ID memory contamination).
- **Database Cleanup Migration**: Appended automated cleanup queries to `init_tasks_db.sh` so that running a standard system update (`sudo ./setup.sh --update` or `sudo versa-agi-update`) automatically purges any legacy orphaned memories and memberships from the production database.
- **Tasks Unlinking Safety**: Confirmed and preserved task-unlinking behavior — tasks referencing a deleted project are safely unlinked (their `project_id` is set to `NULL`) instead of being deleted.
- **System Design Documentation**: Documented the cascading deletion lifecycle and constraints in the system architecture files.

## [0.11.5] — 2026-05-24

### Dynamic SYCL Model Registry

- **Centralized Registry**: All SYCL model metadata (HF repo, GGUF filename, size) consolidated into `models.ini [sycl_models]` — replacing hardcoded maps in `setup_local.sh` and `cli.py`.
- **`manage_registry.sh`**: New interactive script for SYCL model CRUD. Can be run standalone or sourced by `setup_local.sh` via `--inline` mode for setup-time registry management.
- **`agictl model registry`**: New CLI subcommand group (`list`, `add`, `update`, `remove`) for programmatic registry management. Writes to both deployed and source `models.ini`.
- **Dynamic Setup Menu**: `setup_local.sh` Step 6 now generates model selection dynamically from the registry instead of hardcoded `case` statements.
- **Context Window Ceiling**: Dashboard `num_ctx` picklist now capped to the server's `sycl_ctx_size` for Intel/remote backends, preventing invalid context allocations.
- **Server-to-Client Sync**: `agictl model activate` writes `server_config.json` with inference parameters. `agictl model refresh` (client topology) fetches and stores these values locally.
- **GGUF Filename Fix**: Corrected `gemma4:e4b` GGUF filename from `gemma-4-12B-A2B-it-UD-Q4_K_M.gguf` to `gemma-4-E4B-it-Q4_K_M.gguf` (HuggingFace-verified).

## [0.11.4] — 2026-05-23

### Intel GPU Auto-Detection & Concurrency

- **GPU Auto-Detection**: `setup_local.sh` now uses `lspci` to auto-detect Intel GPUs and presents them as numbered options during Intel SYCL configuration. Manual entry remains available as a fallback. Card count is auto-detected by matching the selected device ID.
- **Concurrency Configuration**: New `sycl_parallel`, `sycl_ctx_size`, and `sycl_vram_gb` fields in `setup.ini` enable multi-slot inference. The setup calculates recommended parallel slots based on available VRAM and model size, with full formula commentary in `setup.ini`.
- **Model Activate Recalculation**: `agictl model activate` now automatically recalculates concurrency when switching models, adjusting `--parallel` and `--ctx-size` passed to the Docker SYCL container.
- **Reconfigure Fix**: Server reconfiguration now always re-prompts for GPU device ID, card count, VRAM, and concurrency (previously skipped when values were pre-loaded from `setup.ini`).
- **Hardware Update**: Updated defaults from Intel ARC Pro B50 (dual 16GB) to Intel ARC Pro B70 (single 32GB). Documentation updated across GEMINI.md, README.md, and System Design.

## [0.11.3] — 2026-05-21

### Backup v2.0 (Manifest-Governed)

#### Added
- **Backup FS Path Manifest** — `design/Versa AGi - Backup Manifest.md` now governs all backup capture and exclusion decisions. The backup script references this document as its authoritative source of truth.
- **Global exclude list** — unified exclusion patterns applied to all home directory captures: `.ollama/`, `.gemini/`, `.cache/`, `.npm/`, `node_modules/`, `__pycache__/`, `.local/`, `venv/`, `.vagrant/`, `.vagrant.d/`, `VirtualBox VMs/`. Previously, each capture group had inconsistent ad-hoc exclusions (COA notably missing `.ollama/` and `.gemini/`).
- **200MB size gate** — each home directory is measured after excludes. If over 200MB, displays top 5 largest subdirectories and prompts for confirmation. Declining aborts the entire backup with instructions to investigate.
- **Sudoers capture** — `/etc/sudoers.d/versa_agi_watchdog` and `/etc/sudoers.d/versa_agi_agictl` now included.
- **CRON tab capture** — `crontab -u watchdog -l` saved to `cron_watchdog.txt` in the archive.
- **SSH tunnel service capture** — `versa-agi-tunnel.service` included for client topology.
- **Post-restore warning** — summary card now displays mandatory `sudo ./setup.sh` requirement.

#### Changed
- **Backup version** — bumped from `1.0` to `2.0`.
- **Sub-agent excludes** — previously had zero exclusions; now uses the same global exclude list as all other homes.
- **`/usr/local/lib/versa-agi/` capture** — now excludes `venv/` (LangGraph harness Python environment, rebuilt by `setup.sh`).
- **Summary card redesigned** — CRON pause warning and post-restore instructions now embedded in the card border instead of separate text.

#### Fixed
- **8GB backup bloat** — root cause: COA and sub-agent homes captured `.ollama/` (model blobs) and `.gemini/` (session caches) without exclusion. Typical backup size now < 500MB.

---

## [0.11.2] — 2026-05-20

### Agent Halt (Manual Cycle Control)

#### Added
- **`agictl agent kill <name>`** — terminates a running sub-agent's harness process and sets `status='halted'` + `inactive=1` to prevent re-spawning. COA-only command (protected agents immune). Recovery via `agictl agent activate` or agitop. Checkpoint-safe — agent resumes from last `SqliteSaver` state on re-activation.
- **Lifeline `halted` gate** — agents with `status='halted'` are blocked from spawning alongside `circuit_breaker`. Log message: `BLOCKED: {name} — status 'halted'`.
- **agitop ✋ Halt Agent button** — Agent Prompt Menu shows a halt button for non-protected active agents. Calls `agictl agent kill` and displays success/failure notification.
- **agitop ▶ Re-activate Agent button** — shown for halted agents (reuses circuit breaker recovery path via `agictl agent activate`).
- **agitop system alert** — system panel shows `✋ HALTED: N agent(s) manually stopped` when any agents are halted.
- **COA poise rule 6** — agent cycle control capability documented as hard constraint. COA can halt sub-agents on Primary User request.

#### Changed
- **`agictl agent activate`** — now clears both `circuit_breaker` and `halted` statuses (shared recovery path).
- **Agent Settings modal** — removed non-functional status picklist (`online`, `working`, `idle`, `paused`, `error`). All statuses are system-managed.

---

## [0.11.1] — 2026-05-17

### Server Setup Fix

#### Fixed
- **`agictl model add` HuggingFace CLI not found on server topology** — `setup.sh` Installation Type 3 (Server) only installed `click` as a Python dependency for `agictl`. The `agictl model add` command on Intel SYCL backend also requires `huggingface-hub[cli]` for GGUF downloads. Now installed alongside `click` during server setup.
- **`agictl model add` HuggingFace CLI PATH resolution under sudo** — `shutil.which()` fails to locate pip-installed binaries under `sudo` due to PATH stripping. Added explicit search in `/usr/local/bin/`, `~/.local/bin/`, and `SUDO_USER`'s `~/.local/bin/` as fallbacks before failing.

---

## [0.11.0] — 2026-05-16

### Edition 2: LangGraph Agent Harness

#### Added
- **LangGraph Agent Harness** — replaced `@google/gemini-cli` with a custom Python-native LangGraph orchestration engine. 11 typed Pydantic tool schemas, `stream()` execution model, cross-cycle checkpointing via `SqliteSaver`, and structured telemetry output.
- **Task Triage Node** — lightweight pre-agent classification with a 10-signal decision matrix. Routes work to the correct project thread and selects relevant skills before the main agent runs.
- **Dynamic Skill Injection** — 18 system skills injected on-demand based on triage classification. Agents only load skills relevant to their current work — reducing prompt size by ~10KB/cycle.
- **Context Window Management** — `pre_model_hook` with `trim_messages` enforces a rolling context window (~32k tokens). Full history preserved in checkpoint; only the LLM input is trimmed.
- **Thread Manager** — visual inspection and management of cross-cycle checkpoint threads per agent via agitop.
- **Anchor Style** — per-agent `anchor_style` setting (`compact`/`full`) controls philosophical preamble injection from `/etc/versa-agi/poise/anchor_full.md`.
- **Budget Warnings** — step budget warnings injected as genuine `HumanMessage` objects at 80%/95% thresholds, with hard termination at 100%.

#### Changed
- **Poise deployment** — flat-copy deployment (no symlinks). Canonical path: `/etc/versa-agi/poise/{agent}.md`. No fallback resolution.
- **Native LangChain integrations** — decommissioned Inference Server proxy layer. All model routing now uses native LangChain classes: `ChatGoogleGenerativeAI` (cloud), `ChatOllama` (local), `ChatOpenAI` (xAI/SYCL).
- **Token telemetry** — extracted natively from LangChain `usage_metadata` and `response_metadata`, supporting all providers. Per-cycle telemetry written to `cycle_telemetry.json` and persisted to `cycles.db`.
- **agitop modal reorganization** — 3×3 button grid: Agent Settings, Technical Setup, View Memory / Poise Template, Last System Prompt, Cycle Log / Request Removal, Close, Manage Threads.
- **System prompt restructuring** — layered neural trajectory with ~45% poise reduction, 5W1H extraction to on-demand skill, INSTRUCTIONS consolidation (~65% reduction).

#### Fixed
- **Lifeline `set -e` in spawn subshell** — removed `set -e` re-entries within the backgrounded spawn subshell. The `kill` against an already-dead runaway monitor caused premature exit under `set -e`, silently skipping post-spawn token extraction. Added `|| true` to `kill`/`wait` for idempotent cleanup.

#### Documentation
- **README.md** — restructured "Implemented ✅" list into 6 categories (Agent Engine, Infrastructure, Safety, Observability, Communication, Operations). Updated stale Gemini CLI references.
- **Versa AGi.md** — updated efficiency section, observability commands, dependencies, agents.db ER diagram with all current columns.
- **System Design** — comprehensive rewrite: removed Inference Server/MCP server references, updated model routing to native LangChain, updated technical debt (TD-001–004 resolved), added Ensure 15–16, updated permissions manifests.
- **Production Plan** — Iteration 14 marked complete, Phase 3b/3c/4 roadmap statuses updated.

---

## [0.10.2] — 2026-05-10

### Distributed Topology Hardening

#### Added
- **SSH tunnel for client topology** — `setup_local.sh` (client remote flow) now provisions `versa-agi-tunnel.service`, an SSH tunnel (`ssh -N -L {port}:localhost:{port}`) that forwards local traffic to the remote inference server. Gemini CLI enforces HTTPS for non-localhost URLs; the tunnel satisfies the localhost exemption while providing encrypted transport. Includes: watchdog SSH key generation, interactive public key display for manual server authorization, SSH connectivity test, and systemd service with auto-restart.
- **Remote backend authentication** — `lifeline.sh` now reads `LITELLM_MASTER_KEY` from `/etc/versa-agi/litellm.env` when `VERSA_GPU_BACKEND=remote`. Previously used dummy key `sk-versa-local` which only works for localhost LiteLLM (no auth). Agents connecting to a remote LiteLLM server would silently fail with 401 Unauthorized.
- **Cloud proxy port separation** — On client topology, the SSH tunnel claims port 4000 for remote local AI. Cloud proxy now auto-overrides to port 4001. Lifeline uses `VERSA_PROXY_LITELLM_URL` for proxy model routing (falls back to `VERSA_LITELLM_URL` on non-client topologies).
- **Intel SYCL support in `--update` mode** — `setup.sh --update` now detects Intel GPU backend and generates correct LiteLLM config with `openai/` model prefix and `api_base: http://localhost:8080/v1`.

#### Fixed
- **Gemini CLI internal models 500 on local AI** — Gemini CLI uses cloud models internally (e.g., `gemini-2.5-flash-lite` for tool output summarization) even when the agent's main model is local. The `gemini-*` wildcard passthrough in `litellm_config.yaml` was gated on `PROXY_ENABLED`, which is `false` on server topology. Now always included when local AI is enabled. Key sourcing falls back from `coa.env` → `setup.ini [gemini] api_key` for server topology (no coa.env).
- **`openssh-server` auto-install for server topology** — `setup_local.sh` now installs and enables `openssh-server` if sshd is not running on server topology (required for client SSH tunnels). Also auto-fixes watchdog shell from `nologin` to `/bin/bash` for SSH compatibility.
- **Tunnel health check false failure** — `setup_local.sh` tunnel verification now passes `Authorization: Bearer` header. LiteLLM rejects unauthenticated `/health` requests when master key is configured, causing a false "server may not be running" warning.
- **`restart_litellm()` was a no-op** — `litellm_helpers.sh` used `systemctl start` which does nothing for already-running services. Changed to `systemctl restart` so config changes take effect.
- **Server mode leaking cloud proxy models** — `setup_local.sh` now forces `[cloud_proxy] enabled=false` in `setup.ini` when running in `server` topology. `setup.sh --update` also purges cloud proxy models from LiteLLM config on server topology.
- **INSTALL_TYPE=2 bypassed hybrid mode** — `setup.sh` now auto-sets `SELECTED_EXEC_MODE=hybrid` when installation type is "Client + Local AI", skipping the redundant execution mode prompt.
- **Session file permissions (setgid)** — `.gemini/tmp/` and `.gemini/history/` subdirectories now use `2770` (setgid) instead of `770`. Without setgid, new session files created by agents inherited the user's primary group instead of `agi_agents`, preventing watchdog from managing them.
- **SYCL model registry mismatches** — `cli.py` `SYCL_MODEL_MAP` corrections: `gemma4:e4b` repo changed from non-existent `unsloth/gemma-4-12B-A2B-it-GGUF` to `unsloth/gemma-4-E4B-it-GGUF`; `gemma4:31b` filename changed from `gemma-4-31B-it-UD-Q4_K_M.gguf` to `gemma-4-31B-it-Q4_K_M.gguf` (no `UD-` prefix in actual repo).
- **`agictl model add` HuggingFace CLI resolution** — Added fallback to LiteLLM venv path (`/opt/versa-agi/litellm/bin/hf`) when running as root, where `huggingface-cli` is not in PATH.

---

## [0.10.1] — 2026-04-28

### Backup & Restore Hardening

#### Added
- **Interactive prerequisite installer** — `restore.sh` Step 2 now offers to install missing system packages (git, sqlite3, jq, inotify-tools, Node.js v22 via NodeSource, Gemini CLI via npm) instead of simply aborting. Mirrors `setup.sh` behavior.
- **`--yes` flag** — `restore.sh` auto-accepts all prerequisite installs without prompting (for unattended restores).
- **Node.js version validation** — restore now checks Node.js major version (≥ v22) and offers NodeSource upgrade when outdated.
- **Gemini CLI version validation** — restore checks minimum version (≥ v0.35.1) and offers upgrade. Checks both `/usr/local/bin/` and `/usr/bin/` paths.

#### Fixed
- **Python venv incomplete packages** — restore venv rebuild now installs the full dependency set (`click`, `rich`, `textual`, `psutil`). Previously only installed `textual`, causing `agictl` to fail with `ModuleNotFoundError: No module named 'click'`.
- **Circular workspace symlink** — `ln -sf` follows existing symlinks to directories, creating `workspace/workspace`. Changed to `ln -sfn` which replaces the symlink itself.
- **CRON prefixes break agitop toggle** — backup paused CRON with `# BACKUP_PAUSED:` prefix, but `toggle_cron()` only strips `# `. Normalized to simple `# ` comments in both `backup.sh` and `restore.sh`.

#### Changed
- **Documentation** — clarified `system_config.json` (template with null runtime fields) vs `coa_config.json` (authoritative runtime config with API tokens) distinction in System Design, Product Specification, and README.

---

## [0.10.0] — 2026-04-26

### System Backup & Restore

#### Added
- **`versa-agi-backup`** — complete system-level backup utility. Captures all databases, configuration, agent workspaces, system binaries, CRON, sudoers, and systemd units into a single compressed archive at `~/.versa-agi/backups/`.
- **`restore.sh`** — self-contained restore script embedded in every backup archive. Recreates OS users from manifest, restores all data to original paths, rebuilds Python venvs, fixes permissions, runs health checks.
- **`manifest.json`** — embedded metadata including hostname, OS, kernel, agent registry, OS user UIDs/GIDs/groups, and Primary User symlinks for faithful system reproduction.
- **`capture()` exclude support** — optional 3rd argument for rsync exclusions (used to prevent recursive backup nesting).
- **Persisted admin tooling** — `backup.sh`, `uninstall.sh`, `patch_wrapper.sh`, `rekey.sh` now deployed to `/usr/local/lib/versa-agi/` with convenience symlinks at `/usr/local/bin/versa-agi-*`.

#### Changed
- **`setup.ini` canonical path** — migrated from source-tree-relative to `/etc/versa-agi/setup.ini` as the single source of truth. All scripts updated with fallback search order: `/etc/` → `${SCRIPT_DIR}` → parent dir.
- **`install.sh` ownership scoping** — `chown -R` now targets only `~/.versa-agi/repo/` (was over-scoped to entire `~/.versa-agi/`).

#### Fixed
- **`set -e` compatibility** — replaced `[ -n ] && action` patterns with explicit `if` blocks and `return 0` to prevent silent script termination when paths don't exist.

---

## [0.9.1] — 2026-04-06

### Local AI Hardening & Context Injection Fixes

#### Fixed
- **Uninstall mode reset** — `uninstall_local.sh` now resets execution mode from both `hybrid` and `local` back to `cloud` (previously only reset `local`, leaving `hybrid` dangling).
- **Conversation history blank for sub-agents** — Internal messages use `to_user_id=agent_name` (not VV UID). Added `--agent-name` to `conversation-context` command; all queries now match both VV UID and agent name.
- **Project memory leaking across agents** — Sub-agents were seeing ALL projects with active tasks. Now COA sees all (orchestrator visibility), sub-agents see only projects where they are explicitly assigned.
- **`setup_local.sh` source-of-truth sync** — Now updates `setup.ini [local_ai] enabled=true` in addition to `paths.env`. Previously, running `patch.sh` after install would revert the enabled flag to false.
- **`/opt/versa-agi/litellm/` ownership** — Aligned to `root:root 755` (consistent with the `venv/` directory). The systemd service runs as `watchdog` but only needs read+execute access.

#### Changed
- **Pip install spinner** — `setup_local.sh` now shows an animated Braille spinner during the slow `litellm[proxy]` installation step.
- **CLI guidance** — Removed non-existent `agictl agent set` commands from setup/uninstall output. Model assignment is via the Dashboard only.

---

## [0.9.0] — 2026-04-06

### Local AI Backend (TD-001)

#### Added
- **Hybrid execution modes** — `cloud`, `local`, or `hybrid` via `setup.ini [gemini] mode=`. Local-only mode allows air-gapped operation without a Gemini API key.
- **`setup_local.sh`** — Standalone installer for Ollama + LiteLLM proxy. Creates a Python venv at `/opt/versa-agi/litellm/`, generates systemd service, pulls default model, and updates `paths.env`.
- **`uninstall_local.sh`** — Clean removal: stops LiteLLM service, deactivates agents assigned to local models, resets `setup.ini [local_ai] enabled=false`.
- **Backend resolution in `lifeline.sh`** — Model-driven dispatch: agents with local models get `GOOGLE_GEMINI_BASE_URL` pointed to the LiteLLM proxy. Invalid configs (local model + disabled backend, unknown model, cloud model in local-only mode) set `status=invalid_config` and skip the agent.
- **`setup.ini [local_ai]` section** — `enabled`, `ollama_host`, `proxy_port`, `default_model`, `local_models`, `auto_pull_model`.
- **`setup.ini [gemini] cloud_models`** — Tracked cloud model registry, auto-updated by `patch.sh`.
- **Dashboard: LITELLM + LOCAL AI indicators** — `SystemPanel` shows real-time LiteLLM daemon status and current execution mode.
- **Dashboard: Config error alerts** — Persistent `⚠ AGENT CONFIG ERROR` banner when any agents have `invalid_config` status.
- **Dashboard: Backend icons** — ☁ (cloud), 🖥 (local), ⚠ (invalid) shown per agent in the agents table.
- **Dashboard: Mode-aware model picker** — `AgentEditModal` filters available models by execution mode. Cloud models prefixed ☁, local models prefixed 🖥.
- **Dashboard: COA soft warning** — Yellow ⚠ indicator when COA is assigned a local model.

#### Changed
- **`setup.sh` Step 9** — Execution mode selection prompt with conditional Gemini API key validation (skipped in local-only mode).
- **`patch.sh` Step 5c** — Auto-syncs cloud model registry + local AI settings from `setup.ini` into `paths.env` on every patch.
- **`patch.sh` INI backfill** — Now includes `[local_ai]` in expected sections.
- **`paths.env`** — New environment variables: `VERSA_EXECUTION_MODE`, `VERSA_CLOUD_MODELS`, `VERSA_LOCAL_AI_ENABLED`, `VERSA_LOCAL_MODELS`, `VERSA_LITELLM_URL`.

---

## [0.8.0] — 2026-04-06

### WSL Hardening, Fast-Start Poise, Quota Resilience

#### Added
- **First-boot exception** — Lifeline forces a wake cycle when the Initial Welcome Sequence task is still `planned`, bypassing the 60-second staleness guard and daily overdue marker that could strand the agent after its first quota-exhausted cycle.
- **Two-tier API quota cooldown** — Daily quota exhaustion (`TerminalQuotaError`, `free_tier_requests`) triggers a 1-hour cooldown (was 3 min). Temporary 429s retain the existing 5-minute cooldown. Prevents ~20 futile retries/hour on exhausted free-tier limits.
- **`toggle_cron()` method** — `SystemReader` now provides a Python-native CRON toggle using `subprocess.run()`, replacing the `os.system()` + sed pipeline that failed silently on WSL.
- **`kill_agents()` method** — `SystemReader` now targets all registered agent OS users (COA + sub-agents), not just the hardcoded COA user.
- **Poise message command reference** — Essential `agictl message` commands (`get --unread`, `send`, `mark-processed`, conversation history) embedded directly in the COA poise to eliminate discovery overhead.
- **Skills deployment in `setup.sh`** — System skills from `core-infra/skills/` are now copied into `.agent/skills/` during initial setup (previously only deployed by `patch.sh`).

#### Changed
- **Poise fast-start** — Removed redundant `agictl system whoami` and `agictl task list` from the work cycle (both are pre-loaded in spawn prompt). Eliminated ~10 wasted tool calls per cycle.
- **agitop WSL compatibility** — Replaced all `os.system()` calls with `subprocess.run(capture_output=True)` to prevent terminal conflicts with Textual's TUI on WSL.

#### Fixed
- **Python venv validation** — `setup.sh` now validates that required packages (`click`, `rich`, `textual`, `psutil`) are importable inside the venv on every run, rather than just checking directory existence. Prevents phantom venv from a failed first-run on minimal Ubuntu/WSL images.
- **`python3-pip` auto-install** — Added to the Step 2 prerequisite block alongside `python3-venv` for minimal images that strip pip.

---

## [0.7.0] — 2026-03-29

### Hardening: Runaway Monitor, Role Registry, Poise Refactor

#### Added
- **3-trigger runaway detection** — monitors result file line count, result file size, and session file size. Each configurable per-agent via the `agitop` dashboard.
- **Directory-based role registry** — roles at `config/roles/{role_id}/` with `poise.md` (behavioral template) and `role.ini` (metadata + model override).
- **Per-role model selection** — each role can specify a Gemini model in `role.ini`. Lightweight roles (e.g., `sysmon`) can use cheaper models.
- **`agent_onboarding.md` skill** — dedicated sub-agent provisioning workflow with role registry awareness.
- **`gemini-3.1-flash-lite-preview`** — added to supported model reference.

#### Changed
- **COA poise refactored** — 256 → 169 lines. Monolithic 14-step work cycle replaced with a skill-routing decision tree.
- **Enriched sentinel format** — runaway sentinel now contains `trigger:diagnostics` for clear system notifications.
- **`agictl list-roles`** — now parses `role.ini` for description and model display.
- **`agictl agent add`** — auto-populates agent model from role configuration.
- **Skills split** — mid-work inbox check and conversational context recovery moved from poise into `communication.md` skill.

---

## [0.6.0] — 2026-03-27

### Stabilization: CLI Alignment, Dashboard, Profile Sync

#### Added
- **Profile enrichment pipeline** — schema migration (`city`, `chromosome`, `profile_synced_at`), `agictl system sync-profiles`, 7-day lifeline staleness check.
- **`agitop` deployed via `patch.sh`** — prevents launcher staleness.
- **TD-SEC-012** — Trusted-User Simplified Security Protocol (planned).

#### Changed
- **Skills deployed read-only (440)** — agents can create their own writable skills, but system skills are immutable.
- **Effort calibration protocol** — prevents agents from burning cycles on exaggerated requests.
- **One recurring task, rolled forward** — prevents scheduling pollution.

---

## [0.5.0] — 2026-03-25

### V3 Gateway Hardening

#### Added
- **Watchdog Sentinel kill-switch** — `sentinel_enabled` flag in `setup.ini`.
- **Configurable agent timeouts** — database-backed, editable via `agitop`.
- **`agictl task` full data payloads** — eliminated hallucination loops from incomplete CLI responses.

#### Changed
- **SQLite-centric configuration** — eliminated legacy JSON runtime files.
- **Permission regressions** — fixed persistent deployment pipeline permission issues.
- **Agent workspace documentation** — updated to reflect V3 architecture.

---

## [0.4.0] — 2026-03-22

### V3 Architectural Baseline

#### Added
- **4-database schema** — `agents.db`, `messages.db`, `tasks.db`, `cycles.db` with strict separation of concerns.
- **Python-native `agictl` CLI** — Click-based, replaces bash prototype.
- **`agitop` Mission Control Dashboard** — Textual-based TUI with agent monitoring, task overview, and cycle telemetry.
- **REST-first communication** — native VersaVoice AI REST API integration (replacing MCP stdio for system operations).
- **Token usage tracking** — per-session extraction from Gemini CLI JSON session files.

#### Changed
- **Agent execution model** — per-agent OS user isolation with `agi_agents` group.
- **Poise framework** — precision instrument model, not personality simulation.

---

## [0.3.0] — 2026-03-14

### Identity & Automation

#### Added
- **Persistent agent identity** — survives reinstallation via database storage.
- **`init_vv_identity.sh`** — automated VersaVoice sub-account provisioning.
- **`agictl system whoami`** — identity verification command.

#### Changed
- **Sensitive tokens removed from Git** — API keys now exclusively in `setup.ini` (gitignored).

---

## [0.2.0] — 2026-03-12

### Communication Foundation

#### Added
- **VersaVoice MCP integration** — agent messaging through VersaVoice AI platform.
- **Inbox pre-fetch policy** — Lifeline syncs messages before spawning agents.
- **Skills library** — `security_protocol.md`, `communication.md`, `memory_management.md`.

---

## [0.1.0] — 2026-03-08

### Prototype (POC)

#### Added
- Core infrastructure skeleton: `lifeline.sh`, `watchdog.sh`, agent registry.
- COA environment with poise framework, work cycle, and VersaVoice identity.
- CRON-based 1-minute Lifeline pulse.
- Interactive `setup.sh` installer with branded CLI output.
- `uninstall.sh` clean teardown.

#### Confirmed
- Gemini CLI auto-terminates in headless mode (`-p`).
- Exit codes are meaningful (0, 1, 42, 53).
- `--yolo` mode exits after task completion.

---

*For installation, see [README.md](../README.md). For how the system is laid out on a machine, see [directories.md](directories.md) and [security.md](security.md).*
