"""The Standard hook: Title Case, Inter Bold, white with a black outline. It is the hook of every reel the command
line cuts; the plain cut's own hook (cutter.hook_ass: Oswald SemiBold, the title in capitals) is the older look.

It is burned with libass, one black outline and a soft shadow, with Inter's own Bold face, never a lighter face
thickened: a thickened face loses its outline and goes fuzzy. It is on screen for the whole reel under the shots, and
its capitals start inside Instagram's centre 4:5 cover. Its lines are sized from the font's own advances, measured
with the shipped font file, so a title never runs off the frame."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from .. import cutter as of
from .. import env
from .. import ffmpeg_captions as fc

FONTS = env.FONTS
FONT_FILE = FONTS / "Inter-Bold.otf"
FONT = "Inter"                       # the family; the style asks for Bold, which is this folder's only Inter face

# Inter Bold 4.0, measured as libass draws it (2026-11-18): a font size is the ascender plus the descender, 1.211 em;
# capitals stand 0.728 em and start 0.241 em below a line's top; descenders reach 0.242 em under the baseline.
_SIZE_PER_EM, _CAP, _CAP_FROM_TOP, _DESC = 1.211, 0.728, 0.241, 0.242
_WIDTH = 0.88 * of._PLAY_X           # the widest line, outline included, as the plain cut's hook
_MAX_EM, _MAX_EM_TWO, _MIN_EM_ONE = 135, 112, 86
_PITCH = 1.08                        # baseline to baseline: tight
_SUB = 0.5                           # the line under the title: at most half its size
_GAP = 0.42                          # the title's last baseline to the capitals under it, in title ems (clears a "g")
_OUTLINE = 0.07                      # in ems: 6 px on a title, about 3 on the line under it
_SHADOW = 2                          # a soft shadow

_SMALL = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "nor", "of", "on", "or", "per", "the", "to", "vs",
          "via"}
# words whose own spelling is not "First letter, then lower case"; a preset adds its own with `keep_as_written`
_KEEP = ("AI", "API", "B2B", "CEO", "CRM", "DM", "DMs", "FAQ", "GPT", "ROI", "SaaS", "SEO", "SMS", "UK", "US", "USA",
         "ChatGPT", "OpenAI", "iPhone", "LinkedIn", "YouTube", "TikTok", "HubSpot", "eCommerce")


def _kept() -> dict[str, str]:
    """{lower case: as written}: the standard words, then the preset's own, which win."""
    own = [str(w) for w in env.settings().get("keep_as_written") or [] if str(w).strip()]
    return {w.lower(): w for w in (*_KEEP, *own)}


def _word(core: str, inner: bool) -> str:
    keep = _kept().get(core.lower())
    if keep:
        return keep
    parts = []
    for p in core.split("-"):
        if p.isupper() and len(p) > 1:              # written in capitals: a shouted title
            p = p[0] + p[1:].lower()
        parts.append(p[:1].upper() + p[1:] if p else p)
    out = "-".join(parts)
    return out.lower() if inner and core.lower() in _SMALL else out


def title_case(text: str) -> str:
    """Every word capitalised, small words lower inside a line, and a word's own capitals kept ("ChatGPT", "iPhone").
    A word written all in capitals is lowered after its first letter unless it is a known acronym or name."""
    words = str(text or "").split()
    out = []
    for i, w in enumerate(words):
        m = re.match(r"^(\W*)(.*?)(\W*)$", w)
        lead, core, tail = m.groups() if m else ("", w, "")
        inner = 0 < i < len(words) - 1 and not out[-1].endswith((":", "-", "—"))
        out.append(lead + (_word(core, inner) if core else "") + tail)
    return " ".join(out)


def split(hook) -> dict | None:
    """The hook as written (or a {title, sub}) → {title, sub}, both in Title Case, read the way the cutter reads it
    (cutter.split_hook) but keeping its own spelling, which the plain cut writes in capitals."""
    if not hook:
        return None
    if isinstance(hook, dict):
        title, sub = str(hook.get("title") or ""), str(hook.get("sub") or "")
    else:
        raw = str(hook)
        gap = of._HOOK_GAP.search(raw.strip()) if "\n" not in raw else None
        if "\n" in raw:
            title, _, sub = raw.partition("\n")
        elif gap:
            s = raw.strip()
            title, sub = s[:gap.start() + 1], s[gap.end() - 1:]
        else:
            h = of.split_hook(raw)
            title, sub = h["title"], h["sub"]
    title, sub = title_case(" ".join(title.split())), title_case(" ".join(sub.split()))
    return {"title": title, "sub": sub} if title else None


@lru_cache(maxsize=1)
def _font():
    from PIL import ImageFont
    return ImageFont.truetype(str(FONT_FILE), 1000)


def ems(text: str) -> float:
    """How wide `text` is in Inter Bold, in ems (its advances, as libass lays it out)."""
    return _font().getlength(text) / 1000 if text else 0.0


def _fit(width_ems: float) -> float:
    return _WIDTH / (width_ems + 2 * _OUTLINE)


def lines(title: str) -> tuple[list[str], float]:
    """The title on one line if it can be at least _MIN_EM_ONE px to the em, else the two-line split whose longer line
    is shortest; and the em that fills the width, never above the most for that many lines."""
    em = min(_MAX_EM, _fit(ems(title)))
    words = title.split()
    if em >= _MIN_EM_ONE or len(words) < 2:
        return [title], em
    a, b = min(((" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))),
               key=lambda pair: max(ems(pair[0]), ems(pair[1])))
    return [a, b], min(_MAX_EM_TWO, _fit(max(ems(a), ems(b))))


def layout(hook) -> dict:
    """Where everything goes: {lines, em, tops, sub, sub_em, sub_top, bottom, width}. `tops` are the line boxes' tops
    (libass \\an8), `bottom` the lowest ink, outline included, and `width` the widest line's ink."""
    h = split(hook) or {"title": "", "sub": ""}
    title_lines, em = lines(h["title"])
    top = of._HOOK_INK_TOP - _CAP_FROM_TOP * em          # the first line's capitals start inside the 4:5 cover
    tops = [top + k * _PITCH * em for k in range(len(title_lines))]
    base = tops[-1] + (_CAP_FROM_TOP + _CAP) * em
    bottom = base + (_DESC + _OUTLINE) * em
    width = max(ems(x) for x in title_lines) * em + 2 * _OUTLINE * em
    sub, sub_em, sub_top = h["sub"], 0.0, 0.0
    if sub:
        sub_em = min(em * _SUB, _fit(ems(sub)))
        sub_top = base + _GAP * em - _CAP_FROM_TOP * sub_em
        bottom = sub_top + (_CAP_FROM_TOP + _CAP + _DESC + _OUTLINE) * sub_em
        width = max(width, (ems(sub) + 2 * _OUTLINE) * sub_em)
    return {"lines": title_lines, "em": em, "tops": tops, "sub": sub, "sub_em": sub_em, "sub_top": sub_top,
            "bottom": int(round(bottom)), "width": int(round(width))}


def bottom(hook) -> int:
    """The lowest row of the hook's ink, or 0 with no hook: what a shot must cover."""
    return layout(hook)["bottom"] if split(hook) else 0


def width(hook) -> int:
    """The widest line of the hook's ink, or 0 with no hook."""
    return layout(hook)["width"] if split(hook) else 0


def ass(hook, total: float) -> str:
    """The hook for the whole cut, as an .ass file: burn it with fontsdir=FONTS."""
    lay = layout(hook)
    esc, x = fc._ass_escape, of._PLAY_X // 2
    start, end = fc._ts(0.0), fc._ts(total + 1.0)
    size = lay["em"] * _SIZE_PER_EM
    events = [f"Dialogue: 0,{start},{end},Hook,,0,0,0,,{{\\an8\\pos({x},{t:.1f})}}{esc(line)}"
              for line, t in zip(lay["lines"], lay["tops"])]
    if lay["sub"]:
        events.append(f"Dialogue: 0,{start},{end},Hook,,0,0,0,,{{\\an8\\pos({x},{lay['sub_top']:.1f})"
                      f"\\fs{lay['sub_em'] * _SIZE_PER_EM:.1f}\\bord{_OUTLINE * lay['sub_em']:.1f}}}{esc(lay['sub'])}")
    style = (f"Style: Hook,{FONT},{size:.1f},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,"
             f"{_OUTLINE * lay['em']:.1f},{_SHADOW},8,30,30,0,1")
    return "\n".join(of._ass_head(of._PLAY_X, of._PLAY_Y, [style]) + events) + "\n"
