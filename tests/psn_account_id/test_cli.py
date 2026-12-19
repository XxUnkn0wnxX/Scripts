from __future__ import annotations

import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from psnawp_api.core.authenticator import Authenticator
from psnawp_api.core.psnawp_exceptions import (
    PSNAWPAuthenticationError,
    PSNAWPNotFoundError,
    PSNAWPTooManyRequestsError,
)

import psn_account_id as cli


# The number 0x0123456789abcdef becomes the bytes ef cd ab 89 67 45 23 01.
EXPECTED = (
    "Hex (Saves): 0123456789abcdef\n"
    "Decimal (PSN Account ID): 81985529216486895\n"
    "Base64 (Chiaki): 782riWdFIwE=\n"
)
ORIGINAL_MASKED_INPUT = cli.masked_input
ORIGINAL_COPY_LINK = cli.copy_link


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--user", "Player_1", "--me"],
        ["--auth", "--signed-in"],
        ["--npsso", "--me"],
        ["--no-session", "--auth"],
        ["--cookies", "unused", "--logout"],
        ["--cookies", "unused", "--npsso"],
        ["--cookies", "unused", "--no-session"],
        ["--remember-npsso", "--auth"],
        ["--online-id", "Player_1"],
        ["--username", "Player_1"],
        ["--only", "base64", "--me"],
        ["--only", "hex", "--user", "Player_1"],
        ["--decimal", "10"],
        ["--hex", "10"],
        ["--base64", "AQAAAAAAAAA="],
    ],
)
def test_invalid_inputs_never_print_an_id(args, capsys):
    with pytest.raises(SystemExit) as error:
        cli.main(args)
    assert error.value.code == 2
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "args", [["--npsso", "private-value"], ["--npsso=private-value"], ["--npsso", "-" + "q" * 63]]
)
def test_npsso_never_echoes_an_accidental_argument(args, capsys):
    with pytest.raises(SystemExit) as error:
        cli.main(args)
    out, err = capsys.readouterr()
    assert error.value.code == 2 and not out
    assert "masked prompt" in err and "private-value" not in err and "q" * 63 not in err


@pytest.mark.parametrize(
    "platform,commands",
    [
        ("darwin", [["/usr/bin/pbcopy"]]),
        ("win32", [["clip.exe"]]),
        ("linux", [["wl-copy"]]),
        ("linux", [["wl-copy"], ["xclip", "-selection", "clipboard"]]),
        (
            "linux",
            [["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]],
        ),
    ],
)
def test_link_clipboard_fallback(monkeypatch, platform, commands):
    link = "https://ca.account.sony.com/api/v1/ssocookie"
    run = Mock(side_effect=[FileNotFoundError()] * (len(commands) - 1) + [None])
    monkeypatch.setattr(cli.sys, "platform", platform)
    monkeypatch.setattr(subprocess, "run", run)
    assert ORIGINAL_COPY_LINK(link)
    assert [call.args[0] for call in run.call_args_list] == commands
    for call in run.call_args_list:
        assert call.kwargs["input"] == link.encode("ascii")
        assert call.kwargs["check"] and call.kwargs["timeout"] > 0


def test_no_clipboard_keeps_printed_link(monkeypatch, capsys):
    link = "https://www.playstation.com/acct/management"
    run = Mock(
        side_effect=[
            FileNotFoundError(),
            subprocess.CalledProcessError(1, "xclip"),
            subprocess.TimeoutExpired("xsel", 2),
        ]
    )
    monkeypatch.setattr(cli.sys, "platform", "linux")
    monkeypatch.setattr(cli.webbrowser, "open", Mock(return_value=False))
    monkeypatch.setattr(cli, "copy_link", ORIGINAL_COPY_LINK)
    monkeypatch.setattr(subprocess, "run", run)
    cli.open_page(link)
    out, err = capsys.readouterr()
    assert not out and link in err and "Link copied" not in err
    assert run.call_count == 3


def fake_sony(monkeypatch, data):
    # Exercise PSNAWP's own client and profile parsing, stopping before authentication.
    monkeypatch.setattr(cli, "masked_input", lambda prompt: "x" * 64)
    request = Mock(return_value=SimpleNamespace(json=lambda: data))
    monkeypatch.setattr(Authenticator, "get", request)
    return request


@pytest.mark.parametrize("option", ["--user", "-u"])
@pytest.mark.parametrize(
    "name", ["player_1", "PlAyEr_1", "A_-", "Xx--__09Ab_-_9Zz", "Ab", "A" * 40]
)
def test_user_uses_exact_profile(option, name, monkeypatch, capsys):
    req = fake_sony(
        monkeypatch, {"profile": {"accountId": "81985529216486895", "onlineId": name.swapcase()}}
    )
    assert cli.main([option, name, "--no-session"]) == 0
    out, err = capsys.readouterr()
    assert out == EXPECTED and "ssocookie" in err
    assert req.call_count == 1
    assert req.call_args.kwargs["url"].endswith(f"/{name}/profile2")


def test_signed_in_account(monkeypatch, capsys):
    req = fake_sony(monkeypatch, {})
    req.side_effect = [
        SimpleNamespace(json=lambda: {"accountId": "81985529216486895"}),
        SimpleNamespace(json=lambda: {"onlineId": "ExamplePlayer"}),
    ]
    assert cli.main(["--me", "--no-session"]) == 0
    out, err = capsys.readouterr()
    assert out == "PSN Online ID: ExamplePlayer\n" + EXPECTED and "ssocookie" in err
    assert req.call_count == 2
    assert req.call_args_list[0].kwargs["url"].endswith("/accounts/me")
    assert req.call_args_list[1].kwargs["url"].endswith("/81985529216486895/profiles")


@pytest.mark.parametrize(
    "account,hex_value,encoded",
    [
        (1, "0000000000000001", "AQAAAAAAAAA="),
        (16, "0000000000000010", "EAAAAAAAAAA="),
        (18446744073709551615, "ffffffffffffffff", "//////////8="),
    ],
)
def test_all_three_formats_for_same_account(monkeypatch, capsys, account, hex_value, encoded):
    fake_sony(monkeypatch, {"accountId": str(account), "onlineId": "ExamplePlayer"})
    assert cli.main(["--me", "--no-session"]) == 0
    assert capsys.readouterr().out == (
        "PSN Online ID: ExamplePlayer\n"
        f"Hex (Saves): {hex_value}\n"
        f"Decimal (PSN Account ID): {account}\n"
        f"Base64 (Chiaki): {encoded}\n"
    )


@pytest.mark.parametrize(
    "profile",
    [
        {"accountId": "1234", "onlineId": "Player_1", "currentOnlineId": "SomeoneElse"},
        {"accountId": "0", "onlineId": "Player_1"},
        {"accountId": "-1", "onlineId": "Player_1"},
        {"accountId": "18446744073709551616", "onlineId": "Player_1"},
        {"accountId": 1.25, "onlineId": "Player_1"},
    ],
)
def test_reject_wrong_or_invalid_profile(profile, monkeypatch, capsys):
    fake_sony(monkeypatch, {"profile": profile})
    assert cli.main(["-u", "Player_1", "--no-session"]) == 1
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    ("error", "hint"),
    [
        (PSNAWPAuthenticationError, "session"),
        (PSNAWPNotFoundError, "could not complete"),
        (PSNAWPTooManyRequestsError, "rate-limited"),
        (OSError, "connection"),
    ],
)
def test_errors_hide_sensitive_details(error, hint, monkeypatch, capsys):
    request = fake_sony(monkeypatch, {})
    request.side_effect = error("sensitive-response")
    assert cli.main(["--me"]) == 1
    out, err = capsys.readouterr()
    assert not out and hint in err
    assert "sensitive-response" not in err and "x" * 64 not in err


@pytest.mark.parametrize("name", ["", ".", ".."])
def test_missing_or_normalized_path_does_not_start_login(name, monkeypatch, capsys):
    monkeypatch.setattr(cli, "terminal_input", lambda *args, **kwargs: name)
    assert cli.main(["-u"]) == 1
    out, err = capsys.readouterr()
    assert not out and "request URL" in err


def test_prompt_requires_a_terminal(monkeypatch, capsys):
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)
    assert cli.main(["--user"]) == 1
    out, err = capsys.readouterr()
    assert not out and "--user NAME" in err


def test_refuse_visible_input(monkeypatch, capsys):
    monkeypatch.setattr(cli, "masked_input", ORIGINAL_MASKED_INPUT)
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)
    assert cli.main(["--me"]) == 1
    assert "masked input" in capsys.readouterr().err


def test_invalid_cookie_stays_private(monkeypatch, capsys):
    monkeypatch.setattr(cli, "masked_input", lambda prompt: "private-but-invalid")
    assert cli.main(["--me"]) == 1
    out, err = capsys.readouterr()
    assert not out and "NPSSO" in err and "private-but-invalid" not in err
