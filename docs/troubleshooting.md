# Troubleshooting

## Arabic shows as empty boxes

* You are probably using the `subtitles=` filter. Switch to
  `ass=filename=...`. This is the single most common cause on modern builds.
* Or the style's font family has no Arabic glyphs. Try
  `--font "Noto Kufi Arabic"`, and confirm the font is installed:
  `fc-list :lang=ar family`.
* Or the build has no HarfBuzz. Check with
  `ffmpeg -hide_banner -version | tr ' ' '\n' | grep harfbuzz`. If it is
  missing, use `scripts/bitmap_captions.py`.

## Letters are joined but the line is backwards

The paragraph direction flipped. That line needs RLM (`U+200F`) in front of
it. `arabic_captions.py` adds it automatically when the line opens with a
Latin word or a digit; if you are hand-writing `.ass`, add it yourself.

## Letters are in the right order but disconnected

No shaping engine, or an override tag inside a word. Remove tags from inside
words, or switch to the bitmap route.

## The caption box is huge and the text is tiny inside it

`BorderStyle=3` pads by the `Outline` value. Lower `--outline` (16 is the
default, 8 is tight) or raise `--size`.

## `Fontconfig error` / `fontselect: failed to find any fallback`

The family name in the style does not resolve. Either install the font, or
give the filter a directory: `--fontsdir /path/to/fonts`.

## `Unable to parse option value ... ass=filename=...`

Filter argument escaping. `:`, `,` and `'` inside a path have to be escaped,
and on Windows the drive colon must be escaped twice. The scripts avoid this
by copying the `.ass` to a temp directory with a plain name; if you build the
filter yourself, do the same.

## Captions drift later and later across the video

An `xfade` transition removed `duration` seconds at every join, so the video
is shorter than the script. Use `cut`, or pad each shot's `end` by the
transition length. See [motion.md](motion.md).

## The video is 1080x1920 but the stills are not

The scripts scale with `force_original_aspect_ratio=increase` and crop the
overflow, so a landscape still is centre-cropped to 9:16. Frame the important
part in the middle, or pre-crop the still yourself.

## The keyword is not gold

Two usual reasons: the `keyword` string does not match a word in the line
after diacritics and punctuation are stripped, or you are looking at the
bitmap route with `--scrim` colours overridden. Matching ignores Arabic
diacritics (`َ ُ ِ ّ ْ`), tatweel, and surrounding punctuation, but it is
case- and form-sensitive otherwise: use the word as it appears in the line.

## Colours look inverted

ASS colours are `&HAABBGGRR` - blue, green, red, not red, green, blue. Gold
`#FFC400` is `&H00C4FF&`.

## `check_arabic.py` says everything is fine but my video is still wrong

The check only covers the renderer. Look at an actual frame from your video at
a timestamp where a caption should be on screen:

```bash
ffmpeg -ss 1.5 -i out.mp4 -frames:v 1 frame.png
```

Wrong timestamp in the script, a chunk that is off screen, or a scrim that is
too dark all look "broken" in a frame grab and are none of them a shaping
problem.
