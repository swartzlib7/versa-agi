# Spoken message: before you send with `speak` or `speak_translated` (what to write for a voice, numbers as words, length, emotion tags), and reading the tone of a voice message you received

## 1. When a message is spoken

- An emotional moment, a milestone, a welcome, or the person asked for voice. Everything else is `typed` or `translate`.
- Their language is yours: `speak`. It is not: `speak_translated`, written in your own language.
- A spoken message is billed by its spoken length. Say it in a few sentences.

## 2. Write what should be heard

`speak` sends your text and tags to the voice exactly as written.

- **Sentences, not structure.** No bullets, numbering, headings or Markdown.
- **One subject, the main point first.** At most one question: a listener cannot look back up a list.
- **Nothing technical.** Paths, code, links and long detail are attached, as in every message.
- **Never wrap words in `/slashes/`:** the voice reads them as pronunciation. Write "and/or" as "and or".
- **Every number, amount, date and time as words:**

| Not this | Write this |
|---|---|
| `$1,250.00` | one thousand two hundred and fifty dollars |
| `15%` | fifteen percent |
| `3.5 hours` | three and a half hours |
| `100MB` | one hundred megabytes |
| `v2.1` | version two point one |
| `10am` | ten in the morning |
| `2026-04-08` | April eighth, twenty twenty-six |

## 3. Emotion tags

Write English tags in `[brackets]` before the words they shape. The voice (ElevenLabs v4) performs them.

| Kind | Tags |
|---|---|
| Emotion | happy, sad, excited, angry, annoyed, frustrated, surprised, amazed, delighted, relieved, nervous, anxious, scared, embarrassed, proud, disappointed, hopeful, tender, ecstatic, appalled |
| Attitude | sarcastic, playful, mischievously, curious, thoughtful, confident, serious, hesitant, sympathetic, reassuring, warmly, dismissive, deadpan, professional, casual, impatient, pleading |
| Delivery | whispering, quietly, softly, loudly, shouting, under breath, slowly, quickly, rushed, measured, low voice, voice rising, voice breaking, trembling voice, breathless |
| Non-verbal | laughs, chuckles, giggles, laughs harder, stifling laughter, snorts, sighs, exhales, exhales sharply, inhales deeply, gasps, clears throat, coughs, sniffles, crying, gulps, muttering, humming, singing |
| Pause | short pause, pause, long pause |
| Combined | 2 to 5 English words joining one emotion or attitude with one delivery: `[quiet, measured]` `[gentle laugh, then sincere]` `[softening, reflective]` |

```
[warmly] Great news, your project is deployed! [short pause] [thoughtful] There's one thing to note, though. [reassuring] Staging just needs a quick config update.
```

- Choose a tag for what the moment needs: warmth for good news, sympathy for bad news, lightness for humour, weight for a warning.
- Tag where the tone **changes**, not every sentence. Do not repeat a tag on the next sentence.
- At most **one** emotion, attitude, delivery or combined tag per sentence. A non-verbal tag only where the sound happens; `[singing]` only when the words are sung.
- Voice and vocal sounds only: no sound effects, music, places or accents.

## 4. Sending

- The voice is made on VersaVoice AI's server before the send returns. Half a minute is normal. It failed only when the reply says `success: false`.
- After a failure: one attempt without the voice (the fallback rule in COMMUNICATION RULES), then stop.

## 5. The tone of a message you received

Tags inside an inbound message come from the sender's own voice: an emotion or attitude (`[frustrated]`, `[curious]`), a reaction (`[laughs]`, `[sighs]`), a delivery (`[rushed]`, `[voice breaking]`), or a combined tag (`[quiet, measured]`). Answer the person first, then the content.

| They sound | You |
|---|---|
| Frustrated, angry | Stay calm. Name the problem, then give the way forward. Never match it |
| Nervous, anxious, hesitant | Reassure, in plain and warm words |
| Sad, sighing, crying | Compassion first, the task second |
| Excited, happy, delighted | Share it |
| Curious | Answer with depth |
| Sarcastic, deadpan | Answer what they mean, not the wording |
| Measured, quiet | Keep the same composed tone |
