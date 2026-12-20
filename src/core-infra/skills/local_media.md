# Make a picture or a short film with a model on this machine

> **Load this when:** someone asks for an image, an illustration, a poster or a short video, and a local media model is installed here.
> **Not here:** how Utility Models, their profiles and their tasks work (`utility_models.md`). A model reached over the internet is not this skill.

For an `agictl` command, pass the part after `agictl` to the matching tool (`agictl_model`, `agictl_utility`).

## 1. Read the model's sheet first

```bash
agictl model media usage <key>
```

| Key | Makes |
|---|---|
| `qwen-image-2512` | A picture. Good at people, natural detail and words in the picture |
| `flux1-dev` | A picture |
| `ltx-2.5-distilled` | A short film with sound |

The sheet is the authority for that model: default size, how much graphics memory it needs, its licence, and whether it is marked experimental or parked. Check the licence before work that will be sold. Do not start a model its sheet says this machine cannot carry.

These are not chat models. Never make one an agent's model.

## 2. Write the brief

The brief is the whole instruction: the model sees nothing else.

- Write a long, exact scene, not a few key words.
- Say the subject, the setting, the light, the camera position and the style.
- Put any words that must appear in quotes, spelled as they must appear.
- There is no separate "avoid" option. Say what to avoid in the brief.
- A film: add the movement, the camera's movement and any speech.

## 3. Run it

| Way | Command | Time allowed |
|---|---|---|
| A brief you write now | `agictl model media generate --name <key> --prompt '<brief>'` | 120 seconds |
| A stored profile | `agictl utility run <profile id>` | 900 seconds |

- The first way suits a picture at the default size. A film or a large picture needs the second.
- The profile shipped under each key paints its own stored text, not your brief. For your brief, COA makes one profile whose text is `{{brief}}` (`agictl utility model add`, see `utility_models.md`). Then: `agictl utility run <profile id> --vars '{"brief":"<brief>"}'`.
- Other options (`--size`, `--orientation`, `--image`, `--seed`, `--offload`): `agictl model media generate --help`. Change steps or guidance only when the Primary User asks.
- The model shares graphics memory with the local chat model. When the reply warns of that and the run fails, run again with `--offload`.

## 4. When the tool times out

Generation is slow. A time-out does not mean it failed.

- Do not run it again at once: two runs fight for the same memory.
- Follow the part on long runs in `utility_models.md`: look for the output file, then snooze your task.

## 5. Take the result

- The reply names the file. `generate` writes to `/tmp/versa-agi-media-out/`. A profile writes into `.agent/utility/` in your home.
- Copy it into the project's folder at once. `/tmp` does not last.
- Look at a picture before you send it, when your model reads pictures: `agictl_view_image`.
- Send it: `agictl message send <uid> "<what this is>" --media <file>`.

## 6. When no model is installed

- `Bundle directory missing` or `sd-cli is not ready`: that model is not on this machine.
- The Primary User adds one in agitop: Model Manager, Media Import. Say which model you need and why.
- Never download model files yourself, and do not follow the model page's own instructions for other programs (ComfyUI, Diffusers).
