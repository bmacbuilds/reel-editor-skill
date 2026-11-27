"""What the engine takes from where it runs: its settings, its errors, its log, and the two ways it runs a tool.

Nothing here reaches outside this package, so the same engine runs on a person's own computer and on a cloud one.

THE LOOK IS A SET OF SETTINGS. `DEFAULTS` is the Standard look: a Title Case hook, white serif captions under the
chin, shots in a box in the top third, and one mark colour for highlights, ticks and stamps. A preset file changes any
of them (`configure`); `presets/standard.json` beside the skill states the same values as a file to copy and edit."""
from __future__ import annotations

import copy
import json
import logging
import os
import re
import subprocess
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
FONTS = PACKAGE / "fonts"

# The Standard look, and the settings a cut runs with.
DEFAULTS: dict = {
    "whisper_model": "base.en",          # the speech model that hears the takes (captions are timed with tiny.en)
    "caption_style": "Serif",
    "encode": {"preset": "slow", "crf": 17},
    "screen_box": {"width": 1040, "height": 620, "top": 30, "edge": 6},
    "brand_label": "",                   # a small label over the captions, when a brand wants one
    "accent_color": "#C2F3F4",           # the brand label's own colour
    "mark_color": "#2563EB",             # highlights, ticks and stamps in the top third
    "keep_as_written": [],               # names the hook keeps exactly as spelled here ("YourBrand")
    "default_caption_style": "Serif",
    "caption_styles": {
        "Serif": {"font": "Instrument Serif", "size": 110, "weight": 400, "color": "#FFFFFF", "stroke": "#000000",
                  "stroke_px": 3, "bottom": "23%"},
    },
}
_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")

_settings: dict = copy.deepcopy(DEFAULTS)


def settings() -> dict:
    """The settings in force: the Standard look, with any preset applied."""
    return _settings


def configure(overrides: dict | None = None, *, path: str | os.PathLike | None = None) -> dict:
    """Apply a preset (a dict, or a JSON file): one level of dicts is merged, anything else replaced. A name this
    version does not have, or a colour that is not #RRGGBB, is refused in words, so a typo never changes nothing
    silently."""
    global _settings
    data = dict(overrides or {})
    if path:
        try:
            read = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise ReelError(f"the preset {Path(path).name} could not be read as JSON: {e}") from e
        if not isinstance(read, dict):
            raise ReelError(f"the preset {Path(path).name} must be one JSON object of settings")
        data.update(read)
    unknown = sorted(k for k in data if k not in DEFAULTS and not k.startswith("_"))
    if unknown:
        raise ReelError(f"the preset names {', '.join(unknown)}, which this version does not have. "
                        f"It has: {', '.join(sorted(DEFAULTS))}")
    for key in ("mark_color", "accent_color"):
        if key in data and not _COLOR.fullmatch(str(data[key])):
            raise ReelError(f"the preset's {key} is {data[key]!r}: a colour is written #RRGGBB, like #2563EB")
    merged = copy.deepcopy(DEFAULTS)
    for k, v in data.items():
        if k.startswith("_"):                              # a note to the reader, like "_about"
            continue
        merged[k] = {**merged[k], **v} if isinstance(v, dict) and isinstance(merged.get(k), dict) else v
    _settings = merged
    return _settings


def home() -> Path:
    """Reel Editor's own folder, where setup keeps everything it adds (its Python environment, the models, GSAP, the
    browser) and where a cut does its working: REEL_EDITOR_HOME, else ~/.cache/reel-editor."""
    return Path(os.environ.get("REEL_EDITOR_HOME") or Path.home() / ".cache" / "reel-editor")


# ── errors ────────────────────────────────────────────────────────────────────────────────────────────────────

class ReelError(Exception):
    """Every error the engine raises on purpose. `message` is the sentence a person reads."""

    @property
    def message(self) -> str:
        return str(self)


class RetryableError(ReelError):
    """A failure that may pass if tried again (a render that timed out, a file not written yet)."""


class VendorError(ReelError):
    """A failure that will not pass by itself (a plan the engine cannot follow, a file it cannot use), in words.
    `vendor` and `status` say which part refused and why, for the log; `message` is the sentence a person reads."""

    def __init__(self, vendor: str, status: int | str, message: str):
        super().__init__(f"{vendor} {status}: {message}")
        self.vendor, self.status, self._message = vendor, status, message

    @property
    def message(self) -> str:
        return self._message


# ── the logger: get_logger(__name__).info("event", key=value) ─────────────────────────────────────────────────

class _Logger:
    def __init__(self, name: str):
        self._log = logging.getLogger(name)

    def _emit(self, level: int, event: str, fields: dict) -> None:
        if self._log.isEnabledFor(level):
            self._log.log(level, json.dumps({"msg": event, **fields}, default=str))

    def debug(self, event: str, **fields) -> None:
        self._emit(logging.DEBUG, event, fields)

    def info(self, event: str, **fields) -> None:
        self._emit(logging.INFO, event, fields)

    def warning(self, event: str, **fields) -> None:
        self._emit(logging.WARNING, event, fields)

    def error(self, event: str, **fields) -> None:
        self._emit(logging.ERROR, event, fields)


def get_logger(name: str) -> _Logger:
    return _Logger(name)


log = get_logger(__name__)


# ── running tools ─────────────────────────────────────────────────────────────────────────────────────────────

def run(cmd: list[str], *, cwd: Path, timeout: float) -> tuple[int, str]:
    """Run a command and return (exit code, the FULL output). Never truncated here: ffprobe's JSON puts "streams" at
    the head of about 4 KB, and a truncated reading once called every valid video empty. Truncate where it is logged."""
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout, env=None)
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except subprocess.TimeoutExpired:
        return -1, f"timeout after {timeout}s"
    except OSError as e:   # the program is not installed, or cannot be started: said, never a crash
        return -1, f"{cmd[0]} could not be run ({e.strerror or e}): run `reel-editor doctor`"


def probe(path: str) -> dict:
    """ffprobe a media file: {duration, has_video, has_audio, size}. The path is made absolute first: ffprobe runs
    from the file's own folder, where a path written from somewhere else names nothing."""
    p = Path(path).resolve()
    if not p.exists():
        return {"duration": 0.0, "has_video": False, "has_audio": False, "size": 0}
    rc, out = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(p)],
                  cwd=p.parent, timeout=30)
    if rc != 0:
        log.warning("probe.rc", path=str(p), rc=rc, tail=out[-200:])
        return {"duration": 0.0, "has_video": False, "has_audio": False, "size": p.stat().st_size}
    try:
        data = json.loads(out[out.index("{"):out.rindex("}") + 1])      # the outermost object, whatever is around it
    except (ValueError, json.JSONDecodeError) as e:
        log.error("probe.parse_failed", path=str(p), error=str(e), out_len=len(out))
        return {"duration": 0.0, "has_video": False, "has_audio": False, "size": p.stat().st_size}
    streams = data.get("streams", [])
    return {
        "duration": float(data.get("format", {}).get("duration", 0.0) or 0.0),
        "has_video": any(s.get("codec_type") == "video" for s in streams),
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
        "size": p.stat().st_size,
    }


def resolve_style(name: str | None) -> dict:
    """A caption style by name from the settings' caption_styles. An unknown or empty name falls back to the default
    style, then to libass's own plain look, so a style a preset left out never fails a render."""
    cfg = settings()
    styles = cfg.get("caption_styles") or {}
    chosen = (name or "").strip() or cfg.get("default_caption_style") or ""
    style = dict(styles.get(chosen) or styles.get(cfg.get("default_caption_style") or "") or {})
    style.setdefault("name", chosen or "Plain")
    return style
