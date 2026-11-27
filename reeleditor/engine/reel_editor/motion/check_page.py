"""The motion page, drawn by a real browser: the check to run on a computer before its first cut with cards, because
the browser on that computer is the one that draws them.

It draws a sample document box and a sample card on the page, frame by frame, as a cut does, and checks:
- one frame per frame asked for, and the same moment drawn twice is the same picture;
- the layer is see-through outside the box, the box solid, the last captured row empty;
- the marks and the stamp are the mark colour, and the stamp hangs over the box's lower edge;
- the card types its word.

Run: reel-editor check   (exit 0: the page draws as it should)"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

from .. import cutter as of

from . import layered, motion

BOX = {"width": 1040, "height": 620, "top": 30, "edge": 6}
DOC = {"paragraphs": [
    "**Monday's plan:** film three reels before lunch, one take each. The first take is the one to keep, "
    "so there is no need to say a line twice.",
    "**Friday's note:** the last take is the one to keep. \"Say it again until it lands. The editor cuts the rest.\""]}
WINDOWS = [   # a document and a card, timed in seconds on the cut
    {"start": 7.94, "end": 19.88, "kind": "doc", "doc": DOC, "marks": [
        {"mark": "highlight", "text": "The first take is the one to keep", "at": 9.14},
        {"mark": "view", "text": "The first take is the one to keep", "at": 11.54},
        {"mark": "highlight", "text": "the last take is the one to keep.", "at": 12.34},
        {"mark": "fit", "at": 14.34},
        {"mark": "strike", "text": "The first take is the one to keep", "at": 15.96},
        {"mark": "stamp", "label": "NEWER WINS", "at": 15.96}]},
    {"start": 30.813, "end": 35.433, "kind": "card", "text": "Step ONE", "sub": "film it with the top third clear",
     "marks": [{"mark": "type", "text": "ONE", "at": 31.433}]}]


def _pixels(im) -> list[tuple]:
    data, n = im.tobytes(), len(im.getbands())
    return [tuple(data[i:i + n]) for i in range(0, len(data), n)]


def run(work: Path) -> list[str]:
    """Draw and check; returns the failures (an empty list when the page draws as it should)."""
    from PIL import Image
    fails = []
    page = work / "page"
    motion.prepare(page)
    shutil.copy(Path(of.FONTS) / "Oswald-SemiBold.ttf", page / "fonts")
    data = motion.plan_boxes(WINDOWS, when=lambda v, after=0.0: float(v), total=35.433, box=BOX, cover=632,
                             cover_width=748, sizes={})
    layered.draw_assets(data, WINDOWS, page)
    motion.write_data(page, data)
    clip = motion.clip_height(data["boxes"])
    shots = []
    for name, (n0, n1) in (("a", (489, 497)), ("b", (489, 497)), ("card", (942, 952))):
        got = motion.capture(page, work / name, n0, n1, clip)
        if got != n1 - n0:
            fails.append(f"capture {name}: {got} frames, not {n1 - n0}")
        shots.append([p.read_bytes() for p in sorted((work / name).glob("f*.png"))])
    if shots[0] != shots[1]:
        fails.append("the same moment drawn twice came out different")
    im = Image.open(work / "a" / "f00007.png").convert("RGBA")               # frame 496: the stamp has landed
    w, h = im.size
    alpha = im.getchannel("A")
    box = data["boxes"][0]
    if max(alpha.getpixel((x, y)) for x in (0, 10, 1070, 1079) for y in range(0, h, 7)) != 0:
        fails.append("the layer is not see-through outside the box")
    if alpha.getpixel((540, 300)) != 255:
        fails.append("the box is not solid")
    if max(alpha.crop((0, h - 1, w, h)).tobytes()) != 0:
        fails.append("something is painted on the last captured row")
    want = tuple(int(motion.mark_color()[i:i + 2], 16) for i in (1, 3, 5))
    marked = sum(1 for p in _pixels(im) if all(abs(p[i] - want[i]) < 8 for i in range(3)))
    if marked < 5000:
        fails.append(f"the marks and the stamp are not the mark colour {motion.mark_color()} ({marked} pixels of it)")
    if max(alpha.crop((0, box["y"] + box["h"], w, h - 1)).tobytes()) != 255:
        fails.append("the stamp does not hang over the box's lower edge")
    first, last = (Image.open(work / "card" / f).convert("L") for f in ("f00000.png", "f00009.png"))
    if sum(first.point(lambda v: 255 if v > 200 else 0).tobytes()) >= sum(last.point(lambda v: 255 if v > 200 else 0).tobytes()):
        fails.append("the card did not type its word")
    return fails


def main() -> int:
    with tempfile.TemporaryDirectory() as d:
        try:
            fails = run(Path(d))
        except Exception as e:                                  # a missing browser or font is a failed check, said
            fails = [f"{type(e).__name__}: {e}"]
    for f in fails:
        print(f"FAIL {f}")
    print("the motion page draws as it should" if not fails
          else f"{len(fails)} problem(s): cut with --without-cards until `reel-editor doctor` passes")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
