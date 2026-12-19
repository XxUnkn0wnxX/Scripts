from __future__ import annotations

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
EXPECTED = "Chiaki Base64  782riWdFIwE=\nPS4 save hex   0123456789abcdef\n"
ORIGINAL_MASKED_INPUT = cli.masked_input


@pytest.mark.parametrize(
    "args",
    [
        ["--decimal", "81985529216486895"],
        ["--hex", "0x0123456789ABCDEF"],
        ["--hex", "0123456789abcdef"],
        ["--base64", "782riWdFIwE="],
    ],
)
def test_equivalent_inputs_are_offline(args, capsys):
    assert cli.main(args) == 0
    assert capsys.readouterr() == (EXPECTED, "")


@pytest.mark.parametrize(
    ("args", "output"),
    [
        (["--decimal", "0", "--only", "hex"], "0000000000000000"),
        (["--hex", "0000000000000010", "--only", "base64"], "EAAAAAAAAAA="),
        (["--decimal", "10", "--only", "hex"], "000000000000000a"),
        (["--base64", "AQAAAAAAAAA=", "--only", "hex"], "0000000000000001"),
        (["--decimal", "18446744073709551615", "--only", "base64"], "//////////8="),
    ],
)
def test_output_modes(args, output, capsys):
    assert cli.main(args) == 0
    assert capsys.readouterr() == (output + "\n", "")


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--hex", "1", "--me"],
        ["--signed-in", "--me"],
        ["--remember-npsso", "--me"],
        ["--no-session", "--auth"],
        ["--only", "base64", "--logout"],
        ["--cookies", "unused", "--hex", "0"],
        ["--cookies", "unused", "--logout"],
        ["--cookies", "unused", "--signed-in"],
        ["--cookies", "unused", "--me", "--remember-npsso"],
        ["--cookies", "unused", "--no-session"],
        ["--decimal", "-1"],
        ["--decimal", "18446744073709551616"],
        ["--decimal", "1_000"],
        ["--hex", "10000000000000000"],
        ["--hex", "xy"],
        ["--base64", "AQ=="],
        ["--base64", "AQAAAAAAAAA"],
        ["--base64", "AQAAAAAAAAB="],  # Nonzero padding bits
        ["--base64", "AQAAAAAAAAA=!"],
    ],
)
def test_invalid_inputs_never_print_an_id(args, capsys):
    with pytest.raises(SystemExit) as error:
        cli.main(args)
    assert error.value.code == 2
    assert capsys.readouterr().out == ""


def fake_sony(monkeypatch, data):
    # Exercise PSNAWP's own client and profile parsing, stopping before authentication.
    monkeypatch.setattr(cli, "masked_input", lambda prompt: "x" * 64)
    request = Mock(return_value=SimpleNamespace(json=lambda: data))
    monkeypatch.setattr(Authenticator, "get", request)
    return request


def test_online_id_uses_exact_profile(monkeypatch, capsys):
    req = fake_sony(
        monkeypatch, {"profile": {"accountId": "81985529216486895", "onlineId": "Player_1"}}
    )
    assert cli.main(["--online-id", "player_1"]) == 0
    out, err = capsys.readouterr()
    assert out == EXPECTED and "No saved PSN session" in err and "--auth" in err
    assert req.call_count == 1
    assert req.call_args.kwargs["url"].endswith("/player_1/profile2")


def test_signed_in_account(monkeypatch, capsys):
    req = fake_sony(monkeypatch, {"accountId": "81985529216486895"})
    assert cli.main(["--me", "--only", "base64"]) == 0
    out, err = capsys.readouterr()
    assert out == "782riWdFIwE=\n" and "--auth" in err and "ssocookie" in err
    assert req.call_count == 1
    assert req.call_args.kwargs["url"].endswith("/accounts/me")


@pytest.mark.parametrize(
    "profile",
    [
        {"accountId": "1234", "onlineId": "Player_1", "currentOnlineId": "SomeoneElse"},
        {"accountId": "18446744073709551616", "onlineId": "Player_1"},
        {"accountId": 1.25, "onlineId": "Player_1"},
    ],
)
def test_reject_wrong_or_invalid_profile(profile, monkeypatch, capsys):
    fake_sony(monkeypatch, {"profile": profile})
    assert cli.main(["-u", "Player_1"]) == 1
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    ("error", "hint"),
    [
        (PSNAWPAuthenticationError, "session"),
        (PSNAWPNotFoundError, "find"),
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


def test_invalid_name_does_not_prompt(capsys):
    assert cli.main(["-u", "not/an/id"]) == 1
    assert capsys.readouterr().out == ""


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
