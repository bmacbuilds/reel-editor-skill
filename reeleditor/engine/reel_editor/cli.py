"""The command line: `reel-editor hear | cut | doctor | setup | check` (bin/reel-editor runs this in its own
environment)."""
from __future__ import annotations

import argparse
import functools
import json
import os
import shutil
import sys
from pathlib import Path

from . import __version__, env

_SHEET_FRAMES = 8


def _file(path: str, what: str) -> Path:
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise env.ReelError(f"the {what} {path} is not a file here")
    return p


def _json(path: str, what: str):
    p = _file(path, what)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        raise env.ReelError(f"the {what} {p.name} is not valid JSON: {e}") from e


def _sheet(reel: Path, seconds: float) -> Path | None:
    """A strip of frames across the reel, to check it at a glance. None when it could not be made: the reel is
    finished either way."""
    frames = max(int(round(seconds * 30)), _SHEET_FRAMES)
    picks = "+".join(f"eq(n,{int((i + 0.5) * frames / _SHEET_FRAMES)})" for i in range(_SHEET_FRAMES))
    sheet = reel.with_suffix(".sheet.jpg")
    rc, _ = env.run(["ffmpeg", "-y", "-v", "error", "-i", str(reel), "-vf",
                     f"select='{picks}',scale=270:480,tile={_SHEET_FRAMES}x1", "-frames:v", "1", "-q:v", "3",
                     str(sheet)], cwd=reel.parent, timeout=300)
    return sheet if rc == 0 and sheet.exists() else None


def _cut(args) -> int:
    from . import cutter
    from .motion import hook as hk
    from .motion import layered, motion
    if args.preset:
        env.configure(path=str(_file(args.preset, "preset")))
    # A person types paths from wherever they are, and the engine runs its tools from other folders: every path is
    # made whole here, once, at the door, and everything is checked before the long work starts.
    clips = [str(_file(c, "video")) for c in args.clip]
    script_text = _file(args.script, "script").read_text(encoding="utf-8")
    plan = _json(args.plan, "plan") if args.plan else None
    if plan is not None and not isinstance(plan, dict):
        raise env.ReelError("the plan must be one JSON object, with shots and camera moves inside it")
    screens = {}
    for s in args.screen:
        name, _, path = s.partition("=") if "=" in s else (Path(s).name, "", s)
        screens[name] = str(_file(path, "screen"))
    styles = env.settings().get("caption_styles") or {}
    if args.caption_style and args.caption_style not in styles:
        raise env.ReelError(f"there is no caption style {args.caption_style!r}; this look has: {', '.join(styles)}")
    out = Path(args.out).expanduser().resolve()
    if out.suffix.lower() != ".mp4":
        raise env.ReelError("--out is the finished reel, so it ends in .mp4")
    out.parent.mkdir(parents=True, exist_ok=True)

    left_out = 0
    if args.without_cards:
        left_out = len((plan or {}).get("shots") or []) or len(screens)
        plan = {k: v for k, v in (plan or {}).items() if k != "shots"}
    elif (plan or {}).get("shots") if plan is not None else screens:
        problem = motion.browser_problem()                  # said now, not after ten minutes of cutting
        if problem:
            raise env.ReelError("this reel has cards or screens in the top third, which are drawn in a browser, and "
                                f"{problem}. Run `reel-editor doctor` to see the fix, or add --without-cards to cut "
                                "it with the hook, captions and camera moves only")

    work = Path(args.work).expanduser().resolve() if args.work else env.home() / "work" / f"{out.stem}-{os.getpid()}"
    try:
        cut = cutter.edit(clips, script_text, screens, out=str(out), caption_style=args.caption_style, plan=plan,
                          layered_render=functools.partial(layered.render, work=work), layered=True,
                          hook=hk.split(args.hook),     # read here, so the hook's own spelling survives
                          script_captions=args.script_captions)
    except BaseException:
        if work.exists():
            print(f"The working files were kept, for a look at what went wrong: {work}", file=sys.stderr)
        raise
    if not args.keep_work:
        shutil.rmtree(work, ignore_errors=True)
    report = cut["report"]
    sheet = _sheet(out, report["cut_seconds"])
    record = out.with_suffix(".report.json")
    record.write_text(json.dumps({"reel": str(out), "master": cut["master"], "sheet": str(sheet) if sheet else None,
                                  "made_with": {"reel_editor": __version__,
                                                "preset": str(Path(args.preset).resolve()) if args.preset else "standard"},
                                  "left_out_with_without_cards": left_out, "report": report}, indent=1),
                      encoding="utf-8")
    print(cutter.report_words(report))
    for line in cutter.colour_words(report):            # a video filmed in HDR: said in a line of its own
        print(line)
    if left_out:
        print(f"Left out, because of --without-cards: {left_out} card{'' if left_out == 1 else 's'} or screen"
              f"{'' if left_out == 1 else 's'}.")
    print(f"Reel:    {out}   (captioned, 1080 by 1920)")
    print(f"Master:  {cut['master']}   (the same cut without captions)")
    if sheet:
        print(f"Frames:  {sheet}   (eight frames across the reel, to check it at a glance)")
    print(f"Report:  {record}")
    if args.keep_work:
        print(f"Working files: {work}")
    return 0


_PAUSE = 1.0        # a pause this long starts a new line in what was heard: often a retake


def heard_text(clips: list[str], hear_fn=None) -> str:
    """What was said in the clips, as text to make the script from: one sentence to a line, a new line after a long
    pause, and a [bracketed note] before each clip saying what it is. Retakes are all there, in order."""
    from . import cutter
    from .motion import camera
    lines = []
    for clip in clips:
        info = cutter.usable(clip)
        w, h = camera.display_size(clip)
        shape = f"{w} by {h}" + (", filmed sideways: it is filled to vertical, which crops its sides" if w > h else "")
        if info.get("hdr"):
            shape += ", filmed in HDR: the cut converts it to standard colour first"
        lines.append(f"[{Path(clip).name}: {info['duration']:.1f} seconds, {shape}]")
        line: list[str] = []
        words = (hear_fn or cutter.hear)(clip)
        for i, word in enumerate(words):
            if line and word["start"] - words[i - 1]["end"] >= _PAUSE:
                lines.append(" ".join(line))
                line = []
            line.append(word["word"])
            if word["word"].rstrip("\"')]").endswith((".", "!", "?")):
                lines.append(" ".join(line))
                line = []
        if line:
            lines.append(" ".join(line))
    return "\n".join(lines) + "\n"


def _hear(args) -> int:
    text = heard_text([str(_file(c, "video")) for c in args.clip])
    if args.out:
        out = Path(args.out).expanduser().resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"Heard: {out}\n")
    print(text, end="")
    return 0


def _check(_args) -> int:
    from .motion import check_page
    return check_page.main()


def _doctor(args) -> int:
    from . import setup
    if args.part:
        part = setup.PARTS[args.part]()
        print(json.dumps(part, indent=1) if args.json else f"{part['part']}: {part['detail']}")
        return 0 if part["ok"] else 1
    report = setup.doctor()
    print(json.dumps(report, indent=1) if args.json else setup.doctor_words(report))
    return 0 if report["ok"] else 1


def _setup(_args) -> int:
    from . import setup
    report = setup.setup(say=lambda line: print("  " + line, flush=True))
    print(setup.doctor_words(report))
    return 0 if report["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    from . import setup as _setup_module
    p = argparse.ArgumentParser(prog="reel-editor", description=f"Reel Editor {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("cut", help="cut a phone video into a finished reel")
    c.add_argument("--clip", action="append", required=True, help="a video, in order (repeat for several)")
    c.add_argument("--script", required=True, help="a text file with what was said")
    c.add_argument("--plan", default=None, help="the edit plan (.json): cards, screens, marks, camera moves, sounds")
    c.add_argument("--hook", default=None, help="the hook: a title, and the line under it after two spaces")
    c.add_argument("--screen", action="append", default=[], metavar="NAME=FILE", help="a picture or take the plan names")
    c.add_argument("--caption-style", default=None, help="a caption style of the look (the Standard look has Serif)")
    c.add_argument("--preset", default=None, help="a preset file (.json) that changes the look's settings")
    c.add_argument("--script-captions", action="store_true",
                   help="inside a line that was found, caption the script's words where a word or two was heard "
                        "differently (use it once the person has read the script against what was heard)")
    c.add_argument("--without-cards", action="store_true",
                   help="leave out the cards and screens in the top third (no browser needed)")
    c.add_argument("--work", default=None, help="where to do the working (default: Reel Editor's own folder)")
    c.add_argument("--keep-work", action="store_true", help="keep the working files after a finished cut")
    c.add_argument("--out", required=True, help="the finished reel (.mp4); its master, frames and report go beside it")
    c.set_defaults(func=_cut)
    h = sub.add_parser("hear", help="write down what was said in a video, to make its script from")
    h.add_argument("--clip", action="append", required=True, help="a video, in order (repeat for several)")
    h.add_argument("--out", default=None, help="a text file to write it to as well")
    h.set_defaults(func=_hear)
    sub.add_parser("check", help="draw the motion page in the browser and check it").set_defaults(func=_check)
    d = sub.add_parser("doctor", help="say what is in place and what can be made here; changes nothing")
    d.add_argument("--json", action="store_true", help="the same report as JSON")
    d.add_argument("--part", choices=sorted(_setup_module.PARTS), default=None, help="check one part only")
    d.set_defaults(func=_doctor)
    sub.add_parser("setup", help="fetch GSAP and the models, then say what can be made here").set_defaults(func=_setup)
    args = p.parse_args(argv)
    try:
        return args.func(args)
    except env.ReelError as e:
        print(f"Reel Editor: {e.message}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Reel Editor: stopped.", file=sys.stderr)
        return 130
    except Exception as e:      # not one of the engine's own refusals: say so plainly, and how to look further
        print(f"Reel Editor hit a problem it did not expect ({type(e).__name__}: {e}). "
              "`reel-editor doctor` says whether everything it needs is in place.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
