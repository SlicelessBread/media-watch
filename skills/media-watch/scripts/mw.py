#!/usr/bin/env python3
"""media-watch: any video/audio file or link -> transcript, keyframes, contact sheet, scene cuts.

Prints meta.json to stdout; progress goes to stderr.
Exit codes: 0 ok, 2 bad input, 3 missing dependency, 4 Supadata auth, 5 Supadata quota, 6 IO.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fetch  # noqa: E402
import media  # noqa: E402
import outputs  # noqa: E402
import remote  # noqa: E402

EXIT_OK, EXIT_BAD, EXIT_DEP, EXIT_AUTH, EXIT_QUOTA, EXIT_IO = 0, 2, 3, 4, 5, 6


def log(msg: str) -> None:
    print(f"[mw] {msg}", file=sys.stderr, flush=True)


def parse_time(s: str | None) -> float | None:
    if s is None:
        return None
    if not re.fullmatch(r"\d+(:\d{1,2}){0,2}(\.\d+)?", s):
        raise argparse.ArgumentTypeError(f"bad time: {s} (use SS, MM:SS or HH:MM:SS)")
    parts = [float(p) for p in s.split(":")]
    total = 0.0
    for p in parts:
        total = total * 60 + p
    return total


def slug(inp: str) -> str:
    vid = fetch.youtube_id(inp) if fetch.is_url(inp) else None
    base = vid or (Path(inp).stem if not fetch.is_url(inp) else inp.rstrip("/").split("/")[-1])
    s = re.sub(r"[^A-Za-z0-9_-]+", "-", base).strip("-").lower()[:40] or "media"
    key = inp if fetch.is_url(inp) else str(Path(inp).expanduser().resolve())
    return f"{s}-{hashlib.sha1(key.encode()).hexdigest()[:6]}"


STALE = ["frames", "thumbs", "sheet.jpg", "scenes.json", "audio.wav", "transcript.json",
         "transcript.txt", "transcript.md", "description.txt", "description_chapters.json",
         "chapters.md", "meta.json"]


def clear_outputs(wd: Path) -> None:
    """Remove outputs of a previous mw run so nothing stale mixes into this one.

    Only acts on a workdir that holds a media-watch meta.json, never on arbitrary folders.
    """
    try:
        if json.loads((wd / "meta.json").read_text()).get("schema") != 1:
            return
    except (OSError, ValueError, AttributeError):
        return
    for name in STALE:
        p = wd / name
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()


def run_local(path: str, wd: Path, args, meta: dict) -> None:
    info = media.probe(path)
    meta["probe"] = info
    start = args.start or 0.0
    end = args.end
    if end is not None and end <= start:
        raise ValueError("--end must be after --start")

    if info["has_video"]:
        n = args.frames or media.frame_budget((end or info["duration"]) - start)
        log(f"extracting {n} frames")
        frames = media.extract_frames(path, wd / "frames", n, width=args.width, start=start,
                                      end=end, duration=info["duration"])
        meta["frames"] = [{"file": f"frames/{f}", "t": t} for f, t in frames]
        meta["sheet"] = media.contact_sheet(wd / "frames", wd / "sheet.jpg")
        cuts = [c for c in media.scene_cuts(path) if c >= start and (end is None or c <= end)]
        (wd / "scenes.json").write_text(json.dumps(cuts))
        meta["scenes"] = cuts

    if args.no_audio:
        meta["skipped_audio_reason"] = "--no-audio"
    elif not info["has_audio"]:
        meta["skipped_audio_reason"] = "no audio stream"
    elif info["is_silent"]:
        meta["skipped_audio_reason"] = f"silent track (mean {info['mean_volume_db']} dB)"
    else:
        import transcribe  # lazy: heavy import
        wav = media.extract_audio(path, wd / "audio.wav", start=start, end=end)
        log(f"transcribing with whisper {args.model} (lang={args.lang or 'auto'})")
        result = transcribe.transcribe(wav, model=args.model, lang=args.lang, offset=start)
        result["source"] = f"whisper-{result['model']}"
        paths = outputs.write_transcript(result, wd)
        meta["transcript"] = {**paths, "language": result["language"],
                              "probability": result["probability"],
                              "segments": len(result["segments"]), "source": result["source"]}
        if not result["segments"]:
            meta["hints"].append("Whisper found no speech (music or noise only?).")


def run_remote(link: fetch.BlockedLink, wd: Path, args, meta: dict) -> None:
    meta["blocked_reason"] = link.reason
    if link.video_id:
        log("fetching YouTube thumbnails")
        thumbs = remote.fetch_thumbnails(link.video_id, wd / "thumbs")
        meta["thumbnails"] = [str(Path(t).relative_to(wd)) for t in thumbs]
        meta["hints"].append("Thumbnails are YouTube's auto-picked stills (~start, 25%, 50%, 75%), not true keyframes.")

    log("Supadata metadata (1 credit)")
    try:
        md = remote.supadata_metadata(link.url)
    except remote.RemoteError as e:
        md = {}
        meta["hints"].append(f"Supadata metadata unavailable: {e}")
    meta["remote_metadata"] = {k: md.get(k) for k in ("title", "author", "stats", "created_at") if k in md}
    meta["title"] = md.get("title") or meta.get("title")
    media_info = md.get("media") or {}
    if media_info.get("duration"):
        meta["probe"] = {"duration": media_info["duration"]}
    if not meta["thumbnails"]:
        cover = remote.fetch_image(media_info.get("thumbnail_url"), str(wd / "thumbs" / "cover.jpg"))
        if cover:
            meta["thumbnails"] = [str(Path(cover).relative_to(wd))]
            meta["hints"].append("Only the platform's cover image is available, not keyframes.")
    desc = md.get("description") or ""
    if desc:
        (wd / "description.txt").write_text(desc, encoding="utf-8")
    chapters = remote.parse_description_chapters(desc)
    if chapters:
        (wd / "description_chapters.json").write_text(json.dumps(chapters, ensure_ascii=False, indent=1))
    meta["description_chapters"] = chapters

    mode = "AI transcription (~2 credits/min)" if args.ai_transcript else "captions (1 credit)"
    log(f"Supadata transcript: {mode}")
    try:
        result = remote.supadata_transcript(link.url, lang=args.lang, ai=args.ai_transcript)
    except remote.RemoteError as e:
        result = {"segments": [], "language": None, "error": str(e)}
    if result["segments"]:
        paths = outputs.write_transcript(result, wd)
        meta["transcript"] = {**paths, "language": result["language"],
                              "segments": len(result["segments"]), "source": result["source"]}
    else:
        meta["skipped_audio_reason"] = result.get("error") or "no captions available"
        if not args.ai_transcript:
            meta["hints"].append("No captions. Re-run with --ai-transcript to have Supadata transcribe "
                                 "the audio (costs ~2 credits per minute of video), or upload the file.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", help="local file path or URL")
    ap.add_argument("--workdir")
    ap.add_argument("--model", default="small", help="whisper model: tiny|base|small|medium|large-v3")
    ap.add_argument("--lang", default=None, help="language code (it, en, ...) or auto")
    ap.add_argument("--frames", type=int, help="override frame budget")
    ap.add_argument("--width", type=int, default=960,
                    help="frame width in px (default 960; 1280-1920 for small on-screen text)")
    ap.add_argument("--start", type=parse_time)
    ap.add_argument("--end", type=parse_time)
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--remote", action="store_true", help="skip download, go straight to Supadata")
    ap.add_argument("--ai-transcript", action="store_true",
                    help="let Supadata AI-transcribe when no captions (~2 credits/min)")
    args = ap.parse_args(argv)
    if not 160 <= args.width <= 3840:
        ap.error("--width must be between 160 and 3840")

    wd = Path(args.workdir or Path(tempfile.gettempdir()) / f"mw-{slug(args.input)}")
    meta: dict = {"schema": 1, "input": args.input, "workdir": str(wd), "source": None,
                  "title": None, "probe": None, "frames": [], "sheet": None, "scenes": [],
                  "thumbnails": [], "transcript": None, "skipped_audio_reason": None,
                  "description_chapters": [], "hints": []}
    try:
        wd.mkdir(parents=True, exist_ok=True)
        clear_outputs(wd)
        if args.remote:
            if not fetch.is_url(args.input):
                raise fetch.FetchError("--remote needs a URL")
            target = fetch.BlockedLink(args.input, fetch.platform_of(args.input),
                                       fetch.youtube_id(args.input), "--remote")
        else:
            log("resolving input")
            target = fetch.resolve(args.input, str(wd))
        if isinstance(target, fetch.Local):
            meta["source"], meta["title"], meta["media_path"] = target.source, target.title, target.path
            run_local(target.path, wd, args, meta)
        else:
            meta["source"] = "remote"
            log(f"download blocked ({target.reason[:80]}); using fallback")
            run_remote(target, wd, args, meta)
        if meta["transcript"] or meta["frames"] or meta["thumbnails"]:
            meta["hints"].append("Write chapters.md in the workdir (see SKILL.md).")
        outputs.write_meta(meta, str(wd))
        print(json.dumps(meta, ensure_ascii=False, indent=1))
        return EXIT_OK
    except (fetch.FetchError, ValueError) as e:
        code, msg = EXIT_BAD, str(e)
    except (media.MissingDep, ImportError) as e:
        code, msg = EXIT_DEP, f"{e}. Install: pip install faster-whisper==1.2.1 av==15.1.0 yt-dlp supadata"
    except remote.AuthError as e:
        code, msg = EXIT_AUTH, str(e)
    except remote.QuotaError as e:
        code, msg = EXIT_QUOTA, str(e)
    except remote.RemoteError as e:
        code, msg = EXIT_BAD, str(e)
    except (OSError, subprocess.SubprocessError) as e:
        code, msg = EXIT_IO, str(e)
    log(f"error: {msg}")
    print(json.dumps({"error": msg, "exit_code": code, "workdir": str(wd)}))
    return code


if __name__ == "__main__":
    sys.exit(main())
