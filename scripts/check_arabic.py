#!/usr/bin/env python3
"""
check_arabic.py - can this machine render Arabic subtitles correctly?

Renders a sample card with ffmpeg/libass and one with Pillow, then tells you
which caption route to use. The libass check is visual on purpose: without a
reference image there is no reliable automatic pass/fail for shaping, so the
script saves both cards and prints what to look for.

    python3 scripts/check_arabic.py --out /tmp/arabic-check
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

SAMPLE = "النهاردة 14/12 في القاهرة"   # digits + a place name
LATIN_FIRST = "iPhone 15 الجديد في مصر"  # starts with Latin: the RLM case

ASS_TEMPLATE = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 600
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},54,&H00FFFFFF,&H000000FF,&H00000000,&H70000000,-1,0,0,0,100,100,0,0,3,14,0,5,40,40,0,-1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:05.00,Cap,,0,0,0,,{line1}
Dialogue: 0,0:00:00.00,0:00:05.00,Cap,,0,0,0,,{line2}
"""


def run(cmd: list[str]) -> int:
    return subprocess.run(cmd, capture_output=True, text=True).returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default="arabic-check", help="folder for the sample cards")
    parser.add_argument("--font", default="Noto Kufi Arabic")
    parser.add_argument("--font-file", default=None, help="font file for the Pillow card")
    args = parser.parse_args()

    os.makedirs(args.out, exist_ok=True)
    ok = True

    ffmpeg = shutil.which("ffmpeg")
    print(f"ffmpeg: {ffmpeg or 'MISSING'}")
    if not ffmpeg:
        return 1
    filters = subprocess.run([ffmpeg, "-hide_banner", "-filters"],
                             capture_output=True, text=True).stdout
    has_ass = " ass " in filters or " ass\n" in filters
    print(f"libass (ass filter): {'yes' if has_ass else 'NO'}")

    try:
        from PIL import features
        raqm = bool(features.check("raqm"))
    except ImportError:
        raqm = False
    print(f"Pillow Raqm (shaping for bitmap mode): {'yes' if raqm else 'no'}")

    ass_path = os.path.join(args.out, "sample.ass")
    with open(ass_path, "w", encoding="utf-8") as fh:
        fh.write(ASS_TEMPLATE.format(font=args.font, line1=SAMPLE, line2="\u200f" + LATIN_FIRST))

    libass_png = os.path.join(args.out, "libass.png")
    code = run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=0x111820:s=1080x600:d=1",
                "-vf", f"ass=filename={ass_path}", "-frames:v", "1", libass_png])
    print(f"libass card: {'wrote ' + libass_png if code == 0 else 'FAILED'}")

    bitmap_png = None
    if raqm:
        font_file = args.font_file
        if not font_file and shutil.which("fc-match"):
            font_file = subprocess.run(["fc-match", "-f", "%{file}", f"{args.font}:style=Bold"],
                                       capture_output=True, text=True).stdout.strip()
        if font_file and os.path.exists(font_file):
            from PIL import Image, ImageDraw, ImageFont
            img = Image.new("RGB", (1080, 220), (17, 24, 32))
            draw = ImageDraw.Draw(img)
            font = ImageFont.truetype(font_file, 58, layout_engine=ImageFont.Layout.RAQM)
            draw.text((40, 80), SAMPLE, font=font, fill=(255, 255, 255))
            bitmap_png = os.path.join(args.out, "pillow.png")
            img.save(bitmap_png)
            print(f"Pillow card: wrote {bitmap_png}")

    print()
    print("Open the cards and check two things:")
    print("  1. Are the Arabic letters joined? If they are separate shapes, libass")
    print("     cannot shape here: use scripts/bitmap_captions.py.")
    print("  2. Does the second line start on the right with 'iPhone 15'? If the")
    print("     Latin words sit on the left, the paragraph direction flipped.")
    print()
    print("If libass looks wrong, the fixes are: use the ass= filter rather than")
    print("subtitles=, keep the RLM prefix, and fall back to bitmap captions.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
