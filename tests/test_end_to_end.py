"""End to end: render a video with known defects, check the report finds them."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def font():
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            return path
    return None


def render(target, captions, width=480, height=854, duration=6.0):
    filters = []
    for caption in captions:
        filters.append(
            "drawtext=fontfile=%s:text='%s':fontsize=%d:fontcolor=white:x=%s:y=%d:"
            "enable='between(t,%.2f,%.2f)'"
            % (font(), caption["text"], caption.get("size", 40), caption.get("x", "(w-text_w)/2"),
               caption.get("y", 400), caption["start"], caption["end"]))
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
         "-i", "gradients=s=%dx%d:c0=0x0e1620:c1=0x24323e:speed=0.06:d=%.2f:r=30"
               % (width, height, duration),
         "-vf", ",".join(filters), "-t", "%.2f" % duration,
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-pix_fmt", "yuv420p", target], check=True)


def run_cli(*args):
    out = subprocess.run([sys.executable, "-m", "captionproof"] + list(args),
                         capture_output=True, cwd=ROOT)
    return out.returncode, out.stdout.decode("utf-8", "replace"), out.stderr.decode("utf-8", "replace")


@unittest.skipUnless(HAVE_FFMPEG and font(), "needs ffmpeg and a bold font")
class EndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix="captionproof-test-")
        cls.video = os.path.join(cls.folder, "reel.mp4")
        render(cls.video, [
            dict(text="TODAY ONLY", start=0.2, end=2.6, x="w-text_w+20", y=300),
            dict(text="Power", start=2.8, end=5.4, y=500),
        ])
        cls.spec = os.path.join(cls.folder, "spec.json")
        with open(cls.spec, "w", encoding="utf-8") as handle:
            json.dump({
                "preset": "tiktok",
                "expect": {"width": 480, "height": 854, "duration": [1, 12]},
                "captions": [{"text": "TODAY ONLY", "start": 0.2, "end": 2.6},
                             {"text": "power", "start": 2.8, "end": 5.4}],
            }, handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_finds_the_clipped_text_and_the_wrong_case(self):
        code, out, err = run_cli("check", self.video, "--spec", self.spec)
        self.assertEqual(code, 1, err)
        self.assertIn("text.frame_edge", out)
        self.assertIn("Power", out)
        self.assertIn("text.matches_script", out)

    def test_json_report_is_machine_readable(self):
        report_path = os.path.join(self.folder, "report.json")
        code, out, err = run_cli("check", self.video, "--spec", self.spec,
                                 "--json", "--report", report_path, "--quiet")
        self.assertEqual(code, 1, err)
        self.assertEqual(out, "")
        with open(report_path, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data["verdict"], "fail")
        self.assertEqual(data["tool"], "captionproof")
        ids = [check["id"] for check in data["checks"]]
        self.assertIn("text.frame_edge", ids)
        self.assertIn("file.resolution", ids)
        self.assertIn("text_blocks", data)
        for check in data["checks"]:
            self.assertIn(check["status"], ("pass", "warn", "fail", "skip"))

    def test_a_clean_render_passes(self):
        clean = os.path.join(self.folder, "clean.mp4")
        render(clean, [dict(text="hello there", start=0.2, end=4.4, y=400)])
        clean_spec = os.path.join(self.folder, "clean.json")
        with open(clean_spec, "w", encoding="utf-8") as handle:
            json.dump({"preset": "tiktok",
                       "expect": {"width": 480, "height": 854, "duration": [1, 12]},
                       "captions": [{"text": "hello there", "start": 0.2, "end": 4.4}]},
                      handle)
        code, out, err = run_cli("check", clean, "--spec", clean_spec)
        self.assertEqual(code, 0, out + err)
        self.assertIn("verdict PASS", out)

    def test_presets_and_doctor_do_not_crash(self):
        code, out, err = run_cli("presets")
        self.assertEqual(code, 0, err)
        for name in ("tiktok", "reels", "shorts", "youtube", "square", "any"):
            self.assertIn(name, out)
        code, out, err = run_cli("doctor")
        self.assertEqual(code, 0, err)
        self.assertIn("ffmpeg", out)

    def test_missing_file_is_an_error_not_a_pass(self):
        code, out, err = run_cli("check", os.path.join(self.folder, "nope.mp4"))
        self.assertEqual(code, 2)
        self.assertIn("no such file", err)

    def test_no_ocr_still_reports_geometry(self):
        code, out, err = run_cli("check", self.video, "--spec", self.spec, "--no-ocr")
        self.assertEqual(code, 1, err)
        self.assertIn("text.frame_edge", out)
        self.assertIn("tesseract is not installed", out)


if __name__ == "__main__":
    unittest.main()
