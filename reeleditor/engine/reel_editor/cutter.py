"""The cutter: a person's own phone video, edited into a reel.

It starts from video they filmed themselves, saying their script, and does what an editor would: keep the last good
take of every line, cut the false starts and the dead air, put a picture in the top third at each `[cue]`, put the
hook on screen, and caption it with the script's exact words.

THE SCRIPT IS THE EDIT DECISION LIST
------------------------------------
    [hook: Your AI answers before you do]        optional first line: on screen at the start, never spoken
    Every reply waits for my yes. [cue: approvals] One tap and it's sent.
    [cue] Here's the inbox.  [cue: off] That's it.

* `[cue: name]` shows the screen called `name` from that word on; a bare `[cue]` takes the next unnamed screen, in the
  order they were attached; `[cue: off]` clears it. Any other `[bracketed note]` is a stage direction: not spoken,
  dropped.
* A sentence ends at . ! ? or a line break. Each sentence is looked for in what was said; the LAST take that says it
  well is kept (an editor keeps the take after "let me do that again", not the one before it).

WHAT IS AUTOMATED, AND WITH WHAT
--------------------------------
Everything here is deterministic and runs on the person's own computer: faster-whisper for word timings and FFmpeg
for the picture and sound. Nothing is sent anywhere, and no AI is called. The plain cut is ONE FFmpeg pass (trim, fill
to 1080x1920, loudness, screens, hook), and the captions are `ffmpeg_captions.render`: it re-times the exact words on
the finished cut. `edit()` takes files and returns files.
"""
from __future__ import annotations

import difflib
import re
from pathlib import Path

from .env import RetryableError, VendorError, get_logger

from . import captions, ffmpeg_captions
from .env import probe as _probe, run as _run

log = get_logger(__name__)

_PLAY_X, _PLAY_Y, _FPS = 1080, 1920, 30

# A take must say this much of its sentence (matched letters / the sentence's letters, spaces taken out, so "note
# book" heard for "Notebook" still matches). A false start says half a line and stops: it falls under this, is never
# the kept take, and is cut as an earlier one where the line is said again from its start (_false_starts).
_RECALL = 0.8
_FADE = 0.01                           # each cut's audio fades in/out this long: no click at the join

# WHERE IT CUTS. Speech timings are a guess, give or take a third of a second, so they never place a cut: the first
# reels cut that way chopped whole words out. The AUDIO places it: a cut is made only inside a real silence, measured
# by FFmpeg, and keeps _PAD of it on each side of the words. Everything the person says stays, on script or off.
_SIL_DB = -35                          # quieter than this is silence
_SIL_MIN = 0.6                         # only a silence longer than this is shortened ...
_PAD = 0.2                             # ... to this much on each side of the speech around it (0.4 s in all)
_WORD_END = 0.15                      # a word whose last 0.15 s is in the cut is in the captions (spoken_text)
_HEAD, _TAIL = 0.15, 0.4               # kept before the first word and after the last

_MARK = re.compile(r"\[([^\]]*)\]")
_CUE = re.compile(r"^\s*cue\b\s*:?\s*(.*?)\s*$", re.I)
_HOOK = re.compile(r"^\s*\[\s*hook\s*:\s*(.+?)\s*\]\s*$", re.I)
_SENTENCE_END = re.compile(r"[.!?][\"')\]]*$")


def _cfg() -> dict:
    from .env import settings
    return settings()


def _norm(word: str) -> str:
    return captions._norm_token(word)


def screen_key(name: str) -> str:
    """The comparable form of a screen's name: 'Approvals.png', 'approvals' and 'Ap-provals' all read 'approvals'."""
    stem = Path(str(name or "")).stem if "." in str(name or "") else str(name or "")
    return "".join(ch for ch in stem.lower() if ch.isalnum())


# ── the script ───────────────────────────────────────────────────────────────────────────────────────────────────

def parse_script(text: str) -> dict:
    """The script → {words, sentences: [(start, end)], cues: [(word_index, name|None|'off')], hook, clean}.

    `words` are the spoken words with their punctuation, markers taken out; `clean` is them joined, which is exactly
    what the captions say. A cue's index is the word it appears before (== len(words) at the end of the script)."""
    lines = (text or "").splitlines()
    hook = None
    first = next((i for i, ln in enumerate(lines) if ln.strip()), None)
    if first is not None:
        m = _HOOK.match(lines[first])
        if m:
            hook = m.group(1)
            lines = lines[:first] + lines[first + 1:]
    words: list[str] = []
    cues: list[tuple[int, str | None]] = []
    sentences: list[tuple[int, int]] = []
    start = 0

    def close():
        nonlocal start
        if len(words) > start:
            sentences.append((start, len(words)))
        start = len(words)

    for line in lines:
        pos = 0
        for m in list(_MARK.finditer(line)) + [None]:
            chunk = line[pos:m.start()] if m else line[pos:]
            for w in chunk.split():
                words.append(w)
                if _SENTENCE_END.search(w):
                    close()
            if m is None:
                break
            pos = m.end()
            cue = _CUE.match(m.group(1))
            if cue:
                name = cue.group(1).strip()
                cues.append((len(words), "off" if name.lower() == "off" else (name or None)))
            # any other [note] is a stage direction: not spoken, not captioned
        close()                                        # a line break ends a sentence
    return {"words": words, "sentences": sentences, "cues": cues, "hook": hook,
            "clean": " ".join(words)}


# ── hearing it, and choosing the takes ────────────────────────────────────────────────────────────────────────────

def _heard(anchors_by_clip: list[list[dict]]) -> list[dict]:
    """Every heard word across the clips, in order, each tagged with its clip. Punctuation-only 'words' are dropped."""
    out = []
    for c, anchors in enumerate(anchors_by_clip):
        for a in anchors:
            if _norm(a.get("word") or ""):
                out.append({"word": a["word"], "start": float(a["start"]), "end": float(a["end"]), "clip": c})
    return out


def _takes(sentence: list[str], heard: list[dict]) -> list[tuple[int, int, float]]:
    """Every stretch of `heard` that says `sentence` well enough: (first, last, recall), overlaps resolved to the best.

    Letters, not words, are compared ("note book" == "Notebook"; "AI's" ≈ "AIs"). For each heard word as a possible start,
    the end is the one that matches best; a stretch counts when it says at least _RECALL of the sentence's letters."""
    target = "".join(_norm(w) for w in sentence)
    if not target:
        return []
    span = len(sentence) + max(3, len(sentence) // 2)
    found = []
    for i in range(len(heard)):
        clip, acc, best = heard[i]["clip"], "", None
        for j in range(i, min(len(heard), i + span)):
            if heard[j]["clip"] != clip:
                break                                   # a take never runs across two clips
            acc += _norm(heard[j]["word"])
            sm = difflib.SequenceMatcher(None, target, acc, autojunk=False)
            score = sm.ratio()
            if best is None or score > best[0]:
                matched = sum(b.size for b in sm.get_matching_blocks())
                best = (score, j, matched / len(target))
        if best and best[2] >= _RECALL:
            found.append((i, best[1], best[0], best[2]))
    # Overlapping candidates are one take seen from different starts: keep the best-matching of each group.
    takes: list[tuple[int, int, float]] = []
    for i, j, score, recall in sorted(found):
        if takes and i <= takes[-1][1]:
            if score > takes[-1][3]:
                takes[-1] = (i, j, recall, score)
            continue
        takes.append((i, j, recall, score))
    return [(i, j, recall) for i, j, recall, _ in takes]


def choose_takes(script: dict, heard: list[dict]) -> dict:
    """The kept take of every sentence: the LAST good one, chosen from the end of the script back so each kept take
    ends before the next one starts. → {kept: {sentence: (first, last)}, missing: [sentence], retakes: n,
    dropped: [(sentence, first, last)]}. Which takes are kept is all this decides: WHERE to cut is the audio's."""
    sentences = script["sentences"]
    words = script["words"]
    kept: dict[int, tuple[int, int]] = {}
    missing: list[int] = []
    dropped: list[tuple[int, int, int]] = []           # (sentence, first, last) of each take a later one replaced
    retakes = 0
    limit = len(heard)
    for k in range(len(sentences) - 1, -1, -1):
        s, e = sentences[k]
        options = [t for t in _takes(words[s:e], heard) if t[1] < limit]
        if not options:
            missing.append(k)
            continue
        first, last, _ = max(options, key=lambda t: t[0])
        retakes += len(options) - 1
        dropped += [(k, f, l) for f, l, _ in options if f < first]
        kept[k] = (first, last)
        limit = first
    # A FALSE START is an earlier take too: the line begun, dropped, and said again from its first word. It says too
    # little of the line to be found as a take above, so it is looked for on its own, only in the words between the
    # line before and the kept take, and only when that line was kept (where it is missing, the words in between
    # may be that line, said badly: all of them stay).
    for k in sorted(kept):
        if k and k - 1 not in kept:
            continue
        s, e = sentences[k]
        for first in _false_starts(words[s:e], heard, kept[k - 1][1] + 1 if k else 0, kept[k][0]):
            if not any(d[0] == k and d[1] == first for d in dropped):
                dropped.append((k, first, kept[k][0] - 1))
    return {"kept": kept, "missing": sorted(missing), "retakes": retakes, "dropped": dropped}


def _false_starts(sentence: list[str], heard: list[dict], lo: int, first: int) -> list[int]:
    """Where each false start of `sentence` begins in heard[lo:first], the words between the line before and the kept
    take (which starts at `first`). A false start opens with the line's first two words, and all of it, up to the
    next start, is the line's own opening: at least _RECALL of its letters, in order. So an aside, or another
    thought that happens to open the same way, is never taken for one, and neither is anything said before it."""
    target = [n for n in (_norm(w) for w in sentence) if n]
    if len(target) < 3:
        return []
    letters = "".join(target)
    starts: list[int] = []
    end = first
    for i in range(first - 2, lo - 1, -1):
        if heard[i]["clip"] != heard[first]["clip"]:
            break
        if i + 1 >= end or not (_spells(target[0], _norm(heard[i]["word"]))
                                and _spells(target[1], _norm(heard[i + 1]["word"]))):
            continue
        said = "".join(_norm(w["word"]) for w in heard[i:end])
        sm = difflib.SequenceMatcher(None, letters[:len(said) + 3], said, autojunk=False)
        if sum(b.size for b in sm.get_matching_blocks()) < _RECALL * len(said):
            break
        starts.append(i)
        end = i
    return starts


def _spells(written: str, heard: str) -> bool:
    """Is `heard` (letters only) the script word `written`, misheard at most a little? Exact for short words; a long
    one may differ by a letter or two ("kiteborde" heard for "kiteboard"), never more."""
    if written == heard:
        return True
    return (len(written) >= 6 and abs(len(written) - len(heard)) <= 2
            and difflib.SequenceMatcher(None, written, heard).ratio() >= 0.8)


# An address said aloud: "example dot com forward slash free guide" is example.com/free-guide.
_SAID_MARKS = {"dot", "slash", "forward", "backslash"}
_ADDRESS = re.compile(r"\w[./@]\w")


def _spelled_by(written: str, norm: str, heard: list[str], j: int, j2: int) -> int:
    """How many heard words from `j` spell the script word (`written`, `norm` its letters), or 0. A run that spells
    it exactly wins over a near one, so "Open" + "AI" is "OpenAI" and never "OpenAI AI" ("open" alone was once
    near enough, and the "AI" after it was captioned again). Up to three words spell an ordinary word; an address may
    take eight, its "dot" and "slash" said aloud."""
    address = bool(_ADDRESS.search(written))
    best, score = 0, 0.0
    for k in range(1, min(8 if address else 3, j2 - j) + 1):
        run = "".join(x for x in heard[j:j + k] if not (address and x in _SAID_MARKS))
        if not run:
            continue
        if run == norm:
            return k
        if k <= 3 and _spells(norm, run):
            ratio = difflib.SequenceMatcher(None, norm, run).ratio()
            if ratio > score:
                best, score = k, ratio
    return best


def spoken_text(script: dict, heard: list[dict], segs: list[dict], found: set[int] | None = None) -> str:
    """What the captions say: what the person SAID in the kept cut, spelled the way the script spells it. Where their
    words match the script's (as letters), the script's words are used, with its punctuation and capitals ("ChatGPT",
    "MEETUP", "45%"); where they went off script, their own words are.

    `found` (--script-captions) is the script words of the lines that were found said. Inside such a line, a word or
    two heard differently is a mishearing ("dry go off" for "right off", a name), so the script's words are used
    there too. Without it, and anywhere else, what was heard is what is captioned."""
    def kept(clip, a, b):
        return any(g["clip"] == clip and g["start"] <= a and b <= g["end"] for g in segs)

    def inside(w):
        # Its midpoint is in the cut, or its last _WORD_END is: the speech model often starts a word inside the pause
        # before it, so a word said right after a cut can have its midpoint in the pause that was taken out while
        # every sound of it stays ("but", reel 164 at 0:22: heard 22.94-23.44, kept from 23.20). A word of a take
        # that was cut out ends outside the cut, so it stays out.
        mid, tail = (w["start"] + w["end"]) / 2, min(_WORD_END, w["end"] - w["start"])
        return kept(w["clip"], mid, mid) or kept(w["clip"], w["end"] - tail, w["end"])
    said = [w for w in heard if inside(w)]
    words = script["words"]
    a = [_norm(w) for w in words]
    b = [_norm(w["word"]) for w in said]
    out: list[str] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag == "equal":
            out += words[i1:i2]
        elif (tag == "replace" and found is not None and i2 - i1 <= 3 and j2 - j1 <= i2 - i1 + 2
              and all(i in found for i in range(i1, i2))):
            out += words[i1:i2]
        elif tag in ("replace", "insert"):
            # Word by word inside what differs: a heard run that spells a script word ("note book" for "Notebook")
            # takes the script's spelling; anything else is the person's own word, as they said it.
            i, j = i1, j1
            while j < j2:
                hit = next(((i_, k) for i_ in range(i, i2) if a[i_]
                            for k in (_spelled_by(words[i_], a[i_], b, j, j2),) if k), None)
                if hit:
                    out.append(words[hit[0]])
                    i, j = hit[0] + 1, j + hit[1]
                else:
                    out.append(said[j]["word"].strip())
                    j += 1
    return " ".join(x for x in out if x)


def silences(path: str) -> list[tuple[float, float]]:
    """The real silences in a clip's sound, longer than _SIL_MIN, as [(start, end)] seconds (ffmpeg silencedetect)."""
    rc, out = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(Path(path).resolve()), "-vn", "-af",
                    f"silencedetect=noise={_SIL_DB}dB:d={_SIL_MIN}", "-f", "null", "-"],
                   cwd=Path(path).resolve().parent, timeout=900)
    if rc != 0:
        raise RetryableError(f"couldn't measure the silences in {Path(path).name}: {out[-200:]}")
    found, opened = [], None
    for line in out.splitlines():
        m = re.search(r"silence_(start|end): (-?[0-9.]+)", line)
        if not m:
            continue
        if m.group(1) == "start":
            opened = max(float(m.group(2)), 0.0)
        elif opened is not None:
            found.append((opened, float(m.group(2))))
            opened = None
    if opened is not None:
        found.append((opened, float("inf")))           # silent to the end
    return found


def _retake_cuts(chosen: dict, heard: list[dict], sil: list[tuple[float, float]], clip: int) -> list[tuple]:
    """For each take a later one replaced: cut from inside the silence before it to inside the silence before the
    take that replaced it. A boundary with no real silence near it means the cut would land in speech, so that
    retake is KEPT: a repeated line is better than a chopped word."""
    def silence_before(word):
        # The speech model often starts a word inside the pause before it, by half a second on some voices, so the
        # silence a word comes out of may end after the word's reported start: never after its end, though. (Held to
        # the start alone, no retake was cut on such a voice: "0 retakes cut" with a line plainly said twice.)
        t = word["start"]
        near = [(a, b) for a, b in sil if a <= t + 0.25 and t - 1.0 <= b <= max(t + 0.25, word["end"])]
        return max(near, key=lambda x: x[1]) if near else None
    cuts = []
    for k, first, _last in chosen.get("dropped", []):
        keep_first = chosen["kept"][k][0]
        if heard[first]["clip"] != clip or heard[keep_first]["clip"] != clip:
            continue
        a, b = silence_before(heard[first]), silence_before(heard[keep_first])
        if a is None and first == next((i for i, w in enumerate(heard) if w["clip"] == clip), first):
            a = (0.0, 0.0)                              # the clip opens on the retake
        if a and b and b[1] > a[0]:
            cuts.append((a[0] + _PAD if a[1] > 0 else 0.0, b[1] - _PAD))
    return cuts


def audio_segments(durations: list[float], sil_by_clip: list[list[tuple[float, float]]],
                   cuts_by_clip: list[list[tuple[float, float]]] | None = None) -> tuple[list[dict], int]:
    """The kept stretches of each clip, in order: [{clip, start, end}], and how many pauses were shortened.

    Each clip is kept from just before the first word to just after the last. Inside, every silence longer than
    _SIL_MIN keeps _PAD on each side of the speech around it and loses the middle; a retake's cut (`cuts_by_clip`) is
    removed too. Every boundary is inside a measured silence, so no word is ever touched."""
    segs: list[dict] = []
    closed = 0
    for c, dur in enumerate(durations):
        sil = sorted(sil_by_clip[c])
        start, end = 0.0, dur
        if sil and sil[0][0] <= 0.05:                  # silent at the start
            start = max(0.0, min(sil[0][1], dur) - _HEAD)
            sil = sil[1:]
        if sil and sil[-1][1] >= dur - 0.05:           # silent to the end
            end = min(dur, sil[-1][0] + _TAIL)
            sil = sil[:-1]
        cuts = [(a + _PAD, b - _PAD) for a, b in sil if b - a > _SIL_MIN and a + _PAD < b - _PAD]
        closed += len(cuts)
        cuts = sorted(cuts + list((cuts_by_clip or [[]] * len(durations))[c] or []))
        cursor = start
        for a, b in cuts:
            if b <= cursor or a >= end:
                continue
            if a > cursor:
                segs.append({"clip": c, "start": cursor, "end": min(a, end)})
            cursor = max(cursor, b)
        if cursor < end:
            segs.append({"clip": c, "start": cursor, "end": end})
    merged: list[dict] = []
    for sg in segs:
        # On the frame grid, so each stretch's picture and sound are the same length and no join drifts them apart.
        sg = {"clip": sg["clip"], "start": round(sg["start"] * _FPS) / _FPS,
              "end": min(round(sg["end"] * _FPS) / _FPS, durations[sg["clip"]])}
        if sg["end"] - sg["start"] < 0.1:
            continue
        if merged and merged[-1]["clip"] == sg["clip"] and sg["start"] - merged[-1]["end"] <= 0.01:
            merged[-1]["end"] = max(merged[-1]["end"], sg["end"])
        else:
            merged.append(sg)
    return merged, closed


def to_cut_time(segs: list[dict], clip: int, t: float) -> float | None:
    """Where moment `t` of `clip` lands on the cut, or the start of the next kept stretch if it was cut out."""
    offset = 0.0
    for sg in segs:
        length = sg["end"] - sg["start"]
        if sg["clip"] == clip and t < sg["end"]:
            return offset + max(t - sg["start"], 0.0)
        if sg["clip"] > clip:
            return offset
        offset += length
    return None


def word_times(script: dict, chosen: dict, heard: list[dict], segs: list[dict]) -> dict[int, float]:
    """{script word index: when it is spoken ON THE CUT}, for every word of every kept take."""
    words, sentences = script["words"], script["sentences"]
    out: dict[int, float] = {}
    for k, (first, last) in chosen["kept"].items():
        s, e = sentences[k]
        # this take is one sentence of a longer recording, so its first word can be no earlier than the take itself
        starts, _ = captions._align_words(words[s:e], heard[first:last + 1], floor=heard[first]["start"])
        clip = heard[first]["clip"]
        for n, t in enumerate(starts):
            cut = to_cut_time(segs, clip, t)
            if cut is not None:
                out[s + n] = cut
    return out


def _at(word_time: dict[int, float], index: int, total: float) -> float:
    """The cut time of word `index`, or of the next word that was kept, or the end."""
    return round(next((word_time[w] for w in sorted(word_time) if w >= index), total), 3)


def cue_times(script: dict, chosen: dict, heard: list[dict], segs: list[dict]) -> list[tuple[float, str | None]]:
    """Each cue's moment ON THE CUT: when the word it sits before is spoken in the kept take. A cue before a missing
    sentence moves to the next kept one; a cue after the last word lands at the end."""
    word_time = word_times(script, chosen, heard, segs)
    total = sum(sg["end"] - sg["start"] for sg in segs)
    return [(_at(word_time, index, total), name) for index, name in script["cues"]]


def phrase_index(script: dict, phrase: str) -> int:
    """The index of the script word where `phrase` starts (compared as letters and digits, so punctuation and case
    don't matter). A phrase the script doesn't contain is refused in words: a shot placed at nothing is a guess."""
    want = [_norm(w) for w in str(phrase).split() if _norm(w)]
    have = [_norm(w) for w in script["words"]]
    for i in range(len(have) - len(want) + 1):
        if want and have[i:i + len(want)] == want:
            return i
    raise VendorError("cutter", "plan", f"the script never says {phrase!r}, so no shot can be placed there")


_VIDEO_EXTS = (".mp4", ".mov", ".m4v", ".webm")
_SLIDE = 0.25                          # a shot slides down into the top third this fast

# THE MOTION LOOK: the camera moving on the person's words, marks inside the box, and sounds. It is drawn by the
# motion package (motion/layered.py), which the command line hands to edit() as `layered_render`. A plan carrying none
# of these fields is cut here as the plain cut; one that asks for them, with no renderer given, is refused in words
# before anything is heard or cut.
_LAYERED_PLAN_KEYS = ("layered", "camera")
_LAYERED_SHOT_KEYS = ("move", "marks", "sound", "doc")


def wants_layered(plan: dict | None) -> bool:
    """Does this edit plan ask for the motion look?"""
    if not plan:
        return False
    if any(plan.get(k) for k in _LAYERED_PLAN_KEYS):
        return True
    return any(isinstance(s, dict) and any(s.get(k) for k in _LAYERED_SHOT_KEYS) for s in plan.get("shots") or [])


def plan_windows(plan: dict, script: dict, word_time: dict[int, float], total: float,
                 assets: dict[str, str]) -> list[dict]:
    """An EDIT PLAN's shots → windows on the cut. The plan is the contract between whoever decides where the shots go
    (a person, or an agent looking at the footage and the screenshots) and this renderer, which only obeys it:

        {"hook": {"title": "HOW MANY LEADS FROM CHATGPT?", "sub": "no company really knows"},
         "shots": [{"file": "IMG_1201.PNG", "at": "Try this", "until": "If yours isn't there", "crop": [0, .1, 1, .5]},
                   {"text": "45%", "sub": "up from 6% · BrightLocal, 2026", "at": "forty-five percent"},
                   {"file": "ScreenRecording.mp4", "from": 2.0, "at": "Last week"}]}

    `at`/`until` are script phrases (or seconds on the cut); `until` defaults to the next shot, or the end. `crop` is
    [x, y, w, h] as fractions of the source. `"follow": true` on a camera take (or a list of [seconds, y] points) shows
    the strip of the screen where the fingertip is, instead of a fixed crop (see follow_strip). A file the row doesn't
    carry is refused before anything is encoded."""
    keyed = {screen_key(k): v for k, v in assets.items()}
    shots = list(plan.get("shots") or [])

    def when(value) -> float:
        if isinstance(value, (int, float)):
            return round(min(max(float(value), 0.0), total), 3)
        return _at(word_time, phrase_index(script, value), total)

    starts = [when(s.get("at", 0)) for s in shots]
    out = []
    for n, shot in enumerate(shots):
        start = starts[n]
        later = [t for m, t in enumerate(starts) if m != n and t > starts[n]]    # next in TIME, whatever the order
        end = when(shot["until"]) if shot.get("until") is not None else (min(later) if later else total)
        if end - start < 0.2:
            continue
        w = {"start": round(start, 3), "end": round(end, 3)}
        if shot.get("text"):
            w.update(kind="card", text=str(shot["text"]), sub=str(shot.get("sub") or ""))
        elif shot.get("doc"):
            w.update(kind="doc", doc=shot["doc"])               # the motion look only (wants_layered)
        else:
            name = str(shot.get("file") or "")
            path = assets.get(name) or keyed.get(screen_key(name))
            if not path:
                raise VendorError("cutter", "plan", f"the plan places {name!r}, and no file by that name was given "
                                  f"(add it with --screen {name}=PATH)")
            kind = "video" if str(path).lower().endswith(_VIDEO_EXTS) else "image"
            w.update(kind=kind, key=screen_key(name), path=path, src_from=float(shot.get("from") or 0.0))
            if shot.get("follow"):
                if kind != "video":
                    raise VendorError("cutter", "plan", f"{name!r} is a picture: only a take can follow the finger")
                w["follow"] = shot["follow"]
            crop = shot.get("crop")
            if crop:
                x, y, cw, ch = (min(max(float(v), 0.0), 1.0) for v in crop)
                if cw <= 0 or ch <= 0:
                    raise VendorError("cutter", "plan", f"the crop for {name!r} has no area")
                w["crop"] = [x, y, cw, ch]
        for k in ("move", "marks", "sound"):                    # the motion look's, carried as they are
            if shot.get(k):
                w[k] = shot[k]
        out.append(w)
    return out


_HOOK_GAP = re.compile(r"\S( {2,}|\t+)\S")


def split_hook(text: str) -> dict:
    """The hook as written → {title, sub}. It is written one of three ways:

    * a line break: the first line is the title, the rest the line under it;
    * two or more spaces ("Your Best Database Can Quit  unless it's in here"): the words before the gap are the title,
      drawn in capitals by the plain cut, and the rest is the line under it;
    * one line: the leading words in capitals are the title ("HOW MANY LEADS FROM CHATGPT? no company really knows").

    The gap is read before spaces are collapsed: collapsing first once turned every such hook into one long title
    with no line under it."""
    raw = str(text or "")
    if "\n" not in raw:
        gap = _HOOK_GAP.search(raw.strip())
        if gap:
            s = raw.strip()
            return {"title": " ".join(s[:gap.start() + 1].split()).upper(), "sub": " ".join(s[gap.end() - 1:].split())}
    text = " ".join(raw.split()) if "\n" not in raw else raw
    if "\n" in text:
        title, _, sub = text.partition("\n")
        return {"title": title.strip(), "sub": " ".join(sub.split())}
    words = text.split()
    n = 0
    while n < len(words) and not any(ch.islower() for ch in words[n]):
        n += 1
    while 0 < n < len(words) and words[n - 1] in ("I", "A"):    # "...EVERY DAY I can tell you": "I" opens the line
        n -= 1
    return {"title": " ".join(words[:n] or words), "sub": " ".join(words[n:]) if n else ""}


def screen_windows(cues: list[tuple[float, str | None]], screens: dict[str, str], total: float) -> list[dict]:
    """[{key, path, start, end}] on the cut. A named cue looks its screen up by name; a bare one takes the next screen
    that no cue names, in order. Each shows until the next cue or the end, covering the hook while it's up.

    An unknown name is refused in words BEFORE anything is encoded: a reel with a screen missing is not the reel."""
    named = {screen_key(n) for _, n in cues if n and n != "off"}
    unknown = sorted({n for _, n in cues if n and n != "off" and screen_key(n) not in screens})
    if unknown:
        raise VendorError("cutter", "screens",
                          f"the script asks for {', '.join(repr(n) for n in unknown)}, and there is no screen by that "
                          f"name (give it with --screen NAME=PATH)")
    spare = [k for k in screens if k not in named]
    out = []
    for n, (t, name) in enumerate(cues):
        end = cues[n + 1][0] if n + 1 < len(cues) else total
        if name == "off":
            continue
        if name:
            key = screen_key(name)
        elif spare:
            key = spare.pop(0)
        else:
            raise VendorError("cutter", "screens",
                              f"the script has more bare [cue]s than unnamed screens ({len(cues)} cues)")
        start = t
        if end - start >= 0.2:
            out.append({"key": key, "path": screens[key], "start": round(start, 3), "end": round(end, 3)})
    return out


# ── the one ffmpeg pass ──────────────────────────────────────────────────────────────────────────────────────────

def _quality() -> dict:
    """The x264 settings: high quality at 1080x1920, the size Instagram, TikTok and YouTube Shorts show. The master
    is one step finer than the captioned cut, so the caption pass starts from a near-lossless picture."""
    q = {"preset": "slow", "crf": 17}
    q.update({k: v for k, v in (_cfg().get("encode") or {}).items() if k in q})
    return q


# THE STANDARD BOX: shots sit in a 1040x620 box 30px from the top, inside a 6px white edge. It is every reel's unless
# a preset or the plan's own `box` says otherwise.
STANDARD_BOX = {"width": 1040, "height": 620, "top": 30, "edge": 6}


def _box(override: dict | None = None) -> dict:
    """Where shots sit: the standard, then the preset's box, then the plan's own (a head isn't in the same place in
    every video)."""
    box = dict(STANDARD_BOX)
    for src in (_cfg().get("screen_box") or {}, override or {}):
        box.update({k: int(v) for k, v in src.items() if k in box})
    return box


def _hook(hook) -> dict | None:
    if not hook:
        return None
    return hook if isinstance(hook, dict) else split_hook(str(hook))


# THE PLAIN CUT'S LOOK: the hook is big, white with a black outline, in a condensed sans, and on screen for the WHOLE
# reel. It's layered: the video, then the hook, then any shot, which covers the hook while it is up. Captions are
# Instrument Serif just under the chin (the "Serif" caption style). Both fonts ship in fonts/.
FONTS = ffmpeg_captions.FONTS_DIR
HOOK_FONT = "Oswald SemiBold"
# Oswald SemiBold's average advance per character, in ems, measured from the shipped font: enough to size the hook to
# the frame's width without a font library.
_EM = {"upper": 0.523, "lower": 0.441, "digit": 0.496, "space": 0.25, "other": 0.30, "wide": 0.75}
# Sizes are libass font sizes (a line's height); Oswald SemiBold draws 0.58 px of width per unit per em (measured).
# A three-word title fills about 80% of the frame, which is about 215.
_HOOK_K = 0.58
_HOOK_MAX = 215
_HOOK_MAX_TWO_LINES = 190              # two lines plus the line under them still end above the eyes
_HOOK_MIN_ONE_LINE = 170               # a title that would shrink below this goes on two balanced lines instead
_HOOK_WIDTH = 0.88 * _PLAY_X                 # leaves room for the outline and the estimate's few percent
# THE COVER: Instagram picks a cover from the opening and shows the CENTRE 4:5 of the 9:16 frame,
# cutting (1920 - 1080*5/4) / 2 = 285 px off the top and the bottom (its 3:4 grid cuts 240, so 4:5 is the binding
# case). The hook's capitals start _FEED_MARGIN inside that crop, so the cover always shows the whole hook.
_FEED_CROP_TOP = (_PLAY_Y - _PLAY_X * 5 // 4) // 2
_FEED_MARGIN = 40
_HOOK_INK_TOP = _FEED_CROP_TOP + _FEED_MARGIN


def _ems(text: str) -> float:
    kind = lambda c: ("space" if c == " " else "upper" if c.isupper() else "lower" if c.islower()  # noqa: E731
                      else "digit" if c.isdigit() else "wide" if c in "%@&#$" else "other")
    return sum(_EM[kind(c)] for c in text)


def hook_lines(title: str) -> tuple[list[str], int]:
    """The hook title as one line if it can be at least _HOOK_MIN_ONE_LINE px across the frame, else as the two-line
    split whose longer line is shortest; and the size that fills the width, never above _HOOK_MAX."""
    title = " ".join(str(title).split())
    size = min(_HOOK_MAX, _HOOK_WIDTH / max(_ems(title) * _HOOK_K, 0.1))
    words = title.split()
    if size >= _HOOK_MIN_ONE_LINE or len(words) < 2:
        return [title], int(size)
    a, b = min(((" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))),
               key=lambda pair: max(_ems(pair[0]), _ems(pair[1])))
    return [a, b], int(min(_HOOK_MAX_TWO_LINES, _HOOK_WIDTH / (max(_ems(a), _ems(b)) * _HOOK_K)))


def _ass_head(width: int, height: int, styles: list[str]) -> list[str]:
    return ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "WrapStyle: 2",
            "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
            ("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
             "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
             "MarginL, MarginR, MarginV, Encoding"), *styles,
            "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]


# Line spacing, kept tight. Oswald's own line height is a full
# size; its capitals start 0.30 of a size below a line's top and stand 0.47 tall (measured). Each line is placed by
# hand so the title's lines sit _HOOK_PITCH apart and the line under them follows close.
_HOOK_PITCH = 0.64
_INK_TOP, _CAP = 0.30, 0.47


def _hook_layout(hook) -> dict:
    """Where the hook's lines go: {lines, size, sub, sub_size, top, sub_y, bottom}; `bottom` is its lowest ink."""
    h = _hook(hook) or {}
    lines, size = hook_lines(h.get("title") or "")
    sub = " ".join(str(h.get("sub") or "").split())
    sub_size = int(min(size * 0.5, _HOOK_WIDTH / max(_ems(sub) * _HOOK_K, 0.1))) if sub else 0
    top = _HOOK_INK_TOP - _INK_TOP * size               # the first line's box, so its capitals start in the crop
    cap_bottom = top + (len(lines) - 1) * _HOOK_PITCH * size + (_INK_TOP + _CAP) * size
    sub_y = int(cap_bottom + 0.14 * size - _INK_TOP * sub_size)
    bottom = sub_y + (_INK_TOP + _CAP + 0.12) * sub_size if sub else cap_bottom
    width = max([_ems(x) * _HOOK_K * size for x in lines] + [_ems(sub) * _HOOK_K * sub_size if sub else 0])
    return {"lines": lines, "size": size, "sub": sub, "sub_size": sub_size, "top": top, "sub_y": sub_y,
            "bottom": int(bottom), "width": int(width)}


def hook_bottom(hook) -> int:
    """The lowest pixel row of the hook's ink, or 0 with no hook."""
    return _hook_layout(hook)["bottom"] if _hook(hook) and _hook(hook).get("title") else 0


def hook_width(hook) -> int:
    """How wide the hook's widest line is drawn, or 0 with no hook."""
    return _hook_layout(hook)["width"] if _hook(hook) and _hook(hook).get("title") else 0


def hook_ass(hook, total: float) -> str:
    """The hook for the whole cut: the title big, the line under it about half that, both white with a black
    outline, top centre, lines set tight."""
    lay = _hook_layout(hook)
    lines, size, sub, sub_size, top = lay["lines"], lay["size"], lay["sub"], lay["sub_size"], lay["top"]
    esc = ffmpeg_captions._ass_escape
    start, end = ffmpeg_captions._ts(0.0), ffmpeg_captions._ts(total + 1.0)
    x = _PLAY_X // 2
    events = [f"Dialogue: 0,{start},{end},Hook,,0,0,0,,{{\\an8\\pos({x},{int(top + k * _HOOK_PITCH * size)})}}"
              f"{esc(line)}" for k, line in enumerate(lines)]
    if sub:
        y = lay["sub_y"]
        events.append(f"Dialogue: 0,{start},{end},Hook,,0,0,0,,{{\\an8\\pos({x},{y})\\fs{sub_size}\\bord5}}{esc(sub)}")
    style = (f"Style: Hook,{HOOK_FONT},{size},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,7,2,8,"
             f"30,30,{int(top)},1")
    return "\n".join(_ass_head(_PLAY_X, _PLAY_Y, [style]) + events) + "\n"


def card_png(text: str, sub: str, *, width: int, height: int, dest: Path) -> str:
    """A text card as a solid panel, so it covers the hook the way a screen does: the line big, the smaller one
    under it, white with a black outline on near-black. Rendered, then MEASURED: a line whose ink reaches the panel's
    edge is shrunk to fit and drawn again, because a width estimate can't know every glyph."""
    esc = ffmpeg_captions._ass_escape
    size = int(min(height * 0.5, 0.85 * width / max(_ems(text) * _HOOK_K, 0.1)))
    for _ in range(3):
        sub_size = int(min(size * 0.45, 0.85 * width / max(_ems(sub) * _HOOK_K, 0.1))) if sub else 0
        body = esc(text) + (rf"\N{{\fs{sub_size}\bord3}}{esc(sub)}" if sub else "")
        style = (f"Style: Card,{HOOK_FONT},{size},&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,5,0,"
                 "5,20,20,0,1")
        ass = dest.with_suffix(".ass")
        ass.write_text("\n".join(_ass_head(width, height, [style]) + [
            f"Dialogue: 0,{ffmpeg_captions._ts(0.0)},{ffmpeg_captions._ts(5.0)},Card,,0,0,0,,{body}"]) + "\n")
        rc, out = _run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x141414:s={width}x{height}",
                        "-vf", f"ass={ass.name}:fontsdir={FONTS}", "-frames:v", "1", str(dest)],
                       cwd=dest.parent, timeout=60)
        if rc != 0 or not dest.exists():
            raise RetryableError(f"own-footage card didn't render rc={rc}: {out[-300:]}")
        left, right = _ink_columns(str(dest), width, height)
        room = int(width * 0.04)
        if left >= room and right <= width - room:
            break
        size = int(size * (width - 2 * room) / max(right - left, 1) * 0.97)
    return str(dest)


def _ink_columns(png: str, width: int, height: int) -> tuple[int, int]:
    """The first and last columns of a picture holding bright (text) pixels."""
    rc, raw = _run_bytes(["ffmpeg", "-v", "error", "-i", png, "-f", "rawvideo", "-pix_fmt", "gray", "-"])
    cols = [x for x in range(width) if any(raw[y * width + x] > 200 for y in range(0, height, 2))] if rc == 0 else []
    return (cols[0], cols[-1]) if cols else (width // 2, width // 2)


# ── HDR: a phone's HDR video, made standard before it is cut ─────────────────────────────────────────────────────
# iPhones film in HDR by default (HLG), and many Android phones do too (PQ). Cut as it is, an HDR video posts washed
# out. So an HDR clip is converted once, with FFmpeg alone, into a standard-colour copy (SDR, BT.709) in the reel
# folder, and the cut is made from the copy. The way depends on what this computer's FFmpeg can do:
#   tonemap   zscale and tonemap (an FFmpeg built with zimg): linear light, BT.2020 to BT.709, highlights eased in;
#   table     the same sums written into a 3D table that FFmpeg's own lut3d reads, for an FFmpeg without zscale;
#   plain     the colour matrix alone, for an FFmpeg with neither: the picture is flatter, and the cut says so.
# HDR's reference white is 203 nits (ITU-R BT.2408): it becomes SDR's white. A phone's highlights reach about 1000
# nits; FFmpeg's Mobius curve eases those in under white and leaves everything below its knee exactly as it was.
_HDR_TRANSFERS = {"smpte2084", "arib-std-b67"}          # PQ and HLG, the two HDR transfers phones record in
_HDR_WHITE, _HDR_PEAK, _HDR_KNEE = 203.0, 1000.0, 0.3
_HDR_NEEDS = {"tonemap": {"zscale", "tonemap"}, "table": {"lut3d"}, "plain": set()}       # each way's FFmpeg filters
_HDR_CUBE = "hdr-to-sdr.cube"
_SDR_TAGS = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
_UNTAGGED = ("", "unknown", "unspecified", "reserved")


def color_transfer(path: str) -> str:
    """The video's colour transfer as ffprobe names it ('bt709', 'smpte2084', …), or '' when it is untagged or can't
    be read. An HDR recording cut as it is shows washed out wherever the reel is posted; reading the transfer first
    is how an HDR clip is known, and converted before the cut."""
    rc, out = _run_bytes(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_transfer",
                          "-of", "default=noprint_wrappers=1:nokey=1", str(path)])
    trc = out.decode("utf-8", "replace").strip().lower() if rc == 0 else ""
    return "" if trc in ("unknown", "unspecified") else trc


def color_tags(path: str) -> dict:
    """The picture's colour tags as ffprobe names them: {color_space, color_primaries, color_range, comment}, each ''
    when the file does not say. `comment` is the file's own note (to_sdr writes one on every copy it makes)."""
    import json
    rc, out = _run_bytes(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=color_space,color_primaries,color_range:format_tags=comment", "-of", "json",
                          str(path)])
    try:
        data = json.loads(out.decode("utf-8", "replace")) if rc == 0 else {}
    except ValueError:
        data = {}
    stream = (data.get("streams") or [{}])[0]
    tags = {k: str(stream.get(k) or "").lower() for k in ("color_space", "color_primaries", "color_range")}
    return dict(tags, comment=str(((data.get("format") or {}).get("tags") or {}).get("comment") or ""))


def _run_bytes(cmd: list[str]) -> tuple[int, bytes]:
    import subprocess
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=60)
        return p.returncode, p.stdout
    except (subprocess.TimeoutExpired, OSError):
        return -1, b""


def hdr_cube(trc: str, wide: bool = True, size: int = 65) -> str:
    """The 'table' way, as the text of a .cube file: for every HDR colour (the clip's own signal, red changing
    fastest), the standard colour the 'tonemap' way gives it. The same sums, in the same order: the signal to light
    with white at 1.0 (HLG's curve and the 1.2 a 1000-nit screen gives it, or PQ's), BT.2020 to BT.709 when `wide`,
    the brightest channel eased under white by FFmpeg's Mobius curve with the others scaled alike, then the 2.4 gamma
    of a standard screen."""
    import math
    top = _HDR_PEAK / _HDR_WHITE
    if trc == "arib-std-b67":
        a, b, c = 0.17883277, 0.28466892, 0.55991073

        def light(x: float) -> float:
            return top * ((x * x / 3 if x <= 0.5 else (math.exp((x - c) / a) + b) / 12) ** 1.2)
    else:
        m1, m2, c1, c2, c3 = 2610 / 16384, 2523 / 32, 3424 / 4096, 2413 / 128, 2392 / 128

        def light(x: float) -> float:
            p = x ** (1 / m2)
            return 10000 / _HDR_WHITE * (max(p - c1, 0.0) / (c2 - c3 * p)) ** (1 / m1)
    axis = [light(i / (size - 1)) for i in range(size)]
    to_709 = (((1.660491, -0.587641, -0.072850), (-0.124550, 1.132900, -0.008349), (-0.018151, -0.100579, 1.118730))
              if wide else ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))
    j = _HDR_KNEE
    ka = -j * j * (top - 1) / (j * j - 2 * j + top)
    kb = (j * j - 2 * j * top + top) / (top - 1)
    ks = (kb * kb + 2 * kb * j + j * j) / (kb - ka)
    rows = [f"LUT_3D_SIZE {size}"]
    for b0 in axis:
        for g0 in axis:
            for r0 in axis:
                rgb = [k[0] * r0 + k[1] * g0 + k[2] * b0 for k in to_709]
                most = max(max(rgb), 1e-6)
                gain = 1.0 if most <= j else ks * (most + ka) / (most + kb) / most
                rows.append("%.6f %.6f %.6f" % tuple(min(max(v * gain, 0.0), 1.0) ** (1 / 2.4) for v in rgb))
    return "\n".join(rows) + "\n"


def sdr_filter(how: str, trc: str, tags: dict, tidy: bool = False) -> str:
    """The FFmpeg filter chain that makes an HDR picture standard, the `how` way. The clip's own tags are used where
    it has them; where it has none, it is read as phones write HDR: BT.2020, limited range. With `tidy`, the frames'
    HDR brightness notes are dropped too, so a newer FFmpeg does not write them onto a standard-colour copy."""
    if tidy:
        return sdr_filter(how, trc, tags) + ",sidedata=mode=delete"
    if how == "tonemap":
        told = "".join(f":{opt}={value}" for opt, tag, value in (("min", "color_space", "bt2020nc"),
                                                                 ("pin", "color_primaries", "bt2020"),
                                                                 ("rin", "color_range", "tv"))
                       if tags.get(tag, "") in _UNTAGGED)
        return (f"zscale=tin={trc}{told}:t=linear:p=bt709:npl={_HDR_WHITE:g},format=gbrpf32le,"
                f"tonemap=tonemap=mobius:param={_HDR_KNEE:g}:peak={_HDR_PEAK / _HDR_WHITE:.4f}:desat=0,"
                "zscale=tin=linear:pin=bt709:t=bt709:p=bt709:m=bt709:r=tv,format=yuv420p")
    matrix = tags.get("color_space") if tags.get("color_space") in ("bt709", "smpte170m", "bt470bg") else "bt2020"
    read = f"scale=in_color_matrix={matrix}:in_range={'pc' if tags.get('color_range') in ('pc', 'jpeg') else 'tv'}"
    if how == "table":
        return (f"{read},format=gbrp16le,lut3d=file={_HDR_CUBE}:interp=tetrahedral,"
                "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p")
    return f"{read}:out_color_matrix=bt709:out_range=tv,format=yuv420p"


def _hdr_table(trc: str, tags: dict, folder: Path) -> None:
    """Write the 'table' way's table where FFmpeg will run, so the filter names it without a path."""
    (folder / _HDR_CUBE).write_text(hdr_cube(trc, wide=tags.get("color_primaries", "") in (*_UNTAGGED, "bt2020")))


def sdr_way(clip: str, trc: str, filters: set[str] | None = None) -> tuple[str, str]:
    """How this computer's FFmpeg will make an HDR clip standard → ('tonemap' | 'table' | 'plain', its filter
    chain): the first way whose filters FFmpeg lists and that really converts the clip's first frame (a filter that
    is listed can still refuse a clip). An HDR clip is refused only when no way can."""
    import tempfile
    from . import ffmpeg_needs
    have = ffmpeg_needs.listed("-filters") if filters is None else filters
    tags, src, why = color_tags(clip), str(Path(clip).resolve()), "FFmpeg could not read its picture"
    with tempfile.TemporaryDirectory(prefix="reel-editor-hdr-") as tmp:
        for how, needs in _HDR_NEEDS.items():
            if not needs <= have:
                continue
            if how == "table":
                _hdr_table(trc, tags, Path(tmp))
            chain = sdr_filter(how, trc, tags, tidy="sidedata" in have)
            rc, out = _run(["ffmpeg", "-v", "error", "-i", src, "-map", "0:v:0", "-frames:v", "1", "-vf", chain,
                            "-f", "null", "-"], cwd=Path(tmp), timeout=120)
            if rc == 0:
                return how, chain
            why = (out.strip().splitlines() or [why])[-1][:200]
            if not Path(src).is_file():
                break
    raise VendorError("cutter", "input",
                      f"{Path(clip).name} was filmed in HDR ({trc}), and FFmpeg on this computer could not convert "
                      f"it to standard colour ({why}). Film with HDR off (on an iPhone: Settings, Camera, Record "
                      f"Video, HDR Video off), or export this video without HDR, and cut that instead")


def to_sdr(clip: str, info: dict, dest: Path) -> str:
    """An HDR clip's standard-colour copy at `dest`, made the way `usable` found (`info['sdr']`, with its filter
    chain): the same picture size and frames, tagged BT.709, with the clip's first sound track as it is heard. A copy
    already there from an earlier cut of the same video, made the same way, is used as it is, so only the first cut
    waits for it."""
    src, how, trc = Path(clip).resolve(), info["sdr"], info["hdr"]
    note = f"Reel Editor: {src.name} ({info['size']} bytes), filmed in HDR ({trc}), in standard colour ({how})"
    if dest.is_file() and dest.stat().st_mtime >= src.stat().st_mtime and color_tags(str(dest))["comment"] == note:
        return str(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.stem + ".part" + dest.suffix)
    if how == "table":
        _hdr_table(trc, color_tags(clip), dest.parent)
    rc, out = _run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0", "-vf",
                    info["sdr_filter"], "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
                    *_SDR_TAGS, "-c:a", "pcm_s16le", "-map_metadata", "-1", "-metadata", f"comment={note}",
                    str(part)], cwd=dest.parent, timeout=max(1800.0, info["duration"] * 120 + 600))
    (dest.parent / _HDR_CUBE).unlink(missing_ok=True)
    made = _probe(str(part)) if rc == 0 else {}
    if not (made and made["has_video"] and made["has_audio"] and abs(made["duration"] - info["duration"]) <= 1.0
            and color_transfer(str(part)) == "bt709"):
        part.unlink(missing_ok=True)
        raise RetryableError(f"FFmpeg could not convert {src.name} from HDR to standard colour "
                             f"(exit {rc}): {out[-300:]}. Try the cut again")
    part.replace(dest)
    return str(dest)


_COLOUR_WORDS = {
    "tonemap": "Colours: {clip} was filmed in HDR, so it was converted to standard colour before the cut. Bright "
               "highlights may look a little softer than on the phone.",
    "table": "Colours: {clip} was filmed in HDR. This computer's FFmpeg has no tone-mapping filters (zscale and "
             "tonemap), so the editor converted it to standard colour with a table of its own: the colours may look "
             "a little different, so watch the reel once before posting.",
    "plain": "Colours: {clip} was filmed in HDR, and this computer's FFmpeg could only convert it the plainest way: "
             "the colours will look flatter than on the phone. Watch the reel before posting. An FFmpeg with zscale "
             "or lut3d, or filming with HDR off, gives full colour.",
}


def colour_words(report: dict) -> list[str]:
    """One plain line for each clip that was filmed in HDR: that its colours were converted, and how well."""
    return [_COLOUR_WORDS[c["how"]].format(clip=c["clip"]) + f" Its standard-colour copy, {Path(c['copy']).name}, "
            "is kept beside the reel, so the next cut of this video is quicker."
            for c in report.get("colour") or []]


# ── takes: the strip that follows the finger ─────────────────────────────────────────────────────────────────────
# A take is a recording of an app being used on a tall phone screen; the shot box in the top third is wide. So a take
# shows the strip of the screen the box's shape allows, full width, and the strip glides to wherever the fingertip is:
# the search bar while it types, the menu at the bottom when it is tapped. The fingertip's path is a list of
# [seconds, y] points: the plan's own, or a `<take>.focus.json` file beside the take.
_FOLLOW_PAN = 0.5                       # seconds a pan to the finger takes, easing in and out


def focus_points(video: str, follow) -> list[tuple[float, float]]:
    """A take's fingertip path, [(seconds, y in the take's pixels)]: the plan's own list, or the
    `<take>.focus.json` beside the video."""
    if isinstance(follow, list):
        return [(float(t), float(y)) for t, y in follow]
    import json
    side = Path(video).with_suffix(".focus.json")
    if not side.exists():
        raise VendorError("cutter", "plan", f"{Path(video).name} has no {side.name} beside it, so there is no "
                          f"fingertip to follow: give the plan its own list of [seconds, y] points, or leave follow out")
    return [(float(t), float(y)) for t, y in json.loads(side.read_text()).get("points") or []]


def strip_ys(points: list[tuple[float, float]], *, src_h: int, strip_h: int, seconds: float,
             fps: int = _FPS) -> list[int]:
    """The strip's top edge for every frame: centred on the fingertip, never past the screen's top or bottom, and
    panning to each new place over _FOLLOW_PAN, eased in and out, rather than jumping. Before the first point it sits
    where the first point is; between points it holds still. A new point mid-pan starts a fresh pan from wherever the
    strip is."""
    pts = sorted(points) or [(0.0, src_h / 2)]
    top = lambda y: min(max(y - strip_h / 2, 0.0), float(src_h - strip_h))  # noqa: E731
    ys, i = [], 0
    cur = start = goal = top(pts[0][1])
    began = 0.0
    for f in range(round(seconds * fps) + 1):
        t = f / fps
        while i + 1 < len(pts) and pts[i + 1][0] <= t:
            i += 1
        if top(pts[i][1]) != goal:
            start, goal, began = cur, top(pts[i][1]), t
        u = min(1.0, (t - began) / _FOLLOW_PAN)
        cur = start + (goal - start) * u * u * (3 - 2 * u)
        ys.append(round(cur))
    return ys


def follow_strip(video: str, points: list[tuple[float, float]], box: dict, *, dest: Path) -> str:
    """Render the take's following strip: full width, the shot box's shape, as its own video, so the shot path treats it
    like any recording. One ffmpeg pass; the crop's top is moved frame by frame by `sendcmd`."""
    import json
    import subprocess
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:format=duration", "-of", "json", video],
                       capture_output=True, text=True, timeout=60, check=False)
    info = json.loads(p.stdout or "{}") if p.returncode == 0 else {}
    stream = (info.get("streams") or [{}])[0]
    sw, sh = int(stream.get("width") or 0), int(stream.get("height") or 0)
    seconds = float((info.get("format") or {}).get("duration") or 0)
    if not (sw and sh and seconds):
        raise VendorError("cutter", "input", f"{Path(video).name} isn't a take that can be followed")
    strip_h = min(sh, round(sw * (box["height"] - 2 * box["edge"]) / (box["width"] - 2 * box["edge"])) // 2 * 2)
    ys = strip_ys(points, src_h=sh, strip_h=strip_h, seconds=seconds)
    cmds, last = [], None
    for f, y in enumerate(ys):
        if y != last:
            cmds.append(f"{f / _FPS:.4f} crop y {y};")
            last = y
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd_file = dest.with_suffix(".follow.txt")
    cmd_file.write_text("\n".join(cmds) + "\n")
    rc, out = _run(["ffmpeg", "-y", "-v", "error", "-i", str(Path(video).resolve()), "-vf",
                    f"sendcmd=f={cmd_file.name},crop=w={sw}:h={strip_h}:x=0:y={ys[0]}", "-an", "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", str(dest.resolve())],
                   cwd=dest.parent, timeout=max(600.0, seconds * 30))
    if rc != 0 or not dest.exists():
        raise RetryableError(f"own-footage follow strip failed rc={rc}: {out[-300:]}")
    return str(dest)


def build_graph(segs: list[dict], n_clips: int, windows: list[dict], *, hook_file: str | None,
                box: dict | None = None, cover: int = 0, cover_width: int = 0) -> str:
    """The filtergraph, in layers: every kept stretch trimmed, filled to 1080x1920@30, joined with a click-free fade,
    levelled; then the hook (an ASS file) for the whole cut; then each shot (picture, screen recording or card panel)
    cropped as asked, fitted into the top-third box with a thin white edge, and slid down over the hook for its window.
    Inputs are the clips (0..n_clips-1), then one input per shot, in order."""
    box = _box(box)
    parts: list[str] = []
    uses = [sum(1 for sg in segs if sg["clip"] == c) for c in range(n_clips)]
    for c in range(n_clips):
        if uses[c]:
            parts.append(f"[{c}:v]split={uses[c]}" + "".join(f"[cv{c}_{u}]" for u in range(uses[c])))
            parts.append(f"[{c}:a]asplit={uses[c]}" + "".join(f"[ca{c}_{u}]" for u in range(uses[c])))
    seen = [0] * n_clips
    for n, sg in enumerate(segs):
        c, u = sg["clip"], seen[sg["clip"]]
        seen[c] += 1
        a, b = sg["start"], sg["end"]
        out_at = max(b - a - _FADE, 0.0)
        parts.append(f"[cv{c}_{u}]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS,"
                     f"scale={_PLAY_X}:{_PLAY_Y}:force_original_aspect_ratio=increase,crop={_PLAY_X}:{_PLAY_Y},"
                     f"fps={_FPS},setsar=1,format=yuv420p[v{n}]")
        parts.append(f"[ca{c}_{u}]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS,"
                     f"aformat=sample_rates=48000:channel_layouts=stereo,"
                     f"afade=t=in:st=0:d={_FADE},afade=t=out:st={out_at:.3f}:d={_FADE}[a{n}]")
    parts.append("".join(f"[v{n}][a{n}]" for n in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=1[vc][ac]")
    parts.append("[ac]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[aout]")
    last = "vc"
    if hook_file:                                       # layer 2: the hook, under every shot
        parts.append(f"[vc]ass={hook_file}:fontsdir={FONTS}[vh]")
        last = "vh"
    e = box["edge"]
    for m, w in enumerate(windows):                     # layer 3: the shots, over the hook
        s, end = w["start"], w["end"]
        src = f"[{n_clips + m}:v]"
        if w.get("kind") == "video":
            # The recording plays from `from` for the window's length, its clock moved to start at the window.
            src += (f"trim=start={w.get('src_from', 0.0):.3f}:duration={end - s:.3f},"
                    f"setpts=PTS-STARTPTS+{s:.3f}/TB,fps={_FPS},")
        crop = w.get("crop")
        if crop:
            x, y, cw, ch = crop
            src += f"crop=w=iw*{cw:.4f}:h=ih*{ch:.4f}:x=iw*{x:.4f}:y=ih*{y:.4f},"
        # A shot narrower than the hook sits on a near-black panel as wide as the hook, so no letter of the hook
        # shows beside it.
        panel = (f",pad=w='max(iw,{min(cover_width, box['width'] - 2 * e)})':h=ih:x='(ow-iw)/2':y=0:color=0x141414"
                 if cover_width else "")
        # Even sizes only: the frame is yuv420p, so the pads below round an odd size DOWN and then refuse a picture
        # bigger than their output ("Padded dimensions cannot be smaller than input dimensions"). A 1002x291 still
        # fitted to 1028x299 once stopped a cut this way.
        parts.append(f"{src}scale=w={box['width'] - 2 * e}:h={box['height'] - 2 * e}:"
                     f"force_original_aspect_ratio=decrease:force_divisible_by=2{panel},"
                     f"pad=iw+{2 * e}:ih+{2 * e}:{e}:{e}:color=white[s{m}]")
        # Its resting place: the box's top, or lower for a shot shorter than the hook, so it still covers all of it
        # (`cover`, the hook's lowest ink). It slides down from above the frame over _SLIDE seconds, then holds.
        rest = f"max({box['top']},{cover}-h)"
        y = f"{rest}-({rest}+h)*max(0,1-(t-{s:.3f})/{_SLIDE})"
        parts.append(f"[{last}][s{m}]overlay=x=(W-w)/2:y='{y}':eval=frame:"
                     f"enable='between(t,{s:.3f},{end:.3f})'[o{m}]")
        last = f"o{m}"
    parts.append(f"[{last}]null[vout]")
    return ";".join(parts)


def assemble(clips: list[str], segs: list[dict], windows: list[dict], *, dest: str,
             hook=None, box: dict | None = None) -> str:
    """One ffmpeg pass → the caption-free cut (the master). Raises RetryableError on a failed or invalid encode."""
    work = Path(dest).resolve().parent
    work.mkdir(parents=True, exist_ok=True)
    total = sum(sg["end"] - sg["start"] for sg in segs)
    hook_file = None
    if _hook(hook) and _hook(hook).get("title"):
        hook_path = work / f"{Path(dest).stem}.hook.ass"
        hook_path.write_text(hook_ass(hook, total))
        hook_file = hook_path.name
    b = _box(box)
    shots = []
    for n, w in enumerate(windows):
        if w.get("follow") and w.get("kind") == "video":
            strip = follow_strip(w["path"], focus_points(w["path"], w["follow"]), b,
                                 dest=work / f"{Path(dest).stem}.take{n}.mp4")
            w = {k: v for k, v in w.items() if k not in ("crop", "follow")} | {"path": strip}
        if w.get("kind") == "card":
            png = card_png(w["text"], w.get("sub") or "", width=b["width"] - 2 * b["edge"],
                           height=b["height"] - 2 * b["edge"], dest=work / f"{Path(dest).stem}.card{n}.png")
            w = dict(w, kind="image", path=png)
        shots.append(w)
    cover = hook_bottom(hook) + 14 if hook_file else 0
    cover_width = (hook_width(hook) + 61) // 2 * 2 if hook_file else 0     # even, for the same yuv420p reason
    graph = build_graph(segs, len(clips), shots, hook_file=hook_file, box=box, cover=cover, cover_width=cover_width)
    cmd = ["ffmpeg", "-y", "-v", "error"]
    for c in clips:
        cmd += ["-i", str(Path(c).resolve())]
    for w in shots:
        cmd += ["-i", str(Path(w["path"]).resolve())]
    cmd += ["-filter_complex", graph, "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", _quality()["preset"], "-crf", str(_quality()["crf"] - 1), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(Path(dest).resolve())]
    Path(dest).unlink(missing_ok=True)
    rc, out = _run(cmd, cwd=work, timeout=max(1800.0, total * 40 + 300))      # a slow preset on one CPU
    if rc != 0:
        Path(dest).unlink(missing_ok=True)
        raise RetryableError(f"FFmpeg could not make the cut (exit {rc}): {out[-400:]}")
    info = _probe(dest)
    if not (info["has_video"] and info["has_audio"] and abs(info["duration"] - total) <= 1.0):
        Path(dest).unlink(missing_ok=True)
        raise RetryableError(f"the cut came out wrong: {info} (expected {total:.1f} seconds). Try the cut again")
    return dest


# ── the edit, end to end ─────────────────────────────────────────────────────────────────────────────────────────

def hear(path: str, *, model: str | None = None) -> list[dict]:
    """Word timings for one clip. The edit can't be made blind: a missing speech model is refused by name
    (captions.SpeechError), and so is a clip in which nothing was heard."""
    words = captions.transcribe_word_anchors(path, model=model or _cfg().get("whisper_model") or "base.en")
    if not words:
        raise VendorError("cutter", "speech",
                          f"no speech was heard in {Path(path).name}: is there a voice in it, in English?")
    return words


def usable(clip: str) -> dict:
    """A clip the cutter can use → what FFmpeg reads of it ({duration, has_video, has_audio, size}). One filmed in
    HDR also says so, and how it will be made standard before the cut: {hdr, sdr, sdr_filter} (see sdr_way). A clip
    it cannot use is refused in words: not a video with sound, or HDR that this computer's FFmpeg cannot convert."""
    info = _probe(clip)
    name = Path(clip).name
    if not (info["has_video"] and info["has_audio"] and info["duration"] > 0):
        raise VendorError("cutter", "input",
                          f"{name} isn't a video with sound, so it can't be cut (FFmpeg finds "
                          f"{'a picture' if info['has_video'] else 'no picture'}, "
                          f"{'sound' if info['has_audio'] else 'no sound'}, {info['duration']:.1f} seconds)")
    trc = color_transfer(clip)
    if trc in _HDR_TRANSFERS:
        how, chain = sdr_way(clip, trc)
        info = dict(info, hdr=trc, sdr=how, sdr_filter=chain)
    return info


def edit(clips: list[str], script_text: str, screens: dict[str, str] | None, *, out: str,
         job_id: str | None = None, caption_style: str | None = None, hear_fn=None, captions_fn=None,
         plan: dict | None = None, hook=None, silences_fn=None, layered_render=None, layered: bool = False,
         script_captions: bool = False) -> dict:
    """Cut `clips` (the person's phone video, in order) to `script_text`, with `screens` ({name: file path}) placed
    either at the script's `[cue]`s or, when an edit `plan` is given, where the plan says (see `plan_windows`).

    `hook` (the hook as written, or {title, sub}) overrides the script's `[hook: …]` line; a plan's own hook wins
    over both. Writes `<out>.master.mp4` (no captions, for re-cutting) and `out` (captioned). Returns
    {final, master, report}. A plan asking for the motion look (wants_layered), and every cut when `layered` is
    true, is drawn by `layered_render(**the cut)`; without one, such a plan is refused before anything is heard.
    `hear_fn(path) -> words` and `captions_fn` are seams for tests; a real cut uses whisper and ffmpeg_captions.
    `script_captions`: inside a line that was found, the captions use the script's words where the speech model
    heard a word or two differently (see spoken_text)."""
    if not clips:
        raise VendorError("cutter", "input", "there is no video to edit: give one with --clip")
    motion = layered_render if (layered or wants_layered(plan)) else None
    if wants_layered(plan) and motion is None:                # refused here, before anything is heard or cut
        raise VendorError("cutter", "plan",
                          "this plan asks for the motion look (camera moves, marks in the box or sounds), "
                          "and no renderer for it was given; a plan without those fields is cut as the plain cut")
    script = parse_script(script_text)
    if not script["sentences"]:
        raise VendorError("cutter", "input", "the script is empty, so there is nothing to cut to")
    files = dict(screens or {})
    screens = {screen_key(k): v for k, v in files.items()}
    infos = [usable(c) for c in clips]
    durations = [i["duration"] for i in infos]
    given, clips, colour = [str(Path(c).resolve()) for c in clips], list(clips), []
    for n, info in enumerate(infos):                  # a clip filmed in HDR is cut from its standard-colour copy
        if info.get("hdr"):
            twins = len({g for g in given[:n] if g != given[n] and Path(g).stem == Path(given[n]).stem})
            copy = Path(out).resolve().parent / f"{Path(given[n]).stem}{f'-{twins + 1}' if twins else ''}.sdr.mov"
            clips[n] = to_sdr(given[n], info, copy)
            durations[n] = _probe(clips[n])["duration"]
            colour.append({"clip": Path(given[n]).name, "filmed": info["hdr"], "how": info["sdr"], "copy": clips[n]})
    hear_fn = hear_fn or hear
    heard = _heard([hear_fn(c) for c in clips])
    chosen = choose_takes(script, heard)              # only to find retakes and to time shots: never what stays
    sil = [(silences_fn or silences)(c) for c in clips]
    cuts = [_retake_cuts(chosen, heard, sil[c], c) for c in range(len(clips))]
    segs, closed = audio_segments(durations, sil, cuts)
    total = sum(sg["end"] - sg["start"] for sg in segs)
    hook = _hook((plan or {}).get("hook") or hook or script["hook"])
    if plan is not None:
        word_time = word_times(script, chosen, heard, segs)
        windows = plan_windows(plan, script, word_time, total, files)
    else:
        windows = [dict(w, kind="image") for w in
                   screen_windows(cue_times(script, chosen, heard, segs), screens, total)]
    master = str(Path(out).with_suffix("")) + ".master.mp4"
    caption_style = caption_style or _cfg().get("caption_style")
    words = script["words"]
    found = {i for k in chosen["kept"] for i in range(*script["sentences"][k])} if script_captions else None
    if motion:
        said = spoken_text(script, heard, segs, found)
        if plan is None:
            word_time = word_times(script, chosen, heard, segs)
        made = motion(clips=clips, segs=segs, windows=windows, hook=hook, box=(plan or {}).get("box"),
                      plan=plan or {}, script=script, word_time=word_time, total=total, said=said, out=out,
                      master=master, job_id=job_id, caption_style=caption_style)
    else:
        assemble(clips, segs, windows, dest=master, hook=hook, box=(plan or {}).get("box"))
        said = spoken_text(script, heard, segs, found)
        (captions_fn or ffmpeg_captions.render)(master, said, dest_path=out, job_id=job_id,
                                                caption_style=caption_style, **_quality())
    report = {
        "sentences": len(script["sentences"]), "kept": len(chosen["kept"]),
        "missing": [" ".join(words[s:e]) for k, (s, e) in enumerate(script["sentences"]) if k in chosen["missing"]],
        "retakes_cut": sum(len(x) for x in cuts), "pauses_closed": closed,
        "raw_seconds": round(sum(durations), 2), "cut_seconds": round(total, 2),
        "screens": [{"name": w.get("key") or w.get("text") or w.get("kind"), "kind": w.get("kind", "image"),
                     "start": w["start"], "end": w["end"]} for w in windows],
        "hook": bool(hook),
    }
    if colour:
        report["colour"] = colour
    if motion:
        report["layered"] = made
    log.info("cutter.cut", job_id=job_id, **{k: v for k, v in report.items() if k != "screens"},
             screens=len(windows))
    return {"final": out, "master": master, "report": report}


def report_words(report: dict) -> str:
    """The report in one plain paragraph."""
    said = (f"{report['kept']} of {report['sentences']} lines kept, {report['retakes_cut']} retake"
            f"{'' if report['retakes_cut'] == 1 else 's'} cut, {report['pauses_closed']} pause"
            f"{'' if report['pauses_closed'] == 1 else 's'} closed; {report['raw_seconds']:.0f}s of footage became "
            f"{report['cut_seconds']:.0f}s, with {len(report['screens'])} screen"
            f"{'' if len(report['screens']) == 1 else 's'}.")
    if report["missing"]:
        said += " Never said cleanly, so left out: " + " / ".join(f"\"{m}\"" for m in report["missing"]) + "."
    timed_by = ((report.get("layered") or {}).get("captions") or {}).get("timed_by")
    if timed_by == "base.en":
        said += (" Captions: the small speech model lost its place in this sound, so the larger one timed them. "
                 "Look at the last frames to see that they reach the last word.")
    elif timed_by == "spread":
        said += (" Captions: no speech model could time them on this sound, so they are spread evenly across the "
                 "reel. Watch it once to see that they match the voice.")
    return said
