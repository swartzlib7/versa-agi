# Model commands: the catalog, providers, importing a model, the call model, local models

A part of `agent_model_management`. For COA. Read its rule first: models are the Primary User's choice, so every change here follows their word.

A catalog key is the name an agent is assigned (`agictl agent set-model <agent> <catalog_key>`). Each key belongs to one provider. The same model reached through two providers is two keys, each with its own settings.

## Look

```bash
agictl model catalog list --table
agictl model catalog list --class local
agictl provider list --table
agictl provider balance
agictl model params list --table
```

- `--class` is `cloud`, `third_party` or `local`.
- `provider balance` shows the credit left at OpenRouter and xAI when the Primary User has entered a management key in agitop (API Keys). `--refresh` asks the provider again now.

## Add a model from a provider

```bash
agictl model source providers
agictl model source status <provider>
agictl model source list <provider> --table
agictl model source add <provider> <model_id>
```

- `source providers` lists the providers a model can be imported from and whether each has a key.
- `source list` shows the models the provider offers that are not in the catalog yet. `--all` shows every model; `--refresh` asks the provider again.
- `source add` takes the model's context size and modalities from the provider. Add `--coa-approved` so COA may run on it and `--router-eligible` so routing may pick it.
- `agictl model source refresh <provider>` renews context sizes and modalities of that provider's catalog rows.
- OpenRouter has the same four under its own name: `agictl model openrouter status`, `agictl model openrouter list --table`, `agictl model openrouter add <model_id>`.
- A provider with no key: only the Primary User can give one. See "Taking a secret from the owner" in `security_protocol`.

## Change a catalog row

```bash
agictl model catalog update <key> --enable
agictl model catalog update <key> --disable
agictl model catalog update <key> --coa-approve
agictl model catalog update <key> --router-eligible --work-modality code
agictl model catalog update <key> --input-modalities text,image --ctx-recommended 64000
agictl model catalog reset <key>
agictl model catalog remove <key>
```

- Other options of `update`: `--label`, `--provider`, `--class`, `--ctx-max`, `--coa-revoke`, `--no-router-eligible`, `--output-modalities`.
- `--work-modality` is `fast`, `balanced`, `reasoning`, `code` or `local`.
- `reset` puts a shipped row back to how it was shipped. `--params` also clears its parameters.
- `remove` takes the key out of the catalog. Before it, move every agent that runs on the key: an agent left on it stops as `invalid_config`.
- By hand, when no provider listing has the model:

```bash
agictl model catalog add <key> --class cloud --provider <slug> --label "<name>" --ctx-recommended 64000 --ctx-max 200000 --work-modality balanced --input-modalities text
```

## Providers

```bash
agictl provider enable <slug>
agictl provider disable <slug>
agictl provider add <slug> --label "<name>" --class third_party
agictl provider update <slug> --label "<name>"
agictl provider reset <slug>
agictl provider remove <slug>
```

- Disabling a provider takes all its models out of use. Agents assigned to them stop as `invalid_config`.
- `reset` puts a shipped provider back to how it was shipped. `remove` deletes one that was added here; a shipped one is disabled instead.

## The call model

The model that speaks on a voice call with the Primary User.

```bash
agictl model live-call list
agictl model live-call use <key>
agictl model live-call use --reasoning medium
```

- `list` shows the models that can take a call, the suggested one and the current settings.
- `use` chooses the call model, the reasoning level on a call (`auto`, `low`, `medium`, `high`), or both. Only when the Primary User asks. Tell them what it was and what it is now; the reply gives both. It holds from your next cycle.
- Marking a model as able to take calls (`live-call set`, `live-call unset`) and every other call setting are the Primary User's, in agitop (Model Manager, and System Settings → Live Call).

## Local models

A model that runs on this machine or on the Primary User's own inference server.

```bash
agictl model list --table
agictl model refresh
agictl model run <name> "Say hello in one sentence."
agictl model hf inspect <huggingface_repo_or_url>
agictl model registry list
```

- `model list` shows the registered local models and whether each is downloaded.
- `model refresh` reads again which models the inference server holds.
- `model run` sends one prompt to a local model as a test. Always give the prompt: without one the command waits for typing.
- `model hf inspect` says what a Hugging Face source is and whether it can run here. It downloads nothing.
- `model registry add <name> --repo <repo> --file <file.gguf> --size <bytes>`, `registry update <name>` and `registry remove <name>` keep the list of download sources. They download nothing.
- Downloading, removing or switching a local model changes the machine (`model add`, `model remove`, `model activate`, `model sycl import`, `model sycl remove`, `model media import`). These need root. The Primary User does them in agitop (Model Manager). You run one only when they asked for it and Autonomous Mode has given you `sudo`.
- Local image and video bundles: `agictl model media installed` (what is on this machine, and each model's part of the skill), `agictl model media recipes`, `agictl model media runtime`, `agictl model media usage <name>`. How to use one: `local_media`.

## After a change

Catalog, provider and parameter commands refresh the running configuration themselves. `--no-sync` skips that for a batch; finish the batch with `agictl model sync`.
