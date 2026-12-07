# media-watch

![License: MIT](https://img.shields.io/badge/license-MIT-blue)
[![tests](https://github.com/SlicelessBread/media-watch/actions/workflows/tests.yml/badge.svg)](https://github.com/SlicelessBread/media-watch/actions/workflows/tests.yml)
<a href="https://supadata.ai/r/XG1MK5GZ" rel="sponsored" target="_blank"><img src="https://supadata.ai/badge/powered-by-supadata-dark-small.svg" alt="Powered by Supadata" width="193" height="30" /></a>

A Claude plugin that lets Claude **watch and listen** to any video, audio file or link.

- **Local files and downloadable links** go through yt-dlp, ffmpeg and local
  [faster-whisper](https://github.com/SYSTRAN/faster-whisper). You get:
  - a timestamped transcript
  - keyframes and a contact sheet
  - scene cuts
  - chapters that Claude writes from all of the above
- **Links that can't be downloaded** (YouTube blocks most cloud IPs) fall back to:
  - YouTube's own thumbnails
  - the creator's chapters, read from the video description
  - a transcript from the [Supadata](https://supadata.ai) Python SDK
  - the platform's cover image for TikTok, Instagram and X (no extra credits)

Credit safety: the Supadata path asks for existing captions only, which costs 1 credit, plus 1 credit
for metadata. It switches to AI transcription (about 2 credits per minute) only when you pass
`--ai-transcript`. Errors are handled like this:
- **Rate limit:** retried once.
- **Quota used up:** the run stops with exit code 5 and is never retried.

## Install

Pick one:

- **Claude Code:** run `/plugin marketplace add SlicelessBread/media-watch`, then `/plugin install media-watch@media-watch`.
- **claude.ai:** download `media-watch.plugin` from the
  [latest release](https://github.com/SlicelessBread/media-watch/releases/latest) and upload it in
  Customize → Plugins. You can also build it yourself with `bash scripts/build_plugin.sh`.

Then:

1. Dependencies are installed on demand. The first time the skill runs in a session, it installs:
   ```bash
   pip install -q faster-whisper==1.2.1 av==15.1.0 yt-dlp supadata
   ```
   It also needs ffmpeg on PATH. `av` is pinned because newer PyAV breaks faster-whisper 1.2.1.
2. Optional, for blocked links: create a free Supadata account. Then add the API key either way:
   - **Claude cloud sessions:** as a network secret for host `api.supadata.ai`, header `x-api-key`. The key never enters the container.
   - **Anywhere else:** in the `SUPADATA_API_KEY` environment variable.
   - **Or connect the [Supadata MCP](https://supadata.ai)**: the skill falls back to it when the script can't reach Supadata (always with `mode: "native"`).

## Use

Ask Claude to "watch", "listen to", "transcribe" or "chapter" a file or URL.

CLI:

```bash
python3 skills/media-watch/scripts/mw.py <path-or-url> [--lang it] [--model medium] \
  [--start MM:SS --end MM:SS] [--frames N] [--width PX] [--no-audio] [--remote] [--ai-transcript]
```

`meta.json` is printed on stdout, and every artifact lands in the workdir:
- `transcript.{md,txt,json}`
- `frames/`, `sheet.jpg` and `scenes.json`
- for blocked links: `thumbs/` and `description_chapters.json`

Exit codes:

| Code | Meaning |
|---|---|
| 0 | ok |
| 2 | bad input |
| 3 | missing dependency |
| 4 | Supadata auth |
| 5 | Supadata quota |
| 6 | IO |

## Develop

```bash
pip install -r requirements.txt pytest   # plus ffmpeg on PATH
python3 -m pytest            # all tests (Whisper "slow" tests download the tiny model)
python3 -m pytest -m "not slow"
```

Design notes: [docs/design.md](docs/design.md).

## License

MIT, see [LICENSE](LICENSE).

## Releasing

Bump `version` in `.claude-plugin/plugin.json` (and update `.github/release-notes.md`), then push to `main`.
The `release` workflow builds `media-watch.plugin` and publishes `v<version>` if it doesn't exist yet.
