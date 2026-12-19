import json
from unittest.mock import Mock

import pytest
import requests

import psn_account_id as cli
import psn_cookies as cookies
import psn_session as store


@pytest.mark.parametrize("wrapped", [True, False])
def test_json_cookie_export_scope(tmp_path, wrapped):
    path = tmp_path / "cookies.json"
    cookie = {"domain": "ca.account.sony.com", "path": "/", "name": "session", "value": "sample"}
    rows = [
        cookie,
        dict(cookie, name="parent", domain=".sony.com", session=True, expirationDate=None),
        dict(cookie, name="thirdParty", domain=".example.org"),
        dict(cookie, name="expired", expirationDate=1),
        dict(cookie, name="hostOnly", domain="sony.com", hostOnly=True),
        dict(cookie, name="ambiguous", domain="sony.com"),
        dict(cookie, name="badPath", path="/api//"),
        dict(cookie, name="wrongCase", path="/API"),
        dict(cookie, name="bad;name"),
        dict(cookie, value="bad\r\nHeader: value"),
        dict(cookie, value="bad;second=value"),
    ]
    path.write_text(json.dumps({"cookies": rows} if wrapped else rows))
    assert cookies._load_cookies(path) == {"session": "sample", "parent": "sample"}


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"unreadable\xff",
        b"{",
        b"[]",
        b'{"npsso":"private-value"}',
        b".sony.com\tTRUE\t/\tTRUE\t1\tname\tprivate-value\n",
        b".sony.com\tTRUE\t/\tTRUE\t0\tname\tone\n.sony.com\tTRUE\t/\tTRUE\t0\tname\ttwo\n",
    ],
)
def test_invalid_export_no_fallback_or_network(tmp_path, raw, capsys):
    path = tmp_path / "cookies.txt"
    path.write_bytes(raw)
    assert cli.main(["--cookies", str(path)]) == 1
    out, err = capsys.readouterr()
    assert not out and "Invalid cookies" in err and "private-value" not in err
    assert path.read_bytes() == raw


def test_invalid_path_and_size_limits(tmp_path, monkeypatch):
    with pytest.raises(store.SessionError, match="readable file"):
        cookies._load_cookies(tmp_path)
    path = tmp_path / "cookies.txt"
    path.write_text(".sony.com\tTRUE\t/\tTRUE\t0\tname\tvalue\n")
    monkeypatch.setattr(cookies, "MAX_HEADER_BYTES", 5)
    with pytest.raises(store.SessionError, match="header too large"):
        cookies._load_cookies(path)
    monkeypatch.setattr(cookies, "MAX_EXPORT_BYTES", 10)
    with pytest.raises(store.SessionError, match="export too large"):
        cookies._load_cookies(path)


def test_cookie_request_redacts_transport_error(tmp_path, monkeypatch, capsys):
    path = tmp_path / "cookies.txt"
    path.write_text(".sony.com\tTRUE\t/\tTRUE\t0\tname\tprivate-value\n")
    monkeypatch.setattr(
        requests.Session, "request", Mock(side_effect=requests.ConnectionError("private-value"))
    )
    assert cli.main(["--cookies", str(path), "--me"]) == 1
    out, err = capsys.readouterr()
    assert not out and "connection" in err and "private-value" not in err
    assert not (tmp_path / ".psn-auth").exists()
