"""Motion inside the box.

Every shot in the top third becomes a box on one see-through GSAP page, `pages/layer.html`, captured frame by frame.
This module does the deciding and the timing, in Python, so it is tested offline: where each box sits (1040x620 at
most, 30 from the top, a 6px white edge, wide enough and low enough to cover the hook), when it lands and leaves, and
when each mark happens. The page only draws what `data.json` says.

The moves, each started by a word the speaker says:
- every box LANDS WITH WEIGHT: most of the way in 0.16 s, a 10px settle, then still;
- `highlight` runs a marker in the mark colour across a line, word by word; `strike` crosses it out;
- `stamp` presses a label onto the box's lower edge (tilted, a 3-frame hang, then one frame to land);
- `tick` puts a tick in the mark colour before a line; `view` and `fit` move the camera inside a document; `zoom`
  closes in on a line or a part of a picture while the box holds still;
- on a card, `type` types its words out letter by letter, and `count` counts its number up from zero.

A `doc` shot is a document drawn from its real text, light on near-black, so a mark can land on exact words: a page
of notes, a list, a quote."""
from __future__ import annotations

import html
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path

from ..env import ReelError

FPS = 30
PAGES = Path(__file__).resolve().parent / "pages"
LAND, SETTLE, LIFT, SWAP = 0.16, 0.09, 0.15, 0.25   # landing, its settle, a lift out, and when a box under a new one goes
HIGHLIGHT_STEP, STRIKE_STEP, TYPE_STEP, COUNT_S = 0.07, 0.06, 0.06, 0.8
STAMP_DELAY, STAMP_HANG = 0.35, 0.10                # the stamp appears this long after its word, hangs, then lands
DOC_MARKS = ("highlight", "strike", "tick", "view", "fit", "zoom", "stamp")
CARD_MARKS = ("type", "count", "stamp")
PICTURE_MARKS = ("zoom", "stamp")


class MotionError(ReelError, ValueError):
    """A shot or mark the page cannot draw, said in words the plan's author can act on."""


def on_frame(t: float) -> float:
    """The first frame at or after `t`, as a time: where a sound for that moment goes."""
    return math.ceil(t * FPS - 1e-6) / FPS


# ── where a box sits (the plain cut's rules, from cutter.build_graph) ────────────────────────────────────────────

def fit(src: tuple[int, int], room: tuple[int, int]) -> tuple[int, int]:
    """A picture fitted inside `room`, aspect kept, even sizes (the frame is yuv420p)."""
    s = min(room[0] / src[0], room[1] / src[1])
    return max(2, int(src[0] * s) // 2 * 2), max(2, int(src[1] * s) // 2 * 2)


def geometry(kind: str, size: tuple[int, int] | None, box: dict, *, cover: int, cover_width: int) -> dict:
    """The box for one shot: {x, y, w, h, iw, ih}. A picture narrower than the hook sits on a dark panel as wide as
    the hook, and one shorter than the hook rests low enough to cover it, as today."""
    e = box["edge"]
    room = (box["width"] - 2 * e, box["height"] - 2 * e)
    iw, ih = room if kind in ("doc", "card") or not size else fit(size, room)
    panel = max(iw, min(cover_width, room[0])) if cover_width else iw
    w, h = panel + 2 * e, ih + 2 * e
    return {"x": (1080 - w) // 2, "y": max(box["top"], cover - h), "w": w, "h": h, "iw": iw, "ih": ih}


# ── a document, drawn from its real words ─────────────────────────────────────────────────────────────────────────

def doc_html(doc: dict, targets: list[str]) -> tuple[str, dict[str, str]]:
    """The document's paragraphs as HTML (**bold** honoured, everything else escaped), with each target text
    wrapped in a span the marks can find: ({text: span id}). A target the document doesn't say is refused."""
    paras = [str(p) for p in (doc.get("paragraphs") or [])]
    if not paras:
        raise MotionError("a doc shot needs its paragraphs: the document's real words")
    ids: dict[str, str] = {}
    out = []
    left = list(dict.fromkeys(t for t in targets if t))
    for p in paras:
        marked = p
        for t in list(left):
            k = marked.find(t)
            if k >= 0:
                ids[t] = f"m{len(ids)}"
                marked = marked[:k] + f"\x01{ids[t]}\x02" + t + "\x03" + marked[k + len(t):]
                left.remove(t)
        esc = html.escape(marked, quote=False)
        esc = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc)
        esc = re.sub(r"\x01(m\d+)\x02", r'<span class="mark" id="\1">', esc).replace("\x03", "</span>")
        out.append(f"<p>{esc}</p>")
    if left:
        raise MotionError(f"the doc never says {left[0]!r}, so no mark can land on it")
    return "\n".join(out), ids


# ── card stages: the letters typed, or the number counted ────────────────────────────────────────────────────────

def ass_text(text: str) -> str:
    """Words safe inside an ASS line, escaped the way the cutter's cards escape them."""
    return str(text).replace("\\", "\\\\").replace("{", "(").replace("}", ")")


def type_stages(text: str, word: str) -> list[str]:
    """ASS bodies for a card typing `word` (the end of its line): the letters not yet typed are drawn invisible, so
    the line never moves while it fills. Only punctuation may follow the word, and it lands with the last letter: a
    word in the middle of the line is refused, because the words after it would never be shown."""
    text, word = ass_text(text), ass_text(word)
    k = text.rfind(word)
    if k < 0:
        raise MotionError(f"the card {text!r} doesn't say {word!r}, so it can't type it")
    after = text[k + len(word):]
    if any(ch.isalnum() for ch in after):
        raise MotionError(f"the card {text!r} can type only the word at its end, and {word!r} is followed by "
                          f"{after.strip()!r}: type the last word, or end the card at {word!r}")
    stages = []
    for n in range(len(word) + 1):
        shown, hidden = (text, "") if n == len(word) else (text[:k + n], text[k + n:])
        stages.append(shown + (r"{\alpha&HFF&}" + hidden + r"{\alpha&H00&}" if hidden else ""))
    return stages


_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def count_stages(text: str, frames: int) -> list[str]:
    """ASS bodies for a card counting its number up from zero over `frames` frames: stage 0 shows zero, the last
    shows the real text. The digits not yet reached are padded invisibly, so the number never shifts."""
    text = ass_text(text)
    m = _NUMBER.search(text)
    if not m:
        raise MotionError(f"the card {text!r} has no number to count up")
    raw = m.group(0)
    value = float(raw.replace(",", ""))
    decimals = len(raw.split(".")[1]) if "." in raw else 0
    out = []
    for i in range(frames + 1):
        p = i / frames
        v = value * (1 - (1 - p) ** 3)                 # quick, then slowing onto the real number
        s = f"{v:,.{decimals}f}" if "," in raw else f"{v:.{decimals}f}"
        s = raw if i == frames else s
        pad = max(0, len(raw) - len(s))
        out.append(text[:m.start()] + (r"{\alpha&HFF&}" + raw[:pad] + r"{\alpha&H00&}" if pad else "") + s
                   + text[m.end():])
    return out


# ── the timeline ──────────────────────────────────────────────────────────────────────────────────────────────────

def plan_boxes(windows: list[dict], *, when, total: float, box: dict, cover: int, cover_width: int,
               sizes: dict[int, tuple[int, int]]) -> dict:
    """Windows (cutter.plan_windows) → the page's boxes with every time decided, and the sound cues.
    `when(value, after)` turns an `at` phrase into seconds on the cut, the first time it is said at or after `after`.
    `sizes` gives each picture's or take's size after its crop ({window index: (w, h)})."""
    order = sorted(range(len(windows)), key=lambda i: windows[i]["start"])
    boxes, cues = [], []
    for pos, i in enumerate(order):
        w = windows[i]
        kind = {"image": "image", "video": "take", "card": "card", "doc": "doc"}.get(w.get("kind"), "image")
        g = geometry(kind, sizes.get(i), box, cover=cover, cover_width=cover_width)
        b = {"id": f"b{i}", "kind": kind, **g, "start": w["start"], "end": w["end"], "marks": []}
        nxt = windows[order[pos + 1]] if pos + 1 < len(order) else None
        if nxt and abs(nxt["start"] - w["end"]) < 0.05:
            b["hide_at"] = round(nxt["start"] + SWAP, 3)       # the next lands over it, then it goes
            b["covered_at"] = round(nxt["start"] + LAND, 3)
        elif w["end"] < total - 0.05:
            b["lift_at"] = w["end"]
            b["hide_at"] = round(w["end"] + LIFT, 3)
        if w.get("sound"):
            cues.append({"kind": w["sound"], "at": on_frame(w["start"] + LAND)})
        allowed = DOC_MARKS if kind == "doc" else CARD_MARKS if kind == "card" else PICTURE_MARKS
        for m in w.get("marks") or []:
            name = str(m.get("mark") or "")
            if name not in allowed:
                raise MotionError(f"a {kind} shot can't take a {name!r} mark; it takes {', '.join(allowed)}")
            at = round(float(when(m.get("at", w["start"]), w["start"])), 3)
            if not w["start"] <= at < w["end"]:
                raise MotionError(f"the {name} at {m.get('at')!r} ({at:.2f}s) falls outside its shot "
                                  f"({w['start']:.2f}s to {w['end']:.2f}s)")
            mk = {"mark": name, "at": at}
            for k in ("text", "label", "rect", "scale"):
                if m.get(k) is not None:
                    mk[k] = m[k]
            land = at
            if name == "highlight":
                mk["step"] = HIGHLIGHT_STEP
            elif name == "strike":
                mk["step"] = STRIKE_STEP
            elif name == "stamp":
                mk["label"] = str(m.get("label") or m.get("text") or "")
                if not mk["label"]:
                    raise MotionError("a stamp needs its label, like NEWER WINS")
                mk["show"] = round(at + STAMP_DELAY, 3)
                land = mk["contact"] = round(at + STAMP_DELAY + STAMP_HANG + 1 / FPS, 4)
                if b.get("covered_at") and land >= b["covered_at"]:
                    raise MotionError(f"the stamp at {m.get('at')!r} lands after the next shot covers this one")
                b["stamp_hide"] = b.get("covered_at")
            elif name == "view" or name == "fit":
                mk["at"], mk["dur"] = round(max(w["start"], at - (0.1 if name == "view" else 0.15)), 3), (
                    0.6 if name == "view" else 0.7)
            elif name == "zoom":
                mk["dur"] = 0.5
            elif name == "type":
                word = str(m.get("text") or w.get("text", "").split()[-1])
                bodies = type_stages(str(w.get("text") or ""), word)
                mk["word"] = word
                mk["stages"] = [{"at": round(at + (n - 1) * TYPE_STEP, 3) if n else w["start"], "body": body}
                                for n, body in enumerate(bodies)]
                land = mk["stages"][-1]["at"]
            elif name == "count":
                bodies = count_stages(str(w.get("text") or ""), int(COUNT_S * FPS))
                mk["stages"] = [{"at": round(at + n / FPS, 4) if n else w["start"], "body": body}
                                for n, body in enumerate(bodies)]
                land = mk["stages"][-1]["at"]
            if m.get("sound"):
                cues.append({"kind": m["sound"], "at": on_frame(land)})
            b["marks"].append(mk)
        b["marks"].sort(key=lambda x: x["at"])
        if kind == "card" and sum(x["mark"] in ("type", "count") for x in b["marks"]) > 1:
            raise MotionError("a card types or counts once")
        boxes.append(b)
    return {"fps": FPS, "total": total, "boxes": boxes, "cues": cues}


def span(boxes: list[dict], total: float) -> tuple[int, int]:
    """The frames the layer must be captured for: from the first box's landing to the last box's leaving."""
    n0 = int(math.floor(min(b["start"] for b in boxes) * FPS))
    n1 = int(math.ceil(max(b.get("hide_at", b["end"]) for b in boxes) * FPS)) + 1
    return n0, min(n1, int(math.ceil(total * FPS)))


def clip_height(boxes: list[dict]) -> int:
    """How many rows of the page are ever painted: the lowest box, plus room for a stamp over its edge."""
    return min(1920, (max(b["y"] + b["h"] for b in boxes) + 180) // 2 * 2)


# ── the page, filled and captured ─────────────────────────────────────────────────────────────────────────────────

def stage_ass(card_ass: str, body: str) -> str:
    """A card's ASS file (as cutter.card_png wrote it) with its line swapped for one stage of a move."""
    lines = card_ass.splitlines()
    k = max(i for i, line in enumerate(lines) if line.startswith("Dialogue:"))
    fields = lines[k].split(",", 9)                     # the tenth field is the text, commas and all
    sub = fields[9].split(r"\N", 1)
    lines[k] = ",".join(fields[:9]) + "," + body + (r"\N" + sub[1] if len(sub) == 2 else "")
    return "\n".join(lines) + "\n"


def prepare(page: Path) -> None:
    """A fresh page folder: the page, the capture script, GSAP and the fonts, beside the data and pictures."""
    if page.exists():
        shutil.rmtree(page)
    shutil.copytree(PAGES, page, ignore=shutil.ignore_patterns("*.md"))
    from .. import setup                                   # GSAP is fetched by setup under its own licence, never shipped
    vendor = page / "vendor"
    vendor.mkdir(exist_ok=True)
    for name, path in setup.gsap_files().items():
        shutil.copy(path, vendor / name)


def mark_color() -> str:
    """The colour of highlights, ticks and stamps: the preset's, else the Standard look's."""
    from .. import env
    return str(env.settings().get("mark_color") or env.DEFAULTS["mark_color"])


def write_data(page: Path, data: dict) -> None:
    """What the page draws from: the boxes with every time decided, and the mark colour."""
    seen = {k: v for k, v in data.items() if k != "cues"}
    (page / "data.json").write_text(json.dumps(dict(seen, mark_color=mark_color()), indent=1))


def node_env() -> dict:
    """The environment Node runs the page in. Setup's own Playwright and browser, in Reel Editor's folder, are used
    when they are there; otherwise this computer's own are left exactly as it has them set up."""
    from .. import env as settings_env
    env = dict(os.environ)
    own = settings_env.home() / "node" / "node_modules"
    if (own / "playwright").is_dir():
        env["NODE_PATH"] = str(own)
        env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(settings_env.home() / "browsers"))
    elif not env.get("NODE_PATH"):
        npm = shutil.which("npm")
        root = (subprocess.run([npm, "root", "-g"], capture_output=True, text=True, timeout=60).stdout.strip()
                if npm else "")
        if root:
            env["NODE_PATH"] = root
    return env


def browser_problem() -> str:
    """'' when Node can start the browser the page is drawn in; otherwise what is missing, in words."""
    node = shutil.which("node")
    if not node:
        return "Node is not installed"
    probe = ("const { chromium } = require('playwright');"
             "chromium.launch().then(b => b.close()).catch(e => { console.error(String(e.message || e)); process.exit(1); });")
    try:
        r = subprocess.run([node, "-e", probe], capture_output=True, text=True, timeout=90, env=node_env())
    except subprocess.TimeoutExpired:
        return "the browser did not start within 90 seconds"
    if r.returncode == 0:
        return ""
    said = (r.stderr or r.stdout).strip()
    if "Cannot find module" in said:
        return "Playwright, which drives the browser, is not installed"
    return "the browser would not start: " + (said.splitlines()[0][:200] if said else "no reason given")


def capture(page: Path, frames: Path, n0: int, n1: int, clip_h: int, *, timeout: float = 1800) -> int:
    """Capture frames n0..n1-1 of the page, see-through, into `frames` (f00000.png on). Returns the count.
    Needs Node with Playwright and its Chromium (setup adds them); the page is served to the browser from this
    computer only, and nothing is fetched."""
    node = shutil.which("node")
    if not node:
        raise MotionError("the cards and screens in the top third are drawn in a browser, and Node is not installed. "
                          "Run `reel-editor doctor` to see what to add, or cut with --without-cards")
    env = dict(node_env(), CLIP_H=str(clip_h))
    r = subprocess.run([node, str(page / "capture.cjs"), "frames", str(frames), f"{n0 / FPS:.6f}", f"{n1 / FPS:.6f}",
                        str(FPS)], capture_output=True, text=True, timeout=timeout, env=env, cwd=page)
    if r.returncode != 0:
        said = (r.stderr or r.stdout)[-400:]
        if "Cannot find module" in said or "Executable doesn't exist" in said:
            raise MotionError("the cards and screens in the top third are drawn in a browser, which is not set up "
                              "here. Run `reel-editor setup`, or cut with --without-cards")
        raise MotionError(f"the browser could not draw the top third: {said}")
    got = len(list(frames.glob("f*.png")))
    if got != n1 - n0:
        raise MotionError(f"the browser drew {got} frames of the top third, not {n1 - n0}. Try the cut again")
    return got
