#!/usr/bin/env python3
"""
still_motion.py - turn still images into a moving vertical video.

    build   shots JSON (or a caption script) -> mp4 with real camera motion

What it does
------------
* kenburns  - slow push in / pull out with an optional sideways pan
* punch     - fast zoom at the start of the shot, then hold
* parallax  - background and a transparent foreground layer drift at
              different speeds
* transitions between shots (hard cut, fade, slide, wipe, circle, ...)
* sentence-aligned cuts: point it at the same script JSON the captions use
  and every cut lands on a sentence boundary

Every clip is rendered at 4x the output width before the zoom, which is what
keeps ffmpeg's zoompan from wobbling pixel by pixel.

Shots JSON
----------
{
  "size": [1080, 1920],
  "fps": 30,
  "transition": {"type": "fade", "duration": 0.25},
  "shots": [
    {"image": "a.png", "start": 0.0, "end": 2.2, "motion": "kenburns",
     "zoom": "in", "pan": "right"},
    {"image": "b.png", "start": 2.2, "end": 4.3, "motion": "punch", "zoom": "in"},
    {"image": "c.png", "start": 4.3, "end": 6.4, "motion": "parallax",
     "fg": "c_fg.png", "pan": "left"}
  ]
}

`start`/`end` are seconds on the final timeline. Shot durations may overlap
only by the transition length; keep them back to back and let the transition
do the blending.

Sentence-aligned mode
---------------------
    still_motion.py build --script script.json \
        --images a.png,b.png,c.png --out motion.mp4

One shot per script line, images cycled in order, motion and pan cycled so no
two neighbouring shots move the same way.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

DEFAULT_SIZE = [1080, 1920]
DEFAULT_FPS = 30
MOTIONS = ["kenburns", "punch", "parallax"]
PANS = ["right", "left", "up", "down", "none"]
XFADE_TYPES = ["fade", "slideleft", "slideright", "slideup", "slidedown",
               "wipeleft", "wiperight", "circleopen", "dissolve", "smoothleft"]


def require(binary: str) -> str:
    path = shutil.which(binary)
    if not path:
        sys.exit(f"error: {binary} not found on PATH")
    return path


def probe_size(path: str) -> tuple[int, int]:
    out = subprocess.run(
        [require("ffprobe"), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", path],
        capture_output=True, text=True, check=True).stdout.strip()
    width, height = out.split("x")[:2]
    return int(width), int(height)


def zoompan_expr(motion: str, zoom: str, pan: str, frames: int,
                 zoom_max: float, punch_frames: int) -> str:
    """z/x/y expressions for one shot."""
    if motion == "punch":
        z = f"if(lte(on,{punch_frames}),1+({zoom_max}-1)*on/{punch_frames},{zoom_max})"
    elif zoom == "out":
        z = f"{zoom_max}-({zoom_max}-1)*on/{frames}"
    else:
        z = f"1+({zoom_max}-1)*on/{frames}"

    # Pan is expressed on the zoomed frame: travel across the slack the zoom
    # creates. Centred by default.
    if pan == "right":
        x = "iw/2-(iw/zoom/2)+(iw-iw/zoom)*0.5*on/%d" % frames
    elif pan == "left":
        x = "iw/2-(iw/zoom/2)-(iw-iw/zoom)*0.5*on/%d" % frames
    else:
        x = "iw/2-(iw/zoom/2)"
    if pan == "down":
        y = "ih/2-(ih/zoom/2)+(ih-ih/zoom)*0.5*on/%d" % frames
    elif pan == "up":
        y = "ih/2-(ih/zoom/2)-(ih-ih/zoom)*0.5*on/%d" % frames
    else:
        y = "ih/2-(ih/zoom/2)"
    return f"z='{z}':x='{x}':y='{y}'"


def render_shot(shot: dict, size, fps: int, workdir: str, index: int,
                zoom_max: float, punch_seconds: float) -> tuple[str, float]:
    width, height = size
    frames = max(2, int(round((shot["end"] - shot["start"]) * fps)))
    motion = shot.get("motion", "kenburns")
    zoom = shot.get("zoom", "in")
    pan = shot.get("pan", "none")
    out = os.path.join(workdir, f"shot{index:03d}.mp4")

    if motion == "parallax" and shot.get("fg"):
        # Background: slow push in. Foreground: a transparent cut-out that
        # drifts the opposite way, which reads as depth.
        drift = int(width * 0.06)
        direction = -1 if pan in ("left", "none") else 1
        graph = (
            f"[0:v]scale={width * 4}:{height * 4}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={width * 4}:{height * 4},"
            f"zoompan={zoompan_expr('kenburns', zoom, 'none', frames, 1.08, 1)}:"
            f"d={frames}:s={width}x{height}:fps={fps},setsar=1[bg];"
            f"[1:v]scale=-2:{int(height * 0.62)}:force_original_aspect_ratio=decrease[fg];"
            f"[bg][fg]overlay=x='(main_w-overlay_w)/2+{direction}*{drift}*(t/{max(0.1, frames / fps)})':"
            f"y='main_h-overlay_h-{int(height * 0.06)}':eval=frame,"
            f"setsar=1[v]"
        )
        cmd = [require("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
               "-i", shot["image"], "-i", shot["fg"],
               "-filter_complex", graph, "-map", "[v]",
               "-frames:v", str(frames), "-r", str(fps),
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
               "-pix_fmt", "yuv420p", out]
        subprocess.run(cmd, check=True)
        return out, frames / fps

    if motion == "punch":
        punch_frames = max(2, int(round(punch_seconds * fps)))
        expr = zoompan_expr("punch", "in", "none", frames, zoom_max, punch_frames)
    else:
        expr = zoompan_expr("kenburns", zoom, pan, frames, zoom_max, 1)

    # Scale so the frame covers 4x the output size, crop to the output aspect,
    # then let zoompan move inside that. Cropping to the output size first
    # would throw away most of the picture before the zoom even starts.
    graph = (
        f"scale={width * 4}:{height * 4}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={width * 4}:{height * 4},"
        f"zoompan={expr}:d={frames}:s={width}x{height}:fps={fps},"
        f"setsar=1"
    )
    cmd = [require("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
           "-i", shot["image"], "-vf", graph,
           "-frames:v", str(frames), "-r", str(fps),
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
           "-pix_fmt", "yuv420p", out]
    subprocess.run(cmd, check=True)
    return out, frames / fps


def concat_hard(clips: list[str], out: str, workdir: str) -> None:
    listing = os.path.join(workdir, "concat.txt")
    with open(listing, "w", encoding="utf-8") as fh:
        for clip in clips:
            fh.write(f"file '{clip}'\n")
    subprocess.run([require("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "concat", "-safe", "0", "-i", listing,
                    "-c", "copy", out], check=True)


def concat_xfade(clips: list[str], durations: list[float], out: str,
                 transition: dict) -> None:
    kind = transition.get("type", "fade")
    length = float(transition.get("duration", 0.25))
    if kind not in XFADE_TYPES:
        sys.exit(f"error: unknown transition '{kind}'. Try one of: {', '.join(XFADE_TYPES)}")
    args = [require("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y"]
    for clip in clips:
        args += ["-i", clip]
    graph = []
    offset = 0.0
    last = "[0:v]"
    for i in range(1, len(clips)):
        offset += durations[i - 1] - length
        label = f"[x{i}]"
        graph.append(
            f"{last}[{i}:v]xfade=transition={kind}:duration={length:.3f}:"
            f"offset={offset:.3f}{label}"
        )
        last = label
    args += ["-filter_complex", ";".join(graph), "-map", last,
             "-c:v", "libx264", "-preset", "medium", "-crf", "20",
             "-pix_fmt", "yuv420p", "-movflags", "+faststart", out]
    subprocess.run(args, check=True)


def shots_from_script(script_path: str, images: list[str]) -> dict:
    with open(script_path, encoding="utf-8") as fh:
        script = json.load(fh)
    lines = [ln for ln in script.get("lines", []) if float(ln.get("end", 0)) > float(ln.get("start", 0))]
    if not lines:
        sys.exit("error: the script has no lines with a duration")
    if not images:
        sys.exit("error: --images needs at least one image")
    shots = []
    for i, line in enumerate(lines):
        shots.append({
            "image": images[i % len(images)],
            "start": float(line["start"]),
            "end": float(line["end"]),
            "motion": MOTIONS[i % len(MOTIONS)],
            "zoom": "in" if i % 2 == 0 else "out",
            "pan": PANS[i % 4],
        })
    return {
        "size": script.get("size", DEFAULT_SIZE),
        "fps": script.get("fps", DEFAULT_FPS),
        "transition": {"type": "fade", "duration": 0.2},
        "shots": shots,
    }


def build(args) -> None:
    if args.script:
        images = [p.strip() for p in (args.images or "").split(",") if p.strip()]
        spec = shots_from_script(args.script, images)
    elif args.shots:
        with open(args.shots, encoding="utf-8") as fh:
            spec = json.load(fh)
    else:
        sys.exit("error: pass --shots shots.json or --script script.json --images a.png,b.png")

    size = spec.get("size", DEFAULT_SIZE)
    fps = int(spec.get("fps", DEFAULT_FPS))
    shots = spec.get("shots", [])
    if not shots:
        sys.exit("error: no shots to render")
    transition = spec.get("transition", {"type": "cut"})
    zoom_max = float(args.zoom_max)
    workdir = tempfile.mkdtemp(prefix="avc-motion-")
    try:
        clips, durations = [], []
        for i, shot in enumerate(shots):
            if not os.path.exists(shot["image"]):
                sys.exit(f"error: image not found: {shot['image']}")
            if shot.get("fg") and not os.path.exists(shot["fg"]):
                sys.exit(f"error: foreground layer not found: {shot['fg']}")
            clip, duration = render_shot(shot, size, fps, workdir, i,
                                         zoom_max, args.punch_seconds)
            clips.append(clip)
            durations.append(duration)
            print(f"shot {i + 1}/{len(shots)}: {os.path.basename(shot['image'])} "
                  f"{duration:.2f}s {shot.get('motion', 'kenburns')}")

        if transition.get("type", "cut") == "cut" or len(clips) == 1:
            concat_hard(clips, args.out, workdir)
        else:
            concat_xfade(clips, durations, args.out, transition)

        if args.audio:
            muxed = args.out + ".mux.mp4"
            subprocess.run([require("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
                            "-i", args.out, "-i", args.audio,
                            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                            "-shortest", muxed], check=True)
            shutil.move(muxed, args.out)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    total = sum(durations)
    if transition.get("type", "cut") != "cut":
        total -= float(transition.get("duration", 0.25)) * (len(clips) - 1)
    print(f"wrote {args.out} ({total:.2f}s, {len(clips)} shots, "
          f"transition: {transition.get('type', 'cut')})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("build", help="render the shots to a video")
    p.add_argument("--shots", help="shots JSON")
    p.add_argument("--script", help="caption script JSON (sentence-aligned mode)")
    p.add_argument("--images", help="comma-separated images for sentence-aligned mode")
    p.add_argument("--out", default="motion.mp4")
    p.add_argument("--audio", default=None, help="optional audio to mux in")
    p.add_argument("--zoom-max", type=float, default=1.14,
                   help="largest zoom factor a shot reaches")
    p.add_argument("--punch-seconds", type=float, default=0.4,
                   help="how long the punch-in takes")
    p.set_defaults(func=build)
    args = parser.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
