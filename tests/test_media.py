import media as m


def test_probe_audio_only(media):
    info = m.probe(media["tone"])
    assert info["has_video"] is False
    assert info["has_audio"] is True
    assert 3.5 < info["duration"] < 4.5


def test_probe_silent(media):
    assert m.probe(media["silent"])["is_silent"] is True
    assert m.probe(media["clip"])["is_silent"] is False


def test_frame_budget():
    assert [m.frame_budget(d) for d in (5, 120, 400, 3600)] == [20, 30, 45, 60]


def test_extract_frames_count_and_monotonic_ts(media, tmp_path):
    frames = m.extract_frames(media["clip"], tmp_path / "frames", 8)
    assert len(frames) == 8
    ts = [t for _, t in frames]
    assert ts == sorted(ts) and ts[0] > 0 and ts[-1] < 10
    assert (tmp_path / "frames" / "f_001.jpg").exists()


def test_contact_sheet_none_when_no_frames(tmp_path):
    assert m.contact_sheet(tmp_path / "nothing", tmp_path / "sheet.jpg") is None


def test_contact_sheet_builds(media, tmp_path):
    m.extract_frames(media["clip"], tmp_path / "frames", 7)
    assert m.contact_sheet(tmp_path / "frames", tmp_path / "sheet.jpg")


def test_scene_cuts_returns_floats(media):
    cuts = m.scene_cuts(media["clip"])
    assert all(isinstance(c, float) for c in cuts)


def test_extract_audio(media, tmp_path):
    wav = m.extract_audio(media["tone"], tmp_path / "a.wav")
    info = m.probe(wav)
    assert info["has_audio"] and not info["has_video"]


def test_extract_frames_never_upscales(media, tmp_path):
    frames = m.extract_frames(media["clip"], tmp_path / "frames", 1, width=1280)
    assert m.probe(tmp_path / "frames" / frames[0][0])["width"] == 320  # source is 320 px wide
