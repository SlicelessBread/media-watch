Let Claude watch and listen to any video, audio file or link: transcript, keyframes, contact sheet, scene cuts and chapters.

**Install**
- Claude Code: `/plugin marketplace add SlicelessBread/media-watch`, then `/plugin install media-watch@media-watch`
- claude.ai: upload `media-watch.plugin` (below) in Customize → Plugins

**In this release**
- Supadata MCP fallback: when the script can't reach Supadata (no key, SDK missing or network blocked, as in the claude.ai sandbox) and the Supadata MCP is connected, the skill gets the transcript through the MCP. It always passes `mode: "native"`, so it never spends AI credits without asking.
