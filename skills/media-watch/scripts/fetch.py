"""Resolve an input into a local media file, or a BlockedLink when downloading fails."""
from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from media import MissingDep

YTDLP_FORMAT = "bv*[height<=720]+ba/b[height<=720]/b"
BLOCK_PATTERNS = re.compile(
    r"confirm you.?re not a bot|sign in|login required|http error 403|forbidden|"
    r"not available|requested format is not available|cookies|private video|"
    r"rate.?limit|http error 429", re.I)


@dataclass
class Local:
    path: str
    source: str = "local"  # "local" | "download"
    title: str | None = None


@dataclass
class BlockedLink:
    url: str
    platform: str
    video_id: str | None
    reason: str


class FetchError(RuntimeError):
    pass


def youtube_id(url: str) -> str | None:
    try:
        u = urlparse(url)
    except ValueError:
        return None
    host = (u.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    if host == "youtu.be":
        vid = u.path.lstrip("/").split("/")[0]
    elif host in ("youtube.com", "music.youtube.com", "youtube-nocookie.com"):
        if u.path == "/watch":
            vid = parse_qs(u.query).get("v", [""])[0]
        else:
            m = re.match(r"^/(shorts|embed|live|v)/([^/?#]+)", u.path)
            vid = m.group(2) if m else ""
    else:
        return None
    return vid if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid or "") else None


def platform_of(url: str) -> str:
    if youtube_id(url):
        return "youtube"
    host = (urlparse(url).hostname or "").lower()
    for key in ("tiktok", "instagram", "facebook", "vimeo", "x.com", "twitter"):
        if key in host:
            return "x" if key in ("x.com", "twitter") else key
    return host or "unknown"


def is_url(s: str) -> bool:
    return bool(re.match(r"^https?://", s.strip(), re.I))


def resolve(inp: str, workdir: str, timeout: int = 600) -> Local | BlockedLink:
    inp = inp.strip()
    if not is_url(inp):
        p = Path(inp).expanduser()
        if not p.is_file():
            raise FetchError(f"file not found: {inp}")
        return Local(str(p.resolve()))

    ytdlp = shutil.which("yt-dlp")
    if not ytdlp:
        raise MissingDep("yt-dlp not installed")
    dl = Path(workdir) / "download"
    dl.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run(
            [ytdlp, "--no-playlist", "--no-progress", "-f", YTDLP_FORMAT,
             "--merge-output-format", "mp4", "-o", str(dl / "%(id)s.%(ext)s"),
             "--print", "after_move:filepath", "--print", "before_dl:title", inp],
            capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return BlockedLink(inp, platform_of(inp), youtube_id(inp),
                           f"download timed out after {timeout}s")
    lines = [ln for ln in r.stdout.splitlines() if ln.strip()]
    if r.returncode == 0 and lines and Path(lines[-1]).is_file():
        return Local(lines[-1], source="download", title=lines[0] if len(lines) > 1 else None)
    err = (r.stderr or "").strip().splitlines()
    reason = next((ln for ln in reversed(err) if "ERROR" in ln), err[-1] if err else "unknown error")
    if BLOCK_PATTERNS.search(r.stderr or ""):
        return BlockedLink(inp, platform_of(inp), youtube_id(inp), reason[:300])
    raise FetchError(f"download failed: {reason[:300]}")
