"""The camera: the video moves on the speaker's words.

Two halves. The PLANNING is pure and tested offline: a plan's `camera` moves become a zoom and an anchor for every
frame, inside the limits (nothing while the hook reads, about one move in 8 seconds, a zoom that keeps the face
sharp). The PASSES need OpenCV and run only when a plan moves the camera: the face is measured once per cut with
YuNet, and each move's frames are re-cut from the original recording with a sub-pixel crop. FFmpeg's own zoom rounds
to whole pixels, which makes a slow creep shiver; every held frame stays the plain cut's frame, untouched.

Colour: decoded with the BT.709 matrix and encoded with it, tagged, so a move's frames match the frames around it."""
from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import urllib.request
from pathlib import Path

from ..env import ReelError

FPS = 30
OUT_W, OUT_H = 1080, 1920
ZOOM = {"reframe": 1.08, "snap": 1.22, "creep": 1.12, "push": 1.15, "pullback": 1.15}   # each move's default zoom
HOLD = {"reframe": 2.0, "snap": 2.0, "creep": 4.0, "push": 3.0, "pullback": 3.0}        # its length without `until`
FIRST_FREE = 2.0          # no move while the hook reads
MIN_GAP = 7.0             # a move starts at least this long after the last one did: about one move in 8 seconds
MAX_ZOOM_4K, MAX_ZOOM_HD = 1.25, 1.12      # past these the face goes soft
PUSH_S, PULL_S = 0.6, 1.2                  # a push eases in over 0.6 s; a pull-back eases out over 1.2 s
FACE_NEAR = 15                             # a move needs a face found within this many frames of its start

# The same file from two places, each at one fixed commit, never a moving branch. The first is on the host the speech
# models already come from, so a cloud computer needs one host fewer. The fingerprint below decides, whichever answers.
YUNET_URLS = (
    "https://huggingface.co/opencv/face_detection_yunet/resolve/3cc26e7f1014a5ee5d74a42acee58bafc9d0a310/"
    "face_detection_yunet_2023mar.onnx",
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/48b10fa505aeb51fbd127fc60a5c660040e823b7/"
    "models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
)
YUNET_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"


class CameraError(ReelError, ValueError):
    """A camera move that cannot be made, said in words the plan's author can act on."""


def frame_of(t: float) -> int:
    """The first frame at or after moment `t`: a move starts on the frame that shows its word."""
    return int(math.ceil(t * FPS - 1e-6))


def max_zoom(work_width: int) -> float:
    return MAX_ZOOM_4K if work_width >= 2160 else MAX_ZOOM_HD


def plan_moves(camera: list[dict], when, total: float, *, work_width: int) -> list[dict]:
    """The plan's moves, timed and checked: [{kind, start, end, zoom, fa, fb, clamped}], in time order.
    `when(value) -> seconds` resolves an `at`/`until` phrase. A zoom past the recording's limit is lowered to it
    (and says so); a move in the first 2 seconds, or too soon after another, is refused."""
    out, top = [], max_zoom(work_width)
    for m in camera or []:
        kind = str(m.get("move") or "").lower()
        if kind == "hold":
            continue
        if kind not in ZOOM:
            raise CameraError(f"the camera has no move called {kind!r}; it knows {', '.join(ZOOM)} and hold")
        start = float(when(m.get("at", 0)))
        end = float(when(m["until"])) if m.get("until") is not None else start + HOLD[kind]
        end = min(end, total)
        if start < FIRST_FREE:
            raise CameraError(f"the {kind} at {m.get('at')!r} starts at {start:.2f}s: nothing moves in the first "
                              f"{FIRST_FREE:g} seconds, while the hook reads")
        if end - start < 0.2:
            raise CameraError(f"the {kind} at {m.get('at')!r} ends before it starts")
        want = float(m.get("zoom") or ZOOM[kind])
        zoom = min(max(want, 1.0), top)
        out.append({"kind": kind, "start": round(start, 3), "end": round(end, 3), "zoom": round(zoom, 4),
                    "fa": frame_of(start), "fb": frame_of(end), "clamped": zoom < want})
    out.sort(key=lambda x: x["start"])
    for a, b in zip(out, out[1:]):
        if b["start"] < a["end"]:
            raise CameraError(f"the {b['kind']} at {b['start']:.2f}s starts before the {a['kind']} ends ({a['end']:.2f}s)")
        if b["start"] - a["start"] < MIN_GAP:
            raise CameraError(f"the {b['kind']} at {b['start']:.2f}s is {b['start'] - a['start']:.1f}s after the "
                              f"{a['kind']}: one move in about 8 seconds (at least {MIN_GAP:g}s apart)")
    return out


def _ease(p: float) -> float:
    return p * p * (3 - 2 * p)


def zoom_of(move: dict, n: int) -> float:
    """The zoom of `move` on frame `n` (1.0 outside it). Reframe and snap are instant and hold; a creep rises
    steadily; a push eases in, then holds; a pull-back starts close and eases back out to the full frame."""
    fa, fb, z = move["fa"], move["fb"], move["zoom"]
    if not fa <= n < fb:
        return 1.0
    if move["kind"] in ("reframe", "snap"):
        return z
    if move["kind"] == "creep":
        p = (n - fa) / max(1, fb - fa)
        return 1 + (z - 1) * (_ease(p) * 0.25 + p * 0.75)          # steady, a touch eased at the start only
    if move["kind"] == "push":
        return 1 + (z - 1) * _ease(min(1.0, (n - fa) / (PUSH_S * FPS)))
    return 1 + (z - 1) * (1 - _ease(min(1.0, (n - fa) / (PULL_S * FPS))))    # pullback


def crop_for(zoom: float, anchor: tuple[float, float], work: tuple[int, int]) -> tuple[float, float, float, float]:
    """The crop (left, top, width, height) in the work frame that zooms about the face: the face keeps its place on
    screen and grows, and the crop never leaves the frame."""
    ww, wh = work
    ax, ay = min(max(anchor[0], 0.0), ww), min(max(anchor[1], 0.0), wh)
    w, h = ww / zoom, wh / zoom
    return ax - (ax / ww) * w, ay - (ay / wh) * h, w, h


# ── the face ─────────────────────────────────────────────────────────────────────────────────────────────────────

def smooth(values: list[float], med: int = 15, mean: int = 9) -> list[float]:
    """A running median over half a second, then a short mean, so the camera never chases a jitter."""
    n = len(values)
    if not n:
        return []
    m = []
    for i in range(n):
        window = sorted(values[max(0, i - med // 2): i + med // 2 + 1])
        m.append(window[len(window) // 2])
    half = mean // 2
    padded = [m[0]] * half + m + [m[-1]] * half
    return [sum(padded[i:i + mean]) / mean for i in range(n)]


def face_track(found: dict[int, tuple[float, float, float]], frames: int) -> dict:
    """Detections on some frames ({frame: (cx, cy, width)}, work-frame pixels) → a smoothed position on every frame,
    and which frames had a detection near them. No detection at all → an empty track (the camera holds)."""
    idx = sorted(found)
    if not idx:
        return {"frames": frames, "found": 0, "cx": [], "cy": [], "fw": [], "near": [False] * frames}

    def interp(k: int) -> list[float]:
        out, j = [], 0
        for n in range(frames):
            while j + 1 < len(idx) and idx[j + 1] <= n:
                j += 1
            a = idx[j]
            if n <= idx[0]:
                out.append(found[idx[0]][k])
            elif j + 1 < len(idx):
                b = idx[j + 1]
                out.append(found[a][k] + (found[b][k] - found[a][k]) * (n - a) / (b - a))
            else:
                out.append(found[idx[-1]][k])
        return out

    near, j = [], 0
    for n in range(frames):
        while j + 1 < len(idx) and abs(idx[j + 1] - n) <= abs(idx[j] - n):
            j += 1
        near.append(abs(idx[j] - n) <= FACE_NEAR)
    return {"frames": frames, "found": len(idx), "cx": smooth(interp(0)), "cy": smooth(interp(1)),
            "fw": smooth(interp(2)), "near": near}


def anchor(track: dict, n: int) -> tuple[float, float] | None:
    """The face on frame `n`, or None when no face was found near it (that move is not made)."""
    if not track.get("found") or n >= len(track["near"]) or not track["near"][n]:
        return None
    return track["cx"][n], track["cy"][n]


# ── the recording ────────────────────────────────────────────────────────────────────────────────────────────────

def display_size(path: str) -> tuple[int, int]:
    """A video's size as it plays, its rotation applied (phones store portrait video turned on its side)."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:stream_tags=rotate:stream_side_data=rotation", "-of", "json", path],
                         capture_output=True, text=True, timeout=30)
    s = (json.loads(out.stdout or "{}").get("streams") or [{}])[0]
    w, h = int(s.get("width") or 0), int(s.get("height") or 0)
    rot = s.get("tags", {}).get("rotate") or next((d.get("rotation") for d in s.get("side_data_list") or []
                                                   if "rotation" in d), 0)
    return (h, w) if abs(int(float(rot or 0))) % 180 == 90 else (w, h)


def work_size(clips: list[str]) -> tuple[int, int]:
    """The frame the camera crops from: 2160x3840 when every clip fills it without upscaling (a 4K recording), else
    1080x1920, the reel's own frame."""
    for c in clips:
        w, h = display_size(c)
        if not w or not h or max(2160 / w, 3840 / h) > 1.0:
            return OUT_W, OUT_H
    return 2160, 3840


def decode_graph(segs: list[dict], n_clips: int, size: tuple[int, int], pix: str) -> str:
    """The cut's frames at `size`, picked exactly as the plain cut picks them (trim, fill, 30 frames a second,
    joined), so frame n here is frame n of the cut. One pass from the start: a seek into a chunk lands off-frame."""
    w, h = size
    uses = [sum(1 for sg in segs if sg["clip"] == c) for c in range(n_clips)]
    parts, seen = [], [0] * n_clips
    for c in range(n_clips):
        if uses[c]:
            parts.append(f"[{c}:v]split={uses[c]}" + "".join(f"[cv{c}_{u}]" for u in range(uses[c])))
    for n, sg in enumerate(segs):
        c, u = sg["clip"], seen[sg["clip"]]
        seen[c] += 1
        parts.append(f"[cv{c}_{u}]trim=start={sg['start']:.3f}:end={sg['end']:.3f},setpts=PTS-STARTPTS,"
                     f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={FPS},setsar=1[v{n}]")
    parts.append("".join(f"[v{n}]" for n in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=0,"
                 f"scale=in_color_matrix=bt709:in_range=tv,format={pix}[out]")
    return ";".join(parts)


def _frames(clips: list[str], segs: list[dict], size: tuple[int, int], pix: str, limit: int | None = None):
    """Yield the cut's frames as raw bytes, in order (the first `limit` of them, when given)."""
    w, h = size
    cmd = ["ffmpeg", "-v", "error"]
    for c in clips:
        cmd += ["-i", str(c)]
    cmd += ["-filter_complex", decode_graph(segs, len(clips), size, pix), "-map", "[out]"]
    cmd += ["-frames:v", str(limit)] if limit else []
    cmd += ["-f", "rawvideo", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=w * h * 3 * 2)
    try:
        while True:
            b = p.stdout.read(w * h * 3)
            if len(b) < w * h * 3:
                break
            yield b
    finally:
        p.stdout.close()
        p.wait()


def yunet_model(cache: Path) -> str:
    """OpenCV Zoo's YuNet face model, fetched once and checked against its hash (MIT licensed)."""
    path = cache / "face_detection_yunet_2023mar.onnx"
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != YUNET_SHA256:
        cache.mkdir(parents=True, exist_ok=True)
        tried = []
        for url in YUNET_URLS:
            host = url.split("/")[2]
            try:
                with urllib.request.urlopen(url, timeout=60) as r:
                    data = r.read()
            except OSError as e:                      # refused, not found, no network: say which, try the next
                tried.append(f"{host}: {e}")
                continue
            if hashlib.sha256(data).hexdigest() != YUNET_SHA256:
                tried.append(f"{host}: the file does not match its fingerprint, so it was not used")
                continue
            path.write_bytes(data)
            break
        else:
            raise CameraError("the face model could not be fetched, so the camera moves cannot be made. Tried "
                              + "; ".join(tried) + ". This computer needs to reach one of those two hosts.")
    return str(path)


def measure_face(clips: list[str], segs: list[dict], work: tuple[int, int], *, model: str, every: int = 3) -> dict:
    """The face on every frame of the cut, in work-frame pixels: YuNet on every 3rd frame at a quarter size."""
    import cv2
    import numpy as np
    small = (work[0] // 4 // 2 * 2, work[1] // 4 // 2 * 2)
    k = work[0] / small[0]
    det = cv2.FaceDetectorYN.create(model, "", small, 0.7, 0.3, 5000)
    found, n = {}, 0
    for b in _frames(clips, segs, small, "bgr24"):
        if n % every == 0:
            _, faces = det.detect(np.frombuffer(b, np.uint8).reshape(small[1], small[0], 3))
            if faces is not None and len(faces):
                x, y, w, h = max(faces, key=lambda r: r[2] * r[3])[:4]
                found[n] = (float((x + w / 2) * k), float((y + h / 2) * k), float(w * k))
        n += 1
    return face_track(found, n)


def render_moves(clips: list[str], segs: list[dict], moves: list[dict], track: dict, work: tuple[int, int], *,
                 dest_dir: Path) -> list[dict]:
    """Each move's frames, re-cut from the recording: [{path, fa, fb, kind, zoom}]. A move whose start has no face
    near it is not made (the camera holds), and is returned with path None so the report says so."""
    made = []
    for m in moves:
        a = anchor(track, m["fa"])
        made.append(dict(m, anchor=a, path=str(dest_dir / f"move{len(made)}_{m['kind']}.mp4") if a else None))
    todo = [m for m in made if m["path"]]
    if not todo:
        return made
    import cv2
    import numpy as np
    ww, wh = work
    encoders: dict[int, subprocess.Popen] = {}
    started: list[subprocess.Popen] = []

    def encoder(path: str) -> subprocess.Popen:
        started.append(subprocess.Popen(
            ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{OUT_W}x{OUT_H}",
             "-r", str(FPS), "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
             "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "12", path], stdin=subprocess.PIPE))
        return started[-1]

    last = max(m["fb"] for m in todo)
    for n, b in enumerate(_frames(clips, segs, work, "rgb24", limit=last)):
        for i, m in enumerate(todo):
            if m["fa"] <= n < m["fb"]:
                if i not in encoders:
                    encoders[i] = encoder(m["path"])
                img = np.frombuffer(b, np.uint8).reshape(wh, ww, 3)
                left, top, w, h = crop_for(zoom_of(m, n), m["anchor"], work)
                patch = cv2.getRectSubPix(img, (int(round(w)), int(round(h))), (left + w / 2, top + h / 2))
                interp = cv2.INTER_AREA if w >= OUT_W else cv2.INTER_CUBIC
                encoders[i].stdin.write(cv2.resize(patch, (OUT_W, OUT_H), interpolation=interp).tobytes())
            elif n == m["fb"] and i in encoders:
                encoders.pop(i).stdin.close()
    for p in encoders.values():
        p.stdin.close()
    for p in started:
        p.wait()
    for m in todo:
        if not Path(m["path"]).exists():
            raise CameraError(f"the camera's {m['kind']} could not be drawn. Try the cut again, or take that move "
                              f"out of the plan")
    return made


def cache_dir() -> Path:
    from .. import env
    return Path(os.environ.get("REEL_MOTION_CACHE") or env.home() / "models")
