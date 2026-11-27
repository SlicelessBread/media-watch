"""Write transcript files and meta.json."""
from __future__ import annotations

import json
import os
from pathlib import Path

PARAGRAPH_MAX_S = 30.0


def ts(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def paragraphs(segments: list[dict], max_s: float = PARAGRAPH_MAX_S) -> list[dict]:
    paras: list[dict] = []
    for seg in segments:
        if paras and seg["start"] - paras[-1]["start"] < max_s:
            paras[-1]["text"] += " " + seg["text"]
            paras[-1]["end"] = seg["end"]
        else:
            paras.append(dict(seg))
    return paras


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_transcript(result: dict, workdir: str) -> dict:
    wd = Path(workdir)
    wd.mkdir(parents=True, exist_ok=True)
    segs = result.get("segments", [])
    paths = {"json": wd / "transcript.json", "txt": wd / "transcript.txt",
             "md": wd / "transcript.md"}
    _atomic_write(paths["json"], json.dumps(result, ensure_ascii=False, indent=1))
    _atomic_write(paths["txt"], "".join(f"[{ts(s['start'])}] {s['text']}\n" for s in segs))
    md = [f"# Transcript ({result.get('language', '?')}, {result.get('source', 'whisper')})", ""]
    for p in paragraphs(segs):
        md += [f"**[{ts(p['start'])}]** {p['text']}", ""]
    _atomic_write(paths["md"], "\n".join(md))
    return {k: str(v) for k, v in paths.items()}


def write_meta(meta: dict, workdir: str) -> str:
    path = Path(workdir) / "meta.json"
    _atomic_write(path, json.dumps(meta, ensure_ascii=False, indent=1))
    return str(path)
