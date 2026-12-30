#!/usr/bin/env python3
"""Build the two demo videos used in the README.

    python examples/make_demo.py

Writes into ``examples/out``:

  reel-broken.mp4  a 20 s vertical ad with five real defects baked in
  reel-clean.mp4   the same ad with none of them

Both are rendered with ffmpeg only, so the demo can be rebuilt on any machine
that has ffmpeg. The defects are the ones captionproof exists to catch:

  1. "TODAY ONLY" runs 34 px off the right edge of the frame
  2. "made for small shops" is mid-grey on a near-white panel (1.5:1)
  3. the script says "power", the render says "Power"
  4. "two words" sits under the TikTok interface band
  5. the caption at 16 s never changes when the script does
plus a 2 s frozen picture, a half second of black, and an audio peak that clips.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
WIDTH, HEIGHT, FPS = 1080, 1920, 30
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]

BROKEN = {
    "captions": [
        dict(text="TODAY ONLY", start=0.2, end=2.5, size=88, color="white",
             x="w-text_w+34", y=800),
        dict(text="made for small shops", start=4.2, end=6.5, size=64,
             color="0x9aa0a6", x="(w-text_w)/2", y=1400),
        dict(text="Power", start=8.4, end=10.5, size=96, color="white",
             x="(w-text_w)/2", y=880),
        dict(text="two words", start=12.2, end=14.5, size=80, color="white",
             x="(w-text_w)/2", y=1700),
        dict(text="first line", start=16.2, end=19.8, size=80, color="white",
             x="(w-text_w)/2", y=1000),
    ],
    "panels": [dict(start=4.0, end=6.6, y=1330, height=380, color="0xd9d9d9")],
    "black": [(15.0, 15.5)],
    "freeze": (6.5, 8.5),
}

CLEAN = {
    "captions": [
        dict(text="TODAY ONLY", start=0.2, end=2.5, size=88, color="white",
             x="(w-text_w)/2", y=800),
        dict(text="made for small shops", start=4.2, end=6.5, size=64,
             color="white", x="(w-text_w)/2", y=1400),
        dict(text="power", start=8.4, end=10.5, size=96, color="white",
             x="(w-text_w)/2", y=880),
        dict(text="two words", start=12.2, end=14.5, size=80, color="white",
             x="(w-text_w)/2", y=1300),
        dict(text="first line", start=16.2, end=18.0, size=80, color="white",
             x="(w-text_w)/2", y=1000),
        dict(text="second line", start=18.0, end=19.8, size=80, color="white",
             x="(w-text_w)/2", y=1000),
    ],
    "panels": [],
    "black": [],
    "freeze": None,
}

CAPTION_SCRIPT = [
    dict(text="TODAY ONLY", start=0.2, end=2.5),
    dict(text="made for small shops", start=4.2, end=6.5),
    dict(text="power", start=8.4, end=10.5),
    dict(text="two words", start=12.2, end=14.5),
    dict(text="first line", start=16.2, end=18.0),
    dict(text="second line", start=18.0, end=19.8),
]


def font():
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            return path
    sys.exit("no bold font found; edit FONT_CANDIDATES")


def run(args):
    out = subprocess.run(args, capture_output=True)
    if out.returncode != 0:
        sys.stderr.write(out.stderr.decode("utf-8", "replace")[-2000:])
        raise SystemExit("ffmpeg failed")


def part(out, offset, duration, scene):
    """Render one slice of the picture, with the filters that fall inside it."""
    filters = []
    for panel in scene["panels"]:
        if panel["end"] <= offset or panel["start"] >= offset + duration:
            continue
        filters.append(
            "drawbox=x=0:y=%d:w=%d:h=%d:color=%s@1:t=fill:enable='between(t,%.3f,%.3f)'"
            % (panel["y"], WIDTH, panel["height"], panel["color"],
               max(0.0, panel["start"] - offset), min(duration, panel["end"] - offset)))
    for start, end in scene["black"]:
        if end <= offset or start >= offset + duration:
            continue
        filters.append(
            "drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:enable='between(t,%.3f,%.3f)'"
            % (max(0.0, start - offset), min(duration, end - offset)))
    for caption in scene["captions"]:
        if caption["end"] <= offset or caption["start"] >= offset + duration:
            continue
        filters.append(
            "drawtext=fontfile=%s:text='%s':fontsize=%d:fontcolor=%s:x=%s:y=%d:"
            "enable='between(t,%.3f,%.3f)'"
            % (font(), caption["text"].replace("'", ""), caption["size"],
               caption["color"], caption["x"], caption["y"],
               max(0.0, caption["start"] - offset),
               min(duration, caption["end"] - offset)))
    chain = ",".join(filters) if filters else "null"
    run(["ffmpeg", "-v", "error", "-y",
         "-f", "lavfi",
         "-i", "gradients=s=%dx%d:c0=0x0e1620:c1=0x24323e:speed=0.04:d=%.3f:r=%d"
               % (WIDTH, HEIGHT, duration, FPS),
         "-vf", chain, "-t", "%.3f" % duration,
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-pix_fmt", "yuv420p", out])


def still(source, out, at, duration):
    """Freeze one frame for ``duration`` seconds."""
    frame = os.path.join(OUT, "_still.png")
    run(["ffmpeg", "-v", "error", "-y", "-ss", "%.3f" % at, "-i", source,
         "-frames:v", "1", frame])
    run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", frame,
         "-t", "%.3f" % duration, "-r", str(FPS),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-pix_fmt", "yuv420p", out])


def audio(out, duration, loud=False):
    if loud:
        chain = ("volume='if(between(t,6.8,7.4),12,1.8)':eval=frame,"
                 "aresample=48000")
    else:
        chain = "loudnorm=I=-14:TP=-3:LRA=7,aresample=48000"
    run(["ffmpeg", "-v", "error", "-y",
         "-f", "lavfi", "-i", "sine=f=440:sample_rate=48000:d=%.3f" % duration,
         "-af", chain, "-t", "%.3f" % duration,
         "-c:a", "aac", "-b:a", "128k", out])


def render(name, scene, duration=20.0):
    target = os.path.join(OUT, name + ".mp4")
    parts = []
    if scene["freeze"]:
        start, end = scene["freeze"]
        head = os.path.join(OUT, "_%s-a.mp4" % name)
        part(head, 0.0, start, scene)
        parts.append(head)
        frozen = os.path.join(OUT, "_%s-b.mp4" % name)
        still(head, frozen, start - 0.05, end - start)
        parts.append(frozen)
        tail = os.path.join(OUT, "_%s-c.mp4" % name)
        part(tail, end, duration - end, scene)
        parts.append(tail)
    else:
        whole = os.path.join(OUT, "_%s-a.mp4" % name)
        part(whole, 0.0, duration, scene)
        parts.append(whole)

    sound = os.path.join(OUT, "_%s.m4a" % name)
    audio(sound, duration, loud=bool(scene["black"]))
    graph = "".join("[%d:v]" % i for i in range(len(parts))) + \
            "concat=n=%d:v=1:a=0[v]" % len(parts)
    args = ["ffmpeg", "-v", "error", "-y"]
    for path in parts:
        args += ["-i", path]
    args += ["-i", sound, "-filter_complex", graph,
             "-map", "[v]", "-map", "%d:a" % len(parts),
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
             "-shortest", "-movflags", "+faststart", target]
    run(args)
    for path in parts + [sound]:
        try:
            os.unlink(path)
        except OSError:
            pass
    return target


def write_specs():
    """The rules file both videos are measured against: the intent."""
    for name, extra in (("reel-broken", {}), ("reel-clean", {})):
        spec = {
            "name": "demo reel",
            "preset": "tiktok",
            "notes": "the ad as scripted; the render is measured against this",
            "expect": {"duration": [8, 30], "lufs": [-16.0, -12.0],
                       "true_peak_db": -1.0},
            "captions": CAPTION_SCRIPT,
        }
        spec.update(extra)
        with open(os.path.join(OUT, name + ".spec.json"), "w", encoding="utf-8") as handle:
            json.dump(spec, handle, indent=2)
            handle.write("\n")


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, scene in (("reel-broken", BROKEN), ("reel-clean", CLEAN)):
        path = render(name, scene)
        print("wrote", path)
    write_specs()
    for junk in os.listdir(OUT):
        if junk.startswith("_"):
            os.unlink(os.path.join(OUT, junk))
    print("wrote specs in", OUT)


if __name__ == "__main__":
    main()
