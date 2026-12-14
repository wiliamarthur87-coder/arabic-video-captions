---
name: arabic-video-captions
description: Burn correct Arabic (RTL) captions into video and turn still images into moving vertical shorts. Use when a task needs burned-in Arabic subtitles, word-timed caption chunks, keyword highlighting, a scrim behind the text, info labels, Ken Burns / punch-in / parallax motion from stills, transitions, or cuts timed to sentences.
---

# arabic-video-captions

A skill for producing vertical shorts (1080x1920 by default) out of still
images, with Arabic captions burned into the picture.

## When to use it

Use this skill when the job involves any of:

* burning Arabic subtitles into a video (not soft subs, not a separate `.srt`);
* caption timing that follows a script, in chunks of a few words;
* making a video move when the source material is only still images;
* cutting a sequence on sentence boundaries instead of a fixed grid;
* on-screen info labels such as a place, a date or a name.

Do not use it to transcribe audio (it does not do speech recognition), to
translate, or to generate the images themselves.

## The two halves

**Captions** - `scripts/arabic_captions.py`

```bash
# script JSON -> styled .ass
python3 scripts/arabic_captions.py build --script script.json --ass-out captions.ass
# .ass -> video
python3 scripts/arabic_captions.py burn --video in.mp4 --ass captions.ass --out out.mp4 --band
# both
python3 scripts/arabic_captions.py all --script script.json --video in.mp4 --out out.mp4 --band
```

**Motion from stills** - `scripts/still_motion.py`

```bash
python3 scripts/still_motion.py build --shots shots.json --out motion.mp4
# or one shot per script line (cuts land on sentence boundaries)
python3 scripts/still_motion.py build --script script.json \
  --images a.jpg,b.jpg,c.jpg --out motion.mp4
```

**Fallback** - `scripts/bitmap_captions.py` when `libass` cannot shape Arabic
on this machine. Same script JSON, same look, drawn with Pillow instead.

## Input format

One file drives both scripts. Keep it as the single source of truth.

```json
{
  "size": [1080, 1920],
  "fps": 30,
  "font": "Noto Kufi Arabic",
  "lines": [
    {"start": 0.0, "end": 2.2, "text": "first line of the script", "keyword": "word"},
    {"start": 2.2, "end": 4.3, "text": "second line", "keyword": "word",
     "words": [{"text": "second", "start": 2.2, "end": 2.6}]}
  ],
  "info": [
    {"start": 0.6, "end": 3.2, "title": "Place", "subtitle": "14 December"}
  ]
}
```

* `start` / `end` are seconds on the final timeline.
* `keyword` is optional: that word is scaled up and coloured.
* `words` is optional per-word timing (from a TTS alignment). Without it the
  line's duration is split across its words by character count.
* `info` entries are the on-screen labels; they are only rendered by the
  `.ass` route.

## Decisions that matter

1. **Pick the render route first.** Run `scripts/check_arabic.py`. If the
   libass card shows joined Arabic and the second line starts on the right,
   use `arabic_captions.py`. If not, use `bitmap_captions.py`.
2. **Never split a word with an override tag.** Tags go between words. The
   keyword styling in `arabic_captions.py` already does this.
3. **Cuts before transitions.** When captions must stay in sync, use
   `"transition": {"type": "cut"}`. An `xfade` transition shortens the
   timeline by its own length at every join, so shot ends have to be padded by
   that amount if captions are timed to the original script.
4. **Keep captions out of the app UI.** On a 1920-tall frame the default
   `--margin-v 560` sits above the platform's own controls. Do not drop below
   about 420 px.
5. **Fonts.** Ask for a real Arabic family by name (`Noto Kufi Arabic`,
   `Noto Naskh Arabic`, `Cairo`). For the bitmap route pass `--font-file` if
   fontconfig does not know the name.

## Verifying the result

Do not trust exit codes for text rendering. Extract a frame at a timestamp
where a caption is on screen and look at it:

```bash
ffmpeg -ss 1.5 -i out.mp4 -frames:v 1 frame.png
```

Check three things: the letters are joined, the line reads right to left, and
the keyword is gold and larger than its neighbours.

## Files

* `scripts/arabic_captions.py` - caption build + burn (`.ass`, RLM, scrim, info labels)
* `scripts/bitmap_captions.py` - caption build + burn with Pillow (no libass shaping needed)
* `scripts/still_motion.py` - ken burns, punch-in, parallax, transitions
* `scripts/check_arabic.py` - environment check and sample cards
* `docs/` - the RTL write-up, the caption style rules, the motion rules, troubleshooting
* `examples/` - a runnable demo and the assets it produces
