import pytest

from twalert.data.http import FetchError
from twalert.intraday import quotes as Q


class _Bad:
    def json(self):
        raise ValueError("Expecting value")


class _Good:
    def json(self):
        return {"msgArray": [{"c": "t00", "z": "100", "y": "99", "d": "20261221"}]}


def test_mis_retries_non_json(monkeypatch):
    seq = [_Bad(), _Good()]
    monkeypatch.setattr(Q, "get", lambda *a, **k: seq.pop(0))
    monkeypatch.setattr(Q.time, "sleep", lambda s: None)
    assert Q.mis(["tse_t00.tw"])["t00"]["price"] == 100


def test_mis_gives_up(monkeypatch):
    monkeypatch.setattr(Q, "get", lambda *a, **k: _Bad())
    monkeypatch.setattr(Q.time, "sleep", lambda s: None)
    with pytest.raises(FetchError):
        Q.mis(["tse_t00.tw"])
