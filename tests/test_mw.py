import json
import sys

import pytest

import fetch
import mw
import remote


def run(capsys, *argv):
    code = mw.main([str(a) for a in argv])
    out = capsys.readouterr().out
    return code, json.loads(out)


@pytest.mark.slow
def test_mw_audio_only(media, tmp_path, capsys):
    code, meta = run(capsys, media["tone"], "--workdir", tmp_path, "--model", "tiny")
    assert code == 0
    assert meta["frames"] == [] and meta["sheet"] is None
    assert meta["probe"]["has_video"] is False
    assert meta["transcript"] is not None and (tmp_path / "transcript.md").exists()


def test_mw_silent_video(media, tmp_path, capsys):
    code, meta = run(capsys, media["silent"], "--workdir", tmp_path)
    assert code == 0
    assert len(meta["frames"]) == 20 and meta["sheet"]
    assert meta["transcript"] is None and "silent" in meta["skipped_audio_reason"]
    assert json.loads((tmp_path / "meta.json").read_text())["schema"] == 1


def test_mw_path_with_spaces(media, tmp_path, capsys):
    code, meta = run(capsys, media["spaced"], "--workdir", tmp_path / "w d", "--no-audio", "--frames", "4")
    assert code == 0 and len(meta["frames"]) == 4
    assert meta["skipped_audio_reason"] == "--no-audio"


def test_mw_window(media, tmp_path, capsys):
    code, meta = run(capsys, media["clip"], "--workdir", tmp_path, "--no-audio",
                     "--frames", "4", "--start", "0:04", "--end", "0:08")
    assert code == 0 and all(4 <= f["t"] <= 8 for f in meta["frames"])


def test_mw_missing_file_exit_2(tmp_path, capsys):
    code, out = run(capsys, tmp_path / "nope.mp4", "--workdir", tmp_path)
    assert code == 2 and "not found" in out["error"]


def _blocked(monkeypatch):
    monkeypatch.setattr(mw.fetch, "resolve", lambda i, w: fetch.BlockedLink(
        i, "youtube", "9FPFmlDNkso", "Sign in to confirm you're not a bot"))

    def thumbs(vid, outdir):
        from pathlib import Path
        Path(outdir).mkdir(parents=True, exist_ok=True)
        p = Path(outdir) / "hq1.jpg"
        p.write_bytes(b"x")
        return [str(p)]
    monkeypatch.setattr(mw.remote, "fetch_thumbnails", thumbs)
    monkeypatch.setattr(mw.remote, "supadata_metadata", lambda u: {
        "title": "Questo Agente AI", "description": "0:00 Intro\n2:10 Demo", "media": {"duration": 600}})


def test_mw_blocked_link_no_captions(monkeypatch, tmp_path, capsys):
    _blocked(monkeypatch)
    monkeypatch.setattr(mw.remote, "supadata_transcript",
                        lambda u, lang=None, ai=False: {"segments": [], "language": None})
    code, meta = run(capsys, "https://youtu.be/9FPFmlDNkso", "--workdir", tmp_path)
    assert code == 0 and meta["source"] == "remote"
    assert meta["thumbnails"] == ["thumbs/hq1.jpg"]
    assert [c["title"] for c in meta["description_chapters"]] == ["Intro", "Demo"]
    assert meta["transcript"] is None
    assert any("--ai-transcript" in h and "2 credits" in h for h in meta["hints"])


def test_mw_blocked_link_with_captions(monkeypatch, tmp_path, capsys):
    _blocked(monkeypatch)
    seen = {}

    def tr(u, lang=None, ai=False):
        seen["ai"] = ai
        return {"segments": [{"start": 0, "end": 2, "text": "Ciao"}], "language": "it",
                "source": "supadata-captions"}
    monkeypatch.setattr(mw.remote, "supadata_transcript", tr)
    code, meta = run(capsys, "https://youtu.be/9FPFmlDNkso", "--workdir", tmp_path)
    assert code == 0 and seen["ai"] is False
    assert meta["transcript"]["source"] == "supadata-captions"
    assert "[00:00] Ciao" in (tmp_path / "transcript.txt").read_text()


def test_mw_quota_exit_5(monkeypatch, tmp_path, capsys):
    _blocked(monkeypatch)

    def boom(u):
        raise remote.QuotaError("Supadata free quota used up; resets monthly.")
    monkeypatch.setattr(mw.remote, "supadata_metadata", boom)
    code, out = run(capsys, "https://youtu.be/9FPFmlDNkso", "--workdir", tmp_path)
    assert code == 5 and "resets monthly" in out["error"]


def test_mw_missing_ytdlp_exit_3(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(fetch.shutil, "which", lambda b: None)
    code, out = run(capsys, "https://vimeo.com/1", "--workdir", tmp_path)
    assert code == 3 and "pip install" in out["error"]


def test_mw_missing_whisper_exit_3(monkeypatch, media, tmp_path, capsys):
    import builtins
    real = builtins.__import__

    def fake(name, *a, **k):
        if name == "faster_whisper":
            raise ImportError("no faster_whisper")
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", fake)
    code, out = run(capsys, media["clip"], "--workdir", tmp_path, "--frames", "2")
    assert code == 3 and "faster-whisper" in out["error"]


def test_mw_cli_subprocess(media, tmp_path):
    import subprocess
    script = mw.__file__
    r = subprocess.run([sys.executable, script, str(media["spaced"]), "--workdir", str(tmp_path),
                        "--no-audio", "--frames", "3"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert len(json.loads(r.stdout)["frames"]) == 3


def test_mw_rerun_clears_stale_frames(media, tmp_path, capsys):
    run(capsys, media["clip"], "--workdir", tmp_path, "--no-audio", "--frames", "6")
    code, meta = run(capsys, media["clip"], "--workdir", tmp_path, "--no-audio", "--frames", "3")
    assert code == 0
    assert sorted(p.name for p in (tmp_path / "frames").iterdir()) == ["f_001.jpg", "f_002.jpg", "f_003.jpg"]


def test_mw_never_clears_foreign_folder(media, tmp_path, capsys):
    (tmp_path / "chapters.md").write_text("mine")
    run(capsys, media["clip"], "--workdir", tmp_path, "--no-audio", "--frames", "2")
    assert (tmp_path / "chapters.md").read_text() == "mine"


def test_slug_distinguishes_same_stem(tmp_path):
    assert mw.slug(str(tmp_path / "a" / "clip.mp4")) != mw.slug(str(tmp_path / "b" / "clip.mp4"))
    assert mw.slug("https://youtu.be/9FPFmlDNkso").startswith("9fpfmldnkso-")


def test_mw_metadata_error_keeps_fallback(monkeypatch, tmp_path, capsys):
    _blocked(monkeypatch)

    def bad(u):
        raise remote.RemoteError("Supadata HTTP 404: not found")
    monkeypatch.setattr(mw.remote, "supadata_metadata", bad)
    monkeypatch.setattr(mw.remote, "supadata_transcript",
                        lambda u, lang=None, ai=False: {"segments": [], "language": None})
    code, meta = run(capsys, "https://youtu.be/9FPFmlDNkso", "--workdir", tmp_path)
    assert code == 0 and meta["thumbnails"] == ["thumbs/hq1.jpg"]
    assert any("metadata unavailable" in h for h in meta["hints"])


def test_mw_missing_sdk_exit_3(monkeypatch, tmp_path, capsys):
    from media import MissingDep
    _blocked(monkeypatch)

    def no_sdk(u):
        raise MissingDep("supadata SDK not installed")
    monkeypatch.setattr(mw.remote, "supadata_metadata", no_sdk)
    code, out = run(capsys, "https://youtu.be/9FPFmlDNkso", "--workdir", tmp_path)
    assert code == 3 and "supadata" in out["error"]


def test_mw_width_flag(media, tmp_path, capsys):
    code, meta = run(capsys, media["clip"], "--workdir", tmp_path, "--no-audio", "--frames", "1",
                     "--width", "200")
    assert code == 0
    assert m_probe_width(tmp_path / "frames" / "f_001.jpg") == 200


def m_probe_width(path):
    import media as m
    return m.probe(path)["width"]


def test_mw_width_out_of_range(media, tmp_path):
    with pytest.raises(SystemExit):
        mw.main([str(media["clip"]), "--workdir", str(tmp_path), "--width", "50"])


def test_mw_cover_for_non_youtube(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(mw.fetch, "resolve", lambda i, w: fetch.BlockedLink(
        i, "tiktok", None, "blocked"))
    monkeypatch.setattr(mw.remote, "supadata_metadata", lambda u: {
        "title": "tt", "media": {"duration": 30, "thumbnail_url": "https://cdn.example/c.jpg"}})
    seen = {}

    def img(url, out):
        from pathlib import Path
        seen["url"] = url
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_bytes(b"x")
        return out
    monkeypatch.setattr(mw.remote, "fetch_image", img)
    monkeypatch.setattr(mw.remote, "supadata_transcript",
                        lambda u, lang=None, ai=False: {"segments": [], "language": None})
    code, meta = run(capsys, "https://www.tiktok.com/@a/video/1", "--workdir", tmp_path)
    assert code == 0 and meta["thumbnails"] == ["thumbs/cover.jpg"]
    assert seen["url"] == "https://cdn.example/c.jpg"
