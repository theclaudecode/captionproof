"""Command line entry point."""
from __future__ import annotations

import argparse
import os
import sys

from . import __version__, checks, detect, frames, ocr, report as reporting, spec as specmod
from .checks import FAIL, SKIP, WARN

EXIT_OK, EXIT_FAIL, EXIT_ERROR = 0, 1, 2

DESCRIPTION = """\
Check a finished video against what it is supposed to be.

It finds the text burned into the picture, then reports what is wrong with it:
words that do not match the script, text outside the platform safe area, text
running into a frame edge, captions that are unreadable against the picture, and
captions that never change. The usual delivery checks (black, frozen picture,
loudness, true peak, duration, resolution) run too, so one command gives one
report.
"""


def build_parser():
    parser = argparse.ArgumentParser(
        prog="captionproof", description=DESCRIPTION,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Exit codes: 0 clean, 1 findings, 2 the tool could not run.")
    parser.add_argument("--version", action="version", version="captionproof " + __version__)
    sub = parser.add_subparsers(dest="command")

    check = sub.add_parser("check", help="check one video")
    check.add_argument("video")
    check.add_argument("--spec", help="rules file (JSON)")
    check.add_argument("--preset", help="platform preset: %s" % ", ".join(sorted(specmod.PRESETS)))
    check.add_argument("--json", action="store_true", help="print the JSON report instead of the text one")
    check.add_argument("--report", metavar="PATH", help="also write the JSON report here")
    check.add_argument("--annotate", metavar="DIR", help="write a PNG per text block with its box drawn")
    check.add_argument("--fps", type=float, default=2.0, help="samples per second (default 2)")
    check.add_argument("--width", type=int, default=480, help="analysis width in pixels (default 480)")
    check.add_argument("--no-ocr", action="store_true", help="skip reading the text with tesseract")
    check.add_argument("--fail-on", choices=["fail", "warn"], default="fail",
                       help="what makes the exit code 1 (default: fail)")
    check.add_argument("--quiet", action="store_true", help="print nothing, only set the exit code")

    sub.add_parser("presets", help="list the platform presets")
    sub.add_parser("doctor", help="show what this machine can run")
    return parser


def _facts_block(facts):
    return {
        "width": facts["width"], "height": facts["height"],
        "duration": round(facts["duration"], 3), "fps": round(facts["fps"], 3),
        "video_codec": facts["video_codec"], "pix_fmt": facts["pix_fmt"],
        "has_audio": facts["has_audio"], "audio_codec": facts["audio_codec"],
        "audio_channels": facts["audio_channels"], "audio_rate": facts["audio_rate"],
        "size_bytes": facts["size_bytes"],
    }


def run_check(args):
    if not os.path.exists(args.video):
        sys.stderr.write("captionproof: no such file: %s\n" % args.video)
        return EXIT_ERROR
    spec = specmod.load(args.spec, args.preset)
    facts = frames.probe(args.video)
    stack = frames.sample(args.video, facts, fps=args.fps, width=args.width)
    tracks = detect.track(stack)
    ignored = spec["text"].get("ignore") or []
    if ignored:
        keep = []
        for track in tracks:
            if checks._ignored(track.box, ignored, stack.scale) is None:
                keep.append(track)
        tracks = keep
    results = checks.run_all(args.video, facts, stack, tracks, spec, use_ocr=not args.no_ocr)
    data = {
        "tool": "captionproof",
        "version": __version__,
        "file": os.path.abspath(args.video),
        "spec": {"path": spec["source"], "preset": spec["preset"],
                 "name": spec["name"], "unknown_keys": spec["unknown_keys"]},
        "facts": _facts_block(facts),
        "counts": reporting.counts(results),
        "verdict": reporting.verdict(results, args.fail_on),
        "checks": [result.as_dict() for result in results],
        "text_blocks": [{
            "start": round(track.first, 3), "end": round(track.last, 3),
            "box": list(stack.to_original(track.box.as_tuple())),
            "samples": track.samples,
        } for track in tracks],
        "settings": {"fps": args.fps, "width": args.width, "ocr": not args.no_ocr},
    }
    if args.annotate:
        data["annotated"] = reporting.annotate(args.video, stack, facts, tracks,
                                               results, spec, args.annotate)
    if args.report:
        reporting.write_json(data, args.report)
    if not args.quiet:
        if args.json:
            sys.stdout.write(reporting.build(data))
        else:
            sys.stdout.write(reporting.human(data) + "\n")
    return EXIT_FAIL if data["verdict"] == "fail" else EXIT_OK


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    known = {"check", "presets", "doctor"}
    if argv and argv[0] not in known and not argv[0].startswith("-"):
        argv.insert(0, "check")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return EXIT_OK
    try:
        if args.command == "check":
            return run_check(args)
        if args.command == "presets":
            for name in sorted(specmod.PRESETS):
                expect = specmod.PRESETS[name]["expect"]
                size = ("%sx%s" % (expect["width"], expect["height"])
                        if expect.get("width") else "any size")
                span = ("%s-%ss" % (expect["duration"][0], expect["duration"][1])
                        if expect.get("duration") else "any length")
                lufs = ("%s-%s LUFS" % (expect["lufs"][0], expect["lufs"][1])
                        if expect.get("lufs") else "no loudness target")
                print("%-8s %-12s %-14s %s" % (name, size, span, lufs))
            return EXIT_OK
        if args.command == "doctor":
            print("captionproof %s" % __version__)
            print("python      %s" % sys.version.split()[0])
            for name in ("ffmpeg", "ffprobe"):
                print("%-11s %s" % (name, _which(name)))
            print("%-11s %s" % ("tesseract", ocr.version() or _which("tesseract")))
            print("%-11s %s" % ("ocr", "on" if ocr.available() else "off (text cannot be read)"))
            return EXIT_OK
    except (frames.ToolError, ValueError, OSError) as error:
        sys.stderr.write("captionproof: %s\n" % error)
        return EXIT_ERROR
    parser.print_help()
    return EXIT_OK


def _which(name):
    from shutil import which
    return which(name) or "not found"


if __name__ == "__main__":
    sys.exit(main())
