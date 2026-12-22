"""Captions: the exact words of the script, timed from what the speech model heard.

Speech recognition mishears names and made-up words, so caption TEXT always comes from the script, and the speech
model is used ONLY for timing. Two timing modes:

  anchored      faster-whisper turns the audio into timed words, and the script's words are matched to them by their
                text, in order, which absorbs pauses and pacing.
  proportional  the fallback when nothing was heard: chunks are spread across the audio by their length. Slightly
                less precise, never the wrong text.

Output: a list of caption chunks {text, start, duration}. Pure logic: fully testable, nothing drawn here.

THE SPEECH MODELS are fetched once, by setup, each at one fixed revision, into Reel Editor's own folder. A cut loads
them from there and never goes online: a model that is missing is said in words, never read as "nothing was said".
"""
from pathlib import Path

from .env import ReelError, get_logger, home

log = get_logger(__name__)

_CHUNK_MAX_WORDS = 4          # short punchy caption lines, reel-style
_MIN_CHUNK_MS = 600           # never flash a caption shorter than this
_LEAD_PAD_MS = 50
# Breathing room between consecutive captions. All boundary arithmetic is INTEGER MILLISECONDS: float-summed timings
# drift ("ending at 87.46000000000001s overlaps with clip starting at 87.46s"), and with end_n + gap <= start_{n+1}
# as integers an overlap is impossible whatever the float representation.
_GAP_MS = 10

# Each speech model at one fixed revision of its own repository, never a moving branch. The larger one hears the
# takes, because a retake must be RECOGNISED; the smaller one times the captions, where only word boundaries matter.
SPEECH_MODELS = {
    "base.en": ("Systran/faster-whisper-base.en", "3d3d5dee26484f91867d81cb899cfcf72b96be6c"),
    "tiny.en": ("Systran/faster-whisper-tiny.en", "0d3d19a32d3338f10357c0889762bd8d64bbdeba"),
}


class SpeechError(ReelError):
    """The speech model could not be used; the message names what is missing and the fix."""


def speech_dir() -> Path:
    """Where the speech models are kept: inside Reel Editor's own folder, so uninstall takes them too."""
    return home() / "models" / "speech" / "hub"


def whisper_available() -> bool:
    """Is the speech model's package installed in this Python?"""
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return False
    return True


def speech_model_path(name: str, *, fetch: bool = False) -> str:
    """The folder holding speech model `name` at its fixed revision. Only setup passes `fetch=True`; without it
    nothing is downloaded, and a model that is not on this computer is refused, naming the fix."""
    if name not in SPEECH_MODELS:
        raise SpeechError(f"this version has the speech models {' and '.join(SPEECH_MODELS)}, not {name!r} "
                          f"(English only for now)")
    if not whisper_available():
        raise SpeechError("the speech model's package (faster-whisper) is not installed: run `reel-editor setup`")
    from faster_whisper.utils import download_model
    repo, revision = SPEECH_MODELS[name]
    try:
        return download_model(repo, local_files_only=not fetch, cache_dir=str(speech_dir()), revision=revision)
    except Exception as e:
        if fetch:
            raise SpeechError(f"the speech model {name} could not be fetched from huggingface.co "
                              f"({type(e).__name__}: {str(e)[:200]}). This computer needs to reach that host once, "
                              f"during setup") from e
        raise SpeechError(f"the speech model {name} is not on this computer yet: run `reel-editor setup`") from e


def transcribe_word_anchors(audio_path: str, model: str = "tiny.en") -> list[dict]:
    """Timed words from the audio via faster-whisper: [{word, start, end}]. A missing package or model is refused in
    words (SpeechError). [] means the model ran and heard nothing it could time."""
    path = speech_model_path(model)
    from faster_whisper import WhisperModel
    try:
        loaded = WhisperModel(path, device="cpu", compute_type="int8")
    except Exception as e:
        raise SpeechError(f"the speech model {model} is on this computer but would not load "
                          f"({type(e).__name__}: {str(e)[:200]}): run `reel-editor setup` to fetch it again") from e
    try:
        segments, _ = loaded.transcribe(audio_path, language="en", word_timestamps=True)
        words = []
        for seg in segments:
            for w in (seg.words or []):
                # Keep the WORD, not just its clock: script words are matched to heard words by TEXT. Matching by
                # position alone lets captions drift (see build_chunks).
                words.append({"word": w.word.strip(), "start": float(w.start),
                              "end": float(w.end)})
        log.info("captions.anchors", count=len(words))
        return words
    except Exception as e:  # the file could not be read as speech; the caller decides what that means
        log.warning("captions.whisper_error", error=str(e)[:200])
        return []


# The small words a name is joined with: "Suds on Wheels", "Bank of America", "Salt and Straw".
_NAME_JOINS = {"of", "on", "and", "&", "the", "de", "del", "la", "le", "da", "di", "du", "van", "von", "n", "'n'"}


def _capital(w: str) -> bool:
    return w.lstrip("\"'([")[:1].isupper()


def _ends_sentence(w: str) -> bool:
    return w.rstrip("\"')]").endswith((".", "!", "?"))


def _name_len(words: list[str], i: int, first: bool = False) -> int:
    """How many words, from words[i], are one name: capitalised words in a row, or joined by one small word ("Suds on
    Wheels"). Punctuation ends a name. 1 when words[i] starts none. A run too long for one caption is read as two
    names where a small word has two or more capitalised words on each side of it ("Daniel Okafor of Shine Mobile
    Detailing"): the first ends there. `first`: words[i] starts a sentence, so its capital may be only that ("Call
    Joe's Bar and Grill"): when the run fits a caption without it, it stands outside the name."""
    if not _capital(words[i]):
        return 1
    j, joins = i + 1, []
    while j < len(words) and words[j - 1][-1:].isalnum():
        if _capital(words[j]):
            j += 1
        elif j + 1 < len(words) and words[j].lower() in _NAME_JOINS and _capital(words[j + 1]):
            joins.append(j)
            j += 2
        else:
            break
    if j - i <= _CHUNK_MAX_WORDS:
        return j - i
    edges = [i - 1, *joins, j]                    # the run's parts lie between these
    for n, k in enumerate(joins, 1):
        if k - edges[n - 1] > 2 and edges[n + 1] - k > 2 and k - i <= _CHUNK_MAX_WORDS:
            return k - i
    if first and j - i - 1 <= _CHUNK_MAX_WORDS and _capital(words[i + 1]):
        return 1
    return _CHUNK_MAX_WORDS


def _chunk_script(script: str) -> list[list[str]]:
    """Up to _CHUNK_MAX_WORDS words to a caption, and no caption runs past the end of a sentence: the next sentence's
    first word was once shown under the last words of this one ("wax right off. Use"). A name is never split
    between two captions ("I'm Priya from Suds" / "on Wheels in Boise." once did that to a business's name): a name
    that will not fit in the caption being filled starts the next one, and a last word that would then stand alone
    takes the word before it down with it ("Suds on Wheels" / "in Boise."). Without a name near a break, the
    captions are exactly what they were."""
    words = script.split()
    groups: list[list[str]] = []
    tails: list[int] = []                         # for each caption, how many words its last name or word has
    group: list[str] = []
    moved = False                                 # a name moved a break in this sentence
    i, tail = 0, 1
    while i < len(words):
        n = _name_len(words, i, first=not group and (not groups or _ends_sentence(groups[-1][-1])))
        if group and len(group) + n > _CHUNK_MAX_WORDS:
            groups.append(group)
            tails.append(tail)
            group, moved = [], True
        group += words[i:i + n]
        i, tail = i + n, n
        ends = _ends_sentence(group[-1])
        if len(group) >= _CHUNK_MAX_WORDS or ends:
            if (ends and moved and len(group) == 1 and groups and len(groups[-1]) > 2 and tails[-1] == 1
                    and not _ends_sentence(groups[-1][-1])):
                group.insert(0, groups[-1].pop())
            groups.append(group)
            tails.append(tail)
            group = []
            moved = moved and not ends
    if group:
        groups.append(group)
    return groups


_DRIFT_TOLERANCE_MS = 800


def _norm_token(w: str) -> str:
    """Comparable form of a word: lowercase, letters+digits only. 'Notebook,' == 'notebook'."""
    return "".join(ch for ch in w.lower() if ch.isalnum())


def _align_words(script_words: list[str], anchors: list[dict], floor: float = 0.0) -> tuple[list, list]:
    """Monotonically align script words to HEARD words by text, and return per-script-word
    (start, end) seconds. Words whisper missed or mangled interpolate between their matched
    neighbours — so a mishear costs its own word a few hundred ms, never a growing offset
    for everything after it. difflib gives the longest monotonic matching, which is exactly
    the guarantee captions need (time can only move forward).

    `floor` is the earliest moment any of these words can have been said: 0.0 for a whole recording, and the
    start of the first heard word when `anchors` is one sentence out of a longer recording, so a sentence whose
    first word was misheard still starts where the sentence starts, never at the top of the video."""
    import difflib
    a = [_norm_token(w) for w in script_words]
    b = [_norm_token((x.get("word") or "")) for x in anchors]
    starts: list = [None] * len(a)
    ends: list = [None] * len(a)
    for blk in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            starts[blk.a + k] = anchors[blk.b + k]["start"]
            ends[blk.a + k] = anchors[blk.b + k]["end"]
    # Interpolate the unmatched, in order: each gap word sits between the previous word's
    # end (already resolved — we walk left to right) and the next MATCHED word's start.
    total = anchors[-1]["end"]
    for i in range(len(a)):
        if starts[i] is not None:
            continue
        left = ends[i - 1] if i else floor
        nxt = next((j for j in range(i + 1, len(a)) if starts[j] is not None), None)
        right = starts[nxt] if nxt is not None else total
        span_words = (nxt if nxt is not None else len(a)) - i
        step = max(right - left, 0.05) / max(span_words, 1)
        starts[i] = left
        ends[i] = min(left + step, max(right, left + 0.05))
    # Final monotonic pass — timings may only move forward.
    for i in range(1, len(a)):
        if starts[i] < ends[i - 1]:
            starts[i] = ends[i - 1]
        if ends[i] < starts[i]:
            ends[i] = starts[i] + 0.05
    return starts, ends


def _unheard_tail(script_words: list[str], anchors: list[dict]) -> int:
    """How many words at the end of the script were never matched to a heard word."""
    import difflib
    a = [_norm_token(w) for w in script_words]
    b = [_norm_token(x.get("word") or "") for x in anchors]
    blocks = difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_matching_blocks()
    return len(a) - max((blk.a + blk.size for blk in blocks if blk.size), default=0)


def build_chunks(script: str, audio_duration: float,
                 anchors: list[dict] | None = None, *, strict: bool = False) -> list[dict]:
    """Chunk the script and assign timings. Guarantees: every script word appears
    exactly once, in order; timings are monotonic, non-overlapping, within
    [0, audio_duration]. With `strict`, timings from `anchors` that cannot be trusted give [] in place of the
    proportional fallback, so the caller can time the words another way first (timed_chunks)."""
    word_groups = _chunk_script(script)
    if not word_groups:
        return []
    total_words = sum(len(g) for g in word_groups)

    raw: list[dict] = []   # {text, s, e} — integer milliseconds from here on
    if anchors:
        # ALIGN BY TEXT, NOT BY POSITION. A mapping by position (`idx * n / total_words`) silently assumes the model
        # heard EXACTLY as many words as the script contains. It never does: contractions merge, numbers split, words
        # mishear. The moment the counts differ, later chunks map to earlier words, and every pause the speaker takes
        # pushes the captions further ahead of their mouth (once measured at 2.3 seconds by the end of a reel). A
        # good delivery pauses MORE, so better performances drifted WORSE.
        script_words = [w for g in word_groups for w in g]
        starts, ends = _align_words(script_words, anchors)
        idx = 0
        for group in word_groups:
            s_ms = starts[idx]
            e_ms = ends[idx + len(group) - 1]
            s = int(round(s_ms * 1000))
            e = max(int(round(e_ms * 1000)), s + _MIN_CHUNK_MS)
            raw.append({"text": " ".join(group), "s": s, "e": e})
            idx += len(group)
        # DRIFT GUARD. The
        # last cue must land where the last heard word lands; a mismatch means alignment
        # failed and the whole tail is untrustworthy, so fall back to proportional (bad
        # everywhere evenly) rather than ship anchored-wrong (fine early, broken late).
        last_anchor_end = anchors[-1]["end"] * 1000
        if abs(raw[-1]["e"] - last_anchor_end) > _DRIFT_TOLERANCE_MS:
            log.warning("captions.drift_detected",
                        cue_end_ms=raw[-1]["e"], speech_end_ms=int(last_anchor_end),
                        note="text alignment failed — proportional fallback")
            raw = []
        # STALL GUARD. A speech model can lose its place partway through a recording: it stops hearing, or piles the
        # words it has left onto one moment. The drift guard cannot see that, because the last cue then lands exactly
        # where the last HEARD word does. So the script's last words must have been heard too, and (below) the last
        # caption must start before the sound ends. Without this, one caption froze on screen for eight seconds and
        # the five after it were timed past the end of the reel, in a cut that reported nothing wrong.
        elif _unheard_tail(script_words, anchors) > _CHUNK_MAX_WORDS:
            log.warning("captions.stall_detected", heard_words=len(anchors), script_words=total_words,
                        note="the speech model stopped before the words did")
            raw = []
        if not raw and strict:
            return []
    anchored = bool(raw)
    if not raw:
        # Proportional by character weight across the full audio.
        total_chars = sum(len(" ".join(g)) for g in word_groups) or 1
        dur_ms = int(round(audio_duration * 1000))
        cursor = 0
        for group in word_groups:
            text = " ".join(group)
            span = int(round(dur_ms * (len(text) / total_chars)))
            raw.append({"text": text, "s": cursor,
                        "e": min(cursor + max(span, _MIN_CHUNK_MS), dur_ms)})
            cursor += span

    # Enforce monotonic, non-overlapping (hard integer gap), clamped to the audio.
    dur_ms = int(round(audio_duration * 1000))
    chunks: list[dict] = []
    prev_end = 0
    for c in raw:
        s = max(c["s"], prev_end)
        e = max(c["e"], s + _MIN_CHUNK_MS)
        e = min(e, max(dur_ms, s + _MIN_CHUNK_MS))
        s = max(s - _LEAD_PAD_MS, prev_end)
        prev_end = e
        # The clip ENDS _GAP_MS before the next may start — integers, so no float
        # sum downstream can ever recreate the overlap failure.
        chunks.append({"text": c["text"], "start": s / 1000,
                       "duration": max(e - s - _GAP_MS,
                                       _MIN_CHUNK_MS - _GAP_MS) / 1000})
    if anchored and chunks[-1]["start"] * 1000 >= dur_ms - _GAP_MS:
        # the stall guard's second half: the last caption would start as the sound ends, so it would never be read
        log.warning("captions.stall_detected", last_start_ms=int(chunks[-1]["start"] * 1000), sound_ms=dur_ms,
                    note="captions piled up at the end")
        return [] if strict else build_chunks(script, audio_duration)
    return chunks


def timed_chunks(script: str, audio_path: str, audio_duration: float) -> tuple[list[dict], str]:
    """The captions for a finished cut, and how they were timed: "tiny.en" (the usual way), "base.en" (the small
    speech model lost its place in this sound, so the larger one timed them) or "spread" (neither could, so the
    captions are spread across the sound by their length). The caller says which, so a cut whose captions were
    re-timed never reads as an ordinary one."""
    if not script.split():
        return [], "tiny.en"
    for n, model in enumerate(("tiny.en", "base.en")):
        try:
            anchors = transcribe_word_anchors(audio_path, model=model)
        except SpeechError:
            if not n:
                raise
            break                                       # the larger model is not on this computer: spread them
        chunks = build_chunks(script, audio_duration, anchors, strict=True) if anchors else []
        if chunks:
            return chunks, model
    return build_chunks(script, audio_duration), "spread"
