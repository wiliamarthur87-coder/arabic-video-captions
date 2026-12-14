# Caption style rules

Defaults that come out of `arabic_captions.py --preset shorts`, and why.

## Chunks of 2 to 4 words

One long line is unreadable at phone size and impossible to time. One word at
a time flashes. Two to four words is the range that stays on screen long
enough to read and still tracks the voice.

`--min-words 2 --max-words 4` with a soft character budget
(`--max-chars 16`) closes a chunk when it gets long. A trailing single word is
merged into the previous chunk so no orphan word appears alone.

Arabic words carry more meaning per word than English ones, so a 4-word Arabic
chunk is already a full clause. If the text is dense, drop `--max-words` to 3.

## Timing

Two modes:

* **Per-line timing** (the usual case). Give each line `start` and `end`, and
  the chunk boundaries are distributed across the line by character count. A
  longer word gets more screen time, which matches how it is spoken.
* **Per-word timing** (when a TTS engine or an aligner gives you word marks).
  Pass `words: [{"text": ..., "start": ..., "end": ...}]` on the line and the
  chunks inherit real timings. This is always better when it is available.

Chunks are back to back inside a line: no gap, no overlap. Gaps look like the
captions dropped out; overlaps make two chunks fight for the same frame.

## The keyword

`"keyword": "..."` marks the word (or the run of words) that carries the line.
It gets:

* a colour change to gold (`&H00C4FF&`, i.e. `#FFC400` in BGR order);
* a scale animation from 100% to 114% over `--key-grow-ms` (150 ms default);
* a reset (`\r`) immediately after, so the following words stay in the base
  style.

One keyword per line is plenty. Two keywords in a four-word chunk reads as
noise.

## The scrim

Text over video needs a backdrop or it disappears the moment the picture gets
bright.

* `--scrim box` (default): `BorderStyle=3`, an opaque box sized to the text,
  with `--scrim-alpha` (0.43 by default) and `--outline 16` of padding. It
  follows the text, so it works with any chunk length.
* `--band` on the `burn` step: a full-width gradient, generated with ffmpeg,
  from transparent at 55% of the frame height to `--band-alpha` (0.75) at the
  bottom. This is the one to use when the lower third of the footage is busy.
* `--scrim none` plus `--band`: box off, gradient only.

The box and the band stack fine; the demo uses both.

## Where the captions sit

`--margin-v 560` on a 1920-tall frame puts the baseline around 62% of the
height. Vertical video apps cover roughly the bottom 300 px with their own
controls, and the top ~200 px with the account name. Stay between 420 and 700
px from the bottom unless you have checked the specific app.

Font size: 84 px at 1080 wide is comfortable on a phone. `--preset shorts-big`
uses 100 for a louder style, `--preset landscape` is for 16:9.

## Info labels

`info` entries are the on-screen labels: place, date, name, episode number.

```json
"info": [{"start": 0.6, "end": 3.2, "title": "Place", "subtitle": "14 December"}]
```

They render in the top third, with a 200 ms fade in and out, smaller than the
captions (52% and 40% of the caption size) so they never compete. Keep them
short: two words in `title`, one line in `subtitle`.

## Colour order

ASS colours are `&HAABBGGRR`: alpha first, then **blue, green, red**. A "gold"
of `#FFC400` is written `&H00C4FF&`. Getting this backwards is the most common
reason a style looks wrong.
