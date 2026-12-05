import json
from collections import deque

import pytest
import requests

from roulette.caselist import Caselist, UpstreamError


class FakeSession:
    def __init__(self, status=200, payload=None, body=None):
        self.headers, self.cookies, self.calls = {}, requests.cookies.RequestsCookieJar(), []
        self.status, self.payload, self.body = status, payload, body

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        r = requests.Response()
        r.status_code = self.status
        r._content = self.body if self.body is not None else json.dumps(self.payload).encode()
        r._content_consumed = True
        return r


def test_search_preserves_real_upstream_fields_and_caches():
    session = FakeSession(payload=[{"type": "file", "title": "Chips", "snippet": "<b>Export</b> controls &amp; chips",
                                    "path": "hspolicy26/School/AB", "download_path": "hspolicy26/source.docx"}])
    c = Caselist(session)
    results = c.search('"export controls"', "hspolicy26")
    assert results["results"][0]["snippet"] == "Export controls & chips"
    assert results["results"][0]["download_path"] == "hspolicy26/source.docx"
    assert session.calls[0][2]["params"] == {"q": '"export controls"', "shard": "hspolicy26"}
    assert c.search('"export controls"', "hspolicy26")["cached"]
    assert len(session.calls) == 1


def test_auth_and_limits_are_actionable():
    c = Caselist(FakeSession(status=401, payload={"message": "Unauthorized"}))
    with pytest.raises(UpstreamError, match="Sign in") as error:
        c.search("chips", "hspolicy26")
    assert error.value.status == 401
    times = deque()
    for _ in range(4):
        c.limit(times, 4, "search")
    with pytest.raises(UpstreamError, match="limit reached"):
        c.limit(times, 4, "search")
    with pytest.raises(UpstreamError, match="characters"):
        c.search("chips*", "hspolicy26")


def test_login_download_and_path_protection():
    session = FakeSession(payload={"token": "example-session"})
    c = Caselist(session)
    assert c.login("user", "password")["connected"]
    assert session.cookies.get("caselist_token") == "example-session"
    session.body = b"example bytes"
    assert c.download("hspolicy26/source.txt") == ("source.txt", b"example bytes")
    for path in ("../secret.txt", "/absolute.txt", "https://evil.example/file.txt", "folder\\secret.txt", "source.zip"):
        with pytest.raises(UpstreamError):
            c.download(path)
    c.logout()
    assert not c.connected and len(session.cookies) == 0
