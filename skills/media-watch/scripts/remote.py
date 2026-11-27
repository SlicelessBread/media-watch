"""Fallbacks for links we cannot download: YouTube thumbnails + Supadata (free tier).

The Supadata key is injected by the environment's network proxy for api.supadata.ai,
so requests here carry a placeholder header. Set SUPADATA_API_KEY to override locally.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.supadata.ai/v1"
THUMBS = ["maxresdefault", "hq1", "hq2", "hq3"]  # ~start, 25%, 50%, 75%
POLL_INTERVAL_S = 3
POLL_MAX_S = 300


class AuthError(RuntimeError):
    pass


class QuotaError(RuntimeError):
    pass


class RemoteError(RuntimeError):
    pass


def _get(url: str, timeout: int = 60) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={
        "x-api-key": os.environ.get("SUPADATA_API_KEY", "proxy"),
        "User-Agent": "media-watch/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read() or b""
    except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
        raise RemoteError(f"network error talking to Supadata: {e}") from e


def _check(status: int, body: bytes) -> dict:
    if status == 401 or status == 403:
        raise AuthError("Supadata rejected the API key (401/403). Add it via the credential form for api.supadata.ai.")
    if status in (402, 429):
        raise QuotaError("Supadata free quota used up; resets monthly.")
    try:
        data = json.loads(body or b"{}")
    except json.JSONDecodeError:
        data = {}
    if status >= 400:
        msg = data.get("message") or data.get("error") or body[:200].decode("utf-8", "replace")
        raise RemoteError(f"Supadata HTTP {status}: {msg}")
    return data


def fetch_thumbnails(video_id: str, outdir: str) -> list[str]:
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    saved = []
    for name in THUMBS:
        url = f"https://i.ytimg.com/vi/{video_id}/{name}.jpg"
        try:
            with urllib.request.urlopen(url, timeout=30) as resp:
                data = resp.read()
        except (OSError, http.client.HTTPException):  # URLError is an OSError
            continue
        if len(data) > 2000:  # YouTube serves a tiny grey placeholder for missing sizes
            p = out / f"{name}.jpg"
            p.write_bytes(data)
            saved.append(str(p))
    return saved


def supadata_transcript(url: str, lang: str | None = None, ai: bool = False,
                        sleep=time.sleep) -> dict:
    """Return {language, segments:[{start,end,text}], available_langs, source}.

    mode=native (1 credit) unless ai=True (mode=auto, ~2 credits/min).
    """
    q = {"url": url, "mode": "auto" if ai else "native", "text": "false"}
    if lang and lang != "auto":
        q["lang"] = lang
    status, body = _get(f"{API}/transcript?{urllib.parse.urlencode(q)}")
    data = _check(status, body)
    if status == 202 and data.get("jobId"):
        job = data["jobId"]
        waited = 0
        while True:
            if waited >= POLL_MAX_S:
                raise RemoteError(f"Supadata job {job} still running after {POLL_MAX_S}s")
            sleep(POLL_INTERVAL_S)
            waited += POLL_INTERVAL_S
            s2, b2 = _get(f"{API}/transcript/{urllib.parse.quote(job)}")
            data = _check(s2, b2)
            state = data.get("status")
            if state == "failed":
                raise RemoteError(f"Supadata job failed: {data.get('error')}")
            if state in (None, "completed") and "content" in data:
                break
    content = data.get("content") or []
    if isinstance(content, str):
        segments = [{"start": 0.0, "end": 0.0, "text": content.strip()}] if content.strip() else []
    else:
        segments = [{"start": round(c.get("offset", 0) / 1000, 2),
                     "end": round((c.get("offset", 0) + c.get("duration", 0)) / 1000, 2),
                     "text": (c.get("text") or "").strip()}
                    for c in content if (c.get("text") or "").strip()]
    return {"language": data.get("lang"), "segments": segments,
            "available_langs": data.get("availableLangs", []),
            "source": "supadata-ai" if ai else "supadata-captions"}


def supadata_metadata(url: str) -> dict:
    status, body = _get(f"{API}/metadata?{urllib.parse.urlencode({'url': url})}")
    return _check(status, body)


_CHAPTER = re.compile(r"^\s*[\(\[]?((?:\d{1,2}:)?\d{1,2}:\d{2})[\)\]]?\s*[-–—:|.]?\s*(.+?)\s*$")


def _secs(stamp: str) -> int:
    parts = [int(p) for p in stamp.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    h, m, s = parts
    return h * 3600 + m * 60 + s


def parse_description_chapters(text: str | None) -> list[dict]:
    """YouTube-style chapters: first at 0:00, ascending, at least 2 entries."""
    chapters = []
    for line in (text or "").splitlines():
        m = _CHAPTER.match(line)
        if m:
            chapters.append({"start": float(_secs(m.group(1))), "title": m.group(2)})
    if len(chapters) < 2 or chapters[0]["start"] != 0:
        return []
    starts = [c["start"] for c in chapters]
    if starts != sorted(starts):
        return []
    return chapters
