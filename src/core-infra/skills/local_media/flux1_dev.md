# FLUX.1-dev: a picture from a brief

Part of `local_media`. Key: `flux1-dev`.

**Licence: non-commercial.** Do not use it for work that will be sold. When the work is commercial, say so to the person who asked, and use another model that is installed (`agictl model media installed`).

Read `local_media` for how to run it, wait for it and take the result. This part holds what is particular to this model. Its figures: `agictl model media usage flux1-dev`.

## The brief

Write a long, exact scene in sentences, not a few key words: the subject, the setting, the light, the camera position, the style. Words that must appear in the picture go in quotes, spelled as they must appear. What to avoid goes in the brief too.

This model keeps to the subject of a detailed brief, so give it the detail.

## Size and settings

- The default is 768 × 768.
- Steps (20) and guidance (1.0) are set for this model. Change them only when the Primary User asks.
- It shares graphics memory with the chat model on the same card. When a run fails for memory, run it again with `--offload`.

## What its bundle needs, for the Primary User

Four files: the model itself (`Q8_0`), two text encoders and an image decoder. The decoder comes from a page that asks for agreement to the licence first (`huggingface.co/black-forest-labs/FLUX.1-dev`). The Primary User agrees there with the Hugging Face account whose token is set on this machine, then imports in agitop: Model Manager, Media Import. Tell them this when the import is refused.
