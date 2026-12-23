# Models

Operator page for catalog layers, first-login COA assign, and Import. Local add/activate is summarized here; the owner's chapter on local models is in the [Versa AGi Manual](manual/versa-agi-manual.md), Part 4, "Local models".

## First login (follow this order)

1. Open **agitop** (`sudo agitop`). First login opens **COA Setup**. Pick a Recommended model and press **Set COA model** (that button also saves any typed keys).
2. Wait for the first pulse (CRON) or run `sudo /home/watchdog/core-infra/lifeline.sh --force`.

Setup connects the Chief agent to you in VersaVoice AI, so there is no connection request to accept before its welcome message. If setup ends with a tip that the Chief agent is waiting for you to accept its request, accept it in the app first.

Until a catalog model is assigned, COA is held (`invalid_config`, empty model). It stays protected; Lifeline does not spawn or auto-freeze overdue work. Clearing the COA model re-applies the hold.

Stock system default (`[system] model=` / `VERSA_DEFAULT_MODEL`) is **blank** until this assign. There is no `coa_approved_models` list.

## Which model an agent runs on

| Question | Answer |
|---|---|
| Which model does an agent use? | Its own, set with `agictl agent set-model` or in agitop's agent settings. An agent with no model of its own uses the **system default** |
| Where is the system default? | `[system] model=` in `/etc/versa-agi/setup.ini`. Setup writes it to `/etc/versa-agi/paths.env` as `VERSA_DEFAULT_MODEL` |
| What sets it? | A fresh install with a provider key, **Set COA model** at first login, or you, by editing `setup.ini` and running `setup.sh --update` |
| Does an update change a model? | No. An update assigns no model to any agent, and from 3.15.0 it keeps the default model the machine is using. The Versa AGi Installer and Runner up to 1.2.2 was the exception: it assigned the COA model saved in the installer at the end of every update. From 1.2.3 it does that only when you chose another model there |
| When does COA Setup open again? | Only when the COA has no model, or its model cannot run: it is no longer in the catalog, or no key is saved for its provider. The window says which. From 3.15.0 it has no model chosen in advance, and **Remind later** keeps the COA's model |
| Who changed a model? | From 3.15.0 every change leaves a line: `grep '\[MODEL\]' /var/log/versa-agi-lifeline.log` (or `journalctl -t versa-agi`). It names the agent, the old and the new model, who did it and through what |

## Catalog layers

| Layer | Where | On `--update` |
|-------|-------|----------------|
| **Shipped selection** | `models.ini` `[shipped_models]` | Replaced. Ordered offerings (label + per-provider catalog keys). Not a COA list. |
| **System presets** | `[provider_library]`, `[catalog_library]`, `[model_params]` | Replaced. |
| **Generated live** | `[providers]`, `[catalog]` | Rebuilt by migrate. Do not edit as source. |
| **Site overlays** | `[providers_site]`, `[catalog_selected]`, `[catalog_custom]`, sparse overrides, `[catalog_removed]` | Preserved. |

Remote class is **`cloud`**. Google is an ordinary provider. Extra / utility remotes live in `MODEL_DRIVERS` only until the site Imports them.

## Shipped vs Import vs COA flag

- **Shipped / first-login picker** = `[shipped_models]` ∩ live catalog ∩ catalog `coa` for the keyed provider. Empty catalog → empty picker.
- **Known Import** (a library key) adds the key to `[catalog_selected]` only.
- **Unknown Import** writes a full `[catalog_custom]` row.
- Neither Import path writes generic `[model_params_custom]`.
- **COA eligibility** is the live catalog `coa` flag only.

Current shipped offerings (picker order): Opus 5.5, Sonnet 5.5, Grok 4.7, Grok 4.6, Gemini 4 Carbon, Gemini 3.7 Flash, GPT-6.1 Sol, GPT-6 Sol, GPT-5.6 Terra, Opus 4.8, Sonnet 5, Fable 5.2, Gemini 4 Hydrogen, GPT-5.6 Sol, GLM 5.3 Flash, DeepSeek V4Flash0731, DeepSeek V4.1 Flash 1017, DeepSeek V4.1 Flash 1214, GPT-5.6 Luna, Gemini 4 Neon, Gemini 4 Argon, GPT-6.2 Astra. COA Setup suggests the first offering the chosen provider has: Opus 5.5 for Anthropic and for OpenRouter, Grok 4.7 for xAI, Gemini 4 Carbon for Google, GPT-6.1 Sol for OpenAI. Dual-provider offerings import both keys when both providers are enabled. Grok 4.6 and Grok 4.7 default to high reasoning (`low` / `medium` / `high` / `xhigh`) and image ingest is ◆ on both native xAI and OpenRouter keys.

**GLM 5.3 Flash** (`z-ai/glm-5.3-flash`, OpenRouter) is native multimodal: image and video ingest (◆). Reasoning cannot be turned off — stock default is `max` (`low` / `high` / `max`). Use `agictl_view_image` / `agictl_view_video` (mp4, mkv, mov, 200 MB max).

**DeepSeek V4.1 Flash 1017** (`deepseek/deepseek-v4.1-flash-1017`, OpenRouter) takes images (◆). Reasoning can be turned off; stock default is `high` (`none` / `low` / `high` / `max`). DeepSeek V4 Flash 0731 stays on the list.

**DeepSeek V4.1 Flash 1214** (`deepseek/deepseek-v4.1-flash-1214`, OpenRouter) is the December 14 update of the same model, with the same settings: it takes images (◆), reasoning can be turned off, and the stock default is `high` (`none` / `low` / `high` / `max`). 1017 stays on the list. Through OpenRouter this model is served by many providers at different prices; the price OpenRouter lists is the lowest of them.

**Gemini 3.7 Flash** is two catalog offerings. Image ingest is ◆ on both. Video ingest is ◆ on native Google (`gemini-3.7-flash`, inline ~20 MB) and on OpenRouter (`google/gemini-3.7-flash`, same `video_url` path as GLM, 200 MB VIEW gate). Declared audio input stays ◇. Use `agictl_view_image` / `agictl_view_video`.

**Claude Opus 5.5, Claude Sonnet 5.5, Claude Sonnet 5, Claude Fable 5.2, Gemini 4 Hydrogen, Gemini 4 Carbon, Gemini 4 Neon and Gemini 4 Argon** are each two catalog offerings: the provider's own API and OpenRouter. Image ingest is ◆ on all sixteen keys. Audio and video on the Gemini 4 models stay ◇.

| Model | Own API key | OpenRouter key | Reasoning levels (stock default) |
|---|---|---|---|
| Claude Fable 5.2 | `claude-fable-5-2` | `anthropic/claude-fable-5.2` | low, medium, **high**, xhigh, max |
| Claude Opus 5.5 | `claude-opus-5-5` | `anthropic/claude-opus-5.5` | low, medium, **high**, xhigh, max |
| Claude Sonnet 5.5 | `claude-sonnet-5-5` | `anthropic/claude-sonnet-5.5` | low, medium, **high**, xhigh, max |
| Claude Sonnet 5 | `claude-sonnet-5` | `anthropic/claude-sonnet-5` | low, medium, **high**, xhigh, max |
| Gemini 4 Hydrogen | `gemini-4-hydrogen` | `google/gemini-4-hydrogen` | low, medium, **high**; xhigh through OpenRouter only |
| Gemini 4 Carbon | `gemini-4-carbon` | `google/gemini-4-carbon` | low, medium, **high** |
| Gemini 4 Neon | `gemini-4-neon` | `google/gemini-4-neon` | low, medium, **high**; xhigh through OpenRouter only |
| Gemini 4 Argon | `gemini-4-argon` | `google/gemini-4-argon` | low, **medium**, high |

- **Gemini 4 Neon and Gemini 4 Argon need a paid Google key.** Google does not offer them on its free tier; a free key is refused. Through OpenRouter they need no Google key.
- **Reasoning cannot be turned off** on these eight. An agent set to `none` runs at the model's default level. (Claude Sonnet 5 can run without thinking at the provider, but Versa AGi does not offer that.)
- **Fable 5.2 needs 30-day data retention at the provider.** On Anthropic's own API that is an account setting. Through OpenRouter, an account whose privacy setting allows only zero-retention endpoints gets a 404 (see [troubleshooting](troubleshooting.md#a-model-is-refused-through-openrouter-404-zdr)).
- **Fable 5.2 is not offered to model routing** in stock (it is the most expensive model). Model Manager → Edit Model → Router eligible changes that.
- A reply on these models is streamed, so a long reply is not stopped by the stall timer while it is still arriving.

**GPT-6.2 Astra**, **GPT-6.1 Sol** and **GPT-6 Sol** are each two catalog offerings: `gpt-6.2-astra` / `gpt-6.1-sol` / `gpt-6-sol` (OpenAI key) and `openai/gpt-6.2-astra` / `openai/gpt-6.1-sol` / `openai/gpt-6-sol` (OpenRouter). GPT-6.2 Astra and GPT-6.1 Sol always reason: low, **medium**, high, xhigh, max. Medium is OpenAI's own starting level; GPT-6.1 Sol's stock default was high before 3.10.2, and an agent with its own reasoning level keeps it. GPT-6 Sol adds none and can have reasoning turned off (stock default high). Image ingest is ◆ on all six keys. Replies are streamed.

**GPT-6.2 Astra is OpenAI's flagship and its most expensive model** ($8 in and $40 out per million tokens, the same as Claude Fable 5.2), and like Fable it is not offered to model routing in stock. Two things about its price are not in the cost shown for a cycle: OpenAI bills a first-time cached prompt at 125% of the input price, and a request with more than 272,000 input tokens is billed at double the input price and one and a half times the output price.

**GPT-5.6 and later with an OpenAI key** are called on OpenAI's Responses endpoint, the only one that takes tools and reasoning together. Nothing is stored at OpenAI: each reply carries its reasoning record, encrypted, and the conversation sends it back. Before 3.9.0 the three GPT-5.6 models failed with an OpenAI key at every reasoning level except none.

**Changing an agent's model keeps its conversation.** A reply holds parts only its own provider reads (reasoning records, the provider's search calls and results). When the conversation continues on another provider, the reply goes as its text and tool calls, and a provider search becomes one line naming the pages it returned.

## Live Call models

A Live Call runs its work on a **call model**. These are the shipped ones, best first. Setup, the installer and agitop suggest the first one you have a key for; with both a provider's own key and an OpenRouter key, the provider's own version is suggested.

| # | Model | Own API key | OpenRouter key | Reasoning on Auto |
|---|---|---|---|---|
| 1 | Claude Sonnet 5.5 | `claude-sonnet-5-5` | `anthropic/claude-sonnet-5.5` | medium |
| 2 | Gemini 4 Hydrogen | `gemini-4-hydrogen` | `google/gemini-4-hydrogen` | low with a Google key, medium through OpenRouter |
| 3 | Claude Opus 5.5 | `claude-opus-5-5` | `anthropic/claude-opus-5.5` | medium |
| 4 | Claude Sonnet 5 | `claude-sonnet-5` | `anthropic/claude-sonnet-5` | medium |
| 5 | Claude Opus 4.8 | `claude-opus-4-8` | `anthropic/claude-opus-4.8` | medium |
| 6 | Grok 4.6 | `grok-4.6` | `x-ai/grok-4.6` | low |
| 7 | Gemini 3.7 Flash | `gemini-3.7-flash` | `google/gemini-3.7-flash` | low |
| 8 | DeepSeek V4.1 Flash 1214 | — | `deepseek/deepseek-v4.1-flash-1214` | high (it has no medium level) |
| 9 | DeepSeek V4.1 Flash 1017 | — | `deepseek/deepseek-v4.1-flash-1017` | low (not timed yet) |
| 10 | GLM 5.3 Flash | — | `z-ai/glm-5.3-flash` | low (not timed yet) |

- **Choose one:** agitop → System Settings → **Live Call** → Call model, or `sudo agictl model live-call use <key>`. You can also ask COA to change it. The change applies from COA's next cycle.
- **Reasoning on a call:** **Auto** (stock) uses the level in the table, measured so a spoken answer stays quick. Low, Medium or High asks every call model for that level: agitop, same tab, or `sudo agictl model live-call use --reasoning medium`.
- **What you have:** `sudo agictl model live-call list` shows the order, the suggested model, the ones you can select, and the settings.
- **Another model:** Model Manager → Edit Model → **Call-capable** (or `sudo agictl model live-call set <key>`). Gemini 4 Carbon and Fable 5.2 are not shipped as call models: Carbon took about 35 seconds to answer, and Fable is the most expensive model.
- The voice itself runs on GPT-Live (`gpt-live-1.2`), so Live Call also needs an OpenAI key.
- **Pictures on a call:** the call model is the one that looks at a picture you ask about during a call, so it must take pictures. Of the shipped call models, Claude Opus 4.8 does not; with it the agent says it cannot look during the call and looks afterwards.

## Provider web search

A model can search the web itself, using its provider's search. It is a setting on the model, **on for every model that has a search route**, and the provider bills each search on top of tokens.

- To turn it off: agitop → **Models** → select the model → **Edit** → **Web search** → off. The field is shown only for a model that has a search route, with a notice that each search is charged.
- Or `sudo agictl model params set model:<catalog_key> --web-search off` (`on` to turn it back on).
- Through OpenRouter, an account that allows only zero-retention endpoints is refused some models when they search. Versa AGi then asks once more without the search and leaves it off for that cycle; the cycle log says `WEB SEARCH: off for this cycle`.

| Route | Models | Who searches |
|---|---|---|
| OpenRouter | Gemini and Claude models (`google/…`, `anthropic/…`). Not GPT: use the OpenAI key of the same model | Google Search for Gemini, Anthropic's web search for Claude |
| Anthropic's own API | Claude Opus 4.6 and later, Fable | Anthropic's web search, at most 5 searches a request |
| OpenAI's own API | GPT-5.6 and later, while the reasoning level is not none | OpenAI's web search. The three GPT-5.6 models ship with reasoning at none, so they search once you raise it |
| Google's own API | — | Not available: use the OpenRouter key of the same model |

With the setting on, the agent is asked to search in a step of its own and to state what it found. The pages a reply used are listed under it as **Sources** (through OpenRouter) and named in the cycle log as `WEB SEARCH: n source(s)`. Sources for Gemini are Google redirect links. The per-search charge is not included in agitop's cost totals. This is separate from the agents' own search (`agictl search`), which every model can use.

## Cached input

Each step of a cycle sends the agent's prompt and conversation again. Providers bill that repeated input at a lower, cached price. Versa AGi sets this up for you; there is nothing to configure.

| Provider | How | Price of repeated input |
|---|---|---|
| Claude, with an Anthropic key or through OpenRouter | Versa AGi marks each request for the cache (new in 3.9.0) | About 5% of the input price on Opus 5.5, 2.5% on Fable 5.2, 10% on Opus 4.8. Writing to the cache costs 125%, once |
| OpenAI, Google, xAI, and the other models through OpenRouter | The provider does it by itself | Set by the provider |

- A Claude cache entry lasts 5 minutes from its last use. Steps of a cycle are closer together than that.
- **While a chat waits for your next message, the entry is kept alive.** Every 4 minutes the system sends the last request again and asks for no reply. That costs a cached read (about 1 cent for a 50,000-token conversation on Opus 5.5) and saves writing everything again (about 25 cents). The cycle log has a `CACHE KEEP-ALIVE: ping` line for each one.
- **GPT-5.6 and later keep an entry at least 30 minutes** (new in 3.18.1). When a chat waits 25 minutes, the system sends the last request once, asking for the shortest reply OpenAI allows (16 tokens), so a 30- or 45-minute wait still reads from the cache. Through OpenRouter, the chat stays with the host that holds the entry. Other models are not pinged.
- A tool run or a live call longer than 5 minutes is not covered yet: the request after it pays the full price once, and the one after that is cached again.
- The cycle log ends with a `CACHE:` line: how many input tokens were read from the cache and how many were written. The cycle's cached tokens and its cost estimate use the same numbers.

## Assign and Import

```bash
sudo agictl model catalog list --table
sudo agictl agent set-model coa <catalog_key>
sudo agictl agent set-model charlie <catalog_key>
sudo agictl agent set-model charlie --clear   # inherit system default
sudo agictl model params set model:<catalog_key> --reasoning-effort high
```

Model Manager (agitop) is the same surface: Import, `coa` tick, params. After a provider key is saved, setup/migrate live-imports shipped keys still missing for that provider.

## Local models (pointer)

**What is supported:** [Local AI support](local-ai-support.md) (Ollama vs SYCL vs sd-cli).

Weights live only on the GPU host (`topology=local` or `server`). A `topology=client` host never downloads weights — import on the server, then `sudo agictl model refresh`.

```bash
agictl model hf inspect 'hf://…/….gguf'
sudo agictl model sycl import 'hf://…/….gguf' --name gemma4:e4b --runtime chat
sudo agictl model activate gemma4:e4b
```

Inspect first. Chat GGUFs go to SYCL / Ollama. Media bundles are a separate Provider (`local_media`) — Qwen-Image and Flux paint. LTX-2.5 Distilled video is **experimental** (parked; usable 720p-class needs **>64 GB VRAM**). Local vision (`mmproj`) is chat image-in on the SYCL keys that already have it (`qwen3.6:35b`, `qwen3.8:27b`).

## Related

- [Local AI support](local-ai-support.md) — Ollama vs SYCL vs sd-cli
- [Credentials](credentials.md) — keys and `agictl system set-key`
- [Operations](operations.md) — agitop
- [Troubleshooting](troubleshooting.md)
