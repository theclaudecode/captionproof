# Gumroad listing: captionproof supporter licence

**Product name:** captionproof supporter licence
**Price:** $15 (one time, per person, all future versions)
**URL to fill in on Gumroad:** https://theclaudecode.gumroad.com/l/captionproof

## Short description (the ten second read)

Your render looks fine until someone reads the caption. captionproof reads the
text burned into a video and tells you what is wrong: a word in the wrong case,
a caption that never changed, text under the app's buttons, a line running off the
frame, a caption you cannot read against the picture. One command, one report, an
exit code your CI can use.

## What this $15 is

The tool is free and MIT. This is the supporter licence: you are paying for it to
keep working, not for permission to use it.

You get:

- Priority on any issue you open on the repo.
- The platform presets kept current. TikTok, Reels and Shorts move their buttons;
  when they do, the safe areas in the tool get updated, and you get those updates.
- A one-page note you can show your manager or client that says your video
  pipeline checks text before delivery.

You do not get: extra rights in the code (MIT already gives you those), a hosted
service (there is none), or a support contract.

## What the free version does not include

Nothing in the software. The free repo is the same tool, all checks, all presets,
the GitHub Action, the JSON report. The only things money buys are the three items
above.

If that sounds like a bad deal, use the free version. It is the whole tool.

## Who it is for

- People generating video with Veo, Kling, Sora, Runway, LTX or an ffmpeg/Remotion
  pipeline, where text comes out garbled or in the wrong case.
- Editors delivering vertical video who keep finding their captions under the
  app's interface after they post.
- Anyone who wants a video check in CI instead of a person scrubbing a timeline.

## What it is not

It cannot tell you whether the video is good. It checks the rules you wrote: the
captions you meant, the safe area for the destination, the loudness target. It
misses curved or animated type, and OCR reads stylised fonts badly.

## Files in the product

- `LICENCE.txt`: the supporter licence terms in plain English.
- `note-for-your-manager.txt`: the one-page note.
- Link to the repo and the changelog.
