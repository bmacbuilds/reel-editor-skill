"""What a cut asks of FFmpeg, checked with nothing but Python's standard library.

Setup runs this file on its own, before it downloads anything, so a computer whose FFmpeg cannot make a reel is told
so first, with the one line that fixes it. The engine's doctor uses the same lists and the same line.

On a Mac, Homebrew's `ffmpeg` has been built without libass since January 2026, and libass draws the hook and the
captions. Homebrew's `ffmpeg-full` has it, and Homebrew keeps it off the PATH (it is keg-only), so the runner puts its
folder first when it is there.

    python3 ffmpeg_needs.py     prints what this FFmpeg lacks and how to fix it; exit 1 when it lacks anything
"""
import platform
import shutil
import subprocess
import sys

# What a cut asks of FFmpeg, by the name FFmpeg lists it under, and what each is for.
FFMPEG_ENCODERS = {"libx264": "the picture", "aac": "the sound"}
FFMPEG_FILTERS = {"ass": "the hook and captions", "loudnorm": "the voice's level", "silencedetect": "finding the pauses",
                  "ebur128": "levelling the sounds", "overlay": "the top third", "amix": "mixing the sounds",
                  "sendcmd": "a take that follows the finger"}


def fix(system: str | None = None, installed: bool = False) -> str:
    """The one line that adds an FFmpeg with everything a cut uses, for this kind of computer. `installed`: an FFmpeg
    without it is already there."""
    if (system or platform.system()) == "Darwin":
        if installed:   # ffmpeg-full updates libraries Homebrew's own ffmpeg shares, which then breaks until upgraded
            return ("HOMEBREW_NO_AUTOREMOVE=1 brew install ffmpeg-full && HOMEBREW_NO_AUTOREMOVE=1 brew upgrade ffmpeg "
                    "(Homebrew's ffmpeg leaves out libass, which draws "
                    "the hook and captions; ffmpeg-full has it, and Reel Editor finds it where Homebrew puts it. Installing "
                    "it updates libraries your ffmpeg shares, so your ffmpeg is upgraded too, and HOMEBREW_NO_AUTOREMOVE=1 keeps "
                    "Homebrew's cleanup from removing tools it installed for others, such as Node)")
        return ("HOMEBREW_NO_AUTOREMOVE=1 brew install ffmpeg-full (Homebrew's ffmpeg leaves out libass, which draws the "
                "hook and captions; ffmpeg-full has it, and Reel Editor finds it where Homebrew puts it. HOMEBREW_NO_AUTOREMOVE=1 "
                "keeps Homebrew's cleanup from removing tools it installed for others, such as Node)")
    return "sudo apt-get install -y ffmpeg (or your system's own ffmpeg package)"


def listed(flag: str) -> set[str]:
    """The names FFmpeg lists under -encoders or -filters (the second word of each line)."""
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", flag], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return set()
    return {parts[1] for parts in (line.split() for line in out.splitlines()) if len(parts) > 2}


def lacking(listed=listed) -> list[str] | None:
    """What this FFmpeg lacks, each as "name (what it is for)"; None when FFmpeg or FFprobe is not installed."""
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return None
    encoders, filters = listed("-encoders"), listed("-filters")
    return ([f"{name} ({what})" for name, what in FFMPEG_ENCODERS.items() if name not in encoders]
            + [f"{name} ({what})" for name, what in FFMPEG_FILTERS.items() if name not in filters])


def main() -> int:
    lacks = lacking()
    if lacks is None:
        print("  FFmpeg: " + fix())
        return 1
    if lacks:
        print("  FFmpeg, as this one was built without " + ", ".join(lacks) + ": " + fix(installed=True))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
