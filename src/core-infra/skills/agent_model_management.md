# Change an agent's model, record which model the Primary User prefers, find which model wrote a reply, routing

For COA. A subagent cannot change a model: it asks you.

Two parts are loaded only when needed:

- `agictl_load_skill("agent_model_management/commands")`: the model catalog, providers, importing a model, the call model, local models.
- `agictl_load_skill("agent_model_management/parameters")`: temperature, reasoning level, web search, local thinking.

## The rule

An agent's model is the Primary User's choice. Change one only on their word: a direct request, or a standing rule or pattern they gave you ("use this model for coding work", "go back to that one after a call"). Before any change, look for such a rule in your awareness items, your memory and their messages.

| Situation | What you do |
|---|---|
| The Primary User names a model for an agent | `agictl agent set-model <agent> <catalog_key>` |
| A standing rule of theirs covers the case | Follow it with the same command |
| A model cannot do something (no vision, too slow, an error) and no rule covers it | Tell the Primary User which agent and model, and what it could not do. Ask. Change nothing |
| An agent is on a model other than the one you remember | Leave it. The Primary User changed it. Never change it back |
| The Primary User dislikes a model's work on one kind of task | Record feedback (below). Do not change the assignment unless they ask |
| They want the model chosen per task | Routing (below) |

## Assign

```bash
agictl model catalog list --table
agictl agent show <agent>
agictl agent set-model <agent> <catalog_key>
```

- The key must be in the catalog. `enabled` and the provider must be on, or the agent stops as `invalid_config`.
- COA takes only a key marked COA-approved. A subagent takes any enabled key.
- It holds from the agent's next cycle. A cycle never changes model while it runs.
- When the reply carries `context_warning`, pass it to the Primary User.
- Vision: a model reads pictures when its `input_modalities` has `image` (`video` for video).

## Feedback: the Primary User prefers or avoids a model

```bash
agictl model feedback add --key <catalog_key> --preference prefer --work-modality code --task-hint "debugging" --note "Their words"
agictl model feedback add --key <catalog_key> --preference avoid --work-modality reasoning
agictl model feedback list --table
agictl model feedback update <id> --note "New note"
agictl model feedback remove <id>
```

- `--work-modality` is one of `fast`, `balanced`, `reasoning`, `code`, `local`. Without it the entry counts for every kind of work.
- One entry per key, preference and work modality. A second one is refused: update the first.
- Feedback steers routing in pool mode only. It never changes an assignment.

## Which model wrote a reply

1. `agictl message get <agent_uid> --contact <sender>`: note the message's `cycle_id`.
2. `agictl cycle get <cycle_id>`: `assigned_model` is the agent's model, `execution_model` is the one that ran, `routing_mode` and `routing_work_modality` say why they differ.

## Routing: a model per task

With routing on for an agent, triage sorts each cycle into a kind of work (`fast`, `balanced`, `reasoning`, `code`, `local`) and that cycle may run on another model. The assignment does not change.

| Setting | Where |
|---|---|
| Routing on or off for one agent | Only the Primary User, in agitop: the agent's General tab, "Auto Model Routing". No command sets it |
| Mode for all agents | `agictl system config set-ini agent model_routing_mode pool` (or `preferred`) |
| The preferred model for a kind of work | `agictl system config set-ini model_routing code <catalog_key>` |

- **Pool:** triage picks among the enabled models marked router-eligible whose catalog `work_modality` matches the kind of work. Feedback entries steer it.
- **Preferred:** the kind of work maps to the one key set for it, whatever that model's catalog `work_modality` says.
- Change either only when the Primary User asks. They can do the same in agitop (Routing).
- For your own cycles only COA-approved models are candidates. Work you hand to a subagent counts as `balanced` or `reasoning`; `code` is for code you write yourself.
- A local model is used for `code` work in pool mode only when its catalog `work_modality` is `code`. In the catalog, `class: local` says where the model runs; `work_modality: local` is a kind of work (keep it on this machine).

## Neighbours

- A subagent stopped as `invalid_config`: `agent_management`.
- Making an image, audio or video file from a saved profile: `utility_models`.
- The model on a voice call: the commands part, "The call model".
