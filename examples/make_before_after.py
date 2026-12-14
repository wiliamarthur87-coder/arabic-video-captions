#!/usr/bin/env python3
"""Build examples/out/before_after.png: a hand-rolled drawtext caption next to
the same frame rendered by scripts/arabic_captions.py."""

import json
import os
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "examples", "out")
STILL = os.path.join(ROOT, "examples", "stills", "still_1.jpg")
DEMO = os.path.join(OUT, "demo.mp4")
AT = 0.9  # seconds into the demo


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def fc_match(pattern: str) -> str:
    """Ask fontconfig for a font file; empty string when nothing matches."""
    if not shutil.which("fc-match"):
        return ""
    out = subprocess.run(["fc-match", "-f", "%{file}", pattern],
                         capture_output=True, text=True).stdout.strip()
    return out if out and os.path.exists(out) else ""


def find_fonts() -> tuple[str, str]:
    """(font with Arabic coverage, font with Latin coverage).

    Nothing is bundled with this repo: both are resolved from the fonts the
    machine already has. Noto Naskh Arabic and DejaVu Sans are both free
    (OFL / public-domain-ish); install one if the lookup fails.
    """
    arabic = (fc_match("Noto Naskh Arabic:style=Bold")
              or fc_match("Noto Kufi Arabic:style=Bold")
              or fc_match("Cairo:style=Bold")
              or fc_match("sans:lang=ar"))
    latin = fc_match("DejaVu Sans:style=Bold") or fc_match("sans:style=Bold") or arabic
    if not arabic:
        sys.exit("error: no font with Arabic coverage found. Install Noto Naskh "
                 "Arabic or Noto Kufi Arabic (both OFL) and re-run.")
    return arabic, latin


def main() -> int:
    with open(os.path.join(ROOT, "examples", "demo_script.json"), encoding="utf-8") as fh:
        line = json.load(fh)["lines"][0]["text"]

    work = tempfile.mkdtemp(prefix="avc-ba-")
    textfile = os.path.join(work, "line.txt")
    with open(textfile, "w", encoding="utf-8") as fh:
        fh.write(line)

    # A font with Arabic coverage for the drawtext attempt, and a Latin font
    # for the labels (Arabic-only fonts have no Latin glyphs).
    font, label_font_path = find_fonts()
    before = os.path.join(work, "before.png")
    # The naive way: drawtext, one flat size, no scrim, no wrapping, no timing.
    ffmpeg("-i", STILL,
           "-vf", f"scale=1080:1920,drawtext=textfile={textfile}:fontfile={font}:"
                  "fontsize=88:fontcolor=white:x=(w-text_w)/2:y=h-640:"
                  "box=1:boxcolor=black@0.45:boxborderw=16",
           "-frames:v", "1", before)

    after = os.path.join(work, "after.png")
    ffmpeg("-ss", str(AT), "-i", DEMO, "-frames:v", "1", after)

    left, right = Image.open(before).convert("RGB"), Image.open(after).convert("RGB")
    label_h = 96
    canvas = Image.new("RGB", (left.width + right.width, left.height + label_h), (14, 18, 24))
    canvas.paste(left, (0, label_h))
    canvas.paste(right, (left.width, label_h))
    draw = ImageDraw.Draw(canvas)
    label_font = ImageFont.truetype(label_font_path, 46)
    draw.text((40, 24), "BEFORE - ffmpeg drawtext", font=label_font, fill=(255, 120, 120))
    draw.text((left.width + 40, 24), "AFTER - arabic_captions.py", font=label_font, fill=(120, 235, 160))
    draw.line([(left.width, label_h), (left.width, canvas.height)], fill=(60, 70, 84), width=3)
    scale = 1600 / canvas.width
    if scale < 1:
        canvas = canvas.resize((1600, int(canvas.height * scale)), Image.LANCZOS)
    out = os.path.join(OUT, "before_after.png")
    canvas.save(out, optimize=True)
    print("wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
