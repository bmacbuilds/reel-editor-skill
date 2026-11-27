"""Reel Editor: cut a talking-head phone video into a finished vertical reel, with the hook on screen, captions on the
spoken words, cards and screens in the top third that land with weight, marks on exact words, camera moves and sounds.

The engine runs wherever Python, FFmpeg and (for the top third) Node run. Nothing leaves the computer it runs on.
`reel-editor --help` lists the commands."""
from pathlib import Path


def _version() -> str:
    """The skill's one version: the VERSION file beside the engine folder."""
    try:
        return (Path(__file__).resolve().parents[2] / "VERSION").read_text(encoding="utf-8").strip() or "0"
    except OSError:
        return "0"


__version__ = _version()
