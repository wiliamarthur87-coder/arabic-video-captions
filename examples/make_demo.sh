#!/usr/bin/env bash
# Rebuild every asset in examples/out from the stills in examples/stills.
# Needs: ffmpeg, python3, Pillow.
set -euo pipefail
cd "$(dirname "$0")/.."

OUT=examples/out
mkdir -p "$OUT"

echo "1/4 motion from stills"
python3 scripts/still_motion.py build --shots examples/shots.json --out "$OUT/motion.mp4"

echo "2/4 captions"
python3 scripts/arabic_captions.py build --script examples/demo_script.json --ass-out "$OUT/captions.ass"
python3 scripts/arabic_captions.py burn --video "$OUT/motion.mp4" --ass "$OUT/captions.ass" \
  --out "$OUT/demo.mp4" --band --crf 24

echo "3/4 gif"
ffmpeg -hide_banner -loglevel error -y -t 6 -i "$OUT/demo.mp4" \
  -vf "fps=10,scale=300:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer" \
  "$OUT/demo.gif"

echo "4/4 before/after"
python3 examples/make_before_after.py

rm -f "$OUT/captions.ass" "$OUT/motion.mp4"
ls -la "$OUT"
