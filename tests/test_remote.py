import json

import pytest

import remote


def fake_get(responses, calls):
    def _get(url, timeout=60):
        calls.append(url)
        status, body = responses.pop(0)
        return status, json.dumps(body).encode() if not isinstance(body, bytes) else body
    return _get


def test_native_mode_default(monkeypatch):
    calls = []
    monkeypatch.setattr(remote, "_get", fake_get(
        [(200, {"lang": "it", "content": [{"text": "Ciao", "offset": 1500, "duration": 2000}]})], calls))
    r = remote.supadata_transcript("https://youtu.be/9FPFmlDNkso", lang="it")
    assert "mode=native" in calls[0] and "lang=it" in calls[0]
    assert r["segments"] == [{"start": 1.5, "end": 3.5, "text": "Ciao"}]
    assert r["source"] == "supadata-captions"


def test_ai_mode_only_when_asked(monkeypatch):
    calls = []
    monkeypatch.setattr(remote, "_get", fake_get([(200, {"content": []})], calls))
    remote.supadata_transcript("https://youtu.be/9FPFmlDNkso", ai=True)
    assert "mode=auto" in calls[0]


@pytest.mark.parametrize("code", [402, 429])
def test_supadata_quota_raises(monkeypatch, code):
    calls = []
    monkeypatch.setattr(remote, "_get", fake_get([(code, {"error": "limit"})], calls))
    with pytest.raises(remote.QuotaError, match="resets monthly"):
        remote.supadata_transcript("https://youtu.be/9FPFmlDNkso")
    assert len(calls) == 1


def test_supadata_auth_raises(monkeypatch):
    monkeypatch.setattr(remote, "_get", fake_get([(401, {})], []))
    with pytest.raises(remote.AuthError):
        remote.supadata_metadata("https://youtu.be/9FPFmlDNkso")


def test_supadata_202_polls(monkeypatch):
    calls, sleeps = [], []
    monkeypatch.setattr(remote, "_get", fake_get([
        (202, {"jobId": "job1"}),
        (200, {"status": "active"}),
        (200, {"status": "completed", "lang": "it",
               "content": [{"text": "fine", "offset": 0, "duration": 1000}]}),
    ], calls))
    r = remote.supadata_transcript("https://youtu.be/9FPFmlDNkso", sleep=sleeps.append)
    assert calls[1].endswith("/transcript/job1") and len(calls) == 3
    assert sleeps == [3, 3]
    assert r["segments"][0]["text"] == "fine"


def test_supadata_202_gives_up(monkeypatch):
    monkeypatch.setattr(remote, "_get", fake_get(
        [(202, {"jobId": "j"})] + [(200, {"status": "active"})] * 200, []))
    with pytest.raises(remote.RemoteError, match="still running"):
        remote.supadata_transcript("https://youtu.be/9FPFmlDNkso", sleep=lambda s: None)


def test_parse_chapters_valid():
    desc = "Intro text\n0:00 Intro\n01:30 - Setup\n(12:05) Demo\n1:02:03 Outro\nthanks"
    ch = remote.parse_description_chapters(desc)
    assert [c["start"] for c in ch] == [0, 90, 725, 3723]
    assert ch[1]["title"] == "Setup"


@pytest.mark.parametrize("desc", ["0:00 Only one", "0:30 A\n1:00 B", "", None, "0:00 A\n5:00 B\n2:00 C"])
def test_parse_chapters_rejects(desc):
    assert remote.parse_description_chapters(desc) == []


def test_get_network_error_is_remote_error(monkeypatch):
    import http.client

    def boom(*a, **k):
        raise http.client.RemoteDisconnected("closed")
    monkeypatch.setattr(remote.urllib.request, "urlopen", boom)
    with pytest.raises(remote.RemoteError, match="network error"):
        remote.supadata_metadata("https://youtu.be/9FPFmlDNkso")


def test_thumbnails_survive_connection_reset(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise ConnectionResetError("reset")
    monkeypatch.setattr(remote.urllib.request, "urlopen", boom)
    assert remote.fetch_thumbnails("9FPFmlDNkso", tmp_path) == []
