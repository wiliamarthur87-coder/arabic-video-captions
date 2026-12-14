# arabic-video-captions

An agent skill and a small set of command-line scripts for making vertical
short videos out of still images, with **Arabic (RTL) captions burned into the
picture** that actually render correctly.

Two things live here, and you can use either on its own:

1. **Arabic captions burned into video.** Word-timed chunks of 2-4 words, the
   keyword of the line scaled up and turned gold, a scrim behind the text, and
   optional info labels (place / date / name). The part that usually breaks,
   right-to-left shaping in `libass`, is handled and documented.
2. **Motion from still images.** Ken Burns push in / pull out, punch-in on the
   beat, two-layer parallax, transitions between shots, and cuts that land on
   sentence boundaries instead of a fixed grid.

![before and after](examples/out/before_after.png)

*Left: the naive route, one flat `drawtext` line running off both edges with
no scrim. Right: `arabic_captions.py` at the same moment, 2-4 words per chunk
with a scrim, the keyword in gold, plus an info label.*

The full demo clip: [`examples/out/demo.mp4`](examples/out/demo.mp4) (10.8 s,
1080x1920) and a lighter [`examples/out/demo.gif`](examples/out/demo.gif).

## Quick start

```bash
# 1. a video from stills, with cuts on the sentence boundaries of the script
python3 scripts/still_motion.py build \
  --script examples/demo_script.json \
  --images examples/stills/still_1.jpg,examples/stills/still_2.jpg \
  --out motion.mp4

# 2. captions from the same script
python3 scripts/arabic_captions.py build \
  --script examples/demo_script.json --ass-out captions.ass

# 3. burn them in (soft gradient scrim behind the text)
python3 scripts/arabic_captions.py burn \
  --video motion.mp4 --ass captions.ass --out out.mp4 --band
```

`build` + `burn` in one command: `arabic_captions.py all --script ... --video ... --out ...`

If Arabic comes out as boxes or disconnected letters on your machine, run
`python3 scripts/check_arabic.py` and use the bitmap route:

```bash
python3 scripts/bitmap_captions.py --script examples/demo_script.json \
  --video motion.mp4 --out out.mp4
```

## Requirements

* `ffmpeg` and `ffprobe` on `PATH` (with `libass`; `ffmpeg -filters | grep ass`)
* Python 3.9+
* `Pillow` for the bitmap caption route (`pip install pillow`), with Raqm for
  correct shaping. Without Raqm it falls back to `arabic-reshaper` + `python-bidi`.
* An Arabic font installed. [Noto Kufi Arabic](https://fonts.google.com/noto/specimen/Noto+Kufi+Arabic),
  [Noto Naskh Arabic](https://fonts.google.com/noto/specimen/Noto+Naskh+Arabic)
  and [Cairo](https://fonts.google.com/specimen/Cairo) are all free (OFL).

## What is in here

```
scripts/
  arabic_captions.py    script JSON -> .ass -> burned into video
  bitmap_captions.py    same input, captions drawn with Pillow and overlaid
  still_motion.py       stills -> ken burns / punch / parallax + transitions
  check_arabic.py       does this machine shape Arabic correctly?
examples/
  demo_script.json      the caption script used by the demo
  shots.json            an explicit shot list (with a parallax shot)
  stills/               the stills and one transparent foreground layer
  make_demo.sh          rebuilds every asset in examples/out
  make_before_after.py  rebuilds the before/after image
  out/                  demo.mp4, demo.gif, before_after.png
docs/
  arabic-rtl-in-libass.md   the RTL problem and the four fixes
  caption-style.md          chunking, keyword, scrim, safe zone
  motion.md                 the camera moves and how cuts are timed
  troubleshooting.md        boxes, disconnected letters, flipped lines
SKILL.md                  when an agent should reach for this, and how
```

## The short version of the Arabic problem

`libass` only shapes Arabic when it is built with HarfBuzz and FriBidi, and
even then a few things have to be right:

* a line that opens with a Latin word or a digit gets **RLM** (`U+200F`) so
  its paragraph direction does not flip;
* the style line carries **`Encoding=-1`**;
* override tags (`\c`, `\fscx`, `\t`) go **between words, never inside one**,
  or the letters stop joining;
* use the **`ass=`** filter, not `subtitles=`: on some builds `subtitles=`
  renders Arabic as empty boxes while `ass=` is fine;
* if the build cannot shape at all, draw the captions with Pillow and overlay
  them, which is what `bitmap_captions.py` does.

Details and the reproductions: [docs/arabic-rtl-in-libass.md](docs/arabic-rtl-in-libass.md).

---

## القسم العربي

أداة لإنتاج شورتس رأسية من صور ثابتة، بكابشن عربي محروق على الفيديو بيطلع
مظبوط: حروف متصلة، ترتيب من اليمين للشمال، الكلمة المفتاحية بتكبر وتبقى
ذهبي، وسكريم ورا النص.

**فيه حاجتين، كل واحدة تشتغل لوحدها:**

1. **الكابشن العربي المحروق** (`arabic_captions.py`): بياخد ملف سكريبت JSON
   فيه الأسطر وتوقيتاتها، ويطلّع ملف `.ass` ويحرقه على الفيديو. تقسيم
  ٢-٤ كلمات في المرة، والكلمة المفتاحية بتكبر وتبقى ذهبي، وسكريم ورا النص،
   وعناصر معلومات (مكان/تاريخ/اسم) لو حبيت.
2. **الموشن من الصور الثابتة** (`still_motion.py`): Ken Burns، punch-in،
   parallax بطبقتين، انتقالات، والقطع على حدود الجُمل بدل شبكة ثابتة.

**الحل التقني لمشكلة العربي في ffmpeg/libass:**

* السطر اللي بيبدأ بكلمة إنجليزي أو رقم بياخد **RLM** (`U+200F`) قدامه عشان
  اتجاهه ميتقلبش.
* الـ style فيه **`Encoding=-1`**.
* تاجات التنسيق بتتحط **بين الكلمات بس**، مش جوه الكلمة، وإلا الحروف بتفك.
* استخدم فلتر **`ass=`** مش `subtitles=`: في بعض النسخ `subtitles=` بيطلع
  العربي مربعات فاضية و`ass=` بيطلع مظبوط.
* لو النسخة أصلاً مش بتشكّل العربي، ارسم الكابشن بـ Pillow وحطه بـ overlay:
  ده اللي بيعمله `bitmap_captions.py`.

**التشغيل:**

```bash
python3 scripts/still_motion.py build --script examples/demo_script.json \
  --images examples/stills/still_1.jpg,examples/stills/still_2.jpg --out motion.mp4

python3 scripts/arabic_captions.py all --script examples/demo_script.json \
  --video motion.mp4 --out out.mp4 --band
```

ولو العربي طالع مربعات: `python3 scripts/check_arabic.py` وبعده استخدم
`scripts/bitmap_captions.py`.

**المتطلبات:** ffmpeg فيه libass، وبايثون ٣، وPillow لو هتستخدم مسار
الصور، وخط عربي زي Noto Kufi Arabic أو Cairo.

الترخيص MIT: استخدمه وعدّل فيه براحتك.
