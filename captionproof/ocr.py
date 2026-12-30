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


def _write_pgm(path, data, width, height):
    with open(path, "wb") as handle:
        handle.write(b"P5\n%d %d\n255\n" % (width, height))
        handle.write(data)


def read_box(stack, index, box, pad=3, min_height=56):
    """OCR one box of a scaled frame. Returns the text, or '' when unsure."""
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

    handle, path = tempfile.mkstemp(suffix=".pgm", prefix="captionproof-ocr-")
    os.close(handle)
    try:
        _write_pgm(path, data, width, height)
        best = ""
        for psm in ("7", "6"):
            out = subprocess.run(
                ["tesseract", path, "stdout", "--psm", psm, "-l", "eng",
                 "-c", "preserve_interword_spaces=1"],
                capture_output=True)
            text = out.stdout.decode("utf-8", "replace")
            text = " ".join(text.split())
            if len(text) > len(best):
                best = text
            if len(text) >= 2:
                break
        return best
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
