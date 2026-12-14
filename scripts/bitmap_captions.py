#!/usr/bin/env python3
"""
bitmap_captions.py - Arabic captions drawn with Pillow, overlaid with ffmpeg.

Use this when your ffmpeg/libass cannot shape Arabic: letters come out
disconnected, or the line order flips. Instead of asking libass to render
text, every caption chunk is drawn into a PNG by Pillow and overlaid on the
video at its timestamp. Shaping and bidi come from Pillow's Raqm layout
engine (HarfBuzz + FriBidi), so what you see is what the font actually
contains.

    bitmap_captions.py --script script.json --video in.mp4 --out out.mp4

Same script JSON as arabic_captions.py. Needs: ffmpeg, Pillow with Raqm
(`python3 -c "from PIL import features; print(features.check('raqm'))"`).
If Raqm is missing, `pip install arabic-reshaper python-bidi` gives a cruder
fallback that still joins letters.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover
    sys.exit("error: Pillow is required (pip install pillow)")

from arabic_captions import (Chunk, ass_time, line_chunks, load_script,
                             PRESETS, plain_word)

GOLD = (255, 196, 0)


def has_raqm() -> bool:
    try:
        from PIL import features
        return bool(features.check("raqm"))
    except Exception:  # pragma: no cover
        return False


def reshape_fallback(text: str) -> str:
    """Crude joining for Pillow builds without Raqm."""
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
    except ImportError:
        return text
    return get_display(arabic_reshaper.reshape(text))


def resolve_font(family: str, bold: bool = True) -> str:
    """Find a font file for a family name with fontconfig."""
    if os.path.exists(family):
        return family
    match = shutil.which("fc-match")
    if match:
        pattern = f"{family}:style=Bold" if bold else family
        out = subprocess.run([match, "-f", "%{file}", pattern],
                             capture_output=True, text=True).stdout.strip()
        if out and os.path.exists(out):
            return out
    raise SystemExit(
        f"error: no font file found for '{family}'. Pass --font-file /path/to/font.ttf "
        "(for example Noto Kufi Arabic or Cairo from Google Fonts)."
    )


def render_chunk(chunk: Chunk, font_path: str, size: int, scale: float,
                 scrim_alpha: float, use_raqm: bool, rlm: bool) -> Image.Image:
    big = int(round(size * 1.14))
    font = ImageFont.truetype(font_path, size, layout_engine=ImageFont.Layout.RAQM if use_raqm else ImageFont.Layout.BASIC)
    key_font = ImageFont.truetype(font_path, big, layout_engine=ImageFont.Layout.RAQM if use_raqm else ImageFont.Layout.BASIC)
    gap = int(round(size * 0.30))
    pad_x = int(round(size * 0.45))
    pad_y = int(round(size * 0.28))

    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    widths, heights = [], []
    for i, word in enumerate(chunk.words):
        text = reshape_fallback(word) if not use_raqm else word
        f = key_font if i in chunk.keys else font
        widths.append(probe.textlength(text, font=f))
        heights.append(f.getbbox(text)[3] - f.getbbox(text)[1])
    total_w = int(sum(widths) + gap * max(0, len(chunk.words) - 1))
    strip_h = int(max(heights) + pad_y * 2)

    img = Image.new("RGBA", (total_w + pad_x * 2, strip_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    radius = int(round(size * 0.22))
    draw.rounded_rectangle(
        [(0, 0), (img.width - 1, img.height - 1)], radius=radius,
        fill=(0, 0, 0, int(round(255 * scrim_alpha))))

    # Draw right to left: the first word of an Arabic line sits on the right.
    x = img.width - pad_x
    for i, word in enumerate(chunk.words):
        text = reshape_fallback(word) if not use_raqm else word
        f = key_font if i in chunk.keys else font
        colour = GOLD if i in chunk.keys else (255, 255, 255, 255)
        bbox = draw.textbbox((0, 0), text, font=f)
        y = (img.height - (bbox[3] - bbox[1])) / 2 - bbox[1]
        draw.text((x - widths[i] - bbox[0], y), text, font=f, fill=colour)
        x -= widths[i] + gap
    if scale != 1.0:
        img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    return img


def build(args) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        sys.exit("error: ffmpeg not found on PATH")
    script = load_script(args.script)
    width, height = script.get("size", [1080, 1920])
    preset_size, preset_margin, _, _ = PRESETS[args.preset]
    size = args.size or preset_size
    margin_v = args.margin_v if args.margin_v is not None else preset_margin
    use_raqm = has_raqm()
    if not use_raqm:
        print("warning: Pillow has no Raqm; falling back to arabic-reshaper + python-bidi",
              file=sys.stderr)

    font_path = resolve_font(args.font_file or script.get("font", "Noto Naskh Arabic"))
    chunks: list[Chunk] = []
    for line in script.get("lines", []):
        chunks.extend(line_chunks(line, args.min_words, args.max_words, args.max_chars))
    if not chunks:
        sys.exit("error: no caption chunks in the script")

    workdir = tempfile.mkdtemp(prefix="avc-bitmap-")
    try:
        inputs, filters, last = [], [], "[0:v]"
        for i, chunk in enumerate(chunks):
            img = render_chunk(chunk, font_path, size, args.scale,
                               args.scrim_alpha, use_raqm, not args.no_rlm)
            path = os.path.join(workdir, f"cap{i:04d}.png")
            img.save(path)
            inputs += ["-i", path]
            x = (width - img.width) // 2
            y = height - margin_v - img.height
            label = f"[v{i + 1}]"
            filters.append(
                f"{last}[{i + 1}:v]overlay=x={x}:y={y}:"
                f"enable='between(t,{chunk.start:.3f},{chunk.end:.3f})'{label}")
            last = label
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", args.video]
        cmd += inputs
        cmd += ["-filter_complex", ";".join(filters), "-map", last]
        if args.no_audio:
            cmd += ["-an"]
        else:
            cmd += ["-map", "0:a?", "-c:a", "aac", "-b:a", "192k"]
        cmd += ["-c:v", "libx264", "-preset", args.preset_x264, "-crf", str(args.crf),
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", args.out]
        print(f"overlaying {len(chunks)} caption chunks")
        subprocess.run(cmd, check=True)
        print(f"wrote {args.out}")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--script", required=True)
    parser.add_argument("--video", required=True)
    parser.add_argument("--out", default="out.mp4")
    parser.add_argument("--preset", default="shorts", choices=sorted(PRESETS))
    parser.add_argument("--font-file", default=None, help="path to a .ttf/.otf")
    parser.add_argument("--size", type=int, default=None)
    parser.add_argument("--margin-v", type=int, default=None)
    parser.add_argument("--scale", type=float, default=1.0,
                       help="scale the rendered strip (layout is in 1080-wide units)")
    parser.add_argument("--scrim-alpha", type=float, default=0.42)
    parser.add_argument("--min-words", type=int, default=2)
    parser.add_argument("--max-words", type=int, default=4)
    parser.add_argument("--max-chars", type=int, default=16)
    parser.add_argument("--no-rlm", action="store_true")
    parser.add_argument("--crf", type=int, default=20)
    parser.add_argument("--preset-x264", default="medium")
    parser.add_argument("--no-audio", action="store_true")
    args = parser.parse_args(argv)
    build(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
