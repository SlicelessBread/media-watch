"""ffmpeg/ffprobe helpers: probe, audio extraction, frames, scene cuts, contact sheet."""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path

SILENT_DB = -60.0


class MissingDep(RuntimeError):
    pass


def _need(binary: str) -> str:
    path = shutil.which(binary)
    if not path:
        raise MissingDep(f"{binary} not found on PATH")
    return path


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


def probe(path: str) -> dict:
    """Return duration, dims, stream presence, loudness and silence flag."""
    out = _run([_need("ffprobe"), "-v", "error", "-print_format", "json",
                "-show_format", "-show_streams", str(path)])
    if out.returncode != 0:
        raise ValueError(f"ffprobe failed: {out.stderr.strip()[:300]}")
    data = json.loads(out.stdout)
    streams = data.get("streams", [])
    # Cover art in audio files (mjpeg/png attached_pic) is not real video.
    video = [s for s in streams if s.get("codec_type") == "video"
             and not s.get("disposition", {}).get("attached_pic")]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    info = {
        "duration": float(data.get("format", {}).get("duration") or 0.0),
        "width": video[0].get("width") if video else None,
        "height": video[0].get("height") if video else None,
        "has_video": bool(video),
        "has_audio": bool(audio),
        "mean_volume_db": None,
        "is_silent": False,
    }
    if audio:
        vd = _run([_need("ffmpeg"), "-hide_banner", "-nostats", "-i", str(path),
                   "-vn", "-af", "volumedetect", "-f", "null", "-"])
        m = re.search(r"mean_volume:\s*(-?[\d.]+|-inf) dB", vd.stderr)
        if m:
            mean = -math.inf if m.group(1) == "-inf" else float(m.group(1))
            info["mean_volume_db"] = None if math.isinf(mean) else mean
            info["is_silent"] = mean < SILENT_DB
    return info


def frame_budget(duration: float) -> int:
    if duration <= 30:
        return 20
    if duration <= 180:
        return 30
    if duration <= 600:
        return 45
    return 60


def extract_frames(path: str, outdir: str, n: int, width: int = 960,
                   start: float = 0.0, end: float | None = None,
                   duration: float | None = None) -> list[tuple[str, float]]:
    """Grab n frames evenly spaced (segment midpoints) over [start, end]."""
    if duration is None:
        duration = probe(path)["duration"]
    end = duration if end is None else min(end, duration)
    span = max(end - start, 0.0)
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    ffmpeg = _need("ffmpeg")
    frames: list[tuple[str, float]] = []
    if span <= 0 or n <= 0:
        return frames
    for i in range(n):
        ts = start + span * (i + 0.5) / n
        name = f"f_{i + 1:03d}.jpg"
        r = _run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{ts:.3f}",
                  "-i", str(path), "-frames:v", "1", "-vf", f"scale='min(iw,{width})':-2",
                  "-q:v", "3", str(out / name)])
        if r.returncode == 0 and (out / name).exists():
            frames.append((name, round(ts, 2)))
    return frames


def scene_cuts(path: str, threshold: float = 0.3) -> list[float]:
    r = _run([_need("ffmpeg"), "-hide_banner", "-nostats", "-i", str(path), "-an",
              "-vf", f"scale=320:-2,select='gt(scene,{threshold})',showinfo",
              "-f", "null", "-"])
    return [round(float(t), 2) for t in re.findall(r"pts_time:([\d.]+)", r.stderr)]


def contact_sheet(frames_dir: str, out_path: str, tile_w: int = 240) -> str | None:
    files = sorted(Path(frames_dir).glob("f_*.jpg")) if Path(frames_dir).exists() else []
    if not files:
        return None
    cols = min(len(files), 6 if len(files) > 12 else 5)
    rows = math.ceil(len(files) / cols)
    r = _run([_need("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
              "-framerate", "1", "-pattern_type", "glob", "-i", str(Path(frames_dir) / "f_*.jpg"),
              "-vf", f"scale={tile_w}:-2,tile={cols}x{rows}:padding=4:color=black",
              "-frames:v", "1", "-q:v", "3", str(out_path)])
    return str(out_path) if r.returncode == 0 and Path(out_path).exists() else None


def extract_audio(path: str, out_wav: str, start: float = 0.0,
                  end: float | None = None) -> str:
    cmd = [_need("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y"]
    if start:
        cmd += ["-ss", f"{start:.3f}"]
    if end is not None:
        cmd += ["-to", f"{end:.3f}"]
    cmd += ["-i", str(path), "-vn", "-ac", "1", "-ar", "16000", str(out_wav)]
    r = _run(cmd)
    if r.returncode != 0:
        raise ValueError(f"audio extraction failed: {r.stderr.strip()[:300]}")
    return str(out_wav)
