# Credentials

Keys can be rotated after install without a full re-provision. The everyday surface is agitop **API Keys**. First-login COA Setup uses the same modal with one primary button (**Set COA model**) that saves typed keys then assigns the model — see [Models](models.md).

## CLI

```bash
sudo agictl system set-key gemini <new-api-key>
sudo agictl system set-key versavoice <new-token>
sudo agictl system set-key xai <new-api-key>
sudo agictl system set-key openai <new-api-key>
sudo agictl system set-key anthropic <new-api-key>
sudo agictl system set-key openrouter <new-api-key>
sudo agictl system set-key huggingface <new-token>     # or: off
```

`set-key` enables the provider in `[providers_site]`, migrates, and live-imports shipped catalog keys still missing for that provider.

### Keeping a key out of the machine's records

`sudo` records every command line it runs, so a key typed as above stays in the machine's journal, where anyone who can read the journal can read it. To keep it out, send the key on standard input with `--stdin`:

```bash
read -rs KEY && printf '%s\n' "$KEY" | sudo agictl system set-key openrouter --stdin; unset KEY
```

`read -rs` takes the key without showing it and without putting it in your shell history. agitop **API Keys** and the Versa AGi installer send keys this way.

An agent's own calls are recorded the same way, because every `agictl` call of an agent goes through `sudo`. An agent's tool hands every command to `agictl` on standard input, so nothing it runs is in a command line. The commands that take a secret have a standard-input form for a person or a script as well:

| What is stored | Command | Standard-input form |
|---|---|---|
| A search key (Brave, Exa), by the lead agent | `agictl search set-key <service>` | `--stdin` |
| A project's access token | `agictl project update <project_id>` | `--access-token-stdin` |
| An Organization credential record (below) | `agictl organization credential add`, `agictl organization credential update <id>` | `--configuration-stdin` |
| An agent's sign-in to Versa Business Admin (below) | `agictl system set-key business_admin --email <address>` | `--stdin`. A password given as an argument is refused |

```bash
read -rs TOKEN && printf '%s\n' "$TOKEN" | sudo agictl project update 4 --access-token-stdin; unset TOKEN
```

### The Hugging Face token

Local models that Hugging Face gates (you accept a license on the model's page first) download only with a token of your account. Setup asks for one when it installs local models on an Intel card. To set, change or remove it later, use **Hugging Face Token** in agitop **API Keys**, or:

```bash
read -rs KEY && printf '%s\n' "$KEY" | sudo agictl system set-key huggingface --stdin; unset KEY
sudo agictl system set-key huggingface off        # remove it
```

The token is checked with Hugging Face before it is saved: a token Hugging Face refuses changes nothing, and when Hugging Face cannot be reached the token is saved and the answer says it was not checked. Every download uses the saved token from then on. `off` also signs the Hugging Face tool out, so a removed token is not used through the sign-in setup made.

Re-running `setup.sh` after editing `setup.ini` also rotates credentials.

## Who can read the keys

`/etc/versa-agi/setup.ini`, each agent's config file and each agent's `.env` file hold the keys and your VersaVoice API token. They are readable by the system account (`watchdog`) only: no agent account can open them, the lead agent's included. To read or edit `setup.ini` yourself, use `sudo` (`sudoedit /etc/versa-agi/setup.ini`) or agitop.

For each cycle an agent's process is given a copy of the settings with every key and token blanked, and the provider keys it needs in its environment. When an agent asks `agictl` for its own configuration (`agictl system config get`), every key and token is shown as `[hidden]`; `agictl` uses them on the agent's behalf. See [Security](security.md).

## Passwords of other systems (Organization credentials)

A password your agents use for another system, such as a mailbox, is kept in a credential record of Organization (agitop → **Organizations** → **Credentials**), or in a Credential of Versa Business Admin where you keep your records there.

| Who | What they do |
|---|---|
| You | Type the password into the record yourself in agitop, in its settings between the quotes after `"password":`. It then never travels in a chat message |
| An agent | Makes the record without the password, or stores the whole settings through its tool, which hands them over on standard input |
| An agent that lists or reads a record | Sees `[hidden]` in place of every password, token and key in it (`agictl organization credential list`, `get <id>`) |
| A program that signs in with the record | Asks for the stored values with `agictl organization credential get <id> --secret`. The email library does this |

- Any agent on the machine can use any credential record: Organization keeps no list of who may use which record. Put in a record only what every agent of this machine may use.
- A mailbox's record holds its address, the IMAP and SMTP servers and the password. What Versa AGi keeps beside it, in the shared project (`AGi-Tools/email_access/`), is which record each mailbox uses and the lists of approved and blocked senders. No password is in those files.
- Contact Watch reads a mailbox's settings from its Organization credential record only. Its own settings and state hold no secret and no reference to one.

## An agent's sign-in to Versa Business Admin

Where Versa Business Admin is installed, each agent works with it under its own account there. A script the agent runs with `agictl execute`, and the script of a script task that belongs to the agent, is given three values in its environment:

| Value | What it is | Stored by | Kept in |
|---|---|---|---|
| `VBA_URL` | The address of your Business Admin install | The lead agent: `agictl system config set-ini business_admin url http://127.0.0.1:3200` | `setup.ini` `[business_admin] url` |
| `VBA_EMAIL`, `VBA_PASSWORD` | The agent's own Business Admin account | The agent, for itself. The lead agent can store a subagent's (`--agent <name>`) | That agent's key file under `/etc/versa-agi/`, readable by the system account only |

- The password is one line on standard input and never an argument: `agictl system set-key business_admin --email <address> --stdin`. Given as an argument it is refused. An agent stores it through its tool, which hands it over on standard input.
- Each agent gets only its own account. No command shows a stored password, and a new subagent does not start with the lead agent's sign-in.
- The script of a script task gets the values of the agent the task belongs to, the same way.
- `agictl system set-key business_admin off` removes an agent's sign-in.
- To store one yourself for an agent (invented values shown):

```bash
read -rs PW && printf '%s\n' "$PW" | sudo agictl system set-key business_admin --agent web-dev --email web-dev@example.com --stdin; unset PW
```

The pages Business Admin ships for agents, which say how a script signs in, are complete from Business Admin 1.0.56. Upgrade an older install to that version before you update Versa AGi, or with the same update.

## Google (Gemini / Vertex)

Google’s API key sits with every other provider key in `setup.ini` `[third_party] google_api_key`. Vertex details (`auth_method`, `project`, `location`, `service_account_key`) live in `[gcp]`.

| Method | INI | Env | Best for |
|--------|-----|-----|----------|
| Gemini API key | `[gcp] auth_method=api_key` + `[third_party] google_api_key` | `GEMINI_API_KEY` (`coa.env`) | Typical |
| Vertex service account | `[gcp] auth_method=vertex` + service account path | `GOOGLE_APPLICATION_CREDENTIALS` | Headless |
| Vertex ADC | `[gcp] auth_method=vertex` | gcloud credentials | Dev |

Setup can write the Vertex settings, but the agent harness does not use them yet: its Google client signs in with `GEMINI_API_KEY` only.

## Other cloud providers

xAI, OpenAI, Anthropic, and OpenRouter keys live in `provider_keys.env` (and the matching `setup.ini` `[third_party] {slug}_api_key`). Membership is **not** a `{slug}_models` CSV — that list is gone. Catalog membership is [shipped / Import](models.md).

Those files are the store for the provider keys.

## Web search

Search needs no key. Two optional keys add official search APIs inside the local SearXNG, for when the public search pages block it.

| `setup.ini` `[search]` | Service | Effect |
|---|---|---|
| `brave_api_key` | Brave Search API | Adds Brave's API. Brave's public page is no longer read |
| `exa_api_key` | Exa | Adds Exa's API |
| `contact_url` | — (not a key) | A URL or `mailto:` address sent to Wikipedia and Wikidata, which ask every client to say who it is. Blank leaves those two off |

Each service has a free monthly credit; its pricing page says what happens after that.

Setup does not ask for these keys. Set one in any of three ways:

| Who | How |
|---|---|
| You, in the dashboard | agitop → **API Keys** → **Brave Search API Key** or **Exa API Key** → **Save Changes** |
| You, on the command line | `sudo agictl system set-key brave_search <key>` · `sudo agictl system set-key exa <key>` |
| COA | Send COA the key and ask it to turn on better search. It runs `agictl search set-key` and does not keep or repeat the key |

- Saving a key refreshes SearXNG. It can take a minute or two.
- To remove a key, enter `off` in its place.
- `agictl search status` shows whether each key is set (never the key) and which engines answer a test search.
- `contact_url` is edited in `setup.ini`, then `sudo versa-agi-update`.

The keys are kept in `setup.ini` `[search]` and written to `/etc/searxng/settings.yml`.

## Related

- [Models](models.md)
- [Troubleshooting](troubleshooting.md)
