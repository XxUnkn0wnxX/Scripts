from __future__ import annotations

import json
import logging
import os
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
import requests
from psnawp_api.core.psnawp_exceptions import (
    PSNAWPBadRequestError,
    PSNAWPNotFoundError,
    PSNAWPTooManyRequestsError,
    PSNAWPUnauthorizedError,
)
from psnawp_api.core.request_builder import RequestBuilder

import psn_account_id as cli
import psn_session as store

COOKIE = "q" * 60 + "A7b2"
OWNER = 81985529216486895
OWNER_OUTPUT = (
    "Hex (Saves): 0123456789abcdef\n"
    "Decimal (PSN Account ID): 81985529216486895\n"
    "Base64 (Chiaki): 782riWdFIwE=\n"
)
ME_OUTPUT = "PSN Online ID: ExamplePlayer\n" + OWNER_OUTPUT
PLAYER_OUTPUT = (
    "Hex (Saves): 0000000000000010\nDecimal (PSN Account ID): 16\nBase64 (Chiaki): EAAAAAAAAAA=\n"
)
SIGN_IN_HINT = "Sign in again with --auth, --npsso or --cookies FILE."
RENEWAL_NOTICE = "Renewing PSN token…\n"


def response(data):
    return SimpleNamespace(json=lambda: data)


def mock_http_response(monkeypatch, status, data):
    """Run request preparation and response hooks without contacting Sony."""

    def respond(request, **kwargs):
        reply = requests.Response()
        reply.status_code = status
        reply.url = request.url
        reply.request = request
        reply._content = json.dumps(data).encode()
        reply._content_consumed = True
        return reply

    send = Mock(side_effect=respond)
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    return send


@pytest.fixture
def transport(monkeypatch):
    # Keep PSNAWP's actual authorization/refresh decorators and response handling.
    # Replace only the HTTP transport. No browser, cookies or rate-limiter DB.
    calls = []

    def get(self, *, url, headers, **kwargs):
        assert logging.getLogger("psnawp").disabled
        if "Cookie" in headers:
            calls.append("authorize")
            assert headers["Cookie"] == "npsso=" + COOKIE
            return SimpleNamespace(headers={"location": "https://example.invalid/?code=fixture"})
        assert headers["Authorization"].startswith("Bearer ")
        if url.endswith(f"/{OWNER}/profiles"):
            calls.append("online_id")
            return response({"onlineId": "ExamplePlayer"})
        calls.append("profile")
        if url.endswith("/accounts/me"):
            return response({"accountId": str(OWNER)})
        return response({"profile": {"accountId": "16", "onlineId": "Player_1"}})

    def post(self, *, url, data, **kwargs):
        calls.append(data["grant_type"])
        if data["grant_type"] == "refresh_token":
            assert data["refresh_token"] == "old-refresh"
        return response(
            {
                "access_token": "next-access",
                "refresh_token": "next-refresh",
                "expires_in": 3600,
                "refresh_token_expires_in": 86400,
                "id_token": "discard-this",
                "private": "extra-private",
            }
        )

    monkeypatch.setattr(RequestBuilder, "get", get)
    monkeypatch.setattr(RequestBuilder, "post", post)
    return calls


def seed(*, access=3600, refresh=86400, remember=False, owner=OWNER):
    tokens = {
        "access_token": "old-access",
        "refresh_token": "old-refresh",
        "access_token_expires_at": time.time() + access,
        "refresh_token_expires_at": time.time() + refresh,
    }
    with store.locked_session(create=True) as path:
        store.save_session(path, owner, tokens, COOKIE if remember else None)
    return path


@pytest.mark.parametrize(
    "option,name",
    [
        ("--user", "Renée 🎮 プレイヤー"),
        ("-u", " ../a/b?fields=other#fragment%2F "),
        ("-u", '"quoted"'),
        ("--user", "'quoted'"),
        ("--user=", "--logout"),
        ("-u", "O'Neil"),
        ("--user", "a\nb"),
        ("prompt", "--logout"),
        ("prompt", "🎮 '\"$HOME `example` $(example) ; & | < > * #"),
    ],
)
def test_literal_name_is_one_profile_segment(option, name, monkeypatch, capsys):
    path = seed()
    before = path.read_bytes()
    prompt = Mock(return_value=name)
    monkeypatch.setattr(cli, "terminal_input", prompt)
    send = mock_http_response(monkeypatch, 200, {"profile": {"accountId": "16", "onlineId": name}})
    if option == "prompt":
        args = ["-u"]
    elif option == "--user=":
        args = [option + name]
    else:
        args = [option, name]
    assert cli.main(args) == 0
    assert capsys.readouterr() == (PLAYER_OUTPUT, "")
    if option == "prompt":
        prompt.assert_called_once_with("PSN Online ID: ", masked=False)
    else:
        prompt.assert_not_called()
    assert send.call_count == 1 and path.read_bytes() == before
    url = urlsplit(send.call_args.args[0].url)
    assert url.scheme == "https" and url.hostname == "us-prof.np.community.playstation.net"
    prefix, segment, endpoint = url.path.rsplit("/", 2)
    assert prefix == "/userProfile/v1/users" and endpoint == "profile2"
    assert unquote(segment) == name and not url.fragment
    assert parse_qs(url.query) == {"fields": ["accountId,onlineId,currentOnlineId"]}


@pytest.fixture
def exported(tmp_path):
    path = tmp_path / "Sony cookies.txt"
    path.write_text(
        "# Netscape HTTP Cookie File\n"
        "#HttpOnly_.account.sony.com\tTRUE\t/\tTRUE\t0\tsso\tprivate-value\n"
        "ca.account.sony.com\tFALSE\t/api/v1\tTRUE\t4102444800\tother\tvalue-two\n"
        ".unrelated.invalid\tTRUE\t/\tTRUE\t0\tunrelated\tnever-send\n"
        ".sony.com.invalid\tTRUE\t/\tTRUE\t0\tunrelated\tnever-send\n"
        "account.sony.com\tFALSE\t/\tTRUE\t0\thostOnly\tnever-send\n"
        ".sony.com\tTRUE\t/api/v\tTRUE\t0\tbadpath\tnever-send\n"
        ".sony.com\tTRUE\t/\tTRUE\t1\texpired\tnever-send\n"
    )
    return path


@pytest.fixture
def cookie_endpoint(monkeypatch):
    # Allow request preparation, but stub the adapter so no traffic leaves the process.
    reply = requests.Response()
    reply.status_code = 200
    reply._content = json.dumps({"npsso": COOKIE, "expires_in": 812259}).encode()
    reply._content_consumed = True
    send = Mock(return_value=reply)
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    monkeypatch.setenv("HTTPS_PROXY", "https://proxy.invalid")
    return send


@pytest.mark.parametrize("options", [[], ["--auth"]])
def test_netscape_sign_in_and_sony_scope(
    exported, cookie_endpoint, transport, capsys, options, monkeypatch
):
    path = seed(owner=42)
    before = exported.read_bytes()
    cwd = exported.parent / "outside Scripts"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    source = os.path.relpath(exported) if options else str(exported)
    assert cli.main(["--cookies", source, *options]) == 0
    assert not (cwd / ".psn-auth").exists()
    assert exported.read_bytes() == before
    assert transport == ["authorize", "authorization_code", "profile"]
    assert cookie_endpoint.call_count == 1
    request = cookie_endpoint.call_args.args[0]
    options_sent = cookie_endpoint.call_args.kwargs
    assert request.url == store.SESSION_URL and request.method == "GET"
    assert request.headers["Cookie"] == "sso=private-value; other=value-two"
    assert "Authorization" not in request.headers
    assert options_sent["verify"] and options_sent["timeout"] and not options_sent["proxies"]
    record = store.load_session(path)
    assert record["account_id"] == OWNER
    assert record["npsso"] == COOKIE
    out, err = capsys.readouterr()
    assert not out and err == "PSN session updated.\n"
    assert "private-value" not in out + err + str(record) and COOKIE not in out + err


@pytest.mark.parametrize("method", ["--auth", "--npsso", "--cookies"])
def test_sign_in_prints_ids_only_without_a_saved_session(
    method, exported, cookie_endpoint, transport, monkeypatch, capsys
):
    args = [method, str(exported)] if method == "--cookies" else [method]
    monkeypatch.setattr(cli, "browser_login", lambda **kwargs: COOKIE)
    path = seed(access=-60, refresh=-30)
    assert cli.main(args) == 0
    assert capsys.readouterr() == ("", "PSN session updated.\n")
    assert store.load_session(path)["tokens"]["refresh_token"] == "next-refresh"

    assert cli.main(["--me"]) == 0
    assert capsys.readouterr() == (ME_OUTPUT, "")
    assert cli.main(["--logout"]) == 0
    assert capsys.readouterr().out == ""
    assert cli.main(args) == 0
    assert capsys.readouterr() == (OWNER_OUTPUT, "PSN session saved.\n")


@pytest.mark.parametrize("lookup", [["--me"], ["--user", "Player_1"]])
def test_cookie_lookup_skips_stored_session_and_lock(
    exported, cookie_endpoint, transport, lookup, capsys
):
    path = seed(owner=42)
    before = path.read_bytes()
    with store.locked_session():
        assert cli.main(["--cookies", str(exported), *lookup]) == 0
    assert capsys.readouterr().out == (ME_OUTPUT if lookup == ["--me"] else PLAYER_OUTPUT)
    details = ["online_id"] if lookup == ["--me"] else []
    assert transport == ["authorize", "authorization_code", "profile", *details]
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    ("status", "body", "hint"),
    [
        (200, b'{"error":"private-value"}', "Invalid cookies"),
        (200, b'{"npsso":"too-short"}', "Invalid cookies"),
        (200, b"private-value", "Invalid cookies"),
        (401, b"", "Invalid cookies"),
        (302, b"", "Invalid cookies"),
        (429, b"", "rate-limited"),
        (503, b"", "unavailable"),
        (None, b"", "connection"),
    ],
)
def test_invalid_cookie_login_keeps_session(
    exported, cookie_endpoint, transport, capsys, status, body, hint
):
    path = seed()
    before = path.read_bytes()
    reply = cookie_endpoint.return_value
    reply.status_code, reply._content = status, body
    if status == 302:
        reply.headers["Location"] = "https://unrelated.invalid/never"
    if status is None:
        cookie_endpoint.side_effect = requests.Timeout("private-value")
    assert cli.main(["--cookies", str(exported)]) == 1
    out, err = capsys.readouterr()
    assert not out and hint in err and "private-value" not in err
    assert cookie_endpoint.call_count == 1
    assert not transport and path.read_bytes() == before


def test_browser_auth_and_reuse(monkeypatch, transport, capsys, tmp_path):
    events = []

    def open_link(url, *, new):
        assert new == 2
        assert capsys.readouterr().err.endswith(
            f"If your browser doesn’t open, open this link manually.\n{url}\n\n"
        )
        events.append(url)
        if len(events) == 1:
            raise OSError("Browser unavailable")
        return False

    monkeypatch.setattr(cli.webbrowser, "open", open_link)

    def input_value(prompt):
        if "press Enter" in prompt:
            events.append("Enter")
            return ""
        return COOKIE

    monkeypatch.setattr(cli, "masked_input", input_value)
    assert cli.main(["--auth"]) == 0
    assert events == [
        "https://www.playstation.com/acct/management",
        "Enter",
        "https://ca.account.sony.com/api/v1/ssocookie",
    ]
    assert [call.args[0] for call in cli.copy_link.call_args_list] == [events[0], events[2]]
    out, err = capsys.readouterr()
    assert out == OWNER_OUTPUT
    assert COOKIE not in out + err and "A7b2" not in err
    assert not logging.getLogger("psnawp").disabled
    path = tmp_path / ".psn-auth" / store.FILENAME
    record = store.load_session(path)
    assert record["npsso"] == COOKIE
    assert set(record["tokens"]) == {
        "access_token",
        "refresh_token",
        "access_token_expires_at",
        "refresh_token_expires_at",
    }
    if os.name != "nt":
        assert path.parent.stat().st_mode & 0o777 == 0o700
        assert path.stat().st_mode & 0o777 == 0o600
    monkeypatch.setattr(cli, "masked_input", lambda *_: pytest.fail("Unexpected login"))
    assert cli.main(["--user", "Player_1"]) == 0
    assert capsys.readouterr().out == PLAYER_OUTPUT
    assert transport == ["authorize", "authorization_code", "profile", "profile"]
    assert cli.main(["--logout"]) == 0
    assert not path.exists()
    assert cli.main(["--logout"]) == 0


@pytest.mark.parametrize(
    "args,output",
    [
        (["--me"], ME_OUTPUT),
        (["--user", "Player_1"], PLAYER_OUTPUT),
        (["-u", "Player_1"], PLAYER_OUTPUT),
    ],
)
def test_first_lookup_saves_owner_and_reuses_session(
    args, output, tmp_path, monkeypatch, transport, capsys
):
    prompt = Mock(return_value=COOKIE)
    monkeypatch.setattr(cli, "masked_input", prompt)
    assert cli.main(args) == 0
    out, err = capsys.readouterr()
    assert out == output and "PSN session saved" in err
    record = store.load_session(tmp_path / ".psn-auth" / store.FILENAME)
    assert record["npsso"] == COOKIE and record["account_id"] == OWNER
    assert cli.main(["--me"]) == 0
    assert capsys.readouterr() == (ME_OUTPUT, "")
    assert prompt.call_count == 1 and transport.count("authorize") == 1


def test_early_json_paste_at_login_is_masked(monkeypatch, capsys, transport):
    browser = Mock()
    monkeypatch.setattr(cli.webbrowser, "open", browser)
    raw = json.dumps({"npsso": COOKIE})
    monkeypatch.setattr(cli, "masked_input", lambda prompt: raw)
    assert cli.main(["--auth"]) == 0
    browser.assert_called_once_with("https://www.playstation.com/acct/management", new=2)
    out, err = capsys.readouterr()
    assert COOKIE not in out + err and "0123456789abcdef" in out


@pytest.mark.parametrize("result", [True, False, OSError("browser unavailable")])
def test_npsso_prints_and_opens_only_session_page(monkeypatch, capsys, transport, tmp_path, result):
    browser = Mock(side_effect=[result])
    cli.copy_link.return_value = True
    monkeypatch.setattr(cli.webbrowser, "open", browser)
    raw = json.dumps({"npsso": COOKIE, "expires_in": 812259, "ignored": "extra-private"})
    monkeypatch.setattr(cli, "masked_input", lambda prompt: raw)
    assert cli.main(["--npsso"]) == 0
    browser.assert_called_once_with("https://ca.account.sony.com/api/v1/ssocookie", new=2)
    out, err = capsys.readouterr()
    assert out == OWNER_OUTPUT
    assert (
        "If your browser doesn’t open, open this link manually.\nhttps://ca.account.sony.com/api/v1/ssocookie\n"
        in err
    )
    assert "acct/management" not in err
    if result is True:
        cli.copy_link.assert_not_called()
        assert "Link copied" not in err
    else:
        cli.copy_link.assert_called_once_with(store.SESSION_URL)
        assert "Link copied" in err
    assert not any(s in out + err for s in [COOKIE, "extra-private", "812259", "A7b2"])
    assert transport == ["authorize", "authorization_code", "profile"]
    record = store.load_session(tmp_path / ".psn-auth" / store.FILENAME)
    assert record["npsso"] == COOKIE
    assert set(record) == {"npsso", "tokens", "account_id"}
    assert record["tokens"]["refresh_token_expires_at"] == pytest.approx(
        time.time() + 86400, abs=10
    )


@pytest.mark.parametrize(
    "raw", [COOKIE, json.dumps({"npsso": COOKIE, "expires_in": 812259}, indent=2)]
)
def test_mask_suffix_only_after_validation(monkeypatch, capsys, raw):
    monkeypatch.setattr(cli.sys.stderr, "isatty", lambda: True)
    monkeypatch.setattr(cli, "masked_input", lambda prompt: raw)
    assert cli.read_npsso() == COOKIE
    assert capsys.readouterr() == ("", "NPSSO received  ****A7b2\n")
    monkeypatch.setattr(cli, "masked_input", lambda prompt: "short-A7b2")
    with pytest.raises(store.SessionError):
        cli.read_npsso()
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize(
    "raw",
    [
        '{"npsso":"abc999","expires_in":812259}',
        '{"npsso":42}',
        '{"npsso":null}',
        '{"error":"invalid_grant"}',
        '{"npsso":"private',
        json.dumps({"nested": {"npsso": COOKIE}}),
    ],
)
def test_reject_bad_sony_json_without_echo(monkeypatch, capsys, raw):
    monkeypatch.setattr(cli.sys.stderr, "isatty", lambda: True)
    monkeypatch.setattr(cli, "masked_input", lambda prompt: raw)
    assert cli.main(["--me"]) == 1
    out, err = capsys.readouterr()
    assert not out and "NPSSO" in err
    assert all(text not in err for text in [raw, "abc999", "private", "A7b2", "invalid_grant"])


@pytest.mark.parametrize("error,code", [(PSNAWPNotFoundError, 1), (KeyboardInterrupt, 130)])
def test_rotated_token_survives_failed_lookup(monkeypatch, transport, capsys, error, code):
    path = seed(access=-60)
    with monkeypatch.context() as m:
        m.setattr(RequestBuilder, "get", Mock(side_effect=error("sensitive")))
        assert cli.main(["-u", "Player_1"]) == code
        assert "sensitive" not in capsys.readouterr().err
    assert transport == ["refresh_token"]
    assert store.load_session(path)["tokens"]["refresh_token"] == "next-refresh"
    assert cli.main(["--me"]) == 0
    assert transport == ["refresh_token", "profile", "online_id"]


def test_early_unauthorized_refreshes_only_once(monkeypatch, transport, capsys):
    seed()
    request = Mock(side_effect=PSNAWPUnauthorizedError("expired"))
    monkeypatch.setattr(RequestBuilder, "get", request)
    assert cli.main(["--me"]) == 1
    assert request.call_count == 2
    assert transport == ["refresh_token"]
    out, err = capsys.readouterr()
    assert not out and err.count(RENEWAL_NOTICE) == 1 and SIGN_IN_HINT in err


def test_early_rejection_recovers_without_login(monkeypatch, transport, capsys):
    path = seed()
    request = Mock(
        side_effect=[
            PSNAWPUnauthorizedError("revoked"),
            response({"accountId": str(OWNER)}),
            response({"onlineId": "ExamplePlayer"}),
        ]
    )
    monkeypatch.setattr(RequestBuilder, "get", request)
    assert cli.main(["--me"]) == 0
    assert transport == ["refresh_token"] and request.call_count == 3
    assert store.load_session(path)["tokens"]["refresh_token"] == "next-refresh"
    assert capsys.readouterr() == (ME_OUTPUT, RENEWAL_NOTICE)


def test_usable_access_token_outlives_refresh(transport, capsys):
    seed(refresh=-30, remember=True)
    assert cli.main(["--me"]) == 0
    assert capsys.readouterr() == (ME_OUTPUT, "")
    assert transport == ["profile", "online_id"]


@pytest.mark.parametrize(
    "profile,hint",
    [
        (response({}), "Could not retrieve"),
        (response({"onlineId": "bad\nname"}), "Could not retrieve"),
        (requests.ConnectionError("private-value"), "Could not retrieve"),
        (PSNAWPTooManyRequestsError("private-value"), "rate-limited"),
    ],
)
def test_me_keeps_ids_if_name_is_unavailable(profile, hint, monkeypatch, transport, capsys):
    path = seed(access=-60, remember=True)
    request = Mock(side_effect=[response({"accountId": str(OWNER)}), profile])
    monkeypatch.setattr(RequestBuilder, "get", request)
    assert cli.main(["--me"]) == 0
    out, err = capsys.readouterr()
    assert out == OWNER_OUTPUT and hint in err and "private-value" not in err
    assert request.call_count == 2 and transport == ["refresh_token"]
    assert store.load_session(path)["tokens"]["refresh_token"] == "next-refresh"


@pytest.mark.parametrize(
    "status,hint",
    [
        (400, "Sony rejected the request"),
        (403, "Sony denied access"),
        (404, "No PSN account found for that Online ID"),
        (429, "rate-limited"),
        (503, "PSN could not complete"),
    ],
)
def test_profile_failure_does_not_trigger_renewal(status, hint, monkeypatch, capsys):
    path = seed(remember=True)
    before = path.read_bytes()
    send = mock_http_response(monkeypatch, status, {"error": "private-value"})
    assert cli.main(["--user", "Player_1"]) == 1
    out, err = capsys.readouterr()
    assert send.call_count == 1 and hint in err and "private-value" not in err
    assert not out and RENEWAL_NOTICE not in err and SIGN_IN_HINT not in err
    assert path.read_bytes() == before


@pytest.mark.parametrize("expired", [False, True])
def test_non_profile_404_is_not_a_missing_player(expired, monkeypatch, capsys):
    seed(access=-60 if expired else 3600)
    send = mock_http_response(monkeypatch, 404, {"error": {"message": "private-value"}})
    assert cli.main(["-u", "Player_1"] if expired else ["--me"]) == 1
    out, err = capsys.readouterr()
    assert not out and "could not complete" in err and "private-value" not in err
    assert "No PSN account found" not in err and send.call_count == 1


def test_network_error_does_not_trigger_renewal(monkeypatch, transport, capsys):
    seed(remember=True)
    request = Mock(side_effect=requests.ConnectionError("private"))
    monkeypatch.setattr(RequestBuilder, "get", request)
    assert cli.main(["--user", "Player_1"]) == 1
    out, err = capsys.readouterr()
    assert request.call_count == 1 and transport == []
    assert not out and "connection" in err and "private" not in err
    assert RENEWAL_NOTICE not in err and SIGN_IN_HINT not in err


@pytest.mark.parametrize(
    "args,output",
    [(["--me"], ME_OUTPUT), (["--user", "Player_1"], PLAYER_OUTPUT)],
    ids=["me", "user"],
)
def test_expired_access_renews_before_lookup(args, output, transport, capsys):
    path = seed(access=-60, remember=True)
    calls = ["profile", "online_id"] if args == ["--me"] else ["profile"]
    assert cli.main(args) == 0
    assert capsys.readouterr() == (output, RENEWAL_NOTICE)
    assert transport == ["refresh_token", *calls]
    saved = store.load_session(path)
    assert saved["tokens"]["refresh_token"] == "next-refresh"
    assert saved["account_id"] == OWNER and saved["npsso"] == COOKIE
    assert cli.main(args) == 0
    assert capsys.readouterr() == (output, "")
    assert transport == ["refresh_token", *calls, *calls]


@pytest.mark.parametrize("args", [["--me"], ["--user", "Player_1"]])
@pytest.mark.parametrize("error", [PSNAWPUnauthorizedError, PSNAWPBadRequestError])
def test_fully_expired_session_prompts_for_auth(args, error, monkeypatch, transport, capsys):
    path = seed(access=-60, refresh=-30, remember=True)
    before = path.read_bytes()
    request = Mock(side_effect=error("private-value"))
    monkeypatch.setattr(RequestBuilder, "get", request)
    assert cli.main(args) == 1
    out, err = capsys.readouterr()
    assert request.call_count == 1
    assert not out and SIGN_IN_HINT in err and "private-value" not in err
    assert err.count(RENEWAL_NOTICE) == 1
    assert path.read_bytes() == before


def test_profile_error_after_npsso_exchange_does_not_request_login(monkeypatch, transport, capsys):
    seed(access=-60, refresh=-30, remember=True)
    get = RequestBuilder.get

    def reject_profile(self, **kwargs):
        if "Authorization" in kwargs["headers"]:
            raise PSNAWPBadRequestError("private")
        return get(self, **kwargs)

    monkeypatch.setattr(RequestBuilder, "get", reject_profile)
    assert cli.main(["--me"]) == 1
    out, err = capsys.readouterr()
    assert transport == ["authorize", "authorization_code"]
    assert not out and err.count(RENEWAL_NOTICE) == 1 and SIGN_IN_HINT not in err


@pytest.mark.parametrize("expired", [False, True])
def test_recovery_with_saved_npsso(monkeypatch, transport, expired, capsys):
    path = seed(access=-60, refresh=-30 if expired else 300, remember=True)
    post = RequestBuilder.post

    def reject_old(self, **kwargs):
        if kwargs["data"]["grant_type"] == "refresh_token":
            raise PSNAWPBadRequestError("expired")
        return post(self, **kwargs)

    monkeypatch.setattr(RequestBuilder, "post", reject_old)
    assert cli.main(["-u", "Player_1"]) == 0
    assert capsys.readouterr() == (PLAYER_OUTPUT, RENEWAL_NOTICE)
    assert transport == ["authorize", "authorization_code", "profile", "profile"]
    assert store.load_session(path)["npsso"] == COOKIE


@pytest.mark.parametrize("remember", [True, False])
def test_oauth_string_error_on_refresh(monkeypatch, transport, remember, capsys):
    path = seed(access=-60, remember=remember)
    post = RequestBuilder.post

    def refresh(self, **kwargs):
        if kwargs["data"]["grant_type"] == "refresh_token":
            return self.request(method="post", **kwargs)
        return post(self, **kwargs)

    send = mock_http_response(
        monkeypatch, 400, {"error": "invalid_grant", "error_description": "private-value"}
    )
    monkeypatch.setattr(RequestBuilder, "post", refresh)
    assert cli.main(["--me"]) == (0 if remember else 1)
    out, err = capsys.readouterr()
    assert send.call_count == 1 and "private-value" not in out + err
    assert err.count(RENEWAL_NOTICE) == 1
    if remember:
        assert (out, err) == (ME_OUTPUT, RENEWAL_NOTICE)
        assert transport == ["authorize", "authorization_code", "profile", "online_id"]
        assert store.load_session(path)["tokens"]["access_token"] == "next-access"
    else:
        assert SIGN_IN_HINT in err and not transport and not out


def test_wrong_account_recovery_preserves_file(transport):
    path = seed(access=-120, refresh=-60, remember=True, owner=42)
    before = path.read_bytes()
    assert cli.main(["--me"]) == 1
    assert path.read_bytes() == before


def test_wrong_account_after_refresh_preserves_file(transport):
    path = seed(access=-30, owner=42)
    before = path.read_bytes()
    assert cli.main(["--me"]) == 1
    assert transport == ["refresh_token", "profile"]
    assert path.read_bytes() == before


def test_expired_legacy_session_without_npsso(capsys):
    path = seed(access=-120, refresh=-60)
    assert cli.main(["--me"]) == 1
    out, err = capsys.readouterr()
    assert not out and SIGN_IN_HINT in err and RENEWAL_NOTICE not in err
    assert path.is_file()


@pytest.mark.parametrize("error", [OSError, PSNAWPTooManyRequestsError])
def test_no_cookie_replay_on_transient_failure(monkeypatch, transport, error, capsys):
    path = seed(access=-60, remember=True)
    before = path.read_bytes()
    monkeypatch.setattr(RequestBuilder, "post", Mock(side_effect=error("hidden")))
    assert cli.main(["--me"]) == 1
    assert transport == [] and path.read_bytes() == before
    assert "--auth" not in capsys.readouterr().err


def test_reauth_failure_keeps_previous_file(monkeypatch, transport):
    path = seed()
    before = path.read_bytes()
    monkeypatch.setattr(cli, "browser_login", lambda **kwargs: COOKIE)
    monkeypatch.setattr(RequestBuilder, "get", Mock(side_effect=PSNAWPUnauthorizedError("private")))
    assert cli.main(["--auth"]) == 1
    assert path.read_bytes() == before


def test_one_shot_ignores_invalid_cache(monkeypatch, transport):
    path = seed()
    path.write_bytes(b"invalid")
    assert cli.main(["--me"]) == 1
    monkeypatch.setattr(cli, "masked_input", lambda prompt: COOKIE)
    assert cli.main(["--no-session", "--me"]) == 0
    assert path.read_bytes() == b"invalid"
    assert transport == ["authorize", "authorization_code", "profile", "online_id"]


def test_session_json_is_indented_and_compact_files_still_load():
    path = seed(remember=True)
    record = store.load_session(path)
    data = path.read_bytes()
    if store.WINDOWS:
        data = store._windows_data(data, encrypt=False)
    assert data == (json.dumps(record, indent=2) + "\n").encode()

    compact = json.dumps(record).encode()
    path.write_bytes(store._windows_data(compact, encrypt=True) if store.WINDOWS else compact)
    assert store.load_session(path) == record


def test_atomic_failure_does_not_clobber_session(monkeypatch):
    path = seed()
    before = path.read_bytes()
    monkeypatch.setattr(store.os, "replace", Mock(side_effect=OSError("disk full")))
    with pytest.raises(OSError):
        seed(remember=True)
    assert path.read_bytes() == before
    assert not list(path.parent.glob(".session-*"))


def test_lock_prevents_logout_during_refresh():
    path = seed()
    with store.locked_session():
        assert cli.main(["--logout"]) == 1
    assert path.is_file()


def test_custom_home_sign_in_refresh_and_logout(tmp_path, monkeypatch, transport, capsys):
    original = seed()
    before = original.read_bytes()
    home = tmp_path / "Custom Home" / "PSN"
    folder = home / ".psn-auth"
    path = folder / store.FILENAME
    monkeypatch.setenv("PSNID_HOME", str(home))
    monkeypatch.setattr(cli, "browser_login", lambda **kwargs: COOKIE)
    assert cli.main(["--logout"]) == 0
    assert not home.exists()
    assert cli.main(["--auth"]) == 0
    assert capsys.readouterr().out == OWNER_OUTPUT
    assert store.load_session(path)["npsso"] == COOKIE
    assert (folder / "session.lock").is_file()
    if os.name != "nt":
        assert folder.stat().st_mode & 0o777 == 0o700
        assert path.stat().st_mode & 0o777 == 0o600

    monkeypatch.chdir(tmp_path.parent)
    seed(access=-60, remember=True)
    assert cli.main(["--user", "Player_1"]) == 0
    assert capsys.readouterr() == (PLAYER_OUTPUT, RENEWAL_NOTICE)
    assert store.load_session(path)["tokens"]["refresh_token"] == "next-refresh"
    with store.locked_session():
        assert cli.main(["--logout"]) == 1
    assert path.exists()
    assert cli.main(["--logout"]) == 0
    assert not path.exists() and original.read_bytes() == before

    monkeypatch.delenv("PSNID_HOME")
    assert cli.main(["--me"]) == 0
    assert capsys.readouterr().out == ME_OUTPUT
    assert transport == [
        "authorize",
        "authorization_code",
        "profile",
        "refresh_token",
        "profile",
        "profile",
        "online_id",
    ]


def test_empty_home_keeps_the_existing_default(monkeypatch, tmp_path, transport, capsys):
    path = seed()
    monkeypatch.setenv("PSNID_HOME", "")
    monkeypatch.chdir(tmp_path.parent)
    assert cli.main(["--me"]) == 0
    assert capsys.readouterr() == (ME_OUTPUT, "")
    assert path == tmp_path / ".psn-auth" / store.FILENAME
    assert transport == ["profile", "online_id"]


def test_custom_home_uses_destination_git_rules(tmp_path, monkeypatch, capsys):
    scripts = tmp_path / "scripts"
    other = tmp_path / "other"
    for root in (scripts, other):
        (root / ".git").mkdir(parents=True)
    monkeypatch.setattr(store, "ROOT", scripts)
    monkeypatch.setenv("PSNID_HOME", str(other / "private"))
    run = Mock(return_value=SimpleNamespace(returncode=1))
    monkeypatch.setattr(store.subprocess, "run", run)
    assert cli.main(["--auth"]) == 1
    assert "Git does not ignore" in capsys.readouterr().err
    assert run.call_args.kwargs["cwd"] == other.resolve()
    assert run.call_args.args[0][-1] == "private/.psn-auth/" + store.FILENAME
    assert not (other / "private").exists()
    assert not (scripts / ".psn-auth").exists()

    monkeypatch.setenv("PSNID_HOME", str(tmp_path / "outside"))
    run.reset_mock()
    assert seed() == tmp_path.resolve() / "outside" / ".psn-auth" / store.FILENAME
    run.assert_not_called()


def test_cookie_login_uses_home_but_one_shot_lookup_skips_it(
    tmp_path, monkeypatch, transport, cookie_endpoint, exported
):
    home = tmp_path / "private"
    monkeypatch.setenv("PSNID_HOME", str(home))
    args = ["--cookies", str(exported)]
    assert cli.main([*args, "--me"]) == 0
    assert not home.exists()
    assert cli.main(args) == 0
    assert store.load_session(home / ".psn-auth" / store.FILENAME)["account_id"] == OWNER
    assert not (tmp_path / ".psn-auth").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions and directory symlinks")
def test_custom_home_rejects_linked_or_shared_session_folder(tmp_path, monkeypatch):
    home = tmp_path / "custom"
    folder = home / ".psn-auth"
    target = tmp_path / "unrelated"
    home.mkdir()
    target.mkdir(mode=0o700)
    monkeypatch.setenv("PSNID_HOME", str(home))
    folder.symlink_to(target, target_is_directory=True)
    assert cli.main(["--auth"]) == 1
    assert not list(target.iterdir())
    folder.unlink()
    folder.mkdir()
    folder.chmod(0o755)
    assert cli.main(["--auth"]) == 1
    assert not list(folder.iterdir())


def test_relative_home_never_falls_back_to_default(tmp_path, monkeypatch, capsys):
    path = seed()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PSNID_HOME", "relative")
    assert cli.main(["--logout"]) == 1
    assert "PSNID_HOME" in capsys.readouterr().err
    assert path.exists() and not (tmp_path / "relative").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX file permissions")
def test_permissions_and_symlink_checks(tmp_path):
    path = seed()
    path.chmod(0o644)
    assert cli.main(["--me"]) == 1
    path.unlink()
    other = tmp_path / "other"
    other.write_text("preserve")
    path.symlink_to(other)
    assert cli.main(["--logout"]) == 1
    assert path.is_symlink() and other.read_text() == "preserve"


def test_ignored_path_required_before_auth(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    run = Mock(return_value=SimpleNamespace(returncode=1))
    monkeypatch.setattr(store.subprocess, "run", run)
    assert cli.main(["--auth"]) == 1
    assert run.call_args.args[0][1] == "check-ignore"
    assert run.call_args.args[0][-1] == ".psn-auth/" + store.FILENAME
    assert not (tmp_path / ".psn-auth").exists()


def test_windows_session_codec(monkeypatch):
    fake = SimpleNamespace(
        CryptProtectData=Mock(return_value=b"sealed"),
        CryptUnprotectData=Mock(return_value=("PSN session", b"fixture")),
    )
    monkeypatch.setitem(sys.modules, "win32crypt", fake)
    assert store._windows_data(b"fixture", encrypt=True) == b"sealed"
    assert store._windows_data(b"sealed", encrypt=False) == b"fixture"
    fake.CryptProtectData.assert_called_once_with(b"fixture", "PSN session", None, None, None, 1)
    fake.CryptProtectData.side_effect = OSError("private error")
    with pytest.raises(store.SessionError, match="Windows could not"):
        store._windows_data(b"secret", encrypt=True)
