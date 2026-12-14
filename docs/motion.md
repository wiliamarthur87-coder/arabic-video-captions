# Motion from still images

`scripts/still_motion.py` turns a handful of stills into a moving sequence. It
is not animation: it is camera movement, timing and cuts, which is enough to
stop a still from reading as a slideshow.

## The three moves

**kenburns** - a slow zoom over the whole shot, with an optional sideways pan.
The default reaches 1.14x. Under about 1.06x the movement is invisible; over
about 1.25x it starts to look like a crop rather than a camera.

```json
{"image": "a.jpg", "start": 0.0, "end": 2.2, "motion": "kenburns", "zoom": "in", "pan": "right"}
```

`zoom` is `in` or `out`. `pan` is `left`, `right`, `up`, `down` or `none`.
Zoom in while panning right, or zoom out while panning left: the two motions
then reinforce each other instead of fighting.

**punch** - a fast zoom in the first `--punch-seconds` (0.4 s) and then a
hold. Use it on the shot that carries the turn of the scene, not on every
shot. Two punches in a row read as a stutter.

```json
{"image": "b.jpg", "start": 2.2, "end": 4.3, "motion": "punch"}
```

**parallax** - the background pushes in slowly while a transparent foreground
layer drifts the other way. This is the move that reads as depth, and it needs
one extra file: a cut-out PNG with alpha.

```json
{"image": "c.jpg", "start": 4.3, "end": 6.4, "motion": "parallax",
 "pan": "left", "fg": "c_fg.png"}
```

Without an `fg`, the shot falls back to a ken burns push. Make the foreground
the near subject (a branch, a railing, a rock edge) and keep it dark or soft;
a sharp foreground competes with the captions.

## Why the movement wobbles, and the fix

`zoompan` computes its crop on integer pixels. Feed it a 1080-wide frame and a
0.0008-per-frame zoom, and the result shimmers: the crop moves in whole pixels
while the zoom moves in fractions.

The fix is to give it far more pixels than it needs. Every clip is scaled to
4x the output size, cropped to the output aspect, and only then zoomed:

```
scale=4320:7680:force_original_aspect_ratio=increase:flags=lanczos,
crop=4320:7680,
zoompan=z='1+(0.14)*on/66':x='...':y='...':d=66:s=1080x1920:fps=30
```

Do not crop to the output size *before* the zoom: that throws away most of the
picture and you end up looking at a 4x blow-up of the centre of the frame.

## Cuts on sentences, not on a grid

A fixed 2-second grid cuts mid-word and makes the whole thing feel mechanical.
Pass the same script JSON the captions use and each cut lands on a line
boundary:

```bash
python3 scripts/still_motion.py build --script script.json \
  --images a.jpg,b.jpg,c.jpg --out motion.mp4
```

Images are cycled in order, and motion / zoom / pan are cycled so that no two
neighbouring shots move the same way.

The explicit `shots.json` form does the same thing by hand: set each shot's
`start`/`end` to the script line's `start`/`end`.

## Transitions

```json
"transition": {"type": "fade", "duration": 0.25}
```

`cut` (default), `fade`, `slideleft`, `slideright`, `slideup`, `slidedown`,
`wipeleft`, `wiperight`, `circleopen`, `dissolve`, `smoothleft`.

**Timing caveat.** An `xfade` join shortens the timeline by the transition
length. Five shots of 2.2 s with 0.25 s fades come out at 10.0 s, not 11.0 s,
and captions timed to the original script drift later and later. Two ways to
handle it:

* use `cut` when the captions are timed to the script (this is what the demo
  does);
* or extend every shot's `end` by the transition length so the final timeline
  lands back on the script timings.

## Audio

`still_motion.py` renders silent video. Either mux it in:

```bash
python3 scripts/still_motion.py build --shots shots.json --out motion.mp4 --audio voice.wav
```

or add it later with ffmpeg. If you are adding narration, render the motion
first, burn the captions second, and mux the audio last: the caption timings
are already relative to the timeline, so nothing shifts.

## Export targets

1080x1920, 30 fps, `-crf 18` for the intermediate clips and `-crf 20` for the
final. Vertical short platforms re-encode everything anyway; going below crf
18 on the intermediate only makes the files bigger.
