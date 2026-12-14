# Arabic and Hebrew text in ffmpeg / libass: what actually breaks, and the fixes

Arabic captions fail in a small number of recognisable ways. Each one has a
cause and a fix, and all of the fixes below are already applied by
`scripts/arabic_captions.py`.

## 1. Empty boxes instead of letters

The font has no Arabic glyphs, or the renderer never reached the font. Two
common causes:

* **The `subtitles=` filter on some builds.** Same `.ass` file, same font:
  `-vf "subtitles=captions.ass"` renders the Arabic as tofu boxes while
  `-vf "ass=filename=captions.ass"` renders it correctly. Reproduced on
  ffmpeg 8.1 with `--enable-libass --enable-libharfbuzz --enable-libfribidi`.
  `scripts/arabic_captions.py` always uses `ass=filename=`.
* **A Latin-only font.** Point the style at a family that covers Arabic
  (`Noto Kufi Arabic`, `Noto Naskh Arabic`, `Cairo`, `Amiri`) or pass
  `fontsdir=` to the filter.

If the text still comes out as boxes, the build cannot shape at all and you
want the bitmap route (section 4).

## 2. Letters that do not join

Arabic letters take different shapes depending on their neighbours. Rendering
them without a shaping engine gives isolated forms: disconnected letters in
the right order but the wrong shapes.

`libass` shapes with HarfBuzz. Check the build:

```bash
ffmpeg -hide_banner -version | tr ' ' '\n' | grep -E 'libass|harfbuzz|fribidi'
```

All three should be listed. If HarfBuzz is missing, libass draws isolated
forms and no flag will fix it.

The other way to break joining is to put an override tag inside a word:

```
{\c&H00C4FF&}سمكة{\r}       <- fine: the tag wraps a whole word
س{\c&H00C4FF&}مكة           <- broken: the word is now two shaping runs
```

A tag splits the text into separate runs and each run is shaped on its own.
Put tags only at word boundaries. Every space is already a run boundary, so
per-word styling costs nothing.

## 3. The line reads the wrong way round

A line that starts with a Latin word, a number or punctuation can flip to a
left-to-right paragraph, which puts the Arabic at the wrong end:

```
without RLM:  iPhone 15 الجديد في مصر      (Latin run on the left, sentence reads backwards)
with RLM:     ‏iPhone 15 الجديد في مصر     (Latin run on the right, correct)
```

The fix is one character: prefix the line with **RLM, U+200F** (RIGHT-TO-LEFT
MARK). It is invisible, it does not change the text, and it forces the
paragraph direction.

`arabic_captions.py` adds it only where it can matter: when the line's first
strong character is not Arabic (a Latin word, a digit). A line that already
opens with an Arabic letter reads right to left without it, and skipping it
there keeps the caption box tight instead of padding it with an invisible
mark. `--rlm always` forces it on every line, `--rlm never` turns it off.

Digits are the other trap. Arabic-Indic digits (`٠١٢٣`) and Western digits
(`0123`) resolve differently inside an RTL run. If a number must read in a
specific order, isolate it with LRM (`U+200E`) on both sides, or write it with
the digits you actually want displayed.

## 4. The build cannot shape, and you still need captions today

Draw the text yourself and overlay it. `scripts/bitmap_captions.py` renders
each caption chunk to a PNG with Pillow and overlays it with
`enable='between(t,start,end)'`.

Shaping then comes from Pillow's Raqm layout engine (HarfBuzz + FriBidi):

```bash
python3 -c "from PIL import features; print(features.check('raqm'))"   # True
```

If Raqm is missing, `pip install arabic-reshaper python-bidi` gives a cruder
route that still joins letters: reshape the word, then apply the bidi
algorithm before drawing. Arabic words are drawn one at a time from right to
left, which is safe because joining never crosses a space.

The bitmap route also gives you things the `.ass` route cannot: rounded scrim
corners, per-word scaling that does not affect the neighbours, and full
control of the pixels.

## 5. `Encoding=-1`

The last field of an ASS style line is the legacy charset for SSA-era files.
Set it to `-1` so the text is passed through untouched instead of being run
through a codepage conversion:

```
Style: Cap,Noto Kufi Arabic,84,&H00FFFFFF,&H000000FF,&H00000000,&H6E000000,-1,0,0,0,100,100,0,0,3,16,0,2,60,60,560,-1
```

It changes nothing on a modern build and it removes a whole class of "the
letters changed after the file was saved" problems on older ones.

## 6. Escaping, the boring failure

ASS treats `{`, `}` and `\` as markup. A caption containing any of them must
be escaped (`\{`, `\}`, `\\`) or the renderer eats the rest of the line. In
ffmpeg filter arguments, `:` and `,` and `'` also need escaping, which is why
`arabic_captions.py` copies the `.ass` into a temp directory with a plain
name before handing it to the filter.

## Checklist

* `ass=filename=`, not `subtitles=`
* a font family with Arabic coverage
* RLM where a line could flip (Latin word or digit first)
* `Encoding=-1` in the style
* override tags between words only
* verify with a real frame, not an exit code
