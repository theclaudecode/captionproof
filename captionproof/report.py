"""Turn findings into something a person can read, and into JSON for a machine."""
from __future__ import annotations

import json
import os
import subprocess

from . import checks
from .checks import FAIL, PASS, SKIP, WARN, clock
from .spec import safe_rect

ID_WIDTH = 22
TIME_WIDTH = 13


def counts(results):
    out = {PASS: 0, WARN: 0, FAIL: 0, SKIP: 0}
    for result in results:
        out[result.status] = out.get(result.status, 0) + 1
    return out


def verdict(results, fail_on="fail"):
    tally = counts(results)
    if tally[FAIL]:
        return "fail"
    if tally[WARN] and fail_on == "warn":
        return "fail"
    if tally[WARN]:
        return "warn"
    return "pass"


def _facts_line(facts):
    bits = ["%dx%d" % (facts["width"], facts["height"]),
            "%.1f fps" % facts["fps"] if facts["fps"] else "unknown fps",
            "%.1fs" % facts["duration"],
            facts["video_codec"] or "video"]
    if facts["has_audio"]:
        bits.append("%s %s kHz %s" % (
            facts["audio_codec"] or "audio",
            ("%.1f" % (facts["audio_rate"] / 1000.0)).rstrip("0").rstrip("."),
            {1: "mono", 2: "stereo"}.get(facts["audio_channels"], "%d ch" % facts["audio_channels"])))
    else:
        bits.append("no audio")
    return " · ".join(bits)


def human(report):
    lines = []
    header = "captionproof %s · %s" % (report["version"], os.path.basename(report["file"]))
    lines.append(header)
    spec = report["spec"]
    if spec.get("path"):
        lines.append("spec %s (preset %s)" % (spec["path"], spec["preset"]))
    else:
        lines.append("spec built from preset %s" % spec["preset"])
    for key in spec.get("unknown_keys") or []:
        lines.append("note: spec key %r is not used" % key)
    lines.append("")
    lines.append(_facts_line(report["facts"]))
    tally = report["counts"]
    lines.append("")
    lines.append("%d failed · %d warnings · %d passed · %d skipped"
                 % (tally[FAIL], tally[WARN], tally[PASS], tally[SKIP]))
    lines.append("")
    for result in report["checks"]:
        span = ""
        if result.get("start") is not None:
            span = "%s-%s" % (clock(result["start"]), clock(result.get("end")))
        label = {"fail": "FAIL", "warn": "WARN", "pass": "pass", "skip": "skip"}[result["status"]]
        lines.append("%s  %-*s %-*s %s"
                     % (label, ID_WIDTH, result["id"], TIME_WIDTH, span, result["message"]))
        if result.get("detail"):
            lines.append("      %s" % result["detail"])
    lines.append("")
    lines.append("verdict %s" % report["verdict"].upper())
    return "\n".join(lines)


def build(report):
    return json.dumps(report, indent=2, sort_keys=False) + "\n"


def write_json(report, path):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(build(report))


def annotate(path, stack, facts, tracks, results, spec, outdir):
    """Write one PNG per detected text block, with the box drawn on the frame.

    Green means the block passed every text check; red means at least one check
    flagged it. The white rectangle is the safe area from the spec.
    """
    os.makedirs(outdir, exist_ok=True)
    flagged = set()
    for result in results:
        if result.status in (FAIL, WARN):
            for box in result.boxes:
                flagged.add(tuple(box))
    left, top, right, bottom = safe_rect(spec, facts["width"], facts["height"])
    written = []
    for index, track in enumerate(tracks):
        box = stack.to_original(track.box.as_tuple())
        x0, y0, x1, y1 = box
        x0, y0 = max(0, x0 - 4), max(0, y0 - 4)
        x1 = min(facts["width"], x1 + 4)
        y1 = min(facts["height"], y1 + 4)
        color = "red" if box in flagged else "lime"
        filters = ["drawbox=x=%d:y=%d:w=%d:h=%d:color=%s@0.95:t=5"
                   % (x0, y0, max(2, x1 - x0), max(2, y1 - y0), color)]
        if (left, top, right, bottom) != (0, 0, facts["width"], facts["height"]):
            filters.append("drawbox=x=%d:y=%d:w=%d:h=%d:color=white@0.40:t=2"
                           % (left, top, max(2, right - left), max(2, bottom - top)))
        stamp = ("%05.1f" % track.first).replace(".", "-")
        target = os.path.join(outdir, "block-%02d-%ss.png" % (index + 1, stamp))
        args = ["ffmpeg", "-v", "error", "-y", "-ss", "%.3f" % stack.times[track.middle_frame()],
                "-i", path, "-frames:v", "1", "-vf", ",".join(filters), target]
        out = subprocess.run(args, capture_output=True)
        if out.returncode == 0 and os.path.exists(target):
            written.append(target)
    return written
