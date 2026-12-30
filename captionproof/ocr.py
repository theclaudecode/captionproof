"""Read the text out of a caption box, if tesseract is installed.

OCR is optional on purpose. The geometric checks (safe area, frame edge,
contrast, static text) run without it. Only "does the screen say what the
script says" needs it, and when tesseract is missing that check reports
``skip`` with a reason instead of guessing.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile

from . import frames


class OcrUnavailable(RuntimeError):
    pass


def available() -> bool:
    return shutil.which("tesseract") is not None


def version() -> str:
    if not available():
        return ""
    try:
        out = subprocess.run(["tesseract", "--version"], capture_output=True)
        return out.stdout.decode("utf-8", "replace").splitlines()[0].strip()
    except (OSError, IndexError):
        return ""


def _otsu(data):
    """A threshold that separates the text from whatever it sits on."""
    histogram = [0] * 256
    for value in data:
        histogram[value] += 1
    total = len(data)
    if not total:
        return 128
    sum_all = sum(i * histogram[i] for i in range(256))
    sum_background = 0.0
    weight_background = 0
    best = 0.0
    threshold = 128
    for level in range(256):
        weight_background += histogram[level]
        if weight_background == 0:
            continue
        weight_foreground = total - weight_background
        if weight_foreground == 0:
            break
        sum_background += level * histogram[level]
        mean_background = sum_background / weight_background
        mean_foreground = (sum_all - sum_background) / weight_foreground
        between = weight_background * weight_foreground * (mean_background - mean_foreground) ** 2
        if between > best:
            best = between
            threshold = level
    return threshold


def _binarise(data, threshold):
    return bytes(255 if value > threshold else 0 for value in data)


def _write_pgm(path, data, width, height):
    with open(path, "wb") as handle:
        handle.write(b"P5\n%d %d\n255\n" % (width, height))
        handle.write(data)


def _read(path, psm):
    """Run tesseract on one image and return (text, mean word confidence)."""
    out = subprocess.run(
        ["tesseract", path, "stdout", "--psm", psm, "-l", "eng",
         "-c", "preserve_interword_spaces=1", "tsv"],
        capture_output=True)
    words = []
    confidences = []
    for row in out.stdout.decode("utf-8", "replace").splitlines()[1:]:
        parts = row.split("\t")
        if len(parts) < 12:
            continue
        text = parts[11].strip()
        if not text:
            continue
        try:
            confidence = float(parts[10])
        except ValueError:
            confidence = -1.0
        words.append(text)
        if confidence >= 0:
            confidences.append(confidence)
    text = " ".join(" ".join(words).split())
    mean = sum(confidences) / len(confidences) if confidences else 0.0
    return text, mean


def read_box(stack, index, box, pad=3, min_height=56):
    """Read one box of a scaled frame.

    Returns ``(text, confidence)``. Confidence is the mean tesseract word
    confidence, 0-100, and it is what lets the checks say "I could not read this
    reliably" instead of accusing the render of a wrong word.
    """
    if not available():
        raise OcrUnavailable("tesseract is not installed")
    pad = max(pad, box.height // 6)
    x0 = max(0, box.x0 - pad)
    y0 = max(0, box.y0 - pad)
    x1 = min(stack.width, box.x1 + pad)
    y1 = min(stack.height, box.y1 + pad)
    data, width, height = frames.crop_luma(stack, index, (x0, y0, x1, y1))
    factor = max(1, min(6, int(round(min_height / float(max(1, height))))))
    data, width, height = frames.upscale(data, width, height, factor)

    variants = [data]
    binarised = _binarise(data, _otsu(data))
    if binarised != data:
        variants.append(binarised)
    best_text, best_confidence = "", -1.0
    for variant in variants:
        handle, path = tempfile.mkstemp(suffix=".pgm", prefix="captionproof-ocr-")
        os.close(handle)
        try:
            _write_pgm(path, variant, width, height)
            for psm in ("7", "6"):
                text, confidence = _read(path, psm)
                if confidence > best_confidence:
                    best_text, best_confidence = text, confidence
                if confidence >= 60:
                    break
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
    return best_text, max(0.0, best_confidence)
