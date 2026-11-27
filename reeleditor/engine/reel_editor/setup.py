"""Setup, and the doctor.

Setup fetches what the engine needs and does not ship with it, each pinned and checked, into Reel Editor's own folder
(env.home()):

- GSAP 3.15.1, from its own npm package, under its own licence: gsap.min.js and SplitText.min.js, each checked
  against its SHA-256 before use;
- the YuNet face model (OpenCV Zoo, MIT), checked against its SHA-256 (motion/camera.py);
- both speech models (faster-whisper's base.en and tiny.en), each at one fixed revision (captions.py).

`doctor()` says what is in place and what can be made on this computer. It downloads nothing and changes nothing."""
from __future__ import annotations

import hashlib
import io
import shutil
import subprocess
import tarfile
import urllib.request
from pathlib import Path

from . import __version__, captions, env, ffmpeg_needs

GSAP_VERSION = "3.15.1"
GSAP_TARBALL = f"https://registry.npmjs.org/gsap/-/gsap-{GSAP_VERSION}.tgz"
GSAP_FILES = {   # dist/ files the motion page loads, with their SHA-256
    "gsap.min.js": "3d1bea374ab1b703cc5c4105358eec63c4465efdc573931dc116e34a0a190c1b",
    "SplitText.min.js": "7b299a6b26b36fd5ce1c0712f31d6d25f98f9a9860778c2d3a78ce8f880f2edf",
}
# What a cut asks of FFmpeg lives in ffmpeg_needs.py, which setup also runs on its own before it downloads anything.
FFMPEG_ENCODERS, FFMPEG_FILTERS = ffmpeg_needs.FFMPEG_ENCODERS, ffmpeg_needs.FFMPEG_FILTERS
PACKAGES = {"numpy": "numpy", "cv2": "OpenCV", "PIL": "Pillow", "faster_whisper": "faster-whisper"}
FONT_FILES = ("InstrumentSerif-Regular.ttf", "Oswald-SemiBold.ttf", "Inter-Bold.otf")
RUN_SETUP = "run `reel-editor setup`"


class SetupError(env.ReelError):
    """Setup could not finish; the message names what is missing and the fix."""


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def gsap_dir() -> Path:
    return env.home() / f"gsap-{GSAP_VERSION}"


def gsap_files() -> dict[str, Path]:
    """The GSAP files the motion page needs, checked. Refuses, naming the fix, when setup has not fetched them."""
    d = gsap_dir()
    out = {}
    for name, want in GSAP_FILES.items():
        f = d / name
        if not f.exists() or _sha(f) != want:
            raise SetupError(f"GSAP {GSAP_VERSION}, which draws the top third, is not set up ({name} is missing or "
                             f"changed): {RUN_SETUP}")
        out[name] = f
    return out


def fetch_gsap() -> Path:
    """Fetch GSAP's npm package once, keep only the files the page loads, and check each one."""
    d = gsap_dir()
    try:
        gsap_files()
        return d
    except SetupError:
        pass
    try:
        with urllib.request.urlopen(GSAP_TARBALL, timeout=120) as r:
            blob = r.read()
    except OSError as e:
        raise SetupError(f"GSAP could not be fetched from registry.npmjs.org ({e}). This computer needs to reach "
                         f"that host once, during setup") from e
    d.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        for name, want in GSAP_FILES.items():
            member = tar.getmember(f"package/dist/{name}")
            data = tar.extractfile(member).read()
            if hashlib.sha256(data).hexdigest() != want:
                raise SetupError(f"GSAP's {name} from npm does not match its pinned fingerprint, so it was not used")
            (d / name).write_bytes(data)
        lic = next((m for m in tar.getmembers() if m.name.lower() in ("package/license.md", "package/license")), None)
        if lic is not None:
            (d / "LICENSE.md").write_bytes(tar.extractfile(lic).read())
    return d


def fetch_face_model() -> str:
    from .motion import camera
    return camera.yunet_model(camera.cache_dir())


def fetch_speech_models() -> list[str]:
    """Both speech models, each at its fixed revision, into Reel Editor's own folder."""
    return [captions.speech_model_path(name, fetch=True) and name for name in captions.SPEECH_MODELS]


# ── the doctor ───────────────────────────────────────────────────────────────────────────────────────────────────

def _listed(flag: str) -> set[str]:
    """The names FFmpeg lists under -encoders or -filters (the second word of each line)."""
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", flag], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return set()
    return {parts[1] for parts in (line.split() for line in out.splitlines()) if len(parts) > 2}


def _part(part: str, ok: bool, detail: str, *, fix: str = "", cards: bool = False) -> dict:
    return {"part": part, "ok": bool(ok), "detail": detail, "fix": "" if ok else fix,
            "needed_for": "cards and screens in the top third" if cards else "every cut"}


def doctor_ffmpeg() -> dict:
    add = ffmpeg_needs.fix()
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return _part("FFmpeg", False, "FFmpeg is not installed", fix=add)
    encoders, filters = _listed("-encoders"), _listed("-filters")
    lacks = [f"{name} ({what})" for name, what in FFMPEG_ENCODERS.items() if name not in encoders]
    lacks += [f"{name} ({what})" for name, what in FFMPEG_FILTERS.items() if name not in filters]
    if lacks:
        return _part("FFmpeg", False, "this FFmpeg was built without " + ", ".join(lacks),
                     fix=ffmpeg_needs.fix(installed=True))
    return _part("FFmpeg", True, "with everything a cut uses")


def doctor_packages() -> dict:
    missing = []
    for module, name in PACKAGES.items():
        try:
            __import__(module)
        except Exception:
            missing.append(name)
    return _part("Python packages", not missing,
                 "missing " + ", ".join(missing) if missing else ", ".join(PACKAGES.values()), fix=RUN_SETUP)


def doctor_speech() -> dict:
    missing = []
    for name in captions.SPEECH_MODELS:
        try:
            captions.speech_model_path(name)
        except captions.SpeechError:
            missing.append(name)
    return _part("Speech models", not missing,
                 "missing " + ", ".join(missing) if missing else ", ".join(captions.SPEECH_MODELS) + " (English)",
                 fix=RUN_SETUP)


def doctor_face() -> dict:
    from .motion import camera
    path = camera.cache_dir() / "face_detection_yunet_2023mar.onnx"
    ok = path.exists() and _sha(path) == camera.YUNET_SHA256
    return _part("Face model", ok, "for the camera moves" if ok else "the model the camera moves use is missing",
                 fix=RUN_SETUP)


def doctor_fonts() -> dict:
    missing = [f for f in FONT_FILES if not (env.FONTS / f).exists()]
    return _part("Fonts", not missing, "missing " + ", ".join(missing) if missing else "Inter, Instrument Serif, Oswald",
                 fix="install the skill again: its fonts ship with it")


def doctor_gsap() -> dict:
    try:
        gsap_files()
        return _part("GSAP", True, GSAP_VERSION, cards=True)
    except SetupError:
        return _part("GSAP", False, f"GSAP {GSAP_VERSION} is not fetched yet", fix=RUN_SETUP, cards=True)


def doctor_browser() -> dict:
    from .motion import motion
    problem = motion.browser_problem()
    fix = ("install Node 18 or newer (Mac: brew install node; Linux: sudo apt-get install -y nodejs npm), then "
           + RUN_SETUP) if problem.startswith("Node") else RUN_SETUP
    return _part("Browser", not problem, problem or "Node, Playwright and Chromium start", fix=fix, cards=True)


PARTS = {"ffmpeg": doctor_ffmpeg, "packages": doctor_packages, "speech": doctor_speech, "face": doctor_face,
         "fonts": doctor_fonts, "gsap": doctor_gsap, "browser": doctor_browser}
CAN = {
    "full": "finished reels with the hook, captions, camera moves, sounds, and cards and screens in the top third.",
    "without-cards": "finished reels with the hook, captions and camera moves (cut with --without-cards). Cards and "
                     "screens in the top third need the part marked missing.",
    "not-ready": "nothing yet: the parts marked missing come first.",
}


def doctor() -> dict:
    """What is in place, checked without downloading, and what can be made here: `level` is "full", "without-cards"
    (everything but the browser side) or "not-ready"."""
    parts = [check() for check in PARTS.values()]
    core = all(p["ok"] for p in parts if p["needed_for"] == "every cut")
    level = "not-ready" if not core else "full" if all(p["ok"] for p in parts) else "without-cards"
    return {"reel_editor": __version__, "home": str(env.home()), "level": level, "ok": core, "can": CAN[level],
            "parts": parts}


def doctor_words(report: dict) -> str:
    """The doctor's report as a person reads it."""
    lines = [f"Reel Editor {report['reel_editor']} on this computer", ""]
    for p in report["parts"]:
        lines.append(f"  {'ready  ' if p['ok'] else 'missing'}  {p['part']}: {p['detail']}")
        if p["fix"]:
            lines.append(f"           To fix: {p['fix']}")
    lines += ["", "It can make: " + report["can"]]
    return "\n".join(lines)


def setup(say=print) -> dict:
    """Fetch what is missing (GSAP, the face model, both speech models), then report as doctor() does."""
    say(f"GSAP {GSAP_VERSION}, which draws the top third")
    fetch_gsap()
    say("The face model, for the camera moves")
    fetch_face_model()
    say("The speech models (about 220 MB the first time)")
    fetch_speech_models()
    return doctor()
