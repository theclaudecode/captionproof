"""The rules file: what this render is supposed to be.

A spec is small JSON. It can name a preset, override any of it, and list the
captions that should appear. Nothing here reads the video; it is the intent the
video is measured against.
"""
from __future__ import annotations

import json
import os

PRESETS = {
    "tiktok": {
        "expect": {"width": 1080, "height": 1920, "duration": [5, 600],
                   "lufs": [-16.0, -12.0], "true_peak_db": -1.0},
        "text": {"safe_area": {"top": 0.10, "bottom": 0.22,
                               "left": 0.06, "right": 0.12}},
    },
    "reels": {
        "expect": {"width": 1080, "height": 1920, "duration": [3, 900],
                   "lufs": [-16.0, -12.0], "true_peak_db": -1.0},
        "text": {"safe_area": {"top": 0.14, "bottom": 0.25,
                               "left": 0.06, "right": 0.13}},
    },
    "shorts": {
        "expect": {"width": 1080, "height": 1920, "duration": [3, 180],
                   "lufs": [-16.0, -12.0], "true_peak_db": -1.0},
        "text": {"safe_area": {"top": 0.08, "bottom": 0.20,
                               "left": 0.06, "right": 0.12}},
    },
    "youtube": {
        "expect": {"width": 1920, "height": 1080, "duration": [1, 43200],
                   "lufs": [-16.0, -12.0], "true_peak_db": -1.0},
        "text": {"safe_area": {"top": 0.05, "bottom": 0.10,
                               "left": 0.03, "right": 0.03}},
    },
    "square": {
        "expect": {"width": 1080, "height": 1080, "duration": [1, 600],
                   "lufs": [-16.0, -12.0], "true_peak_db": -1.0},
        "text": {"safe_area": {"top": 0.05, "bottom": 0.05,
                               "left": 0.05, "right": 0.05}},
    },
    "any": {
        "expect": {"duration": [0.1, 43200]},
        "text": {"safe_area": {"top": 0.0, "bottom": 0.0,
                               "left": 0.0, "right": 0.0}},
    },
}

TEXT_DEFAULTS = {
    "safe_area": {"top": 0.0, "bottom": 0.0, "left": 0.0, "right": 0.0},
    "min_contrast": 4.5,
    "warn_contrast": 7.0,
    "edge_margin_px": 24,
    "min_duration": 0.4,
    "ignore": [],
}

TOP_LEVEL = {"preset", "name", "expect", "text", "captions", "captions_file",
             "allow_black", "allow_freeze", "notes"}


def parse_srt(text):
    """Read a .srt file into caption dicts. Times are seconds."""
    captions = []
    blocks = [b for b in text.replace("\r\n", "\n").split("\n\n") if b.strip()]
    for block in blocks:
        lines = [line for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        timing = None
        for pos, line in enumerate(lines):
            if "-->" in line:
                timing = (pos, line)
                break
        if timing is None:
            continue
        pos, line = timing
        start, end = [part.strip() for part in line.split("-->")[:2]]
        captions.append({
            "text": " ".join(lines[pos + 1:]),
            "start": _srt_time(start),
            "end": _srt_time(end),
        })
    return captions


def _srt_time(value):
    value = value.replace(",", ".")
    parts = value.split(":")
    try:
        numbers = [float(p) for p in parts]
    except ValueError:
        return 0.0
    seconds = 0.0
    for number in numbers:
        seconds = seconds * 60 + number
    return round(seconds, 3)


def _merge(base, override):
    out = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load(path=None, preset=None):
    """Build the effective spec from a preset and/or a spec file."""
    raw = {}
    source = None
    if path:
        with open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
        source = os.path.abspath(path)
        if not isinstance(raw, dict):
            raise ValueError("spec must be a JSON object")
    unknown = sorted(set(raw) - TOP_LEVEL)
    name = preset or raw.get("preset") or "any"
    if name not in PRESETS:
        raise ValueError("unknown preset %r; try one of: %s"
                         % (name, ", ".join(sorted(PRESETS))))
    spec = {
        "name": raw.get("name") or name,
        "preset": name,
        "source": source,
        "unknown_keys": unknown,
        "expect": _merge(PRESETS[name]["expect"], raw.get("expect")),
        "text": _merge(_merge(TEXT_DEFAULTS, PRESETS[name]["text"]), raw.get("text")),
        "captions": [],
        "allow_black": raw.get("allow_black") or [],
        "allow_freeze": raw.get("allow_freeze") or [],
        "notes": raw.get("notes") or "",
    }
    captions = list(raw.get("captions") or [])
    if raw.get("captions_file"):
        base = os.path.dirname(source) if source else "."
        target = raw["captions_file"]
        if not os.path.isabs(target):
            target = os.path.join(base, target)
        with open(target, "r", encoding="utf-8") as handle:
            captions.extend(parse_srt(handle.read()))
    cleaned = []
    for caption in captions:
        text = str(caption.get("text", "")).strip()
        if not text:
            continue
        cleaned.append({
            "text": text,
            "start": caption.get("start"),
            "end": caption.get("end"),
        })
    cleaned.sort(key=lambda c: (c["start"] is None, c["start"] or 0.0))
    spec["captions"] = cleaned
    return spec


def safe_rect(spec, width, height):
    """The rectangle text must stay inside, in original pixels."""
    area = spec["text"]["safe_area"] or {}
    left = int(round(float(area.get("left", 0.0)) * width))
    right = int(round(float(area.get("right", 0.0)) * width))
    top = int(round(float(area.get("top", 0.0)) * height))
    bottom = int(round(float(area.get("bottom", 0.0)) * height))
    return (left, top, max(left, width - right), max(top, height - bottom))
