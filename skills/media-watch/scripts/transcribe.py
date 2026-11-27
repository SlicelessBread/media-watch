"""Local transcription with faster-whisper (CPU, int8)."""
from __future__ import annotations

import sys


class MissingDep(RuntimeError):
    pass


def transcribe(wav: str, model: str = "small", lang: str | None = None,
               offset: float = 0.0) -> dict:
    """Return {language, probability, model, segments:[{start,end,text}]}.

    `offset` shifts timestamps so a windowed clip maps to the original timeline.
    """
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:  # pragma: no cover - environment dependent
        raise MissingDep("faster-whisper not installed: pip install faster-whisper==1.2.1 av==15.1.0") from e

    if lang in (None, "", "auto"):
        lang = None
    if lang and lang != "en" and model.endswith(".en"):
        model = model[:-3]

    wm = WhisperModel(model, device="cpu", compute_type="int8")
    segs, info = wm.transcribe(str(wav), language=lang, vad_filter=True, beam_size=5)
    segments = []
    for s in segs:
        text = s.text.strip()
        if text:
            segments.append({"start": round(s.start + offset, 2),
                             "end": round(s.end + offset, 2), "text": text})
            print(f"[transcribe] {s.end + offset:.1f}s", file=sys.stderr)
    return {"language": info.language, "probability": round(info.language_probability, 3),
            "model": model, "segments": segments}
