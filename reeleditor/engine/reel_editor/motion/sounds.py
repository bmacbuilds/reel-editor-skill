"""Sounds on the big moments, made in code: no sound library, so no licence to track.

One short sound on the frame a thing lands: a soft whoosh under a marker, a stamp, a tick, a tap, a click, paper.
Each is levelled on its own to a momentary loudness (FFmpeg's ebur128, 400 ms) a set number of dB under the voice's
-16 LUFS, then placed on its frame in one 48 kHz stereo track, which is mixed with the voice by samples, never by
timestamps (a trim by time once cut a reel 62 ms short). Plain Python: no NumPy needed."""
from __future__ import annotations

import math
import random
import re
import subprocess
import tempfile
import wave
from array import array
from pathlib import Path

SR = 48000
VOICE_LUFS = -16.0
UNDER = {"whoosh": 20, "stamp": 16, "tick": 18, "tap": 18, "click": 18, "paper": 20}    # dB under the voice
KINDS = tuple(UNDER)


def _noise(n: int, rng: random.Random) -> list[float]:
    return [rng.gauss(0.0, 1.0) for _ in range(n)]


def _bandpass(x: list[float], f0, q: float) -> list[float]:
    """A band-pass whose centre may move sample by sample (RBJ cookbook, 0 dB peak gain)."""
    y, x1, x2, y1, y2 = [0.0] * len(x), 0.0, 0.0, 0.0, 0.0
    for n, xn in enumerate(x):
        w = 2 * math.pi * (f0(n) if callable(f0) else f0) / SR
        al = math.sin(w) / (2 * q)
        a0 = 1 + al
        yn = (al / a0) * xn - (al / a0) * x2 + (2 * math.cos(w) / a0) * y1 - ((1 - al) / a0) * y2
        x2, x1, y2, y1 = x1, xn, y1, yn
        y[n] = yn
    return y


def _lowpass(x: list[float], fc: float) -> list[float]:
    a, p, y = math.exp(-2 * math.pi * fc / SR), 0.0, []
    for xn in x:
        p = (1 - a) * xn + a * p
        y.append(p)
    return y


def make(kind: str, seed: int = 155) -> list[float]:
    """One sound, peak-normalised. Every kind is a few lines of maths."""
    rng = random.Random(seed)
    if kind == "whoosh":                     # rises, as a marker runs left to right
        dur = 0.34
        n = int(dur * SR)
        env = [math.sin(math.pi / 2 * (i / SR) / .11) ** 2 if i / SR < .11 else math.exp(-(i / SR - .11) / .07)
               for i in range(n)]
        band = _bandpass(_noise(n, rng), lambda i: 900 * (4800 / 900) ** (i / SR / dur), 1.1)
        x = [b * e for b, e in zip(band, env)]
    elif kind == "stamp":                    # a low thump that drops in pitch, and the rubber meeting the page
        n, phase, x = int(0.22 * SR), 0.0, []
        press = _lowpass(_noise(n, rng), 2600)
        for i in range(n):
            t = i / SR
            phase += 2 * math.pi * (50 + 70 * math.exp(-t / .025)) / SR
            x.append(math.sin(phase) * math.exp(-t / .055) + 1.6 * press[i] * math.exp(-t / .012))
    elif kind == "tick":
        x = [(math.sin(2 * math.pi * 3150 * i / SR) + .5 * math.sin(2 * math.pi * 5120 * i / SR)) * math.exp(-i / SR / .007)
             for i in range(int(0.05 * SR))]
    elif kind == "tap":                      # a soft fingertip on glass
        n = int(0.06 * SR)
        soft = _lowpass(_noise(n, rng), 1800)
        x = [math.sin(2 * math.pi * 420 * i / SR) * math.exp(-i / SR / .012) + .3 * soft[i] * math.exp(-i / SR / .004)
             for i in range(n)]
    elif kind == "click":                    # a crisp switch
        x = [(math.sin(2 * math.pi * 2100 * i / SR) + .6 * math.sin(2 * math.pi * 4300 * i / SR)) * math.exp(-i / SR / .003)
             for i in range(int(0.03 * SR))]
    elif kind == "paper":                    # a short slide of paper
        dur = 0.18
        n = int(dur * SR)
        band = _bandpass(_noise(n, rng), 3200.0, 0.7)
        x = [b * math.sin(math.pi * i / n) ** 2 for i, b in enumerate(band)]
    else:
        raise ValueError(f"no sound called {kind!r}; there are {', '.join(KINDS)}")
    peak = max(abs(v) for v in x) or 1.0
    return [v / peak for v in x]


def write_wav(path: Path, x: list[float]) -> None:
    """A 48 kHz stereo 16-bit WAV of `x`, the same on both sides."""
    pcm = array("h")
    for v in x:
        s = int(max(-1.0, min(1.0, v)) * 32767)
        pcm.append(s)
        pcm.append(s)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def momentary_max(x: list[float]) -> float:
    """The loudest 400 ms momentary loudness of `x` on its own, with a second of silence each side."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "x.wav"
        write_wav(p, [0.0] * SR + list(x) + [0.0] * SR)
        err = subprocess.run(["ffmpeg", "-nostats", "-i", str(p), "-af", "ebur128", "-f", "null", "-"],
                             capture_output=True, text=True, timeout=60).stderr
    return max(float(m) for m in re.findall(r"M:\s*(-?[\d.]+)", err))


def levelled(kind: str, under: float | None = None, seed: int = 155) -> list[float]:
    """The sound at its level: its momentary loudness `under` dB below the voice."""
    x = [v * 0.5 for v in make(kind, seed)]
    gain = 10 ** (((VOICE_LUFS - (UNDER[kind] if under is None else under)) - momentary_max(x)) / 20)
    return [v * gain for v in x]


def track(cues: list[dict], total: float, dest: Path) -> list[dict]:
    """All the cut's sounds in one track as long as the cut: cues are [{kind, at}] in seconds (each already on the
    first frame that shows its action). Returns what was placed, for the report and the checks."""
    n_total = int(round(total * SR))
    out = [0.0] * n_total
    placed = []
    for i, c in enumerate(sorted(cues, key=lambda c: c["at"])):
        a = int(round(c["at"] * SR))
        if a >= n_total:
            continue
        x = levelled(c["kind"], c.get("under"), seed=155 + i)
        for j, v in enumerate(x[:n_total - a]):
            out[a + j] += v
        placed.append({"kind": c["kind"], "at": round(c["at"], 3), "sample": a,
                       "peak_dbfs": round(20 * math.log10(max(abs(v) for v in x)), 1)})
    write_wav(dest, out)
    return placed


def mix_filter(voice: str, sfx: str, total_samples: int) -> str:
    """The voice and the sounds summed by samples (normalize off, so the voice's level is untouched), cut to the
    picture."""
    return (f"[{voice}]asetpts=N/SR/TB[vo];[{sfx}]asetpts=N/SR/TB[fx];"
            f"[vo][fx]amix=inputs=2:normalize=0:duration=first,atrim=end_sample={total_samples}[aout]")
