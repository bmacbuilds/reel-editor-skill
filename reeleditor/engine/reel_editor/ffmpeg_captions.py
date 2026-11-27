"""The caption renderer: timed caption text burned onto a finished video with FFmpeg and libass.

Captions are timed text over a finished video, which is exactly what subtitle burn-in does: one FFmpeg pass, no
browser, deterministic. The audio stream is COPIED bit for bit (never re-encoded).

Caption styles map onto ASS (libass) natively:
  size/weight/color   → Fontsize / Bold / PrimaryColour
  stroke + stroke_px  → BorderStyle=1 + Outline + OutlineColour
  pill                → BorderStyle=3 (opaque box) + BackColour
  bottom              → Alignment=2 (bottom-center) + MarginV
  uppercase           → applied to the text at generation time
"""
import re
from pathlib import Path

from .env import RetryableError, VendorError, get_logger

from . import captions
from .env import probe as _probe, run as _run, resolve_style

log = get_logger(__name__)

_PLAY_X, _PLAY_Y = 1080, 1920
# The fonts that ship with the engine (fonts/: Instrument Serif for the "Serif" style), found by libass beside the
# system's, so a style naming one renders the same on every computer with nothing installed.
FONTS_DIR = Path(__file__).resolve().parent / "fonts"


def _ass_color(hex_color: str, alpha: float = 0.0) -> str:
    """#RRGGBB (+optional rgba(...)) → ASS &HAABBGGRR (alpha 0=opaque, 255=clear)."""
    m = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([0-9.]+))?\)",
                 hex_color or "")
    if m:
        r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if m.group(4) is not None:
            alpha = 1.0 - float(m.group(4))
    else:
        h = (hex_color or "#FFFFFF").lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        try:
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        except ValueError:
            r = g = b = 255
    a = max(0, min(255, int(round(alpha * 255))))
    return f"&H{a:02X}{b:02X}{g:02X}{r:02X}"


def _ts(seconds: float) -> str:
    """ASS timestamp H:MM:SS.cc."""
    cs = int(round(seconds * 100))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def _ass_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")")


def build_ass(chunks: list[dict], style: dict, *, brand_label: str = "",
              accent_color: str = "#C2F3F4") -> str:
    """The complete ASS document for a reel: one Cap style from the preset, one
    Dialogue per caption chunk (+ the optional brand lower-third, seconds 1-6)."""
    size = int(style.get("size", 58))
    weight = int(style.get("weight", 700))
    color = _ass_color(style.get("color", "#FFFFFF"))
    bottom = str(style.get("bottom", "14%")).rstrip("%")
    try:
        margin_v = int(_PLAY_Y * float(bottom) / 100)
    except ValueError:
        margin_v = int(_PLAY_Y * 0.14)
    pill = style.get("pill")
    if pill:
        border_style, outline, back = 3, 10, _ass_color(pill)
        outline_color = _ass_color(pill)
    else:
        border_style = 1
        outline = int(style.get("stroke_px", 3)) if style.get("stroke") else 2
        outline_color = _ass_color(style.get("stroke") or "#000000")
        # Soft default shadow look ≈ the proven composite (outline 2 + shadow 1)
        back = _ass_color("#000000", alpha=0.5)
    bold = -1 if weight >= 600 else 0
    upper = bool(style.get("uppercase"))

    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {_PLAY_X}",
        f"PlayResY: {_PLAY_Y}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        ("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
         "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
         "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
         "Alignment, MarginL, MarginR, MarginV, Encoding"),
        (f"Style: Cap,{style.get('font', 'Liberation Sans')},{size},{color},"
         f"&H000000FF,{outline_color},{back},{bold},0,0,0,100,100,0,0,"
         f"{border_style},{outline},{1 if not pill else 0},2,54,54,{margin_v},1"),
        (f"Style: Brand,Liberation Sans,42,{_ass_color('#0E1117')},&H000000FF,"
         f"{_ass_color(accent_color)},{_ass_color(accent_color)},-1,0,0,0,100,100,"
         f"0,0,3,12,0,1,64,64,{int(_PLAY_Y * 0.30)},1"),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for c in chunks:
        text = _ass_escape(c["text"].upper() if upper else c["text"])
        start, end = c["start"], c["start"] + c["duration"]
        lines.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Cap,,0,0,0,,{text}")
    if (brand_label or "").strip():
        lines.append(f"Dialogue: 0,{_ts(1.0)},{_ts(6.0)},Brand,,0,0,0,,"
                     f"{_ass_escape(brand_label.strip())}")
    return "\n".join(lines) + "\n"


def render(video: str, script: str, *, dest_path: str,
           job_id: str | None = None, caption_style: str | None = None,
           config: dict | None = None, preset: str = "veryfast", crf: int = 20) -> str:
    """Burn captions onto `video` → dest_path. A file or setting it cannot use raises VendorError; an encode that
    failed or came out wrong raises RetryableError."""
    from .env import settings
    cfg = config or settings()
    src = _probe(video)
    if not (src["has_video"] and src["has_audio"] and src["duration"] > 0):
        raise VendorError("ffmpeg_captions", "input",
                          f"{Path(video).name} is not a video with sound, so it cannot be captioned: {src}")

    anchors = captions.transcribe_word_anchors(video)
    chunks = captions.build_chunks(script, src["duration"], anchors)
    style = resolve_style(caption_style)
    log.info("ffmpeg_captions.style", job_id=job_id, style=style.get("name"),
             chunks=len(chunks))

    work = Path(dest_path).resolve().parent
    work.mkdir(parents=True, exist_ok=True)
    ass_path = work / f"{job_id or 'manual'}.captions.ass"
    ass_path.write_text(build_ass(
        chunks, style, brand_label=cfg.get("brand_label") or "",
        accent_color=cfg.get("accent_color", "#C2F3F4")))

    Path(dest_path).unlink(missing_ok=True)
    # Audio copied bit for bit; video re-encoded once with the captions burned in.
    rc, out = _run(
        ["ffmpeg", "-y", "-v", "error", "-i", video,
         "-vf", f"ass={ass_path.name}:fontsdir={FONTS_DIR}", "-c:v", "libx264", "-preset", preset,
         "-crf", str(crf), "-pix_fmt", "yuv420p", "-c:a", "copy",
         "-movflags", "+faststart", dest_path],
        cwd=work, timeout=max(600.0, src["duration"] * 8 + 120))
    if rc != 0:
        Path(dest_path).unlink(missing_ok=True)
        raise RetryableError(f"FFmpeg could not burn the captions (exit {rc}): {out[-300:]}")

    info = _probe(dest_path)
    if not (info["has_video"] and info["has_audio"]
            and abs(info["duration"] - src["duration"]) <= 2.0
            and info["size"] > 100_000):
        Path(dest_path).unlink(missing_ok=True)
        raise RetryableError(f"the captioned video came out wrong: {info}. Try the cut again")
    log.info("ffmpeg_captions.rendered", job_id=job_id, dest=dest_path,
             duration=info["duration"])
    return dest_path
