# Two posts, ready to publish. Not posted by anyone.

He has no Reddit account set up for this yet, so these are drafts for him.

---

## 1. r/aivideomaking

**Title:** I built a linter for the text in AI video, because garbled captions kept shipping

**Body:**

I make short videos with an ffmpeg pipeline, and the failures that reached
viewers were never the picture. They were the text.

Three that shipped before I built this:

- a caption that said "Power" where the script said "power", because a text
  tool was lifting descenders above the baseline
- a line of type running 34px off the right edge of the frame
- a photo from 1943 sitting under a December 2001 event, unlabelled

The first two are text bugs, and none of the usual QC tools look at text.
ffmpeg's own detectors check black frames, frozen frames and loudness. There are
plenty of free tools for that. Nothing reads what is on screen and compares it to
what you wrote.

So: captionproof. It decodes the video, finds the text that is burned in (static
high-contrast structure that survives across frames, while the picture moves),
reads it with tesseract, and compares it to a small JSON file where you wrote the
captions you meant. Then it reports:

```
FAIL  text.matches_script    0:08.8-0:09.8 screen reads "Power", the script says "power" (the letters differ)
FAIL  text.frame_edge        0:00.0-0:01.8 text is cut off at the right frame edge
FAIL  text.safe_area         0:12.2-0:13.8 text runs 266 px past the bottom safe edge
FAIL  text.contrast          0:04.2-0:07.8 text sits at 1.9:1 against its background, under 4.5:1
FAIL  video.freeze           0:06.5-0:08.5 picture frozen for 2.00s
```

It also does loudness, true peak, duration, resolution and black/freeze, so it is
one command instead of three.

It is not a model and it does not upload anything. ffmpeg and Python, MIT, no
account. The demo in the repo is a 20 second vertical ad with five text defects
baked in, and the same ad with them removed: 10 findings on one, 0 on the other.

What it does not do: curved, rotating or animated type. Captions shorter than
about half a second at the default sample rate. Script fonts, which tesseract
reads badly.

https://github.com/theclaudecode/captionproof

Happy to hear which checks would actually matter for your workflow. The safe-area
numbers are the part I trust least, because the apps change them.

---

## 2. A GitHub Action / AI-video developer audience (r/SideProject or a dev forum)

**Title:** An exit code for "the caption on screen says the wrong word"

**Body:**

Every video pipeline I have seen has the same hole: the build passes, the render
finishes, and nobody reads the text that came out. When an LLM writes the
captions and another model draws them, "power" can come out as "Power" and the
pipeline is still green.

captionproof is a small CLI and a GitHub Action that closes that hole. You give it
the video and a rules file with the captions you meant:

```json
{
  "preset": "tiktok",
  "captions": [
    { "text": "TODAY ONLY", "start": 0.2, "end": 2.5 },
    { "text": "power", "start": 8.4, "end": 10.5 }
  ]
}
```

Then:

```yaml
- uses: theclaudecode/captionproof@main
  with:
    video: out/reel.mp4
    spec: out/reel.spec.json
```

Exit 0 clean, 1 findings, 2 could not run. The JSON report has a timestamp and a
box for every finding, and `--annotate` writes the frames with the boxes drawn so
you can look at what it flagged.

How it works, briefly: three consecutive edge maps are ANDed, so motion
disappears and fixed structure stays. What is left is grouped into lines, tracked
across samples, and read with tesseract. Contrast is a WCAG ratio of the line's
own colour against the picture in bands across it, worst band reported.

Honest limits: it is a geometric detector, not a model, so curved and animated
type is missed and a busy background can produce a false block (there is an
`ignore` region for a logo). It needs ffmpeg and, for the text checks, tesseract.

MIT. https://github.com/theclaudecode/captionproof
