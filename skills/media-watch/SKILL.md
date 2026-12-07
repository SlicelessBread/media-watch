---
name: media-watch
description: Watch and listen to any video, audio file or link - local Whisper transcript, keyframes, contact sheet, scene cuts, then chapters. Use when the user shares a video/audio path or URL (YouTube, TikTok, Instagram, X, Vimeo, WhatsApp voice notes, .mp4/.mov/.ogg/.mp3/.m4a/.wav) or asks to watch, listen to, transcribe, summarise or chapter it.
---

# media-watch

Turns media into things Claude can read: `transcript.md`, `frames/*.jpg`, `sheet.jpg` (all
frames tiled), `scenes.json`, and `meta.json`. Claude then writes `chapters.md`.

## Run

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/media-watch/scripts/mw.py" "<path-or-url>" [flags]
```

If `CLAUDE_PLUGIN_ROOT` is unset, use the directory of this SKILL.md + `/scripts/mw.py`.
Stdout is `meta.json`; stderr is progress. Don't read stderr unless it failed.

| Flag | Use when |
|---|---|
| `--lang it` | Language known (auto-detect is shaky on clips < 10 s) |
| `--model medium` | Non-English or accuracy matters (≈1.5× audio length on CPU). Default `small` |
| `--start MM:SS --end MM:SS` | Only part of a long video matters |
| `--frames N` | Override frame budget (default 20/30/45/60 by length) |
| `--width 1536` | Small on-screen text (code, UI, slides); default 960 |
| `--no-audio` | Visuals only |
| `--remote` | Skip the download attempt for a link you know is blocked |
| `--ai-transcript` | **Only if the user agreed to spend credits** (see Credits) |

## Read, in this order

1. `meta.json` (stdout): `source` (`local`/`download`/`remote`), `transcript`,
   `skipped_audio_reason`, `hints`.
2. `sheet.jpg`: one image, every frame in order. Open single `frames/f_NNN.jpg`
   (timestamps in `meta.frames[].t`) only to zoom into a moment or read small text.
3. `transcript.md` (paragraphs) or `transcript.txt` (`[MM:SS]` per segment, for citing).
4. Blocked links: `thumbs/*.jpg` (YouTube: stills at about the start, 25%, 50% and 75%; other platforms: `cover.jpg`), `description.txt`,
   `description_chapters.json`.

## Write chapters.md (always, when there is a transcript or frames)

- If `description_chapters.json` is non-empty, use the creator's chapters as-is.
- Otherwise derive 3-10 chapters (fewer for short clips; skip for clips < 60 s and
  give a one-line summary instead). Start at `00:00`. Put boundaries at topic shifts in
  the transcript; snap to a nearby cut from `scenes.json` (within ~5 s) when one exists.
- Format, one per line: `MM:SS Title - one-sentence summary`. Same language as the media.
- Save to `<workdir>/chapters.md` and show it to the user.

## Answer

One-line summary, then chapters, then whatever the user asked. Cite evidence as
`f_007.jpg @ 01:12` and `transcript.txt [01:10]`. Say what you could not see or hear
(silent track, thumbnails-only, no captions).

## Blocked links and credits (Supadata free plan)

Cloud IPs are often blocked by YouTube. Then mw.py automatically:
thumbnails (free) -> Supadata metadata (1 credit) -> Supadata captions (1 credit), via the
Supadata Python SDK. A 429 rate limit is retried once after 1.5 s.
The free plan has 100 credits/month and no card, so it cannot charge.

- No captions -> `hints` says so. **Do not re-run with `--ai-transcript` on your own.**
  Tell the user it costs ~2 credits per minute of video (a 10-min video = 20 credits)
  and offer the alternative: upload the file, which is free and also gives real keyframes.
- Exit 5 = monthly quota used up: tell the user, suggest uploading the file. Don't retry.
- Exit 4 = key missing/rejected: the key is added via the environment's credential form
  for host `api.supadata.ai`, header `x-api-key` (never paste it in chat); outside
  Claude cloud, set the `SUPADATA_API_KEY` environment variable.

## Fallback: Supadata MCP

Use this only when the `mcp__Supadata__*` tools are available **and** the script could not
reach Supadata. That happens in three cases:
- **Exit 4.** Common in sandboxes without the key.
- **Exit 3 because the `supadata` SDK is missing**, and it cannot be installed.
- **Supadata network error.** Either exit 2 with a Supadata/network error, or a
  `skipped_audio_reason` that is a connection error rather than "no captions".

Do **not** use it on exit 5: the MCP spends the same monthly quota.

1. Skip metadata if `meta.json` already has a title. Otherwise call
   `supadata_metadata(url)` and save the description to `<workdir>/description.txt`.
2. Call `supadata_transcript(url, lang, mode: "native", text: false, chunkSize: 500)`.
   `text: false` keeps the timestamps; `offset` is in milliseconds. **Always pass `mode`.** The
   tool's default is `"auto"`, which silently falls back to AI transcription at about
   2 credits per minute. Use `"auto"` only with the user's consent, the same rule as
   `--ai-transcript`.
3. If it returns a `jobId`, poll `supadata_check_transcript_status(id)` every few seconds,
   for up to about 5 minutes.
4. Write `<workdir>/transcript.md` as paragraphs that start with `[MM:SS]`, one roughly
   every 30 s. Then read as usual: thumbnails from the workdir (the script fetches them before
   Supadata), then the transcript. Then write chapters.md.
5. No transcript: say so. Offer AI mode with its credit cost, or ask for the file instead.

## Exit codes

0 ok · 2 bad input/download failed · 3 missing dependency · 4 Supadata auth · 5 Supadata quota · 6 IO

## Dependencies (installed on demand, not per session)

Dependencies are deliberately not preinstalled. On exit 3, install once in this session
and re-run the same command (once; if it fails again, report the error):

```bash
pip install -q faster-whisper==1.2.1 av==15.1.0 yt-dlp supadata
```

ffmpeg must be on PATH. The `av` pin matters: newer PyAV breaks faster-whisper 1.2.1.
The first transcription also downloads the Whisper model (~0.5 GB small, ~1.5 GB medium).
