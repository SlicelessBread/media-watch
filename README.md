# media-watch

Claude plugin that lets Claude watch and listen to any video, audio file or link:
local Whisper transcript, keyframes, contact sheet, scene cuts, and Claude-written chapters.
When a link can't be downloaded (YouTube blocks most cloud IPs), it falls back to
YouTube's thumbnails plus a Supadata free-plan transcript and the creator's chapters.

## Install

1. Build: `bash scripts/build_plugin.sh` → `dist/media-watch.plugin`.
2. Upload the `.plugin` in claude.ai (Customize → Plugins). It syncs into every session.
3. Dependencies, in the cloud environment's setup script:
   `pip install -q faster-whisper==1.2.1 av==15.1.0 yt-dlp` (ffmpeg is preinstalled).
4. Optional, for blocked links: create a free Supadata account (no card), then add the
   API key as a network secret for host `api.supadata.ai`, header `x-api-key`.

## Use

Ask Claude to "watch", "listen to", "transcribe" or "chapter" a file or URL.
CLI: `python3 skills/media-watch/scripts/mw.py <path-or-url> [--lang it] [--model medium]`.

## Develop

`python3 -m pytest` (add `-m "not slow"` to skip Whisper-model tests).
