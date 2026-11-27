import subprocess

import pytest

import fetch


@pytest.mark.parametrize("url,vid", [
    ("https://www.youtube.com/watch?v=9FPFmlDNkso", "9FPFmlDNkso"),
    ("https://youtu.be/9FPFmlDNkso?t=10", "9FPFmlDNkso"),
    ("https://youtube.com/shorts/9FPFmlDNkso", "9FPFmlDNkso"),
    ("https://www.youtube.com/embed/9FPFmlDNkso", "9FPFmlDNkso"),
    ("https://m.youtube.com/watch?v=9FPFmlDNkso&list=x", "9FPFmlDNkso"),
    ("https://vimeo.com/123", None),
    ("https://www.youtube.com/watch?v=short", None),
])
def test_youtube_id_variants(url, vid):
    assert fetch.youtube_id(url) == vid


def test_resolve_local(media, tmp_path):
    r = fetch.resolve(str(media["spaced"]), tmp_path)
    assert isinstance(r, fetch.Local) and r.path.endswith("my clip with spaces.mp4")


def test_resolve_missing_file(tmp_path):
    with pytest.raises(fetch.FetchError):
        fetch.resolve("/nope/x.mp4", tmp_path)


def _stub_run(rc, stdout="", stderr=""):
    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, rc, stdout, stderr)
    return run


def test_resolve_blocked_on_bot_error(monkeypatch, tmp_path):
    monkeypatch.setattr(fetch.shutil, "which", lambda b: "/usr/bin/yt-dlp")
    monkeypatch.setattr(fetch.subprocess, "run", _stub_run(
        1, stderr="ERROR: [youtube] 9FPFmlDNkso: Sign in to confirm you’re not a bot."))
    r = fetch.resolve("https://www.youtube.com/watch?v=9FPFmlDNkso", tmp_path)
    assert isinstance(r, fetch.BlockedLink)
    assert r.platform == "youtube" and r.video_id == "9FPFmlDNkso"


def test_resolve_other_error_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(fetch.shutil, "which", lambda b: "/usr/bin/yt-dlp")
    monkeypatch.setattr(fetch.subprocess, "run", _stub_run(1, stderr="ERROR: Unsupported URL"))
    with pytest.raises(fetch.FetchError, match="Unsupported"):
        fetch.resolve("https://example.com/page", tmp_path)


def test_resolve_download_ok(monkeypatch, tmp_path, media):
    monkeypatch.setattr(fetch.shutil, "which", lambda b: "/usr/bin/yt-dlp")
    monkeypatch.setattr(fetch.subprocess, "run", _stub_run(0, stdout=f"My Title\n{media['clip']}\n"))
    r = fetch.resolve("https://vimeo.com/1", tmp_path)
    assert isinstance(r, fetch.Local) and r.source == "download" and r.title == "My Title"


def test_resolve_timeout_is_blocked(monkeypatch, tmp_path):
    monkeypatch.setattr(fetch.shutil, "which", lambda b: "/usr/bin/yt-dlp")

    def slow(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
    monkeypatch.setattr(fetch.subprocess, "run", slow)
    r = fetch.resolve("https://youtu.be/9FPFmlDNkso", tmp_path, timeout=5)
    assert isinstance(r, fetch.BlockedLink) and "timed out" in r.reason
