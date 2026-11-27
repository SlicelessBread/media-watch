import json

import pytest

import outputs
import media as m

SEGS = [
    {"start": 0.0, "end": 9.5, "text": "Ciao a tutti."},
    {"start": 10.0, "end": 17.9, "text": "Oggi parliamo di video."},
    {"start": 18.2, "end": 25.0, "text": "Sarebbe figo."},
    {"start": 31.0, "end": 40.0, "text": "Nuovo paragrafo."},
    {"start": 3725.0, "end": 3730.0, "text": "Dopo un'ora."},
]


def test_write_transcript_formats(tmp_path):
    paths = outputs.write_transcript({"language": "it", "segments": SEGS}, tmp_path)
    txt = (tmp_path / "transcript.txt").read_text()
    assert "[00:18] Sarebbe figo." in txt
    assert "[1:02:05] Dopo un'ora." in txt
    md = (tmp_path / "transcript.md").read_text()
    assert "**[00:00]** Ciao a tutti. Oggi parliamo di video. Sarebbe figo." in md
    assert "**[00:31]** Nuovo paragrafo." in md
    assert json.loads((tmp_path / "transcript.json").read_text())["language"] == "it"
    assert set(paths) == {"json", "txt", "md"}


@pytest.mark.slow
def test_transcribe_smoke(media, tmp_path):
    import transcribe
    wav = m.extract_audio(media["tone"], tmp_path / "a.wav")
    r = transcribe.transcribe(wav, model="tiny")
    assert set(r) >= {"language", "probability", "model", "segments"}
    assert isinstance(r["segments"], list)
