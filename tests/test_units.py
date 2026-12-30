import json
import os
import unittest

from captionproof import checks, detect, spec


class ContrastMathTests(unittest.TestCase):
    def test_black_on_white_is_the_maximum(self):
        self.assertAlmostEqual(detect.contrast_ratio(255, 0), 21.0, places=1)

    def test_same_colour_is_one(self):
        self.assertEqual(detect.contrast_ratio(128, 128), 1.0)

    def test_ratio_is_symmetric(self):
        self.assertAlmostEqual(detect.contrast_ratio(20, 200),
                               detect.contrast_ratio(200, 20), places=6)

    def test_mid_grey_on_light_grey_is_low(self):
        # the demo's "made for small shops" caption
        self.assertLess(detect.contrast_ratio(154, 217), 2.0)


class TextToneTests(unittest.TestCase):
    def test_light_text_on_dark_picture(self):
        values = [10, 20, 240, 250, 255]
        self.assertEqual(detect.text_tone(values, background_median=18), 255)

    def test_dark_text_on_light_picture(self):
        values = [10, 12, 200, 220, 240]
        self.assertEqual(detect.text_tone(values, background_median=230), 10)

    def test_empty(self):
        self.assertIsNone(detect.text_tone([], 100))


class BoxTests(unittest.TestCase):
    def test_iou_of_identical_boxes_is_one(self):
        box = detect.Box(0, 0, 10, 10)
        self.assertEqual(box.iou(box), 1.0)

    def test_iou_of_disjoint_boxes_is_zero(self):
        self.assertEqual(detect.Box(0, 0, 10, 10).iou(detect.Box(20, 20, 30, 30)), 0.0)

    def test_union_covers_both(self):
        joined = detect.Box(0, 0, 10, 10).union(detect.Box(5, 5, 20, 30))
        self.assertEqual(joined.as_tuple(), (0, 0, 20, 30))


class ScriptMatchTests(unittest.TestCase):
    def test_case_only_difference_is_a_full_match_ignoring_case(self):
        loose, exact = checks.similarity("power", "Power")
        self.assertEqual(loose, 1.0)
        self.assertLess(exact, 1.0)

    def test_difference_counts_characters_not_words(self):
        self.assertEqual(checks.difference("power", "Power"), 0)
        self.assertGreaterEqual(checks.difference("second line", "first line"), 5)

    def test_ocr_noise_stays_small(self):
        self.assertLessEqual(checks.difference("two words", "yO words"), 2)

    def test_punctuation_is_ignored(self):
        self.assertEqual(checks.difference("don't stop!", "dont stop"), 1)


class SpecTests(unittest.TestCase):
    def test_preset_fills_expectations(self):
        loaded = spec.load(None, "tiktok")
        self.assertEqual(loaded["expect"]["width"], 1080)
        self.assertEqual(loaded["expect"]["height"], 1920)
        self.assertEqual(loaded["text"]["safe_area"]["bottom"], 0.22)

    def test_safe_rect_from_fractions(self):
        loaded = spec.load(None, "tiktok")
        self.assertEqual(spec.safe_rect(loaded, 1080, 1920), (65, 192, 950, 1498))

    def test_unknown_preset_is_rejected(self):
        with self.assertRaises(ValueError):
            spec.load(None, "myspace")

    def test_srt_parsing(self):
        text = ("1\n00:00:00,200 --> 00:00:02,500\nTODAY ONLY\n\n"
                "2\n00:00:04,200 --> 00:00:06,500\nmade for\nsmall shops\n")
        captions = spec.parse_srt(text)
        self.assertEqual(len(captions), 2)
        self.assertEqual(captions[0]["text"], "TODAY ONLY")
        self.assertAlmostEqual(captions[0]["start"], 0.2)
        self.assertAlmostEqual(captions[1]["end"], 6.5)
        self.assertEqual(captions[1]["text"], "made for small shops")

    def test_captions_file_is_loaded_relative_to_the_spec(self):
        import tempfile
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, "c.srt"), "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,000\nhello\n")
        path = os.path.join(folder, "spec.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"preset": "tiktok", "captions_file": "c.srt"}, handle)
        loaded = spec.load(path)
        self.assertEqual(loaded["captions"][0]["text"], "hello")


class ReportTests(unittest.TestCase):
    def test_clock(self):
        self.assertEqual(checks.clock(0), "0:00.0")
        self.assertEqual(checks.clock(65.25), "1:05.2")
        self.assertEqual(checks.clock(3725.5), "1:02:05.5")


if __name__ == "__main__":
    unittest.main()
