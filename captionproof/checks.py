"""The checks. Each one returns findings with a status and the evidence."""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import List, Optional

from . import detect, ocr

PASS, WARN, FAIL, SKIP = "pass", "warn", "fail", "skip"
ORDER = {FAIL: 0, WARN: 1, SKIP: 2, PASS: 3}


@dataclass
class Result:
    id: str
    status: str
    message: str
    detail: str = ""
    start: Optional[float] = None
    end: Optional[float] = None
    boxes: List[tuple] = field(default_factory=list)
    values: dict = field(default_factory=dict)

    def as_dict(self):
        out = {"id": self.id, "status": self.status, "message": self.message}
        if self.detail:
            out["detail"] = self.detail
        if self.start is not None:
            out["start"] = round(self.start, 3)
        if self.end is not None:
            out["end"] = round(self.end, 3)
        if self.boxes:
            out["boxes"] = [list(box) for box in self.boxes]
        if self.values:
            out["values"] = self.values
        return out


def clock(seconds):
    if seconds is None:
        return "--:--"
    seconds = max(0.0, float(seconds))
    minutes, rest = divmod(seconds, 60)
    if minutes >= 60:
        hours, minutes = divmod(int(minutes), 60)
        return "%d:%02d:%04.1f" % (hours, minutes, rest)
    return "%d:%04.1f" % (int(minutes), rest)


def _ffmpeg_error(args, timeout=900):
    out = subprocess.run(args, capture_output=True, timeout=timeout)
    return out.stderr.decode("utf-8", "replace")


def _inside(span, windows):
    for start, end in windows or []:
        if span[0] >= start - 0.05 and span[1] <= end + 0.05:
            return True
    return False


# --------------------------------------------------------------------------
# file


def check_resolution(facts, spec):
    want = spec["expect"].get("width"), spec["expect"].get("height")
    if not want[0] or not want[1]:
        return [Result("file.resolution", SKIP, "no width/height in the spec")]
    if (facts["width"], facts["height"]) == (want[0], want[1]):
        return [Result("file.resolution", PASS, "%dx%d as specified"
                       % (facts["width"], facts["height"]),
                       values={"width": facts["width"], "height": facts["height"]})]
    rotated = (facts["height"], facts["width"]) == (want[0], want[1])
    hint = " (the file is the same size, rotated)" if rotated else ""
    return [Result("file.resolution", FAIL,
                   "is %dx%d, spec says %dx%d%s"
                   % (facts["width"], facts["height"], want[0], want[1], hint),
                   values={"width": facts["width"], "height": facts["height"]})]


def check_duration(facts, spec):
    window = spec["expect"].get("duration")
    if not window:
        return [Result("file.duration", SKIP, "no duration range in the spec")]
    low, high = float(window[0]), float(window[1])
    duration = facts["duration"]
    values = {"duration": round(duration, 3), "min": low, "max": high}
    if low <= duration <= high:
        return [Result("file.duration", PASS, "%.1fs, inside %s-%ss"
                       % (duration, _num(low), _num(high)), values=values)]
    if duration < low:
        return [Result("file.duration", FAIL, "%.1fs is shorter than the %ss minimum"
                       % (duration, _num(low)), values=values)]
    return [Result("file.duration", FAIL, "%.1fs is longer than the %ss maximum"
                   % (duration, _num(high)), values=values)]


def _num(value):
    return ("%.1f" % value).rstrip("0").rstrip(".")


# --------------------------------------------------------------------------
# picture and sound


def check_black(path, facts, spec):
    err = _ffmpeg_error(["ffmpeg", "-hide_banner", "-nostats", "-i", path,
                         "-an", "-vf", "blackdetect=d=0.25:pix_th=0.04",
                         "-f", "null", "-"])
    spans = [(float(a), float(b), float(c)) for a, b, c in
             re.findall(r"black_start:\s*([\d.]+)\s+black_end:\s*([\d.]+)\s+"
                        r"black_duration:\s*([\d.]+)", err)]
    results = []
    for start, end, length in spans:
        if _inside((start, end), spec.get("allow_black")):
            results.append(Result("video.black", SKIP,
                                  "%s-%s black, declared in the spec"
                                  % (clock(start), clock(end)), start=start, end=end))
            continue
        results.append(Result("video.black", FAIL,
                              "%.2fs of black from %s to %s" % (length, clock(start), clock(end)),
                              start=start, end=end, values={"duration": length}))
    if not results:
        results.append(Result("video.black", PASS, "no black frames"))
    return results


def check_freeze(path, facts, spec):
    err = _ffmpeg_error(["ffmpeg", "-hide_banner", "-nostats", "-i", path,
                         "-an", "-vf", "freezedetect=n=0.001:d=0.8",
                         "-f", "null", "-"])
    starts = [float(v) for v in re.findall(r"freeze_start:\s*([\d.]+)", err)]
    lengths = [float(v) for v in re.findall(r"freeze_duration:\s*([\d.]+)", err)]
    spans = [(starts[i], lengths[i], starts[i] + lengths[i])
             for i in range(min(len(starts), len(lengths)))]
    results = []
    for start, length, end in spans:
        if _inside((start, end), spec.get("allow_freeze")):
            results.append(Result("video.freeze", SKIP,
                                  "%s-%s frozen, declared in the spec"
                                  % (clock(start), clock(end)), start=start, end=end))
            continue
        results.append(Result("video.freeze", FAIL,
                              "picture frozen for %.2fs from %s"
                              % (length, clock(start)), start=start, end=end,
                              values={"duration": length}))
    if not results:
        results.append(Result("video.freeze", PASS, "picture keeps moving"))
    return results


def check_loudness(path, facts, spec):
    if not facts["has_audio"]:
        return [Result("audio.loudness", SKIP, "no audio stream"),
                Result("audio.peak", SKIP, "no audio stream")]
    err = _ffmpeg_error(["ffmpeg", "-hide_banner", "-nostats", "-i", path,
                         "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"])
    tail = err[err.rfind("Summary:"):] if "Summary:" in err else err
    integrated = re.search(r"I:\s*(-?[\d.]+)\s*LUFS", tail)
    peak = re.search(r"Peak:\s*(-?[\d.]+)\s*dBFS", tail)
    lra = re.search(r"LRA:\s*(-?[\d.]+)\s*LU", tail)
    results = []
    window = spec["expect"].get("lufs")
    if integrated:
        value = float(integrated.group(1))
        values = {"lufs": value, "lra": float(lra.group(1)) if lra else None}
        if not window:
            results.append(Result("audio.loudness", SKIP,
                                  "%.1f LUFS, no target in the spec" % value, values=values))
        elif float(window[0]) <= value <= float(window[1]):
            results.append(Result("audio.loudness", PASS,
                                  "%.1f LUFS, inside %s to %s LUFS"
                                  % (value, _num(float(window[0])), _num(float(window[1]))),
                                  values=values))
        else:
            if value > float(window[1]):
                message = ("%.1f LUFS is louder than the %s LUFS target"
                           % (value, _num(float(window[1]))))
            else:
                message = ("%.1f LUFS is quieter than the %s LUFS target"
                           % (value, _num(float(window[0]))))
            results.append(Result("audio.loudness", FAIL, message, values=values))
    else:
        results.append(Result("audio.loudness", WARN, "could not measure loudness"))
    limit = spec["expect"].get("true_peak_db")
    if peak:
        value = float(peak.group(1))
        values = {"true_peak_db": value}
        if limit is None:
            results.append(Result("audio.peak", SKIP, "%.1f dBFS true peak, no limit in the spec"
                                  % value, values=values))
        elif value <= float(limit):
            results.append(Result("audio.peak", PASS, "%.1f dBFS true peak, under the %s limit"
                                  % (value, _num(float(limit))), values=values))
        else:
            results.append(Result("audio.peak", FAIL,
                                  "true peak %.1f dBFS is over the %s limit and will clip"
                                  % (value, _num(float(limit))), values=values))
    else:
        results.append(Result("audio.peak", WARN, "could not measure true peak"))
    return results


# --------------------------------------------------------------------------
# text


def _ignored(box, ignore, scale):
    for region in ignore or []:
        x0 = float(region.get("x", 0)) / scale
        y0 = float(region.get("y", 0)) / scale
        x1 = x0 + float(region.get("w", 0)) / scale
        y1 = y0 + float(region.get("h", 0)) / scale
        if box.x0 >= x0 - 2 and box.y0 >= y0 - 2 and box.x1 <= x1 + 2 and box.y1 <= y1 + 2:
            return region.get("reason") or "ignored region"
    return None


def check_safe_area(tracks, spec, facts, scale=1.0):
    width, height = facts["width"], facts["height"]
    safe = spec["text"]["safe_area"] or {}
    if not any(float(safe.get(side, 0)) for side in ("top", "bottom", "left", "right")):
        return [Result("text.safe_area", SKIP, "no safe area in the spec")]
    left, top, right, bottom = spec.safe_rect(spec, width, height) if False else _rect(spec, width, height)
    results = []
    for track in tracks:
        box = track.box
        x0, y0, x1, y1 = _original(box.as_tuple(), scale)
        overs = []
        if x0 < left:
            overs.append(("left", left - x0))
        if y0 < top:
            overs.append(("top", top - y0))
        if x1 > right:
            overs.append(("right", x1 - right))
        if y1 > bottom:
            overs.append(("bottom", y1 - bottom))
        if not overs:
            continue
        side, amount = max(overs, key=lambda item: item[1])
        results.append(Result(
            "text.safe_area", FAIL,
            "text runs %d px past the %s safe edge" % (amount, side),
            detail="safe area is x %d-%d, y %d-%d; this text is x %d-%d, y %d-%d"
                   % (left, right, top, bottom, x0, x1, y0, y1),
            start=track.first, end=track.last, boxes=[(x0, y0, x1, y1)],
            values={"side": side, "pixels": amount}))
    if not results:
        results.append(Result("text.safe_area", PASS,
                              "%d text block(s) inside the safe area" % len(tracks)))
    return results


def _original(box, scale):
    return tuple(int(round(value * scale)) for value in box)


def _rect(spec, width, height):
    from .spec import safe_rect
    return safe_rect(spec, width, height)


def check_frame_edge(tracks, spec, facts, scale=1.0):
    margin = int(spec["text"].get("edge_margin_px", 24))
    width, height = facts["width"], facts["height"]
    results = []
    for track in tracks:
        x0, y0, x1, y1 = _original(track.box.as_tuple(), scale)
        hits = []
        if x0 <= margin:
            hits.append(("left", x0))
        if y0 <= margin:
            hits.append(("top", y0))
        if x1 >= width - margin:
            hits.append(("right", width - x1))
        if y1 >= height - margin:
            hits.append(("bottom", height - y1))
        if not hits:
            continue
        side, gap = min(hits, key=lambda item: item[1])
        if gap <= 2:
            message = "text is cut off at the %s frame edge" % side
        else:
            message = ("text is %d px from the %s frame edge, inside the %d px margin"
                       % (max(0, gap), side, margin))
        results.append(Result(
            "text.frame_edge", FAIL, message,
            detail="box x %d-%d, y %d-%d in a %dx%d frame"
                   % (x0, x1, y0, y1, width, height),
            start=track.first, end=track.last, boxes=[(x0, y0, x1, y1)],
            values={"side": side, "pixels": max(0, gap)}))
    if not results:
        results.append(Result("text.frame_edge", PASS,
                              "no text within %d px of a frame edge" % margin))
    return results


def check_contrast(stack, tracks, spec, frames_per_track=3):
    low = float(spec["text"].get("min_contrast", 4.5))
    warn = float(spec["text"].get("warn_contrast", 7.0))
    results = []
    readings = []
    for track in tracks:
        worst = None
        worst_at = None
        for frame in _spread(track.frames, frames_per_track):
            ratio, cell = detect.box_contrast(stack, frame, track.box)
            if ratio is None:
                continue
            if worst is None or ratio < worst:
                worst = ratio
                worst_at = (frame, cell)
        if worst is None:
            continue
        readings.append((track, worst))
        if worst < low:
            results.append(Result(
                "text.contrast", FAIL,
                "text sits at %.1f:1 against its background, under %.1f:1" % (worst, low),
                detail="at %s the text tone and the picture behind it are too close"
                       % clock(stack.times[worst_at[0]]),
                start=track.first, end=track.last, boxes=[_original(track.box.as_tuple(), stack.scale)],
                values={"ratio": round(worst, 2), "min": low}))
        elif worst < warn:
            results.append(Result(
                "text.contrast", WARN,
                "text sits at %.1f:1, readable but under the %.1f:1 comfort line" % (worst, warn),
                start=track.first, end=track.last, boxes=[_original(track.box.as_tuple(), stack.scale)],
                values={"ratio": round(worst, 2), "min": low}))
    if not results:
        if readings:
            results.append(Result("text.contrast", PASS,
                                  "%d text block(s) at %.1f:1 or better"
                                  % (len(readings), min(r for _, r in readings))))
        else:
            results.append(Result("text.contrast", SKIP, "no text found to measure"))
    return results


def _spread(frames, count):
    if len(frames) <= count:
        return list(frames)
    step = (len(frames) - 1) / float(count - 1) if count > 1 else 0
    return [frames[int(round(i * step))] for i in range(count)]


def _normalise(text, keep_case=False):
    text = re.sub(r"[^\w\s']", " ", text or "")
    text = " ".join(text.split())
    return text if keep_case else text.lower()


def similarity(expected, read):
    return (SequenceMatcher(None, _normalise(expected), _normalise(read)).ratio(),
            SequenceMatcher(None, _normalise(expected, True), _normalise(read, True)).ratio())


def difference(expected, read):
    """How many characters differ between two lines, case and punctuation aside."""
    a, b = _normalise(expected), _normalise(read)
    matcher = SequenceMatcher(None, a, b)
    total = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag != "equal":
            total += max(i2 - i1, j2 - j1)
    return total


def _reading(stack, track, frame, cache):
    key = (id(track), frame)
    if key not in cache:
        cache[key] = ocr.read_box(stack, frame, track.box)
    return cache[key]


def _frame_in(stack, track, start, end):
    """The sample nearest the middle of the part of the track the script names."""
    lo = track.first if start is None else max(start, track.first)
    hi = track.last if end is None else min(end, track.last)
    target = (lo + hi) / 2.0
    return min(track.frames, key=lambda index: abs(stack.times[index] - target))


def check_captions(stack, tracks, spec, use_ocr=True):
    captions = spec.get("captions") or []
    if not captions:
        return [Result("text.matches_script", SKIP, "no captions in the spec")]
    if not use_ocr or not ocr.available():
        return [Result("text.matches_script", SKIP,
                       "tesseract is not installed, so the screen text was not read")]
    results = []
    cache = {}
    seen = {}
    for caption in captions:
        expected = caption["text"]
        start, end = caption.get("start"), caption.get("end")
        track = _best_track(tracks, start, end)
        if track is None:
            where = ("between %s and %s" % (clock(start), clock(end))
                     if start is not None else "anywhere in the video")
            results.append(Result("text.matches_script", FAIL,
                                  'no text found %s for "%s"' % (where, expected),
                                  start=start, end=end))
            continue
        frame = _frame_in(stack, track, start, end)
        read, confidence = _reading(stack, track, frame, cache)
        box = _original(track.box.as_tuple(), stack.scale)
        if not read:
            results.append(Result("text.matches_script", WARN,
                                  'could not read the text at %s, expected "%s"'
                                  % (clock(stack.times[frame]), expected),
                                  start=track.first, end=track.last, boxes=[box]))
            continue
        loose, exact = similarity(expected, read)
        seen.setdefault(_normalise(read), []).append(expected)
        values = {"expected": expected, "read": read,
                  "similarity": round(loose, 3), "case_similarity": round(exact, 3),
                  "ocr_confidence": round(confidence, 1)}
        unsure = confidence < 55
        if loose >= 0.9 and exact >= 0.9:
            results.append(Result("text.matches_script", PASS,
                                  '"%s" reads as written' % expected,
                                  start=track.first, end=track.last, values=values))
        elif unsure:
            results.append(Result("text.matches_script", WARN,
                                  'could not read this line reliably (confidence %.0f); '
                                  'it may say "%s", the script says "%s"'
                                  % (confidence, read, expected),
                                  detail="check it by eye; OCR on busy pictures is the "
                                         "weakest part of this check",
                                  start=track.first, end=track.last,
                                  boxes=[box], values=values))
        elif loose >= 0.9:
            results.append(Result("text.matches_script", FAIL,
                                  'screen reads "%s", the script says "%s" (the letters differ)'
                                  % (read, expected),
                                  detail="same words, different characters: case or a glyph "
                                         "substitution changed the text",
                                  start=track.first, end=track.last,
                                  boxes=[box], values=values))
        elif difference(expected, read) <= max(1, int(round(0.15 * len(expected)))):
            results.append(Result("text.matches_script", WARN,
                                  'screen reads "%s", the script says "%s"' % (read, expected),
                                  start=track.first, end=track.last,
                                  boxes=[box], values=values))
        else:
            results.append(Result("text.matches_script", FAIL,
                                  'screen reads "%s", the script says "%s"'
                                  % (read, expected),
                                  start=track.first, end=track.last,
                                  boxes=[box], values=values))
    for read, expected_list in seen.items():
        if len(set(expected_list)) > 1:
            results.append(Result("text.changes", FAIL,
                                  "one caption stayed on screen for %d different script lines: %s"
                                  % (len(expected_list),
                                     ", ".join('"%s"' % item for item in expected_list)),
                                  detail='the text never changed; the screen kept reading "%s"' % read))
    if not any(result.id == "text.changes" for result in results):
        results.append(Result("text.changes", PASS, "captions change with the script"))
    return results


def _best_track(tracks, start, end):
    best = None
    best_score = 0.0
    for track in tracks:
        if start is None or end is None:
            score = track.duration
        else:
            overlap = min(track.last, end) - max(track.first, start)
            if overlap <= 0:
                continue
            score = overlap
        if score > best_score:
            best_score = score
            best = track
    return best


def run_all(path, facts, stack, tracks, spec, use_ocr=True):
    results = []
    results += check_resolution(facts, spec)
    results += check_duration(facts, spec)
    results += check_black(path, facts, spec)
    results += check_freeze(path, facts, spec)
    results += check_loudness(path, facts, spec)
    results += check_safe_area(tracks, spec, facts, stack.scale)
    results += check_frame_edge(tracks, spec, facts, stack.scale)
    results += check_contrast(stack, tracks, spec)
    results += check_captions(stack, tracks, spec, use_ocr=use_ocr)
    results.sort(key=lambda r: (ORDER.get(r.status, 9), r.start or 0.0, r.id))
    return results
