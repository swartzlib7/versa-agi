# Qwen-Image-2512: a picture from a brief

Part of `local_media`. Key: `qwen-image-2512`. Licence: Apache-2.0, so work that will be sold is allowed.

Read `local_media` for how to run it, wait for it and take the result. This part holds what is particular to this model. Its figures: `agictl model media usage qwen-image-2512`.

## What it is good at

- **People:** faces, age, skin, single hairs. Less of the smooth look than the earlier Qwen-Image.
- **Natural detail:** landscape, water, leaves, fur.
- **Words in the picture:** a poster, a slide, a sign. Put the exact words in quotes in the brief.
- A brief in English or in Chinese.

Source: the model's page, `huggingface.co/unsloth/Qwen-Image-2512-GGUF`.

## The brief

Write a long, exact scene in sentences. Five things, each said once:

1. **Subject:** who or what, age or kind, expression, clothing or material.
2. **Setting:** the place, the things that must be recognisable, the time of day.
3. **Light and camera:** indoor light, golden hour, a phone snapshot, from the air, close up.
4. **Words to appear:** in quotes, spelled as they must appear (`the words "Open today" on the sign`).
5. **Style:** photograph, crayon, poster, diagram.

A brief of the right shape:

> Aerial drone photograph of a wide field of bright yellow wildflowers with the words "Open today" spelled out in deep purple lavender, sharp contrast, golden hour light, from high up looking straight down, photorealistic.

- What to avoid goes in the brief ("no extra fingers, no unreadable lettering"). There is no separate option for it.
- Write the brief yourself, once. Do not hand it to another model to improve after a run has started.

## Size

- The default is 768 × 768, and it suits most work.
- The model's own examples are larger (1024 × 1024 and above). A larger picture needs more graphics memory, and the chat model on the same card uses some of it. On the one machine this was measured on, a 32 GB card with the chat model loaded, 768 worked and 1024 failed.
- Go above 768 only when the Primary User asks for it, and then add `--offload`.

## Settings that are already right

- Steps (40), guidance (2.5) and the sampler are set for this model. Change them only when the Primary User asks.
- The file to import is the `Q8_0` one. `Q4_K` can paint a black picture with this runtime; `Q5_0` is the second choice. Say so when the Primary User asks which file to take.

## Seed

No seed is sent unless you give `--seed`. The reply names the seed that was used. The same seed with the same brief repeats a picture; a new seed gives another version of it. The brief decides the subject, not the seed.
