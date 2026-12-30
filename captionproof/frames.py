"""Decode a video into a small stack of luma frames and edge maps.

Everything downstream works on those arrays, so the whole tool needs nothing
but ffmpeg and the Python standard library.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile


class ToolError(RuntimeError):
    """ffmpeg or ffprobe refused to do the work."""


def _run(args):
    return subprocess.run(args, capture_output=True)


def _need(binary):
    if shutil.which(binary) is None:
        raise ToolError("%s not found on PATH" % binary)


def probe(path):
    """Return the facts we can read without decoding: size, length, rate, streams."""
    _need("ffprobe")
    p = _run(["ffprobe", "-v", "error", "-print_format", "json",
              "-show_format", "-show_streams", path])
    if p.returncode != 0:
        raise ToolError("ffprobe could not read %s: %s"
                        % (path, p.stderr.decode("utf-8", "replace").strip()[:400]))
    data = json.loads(p.stdout.decode("utf-8", "replace"))
    video = next((s for s in data.get("streams", [])
                  if s.get("codec_type") == "video"), None)
    audio = next((s for s in data.get("streams", [])
                  if s.get("codec_type") == "audio"), None)
    if video is None:
        raise ToolError("%s has no video stream" % path)

    def rate(text):
        if not text or text == "0/0":
            return 0.0
        if "/" in text:
            num, den = text.split("/", 1)
            den = float(den or 0)
            return float(num) / den if den else 0.0
        return float(text)

    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0.0)
    rotation = 0
    for side in video.get("side_data_list", []) or []:
        if "rotation" in side:
            try:
                rotation = int(float(side["rotation"]))
            except (TypeError, ValueError):
                rotation = 0
    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    if abs(rotation) % 180 == 90:
        width, height = height, width
    return {
        "path": path,
        "width": width,
        "height": height,
        "duration": duration,
        "fps": rate(video.get("avg_frame_rate")) or rate(video.get("r_frame_rate")),
        "video_codec": video.get("codec_name"),
        "pix_fmt": video.get("pix_fmt"),
        "has_audio": audio is not None,
        "audio_codec": (audio or {}).get("codec_name"),
        "audio_channels": int((audio or {}).get("channels") or 0),
        "audio_rate": int(float((audio or {}).get("sample_rate") or 0)),
        "bit_rate": int(data.get("format", {}).get("bit_rate") or 0),
        "size_bytes": int(data.get("format", {}).get("size") or 0),
    }


class Stack:
    """A stack of downscaled frames, each with its luma and its edge map.

    ``width``/``height`` are the *scaled* size. ``scale`` converts a scaled
    pixel back to the original frame: original = scaled * scale.
    """

    def __init__(self, path, width, height, scale, fps, times, luma, edges):
        self.path = path
        self.width = width
        self.height = height
        self.scale = scale
        self.fps = fps
        self.times = times
        self.luma = luma
        self.edges = edges

    def __len__(self):
        return len(self.times)

    def frame(self, index):
        n = self.width * self.height
        return self.luma[index * n:(index + 1) * n]

    def edge(self, index):
        n = self.width * self.height
        return self.edges[index * n:(index + 1) * n]

    def to_original(self, box):
        """Scale a box from the detection grid back to original pixels."""
        s = self.scale
        return (int(round(box[0] * s)), int(round(box[1] * s)),
                int(round(box[2] * s)), int(round(box[3] * s)))


def _read(path):
    with open(path, "rb") as handle:
        return handle.read()


def sample(path, facts, fps=2.0, width=480, workdir=None):
    """Decode the video twice in one ffmpeg pass: one luma stream, one edge stream.

    Both streams are scaled to ``width`` so the analysis cost does not depend on
    the source resolution. Returns a :class:`Stack`.
    """
    _need("ffmpeg")
    width = max(160, int(width))
    src_w, src_h = facts["width"], facts["height"]
    if src_w <= 0 or src_h <= 0:
        raise ToolError("video has no usable dimensions")
    height = int(round(src_h * width / float(src_w)))
    if height % 2:
        height += 1
    scale = src_w / float(width)

    tmpdir = workdir or tempfile.mkdtemp(prefix="captionproof-")
    luma_path = os.path.join(tmpdir, "luma.gray")
    edge_path = os.path.join(tmpdir, "edges.gray")
    graph = ("[0:v]fps=%s,scale=%d:%d,split=2[a][b];"
             "[a]format=gray[g];"
             "[b]edgedetect=low=0.08:high=0.25,format=gray[e]"
             % (("%.6f" % fps).rstrip("0").rstrip("."), width, height))
    args = ["ffmpeg", "-v", "error", "-y", "-i", path,
            "-filter_complex", graph,
            "-map", "[g]", "-f", "rawvideo", "-pix_fmt", "gray", luma_path,
            "-map", "[e]", "-f", "rawvideo", "-pix_fmt", "gray", edge_path]
    p = _run(args)
    if p.returncode != 0:
        raise ToolError("ffmpeg could not decode %s: %s"
                        % (path, p.stderr.decode("utf-8", "replace").strip()[:400]))
    luma = _read(luma_path)
    edges = _read(edge_path)
    frame_bytes = width * height
    count = min(len(luma), len(edges)) // frame_bytes
    times = [round(i / fps, 3) for i in range(count)]
    return Stack(path, width, height, scale, fps, times, luma, edges)


def crop_luma(stack, index, box):
    """Return (bytes, w, h) of a box taken from a scaled frame."""
    x0, y0, x1, y1 = [int(v) for v in box]
    x0 = max(0, min(stack.width - 1, x0))
    x1 = max(x0 + 1, min(stack.width, x1))
    y0 = max(0, min(stack.height - 1, y0))
    y1 = max(y0 + 1, min(stack.height, y1))
    frame = stack.frame(index)
    rows = [frame[y * stack.width + x0:y * stack.width + x1] for y in range(y0, y1)]
    return b"".join(rows), x1 - x0, y1 - y0


def upscale(data, w, h, factor):
    """Nearest-neighbour upscale, for OCR of small text."""
    if factor <= 1:
        return data, w, h
    out = []
    for y in range(h):
        row = data[y * w:(y + 1) * w]
        wide = bytearray(w * factor)
        for x, value in enumerate(row):
            base = x * factor
            for k in range(factor):
                wide[base + k] = value
        for _ in range(factor):
            out.append(bytes(wide))
    return b"".join(out), w * factor, h * factor
