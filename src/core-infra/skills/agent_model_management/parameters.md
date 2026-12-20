# Model parameters: temperature, reasoning level, web search, local thinking

A part of `agent_model_management`. For COA. Change a parameter only when the Primary User asks, or to repair a model that fails with the values it has.

## Where a value comes from

The first place that has a value wins:

1. The agent's own overrides. Only the Primary User sets them, in agitop (the agent's Overrides tab).
2. The model's row: scope `model:<catalog_key>`.
3. The system row: scope `default`.

A row belongs to one catalog key. The same model through another provider is another key with its own row.

## Read

```bash
agictl model params list --table
agictl model params get default
agictl model params get model:<catalog_key>
```

`get` on a model answers with:

| Field | Meaning |
|---|---|
| `params` | What was changed on this row on this machine |
| `effective` | The row as it stands: shipped values plus those changes |
| `resolved` | What a cycle on this model uses, all rows merged |
| `allowed_reasoning_efforts` | The reasoning levels this model accepts |
| `reasoning_always_on` | `true`: reasoning cannot be switched off (`none` is not in the list). Choose a level from the list |
| `traits` | What Versa AGi knows about the model's API: its search route, output limit, how reasoning is asked for |

## Change

```bash
agictl model params set model:<catalog_key> --temperature 0.3
agictl model params set model:<catalog_key> --reasoning-effort high
agictl model params set model:<catalog_key> --extra '{"top_p":0.95}'
agictl model params set model:<catalog_key> --web-search off
agictl model params clear model:<catalog_key>
```

| Option | Value |
|---|---|
| `--temperature` | A number. Stock is 0.2 |
| `--reasoning-effort` | `none`, `minimal`, `low`, `medium`, `high`, `max`, `xhigh`. Must be in the model's allowed list |
| `--reasoning-max-tokens` | A token limit for reasoning, for models that take one |
| `--allowed-reasoning-efforts` | The levels offered for this model, comma separated |
| `--extra` | A JSON object passed to the provider as it is: `top_p`, `top_k`, penalties and other sampling values |
| `--web-search` | `on` or `off` (below) |
| `--think-mode` | `boolean` or `levels`, for a local model on Ollama (below) |
| `--traits` | A JSON object that corrects what Versa AGi knows about the model's API. Leave it unless the Primary User gives the values |

- One `set` changes only the options it names. The rest of the row stays.
- `clear` removes the row's changes made here. `default` cannot be cleared.
- A change holds from each agent's next cycle.

## Web search by the provider

- A model with a provider search route searches the web itself. It is on by default. The provider bills each search.
- Routes exist for Claude and Gemini models through OpenRouter, Claude models on Anthropic's own API, and GPT-5.6 and later on OpenAI's own API. `--web-search on` is refused for any other model.
- On OpenAI's own API the search runs only while reasoning is not `none`.
- Switch it off for a model when the Primary User asks: `agictl model params set model:<catalog_key> --web-search off`.

## Thinking on a local model

- Versa AGi does not read the sampling values stored inside an Ollama model. Set the ones you want with `--extra`.
- On Ollama, `--think-mode` says how the model takes a reasoning level:

| `--think-mode` | For | Effect |
|---|---|---|
| `boolean` | Models that think or do not (Qwen 3, DeepSeek R1) | `none` is off; any other level is on |
| `levels` | Models with graded thinking (GPT-OSS) | `low`, `medium`, `high` are passed on |

```bash
agictl model params set model:<catalog_key> --think-mode boolean --allowed-reasoning-efforts none,low,medium,high --extra '{"top_p":0.95,"top_k":20}'
```

- On the Intel llama.cpp runtime, thinking cannot be set. From `--extra` it takes `top_p`, `seed`, `stop` and `num_predict` only.
