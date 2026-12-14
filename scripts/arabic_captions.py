#!/usr/bin/env python3
"""
arabic_captions.py - burned-in Arabic (RTL) captions for vertical video.

    build   turn a script JSON into a styled .ass subtitle file
    burn    render that .ass onto a video with ffmpeg + libass
    all     build then burn

Why this exists
---------------
libass shapes Arabic correctly only when it is built with HarfBuzz and
FriBidi. Builds without them show disconnected letters or a reversed line
order. This tool keeps one source of truth (the script JSON) and renders it
the fast way (.ass, with the RLM and encoding fixes below) while
scripts/bitmap_captions.py covers builds where libass cannot shape at all.

Two fixes are applied to every line by default:

  * RLM (U+200F) at the start of each line, so the paragraph direction stays
    right-to-left even when a line opens with a Latin word, a digit or
    punctuation.
  * Encoding -1 in the style line, so libass does not run the text through a
    legacy charset conversion.

Override tags are only ever placed between words, never inside one: a tag
splits the text into separate shaping runs, and splitting inside an Arabic
word breaks the letter joining.

Script JSON
-----------
{
  "size": [1080, 1920],
  "fps": 30,
  "font": "Noto Naskh Arabic",
  "lines": [
    {"start": 0.0, "end": 2.4, "text": "أول سطر من السكريبت", "keyword": "أول"},
    {"start": 2.4, "end": 5.1, "text": "وتاني سطر بيوضح الفكرة", "keyword": "الفكرة",
     "words": [{"text": "وتاني", "start": 2.4, "end": 2.7}]}
  ],
  "info": [
    {"start": 1.0, "end": 4.0, "title": "المكان", "subtitle": "14 ديسمبر"}
  ]
}

`start`/`end` are seconds. `keyword` is optional; that word (or those words)
is scaled up and turned gold. `words` is optional per-word timing; without it
the line's duration is split across its words by character count.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field

RLM = "\u200f"
ARABIC_MARKS = "\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640"
TRIM_CHARS = "،.,!?؟:;\"'()[]{}«»…"

DEFAULT_SCRIPT = {
    "size": [1080, 1920],
    "fps": 30,
    "font": "Noto Kufi Arabic",
    "lines": [],
}

PRESETS = {
    # name: (font size, margin bottom, gold, box alpha)
    "shorts": (84, 560, "&H00C4FF&", "6E"),
    "shorts-big": (100, 520, "&H00C4FF&", "6E"),
    "landscape": (56, 120, "&H00C4FF&", "6E"),
}


# --------------------------------------------------------------------------- #
# text helpers
# --------------------------------------------------------------------------- #

def ass_time(seconds: float) -> str:
    if seconds < 0:
        seconds = 0.0
    cs = int(round(seconds * 100))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def ass_escape(text: str) -> str:
    """Escape characters that ASS treats as markup."""
    text = text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
    return text.replace("\n", "\\N")


def plain_word(word: str) -> str:
    """Strip diacritics, tatweel and surrounding punctuation for matching."""
    word = re.sub(f"[{ARABIC_MARKS}]", "", word)
    return word.strip(TRIM_CHARS).strip()


def needs_rlm(text: str) -> bool:
    """True when a line's first strong character would not already set RTL.

    A line that opens with an Arabic letter already reads right to left; one
    that opens with a Latin word, a digit or punctuation can flip, and that is
    where the RLM prefix earns its keep.
    """
    for ch in text.lstrip():
        if ch.isdigit() or ("a" <= ch.lower() <= "z"):
            return True
        code = ord(ch)
        if 0x0590 <= code <= 0x08FF or 0xFB1D <= code <= 0xFEFF:  # Hebrew/Arabic blocks
            return False
        if ch.isalpha():
            return True
    return False


def keyword_indices(words: list[str], keyword: str | None) -> set[int]:
    if not keyword:
        return set()
    target = [plain_word(w) for w in keyword.split()]
    target = [w for w in target if w]
    if not target:
        return set()
    plain = [plain_word(w) for w in words]
    hits: set[int] = set()
    n = len(target)
    for i in range(len(plain) - n + 1):
        if plain[i:i + n] == target:
            hits.update(range(i, i + n))
    return hits


# --------------------------------------------------------------------------- #
# chunking and timing
# --------------------------------------------------------------------------- #

@dataclass
class Chunk:
    start: float
    end: float
    words: list[str]
    keys: set[int] = field(default_factory=set)


def group_words(words: list[str], min_words: int, max_words: int,
                max_chars: int) -> list[list[str]]:
    """Split a line into caption chunks of min_words..max_words words.

    Cuts are greedy: a chunk closes when it reaches max_words or max_chars,
    and a trailing chunk of one word is merged into the previous chunk so no
    orphan word flashes alone.
    """
    groups: list[list[str]] = []
    current: list[str] = []
    for word in words:
        current.append(word)
        chars = sum(len(w) + 1 for w in current)
        if len(current) >= max_words or (len(current) >= min_words and chars >= max_chars):
            groups.append(current)
            current = []
    if current:
        if groups and len(current) < min_words:
            groups[-1].extend(current)
        else:
            groups.append(current)
    return groups


def line_chunks(line: dict, min_words: int, max_words: int, max_chars: int) -> list[Chunk]:
    words = [w for w in str(line.get("text", "")).split() if w]
    if not words:
        return []
    start = float(line.get("start", 0.0))
    end = float(line.get("end", start + 0.4 * len(words)))
    if end <= start:
        end = start + 0.4 * len(words)
    keys = keyword_indices(words, line.get("keyword"))

    per_word = line.get("words") or []
    if len(per_word) == len(words) and per_word:
        groups: list[list[int]] = []
        current: list[int] = []
        for i, word in enumerate(words):
            current.append(i)
            chars = sum(len(words[j]) + 1 for j in current)
            if len(current) >= max_words or (len(current) >= min_words and chars >= max_chars):
                groups.append(current)
                current = []
        if current:
            if groups and len(current) < min_words:
                groups[-1].extend(current)
            else:
                groups.append(current)
        chunks = []
        for group in groups:
            g_start = float(per_word[group[0]].get("start", start))
            g_end = float(per_word[group[-1]].get("end", g_start + 0.4 * len(group)))
            chunks.append(Chunk(g_start, g_end, [words[i] for i in group],
                                {i - group[0] for i in group if i in keys}))
        return chunks

    groups = group_words(words, min_words, max_words, max_chars)
    weights = [sum(len(w) + 1 for w in g) for g in groups]
    total = float(sum(weights)) or 1.0
    chunks: list[Chunk] = []
    t = start
    offset = 0
    for group, weight in zip(groups, weights):
        span = (end - start) * weight / total
        g_keys = {i - offset for i in range(offset, offset + len(group)) if i in keys}
        chunks.append(Chunk(t, min(t + span, end), group, g_keys))
        t += span
        offset += len(group)
    return chunks


# --------------------------------------------------------------------------- #
# ASS output
# --------------------------------------------------------------------------- #

def style_line(name: str, font: str, size: int, primary: str, gold: str,
               border_style: int, outline: int, back_alpha: str, align: int,
               margin_l: int, margin_r: int, margin_v: int,
               bold: int = 0, shadow: int = 0, spacing: float = 0,
               encoding: int = -1) -> str:
    # BorderStyle 3 = opaque box sized to the text, which is the scrim.
    back = f"&H{back_alpha}000000"
    return (
        f"Style: {name},{font},{size},{primary},&H000000FF,&H00000000,{back},"
        f"{bold},0,0,0,100,100,{spacing},0,{border_style},{outline},{shadow},"
        f"{align},{margin_l},{margin_r},{margin_v},{encoding}"
    )


def build_ass(script: dict, args) -> str:
    width, height = script.get("size", DEFAULT_SCRIPT["size"])
    font = args.font or script.get("font", DEFAULT_SCRIPT["font"])
    preset_size, preset_margin, gold, alpha = PRESETS[args.preset]
    size = args.size or preset_size
    margin_v = args.margin_v if args.margin_v is not None else preset_margin
    if args.scrim_alpha is not None:
        alpha = f"{int(round((1.0 - args.scrim_alpha) * 255)):02X}"
    border_style = 3 if args.scrim == "box" else 1
    outline = args.outline if border_style == 3 else max(2, size // 14)

    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
        style_line("Cap", font, size, "&H00FFFFFF", gold, border_style, outline,
                   alpha, 2, 60, 60, margin_v, bold=-1),
        style_line("InfoTitle", font, int(size * 0.52), "&H00FFFFFF", gold, 3,
                   max(10, size // 8), alpha, 8, 80, 80, max(120, margin_v - 40),
                   bold=-1),
        style_line("InfoSub", font, int(size * 0.40), "&H00D0D0D0", gold, 3,
                   max(10, size // 10), alpha, 8, 80, 80, max(90, margin_v - 40),
                   bold=0),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    events: list[str] = []
    min_words = args.min_words
    max_words = args.max_words
    max_chars = args.max_chars
    for line in script.get("lines", []):
        for chunk in line_chunks(line, min_words, max_words, max_chars):
            body = []
            for i, word in enumerate(chunk.words):
                escaped = ass_escape(word)
                if i in chunk.keys:
                    # Tags sit between words only. Growth and gold, then a
                    # reset so the rest of the chunk stays in the base style.
                    body.append(
                        "{\\fscx100\\fscy100\\c" + gold +
                        "\\t(0,%d,\\fscx114\\fscy114)}%s{\\r}" % (args.key_grow_ms, escaped)
                    )
                else:
                    body.append(escaped)
            text = " ".join(body)
            plain = " ".join(chunk.words)
            if args.rlm == "always" or (args.rlm == "auto" and needs_rlm(plain)):
                text = RLM + text
            fade = "{\\fad(%d,%d)}" % (args.fade_in_ms, args.fade_out_ms)
            events.append(
                f"Dialogue: 0,{ass_time(chunk.start)},{ass_time(chunk.end)},Cap,,0,0,0,,{fade}{text}"
            )

    for item in script.get("info", []):
        start = float(item.get("start", 0.0))
        end = float(item.get("end", start + 3.0))
        title = item.get("title", "")
        subtitle = item.get("subtitle", "")
        if title:
            events.append(
                f"Dialogue: 1,{ass_time(start)},{ass_time(end)},InfoTitle,,0,0,0,,"
                f"{{\\fad(200,200)}}{RLM if args.rlm != 'never' and needs_rlm(title) else ''}{ass_escape(title)}"
            )
        if subtitle:
            events.append(
                f"Dialogue: 1,{ass_time(start)},{ass_time(end)},InfoSub,,0,0,0,,"
                f"{{\\fad(200,200)}}{RLM if args.rlm != 'never' and needs_rlm(subtitle) else ''}{ass_escape(subtitle)}"
            )

    return "\n".join(header + events) + "\n"


# --------------------------------------------------------------------------- #
# ffmpeg
# --------------------------------------------------------------------------- #

def require(binary: str) -> str:
    path = shutil.which(binary)
    if not path:
        sys.exit(f"error: {binary} not found on PATH")
    return path


def escape_filter_path(path: str) -> str:
    # ffmpeg filter arguments: escape \ : ' and ,
    out = path.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    return out.replace(",", "\\,")


def probe_size(video: str) -> tuple[int, int]:
    out = subprocess.run(
        [require("ffprobe"), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", video],
        capture_output=True, text=True, check=True).stdout.strip()
    width, height = out.split("x")[:2]
    return int(width), int(height)


def make_scrim(path: str, width: int, band_px: int, strength: float) -> None:
    """A soft bottom-up black gradient, generated with ffmpeg (no assets)."""
    expr = f"255*{strength:.3f}*pow(Y/{band_px},1.4)"
    subprocess.run(
        [require("ffmpeg"), "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", f"color=c=black:s={width}x{band_px}:d=1",
         "-vf", f"format=rgba,geq=r=0:g=0:b=0:a='{expr}'",
         "-frames:v", "1", path, "-y"], check=True)


def burn(args) -> None:
    require("ffmpeg")
    if not args.ass:
        sys.exit("error: --ass is required when burning a video")
    workdir = tempfile.mkdtemp(prefix="avc-")
    try:
        # Copy to a plain name inside the temp dir: no spaces, no colons in
        # the path handed to the filter.
        ass_copy = os.path.join(workdir, "captions.ass")
        shutil.copyfile(args.ass, ass_copy)
        sub = f"ass=filename={escape_filter_path(ass_copy)}"
        if args.fontsdir:
            sub += f":fontsdir={escape_filter_path(os.path.abspath(args.fontsdir))}"

        cmd = [require("ffmpeg"), "-hide_banner", "-y", "-i", args.video]
        if args.band:
            width, height = probe_size(args.video)
            band_px = max(120, int(height * args.band_height))
            scrim = os.path.join(workdir, "scrim.png")
            make_scrim(scrim, width, band_px, args.band_alpha)
            cmd += ["-i", scrim]
            graph = f"[0:v][1:v]overlay=0:main_h-overlay_h,{sub}[v]"
            cmd += ["-filter_complex", graph, "-map", "[v]"]
            if not args.no_audio:
                cmd += ["-map", "0:a?"]
        else:
            cmd += ["-vf", sub]
            if not args.no_audio:
                cmd += ["-map", "0:a?"]

        if args.copy_audio:
            cmd += ["-c:a", "copy"]
        else:
            cmd += ["-c:a", "aac", "-b:a", "192k"]
        cmd += ["-c:v", "libx264", "-preset", args.preset_x264, "-crf", str(args.crf),
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", args.out]
        print("+", " ".join(cmd))
        subprocess.run(cmd, check=True)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def load_script(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    for key, value in DEFAULT_SCRIPT.items():
        data.setdefault(key, value)
    return data


def cmd_build(args) -> None:
    script = load_script(args.script)
    text = build_ass(script, args)
    with open(args.ass_out, "w", encoding="utf-8") as fh:
        fh.write(text)
    chunks = text.count("Dialogue: 0,")
    infos = text.count("Dialogue: 1,")
    print(f"wrote {args.ass_out}: {chunks} caption chunks, {infos} info events")


def cmd_all(args) -> None:
    cmd_build(args)
    args.ass = args.ass_out
    burn(args)


def add_build_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--script", required=True, help="script JSON")
    p.add_argument("--ass-out", default="captions.ass", help="output .ass path")
    p.add_argument("--preset", default="shorts", choices=sorted(PRESETS))
    p.add_argument("--font", default=None, help="font family (default: from script JSON)")
    p.add_argument("--size", type=int, default=None, help="caption font size")
    p.add_argument("--margin-v", type=int, default=None,
                   help="distance from the bottom, in pixels")
    p.add_argument("--min-words", type=int, default=2)
    p.add_argument("--max-words", type=int, default=4)
    p.add_argument("--max-chars", type=int, default=16,
                   help="soft limit on characters per chunk")
    p.add_argument("--scrim", default="box", choices=["box", "none"],
                   help="per-chunk box behind the text")
    p.add_argument("--scrim-alpha", type=float, default=None,
                   help="0 transparent .. 1 opaque (default 0.38)")
    p.add_argument("--outline", type=int, default=16, help="box padding when --scrim box")
    p.add_argument("--rlm", default="auto", choices=["auto", "always", "never"],
                   help="U+200F prefix: auto (only when the line could flip), always, never")
    p.add_argument("--fade-in-ms", type=int, default=90)
    p.add_argument("--fade-out-ms", type=int, default=70)
    p.add_argument("--key-grow-ms", type=int, default=150,
                   help="time the keyword takes to reach its final size")


def add_burn_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--video", required=True, help="input video")
    p.add_argument("--ass", default=None, help=".ass file to burn in (not needed with the all subcommand)")
    p.add_argument("--out", default="out.mp4")
    p.add_argument("--fontsdir", default=None, help="extra font directory")
    p.add_argument("--band", action="store_true",
                   help="add a soft full-width gradient scrim behind the captions")
    p.add_argument("--band-alpha", type=float, default=0.75,
                   help="opacity of the gradient scrim at the very bottom")
    p.add_argument("--band-height", type=float, default=0.45,
                   help="scrim height as a fraction of the frame height")
    p.add_argument("--crf", type=int, default=20)
    p.add_argument("--preset-x264", default="medium")
    p.add_argument("--no-copy-audio", dest="copy_audio", action="store_false",
                   help="re-encode audio instead of copying it")
    p.add_argument("--no-audio", action="store_true",
                   help="output a video with no audio stream")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="script JSON -> .ass")
    add_build_args(p_build)
    p_build.set_defaults(func=cmd_build)

    p_burn = sub.add_parser("burn", help="burn an .ass into a video")
    add_burn_args(p_burn)
    p_burn.set_defaults(func=burn)

    p_all = sub.add_parser("all", help="build then burn")
    add_build_args(p_all)
    add_burn_args(p_all)
    p_all.set_defaults(func=cmd_all)

    args = parser.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
