# LTX-2.5 Distilled: a short film with sound from a brief

Part of `local_media`. Keys: `ltx-2.5-distilled` (the default), `ltx-2.5-d-q6`, `ltx-2.5-d-q8`: the same model at three sizes of file, the larger the finer.

**Experimental.** Licence: the LTX-2 community licence; commercial use is free for a business under 10 million US dollars of yearly revenue.

Read `local_media` for how to run it, wait for it and take the result. This part holds what is particular to this model. Its figures: `agictl model media usage ltx-2.5-distilled`.

## First: can this machine carry it?

- The files together are about 44 GB. A film at 720p needs a graphics card with more than 64 GB of memory.
- When you do not know the card of this machine, ask the Primary User before the first run.
- On a smaller card do not start a 720p run. Tell the person what the model needs, and offer a picture from another installed model.
- Measured on one machine with a 32 GB card: a 720p film of 121 frames ran for about 17 minutes and then failed for memory at the last stage. Only 640 × 384 with 33 frames finished there, which is too short to use.

## The brief

Write one long shot in sentences: the subject, what moves and how, how the camera moves, the light, and any speech, in quotes. Not a few key words.

## Size and form

| You want | Option |
|---|---|
| 1280 × 736, 121 frames (the default) | none, or `--size 720p` |
| Larger | `--size 1080p`, `--size 2k` |
| Upright | `--orientation portrait` |
| A film that starts from a picture | `--image <file>`, with a brief of what changes: "the same person blinks, the camera moves in slowly" |

- 4K is not available.
- The result is a WebM file with sound.

## While it runs

- A film takes tens of minutes on a card that can carry it. The first minutes show nothing: the text encoder loads first.
- It needs a stored profile (`agictl utility run`), not the 120-second way. Follow the part on long runs in `utility_models`.
- A time-out is not a failure. Do not start it a second time: look for the output file first.

## What its bundle needs, for the Primary User

The model's companion files come from a page that asks for agreement to the licence first (`huggingface.co/Lightricks/LTX-2.5`). The Primary User agrees there with the Hugging Face account whose token is set on this machine, then imports in agitop: Model Manager, Media Import, which takes the right files. The instructions for other programs on the model's page do not apply here.
