# media-watch: design

## Goal

Give Claude transcript, keyframes and chapters for any video, audio file or link, from inside a sandboxed
cloud container where:
- the filesystem is wiped between sessions, and
- many sites, YouTube in particular, block the container's IP.

## Pipeline

```
input ──► fetch.resolve ──► Local(path) ──► media.probe
                │                             ├─ video: extract_frames → contact_sheet, scene_cuts
                │                             └─ audio (not silent): extract_audio → transcribe (faster-whisper)
                └─► BlockedLink ──► remote.fetch_thumbnails (YouTube stills, free)
                                    remote.supadata_metadata  (1 credit) → description chapters
                                    remote.supadata_transcript (native captions, 1 credit)
all paths ──► outputs.write_transcript / write_meta ──► meta.json on stdout
Claude reads meta.json → sheet.jpg → transcript.md and writes chapters.md
```

## Decisions

| Topic | Decision | Why |
|---|---|---|
| Transcription | Local faster-whisper. Default model `small`, or `--model medium` for non-English accuracy | Free and private; works offline once the model is cached |
| Dependencies | Installed on demand at first use: `faster-whisper==1.2.1 av==15.1.0 yt-dlp supadata` | Keeps sessions that never use the skill fast. Newer PyAV breaks faster-whisper 1.2.1 |
| Blocked links | Thumbnails first, then Supadata | Gives some visuals even when the video can't be downloaded |
| Supadata access | Official Python SDK, key from `SUPADATA_API_KEY` or a proxy-injected `x-api-key` header | Keeps the key out of the code and the container |
| Chapters | Creator's description chapters when present; otherwise Claude writes 3–10 chapters from the transcript, snapped to scene cuts | Needs no extra API |
| Token economy | Claude reads one contact sheet first, and individual frames only on demand | Image tokens are the main cost |
| Re-runs | Outputs of a previous run are cleared, but only in a workdir that holds a media-watch `meta.json` | Avoids stale frames without touching unrelated folders |

## Credit safety (Supadata)

- The SDK's `transcript()` defaults to `mode="auto"`, which allows AI transcription at about 2 credits per minute.
  media-watch always passes the mode explicitly: `"native"`, or `"auto"` only with `--ai-transcript`.
- A blocked link costs at most 2 credits: 1 for metadata and 1 for captions.
- **429:** treated as the per-second rate limit, so it waits 1.5 s and retries once. Rejected requests are not billed.
- **402, or a second 429:** exit 5 ("quota used up"), never retried.
- No captions and no `--ai-transcript`: the run still returns thumbnails and chapters, and a hint explains what AI
  transcription would cost.

## Non-goals

Jira, batch mode, OCR, speaker diarisation, video editing, and getting around site bot-checks (cookies and similar).

## Exit codes

| Code | Meaning |
|---|---|
| 0 | ok |
| 2 | bad input or download failed |
| 3 | missing dependency |
| 4 | Supadata auth |
| 5 | Supadata quota |
| 6 | IO |
