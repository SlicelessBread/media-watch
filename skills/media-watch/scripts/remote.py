"""Fallbacks for links we cannot download: YouTube thumbnails + Supadata (free tier).

Supadata is called through its official Python SDK (`pip install supadata`).
In Claude cloud sessions the API key is injected by the network proxy for
api.supadata.ai, so the client is built with a placeholder; elsewhere set
SUPADATA_API_KEY.

Credit safety: the SDK defaults to mode="auto" (AI transcription, ~2 credits/min).
Every call here passes the mode explicitly: "native" (1 credit) unless ai=True.
"""
from __future__ import annotations

import dataclasses
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from media import MissingDep

THUMBS = ["maxresdefault", "hq1", "hq2", "hq3"]  # ~start, 25%, 50%, 75%
POLL_INTERVAL_S = 3
POLL_MAX_S = 300
QUOTA_MSG = "Supadata free quota used up; resets monthly."


class AuthError(RuntimeError):
    pass


class QuotaError(RuntimeError):
    pass


class RemoteError(RuntimeError):
    pass


class _Unavailable(Exception):
    """Supadata has no transcript for this video (HTTP 206)."""


def _client():
    try:
        from supadata import Supadata
    except ImportError as e:
        raise MissingDep("supadata SDK not installed") from e
    return Supadata(api_key=os.environ.get("SUPADATA_API_KEY", "proxy"))


def _status(exc: BaseException) -> int | None:
    """HTTP status from the exception chain (__cause__ and __context__).

    The SDK sometimes wraps the requests.HTTPError implicitly, e.g. a TypeError
    while building SupadataError leaves the HTTPError only in __context__.
    """
    seen = set()
    stack = [exc]
    while stack:
        e = stack.pop()
        if e is None or id(e) in seen:
            continue
        seen.add(id(e))
        code = getattr(getattr(e, "response", None), "status_code", None)
        if code is not None:
            return code
        stack += [e.__cause__, e.__context__]
    return None


RATE_LIMIT_WAIT_S = 1.5  # free plan: 1 request/second


def _call(fn, *args, _sleep=time.sleep, **kwargs):
    """Run one SDK call and map its failures onto this module's exceptions.

    A 429 is usually the per-second rate limit (rejected requests are not billed):
    wait and retry exactly once. A second 429, or a 402, is treated as quota.
    """
    try:
        return fn(*args, **kwargs)
    except MissingDep:
        raise
    except Exception as first:
        if _status(first) != 429:
            _raise_mapped(first)
    _sleep(RATE_LIMIT_WAIT_S)
    try:
        return fn(*args, **kwargs)
    except Exception as e:
        _raise_mapped(e)


def _raise_mapped(e: BaseException):
    code = _status(e)
    err = getattr(e, "error", None)
    if code in (401, 403) or err in ("unauthorized", "invalid-api-key", "forbidden"):
        raise AuthError("Supadata rejected the API key (401/403). Add it via the credential "
                        "form for api.supadata.ai, or set SUPADATA_API_KEY.") from e
    if code in (402, 429) or err in ("limit-exceeded", "upgrade-required", "quota-exceeded"):
        raise QuotaError(QUOTA_MSG) from e
    if err == "transcript-unavailable" or code == 206:
        raise _Unavailable() from e
    raise RemoteError(f"Supadata request failed: {e}") from e


def _as_dict(obj) -> dict:
    """SDK dataclass/dict -> plain JSON-safe dict (datetimes become ISO strings)."""
    if dataclasses.is_dataclass(obj):
        obj = dataclasses.asdict(obj)
    if not isinstance(obj, dict):
        return {}
    return json.loads(json.dumps(obj, default=lambda o: o.isoformat() if hasattr(o, "isoformat") else str(o)))


def _segments(content) -> list[dict]:
    if isinstance(content, str):
        return [{"start": 0.0, "end": 0.0, "text": content.strip()}] if content.strip() else []
    segs = []
    for c in content or []:
        c = _as_dict(c)
        text = (c.get("text") or "").strip()
        if text:
            off, dur = c.get("offset") or 0, c.get("duration") or 0
            segs.append({"start": round(off / 1000, 2), "end": round((off + dur) / 1000, 2),
                         "text": text})
    return segs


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


MAX_IMAGE_BYTES = 10 * 1024 * 1024


def fetch_image(url: str | None, out_path: str) -> str | None:
    """Download one https image (e.g. a TikTok/Instagram cover). Best effort, no credits."""
    if not url or not url.lower().startswith("https://"):
        return None
    try:
        with urllib.request.urlopen(url, timeout=30) as resp:
            if not (resp.headers.get_content_type() or "").startswith("image/"):
                return None
            data = resp.read(MAX_IMAGE_BYTES + 1)
    except (OSError, http.client.HTTPException, ValueError):
        return None
    if len(data) <= 2000 or len(data) > MAX_IMAGE_BYTES:
        return None
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    return str(out)


def supadata_transcript(url: str, lang: str | None = None, ai: bool = False,
                        sleep=time.sleep) -> dict:
    """Return {language, segments:[{start,end,text}], available_langs, source}.

    mode="native" (1 credit) unless ai=True (mode="auto", ~2 credits/min).
    """
    client = _client()
    source = "supadata-ai" if ai else "supadata-captions"
    lang = None if lang in (None, "", "auto") else lang
    try:
        result = _call(client.transcript, url=url, lang=lang, text=False,
                       mode="auto" if ai else "native")
        job_id = getattr(result, "job_id", None)
        if job_id:
            waited = 0
            while True:
                if waited >= POLL_MAX_S:
                    raise RemoteError(f"Supadata job {job_id} still running after {POLL_MAX_S}s")
                sleep(POLL_INTERVAL_S)
                waited += POLL_INTERVAL_S
                data = _call(client._request, "GET", f"/transcript/{job_id}")
                state = data.get("status")
                if state == "failed":
                    raise RemoteError(f"Supadata job failed: {data.get('error')}")
                if state in (None, "completed") and "content" in data:
                    result = data
                    break
    except _Unavailable:
        return {"language": None, "segments": [], "available_langs": [], "source": source}
    d = _as_dict(result)
    return {"language": d.get("lang"), "segments": _segments(d.get("content")),
            "available_langs": d.get("available_langs") or [], "source": source}


def supadata_metadata(url: str) -> dict:
    try:
        return _as_dict(_call(_client().metadata, url))
    except _Unavailable as e:
        raise RemoteError("Supadata has no metadata for this URL") from e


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
