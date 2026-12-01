import hashlib
import io
import urllib.error

import pytest

from hatch_prebuilt import download


def test_http_get_retries(monkeypatch):
    calls = []

    def urlopen(request, timeout):
        calls.append(request.get_header("User-agent"))
        if len(calls) < 3:
            raise urllib.error.URLError("reset")
        return io.BytesIO(b"ok")

    monkeypatch.setattr(download.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(download.time, "sleep", lambda seconds: None)
    assert download.http_get("https://example.com/x") == b"ok"
    assert calls == [download.USER_AGENT] * 3


def test_http_get_gives_up(monkeypatch):
    def urlopen(request, timeout):
        raise TimeoutError("slow")

    monkeypatch.setattr(download.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(download.time, "sleep", lambda seconds: None)
    with pytest.raises(RuntimeError, match="failed to download https://example.com/x: slow"):
        download.http_get("https://example.com/x", attempts=2)


def test_cached_download(tmp_path, monkeypatch):
    fetched = []
    monkeypatch.setattr(download, "http_get", lambda url: fetched.append(url) or b"data")
    path = tmp_path / "a" / "b"
    assert download.cached_download("https://x/b", path) == b"data"
    assert download.cached_download("https://x/b", path) == b"data"
    assert fetched == ["https://x/b"]


def test_check_sha512():
    download.check_sha512(b"x", hashlib.sha512(b"x").hexdigest().upper(), "x")
    with pytest.raises(ValueError, match="does not match"):
        download.check_sha512(b"y", hashlib.sha512(b"x").hexdigest(), "y")
