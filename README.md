# captionproof

**Your render has captions. Are they the words you wrote?**

[Landing page](https://captionproof.pages.dev/) · [Install](#install) · [What it catches](#what-it-catches)

captionproof finds the text burned into a finished video, reads it, and tells you
what is wrong before you post: a caption that says something else, a word in the
wrong case, text under the app's buttons, a line running off the frame, a caption
you cannot read against the picture, a caption that never changes. It also runs
the usual delivery checks, so one command gives one report.

It needs `ffmpeg`, Python 3.9+, and nothing else. `tesseract` is needed only to
read the words.

```
$ captionproof check reel.mp4 --spec reel.spec.json
```

```
captionproof 0.1.0 · reel-broken.mp4
spec examples/out/reel-broken.spec.json (preset tiktok)

1080x1920 · 30.0 fps · 20.0s · h264 · aac 48 kHz mono

10 failed · 0 warnings · 7 passed · 0 skipped

FAIL  audio.peak                           true peak -0.4 dBFS is over the -1 limit and will clip
FAIL  text.changes                         one caption stayed on screen for 2 different script lines: "first line", "second line"
      the text never changed; the screen kept reading "first line"
FAIL  text.frame_edge        0:00.0-0:01.8 text is cut off at the right frame edge
      box x 497-1078, y 799-868 in a 1080x1920 frame
FAIL  text.safe_area         0:00.0-0:01.8 text runs 128 px past the right safe edge
      safe area is x 65-950, y 192-1498; this text is x 497-1078, y 799-868
FAIL  text.contrast          0:04.2-0:07.8 text sits at 1.9:1 against its background, under 4.5:1
      at 0:04.5 the text tone and the picture behind it are too close
FAIL  video.freeze           0:06.5-0:08.5 picture frozen for 2.00s from 0:06.5
FAIL  text.matches_script    0:08.8-0:09.8 screen reads "Power", the script says "power" (the letters differ)
      same words, different characters: case or a glyph substitution changed the text
FAIL  text.safe_area         0:12.2-0:13.8 text runs 266 px past the bottom safe edge
      safe area is x 65-950, y 192-1498; this text is x 306-772, y 1701-1764
FAIL  video.black            0:15.0-0:15.5 0.53s of black from 0:15.0 to 0:15.5
FAIL  text.matches_script    0:16.2-0:19.8 screen reads "first line", the script says "second line"
pass  audio.loudness                       -14.9 LUFS, inside -16 to -12 LUFS
pass  file.duration                        20.0s, inside 8-30s
pass  file.resolution                      1080x1920 as specified
pass  text.matches_script    0:00.0-0:01.8 "TODAY ONLY" reads as written
pass  text.matches_script    0:04.2-0:07.8 "made for small shops" reads as written
pass  text.matches_script    0:12.2-0:13.8 "two words" reads as written
pass  text.matches_script    0:16.2-0:19.8 "first line" reads as written

verdict FAIL
```

That is the demo in `examples/`: a 20 second vertical ad with five text defects,
a frozen picture, half a second of black and a clipped audio peak, all rendered
by `examples/make_demo.py`. The same ad with the defects removed:

```
captionproof 0.1.0 · reel-clean.mp4
spec /workspace/captionproof/examples/out/reel-clean.spec.json (preset tiktok)

1080x1920 · 30.0 fps · 20.0s · h264 · aac 48 kHz mono

0 failed · 0 warnings · 16 passed · 0 skipped

pass  audio.loudness                       -14.0 LUFS, inside -16 to -12 LUFS
pass  audio.peak                           -5.3 dBFS true peak, under the -1 limit
pass  file.duration                        20.0s, inside 8-30s
pass  file.resolution                      1080x1920 as specified
pass  text.changes                         captions change with the script
pass  text.contrast                        5 text block(s) at 13.2:1 or better
pass  text.frame_edge                      no text within 24 px of a frame edge
pass  text.matches_script    0:00.0-0:01.8 "TODAY ONLY" reads as written
pass  text.safe_area                       5 text block(s) inside the safe area
pass  video.black                          no black frames
pass  video.freeze                         picture keeps moving
pass  text.matches_script    0:04.2-0:05.8 "made for small shops" reads as written
pass  text.matches_script    0:08.8-0:09.8 "power" reads as written
pass  text.matches_script    0:12.2-0:13.8 "two words" reads as written
pass  text.matches_script    0:16.2-0:19.8 "first line" reads as written
pass  text.matches_script    0:16.2-0:19.8 "second line" reads as written

verdict PASS
```

## What it catches

| check | what it means |
| --- | --- |
| `text.matches_script` | the words on screen are not the words in your script. Wrong words, wrong case (`Power` for `power`), or text an image model garbled |
| `text.changes` | one caption stayed up while the script moved on |
| `text.safe_area` | text sits where the app puts its buttons, caption or tabs |
| `text.frame_edge` | text is cut off at the frame edge |
| `text.contrast` | the text is too close in tone to the picture behind it (WCAG ratio, worst patch, not the average) |
| `video.black` | a black gap, including the one at the end when a composition is shorter than its audio |
| `video.freeze` | the picture stops moving |
| `audio.loudness` | integrated loudness outside the target for the destination |
| `audio.peak` | true peak over the ceiling, so it clips |
| `file.duration` | the file is the wrong length for the destination |
| `file.resolution` | the file is the wrong size |

## Install

```
git clone https://github.com/theclaudecode/captionproof
cd captionproof
python3 -m captionproof check your-video.mp4 --preset tiktok
```

or, to get a `captionproof` command on your PATH:

```
pipx install git+https://github.com/theclaudecode/captionproof
```

`captionproof doctor` prints what this machine can do.

## Run it

```
captionproof check VIDEO [--spec rules.json] [--preset tiktok]
```

Useful flags:

| flag | what it does |
| --- | --- |
| `--json` | print the JSON report instead of the text one |
| `--report out.json` | also write the JSON report to a file |
| `--annotate dir/` | write a PNG per text block with the box drawn on the frame: green passed, red flagged |
| `--fps 4` | sample more often (default 2). Raise it for fast cuts and captions shorter than a second |
| `--no-ocr` | skip reading the words; geometry, contrast and delivery checks still run |
| `--fail-on warn` | treat warnings as failures |
| `--quiet` | no output, only the exit code |

Exit codes: `0` clean, `1` findings, `2` the tool could not run. That is the whole
CI contract.

## The rules file

Everything is measured against a small JSON file you write before you look at the
render, so the targets cannot drift towards the result.

```json
{
  "preset": "tiktok",
  "expect": { "duration": [8, 30], "lufs": [-16, -12], "true_peak_db": -1.0 },
  "text": {
    "min_contrast": 4.5,
    "edge_margin_px": 24,
    "ignore": [{ "x": 0, "y": 0, "w": 240, "h": 120, "reason": "channel logo" }]
  },
  "captions": [
    { "text": "TODAY ONLY", "start": 0.2, "end": 2.5 },
    { "text": "power", "start": 8.4, "end": 10.5 }
  ]
}
```

`captions_file` works too, if your captions live in a `.srt`. `allow_black` and
`allow_freeze` take `[[start, end], ...]` for gaps you meant to have; they are
reported as `skip` with the reason, not hidden.

Presets: `tiktok`, `reels`, `shorts`, `youtube`, `square`, `any`. A preset fills
in the safe area, the size and the loudness target; anything in your file wins
over it. `captionproof presets` lists them. The safe-area numbers are the
fractions each app covers with its own interface, and they change: they are in
`captionproof/spec.py` if yours differ.

## In CI

```yaml
name: video
on: [push]
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: theclaudecode/captionproof@main
        with:
          video: out/reel.mp4
          spec: out/reel.spec.json
          annotate: out/annotated
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: captionproof
          path: |
            captionproof-report.json
            out/annotated
```

### Evidence beyond the demo

The demo is synthetic, so the detector was also run against a real 10 second
1280x720 clip (Big Buck Bunny, no text anywhere in it): 0 findings, no invented
text blocks. The same clip with two captions burned in produced two blocks, the
case bug in one of them, and a genuine 3.2:1 contrast problem where the white
type crossed bright foliage. White text on a busy picture is where OCR struggles:
that line came back as a warning rather than a false failure.

## How it works

1. ffmpeg decodes the video twice in one pass: a downscaled luma stream and an
   edge stream.
2. Text is static. Three consecutive edge maps are ANDed, which keeps fixed
   structure and throws away motion. What is left is labelled into components,
   filtered by glyph shape, and grouped into lines that share a baseline.
3. Lines are tracked across samples, so one caption becomes one finding with a
   time range. Pieces of the same line are joined.
4. Contrast is measured on the text's own colour against the picture in bands
   across the line, and the worst band is reported.
5. The words come from `tesseract` on the line crop, compared to your script
   case-sensitively, so a rendering bug that capitalises a lowercase word shows
   up as a finding rather than passing.

No model, no API, no account, no upload. The same file and the same spec give
the same report.

## What it does not do

- It cannot tell you whether the video is good. It tells you whether it matches
  the rules you wrote.
- The text detector is geometric. It wants text that is roughly horizontal, well
  separated from its background, and on screen for about a second and a half at
  the default sample rate, because three consecutive samples have to agree.
  Curved, rotating, hand-drawn or animated type is missed. Use `--fps 4` for fast
  cuts and short captions.
- A busy background can produce a false text block. `text.ignore` excludes a logo
  or a fixed graphic.
- OCR reads printed-style text. Script faces, very small text, decorative fonts
  and white text over a busy picture are read badly. When tesseract's own
  confidence is under 55 the finding is a `WARN` that says it could not read the
  line reliably, not a `FAIL` that accuses the render of a wrong word. A `WARN`
  is your cue to look at it.
- Contrast is a WCAG calculation on luma, not a calibrated measurement.
- Developed and tested on Linux with ffmpeg 8.1 and tesseract 4.1. ffmpeg 5+ and
  Python 3.9+ should work; the tests run on every push.

## Licence

MIT, in [LICENSE](LICENSE). Use it at work, fork it, sell a service with it; the
licence puts no limit on that.

If the tool saves you a bad upload, there is a $15 supporter licence: priority on
your issues and the platform presets kept current as the apps move their buttons.
It buys no extra rights in the code, because MIT already gives you those. Ask in
an [issue](https://github.com/theclaudecode/captionproof/issues/new?title=supporter%20licence)
and a payment link comes back; the store front is not up yet. More at
[captionproof.pages.dev](https://captionproof.pages.dev/).
