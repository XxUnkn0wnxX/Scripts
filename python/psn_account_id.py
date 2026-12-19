#!/usr/bin/env python3
"""Get Chiaki Base64 and PS4 save hex from a PSN username or account ID."""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import logging
import re
import sys
import time
import webbrowser
from contextlib import nullcontext
from pathlib import Path


def decimal_id(value: str) -> int:
    if not re.fullmatch(r"[0-9]{1,20}", value) or int(value) >= 1 << 64:
        raise ValueError("Expected an unsigned 64-bit decimal account ID.")
    return int(value)


def hex_id(value: str) -> int:
    if not re.fullmatch(r"(?:0[xX])?[0-9a-fA-F]{1,16}", value):
        raise ValueError("Expected 1 to 16 hexadecimal digits, optionally prefixed with 0x.")
    return int(value, 16)


def base64_id(value: str) -> int:
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raw = b""
    if len(raw) != 8 or base64.b64encode(raw).decode("ascii") != value:
        raise ValueError("Expected a 12-character, padded Chiaki Base64 account ID.")
    return int.from_bytes(raw, "little")


def masked_input(prompt: str) -> str:
    from psn_session import SessionError

    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise SessionError("Run the lookup in a terminal with masked input.")
    try:
        from prompt_toolkit import PromptSession
        from prompt_toolkit.history import DummyHistory
        from prompt_toolkit.output import create_output
    except ImportError:
        raise SessionError(
            "Install prompt-toolkit from requirements.txt for masked input."
        ) from None

    # Explicit output keeps prompts off stdout and avoids the unmasked dumb-terminal fallback.
    # Bracketed paste lets a formatted JSON response arrive as a single input.
    try:
        session = PromptSession(history=DummyHistory(), output=create_output(stdout=sys.stderr))
        return session.prompt(prompt, is_password=True)
    except (EOFError, OSError):
        raise SessionError("Run the lookup in a terminal with masked input.") from None


def extract_npsso(value: str) -> str:
    from psn_session import valid_npsso

    token = value.strip()
    if token.startswith("{"):
        try:
            response = json.loads(token)
        except (ValueError, RecursionError):
            raise ValueError("Paste the complete Sony JSON response or the NPSSO alone.") from None
        token = response.get("npsso")
        if not token:
            raise ValueError("No NPSSO in the response. Sign in and reload Sony’s session page.")
    if not valid_npsso(token):
        raise ValueError("Expected a 64-character NPSSO or Sony’s JSON response containing it.")
    return token


def read_npsso(value: str | None = None) -> str:
    from psn_session import SessionError

    if value is None:
        value = masked_input("Paste Sony JSON or NPSSO: ")
    try:
        token = extract_npsso(value)
    except ValueError as error:
        raise SessionError(str(error)) from None
    if sys.stderr.isatty():
        print(f"NPSSO received  ****{token[-4:]}", file=sys.stderr)
    return token


def open_page(url: str) -> None:
    print("If your browser doesn’t open, open this link manually.", file=sys.stderr)
    print(f"{url}\n", file=sys.stderr, flush=True)
    try:
        webbrowser.open(url, new=2)
    except (OSError, webbrowser.Error):
        pass  # The printed URL also works over SSH and on headless systems.


def browser_login(*, signed_in: bool) -> str:
    from psn_session import SESSION_URL

    if not signed_in:
        print("Sign in to PlayStation in your browser.", file=sys.stderr)
        open_page("https://www.playstation.com/acct/management")
        # A paste one prompt early must stay private too.
        early = masked_input("After signing in, press Enter to open Sony’s session page. ")
        if early.strip():
            return read_npsso(early)
    print("Copy the whole JSON response or just the npsso value. Keep it private.", file=sys.stderr)
    open_page(SESSION_URL)
    return read_npsso()


def get_account(client, online_id: str | None) -> int:
    from psn_session import SessionError

    user = client.me() if online_id is None else client.user(online_id=online_id)
    if online_id is not None and (
        not isinstance(user.online_id, str) or user.online_id.lower() != online_id.lower()
    ):
        raise SessionError("Sony returned a different Online ID. Check the current spelling.")
    try:
        account = decimal_id(str(user.account_id))
        if account == 0:
            raise ValueError
        return account
    except ValueError:
        raise SessionError("Sony returned an invalid account ID.") from None


def check_oauth_error(response, **kwargs) -> None:
    # PSNAWP 3.0.3 assumes "error" is an object. A string OAuth error would
    # otherwise raise AttributeError before the normal recovery path can run.
    if response.status_code not in (400, 401):
        return
    try:
        data = response.json()
    except ValueError:
        return
    if isinstance(data, dict) and data.get("error") in ("invalid_grant", "invalid_token"):
        from psnawp_api.core.psnawp_exceptions import PSNAWPInvalidTokenError

        raise PSNAWPInvalidTokenError("Sony rejected the session.")


def lookup(
    online_id: str | None,
    *,
    auth=False,
    signed_in=False,
    remember=False,
    no_session=False,
    cookies: Path | None = None,
) -> int:
    from psn_session import SESSION_URL, SessionError, load_session, locked_session, save_session

    if online_id is not None and not re.fullmatch(r"[A-Za-z0-9_-]{3,16}", online_id):
        raise ValueError("Use a PSN Online ID of 3–16 letters, digits, underscores or hyphens.")
    try:
        from psnawp_api import PSNAWP
        from psnawp_api.core.psnawp_exceptions import (
            PSNAWPAuthenticationError,
            PSNAWPBadRequestError,
            PSNAWPInvalidTokenError,
            PSNAWPNotFoundError,
            PSNAWPTooManyRequestsError,
            PSNAWPUnauthorizedError,
        )
    except ImportError:
        raise RuntimeError("Use the Scripts virtual environment with PSNAWP installed.") from None

    def make_client(npsso: str):
        client = PSNAWP(npsso)
        client.authenticator.request_builder.session.hooks["response"].append(check_oauth_error)
        return client

    rejected = (PSNAWPAuthenticationError, PSNAWPInvalidTokenError, PSNAWPUnauthorizedError)
    # PSNAWP debug records can include headers, token responses and the NPSSO.
    logger = logging.getLogger("psnawp")
    previous = logger.disabled
    logger.disabled = True
    try:
        one_shot = no_session or (cookies is not None and not auth)
        with nullcontext(None) if one_shot else locked_session(create=auth) as path:
            saved = None if auth else load_session(path)
            if saved is None:
                if cookies is not None:
                    from psn_cookies import npsso_from_cookies

                    token = npsso_from_cookies(cookies)
                elif auth:
                    token = browser_login(signed_in=signed_in)
                else:
                    if not no_session:
                        print(
                            "No saved PSN session. Run --auth to sign in and save one.",
                            file=sys.stderr,
                        )
                    print(
                        f"For this lookup only, paste the response from {SESSION_URL}",
                        file=sys.stderr,
                    )
                    token = read_npsso()
                client = make_client(token)
                account = get_account(client, online_id)
                if auth:
                    save_session(
                        path,
                        account,
                        client.authenticator.token_response,
                        token if remember else None,
                    )
                    print("PSN session saved.", file=sys.stderr)
                return account

            # PSNAWP 3.0.3 checks access expiry before every request. It can rotate
            # the refresh token even when the subsequent profile lookup fails.
            client = make_client("")
            handler = client.authenticator
            tokens = saved["tokens"]
            handler.token_response = tokens.copy()
            cookie = saved.get("npsso")
            owner = saved["account_id"]
            can_refresh = tokens["refresh_token_expires_at"] > time.time()
            if can_refresh or handler.access_token_expiration_time > time.time():
                for attempt in range(2):
                    expired = handler.access_token_expiration_time <= time.time()
                    prior = handler.token_response
                    wrong_owner = False
                    try:
                        account = get_account(client, online_id)
                        if online_id is None and account != owner:
                            wrong_owner = True
                            raise SessionError("The saved account changed. Run --auth again.")
                        return account
                    except rejected:
                        if (
                            not can_refresh
                            or expired
                            or attempt
                            or handler.token_response is not prior
                        ):
                            break
                        # An otherwise valid access token was rejected early. Refresh once.
                        handler.token_response["access_token_expires_at"] = 0
                    except PSNAWPBadRequestError:
                        if not expired or handler.token_response is not prior:
                            raise
                        break
                    finally:
                        if handler.token_response is not prior and not wrong_owner:
                            save_session(path, owner, handler.token_response, cookie)

            if not cookie:
                raise SessionError("The saved session expired or was rejected. Run --auth again.")
            # Only a user who opted in can recover after refresh credentials expire.
            client = make_client(cookie)
            account = get_account(client, None)
            if account != owner:
                raise SessionError("Recovery returned a different account. Run --auth again.")
            save_session(path, owner, client.authenticator.token_response, cookie)
            return account if online_id is None else get_account(client, online_id)
    except SessionError:
        raise
    except rejected:
        if cookies is not None:
            raise RuntimeError("Invalid cookies. Sign in and export fresh Sony cookies.") from None
        raise RuntimeError("Sony rejected the session. Run --auth with a fresh NPSSO.") from None
    except PSNAWPNotFoundError:
        raise RuntimeError("Sony could not find that account.") from None
    except PSNAWPTooManyRequestsError:
        raise RuntimeError("Sony rate-limited the lookup. Try again later.") from None
    except Exception:
        # Raw request exceptions can contain credentials or a response body.
        raise RuntimeError("PSN lookup failed. Check your connection and try again.") from None
    finally:
        logger.disabled = previous


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, usage="%(prog)s ACTION [options]", allow_abbrev=False
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--auth", action="store_true", help="sign in, save the session and print your IDs"
    )
    source.add_argument("--logout", action="store_true", help="delete the local session")
    source.add_argument("--me", action="store_true", help="look up your own account")
    source.add_argument(
        "--online-id",
        "--username",
        "-u",
        metavar="NAME",
        help="look up a PSN username",
    )
    source.add_argument(
        "--decimal", metavar="ID", type=decimal_id, help="decimal account ID (offline)"
    )
    source.add_argument("--hex", metavar="ID", type=hex_id, help="PS4 save hex ID (offline)")
    source.add_argument("--base64", metavar="ID", type=base64_id, help="Chiaki Base64 ID (offline)")
    parser.add_argument("--only", choices=("base64", "hex"), help="print one unlabelled value")
    parser.add_argument(
        "--cookies",
        type=Path,
        metavar="FILE",
        help="save a Netscape/JSON login, or use once with -u/--me",
    )
    parser.add_argument(
        "--signed-in",
        action="store_true",
        help="with --auth, open Sony’s JSON page directly",
    )
    parser.add_argument(
        "--remember-npsso",
        action="store_true",
        help="also save the NPSSO for session recovery",
    )
    parser.add_argument(
        "--no-session",
        action="store_true",
        help="skip the saved session for this lookup",
    )
    args = parser.parse_args(argv)

    offline = any(value is not None for value in (args.decimal, args.hex, args.base64))
    if args.cookies is not None:
        if offline or args.logout or args.signed_in:
            parser.error(
                "--cookies cannot be combined with offline conversion, --logout or --signed-in"
            )
        args.auth = not (args.me or args.online_id is not None)
    elif not (args.auth or args.logout or args.me or args.online_id is not None or offline):
        parser.error("choose an action. Try --auth to sign in or --help for all options")
    if args.remember_npsso and not args.auth:
        parser.error("--remember-npsso requires a sign-in with --auth or --cookies FILE")
    if args.signed_in and not args.auth:
        parser.error("--signed-in requires --auth")
    if args.no_session and not (args.me or args.online_id is not None):
        parser.error("--no-session requires --me or --online-id")
    if args.logout and args.only:
        parser.error("--logout has no ID output")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.auth or args.logout or args.me or args.online_id is not None:
        try:
            if args.logout:
                from psn_session import locked_session

                with locked_session() as path:
                    if path is not None:
                        path.unlink(missing_ok=True)
                print("Local PSN session cleared.", file=sys.stderr)
                return 0
            account = lookup(
                args.online_id,
                auth=args.auth,
                signed_in=args.signed_in,
                remember=args.remember_npsso,
                cookies=args.cookies,
                no_session=args.no_session,
            )
        except OSError:
            print("Error: Unable to access the local PSN session.", file=sys.stderr)
            return 1
        except (ValueError, RuntimeError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("\nLookup cancelled.", file=sys.stderr)
            return 130
    else:
        account = next(n for n in (args.decimal, args.hex, args.base64) if n is not None)

    encoded = base64.b64encode(account.to_bytes(8, "little")).decode("ascii")
    hexadecimal = f"{account:016x}"
    if args.only:
        print(encoded if args.only == "base64" else hexadecimal)
    else:
        print(f"Chiaki Base64  {encoded}")
        print(f"PS4 save hex   {hexadecimal}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
