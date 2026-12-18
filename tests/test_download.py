import json

import numpy as np
import pytest

from drought import download as dl
from drought.cli_common import parse_years


class FakeResp:
    def __init__(self, code, text="", headers=None):
        self.status_code = code
        self.text = text
        self.headers = headers or {}
        self.url = "http://x"
        self.content = text.encode()

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeSession:
    def __init__(self, codes):
        self.codes = list(codes)
        self.calls = 0
        self.headers = {}

    def get(self, url, params=None, timeout=None):
        self.calls += 1
        c = self.codes.pop(0)
        return FakeResp(c, "ok" if c == 200 else "Minutely limit", {"Retry-After": "1"} if c == 429 else {})


def test_fetch_retries_on_429(monkeypatch):
    s = FakeSession([429, 503, 200])
    monkeypatch.setattr(dl, "_session", lambda: s)
    waits = []
    r = dl.fetch("http://x", sleep=waits.append)
    assert r.status_code == 200 and s.calls == 3
    assert waits[0] == 1.0          # поважає Retry-After


def test_fetch_404_is_unavailable(monkeypatch):
    monkeypatch.setattr(dl, "_session", lambda: FakeSession([404]))
    with pytest.raises(dl.Unavailable):
        dl.fetch("http://x", sleep=lambda _: None)


def test_fetch_gives_up(monkeypatch):
    monkeypatch.setattr(dl, "_session", lambda: FakeSession([500] * 3))
    with pytest.raises(RuntimeError):
        dl.fetch("http://x", tries=3, sleep=lambda _: None)


def test_manifest_skips_good_files(tmp_path):
    m = dl.Manifest(tmp_path / "manifest.json")
    (tmp_path / "a").mkdir()
    (tmp_path / "a/f.nc").write_bytes(b"1")
    m.add("a/f.nc", qc={"ok": np.bool_(True)})
    m.add("a/g.nc", qc={"ok": False})
    m.save()
    m2 = dl.Manifest(tmp_path / "manifest.json")
    assert m2.ok("a/f.nc", tmp_path)
    assert not m2.ok("a/g.nc", tmp_path)          # не пройшов перевірку — буде довантажено
    assert not m2.ok("a/missing.nc", tmp_path)
    assert json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))["files"]["a/f.nc"]["qc"]["ok"] is True


def test_qc_grid_detects_gaps():
    mask = np.ones((3, 3), bool)
    a = np.ones((2, 3, 3))
    assert dl._qc_grid(a, mask, 0, 10)["ok"]
    a[0, 0, 0] = np.nan
    a[0, 1, 1] = np.nan
    assert not dl._qc_grid(a, mask, 0, 10)["ok"]
    assert not dl._qc_grid(np.full((1, 3, 3), 99.0), mask, 0, 10)["ok"]


def test_years_include_norm():
    ys = dl.years_to_fetch(2010, 2026)
    assert ys[0] == 1991 and ys[-1] == 2026


def test_parse_years():
    assert parse_years("1991-2026") == (1991, 2026)
    with pytest.raises(Exception):
        parse_years("2026-1991")
