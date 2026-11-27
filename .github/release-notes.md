Let Claude watch and listen to any video, audio file or link: transcript, keyframes, contact sheet, scene cuts and chapters.

**Install**
- Claude Code: `/plugin marketplace add SlicelessBread/media-watch`, then `/plugin install media-watch@media-watch`
- claude.ai: upload `media-watch.plugin` (below) in Customize → Plugins

**In this release**
- Supadata calls go through the official Python SDK. The mode is always explicit: captions only unless `--ai-transcript`.
- Rate limits (429) are retried once. Quota errors stop with exit code 5.
- Blocked TikTok, Instagram and X links get the platform's cover image, at no extra credit.
- New `--width` flag for small on-screen text. Frames are never upscaled beyond the source.
- CI runs on Python 3.10 and 3.13.
