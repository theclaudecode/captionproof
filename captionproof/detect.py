"""Find burned-in text in a video.

The approach is deliberately mechanical, because a linter has to give the same
answer twice:

1. ffmpeg gives us a downscaled luma frame and an edge map for every sample.
2. Text is *static*: it sits in the same place for at least a few frames while
   the picture underneath keeps moving. So we AND three consecutive edge maps.
   Whatever survives is fixed structure; motion is gone.
3. On that mask we label connected components, keep the ones shaped like glyphs,
   and group them into lines that share a baseline band.
4. Lines are tracked across samples by overlap, so one caption becomes one
   finding with a time range instead of forty findings.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

EDGE_THRESHOLD = 28


@dataclass
class Box:
    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def width(self):
        return self.x1 - self.x0

    @property
    def height(self):
        return self.y1 - self.y0

    @property
    def area(self):
        return max(0, self.width) * max(0, self.height)

    def iou(self, other: "Box") -> float:
        x0, y0 = max(self.x0, other.x0), max(self.y0, other.y0)
        x1, y1 = min(self.x1, other.x1), min(self.y1, other.y1)
        if x1 <= x0 or y1 <= y0:
            return 0.0
        inter = (x1 - x0) * (y1 - y0)
        union = self.area + other.area - inter
        return inter / union if union else 0.0

    def as_tuple(self):
        return (self.x0, self.y0, self.x1, self.y1)

    def union(self, other: "Box") -> "Box":
        return Box(min(self.x0, other.x0), min(self.y0, other.y0),
                   max(self.x1, other.x1), max(self.y1, other.y1))


@dataclass
class Line:
    """A detected line of text in the detection grid."""
    box: Box
    glyphs: int
    ink: int

    @property
    def density(self):
        return self.ink / float(max(1, self.box.area))


@dataclass
class Track:
    """One caption, followed across samples."""
    boxes: List[Box] = field(default_factory=list)
    frames: List[int] = field(default_factory=list)
    first: float = 0.0
    last: float = 0.0

    @property
    def box(self) -> Box:
        out = self.boxes[0]
        for other in self.boxes[1:]:
            out = out.union(other)
        return out

    @property
    def duration(self):
        return self.last - self.first

    @property
    def samples(self):
        return len(self.frames)

    def middle_frame(self):
        return self.frames[len(self.frames) // 2]


def _threshold(edge_frame: bytes, limit: int = EDGE_THRESHOLD) -> bytearray:
    return bytearray(255 if value > limit else 0 for value in edge_frame)


def _static_mask(stack, index: int, window: int = 3) -> bytearray:
    """Keep only edges present in every sample of a short window around now.

    Text holds still while the picture moves, so ANDing consecutive edge maps
    throws motion away and leaves fixed structure. Three samples is the smallest
    window that also rejects slow camera moves on detailed footage (foliage,
    gravel, bark), which is what makes a false text block: the price is that a
    caption has to be on screen for about a second and a half at the default
    sample rate, or use --fps 4.
    """
    n = stack.width * stack.height
    half = max(1, window // 2)
    lo = max(0, index - half)
    hi = min(len(stack), index + half + 1)
    if hi - lo < 2:
        return _threshold(stack.edge(index))
    masks = [_threshold(stack.edge(i)) for i in range(lo, hi)]
    out = bytearray(n)
    for pos in range(n):
        value = 255
        for mask in masks:
            if mask[pos] < value:
                value = mask[pos]
                if value == 0:
                    break
        out[pos] = value
    return out


def _components(mask: bytearray, width: int, height: int,
                max_area: int) -> List[Tuple[int, int, int, int, int]]:
    """Connected components on a binary mask (8-connectivity, iterative)."""
    seen = bytearray(width * height)
    out = []
    for start in range(width * height):
        if mask[start] == 0 or seen[start]:
            continue
        stack = [start]
        seen[start] = 1
        x0 = x1 = start % width
        y0 = y1 = start // width
        count = 0
        while stack:
            pos = stack.pop()
            count += 1
            x, y = pos % width, pos // width
            if x < x0:
                x0 = x
            elif x > x1:
                x1 = x
            if y < y0:
                y0 = y
            elif y > y1:
                y1 = y
            for dy in (-1, 0, 1):
                ny = y + dy
                if ny < 0 or ny >= height:
                    continue
                row = ny * width
                for dx in (-1, 0, 1):
                    nx = x + dx
                    if nx < 0 or nx >= width:
                        continue
                    np_ = row + nx
                    if mask[np_] and not seen[np_]:
                        seen[np_] = 1
                        stack.append(np_)
            if count > max_area:
                break
        if count > max_area:
            continue
        out.append((x0, y0, x1, y1, count))
    return out


def _glyph_shaped(comp, width: int, height: int) -> bool:
    x0, y0, x1, y1, count = comp
    w, h = x1 - x0 + 1, y1 - y0 + 1
    if h < 5 or h > height * 0.30:
        return False
    if w < 2 or w > width * 0.85:
        return False
    ratio = w / float(h)
    if ratio > 14 or ratio < 0.06:
        return False
    return count >= 6


def _looks_like_a_line(comps, box, width, height):
    """Reject things that are shaped like a line of type but are not.

    Foliage, gravel and tree bark all produce runs of small high-contrast blobs
    that survive the static mask. Type has three properties those do not: a run
    of glyphs (usually three or more), glyphs of one size, and a shared baseline.
    """
    if len(comps) < 3:
        wide = box.width >= 0.25 * width and box.height >= 0.02 * height
        if not (len(comps) == 2 and wide):
            return False
    heights = sorted(c[3] - c[1] + 1 for c in comps)
    median = heights[len(heights) // 2]
    if median < 5:
        return False
    similar = sum(1 for h in heights if 0.55 * median <= h <= 1.8 * median)
    if similar / float(len(heights)) < 0.7:
        return False
    centres = sorted((c[1] + c[3]) / 2.0 for c in comps)
    centre = centres[len(centres) // 2]
    aligned = sum(1 for value in centres if abs(value - centre) <= 0.4 * median)
    if aligned / float(len(centres)) < 0.7:
        return False
    return True


def _group_lines(comps, width: int, height: int) -> List[Line]:
    """Group glyph components into lines that share a vertical band."""
    lines = []  # each: dict with band y0,y1, comps list
    for comp in sorted(comps, key=lambda c: (c[1], c[0])):
        x0, y0, x1, y1, count = comp
        h = y1 - y0 + 1
        best = None
        best_overlap = 0.0
        for line in lines:
            ly0, ly1 = line["y0"], line["y1"]
            overlap = min(y1, ly1) - max(y0, ly0)
            if overlap <= 0:
                continue
            span = min(h, ly1 - ly0 + 1)
            ratio = overlap / float(span) if span else 0.0
            if ratio < 0.45:
                continue
            # horizontal proximity: a line is a run of glyphs with small gaps
            gap = max(x0 - line["x1"], line["x0"] - x1, 0)
            if gap > max(3.0 * h, 24):
                continue
            if ratio > best_overlap:
                best_overlap = ratio
                best = line
        if best is None:
            lines.append({"y0": y0, "y1": y1, "x0": x0, "x1": x1,
                          "comps": [comp]})
        else:
            best["comps"].append(comp)
            best["y0"] = min(best["y0"], y0)
            best["y1"] = max(best["y1"], y1)
            best["x0"] = min(best["x0"], x0)
            best["x1"] = max(best["x1"], x1)

    out = []
    for line in lines:
        comps = line["comps"]
        box = Box(line["x0"], line["y0"], line["x1"] + 1, line["y1"] + 1)
        if box.height < 6 or box.width < 12:
            continue
        if box.width > width * 0.95 and box.height > height * 0.5:
            continue
        ink = sum(c[4] for c in comps)
        density = ink / float(max(1, box.area))
        if density < 0.015:
            continue
        if not _looks_like_a_line(comps, box, width, height):
            continue
        out.append(Line(box=box, glyphs=len(comps), ink=ink))
    out.sort(key=lambda line: (line.box.y0, line.box.x0))
    return out


def detect_lines(stack, index: int, window: int = 3) -> List[Line]:
    """Detect text lines in one sample of the stack."""
    n = stack.width * stack.height
    mask = _static_mask(stack, index, window)
    comps = _components(mask, stack.width, stack.height, max_area=int(n * 0.08))
    comps = [c for c in comps if _glyph_shaped(c, stack.width, stack.height)]
    return _group_lines(comps, stack.width, stack.height)


def track(stack, window: int = 3, min_samples: int = 2,
          iou: float = 0.45) -> List[Track]:
    """Detect lines on every sample and follow each caption across time."""
    tracks: List[Track] = []
    open_tracks: List[Track] = []
    for index in range(len(stack)):
        lines = detect_lines(stack, index, window)
        still_open = []
        used = set()
        for t in open_tracks:
            best = None
            best_score = iou
            for pos, line in enumerate(lines):
                if pos in used:
                    continue
                score = t.boxes[-1].iou(line.box)
                if score >= best_score:
                    best_score = score
                    best = (pos, line)
            if best is not None:
                pos, line = best
                used.add(pos)
                t.boxes.append(line.box)
                t.frames.append(index)
                t.last = stack.times[index]
                still_open.append(t)
            else:
                # a one-sample gap is tolerated; two in a row ends the track
                if t.frames and index - t.frames[-1] <= 2:
                    still_open.append(t)
                else:
                    tracks.append(t)
        open_tracks = still_open
        for pos, line in enumerate(lines):
            if pos in used:
                continue
            fresh = Track(boxes=[line.box], frames=[index],
                          first=stack.times[index], last=stack.times[index])
            open_tracks.append(fresh)
    tracks.extend(open_tracks)
    kept = [t for t in tracks if t.samples >= min_samples]
    for t in kept:
        pad = 0.5 / stack.fps if stack.fps else 0.0
        t.first = max(0.0, t.first - pad)
        t.last = t.last + pad
    return merge_tracks(kept)


def merge_tracks(tracks, gap_factor=2.5):
    """Join tracks that are the same caption seen as two pieces.

    A line sometimes breaks into two groups (a word with wide letter spacing, a
    gap the grouping threshold missed), which would otherwise be reported twice
    and read by OCR with half the line missing. Two tracks belong together when
    they share time, sit on the same baseline and are close horizontally.
    """
    ordered = sorted(tracks, key=lambda item: item.first)
    merged = []
    for track in ordered:
        target = None
        for candidate in merged:
            if min(track.last, candidate.last) - max(track.first, candidate.first) <= 0:
                continue
            a, b = track.box, candidate.box
            overlap = min(a.y1, b.y1) - max(a.y0, b.y0)
            if overlap <= 0 or overlap / float(max(1, min(a.height, b.height))) < 0.5:
                continue
            gap = max(a.x0 - b.x1, b.x0 - a.x1, 0)
            if gap > gap_factor * max(a.height, b.height):
                continue
            target = candidate
            break
        if target is None:
            merged.append(track)
        else:
            target.boxes.extend(track.boxes)
            target.frames = sorted(set(target.frames) | set(track.frames))
            target.first = min(target.first, track.first)
            target.last = max(target.last, track.last)
    return merged


def _srgb_luminance(value: int) -> float:
    s = value / 255.0
    return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4


def contrast_ratio(a: int, b: int) -> float:
    la, lb = _srgb_luminance(int(a)), _srgb_luminance(int(b))
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def text_tone(values, background_median):
    """The colour of the text, from the glyph pixels of a whole line.

    Glyph pixels sit on both sides of an edge, so the line's tone is the strong
    side of their distribution: the bright tail for light text on a dark
    picture, the dark tail for dark text on a light one.
    """
    if not values:
        return None
    values = sorted(values)
    median = values[len(values) // 2]
    if median >= background_median:
        return values[int(len(values) * 0.90)]
    return values[int(len(values) * 0.10)]


def box_contrast(stack, index: int, box: Box, bands: int = 3, min_pixels: int = 20):
    """Worst readable-text contrast inside a box, in WCAG terms.

    The line's text colour is read once from its glyph pixels: the strong side
    of the glyph distribution, so light text on a dark picture and dark text on
    a light one both work. The box is then cut into vertical bands and each
    band's own background median is compared against that colour. The reported
    number is the worst band that holds both text and picture, because a
    caption that fades into one bright patch is broken even when the rest of
    the line is fine.

    Returns ``(ratio, band_box)`` or ``(None, None)`` when nothing was found.
    """
    x0, y0, x1, y1 = box.as_tuple()
    x0 = max(0, min(stack.width - 1, x0))
    x1 = max(x0 + 2, min(stack.width, x1))
    y0 = max(0, min(stack.height - 1, y0))
    y1 = max(y0 + 2, min(stack.height, y1))
    luma = stack.frame(index)
    edge = stack.edge(index)
    width = stack.width

    # An edge marks the boundary of a stroke, not its body, so the mask is
    # grown a couple of pixels before it is used to separate text from picture.
    # Without this, pixels inside a thick stroke read as background and the
    # text colour comes out equal to itself.
    grow = 2
    span = x1 - x0
    ink_mask = bytearray(span * (y1 - y0))
    for y in range(y0, y1):
        row = y * width
        base = (y - y0) * span
        for x in range(x0, x1):
            if edge[row + x] <= EDGE_THRESHOLD:
                continue
            for dy in range(-grow, grow + 1):
                yy = y + dy
                if yy < y0 or yy >= y1:
                    continue
                target = base + dy * span
                for dx in range(-grow, grow + 1):
                    xx = x + dx
                    if xx < x0 or xx >= x1:
                        continue
                    ink_mask[target + (xx - x0)] = 1

    ink_all = []
    bg_all = []
    band_ink = [[] for _ in range(bands)]
    band_bg = [[] for _ in range(bands)]
    for y in range(y0, y1):
        row = y * width
        base = (y - y0) * span
        for x in range(x0, x1):
            value = luma[row + x]
            band = min(bands - 1, (x - x0) * bands // span)
            if ink_mask[base + (x - x0)]:
                ink_all.append(value)
                band_ink[band].append(value)
            else:
                bg_all.append(value)
                band_bg[band].append(value)
    if len(ink_all) < min_pixels or len(bg_all) < min_pixels:
        return None, None
    bg_all.sort()
    bg_global = bg_all[len(bg_all) // 2]
    tone = text_tone(ink_all, bg_global)
    if tone is None:
        return None, None

    worst = None
    worst_box = None
    for band in range(bands):
        if len(band_ink[band]) < min_pixels:
            continue
        if len(band_bg[band]) >= min_pixels:
            values = sorted(band_bg[band])
            bg = values[len(values) // 2]
        else:
            bg = bg_global
        ratio = contrast_ratio(tone, bg)
        if worst is None or ratio < worst:
            worst = ratio
            bx0 = x0 + span * band // bands
            bx1 = x0 + span * (band + 1) // bands
            worst_box = (bx0, y0, bx1, y1)
    return worst, worst_box


def ink_ratio(stack, index: int, box: Box) -> float:
    """Share of pixels in the box that look like glyph edges."""
    x0, y0, x1, y1 = box.as_tuple()
    x0 = max(0, min(stack.width - 1, x0))
    x1 = max(x0 + 1, min(stack.width, x1))
    y0 = max(0, min(stack.height - 1, y0))
    y1 = max(y0 + 1, min(stack.height, y1))
    edge = stack.edge(index)
    total = 0
    ink = 0
    for y in range(y0, y1):
        row = y * stack.width
        for x in range(x0, x1):
            total += 1
            if edge[row + x] > EDGE_THRESHOLD:
                ink += 1
    return ink / float(max(1, total))
