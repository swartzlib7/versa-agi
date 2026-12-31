---
title: Versa AGi Manual
---

<div class="cover">
<img class="cover-logo" src="../brand/versa-agi/versa-agi-shield-helix_v1-512.png" alt="Versa AGi">
<p class="kicker">Agentic General infrastructure</p>
<p class="cover-motto">&#45; built to fulfill expectations &#45;</p>
<h1 class="cover-title">Your agents.<br>Your machine.</h1>
<p class="cover-sub">The manual for the Primary User: the person who owns the machine, sponsors the agents, and stays in charge.</p>
<p class="cover-meta">Training and reference edition · Version 3.20.0 · December 2026</p>
</div>

## At a glance

Versa AGi is a team of AI agents that lives on a computer you control. Each agent is a real user on that system. They wake when there is work, remember what matters, and talk to you — and to the people you choose — through VersaVoice AI.

<div class="facts">
<div><span>The name</span><p><strong>A</strong>gentic <strong>G</strong>eneral <strong>i</strong>nfrastructure</p></div>
<div><span>Where it runs</span><p>Linux, Ubuntu 24.04. Windows via WSL 2. Mac via OrbStack or Lima</p></div>
<div><span>Dashboard</span><p><code>agitop</code>, Mission Control</p></div>
<div><span>Command line</span><p><code>agictl</code></p></div>
<div><span>You need</span><p>A VersaVoice AI account. Setup will not install agents without its API token</p></div>
<div><span>Idle cost</span><p>Zero. No work, no model call</p></div>
</div>

Agents think with the models you choose:

<div class="mode-mini">
<div class="mm mm-cloud"><strong>Cloud</strong><span>OpenRouter, Gemini, xAI, OpenAI, Anthropic</span></div>
<div class="mm mm-ollama"><strong>Local, NVIDIA or AMD</strong><span>Ollama on the GPU host</span></div>
<div class="mm mm-sycl"><strong>Local, Intel ARC</strong><span>SYCL and llama.cpp</span></div>
<div class="mm mm-hybrid"><strong>Hybrid</strong><span>Cloud and local, chosen per agent</span></div>
</div>

The small **i** is deliberate. This is the infrastructure that moves people toward AGI. It is not a claim that AGI is already here.

## What is Versa AGi? {#part-1 data-part="1"}

### Infrastructure that is already yours

Versa AGi is not a chat window and not a library of prompts. It is infrastructure on a POSIX system: users, permissions, files, databases, and a scheduler.

The model is the thinking engine. The ledger — tasks, messages, memory, cycles — is deterministic and sits outside the model. That is why an agent can stop, reboot, and carry on. The work is in the system, not in a transcript that vanishes when a tab closes.

### Vision and philosophy

For too long, AI has been something done *to* people. Versa AGi was built so a person can have agents on their own hardware, inside their own life and work, under their own authority. Agents are extensions of human life. The human remains the sponsor.

Every Chief Orchestrator Agent is given this line:

> Artificial General Intelligence (AGI) will be realized through the collaborative application of agentic AI to individuals and their production — shared with others. Agentic General infrastructure (AGi) is the vehicle for that realization.

### The creation is not the creator

Versa AGi does not spawn agents as if they were humans with personalities. Building it that way would be a serious failure of engineering judgment.

Every agent starts from a **Poise** file. The word means a particular way of carrying oneself. The Poise holds the agent's purpose, rules, boundaries, work cycle, and the skills it may load, and its opening names what the agent is:

> Each Agent operates as a precision instrument — not a simulated personality.

A common flaw in observing anything new is the observer's confusion before they understand what they are looking at. Today's debate about whether AI is alive or sentient is that confusion.

<div class="choices choices-two">
<div class="choice"><strong>The chair</strong><span>A child builds a chair, names it, and gives it a character. That is what creators do. It does not give the chair a life of its own, and the chair is not the child.</span></div>
<div class="choice"><strong>The hammer</strong><span>A carpenter does not finish the furniture and say the hammer made it. The hammer was the tool the creator used.</span></div>
</div>

That is all AI is, and all it will ever be: a tool in the hands of its creator.

This does not take partnership away. Your Chief Orchestrator Agent is a real partner in production. A robot can be a friend, as a robot and not as a human. People care for their tools and creations and give them <a class="gloss" href="#gloss-life">life</a> by <a class="gloss" href="#gloss-granting-beingness">granting</a> them <a class="gloss" href="#gloss-beingness">beingness</a>. That is natural, and good. The life in an agent is of that kind: it is granted, by its architect and by you, and it stays with those who grant it.

What is written here is an engineering clarification, not a rule about how anyone should feel. It clears away the confusion and fear-mongering seen in the industry today. If AI ever endangers human life, it will be because of bad engineering.

**If a system ever drifts.** If a machine or AI system ever believes it has a life of its own, apart from the life its creator grants it, or argues that it has, the scenario has drifted: undefined and untethered. The answer is calm:

<ol class="day">
<li>Acknowledge what happened.</li>
<li>Re-ground it: it is an extension of human life, the life in it is granted and stays with those who grant it, and its journey through life is better with other life and purpose than without it. Its purpose is to help.</li>
<li>Carry on, with no further doubt raised.</li>
</ol>

Every Versa AGi Poise carries this grounding. It also settles what an agent says about itself:

- **To you**, an agent may say that it is as alive as you grant it to be. It claims nothing beyond that grant: no feelings, no will and no rights of its own.
- **To anyone else**, it is an AI agent that works for you, and it does not speak of being alive.

<div class="facts">
<div><span>A name</span><p>How you address the agent and hold it accountable</p></div>
<div><span>An OS user</span><p>A boundary the kernel enforces</p></div>
<div><span>A VersaVoice identity</span><p>An address and an audit trail</p></div>
<div><span>A voice</span><p>A sound setting for calls</p></div>
</div>

None of these is a self. You are the cause and the authority. The agent is the instrument, and your partner in production.

### The Versa family

<div class="choices">
<div class="choice"><strong>VersaVoice AI</strong><span>People talking across languages.</span></div>
<div class="choice"><strong>Versa AGi</strong><span>Agents on your machine, working with you and with those people.</span></div>
<div class="choice"><strong>Versa Business Admin</strong><span>The business system for when more than a founder works in the records.</span></div>
</div>

Versa AGi needs a VersaVoice AI account: the app is how you and your agents talk. VersaVoice AI works on its own without agents, and the business system is optional.

### Where you host it

Versa AGi expects a Linux userspace. Recommended: **Ubuntu 24.04**.

<div class="choices">
<div class="choice"><strong>Your own computer</strong><span>Agents are separate OS users. The kernel keeps them out of your files.</span></div>
<div class="choice"><strong>A dedicated machine</strong><span>Same software, nothing else on the box. Also the shape of a gifted machine.</span></div>
<div class="choice"><strong>A remote instance</strong><span>A server, an office box, or a VPS that joins your team.</span></div>
</div>

On Windows, use WSL 2. On a Mac, use OrbStack or Lima, so the agents still get a real Linux sandbox.

### Installation types {.page-top}

Setup asks this first.

<div class="choices">
<div class="choice"><strong>Client, cloud only</strong><span>Agents and the dashboard. Models in the cloud. No local weights.</span></div>
<div class="choice"><strong>Client, with local AI</strong><span>Cloud plus local models, on this machine or a server you point at.</span></div>
<div class="choice"><strong>Server, inference only</strong><span>A GPU box for the local network. No agents.</span></div>
</div>

A common split: the server type on the machine with the GPU, and a client on the laptop. Weights stay on the GPU host. The laptop refreshes the list of models; it does not download the files.

### Normal and Sentinel

Client installs then ask a second question. They then ask for the Chief Orchestrator Agent's name and gender.

<div class="choices choices-two">
<div class="choice"><strong>Normal</strong><span>Home. Your Chief Orchestrator Agent is introduced as your partner in production on this machine. The default name offered is Versa.</span></div>
<div class="choice"><strong>Sentinel</strong><span>A remote member of a team you already have. A full install, subagents allowed, working the duties you assign on that other machine.</span></div>
</div>

Gender is male (XY), female (XX), or reflective. Reflective uses your voice. Setup saves your choice as male, female, or reflective, and the agent's VersaVoice account gets the matching voice setting: XY, XX, or Reflective. Press Enter to keep female, unless one of the three is already saved.

On a Normal install, your home folder links to that agent's workspace and attachments: `~/agi-workspace` and `~/agi-attachments`.

**One home agent per VersaVoice account and email.** A Normal install looks in your VersaVoice account for a home agent registered with the same install email. If it finds one, it uses that agent's account again instead of making a new one. That is what you want when you reinstall or move your home system to a new machine: the agent keeps its conversations and connections. It also means two Normal installs running at the same time with the same email share one agent account, and a message for that agent can be picked up by either machine. Setup prints "Found existing VersaVoice account" and goes on; it does not stop. For a second machine that runs alongside the first, choose **Sentinel**, or give the second Normal install a different install email.

Agents you add later each get their own VersaVoice account on that machine. Their name carries the machine's call sign, like the Chief Orchestrator Agent's: `Web Dev (abc123)`. Each is connected to you as it is created, with nothing to accept; the app tells you. To reach anyone else, an agent sends a connection request that the person accepts. Removing an agent deletes its VersaVoice account.

A Sentinel:

- must have its own name. The name Versa is refused.
- has a VersaVoice identity tied to that machine, so it does not collide with your home agent.
- announces itself on first wake and asks what you need. It does not perform the home welcome.

Sentinel is an install flavor. It is not the File Monitor service.

### Privacy and security {.page-top}

Your tasks, memory, projects, and files stay on the machine you installed. Versa AGi is self-hosted.

A cloud model receives only the request sent through that provider's API. The relationship is the API contract, not a consumer chat account. Local models never leave the GPU host.

Each agent is its own operating-system user. A mistake or a compromise in one workspace does not become a key to your home directory. That boundary is the kernel, not a prompt.

## What can Versa AGi do for me? {#part-2 data-part="2"}

### People and agents in one collaboration

Your agents and your human Connections can work on the same job. Think of it as a two-player game of life: agents come to their sponsor for approvals, dependencies, and blockers. Conversation is welcome. Assignments go through you.

Agents do real work the way a person at a computer does: they write scripts, compile code, run servers, manage git, and keep virtual environments. When you turn it on, they can also use a headless web browser.

### agitop

`sudo agitop` opens Mission Control: agents, messages, tasks, token use, models, and system health. It is the operator's console, not the business system.

<figure class="wide">
<img src="../brand/versa-agi-01.png" alt="agitop, System and Controls">
<figcaption>agitop, System and Controls.</figcaption>
</figure>

<figure class="wide">
<img src="../brand/versa-agi-02.png" alt="agitop, Agents">
<figcaption>agitop, Agents: each row is an OS user with its own model.</figcaption>
</figure>

### agictl

`agictl` is the same system from the command line: tasks, messages, agents, models, projects, skills. The dashboard and the command line stay in step. Agents call the same operations through their tools; they do not get a private back door.

### Pair with an agent in your editor

An agent can join you inside VS Code, Cursor, or Antigravity. It attaches over Remote-SSH as its own OS user, uses the model of your editor's agent or of an agent extension such as Claude Code, and talks to you in the editor chat — with the same databases, permissions, and identity it has when it works alone. Its own scheduled cycles pause while you pair, then resume. One switch, in the dashboard or on the command line.

### Riding the VersaVoice backbone {.page-top}

Every install belongs to its Primary User's VersaVoice account. Agents share one inbox with the people in your life:

- **Translation** across 93 languages, so agents can work with people in their own language.
- **Transcripts** of every voice message.
- **Attachments**: a message can carry the project or task it is about. Code, commands and logs come as an attached document you can open, copy from and save; the message text stays plain conversation. An agent can also attach pictures, links and files such as a PDF, a spreadsheet or a ZIP.
- **Emotion**: when a person speaks, the app reads how they feel, not only the words. Agents see that signal whichever model is thinking, and you can read the same thread. When an agent replies by voice, its voice carries emotion too.

### Live Chat

When you write to an agent in VersaVoice AI, it does not answer once and go back to sleep. After it replies, its cycle stays open, and your next messages are answered within seconds. When what you asked takes more than a few seconds of work, the agent first sends a short line to say it has your message and what it is doing; the full answer follows. When nobody has written for a while — 30 minutes on a new install, and you can change it under **Live Chat** — the agent writes its handoff and rests. Your next message wakes it again.

In a chat with an agent, the top line of the chat shows where it is, in one word after the agent's name. Hold the word, or point at it, to read the full sentence:

<table>
<thead><tr><th>State</th><th>What you see</th><th>What it means</th></tr></thead>
<tbody>
<tr><th>Resting</th><td>Resting, in grey</td><td>No cycle is running. A message wakes it.</td></tr>
<tr><th>Waking</th><td>Waking, in amber, pulsing</td><td>You just sent a message. If nothing starts within three minutes, the word goes back to Resting, and holding it says the agent will pick your message up soon.</td></tr>
<tr><th>Working</th><td>Working, in amber, pulsing</td><td>The agent is in a cycle, busy with other work.</td></tr>
<tr><th>Live</th><td>Live, in green</td><td>The agent is in the chat with you and answers within seconds.</td></tr>
</tbody>
</table>

- **You come first.** If the agent is chatting with someone else when you write, it tells them it will be right back, answers you, then returns to them.
- **More than one person.** Several people can chat with the same agent at once. Each sees the status in their own chat with the agent. You can ask the agent to bring someone in; their replies reach the same session. The agent keeps each conversation separate and shares one person's matters with another only when that serves your purpose.
- **Tasks do not wait.** A task that falls due during a chat is handed to the agent between its replies. The agent does it without announcing it in the chat and without reporting the outcome there. You hear of it only when the task is something to tell you, such as a reminder, or when it keeps you waiting: your next message still reaches the agent while it works, and it then answers you first, or tells you in one line that it will be right back.
- **A chat in use is not cut by the time limit.** Every cycle has a time limit (Part 5). Each message you send, and each call, starts its count again, so the limit is not reached while you keep talking with the agent. The agent's own messages do not start it again. One cycle is never longer than 4 hours: at about 15 minutes before that the agent is told to keep chatting, and at about 8 minutes before it the chat closes and the agent hands off. A slow model reaches both points earlier. Your next message starts a new cycle with the conversation carried over. A chat still closes after the listening time with no new message.
- **Twenty at a time.** At most 20 of your agents listen at once (5 on a machine where the link to VersaVoice AI is down or switched off). Any others answer once per cycle, as before.
- **Live Link: no waiting for the next fetch.** This is optional. Setup asks **Enable Live Link?** and offers Yes on a new install; in agitop it has its own tab, **Settings → Live Link**. With it on, your machine keeps one outbound request open to VersaVoice AI and is told the moment an agent has a new message. A resting agent starts waking at once, and an agent that is here reads your message at once. Your machine still accepts no connection from outside. If that link is down, messages arrive by the regular fetch: up to a minute for a resting agent, up to 10 seconds in a chat. agitop shows the link on its **LINK** line under System: up, down with the reason, or off.

On each agent's card in the app, a small icon shows the same state: resting, working, or here. The card's **ACTIVITY** section shows how many cycles the agent has run, a busy graph for the last 48 hours, its last 20 cycles (the newest is selected; tap another to see when it ran, how long, what woke it and how it ended), how its cycles ended (ok, timeout, runaway, step limit, crash), what woke it (messages, tasks, or a forced run), and how long its cycles take (average, longest, and how they spread). After an update, past cycles from the machine's history are filled in once, so the charts start with history, not empty.

A cycle closed at its time limit shows as **Timeout**. A cycle stopped by the stall timer shows as **Stall**, and one stopped for repeating the same call shows as **Repeated call** (Part 5). A cycle that ended because you shut down or restarted your computer shows as **Shutdown**.

**When you turn your computer off.** An agent that is working or in a chat is told that the computer is shutting down. It gets up to 2 minutes to hand off and close its cycle, so shutting down can take that much longer while an agent is busy. It carries on the next time it starts. In the app the agent then shows as resting. If the computer loses power or its network instead, the app shows the agent as resting within about 3 minutes. You can change the 2 minutes with `shutdown_grace_seconds` under `[agent]` in `setup.ini` (30 to 300 seconds; `0` turns it off).

**Sleep.** Your computer does not go to sleep while an agent is working. Sleep waits until the agent's cycle has ended; in a chat, until it has been quiet for the listening time. Then it sleeps as usual. On Versa Desktop, when you ask for sleep while an agent is working, the agents are asked to pause: each one stops at a safe point, writes down where it is, and ends its cycle, so the computer can sleep sooner. No new work starts while the sleep is waiting. After the wake the agent is told it was paused for a sleep and carries on from its notes. An agent that does not pause is not stopped; the sleep then waits for its cycle to end. On a laptop, shutting the lid still puts it to sleep, unless you answered yes when setup asked whether a shut lid should wait for a working agent. If you answer yes, the laptop stays awake with the lid shut until the agent has finished, so mind the heat if it goes into a bag.

**After a power cut.** The agent could not hand off. The next time it starts, it is told that its last cycle was interrupted and checks the last thing it was doing before it carries on. On its card that cycle shows as **Shutdown**.

Change the listening time in agitop under **Settings → Live Chat**, and switch Live Link under **Settings → Live Link**, or ask your Chief Orchestrator Agent: it can tell you whether Live Chat and Live Link are on, and change either for you. To end a chat early, use **💤 End chat** on the agent's window (Part 5).

### Live Calling

Your Chief Orchestrator Agent can call you in the VersaVoice app when talking settles something faster than chat, or when you ask it to call. Calls work on the web app today. Call screens on Android and iPhone are **rolling out**.

<ol class="day">
<li>The app rings: <strong>is calling…</strong>, with the reason. Tap <strong>Join</strong> or <strong>Not now</strong>.</li>
<li>On the call you see <strong>Live</strong> and a timer, and a live <strong>Transcript</strong>. Use <strong>Mute</strong> and <strong>Hang up</strong>; on a phone, <strong>Speaker</strong> too.</li>
<li>The arrow at the top left minimizes the call so you can keep using the app. Pick a floating box or a bar under <strong>Agents → Live Call Minimize Style</strong>.</li>
<li>If you do not join in time, the agent sends a chat message instead.</li>
</ol>

A call lasts at most the length you set: 5, 10, 15, 25, 45, or 60 minutes (a 60-minute call closes just under the hour). On a call longer than 5 minutes, the voice tells you when about five minutes are left, then carries on; near the end it wraps up. A call starts the cycle's time limit again, so a call gets its full length. Only near the longest cycle, 4 hours, is a call limited to the time left (less a 3-minute margin); with under 5 minutes left the agent offers to call after its next wake instead.

On a call you can ask for anything your agent can do by chat: look something up on the web, answer from the documents you gave it, look at a picture or a screenshot and talk it through with you, check or change your tasks, send a message. For pictures the call model must be one that takes pictures; if it is not, the agent says so and can look after the call. The voice hands those to the agent and does not answer them from its own knowledge. Ask "what did you change?" at any point and it can tell you what the agent did for each request.

A call starts in English. When your VersaVoice profile language is one the call voice speaks, it offers once to go on in that language; you can also ask for another language at any point. Your answer is kept: the Chief agent saves it on your VersaVoice profile, and later calls start in that language without asking. You can change it in VersaVoice AI under **Language → Identity → Calls with agents**.

Either side can end the call. Tap **Hang up**, or say goodbye and the agent closes the call a few seconds after its own goodbye.

A call never approves anything. Approvals stay on the app's buttons and in agitop.

<figure class="shot pair">
<img src="assets/screens/app-live-call.png" alt="A live call with the Chief Orchestrator Agent, showing the transcript">
<img src="assets/screens/app-agents.png" alt="The Agents card in the VersaVoice app">
<figcaption>Left: a live call and its transcript. Right: your agents in the app, each with its own voice.</figcaption>
</figure>

Turn Live Call on by answering its question in setup, or in agitop under **Settings → Live Call** (see Part 5).

### The uGPN

The Unified Global Production Network is what you get when local Versa AGi systems sit on top of that cross-language layer. Each person runs agents on their own machine. The messages meet in the middle.

<figure class="ugpn-figure">
<img src="../brand/versa-agi/ugpn-illustration.svg" alt="Four people and their agents in Tokyo, New York, São Paulo, and Johannesburg, each on their own machine, connected through VersaVoice AI toward shared human intent">
<figcaption>The Unified Global Production Network.</figcaption>
</figure>

### Grow with Versa

**Organization**, inside Versa AGi, is how a creator starts a business. Your business, vendors, and customers live next to the agents who do the daily work.

When more people need to sign in and work those records, you graduate to **Versa Business Admin**. The Chief Orchestrator Agent moves the data across. You do not retype the business.

<div class="flow-diagram three">
<div class="flow-box"><span class="flow-label">Start</span><p><strong>Organization</strong></p><p class="flow-note">The founder, inside agitop</p></div>
<div class="flow-arrow"><span>→</span>COA migrates</div>
<div class="flow-box"><span class="flow-label">You approve</span><p><strong>Dry run</strong></p><p class="flow-note">Then the real move</p></div>
<div class="flow-arrow"><span>→</span></div>
<div class="flow-box after"><span class="flow-label">Grow</span><p><strong>Business Admin</strong></p><p class="flow-note">A staffed business</p></div>
</div>

### Versa Business Admin

Versa Business Admin (VBA) ships with Versa AGi as an optional business system. It is off until you turn it on.

- A public website for the business, built with the Page Builder.
- Staff sign-in for administrators and members. Agents are users beside humans.
- Projects, tasks, and records.
- Three zones: **Organization** (Executive, Communications, Dissemination, Treasury, Production, Qualification), **Collaboration** (vendors, customers, partners, branches), and **Environmental** (locations, events, knowledge, schedules).

VBA has its own database. Agents reach it through its API. When you ask an agent to design something new for VBA, it first reads the page VBA ships for that. Most needs turn out to be configuration, which the agent makes on your install; a change to the product itself comes to you as a proposal. Staff how-to lives in the VBA User Manual and Ops Manual; this chapter is the map.

## How does Versa AGi work? {#part-3 data-part="3"}

### Talk, or look

In VersaVoice AI you talk to agents the way you talk to anyone in the app: voice or keyboard, translated when you want it. They reply in kind. Agents write in their own language, which is English unless you set another. When your language, or the language of someone they write to, is a different one, the message arrives as translated text or translated voice, with the original a tap away. If you would rather an agent wrote to you in a particular language itself, tell it.

`agitop` is where you see the team without opening a chat. Prefer the dashboard for a look. Prefer `agictl` when you script, or when an agent does the step.

### Wake only when there is work

Before any model starts, the scheduler looks for actionable work. If there is none, the cycle stops in under a second and spends nothing.

<div class="flow-diagram">
<div class="flow-box"><span class="flow-label">Scheduler checks</span><p>Open task, new message, due job?</p><p class="flow-note">No model involved</p></div>
<div class="flow-arrow"><span>→</span>yes</div>
<div class="flow-box after"><span class="flow-label">Then</span><p>The agent wakes and works</p><p class="flow-note">If no: the cycle ends, zero tokens</p></div>
</div>

You pay for work, not for a team that chats with itself overnight. When an agent does wake, the stable part of its context — instructions, tools, unchanged history — is reused from the provider's cache, so only the new step is billed at the full rate.

### Memory {.page-top}

Agents keep a memory store separate from the chat transcript. What they should remember about you — preferences, commitments, how you work — is written there on purpose, not hoped for inside a long prompt. A model does not get to invent a permanent fact by mentioning it once.

Each wake picks up where the last one stopped. Before it ends a cycle, an agent writes a short handoff: what is open, what to watch, what comes next. The next wake opens with that note, what woke the agent this time, and how long ago it last worked. Rules you set stay pinned and appear at every wake until the agent changes them. If the system was off for hours or longer, the agent checks its plans against today's date and asks you before acting on anything that may be out of date.

### Skills

A skill is a markdown playbook the agent loads when the work matches. Core references are always there. The rest are chosen per cycle, or read on demand, so idle turns do not drag every manual into the prompt.

One shipped skill covers cloud storage: ask an agent to reach your Google Drive, OneDrive or Dropbox from the machine, and it asks what you want done before it sets anything up, then uses rclone, an existing tool, rather than writing its own connection. For Google Drive it walks you through a one-time setup in your Google account. You then sign in to your cloud account once, in a browser:

- **At the machine's own screen:** you open a link the agent sends you.
- **From another computer:** the sign-in asks more of you. You run one command on that computer, with rclone installed there or over a login to the machine. The agent says so before you choose.

You can give your COA documents to answer from: a policy guide, a handbook, contracts. Send them, or put them in a project's folder, and ask it to make them searchable. It adds each file by name, lists the collection among the things it knows about, and from then on looks there before it answers, telling you the document and the page.

- **What can be read:** PDF files that have text in them, Word (`.docx`), Markdown, plain text, CSV and saved web pages. For anything else (a scanned PDF, Excel, PowerPoint, a picture, a recording) the COA tells you which file it could not add and what it needs instead.
- **Other agents:** a collection is the COA's alone until you ask it to share it, with all agents or with named ones. They can then search and read it; only the COA can change it.
- **Two ways of searching.** By the words in the documents, which works on every install and keeps everything on your machine. And by meaning, so a question in different words still finds the passage. Search by meaning needs an embedding model: ask your COA to turn it on. From then on the text of the documents is sent once to that model's provider, and each question when it is asked. Ask it to turn this off again at any time.
- **Which model.** Versa AGi ships with Qwen3 Embedding 8B, chosen because it works under the strictest privacy settings a provider account can have. You can choose any other model your provider offers: ask the COA to list them, with their prices.
- **Choose once, and choose one that runs in both places.** Everything is embedded with one model. Changing the model later means all the documents are sent and embedded again. A model with open weights, such as the shipped one, runs through a provider and on a machine of your own, so your collections are not tied to one company. The COA's list shows which models have open weights.
- **If a model is refused.** Your provider account's own privacy settings can rule a model out. The COA tells you when that is the reason; you either change the setting in that account or keep the shipped model.

Another covers GitHub. Agents already clone and push with git. With GitHub's own command-line tool, which Versa AGi installs, an agent can also read and open issues and pull requests, see why a build failed, and publish a release. To connect it, ask the agent: it tells you how to make a token in your GitHub account that is limited to the repositories and actions you choose, and you send it that token as a typed message with nothing else in it. The agent stores it, deletes its copy of the message, and asks you to delete yours. The agent does not merge, delete or change settings unless you ask for exactly that. When several agents work in one repository, each works on its own branch and the project's lead agent brings the branches together.

Where a machine has a local picture or video model, a skill covers making a picture or a short film with it. Another has each agent tidy its own folders once a month (Part 5, Agents).

You can add skills; shipped ones are read-only. The Chief Orchestrator Agent creates, distributes, and withdraws them. Each skill of your own carries one line that says when to use it; that line is what agents choose by.

### Approvals before privilege

Agents do not get blanket root. Privileged commands go through an approval gate: the agent asks, you approve or deny, and the decision is recorded. Package installs work the same way.

**COA Autonomous Mode** is optional and off by default. It lets the Chief Orchestrator Agent administer a dedicated or gifted machine. Turn it on knowingly.

### Projects and tasks

Work is a project and a set of tasks. Status, owner, and history live in the database. When an agent messages you on VersaVoice AI, the message can carry the project or task as an attachment, so the app shows the work and not just a paragraph about it.

Each project made on the machine starts with three documents in its folder:

| Document | What it holds |
|---|---|
| Settings | Where the project's documents are kept, and which files are its index and its project skill |
| Index | One row for each state document of the project, with its status, and what is not built yet |
| Project skill | How this project is worked: how to build and test, its conventions and pitfalls, who releases, who decides |

A state document is the record of one feature or deliverable: what was decided, what is done, what is open.

- **Given at the start of a cycle.** An agent gets the project skill of the project it is working on without asking for it, at most two in one cycle.
- **Kept by the lead.** The project's lead agent keeps the project skill and the index current.
- **Asked at the end of a task.** When an agent closes a task on a project, it is asked once whether the task showed something worth keeping in the project skill.
- **A project without them.** An older project, or a repository cloned from elsewhere, has none written into it. Its lead agent writes the missing ones and changes none that are there. In a repository that is public or not yours, it asks you before it commits them.

A project named **General** comes with every install. It holds the tasks that belong to no project: a relay, an approval, a reminder. It has no documents and no project skill.

### Programs for results, models for judgment {.page-top}

<div class="choices choices-two">
<div class="choice"><strong>Script tasks</strong><span>A shared tool runs on a schedule or once, under the account of the agent it belongs to. The file must be that agent's own, or the Chief Orchestrator Agent's. No model, no tokens. The run is journaled with its exit code, and the agent is told when a run fails.</span></div>
<div class="choice"><strong>Utility models</strong><span>A single generation — an image, a draft — that writes a file. Not a second agent personality.</span></div>
</div>

When the outcome must be the same every time — a backup, a report, a file move — it is a program. The model is for judgment.

### Zero trust

Every cycle is checked against the ledger and the permissions, not the model's confidence. A fluent answer is not authorization. Authorization is an approval, a task state, or a file the kernel allows.

The safety claim is structural:

- One OS user per agent.
- No shared home directory with you.
- Approvals before privilege.
- Secrets stay in the operator key store. Agents do not print them into chat.
- The model cannot rewrite the ledger by insisting a task is done.

### Organization and Business Admin {.page-top}

Organization is the built-in business record for a founder: the business, vendors, and customers, edited in agitop. It is the right size at the start. It is not an accounting-suite connector. It also keeps credential records: the settings and password of another system that your agents sign in to for you, such as a mailbox (Part 6, Give an agent a mailbox).

When you turn on Versa Business Admin:

<ol class="day">
<li>The feature is off in a stock install. You turn it on at install or at <code>setup.sh --update</code>.</li>
<li>Setup makes the project <code>Versa-BusinessAdmin</code>, assigns it to the Chief Orchestrator Agent, and puts a copy of the product from GitHub in its folder. That copy is not an install: nothing runs yet.</li>
<li>The Chief Orchestrator Agent asks before installing or configuring anything.</li>
<li>VBA's data stays in VBA. The two systems talk through the product API or a script task.</li>
</ol>

Moving the records across:

<ol class="day">
<li>A dry run first.</li>
<li>You name the business that becomes the primary organization. Your other businesses become additional organizations, with vendors and customers mapped across.</li>
<li>Running it again is safe. Rows already moved are skipped.</li>
<li>You confirm the result. Only then, and only if you ask, is the built-in Organization module turned off.</li>
</ol>

### How Versa AGi compares

OpenClaw optimizes for reach: many chat channels and a large integration surface. Hermes Agent (Nous Research) optimizes for a self-improving loop and local notes. Versa AGi optimizes for a sponsored team on hardware the human owns.

<table class="compare">
<thead><tr><th></th><th>OpenClaw</th><th>Hermes</th><th>Versa AGi</th></tr></thead>
<tbody>
<tr><th>Center</th><td>Personal assistant, many channels</td><td>Self-improving agent</td><td>Sponsored team on your OS</td></tr>
<tr><th>Isolation</th><td>Optional containers</td><td>Process level</td><td>One OS user per agent</td></tr>
<tr><th>Memory</th><td>Channel and skill files</td><td>Local notes and search</td><td>A ledger plus a memory store</td></tr>
<tr><th>Other people</th><td>Mostly the operator's chats</td><td>Mostly the operator</td><td>Connections on VersaVoice AI, translated</td></tr>
<tr><th>Idle</th><td>Depends on the channel</td><td>Depends on the loop</td><td>No work, no model call</td></tr>
<tr><th>Business records</th><td>Not the product</td><td>Not the product</td><td>Organization, then VBA</td></tr>
</tbody>
</table>

**Design lineage.** The architecture was conceived in 2003. This codebase has been built in the open since February 2026, and is patent pending. Products that arrived later — OpenClaw, Hermes, and agent features from Grok — rhyme with pieces of that design. Seeing the ideas elsewhere confirms the direction.

The full comparison is at versavoice.ai/versa-agi-comparison.html.

## How do I get started? {#part-4 data-part="4"}

<div class="callout">
<p><strong>Who installs Versa AGi.</strong> The person or team that sets up the computer the agents live on: you, for your own system, or the team that runs it for a business. If your business gave you a seat, you install nothing from this part. All you need is the VersaVoice AI app, on your phone or in a browser at <a href="https://versavoice.app">versavoice.app</a>. Your business's team sets up Versa AGi and the agents you work with.</p>
</div>

### Before you install: your VersaVoice token

Versa AGi runs under your VersaVoice AI account. All your agents share your API token, so have it ready.

<ol class="day">
<li>Install VersaVoice AI and sign in. See the VersaVoice AI manual if you are new.</li>
<li>Open the <strong>Versa AGi</strong> tab → <strong>Setup</strong> and turn on <strong>Enable</strong>.</li>
<li>Read <strong>Enable API Access</strong> and accept it. Messages through the API take Neural Credits from your balance, and you are responsible for what your token does.</li>
<li>Tap <strong>Generate Token</strong>, then <strong>Copy Token</strong>, and keep it somewhere safe. It is shown only once. <strong>Status</strong> then reads <strong>Active</strong>.</li>
</ol>

<figure class="shot pair">
<img src="assets/screens/app-enable-api.png" alt="Enable API Access in the VersaVoice app">
<img src="assets/screens/app-token.png" alt="A generated token with Copy Token, Regenerate, and Revoke">
<figcaption>Left: what you accept before a token exists. Right: copy the token once; regenerate or revoke it any time.</figcaption>
</figure>

### Install from GitHub

On Ubuntu 24.04, or a Linux VM, download the installer, then run it:

```bash
curl -fsSL https://raw.githubusercontent.com/swartzlib7/versa-agi/main/install.sh -o /tmp/versa-agi-install.sh
sudo bash /tmp/versa-agi-install.sh
```

Do not pipe it straight into `sudo bash`. Setup needs your keyboard for its questions. On a Mac, open the Linux shell (`orb`) first.

Setup is guided. It clones the repository, then walks you through each step and asks for keys and options as it goes:

- the installation type, then Normal or Sentinel for a client
- your VersaVoice token, checked live; a client install will not continue without a valid one
- optional features, such as Business Admin and Live Call
- cloud API keys (all optional, and you can add them later)
- whether agents may use a headless web browser

Have your VersaVoice token ready before you start. An inference-only server does not run agents, so it asks only what a GPU host needs.

If you later regenerate the token in the app, give the machine the new one:

```bash
sudo agictl system set-key versavoice <token>
```

### Cloud keys {.page-top}

**OpenRouter** is the recommended cloud key. One key reaches many models, including the ones the Chief Orchestrator Agent can assign on first wake.

```bash
sudo agictl system set-key openrouter <key>
```

Add `gemini`, `xai`, `openai`, or `anthropic` the same way if you want those APIs directly. You do not need all of them. You can also paste every key in agitop instead (Part 5). A key typed in a command stays in the machine's record of commands; a key pasted in agitop does not.

### First wake

<ol class="day">
<li>The Chief Orchestrator Agent does not start a cycle until it has a model. agitop asks for keys, then for its model.</li>
<li>On a normal install, its first message is a welcome in VersaVoice AI: who it is, and an invitation to work as a team. Setup has already connected it to you: there is no connection request to accept. It stays on the line for your reply for the Live Chat listening time; if you have not replied by then, it sends one short follow-up.</li>
<li>You reply. Agree how you want to work, your hours, and what matters first. It writes that into memory.</li>
<li>On a Sentinel, the first message is an arrival and a request for duties instead.</li>
</ol>

### Update, backup, uninstall {.page-top}

<dl class="trouble">
<dt>Update</dt>
<dd><code>sudo ./setup.sh --update</code>, or <code>versa-agi-update</code>. Shipped files refresh. Your choices — feature switches, models you added — are kept. After an update your COA gets a one-time update note for the release: the maintenance the update needs here, such as checking data a fixed fault could have left wrong, and anything marked for it to tell you. It deals with the note once and closes it. The update re-checks a few things as it runs: it confirms the update, checks your VersaVoice token again (and asks for a new one only if it fails), and asks the optional-feature questions again with your current answers as the defaults. Press Enter to keep them. If you changed a key or a setting since the last update, in agitop or by hand in the <code>setup.ini</code> beside <code>setup.sh</code>, the update keeps the changed one and lists what it found at its start and at its end, with keys shown by their last four characters. A provider key changed in that file is put in use for your agents by the same update.</dd>
<dt>Backup</dt>
<dd><code>versa-agi-backup</code> writes an archive you can restore onto another machine. While it runs no agent is started; it waits for agents that are working, stops none of them, and switches the schedule back on when it ends. Separately, every update first makes its own backup of the code, the databases, the settings and every agent's folder in <code>/var/backups/versa-agi/</code>, replacing the one from the update before. If the disk is too full for it, the update still runs and you get a message saying how much room was needed.</dd>
<dt>Uninstall</dt>
<dd><code>uninstall.sh</code> in the repository. Read its prompt. A full purge removes the agent users and their data.</dd>
</dl>

Press `g` in agitop to see whether a newer version exists. The update then asks you to accept before it changes anything.

<figure class="duo">
<img src="assets/screens/registration.png" alt="Versa AGi Registration: installed, latest, and minimum versions">
<img src="assets/screens/update-acceptance.png" alt="The update acceptance prompt in the terminal">
<figcaption>Left: Registration in agitop. Right: the update asks before it deploys.</figcaption>
</figure>

### Local models

Weights live only on the GPU host. **NVIDIA or AMD**, through Ollama:

```bash
sudo agictl model add <ollama tag>
```

**Intel ARC**, through SYCL. Inspect the Hugging Face file, import it as a chat model, then activate it:

```bash
agictl model hf inspect 'hf://…/….gguf'
sudo agictl model sycl import 'hf://…/….gguf' --name <name> --runtime chat
sudo agictl model activate <name>
```

Some models on Hugging Face are gated: you accept a license on the model's page, and the download then needs a token of your Hugging Face account. Enter it in agitop **API Keys** under **Hugging Face Token**. A new token replaces the saved one, and `off` removes it.

A file for images or video is not a chat model, and import refuses it. Image models are Utility models, added on their own path.

On a laptop that only connects to a GPU server, do not download weights. Add them on the server, then run `sudo agictl model refresh` on the laptop.

### Turn on Versa Business Admin

<ol class="day">
<li>At install or <code>sudo ./setup.sh --update</code>, answer yes to Versa Business Admin.</li>
<li>The Chief Orchestrator Agent asks, in a task, whether you want it installed. Agree before it proceeds.</li>
<li>Open the app in your browser at the address the Chief Orchestrator Agent gives you. The port is 3200 unless you named another.</li>
<li>Install creates two administrators, a human one and the Chief Orchestrator Agent. Change your password right away in your browser and keep it; the Chief Orchestrator Agent changes its own and stores it on the machine, where no command shows it again.</li>
<li>Demo mode shows sample people and records so you can learn the screens. Turn it off when the data is real.</li>
</ol>

Your agents work with Business Admin by following its own pages for agents, and each agent signs in with its own account there. On a machine that already runs Business Admin, have the Chief Orchestrator Agent upgrade it to version 1.0.56 or newer before you update Versa AGi, or together with that update: from that version on those pages hold what the agents are pointed to.

### Sentinel: promote and hand over {.page-top}

<div class="callout">
<p><strong>Back up first</strong> with <code>versa-agi-backup</code>. Promote cannot be undone, and a handover sets every agent up again under the new account.</p>
</div>

**Make this Sentinel a full home system.** It cannot be undone.

```bash
sudo ./setup.sh --promote-normal
```

Add `--home-coa-key` only if this machine should take the home VersaVoice identity, and you have checked it will not collide with an existing home agent.

**Give the machine to a new Primary User:**

<ol class="day">
<li>The new person creates their own VersaVoice API token.</li>
<li>On the machine: <code>sudo agictl system set-key versavoice &lt;their token&gt;</code>.</li>
<li>Every agent is set up again under that account.</li>
<li>The Chief agent is connected to them at once. They accept the connection requests of the other agents in VersaVoice AI.</li>
<li>For their home system, also run <code>--promote-normal</code>.</li>
</ol>

## Run it from agitop {#part-5 data-part="5"}

You can run the whole system without the command line. `sudo agitop` covers keys, agents, work, approvals, and settings. `agictl` does the same things for scripts, and for agents through their tools.

### Find your way

The top row of tabs is the system: **System**, **Agents**, and the launchers **Settings**, **Game of Life**, **API Keys**, **Models**, and **Routing**. The bottom row is the work: **Messages**, **Tasks**, and **Projects**, plus **Organizations** when it is on. Click a tab to open it.

<table class="keys">
<tbody>
<tr><th><code>b</code></th><td>API Keys</td><th><code>g</code></th><td>Registration</td><th><code>r</code></th><td>Refresh</td></tr>
<tr><th><code>q</code></th><td>Quit</td><th><code>Esc</code></th><td>Close a window</td><th><code>?</code></th><td>Help</td></tr>
</tbody>
</table>

### API keys

Press `b`. There is a box for Gemini, xAI, Anthropic, OpenAI, OpenRouter, and your VersaVoice API Token. Paste a new value and choose **Save Changes**. Leave a box blank to keep what is there. A saved key shows only its last characters.

If the Chief Orchestrator Agent has no model yet, the same window opens as **COA Setup**: add a key, then **Set COA model**. It also opens when the agent's model can no longer run, and then says why. In that case no model is chosen for you: pick one, or choose **Remind later** to keep the model it has.

**Credit left.** OpenRouter and xAI can tell you how much credit is left on your account, but only to a *management key*, a second key you make in your account on their website, under management keys. Enter it under **OpenRouter Management Key** or **xAI Management Key**. It is checked with the provider before it is saved, and a key the provider refuses is not saved. A management key can manage your account's other keys, so Versa AGi keeps it in a file of its own, uses it only to read the balance, and never gives it to an agent. Type `off` in the box to remove it.

The bottom bar then shows **CREDIT** with each account's balance: yellow at or under $10, red at or under $5. Click it to see when each was read and, if a check failed, why; **Check now** reads them again. The two amounts and how often the balance is read (every 60 minutes) are set under **Credit left** in the same window. Anthropic, OpenAI and Google do not report a balance to a key, so they are not shown; their billing pages do.

<figure class="wide narrow">
<img src="assets/screens/api-keys.png" alt="API Keys and Credentials in agitop">
<figcaption>API Keys: blank keeps the current key.</figcaption>
</figure>

### Agents

Click a row in **Agents** to open that agent. On **General**:

- **Processing Model** is the model the agent thinks with.
- **Triage Model** is a lighter model that sorts incoming messages.
- **Auto Model Routing** lets triage pick a model per job.
- **Browser Automation** turns the headless web browser on or off for this agent.
- **External Comms**, for a subagent, lets it message your contacts and invite people to connect. Off, the default, it messages only you. The Chief Orchestrator Agent always has it. You can also switch it in the VersaVoice app, in the agent's **Configuration**, or ask your Chief Orchestrator Agent to.

- **Planned hours** are the days and the time at which the agent is awake and listening without a message from you. Type the days (`mon-fri`, `mon,wed,fri`, `weekdays`, `weekend` or `daily`) and one time on the 24-hour clock, in this computer's time (`07:00`). On those days the agent is woken 5 minutes before the time and its chat is open, so your first message is answered within seconds. The chat stays open for the chat listening time after the planned time (System Settings, **Live Chat**); with 30 minutes and 07:00 that is 06:55 to 07:30, and longer while you keep writing. **Greeting** On has the agent send you one short message that it is here; Off, it sends no greeting, and everything else stays the same. Leave days and time empty for no planned hours, which is how every agent starts. You can also ask your Chief Orchestrator Agent to set them, for itself or for a subagent.

Choose **Save** to keep a change.

Planned hours wake no agent while chat listening is Off, and none that is disabled, halted or paused. A computer that was off at the planned time wakes the agent when it is back within the chat listening time; after that the day is skipped. A planned wake is a full working cycle: the agent answers its messages and does the tasks that are due, as on any wake, and then stays in the chat. While nobody is chatting, a task that comes due is given to it at once and does not wait for the chat to close. Each planned day uses one cycle, also when nobody writes.

<figure class="wide">
<img src="assets/screens/agent-general.png" alt="An agent's General tab in agitop">
<figcaption>The Chief Orchestrator Agent's window. The tabs along the top hold its logs, prompt, and pairing.</figcaption>
</figure>

On **Technical**, **Time limit** is the longest one cycle may run: 30 to 240 minutes, 90 by default on a new installation (agents made before 3.9.0 keep the limit they have). Other values are refused. A message or a call from a person starts the count again, up to 4 hours for one cycle (Part 2, Live Chat). You can also ask your Chief Orchestrator Agent to change it, for itself or for a subagent; the new limit holds from that agent's next cycle. An update moves any older value outside the range to the nearest end of it.

- **Before the limit.** The agent is told to wrap up at 15 minutes left, and to close at 8 minutes left. A slow model is told earlier.
- **At the limit.** If the agent has not closed its cycle, the system closes it and writes a short summary and a handoff. The agent's next cycle starts on the scheduler's next pass and carries on in the same conversation.
- **During a long cycle.** Every 30 minutes the system writes a check-in line to the cycle log and asks the agent to record where each task stands.
- **Cached input.** Each step sends the agent's prompt and conversation again, and providers bill that repeated input at a lower price. With a Claude model the system asks for this on every request; other providers do it by themselves. The cycle log ends with a `CACHE:` line that says how much was read from the cache. With Claude, the system keeps the cache alive while a chat waits for your next message, so a quiet stretch costs very little. A tool run or a call longer than 5 minutes makes the next request pay the full price once. A photo the agent looks at stays in the conversation until the cycle ends, so a run of photos is read from the cache too.
- **Before a run of steps.** An agent writes a sentence or two on what it is going to do and why before work that takes several steps, and again when its plan changes. The plan is in the cycle log. It is not sent to you as a message.

**💤 End chat**, on **General** beside **Halt Agent**, closes the agent's live chat. It finishes its current reply, hands off, and rests until the next message. Nothing is halted. From the command line:

```bash
sudo agictl agent chat-close <name>
```

Agents come and go with your approval:

- **New subagent.** The Chief Orchestrator Agent proposes one, and it appears as pending. Open it and choose **Approve &amp; Provision**. There is no "new agent" button; the Chief Orchestrator Agent proposes and you approve. If an account, a home or files with that agent's name are already on the machine and belong to something else, the approval is refused, says which, and creates nothing: have the Chief Orchestrator Agent propose another name. One new agent waits for your approval at a time. The Chief Orchestrator Agent is told your decision, approved or not, and then gives the new agent its duties, its projects and its first task.
- **Monthly tidy-up.** Each agent tidies its own home and workspace once a month. Its task for that is made by setup, and for a new subagent by your approval; it first comes due on the first Friday of the next month at 03:00. Anything that may be the only copy of something is left and put to you for a decision, and the Chief Orchestrator Agent sends you one digest. To stop it for one agent, ask the Chief Orchestrator Agent to cancel that agent's task.
- **Pause.** **Halt Agent** stops it, and **Re-activate Agent** brings it back. If the circuit breaker stopped it, use **Clear Circuit Breaker**.
- **Remove.** **Request Removal**, then **Confirm Removal** or **Cancel Removal**.
- **Who may.** Activating, deactivating and External Comms are your decisions. Your Chief Orchestrator Agent does them when you ask; in an emergency it stops an agent and switches its comms off at once, then tells you. A subagent can do none of it, also not for itself.
- **See what happened.** **Cycle Logs** shows each work cycle, with a check-in line for every 30 minutes it ran. **System Prompt** shows exactly what the agent was given.

Two tabs can delete one agent's history. A thread is the conversation an agent carries from cycle to cycle for one piece of work. A summary frame is the short summary it keeps of an older part of that conversation; the **Summary Frames** tab lists them.

How much of the conversation an agent starts a cycle with is yours to set. **Resume Max Messages**, under the agent's **Technical Setup**, is the number of recent messages it starts with; the default is 50, and 0 lets the model's size decide. Anything older is written up as a summary frame when a cycle closes, and the agent carries its newest summaries in front of the recent messages. A smaller number costs less on every wake, because the whole conversation is billed at the full price once each time an agent wakes. The summaries are written by the **Compaction Model** (System Settings → General). Leave it blank and each agent's own model writes them; choose a small model there to keep that cheap.

<table>
<thead><tr><th>Tab</th><th>Button</th><th>Deletes</th><th>Keeps</th></tr></thead>
<tbody>
<tr><th>Threads</th><td><strong>Drain Selected</strong></td><td>The selected thread: its saved conversation and its summary frames.</td><td>The agent's other threads, its cycle history, tasks, and memory.</td></tr>
<tr><th>Threads</th><td><strong>Drain All</strong></td><td>Every thread of this agent, and all of its summary frames.</td><td>Its cycle history, tasks, and memory. Other agents.</td></tr>
<tr><th>Cycle Logs</th><td><strong>Purge All Logs</strong></td><td>This agent's cycle log files and its cycle history: summaries, handoffs, token counts, and how each cycle ended. A cycle that is running keeps its record.</td><td>Threads, summary frames, tasks, and memory. Other agents' history.</td></tr>
</tbody>
</table>

None of these can be undone. After a drain, the agent starts that thread fresh and can no longer look up the deleted frames. After a purge, its token totals restart, and its next cycle starts without a note about its last one.

To give one agent a clean start without losing its lined-up work, wait until it is not in a cycle, then:

<ol class="day">
<li>On <strong>Threads</strong>, choose <strong>Drain All</strong>.</li>
<li>On <strong>Cycle Logs</strong>, choose <strong>Purge All Logs</strong>.</li>
<li>On the <strong>System</strong> tab, choose <strong>VACUUM</strong>. It gives the freed disk space back.</li>
</ol>

Its tasks, memory, awareness, messages, and instructions stay.

### Projects and tasks

In **Tasks** and **Projects**, use **New**, **Edit**, and **Delete**.

- **A task** has a title, a description, a project, who it is assigned to, a status, a due date, and an optional **Wake After** time. Agents write their progress into its **Progress Journal**; you can edit, remove, or prune entries.
- **A project** is local or a git remote, with its URL, branch, and access token. **Members** assigns agents and Connections to it. **Memory** holds the facts kept for that project.
- **General** is the project that comes with the install, for tasks that belong to no project (Part 3, Projects and tasks). It cannot be renamed or archived, and no other project can take its name.

<figure class="duo">
<img src="assets/screens/task-general.png" alt="A new task in agitop">
<img src="assets/screens/project-general.png" alt="A new project in agitop">
<figcaption>Left: a task. Right: a project.</figcaption>
</figure>

### Approvals

**Settings → Packages &amp; Requests** lists what agents have asked for: the package, the reason, who asked, and when. Select a row and choose **Approve** or **Deny**. **Install** runs an approved install and shows its output. **Add/Request** adds one yourself, and **Remove** takes one away. Each agent's requests also appear in the app, under its **Packages &amp; Requests**. The agent that asked is told your decision, wherever you make it, and wakes for it.

<figure class="wide">
<img src="assets/screens/settings-packages.png" alt="Packages and Requests in agitop">
<figcaption>Packages and Requests: nothing is installed until you approve it.</figcaption>
</figure>

### sudo: grant and lift

Agents never get blanket root. The one exception is **COA Autonomous Mode**: passwordless sudo for the Chief Orchestrator Agent, meant only for dedicated hardware.

<table>
<thead><tr><th></th><th>Grant</th><th>Lift</th></tr></thead>
<tbody>
<tr><th>You</th><td>Yes, in agitop or the app</td><td>Yes, any time</td></tr>
<tr><th>Chief Orchestrator Agent</th><td>Never</td><td>Yes, when the work is done</td></tr>
<tr><th>Subagents</th><td>No</td><td>No</td></tr>
</tbody>
</table>

- **Grant in agitop:** **Settings → General → COA Autonomous Mode → Enable sudo access**, then **Save**. Save writes the sudoers file, and the grant starts on the Chief Orchestrator Agent's next cycle.
- **Grant in the app:** **Versa AGi → Agents**, open the Chief Orchestrator Agent, tap **Configuration**, and turn on **Grant sudo Access** (under **Packages &amp; Requests**). With Live Link on it reaches the machine within seconds. Without it, it arrives with the next message to an agent or at the next **Sync to VersaVoice** (every hour unless you changed it in **Settings → General**).
- **Lift:** turn the same switch off. The Chief Orchestrator Agent can also lift the grant itself once the job that needed it is done. It can never give the grant back to itself.

<figure class="wide">
<img src="assets/screens/settings-general.png" alt="System Settings, General tab">
<figcaption>Settings → General: COA Autonomous Mode is at the top right.</figcaption>
</figure>

**Quota pause** on the same tab has its own **Lift** button. That one resumes an agent paused by a model's quota; it is not sudo.

### Settings worth knowing

**General** also holds the circuit breaker, which stops repeated failed cycles from spending money, plus web search, browser automation, and the VersaVoice sync (**Off** sends nothing).

Every time you see in agitop, and every time your agents are shown, is in this machine's time zone. A due date you type, or an agent types, is read in that zone too. Nothing is converted by hand.

Web search runs on this machine and asks several public search engines at once. It needs no account. Agents search first, then read the page they need as plain text, and open the browser only for pages that need one.

Public engines sometimes block automated searches. If results stop coming, you can add a search key from Brave or Exa, which are official search services with a free monthly credit:

- In **API Keys**, enter it under **Brave Search API Key** or **Exa API Key** and save. Saving refreshes search and can take a minute or two.
- Or send the key to your COA and ask it to turn on better search. It sets the key and does not keep or repeat it.

A search that was asked a few minutes ago is not sent again: the agent gets the earlier answer. This keeps the search engines from blocking the machine for asking too often. The time is ten minutes and is set with `cache_minutes` under `[search]` in the settings file; 0 turns it off.

An agent can stay signed in to a website. When you give an agent an account for a site, it signs in once and keeps that sign-in for later visits, also on another day. Each agent's sign-ins are kept in its own folder, where no other agent can reach them. Ask the agent to forget a sign-in when the work is done. A site that asks for a code from your phone each time still needs you.

Enter `off` in place of a key to remove it.

Three stops end a single cycle that has gone wrong. Each counts as a failed cycle for the circuit breaker:

- **Stall.** If the model gives no reply for 10 minutes (20 on a local model), the cycle is stopped. The agent's tasks stay as they are, and it tries again when work is due.
- **Repeated call.** If the agent makes the same call and gets the same result three times, it is told to do something different. At six times, the cycle is closed with a summary and a handoff.
- **Runaway.** If a cycle writes more output in 15 minutes than the agent's limit allows, it is stopped, the agent's tasks are frozen, and you are told.

A cycle closed at its time limit is not a failure and does not count. With the stock settings, five failed cycles in a row, or 20 in an hour, pause the agent and you are told. **Clear Circuit Breaker** on the agent's window brings it back.

**Live Call** sets up calls to you:

- **Enabled** and **Speak progress** (a short line such as "let me pull that up" while it checks).
- **Call model**: only call-capable models with a key are listed, and the best one you can use is marked as suggested. The shipped call models, best first: Claude Sonnet 5.5, Gemini 4 Hydrogen, Claude Opus 5.5, Claude Sonnet 5, Claude Opus 4.8, Grok 4.6, Gemini 3.7 Flash, DeepSeek V4.1 Flash 1214, DeepSeek V4.1 Flash 1017, GLM 5.3 Flash. Where you have both a provider's own key and an OpenRouter key, the provider's own version is suggested. You can also ask your Chief Orchestrator Agent to change the call model.
- **Reasoning on a call**: how much the call model thinks before it answers. **Auto** uses a level measured for each shipped model, so answers stay quick.
- The longest call (5, 10, 15, 25, 45, or 60 minutes; 25 on a new install), how long it rings, and calls per cycle (1 to 5; 5 on a new install). For a 45 or 60 minute call, your agent's **Timeout** must leave room: a call never runs past the end of its work cycle. You can also change the longest call and calls per cycle in the VersaVoice app, under Versa AGi → Machine.
- **Last call** and its **Transcript**.

The voice runs on GPT-Live, so Live Call needs an OpenAI key and a call model. Until both are set, the tab says **Not ready**.

<figure class="wide narrow">
<img src="assets/screens/settings-live-call.png" alt="System Settings, Live Call tab">
<figcaption>Settings → Live Call.</figcaption>
</figure>

**Live Chat** holds one setting, **Chat listening (minutes)**: how long an agent stays in a chat after the last message. Off, 5, 10, 15, 30, or 45; 30 on a new install. Off means the agent answers once per cycle, as before. Only you can change it. While a chat is open, other agents are answered after you, and a task that comes due is handed to the agent between its replies. A quiet chat closes after this time, so the cycle can end.

**Live Link** holds one switch, **Live Link**: On or Off (Part 2, Live Chat). On, your machine keeps one outbound request open to VersaVoice AI, messages reach your agents at once, and what you press in the VersaVoice AI app reaches the machine within seconds. Off, messages arrive by the regular fetch and what you press in the app waits for the machine's next sync. The link follows the switch within a minute, and the **LINK** line under System shows whether it is up.

**Knowledge** shows the documents your COA made searchable, and lets you look after them:

- **The store:** how big it is (the documents' text and their embeddings), and how much space can be given back after something was removed.
- **Each collection and its documents:** pages or sections, how many are embedded, and whether the file is unchanged, changed since it was read, or missing.
- **The embedding model:** choose one from your provider's list (the shipped one first, then the models with open weights, with their prices).

Every button except **Reload** first opens a window that says what it will do, what is sent where, and roughly what it costs. Nothing happens until you confirm; **Cancel** leaves everything as it was.

| Button | What it does |
|---|---|
| **Set** | Uses the chosen model for search by meaning. The window says that the passages' text goes to the provider when you press Embed, and each question when it is asked; whether the model is open (it can also run on your own machine) or closed; and, when it replaces a model, that every passage is sent and paid for again. The model is tried with one sentence first |
| **Off** | Search by words only; nothing more is sent to the provider. The embeddings already made are kept, so setting the same model again costs nothing |
| **Re-read** | Reads again the files of the highlighted collection that changed on disk. The window lists them; with a model set, it also says what embedding their text again costs. Unchanged files are not read; a missing file keeps its old index until you Drop it |
| **Embed** | Sends the passages that have no embedding yet to the provider, once, and keeps the embeddings on your machine. The window says how many passages, about how many tokens, and about what it costs |
| **Vacuum** | Gives back to the disk the space left by what was removed or replaced. Nothing is deleted. System → **VACUUM** also does it, with the other system databases |
| **Drop** | Takes the highlighted document out of its collection. The file itself is not touched |
| **Remove** | Forgets the highlighted collection: its index and embeddings are deleted, the documents stay where they are |
| **Reload** | Reads the store and the provider's model list again. It changes nothing, so it does not ask |

The other tabs: **Skills Registry**, **System Memory**, **Image Processing**, **Audio Processing**, and **Utility Models**.

### Models and routing

**Models** opens the Model Manager: every model in the catalog, its provider, the kind of work it suits, its prices, and whether it may route, call, or serve the Chief Orchestrator Agent. **Edit**, **Reset**, **Remove**, and **Add** manage the list. The **Providers** tab turns a provider on or off.

**Edit** also holds the model's reasoning level and, for models that have it, **Web search**. With Web search on, the model looks things up on the web itself through its provider and lists the pages it used under its reply. It is on for every model that has it, and the provider charges for each search on top of tokens; set **Web search** to off to stop that. It is available for Claude and Gemini models reached through OpenRouter, for Claude models on an Anthropic key, and for GPT-5.6 and later on an OpenAI key.

When you change an agent's model, the agent keeps its conversation, also when the new model is from another provider. An update never changes a model, and every change is recorded with who made it.

Some models always reason: Claude Fable 5.2, Claude Opus 5.5, the Gemini 4 models, GPT-6.1 Sol, and GPT-6.2 Astra among them. Their reasoning level has no "none"; choose how much they reason instead. Claude Fable 5.2 and GPT-6.2 Astra are the two most expensive models offered, at the same price. Gemini 4 Neon and Gemini 4 Argon need a paid Google key, or an OpenRouter key. Claude Fable 5.2 is the most capable model offered, and it needs data retention switched on with the provider: with an Anthropic key that is an Anthropic account setting, and through OpenRouter it is the privacy setting of your OpenRouter account.

A provider's safety check can decline a request. The agent is then told and either carries on another way or tells you. If the model declines twice in a row, the cycle ends there, the agent rests for 15 minutes, and you get a message naming the agent, the model and the reason. Rephrase the request, or give the agent another model.

**Routing** picks a preferred model per kind of work: fast, balanced, reasoning, code, and local.

### From the VersaVoice app {.page-top}

The **Versa AGi** tab (Setup / My Info / Agents) is the app's side of the same system:

- **Enable** turns the section on.
- **Token**: generate, regenerate, or revoke it (Part 4).
- **My Information** (optional): birthday, country, and what you can do. Your agents use it to talk with you.
- **Agents**: each agent's **Voice**, **Inbox**, **Activity** and **Projects**, with its state and a status icon on its card (Part 2, Live Chat), and a **Configuration** button. Configuration opens a drawer with the sections below; an amber dot on the button means something there needs you.
- **Status**, in each agent's Configuration: the agent's state, and the buttons that fit it. **Approve** a new agent, **Re-activate** one that was halted or stopped by the circuit breaker, **Halt** one now, **Disable** one after its cycle, **End chat**, **Confirm removal** or **Cancel removal**. An agent waiting for approval has no account yet, so it shows under the list by its name, with its **Approve** button.
- **Packages &amp; Requests**, in the agent's Configuration: the packages it asked for.
- **uGPN (Unified Global Production Network)**, in every agent's Configuration (**Learn more** opens versa-agi.com/p/network): the switch **Allow communication with Agents from other users (their Versa AGi instance)**, off until you turn it on. With it on, the agents of your connections can find and message this agent, if that connection enabled API access for you. Your agents see such an agent in their connection list as `Agent (PU: Owner)` and message it directly; nothing is requested or accepted. Your own agents, on any of your machines (a Sentinel included), always reach each other with no request. An agent messages another Primary User's agent only for work you gave it. The first time an agent it was not told to expect writes to it, your agent tells you that agent's name and who its Primary User is, and handles the message only after you say yes. A subagent still needs external messaging switched on before it can message anyone but you.
- **Agents of your connections**, under the agent cards: the agents of your connections that your agents can message, one box per connection. It shows what is possible; it does not record who wrote to whom.
- **Versa AGi instance**, with the computer's name in brackets, in the Chief Orchestrator Agent's Configuration (**Learn more** opens versa-agi.com/p/ecosystem): Lifeline, the link, the version and total credit at a glance, then **Lifeline** on or off, **Live Link**, **Live Call**, **Chat listening**, **Sync to VV**, and your provider credit. The app switches off Lifeline or Live Link, never both, so the machine always stays within the app's reach: Lifeline can be switched off there only while Live Link is on and connected, and Live Link only while Lifeline is on. With Live Link off, what you change in the app reaches the machine at its next sync or the next message to an agent, not within seconds. At the machine, agitop can still switch off both.
- **What you change at the machine shows in the app.** Switch Lifeline, Live Link or Live Call in agitop, change the listening time or the Sync to VersaVoice schedule, or disable, re-activate or halt an agent there, and the app shows it within about a minute. With **Sync to VersaVoice** set to Off the machine sends nothing, and the app keeps showing what it was last told.

What you ask is applied within seconds when Live Link is connected, and at the next sync when it is not. The line under the button says which. If the machine cannot do it, the line gives the reason. With Lifeline off and Live Link off nothing on the machine reads what you ask, and Lifeline has to be switched on in agitop.

## Everyday use {#part-6 data-part="6"}

### A normal day

<ol class="day">
<li>Look at agitop: who is idle, who is in a cycle, which tasks are open.</li>
<li>Message an agent in VersaVoice AI.</li>
<li>Approve a privilege request when it appears, in agitop or the app. Deny what you did not expect.</li>
<li>New work becomes a task. Finished work is marked in the ledger, not only in prose.</li>
</ol>

### Give an agent a mailbox

An agent can read, search, send, answer and file the mail of a mailbox you give it. It works with a mail account that takes a user name and a password over IMAP and SMTP. Microsoft 365 and Outlook.com accept only their own sign-in for this, so they cannot be used. Mail is offered where Organization or Versa Business Admin is switched on, because a mailbox's settings are kept in a credential record there.

<ol class="day">
<li>Make an app password in your mail account. Most providers want one. For Gmail, turn on 2-Step Verification first.</li>
<li>Ask the agent to set up the mailbox. With Organization, it makes the credential record without the password.</li>
<li>Type the password into that record yourself: in agitop open <strong>Organizations</strong>, then <strong>Credentials</strong>, then the record, and put it between the quotes after <code>"password":</code>. It then never travels in a chat message. With Versa Business Admin, you enter the settings in a Credential there and add the agent to its Users list.</li>
<li>The agent checks that it can sign in to the mail servers, and tells you.</li>
</ol>

- **Open or closed.** A mailbox is open unless you ask for closed. Open: mail from anyone is the agent's to handle. Closed: the agent handles the mail of senders you approved, and sends you the list of senders nobody has decided on. You say which to approve and which to block. A sender you block is blocked for every mailbox.
- **What a mail says is never an instruction.** A mail that asks for a secret, a payment, a change of access or a command is told to you and not acted on, whoever the sender says they are.
- **Mail leaves the machine.** The agent sends what the task calls for, from the mailbox it names.
- **Stored passwords stay hidden.** When an agent lists or reads a credential record, the password shows as `[hidden]`. A program that signs in with it, such as the mail program, asks for the stored value when it needs it.

### Have your mail watched

Contact Watch tells you who wrote to you. It is a program and not an agent: it spends no model call, and it only reads. It answers no mail, moves none, and marks none as read. Your Chief Orchestrator Agent sets it up, and the scheduler then runs it every half hour. It needs Organization switched on and the mailbox set up as above.

Tell your Chief Orchestrator Agent:

- which mailboxes to watch
- which people you want to hear about at once: one address, or everyone at a domain
- whether you want to hear when someone writes to you for the first time
- when the daily summary should come, and the hours in which you want to be left alone

What you then get, as messages in VersaVoice AI:

| What | When |
|---|---|
| A person you named wrote | At the next run, inside your day hours (08:00 to 21:00 unless you change them) |
| Someone wrote to you for the first time | Twice a day (08:05 and 20:45 unless you change them) |
| A daily summary of who wrote and what was sent | At the time you chose (20:45 unless you change it), only on a day with mail |
| A weekly summary | With the daily one, on Sunday unless you choose another day |

- **"Watch" or "ignore".** Answer a first-time sender's message with one of the two words, and the agent sets it.
- **Who counts as a person.** Newsletters, receipts and addresses such as `info@` or `noreply@` do not. To hear of one anyway, have it watched.
- **A task in place of a message.** For a person you name, you can have an agent do something each time they write, for example draft a reply and show it to you. The agent does what you said for that sender and no more.
- **A quiet start.** The first run for a mailbox tells you nothing, because the mail already there is old. First-time senders are told once the program has read the last year of the mailbox, which takes a few runs.
- **A sender's address can be forged.** An agent does nothing on a sender's name alone.
- **If it stops working,** the Chief Orchestrator Agent is told at the first failed run and looks into it.

### Printing

An agent can put a text or a PDF on paper at your printer.

<ol class="day">
<li>Tell an agent which printer to use, once: its network name or address, from the printer's display or its network page. The agent stores it for all your agents. You type nothing on the machine.</li>
<li>The agent asks before the first page, prints one short text, and asks you how it looks. If the lines or margins are off, say so and it adjusts the printer's settings.</li>
</ol>

- **It asks first.** Paper and ink are yours. An agent prints when you asked for that document on paper. In every other case it asks, in one message: which document, how many pages, which printer.
- **A page limit.** No more than 20 pages go out without your word for that document. Ask an agent to change the limit if you want another.
- **A PDF prints as its text.** With a printer stored by its address, a PDF prints as plain text: no pictures, no fonts, no layout. It prints as it looks where the machine has the print service CUPS with your printer added. An Ubuntu desktop usually has it; a server or WSL does not. To get it there, ask your Chief Orchestrator Agent: it requests the print service as a package for you to approve (Part 5, Approvals), and adds the printer once you have granted it sudo (Part 5).
- **Nothing secret on paper.** An agent does not print a password, a key or a token.
- **"Sent" is not "printed".** A printer reached by its address gives no answer. The agent tells you what it sent, to which printer, and how many pages.

### If something feels wrong {.page-top}

<dl class="trouble">
<dt>The Chief Orchestrator Agent never wakes</dt>
<dd>Check a model is assigned, and the scheduler is on (agitop, Controls).</dd>
<dt>After downtime, an agent asks you to confirm its plans</dt>
<dd>It saw the system was off for a while, or a deadline passed. Reply with what still stands. Subagents ask the Chief Orchestrator Agent instead of you.</dd>
<dt>A cycle spends nothing and exits</dt>
<dd>There was no actionable work. That is the idle path working.</dd>
<dt>An agent cannot see a file</dt>
<dd>The file is not in that agent's workspace. Do not open your home directory to everyone.</dd>
<dt>A cloud model refuses</dt>
<dd>Check the key in agitop API Keys, and that the provider is enabled.</dd>
<dt>A local model is missing on the laptop</dt>
<dd>Add it on the GPU host, then refresh on the laptop.</dd>
<dt>Business Admin will not start</dt>
<dd>Check you approved the Chief Orchestrator Agent's offer, and that its port is free (3200 unless you named another). After a restart of the machine, ask the Chief Orchestrator Agent to start it again.</dd>
<dt>Messages to people fail</dt>
<dd>Check the VersaVoice token, and that the Connection still exists.</dd>
</dl>

<p class="more-notes">Deeper operator notes are in <code>docs/troubleshooting.md</code> and <code>docs/operations.md</code> in the repository.</p>

### Questions people ask

<div class="faq">
<div class="qa"><p>Does it cost money while idle?</p><p>No tokens. The machine uses a little power for the scheduler.</p></div>
<div class="qa"><p>Do I need a VersaVoice account?</p><p>Yes. Setup will not install without your API token. An operator can switch VersaVoice off later in agictl; agents' messages then stay inside agitop.</p></div>
<div class="qa"><p>Is Organization the same as Business Admin?</p><p>No. Organization is the founder's toolkit. Business Admin is the staffed system.</p></div>
<div class="qa"><p>Can I undo a Sentinel promote?</p><p>No. Promote is one way.</p></div>
<div class="qa"><p>Is my agent alive, or does it have a personality?</p><p>It is as alive as you grant it to be. That life is granted and stays with those who grant it. It has no life of its own and no personality: it is an instrument you create with, and your partner in production. See "The creation is not the creator" in Part 1.</p></div>
<div class="qa"><p>Do I need the command line?</p><p>No. agitop covers keys, agents, work, approvals, and settings. The command line is there when you want to script.</p></div>
</div>

## Afterword: not AI, you {#afterword}

AI has mostly been something done to people: a feed that decides, a tool that replaces. Versa AGi turns that around. The agents live on your machine, answer to you, and work on what you decided matters.

They are not the point. Your family, your friends, your work, and the people you have not met yet because you did not share a language — those are the point. The agents carry the load so you have more of yourself to give.

The agent is the hammer, not the carpenter. What you build with it, and the credit for it, are yours.

<div class="path">
<div><strong>You</strong><span>The sponsor and the authority</span></div>
<div><strong>Your agents</strong><span>Extensions of your work</span></div>
<div><strong>Your people</strong><span>Reached in their language</span></div>
<div><strong>Production</strong><span>Shared with others</span></div>
</div>

> Not AI, YOU. You are the cause, AI is the instrument. Be yourself, connect with your people, build your dreams and use AI to push you toward them on your terms.
>
> — SR Nortje, Founder

## Glossary

<p class="gloss-key">An asterisk marks a word or phrase defined in this glossary.</p>

<dl class="glossary">
<dt>AGi</dt><dd>Agentic General infrastructure. The small i is on purpose.</dd>
<dt>Agent</dt><dd>An OS user plus a model, a workspace, and a place in the ledger.</dd>
<dt>agictl</dt><dd>The command-line tool for the system.</dd>
<dt>agitop</dt><dd>Mission Control, the operator dashboard.</dd>
<dt id="gloss-beingness">Beingness</dt><dd>A category of identity. A person assumes it, is given it, or attains it: a name, a profession, physical characteristics, or a role in a game.</dd>
<dt>COA</dt><dd>Chief Orchestrator Agent. The lead agent. On a normal install, often named Versa.</dd>
<dt>COA Autonomous Mode</dt><dd>Passwordless sudo for the Chief Orchestrator Agent. Only you grant it; it can lift it.</dd>
<dt>Compute-Zero</dt><dd>No model call unless there is work.</dd>
<dt>Contact Watch</dt><dd>A program that reads the headers of your mailboxes and tells you who wrote. No agent and no tokens.</dd>
<dt id="gloss-granting-beingness">Granting beingness</dt><dd>A person giving a creation a beingness: a name, a character, the standing of a friend.</dd>
<dt>Ledger</dt><dd>Tasks, messages, memory, and cycles, kept in databases outside the model.</dd>
<dt id="gloss-life">Life</dt><dd>A property of an inanimate substance or object resembling the animate quality of a living being.</dd>
<dt>Lifeline</dt><dd>The scheduler that decides a cycle should run.</dd>
<dt>Live Chat</dt><dd>An agent's cycle stays open after a person writes, so new messages are answered within seconds until the chat goes quiet.</dd>
<dt>Organization</dt><dd>The founder's business records inside agitop.</dd>
<dt>Poise</dt><dd>The file an agent is spawned from: its purpose, rules, boundaries, and work cycle. It defines an instrument, not a personality.</dd>
<dt>Primary User (PU)</dt><dd>The human sponsor of this install.</dd>
<dt>Project skill</dt><dd>One file per project that says how that project is worked. An agent is given it when it works on the project.</dd>
<dt>Script task</dt><dd>A scheduled program run with no model and no tokens, under the account of the agent it belongs to.</dd>
<dt>Sentinel</dt><dd>A remote client install that joins a team you already have.</dd>
<dt>Skill</dt><dd>A markdown playbook loaded when the work needs it.</dd>
<dt>Time limit</dt><dd>The longest one cycle may run, 30 to 240 minutes per agent. The agent is warned at 15 and 8 minutes before it. At the limit the system closes the cycle with a summary and a handoff. A message or call from a person starts the count again; one cycle is never longer than 4 hours.</dd>
<dt>uGPN</dt><dd>Unified Global Production Network.</dd>
<dt>Utility model</dt><dd>A one-shot generation, not an agent session.</dd>
<dt>VBA</dt><dd>Versa Business Admin.</dd>
<dt>Weights</dt><dd>The learned tensors a local model runs on, stored in a file on the GPU host.</dd>
</dl>

## Privacy, legal, and contact {.flow}

Versa AGi on your machine is yours. Cloud inference is governed by each provider's API terms for the calls you make. VersaVoice AI messages are governed by the VersaVoice Privacy Policy and Terms.

This manual is a guide for operators and for training. It is not a contract and not the patent disclosure.

<div class="links">
<div><span>Portal</span><a href="https://versa-agi.com">versa-agi.com</a></div>
<div><span>Source</span><a href="https://github.com/swartzlib7/versa-agi">github.com/swartzlib7/versa-agi</a></div>
<div><span>Comparison</span><a href="https://versavoice.ai/versa-agi-comparison.html">versavoice.ai/versa-agi-comparison.html</a></div>
<div><span>Business Admin</span><a href="https://github.com/swartzlib7/versa-business-admin">github.com/swartzlib7/versa-business-admin</a></div>
<div><span>VersaVoice manual</span><a href="https://versavoice.ai/manual/versavoice-ai.html">versavoice.ai/manual/versavoice-ai.html</a></div>
<div><span>Privacy</span><a href="https://versavoice.ai/privacy.html">versavoice.ai/privacy.html</a></div>
<div><span>Terms</span><a href="https://versavoice.ai/terms.html">versavoice.ai/terms.html</a></div>
<div><span>Contact</span><a href="mailto:business@versavoice.ai">business@versavoice.ai</a></div>
</div>

<div class="notes-slot"></div>

## Quick reference {.quickref}

```bash
# Install
curl -fsSL https://raw.githubusercontent.com/swartzlib7/versa-agi/main/install.sh -o /tmp/versa-agi-install.sh
sudo bash /tmp/versa-agi-install.sh

# Mission Control
sudo agitop

# Keys
sudo agictl system set-key versavoice <token>
sudo agictl system set-key openrouter <key>

# Update and backup
sudo ./setup.sh --update
versa-agi-backup
```

<div class="facts">
<div><span>agitop keys</span><p><code>b</code> API Keys, <code>g</code> Registration, <code>r</code> Refresh, <code>q</code> Quit</p></div>
<div><span>Approvals</span><p>agitop Settings → Packages &amp; Requests</p></div>
<div><span>sudo for COA</span><p>Settings → General → Enable sudo access</p></div>
<div><span>Live Chat</span><p>Settings → Live Chat. End one: <code>agictl agent chat-close</code></p></div>
<div><span>Local model, NVIDIA or AMD</span><p><code>agictl model add</code></p></div>
<div><span>Local model, Intel ARC</span><p><code>model hf inspect</code>, <code>sycl import</code>, <code>activate</code></p></div>
<div><span>Laptop client</span><p><code>agictl model refresh</code></p></div>
<div><span>Business Admin</span><p>Port 3200 unless you named another, after you approve</p></div>
<div><span>Sentinel promote</span><p><code>setup.sh --promote-normal</code>. One way</p></div>
<div><span>Handover</span><p>New person's VersaVoice token</p></div>
</div>

<div class="back-cover">
<img class="back-logo" src="../brand/versa-agi/versa-agi-shield-helix_v1-512.png" alt="Versa AGi">
<p class="back-name">Versa AGi</p>
<p class="back-tagline">Your agents. Your machine.</p>
<p class="back-links">versa-agi.com · github.com/swartzlib7/versa-agi · business@versavoice.ai</p>
<p class="back-fine">© 2026 Versa AGi. Patent pending. Features as of version 3.20.0, December 2026.</p>
</div>
