"""Offline tests for the shared backoff helper (no network)."""

import pytest
import requests

from academia_core.http import Throttle, get_with_backoff


class FakeResponse:
    def __init__(self, status_code, json_data=None):
        self.status_code = status_code
        self._json = json_data or {}

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            err = requests.HTTPError(f"{self.status_code}")
            err.response = self
            raise err


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def get(self, url, **kwargs):
        self.calls += 1
        return self.responses.pop(0)


def test_retries_on_429_then_succeeds():
    session = FakeSession([FakeResponse(429), FakeResponse(429),
                           FakeResponse(200, {"ok": True})])
    sleeps = []
    r = get_with_backoff("https://x.test/api", session=session,
                         sleep=sleeps.append)
    assert r.json() == {"ok": True}
    assert session.calls == 3
    assert len(sleeps) == 2
    assert sleeps[1] > sleeps[0]        # exponential backoff


def test_retries_on_5xx():
    session = FakeSession([FakeResponse(503), FakeResponse(200)])
    r = get_with_backoff("https://x.test", session=session, sleep=lambda _: None)
    assert r.status_code == 200


def test_non_retryable_error_raises_immediately():
    session = FakeSession([FakeResponse(404)])
    with pytest.raises(requests.HTTPError):
        get_with_backoff("https://x.test", session=session, sleep=lambda _: None)
    assert session.calls == 1


def test_exhausted_retries_raise():
    session = FakeSession([FakeResponse(429)] * 3)
    with pytest.raises(requests.HTTPError):
        get_with_backoff("https://x.test", session=session, tries=3,
                         sleep=lambda _: None)
    assert session.calls == 3


def test_user_agent_header_sent(monkeypatch):
    captured = {}

    class S:
        def get(self, url, params=None, headers=None, timeout=None):
            captured.update(headers or {})
            return FakeResponse(200)

    get_with_backoff("https://x.test", session=S())
    assert "academia-core" in captured.get("User-Agent", "")


def test_throttle_no_delay_is_instant():
    t = Throttle(delay=0.0)
    t.wait()
    t.wait()      # must not block
