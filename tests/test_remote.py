import pytest
import requests
from supadata import Metadata, SupadataError, Transcript, TranscriptChunk
from supadata.types import BatchJob

import remote
from media import MissingDep

URL = "https://youtu.be/9FPFmlDNkso"


def http_error(code):
    resp = requests.Response()
    resp.status_code = code
    err = SupadataError(error="x", message=f"HTTP {code}", details="")
    err.__cause__ = requests.HTTPError(response=resp)
    return err


class FakeClient:
    def __init__(self, transcript=None, polls=(), metadata=None):
        self.calls = []
        self._transcript = transcript
        self._polls = list(polls)
        self._metadata = metadata

    def _ret(self, value):
        if isinstance(value, BaseException):
            raise value
        return value

    def transcript(self, **kw):
        self.calls.append(("transcript", kw))
        return self._ret(self._transcript)

    def _request(self, method, path, **kw):
        self.calls.append(("poll", path))
        return self._ret(self._polls.pop(0))

    def metadata(self, url):
        self.calls.append(("metadata", url))
        return self._ret(self._metadata)


@pytest.fixture
def fake(monkeypatch):
    holder = {}

    def install(**kw):
        holder["c"] = FakeClient(**kw)
        monkeypatch.setattr(remote, "_client", lambda: holder["c"])
        return holder["c"]
    return install


def test_native_mode_default(fake):
    c = fake(transcript=Transcript(content=[TranscriptChunk(text="Ciao", offset=1500, duration=2000, lang="it")],
                                   lang="it", available_langs=["it"]))
    r = remote.supadata_transcript(URL, lang="it")
    assert c.calls == [("transcript", {"url": URL, "lang": "it", "text": False, "mode": "native"})]
    assert r["segments"] == [{"start": 1.5, "end": 3.5, "text": "Ciao"}]
    assert r["source"] == "supadata-captions" and r["language"] == "it"


def test_lang_auto_not_sent(fake):
    c = fake(transcript=Transcript(content=[], lang="it", available_langs=[]))
    remote.supadata_transcript(URL, lang="auto")
    assert c.calls[0][1]["lang"] is None


def test_ai_mode_only_when_asked(fake):
    c = fake(transcript=Transcript(content=[], lang="it", available_langs=[]))
    r = remote.supadata_transcript(URL, ai=True)
    assert c.calls[0][1]["mode"] == "auto" and r["source"] == "supadata-ai"


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr(remote, "RATE_LIMIT_WAIT_S", 0)


def test_supadata_402_quota_no_retry(fake):
    c = fake(transcript=http_error(402))
    with pytest.raises(remote.QuotaError, match="resets monthly"):
        remote.supadata_transcript(URL)
    assert len(c.calls) == 1


def test_supadata_429_retries_once_then_quota(fake):
    c = fake(transcript=http_error(429))
    with pytest.raises(remote.QuotaError, match="resets monthly"):
        remote.supadata_transcript(URL)
    assert len(c.calls) == 2


def test_supadata_429_rate_limit_recovers(fake):
    c = fake(transcript=Transcript(content=[TranscriptChunk(text="ok", offset=0, duration=1, lang="it")],
                                   lang="it", available_langs=[]))
    real = c.transcript
    state = {"n": 0}

    def flaky(**kw):
        state["n"] += 1
        if state["n"] == 1:
            c.calls.append(("transcript", kw))
            raise http_error(429)
        return real(**kw)
    c.transcript = flaky
    r = remote.supadata_transcript(URL)
    assert r["segments"][0]["text"] == "ok" and len(c.calls) == 2


def test_supadata_auth_raises(fake):
    fake(metadata=http_error(401))
    with pytest.raises(remote.AuthError):
        remote.supadata_metadata(URL)


def test_transcript_unavailable_is_empty(fake):
    fake(transcript=SupadataError(error="transcript-unavailable", message="No Transcript", details=""))
    r = remote.supadata_transcript(URL)
    assert r["segments"] == [] and r["source"] == "supadata-captions"


def test_supadata_202_polls(fake):
    sleeps = []
    c = fake(transcript=BatchJob(job_id="job1"), polls=[
        {"status": "active"},
        {"status": "completed", "lang": "it", "content": [{"text": "fine", "offset": 0, "duration": 1000}]},
    ])
    r = remote.supadata_transcript(URL, sleep=sleeps.append)
    assert [x for x in c.calls if x[0] == "poll"] == [("poll", "/transcript/job1")] * 2
    assert sleeps == [3, 3] and r["segments"][0]["text"] == "fine"


def test_supadata_202_gives_up(fake):
    fake(transcript=BatchJob(job_id="j"), polls=[{"status": "active"}] * 200)
    with pytest.raises(remote.RemoteError, match="still running"):
        remote.supadata_transcript(URL, sleep=lambda s: None)


def test_network_error_is_remote_error(fake):
    fake(metadata=requests.ConnectionError("reset"))
    with pytest.raises(remote.RemoteError, match="request failed"):
        remote.supadata_metadata(URL)


def test_metadata_as_dict(fake):
    fake(metadata=Metadata(platform="youtube", type="video", id="9FPFmlDNkso", url=URL, title="T",
                           description="0:00 A\n1:00 B", author=None, stats=None,
                           media={"type": "video", "duration": 734}, tags=[],
                           created_at=__import__("datetime").datetime(2025, 9, 1, 12, 0),
                           additional_data=None))
    md = remote.supadata_metadata(URL)
    assert md["title"] == "T" and md["description"].startswith("0:00")
    assert md["created_at"].startswith("2025-09-01")
    __import__("json").dumps(md)  # must be serialisable into meta.json


def test_missing_sdk_is_missing_dep(monkeypatch):
    import builtins
    real = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "supadata":
            raise ImportError("no supadata")
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(MissingDep):
        remote.supadata_metadata(URL)


def test_thumbnails_survive_connection_reset(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise ConnectionResetError("reset")
    monkeypatch.setattr(remote.urllib.request, "urlopen", boom)
    assert remote.fetch_thumbnails("9FPFmlDNkso", tmp_path) == []


def test_parse_chapters_valid():
    desc = "Intro text\n0:00 Intro\n01:30 - Setup\n(12:05) Demo\n1:02:03 Outro\nthanks"
    ch = remote.parse_description_chapters(desc)
    assert [c["start"] for c in ch] == [0, 90, 725, 3723]
    assert ch[1]["title"] == "Setup"


@pytest.mark.parametrize("desc", ["0:00 Only one", "0:30 A\n1:00 B", "", None, "0:00 A\n5:00 B\n2:00 C"])
def test_parse_chapters_rejects(desc):
    assert remote.parse_description_chapters(desc) == []


def _implicit_http_error(code):
    """Mimic the SDK failing to build SupadataError: TypeError with HTTPError in __context__."""
    resp = requests.Response()
    resp.status_code = code
    try:
        try:
            raise requests.HTTPError(response=resp)
        except requests.HTTPError:
            raise TypeError("SupadataError.__init__() missing 'details'")
    except TypeError as e:
        return e


def test_status_found_in_context_429_retries_then_quota(fake):
    c = fake(transcript=_implicit_http_error(429))
    with pytest.raises(remote.QuotaError):
        remote.supadata_transcript(URL)
    assert len(c.calls) == 2


def test_status_found_in_context_401_is_auth(fake):
    fake(metadata=_implicit_http_error(401))
    with pytest.raises(remote.AuthError):
        remote.supadata_metadata(URL)


class _Resp:
    def __init__(self, data, ctype="image/jpeg"):
        self._data, self.headers = data, __import__("email.message").message.Message()
        self.headers["Content-Type"] = ctype

    def read(self, n=-1):
        return self._data if n < 0 else self._data[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_fetch_image_ok(monkeypatch, tmp_path):
    monkeypatch.setattr(remote.urllib.request, "urlopen", lambda u, timeout=30: _Resp(b"j" * 5000))
    assert remote.fetch_image("https://cdn.example/c.jpg", tmp_path / "t" / "cover.jpg")
    assert (tmp_path / "t" / "cover.jpg").stat().st_size == 5000


@pytest.mark.parametrize("url,resp", [
    (None, None), ("http://insecure/c.jpg", None), ("file:///etc/passwd", None),
    ("https://x/c.jpg", _Resp(b"<html>" * 1000, "text/html")),
    ("https://x/c.jpg", _Resp(b"tiny")),
])
def test_fetch_image_rejects(monkeypatch, tmp_path, url, resp):
    monkeypatch.setattr(remote.urllib.request, "urlopen", lambda u, timeout=30: resp)
    assert remote.fetch_image(url, tmp_path / "cover.jpg") is None
    assert not (tmp_path / "cover.jpg").exists()
