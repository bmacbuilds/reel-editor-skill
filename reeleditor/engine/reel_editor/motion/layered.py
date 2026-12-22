"""The layered cut: the plain cut, plus the camera, the motion in the box and the sounds. The captions stay white
serif, burned exactly as the plain cut's caption pass burns them.

The command line calls cutter.edit() with `render` as its `layered_render`; edit() uses it when the plan asks for
the motion look (`layered`, `camera`, or a shot's `move`, `marks`, `sound` or `doc`).

The cut, in layers, each drawn once:
1. the video and voice, trimmed, filled and levelled by the plain cut's own filtergraph (no hook, no shots),
   near-lossless;
2. the camera's moves, re-cut from the recording, laid over their own frames only (camera.py);
3. the hook (hook.py: Title Case, Inter Bold, white with a black outline);
4. the top third, one see-through page captured frame by frame (motion.py, pages/layer.html);
5. the voice with the sounds, summed by samples (sounds.py)
→ the master (no captions, for re-cutting), then the white serif captions burned onto it → the cut.
Graphics are converted once with the BT.709 matrix and the files are tagged bt709, so no layer shifts colour."""
from __future__ import annotations

import json
import math
from pathlib import Path

from .. import cutter as of
from ..env import RetryableError, VendorError, get_logger

from . import camera, motion, sounds
from . import hook as hk

log = get_logger(__name__)
FPS = 30
_TAGS = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]


def resolver(script: dict, word_time: dict[int, float], total: float):
    """`when(value, after=0) -> seconds on the cut`: a number is a time; a phrase is when it is said, the first
    time at or after `after` (a word said twice is marked where the shot is). A phrase the script never says is
    refused in words."""
    have = [of._norm(w) for w in script["words"]]

    def when(value, after: float = 0.0) -> float:
        if isinstance(value, (int, float)):
            return round(min(max(float(value), 0.0), total), 3)
        want = [of._norm(w) for w in str(value).split() if of._norm(w)]
        hits = [i for i in range(len(have) - len(want) + 1) if want and have[i:i + len(want)] == want]
        if not hits:
            raise VendorError("motion", "plan", f"the script never says {value!r}, so nothing can happen there")
        times = [of._at(word_time, i, total) for i in hits]
        later = [t for t in times if t >= after - 0.05]
        return later[0] if later else times[-1]

    return when


def _ffmpeg(cmd: list[str], *, cwd: Path, seconds: float, what: str) -> None:
    rc, out = of._run(cmd, cwd=cwd, timeout=max(900.0, seconds * 40 + 300))
    if rc != 0:
        raise RetryableError(f"FFmpeg could not make the {what} (exit {rc}): {out[-400:]}")


def plate(clips: list[str], segs: list[dict], *, dest: Path, total: float) -> str:
    """The video and voice as the plain cut makes them, with no hook and no shots, near-lossless (CRF 10)."""
    graph = of.build_graph(segs, len(clips), [], hook_file=None)
    cmd = ["ffmpeg", "-y", "-v", "error"]
    for c in clips:
        cmd += ["-i", str(Path(c).resolve())]
    cmd += ["-filter_complex", graph, "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "10", "-pix_fmt", "yuv420p", *_TAGS, "-c:a", "pcm_s16le", "-ar", "48000", str(dest)]
    _ffmpeg(cmd, cwd=dest.parent, seconds=total, what="plate")
    return str(dest)


# ── the top third's pictures ──────────────────────────────────────────────────────────────────────────────────────

def _crop_filter(crop) -> str:
    if not crop:
        return ""
    x, y, cw, ch = crop
    return f"crop=w=iw*{cw:.4f}:h=ih*{ch:.4f}:x=iw*{x:.4f}:y=ih*{y:.4f},"


def source_size(w: dict) -> tuple[int, int]:
    """A picture's or take's size after its crop."""
    sw, sh = camera.display_size(w["path"])
    if not (sw and sh):
        raise VendorError("motion", "input", f"{Path(w['path']).name} can't be read as a picture or a take")
    if w.get("crop"):
        _, _, cw, ch = w["crop"]
        sw, sh = int(sw * cw), int(sh * ch)
    return sw, sh


def pictures(windows: list[dict], box: dict, work: Path) -> tuple[list[dict], dict[int, tuple[int, int]]]:
    """Each take that follows the finger becomes its strip first (cutter.follow_strip); returns the windows to draw
    and each picture's size after its crop."""
    out, sizes = [], {}
    for i, w in enumerate(windows):
        if w.get("kind") == "video" and w.get("follow"):
            strip = of.follow_strip(w["path"], of.focus_points(w["path"], w["follow"]), box, dest=work / f"take{i}.mp4")
            w = {k: v for k, v in w.items() if k not in ("crop", "follow")} | {"path": strip}
        if w.get("kind") in ("image", "video"):
            sizes[i] = source_size(w)
        out.append(w)
    return out, sizes


def draw_assets(data: dict, windows: list[dict], page: Path) -> None:
    """Fill each box's pictures into the page folder: a still fitted crisp, a take's frames, a card and its stages, a
    document's HTML. Everything is drawn at the size it is shown, so the page never scales a picture."""
    by_id = {f"b{i}": w for i, w in enumerate(windows)}
    for b in data["boxes"]:
        w = by_id[b["id"]]
        if b["kind"] == "image":
            b["src"] = f"{b['id']}.png"
            _ffmpeg(["ffmpeg", "-y", "-v", "error", "-i", str(Path(w["path"]).resolve()), "-vf",
                     f"{_crop_filter(w.get('crop'))}scale={b['iw']}:{b['ih']}:flags=lanczos", "-frames:v", "1",
                     b["src"]], cwd=page, seconds=1, what="still")
        elif b["kind"] == "take":
            n = int(math.ceil((w["end"] - w["start"]) * FPS)) + 1
            b["dir"], b["frames"] = b["id"], n
            (page / b["id"]).mkdir(exist_ok=True)
            _ffmpeg(["ffmpeg", "-y", "-v", "error", "-i", str(Path(w["path"]).resolve()), "-vf",
                     f"fps={FPS},trim=start_frame={int(round(float(w.get('src_from') or 0) * FPS))},"
                     f"setpts=PTS-STARTPTS,{_crop_filter(w.get('crop'))}"
                     f"scale={b['iw']}:{b['ih']}:flags=lanczos:in_color_matrix=bt709,format=rgb24",
                     "-frames:v", str(n), f"{b['id']}/f%04d.png"], cwd=page, seconds=n / FPS, what="take")
            got = len(list((page / b["id"]).glob("f*.png")))
            if not got:
                raise VendorError("motion", "input", f"{Path(w['path']).name} gave no frames from {w.get('src_from')}s")
            b["frames"] = got                                     # a take shorter than its window holds its last frame
        elif b["kind"] == "card":
            card = Path(of.card_png(w["text"], w.get("sub") or "", width=b["iw"], height=b["ih"], dest=page / f"{b['id']}.png"))
            stages = [{"at": b["start"], "src": card.name}]
            moving = next((m for m in b["marks"] if m["mark"] in ("type", "count")), None)
            if moving:
                ass = card.with_suffix(".ass").read_text()
                stages = []
                for n, st in enumerate(moving["stages"]):
                    name = f"{b['id']}_s{n:02d}"
                    (page / f"{name}.ass").write_text(motion.stage_ass(ass, st["body"]))
                    _ffmpeg(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x141414:s={b['iw']}x{b['ih']}",
                             "-vf", f"ass={name}.ass:fontsdir={of.FONTS}", "-frames:v", "1", f"{name}.png"],
                            cwd=page, seconds=1, what="card stage")
                    stages.append({"at": st["at"], "src": f"{name}.png"})
                    del st["body"]
            b["stages"] = stages
        elif b["kind"] == "doc":
            texts = [m["text"] for m in b["marks"] if m.get("text")]
            b["html"], b["targets"] = motion.doc_html(w["doc"], texts)


# ── the cut ───────────────────────────────────────────────────────────────────────────────────────────────────────

def caption_ass(master: str, said: str, caption_style: str | None, made: dict | None = None) -> str:
    """The captions for the master, as text: the same words, timing and style the plain cut's caption pass burns.
    `made`, when given, is filled with what the report says of them: how they were timed, how many there are, when
    the last one ends, and their words."""
    from .. import captions as cap, ffmpeg_captions as fc
    from ..env import resolve_style, settings
    cfg = settings()
    seconds = of._probe(master)["duration"]
    chunks, timed_by = cap.timed_chunks(said, master, seconds)
    if made is not None:
        made.update(timed_by=timed_by, count=len(chunks), words=said,
                    last_ends=round(chunks[-1]["start"] + chunks[-1]["duration"], 2) if chunks else 0.0)
    return fc.build_ass(chunks, resolve_style(caption_style), brand_label=cfg.get("brand_label") or "",
                        accent_color=cfg.get("accent_color", "#C2F3F4"))


def render(*, clips: list[str], segs: list[dict], windows: list[dict], hook, box: dict | None, plan: dict,
           script: dict, word_time: dict[int, float], total: float, said: str, out: str, master: str,
           job_id: str | None = None, caption_style: str | None = None, ass_fn=None, face_fn=None,
           work: str | Path | None = None) -> dict:
    """Cut the reel the layered way → `master` (no captions) and `out` (captioned). Returns the report's
    `layered` part: the camera's moves, the boxes and marks, and the sounds, as made. The layers are drawn in `work`
    (by default a `.layers` folder beside the master).
    `ass_fn(master, said, style) -> ass` and `face_fn(work) -> track` are seams for tests."""
    work = Path(work).resolve() if work else Path(master).resolve().with_suffix(".layers")
    work.mkdir(parents=True, exist_ok=True)
    when = resolver(script, word_time, total)
    b = of._box(box)
    hook = hk.split(hook)
    q = of._quality()

    base = plate(clips, segs, dest=work / "plate.mkv", total=total)

    # the camera
    size = camera.work_size(clips)
    try:
        moves = camera.plan_moves(plan.get("camera") or [], lambda v: when(v), total, work_width=size[0])
    except camera.CameraError as e:
        raise VendorError("motion", "plan", str(e)) from e
    made = []
    if moves:
        track = (face_fn or (lambda s: camera.measure_face(
            clips, segs, s, model=camera.yunet_model(camera.cache_dir()))))(size)
        made = camera.render_moves(clips, segs, moves, track, size, dest_dir=work)

    # the top third
    data, n0 = None, 0
    if windows:
        page = work / "page"
        motion.prepare(page)
        (page / "fonts" / "Oswald-SemiBold.ttf").write_bytes((Path(of.FONTS) / "Oswald-SemiBold.ttf").read_bytes())
        drawn, sizes = pictures(windows, b, work)
        cover = hk.bottom(hook) + 14 if hook else 0
        cover_width = (hk.width(hook) + 61) // 2 * 2 if hook else 0
        try:
            data = motion.plan_boxes(drawn, when=when, total=total, box=b, cover=cover, cover_width=cover_width,
                                     sizes=sizes)
            draw_assets(data, drawn, page)
        except motion.MotionError as e:
            raise VendorError("motion", "plan", str(e)) from e
        motion.write_data(page, data)
        n0, n1 = motion.span(data["boxes"], total)
        frames = work / "frames"
        if frames.exists():
            for f in frames.glob("f*.png"):
                f.unlink()
        motion.capture(page, frames, n0, n1, motion.clip_height(data["boxes"]))

    # the sounds
    cues = list((data or {}).get("cues") or [])
    placed = sounds.track(cues, total, work / "sounds.wav") if cues else []

    # the master: plate, camera, hook, top third, voice and sounds
    hook_name = None
    if hook:
        (work / "hook.ass").write_text(hk.ass(hook, total))
        hook_name = "hook.ass"
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", base]
    parts, v, k = [], "[0:v]", 1
    for j, m in enumerate(x for x in made if x["path"]):
        cmd += ["-i", m["path"]]
        parts.append(f"[{k}:v]setpts=PTS-STARTPTS+{m['fa']}/{FPS}/TB[mv{j}]")
        parts.append(f"{v}[mv{j}]overlay=0:0:eof_action=pass[c{j}]")
        v, k = f"[c{j}]", k + 1
    if hook_name:
        parts.append(f"{v}ass={hook_name}:fontsdir={hk.FONTS}[vh]")
        v = "[vh]"
    if data:
        cmd += ["-framerate", str(FPS), "-start_number", "0", "-i", str(work / "frames" / "f%05d.png")]
        parts.append(f"[{k}:v]setpts=PTS-STARTPTS+{n0}/{FPS}/TB,"
                     "scale=out_color_matrix=bt709:out_range=tv,format=yuva420p[ly]")
        parts.append(f"{v}[ly]overlay=0:0:format=yuv420:eof_action=pass[vl]")
        v, k = "[vl]", k + 1
    parts.append(f"{v}format=yuv420p[vout]")
    samples = int(round(total * sounds.SR))
    if placed:
        cmd += ["-i", str(work / "sounds.wav")]
        parts.append(sounds.mix_filter("0:a", f"{k}:a", samples))
    else:
        parts.append(f"[0:a]asetpts=N/SR/TB,atrim=end_sample={samples}[aout]")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264",
            "-preset", q["preset"], "-crf", str(q["crf"] - 1), "-pix_fmt", "yuv420p", *_TAGS,
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(Path(master).resolve())]
    Path(master).unlink(missing_ok=True)
    _ffmpeg(cmd, cwd=work, seconds=total, what="master")

    # the captions, white serif, burned as the plain cut's caption pass burns them (white is the same in either matrix)
    captioned: dict = {}
    (work / "captions.ass").write_text(ass_fn(master, said, caption_style) if ass_fn
                                       else caption_ass(master, said, caption_style, captioned))
    Path(out).unlink(missing_ok=True)
    _ffmpeg(["ffmpeg", "-y", "-v", "error", "-i", str(Path(master).resolve()), "-vf",
             f"ass=captions.ass:fontsdir={of.FONTS},format=yuv420p", "-c:v", "libx264", "-preset", q["preset"],
             "-crf", str(q["crf"]), "-pix_fmt", "yuv420p", *_TAGS, "-c:a", "copy", "-movflags", "+faststart",
             str(Path(out).resolve())], cwd=work, seconds=total, what="captions")
    for path in (master, out):
        info = of._probe(path)
        if not (info["has_video"] and info["has_audio"] and abs(info["duration"] - total) <= 1.0):
            raise RetryableError(f"the cut came out wrong: {Path(path).name} {info} (expected {total:.1f} seconds). "
                                 f"Try the cut again")
    report = {
        "camera": [{"move": m["kind"], "start": m["start"], "end": m["end"], "zoom": m["zoom"],
                    "made": bool(m["path"]), **({"lowered_to_limit": True} if m["clamped"] else {})} for m in made],
        "boxes": [{"kind": x["kind"], "start": x["start"], "end": x["end"],
                   "marks": [{"mark": m["mark"], "at": m["at"]} for m in x["marks"]]} for x in (data or {}).get("boxes", [])],
        "sounds": placed,
        **({"captions": captioned} if captioned else {}),
    }
    (work / "layered.json").write_text(json.dumps(report, indent=1))
    log.info("motion.cut", job_id=job_id, moves=len(made), boxes=len(report["boxes"]), sounds=len(placed))
    return report
