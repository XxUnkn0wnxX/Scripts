#!/usr/bin/env python3
"""Show a PSN account ID as PS4 save hex, decimal and Chiaki Base64."""

from __future__ import annotations

import argparse
import base64
import json
import logging
import re
import subprocess
import sys
import time
import webbrowser
from contextlib import nullcontext
from pathlib import Path
from urllib.parse import quote, urlsplit


def decimal_id(value: str) -> int:
    if not re.fullmatch(r"[0-9]{1,20}", value) or int(value) >= 1 << 64:
        raise ValueError("Expected an unsigned 64-bit decimal account ID.")
    return int(value)


def terminal_input(prompt: str, *, masked: bool) -> str:
    from psn_session import SessionError

    unavailable = (
        "Run the lookup in a terminal with masked input."
        if masked
        else "Enter the Online ID in a terminal or pass it with --user NAME."
    )
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise SessionError(unavailable)
    try:
        from prompt_toolkit import PromptSession
        from prompt_toolkit.history import DummyHistory
        from prompt_toolkit.output import create_output
    except ImportError:
        raise SessionError(
            "Install prompt-toolkit from requirements.txt for interactive input."
        ) from None

    # Explicit output keeps prompts off stdout and avoids the unmasked dumb-terminal fallback.
    # Bracketed paste lets a formatted JSON response arrive as a single input.
    try:
        session = PromptSession(history=DummyHistory(), output=create_output(stdout=sys.stderr))
        return session.prompt(prompt, is_password=masked)
    except (EOFError, OSError):
        raise SessionError(unavailable) from None


def masked_input(prompt: str) -> str:
    return terminal_input(prompt, masked=True)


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


def copy_link(url: str) -> bool:
    """Best-effort fallback for the public browser links only."""
    if sys.platform == "darwin":
        commands = [["/usr/bin/pbcopy"]]
    elif sys.platform == "win32":
        commands = [["clip.exe"]]
    elif sys.platform.startswith("linux"):
        commands = [
            ["wl-copy"],
            ["xclip", "-selection", "clipboard"],
            ["xsel", "--clipboard", "--input"],
        ]
    else:
        return False

    for command in commands:
        try:
            subprocess.run(
                command,
                input=url.encode("ascii"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
                check=True,
            )
            return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False


def open_page(url: str) -> None:
    print("If your browser doesn’t open, open this link manually.", file=sys.stderr)
    print(f"{url}\n", file=sys.stderr, flush=True)
    try:
        if webbrowser.open(url, new=2):
            return
    except (OSError, webbrowser.Error, subprocess.SubprocessError):
        pass
    if copy_link(url):
        print("Link copied to the clipboard.", file=sys.stderr, flush=True)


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

    # PSNAWP inserts the argument directly into a URL path. Keep it in one segment.
    user = client.me() if online_id is None else client.user(online_id=quote(online_id, safe=""))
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


def check_psn_response(response, **kwargs) -> None:
    if response.status_code < 400:
        return

    from psnawp_api.core.request_builder import response_checker
    from requests import Response

    with response:
        # A lookup can also hit the sign-in, token and account-owner endpoints.
        if response.status_code == 404 and urlsplit(response.url or "").path.endswith("/profile2"):
            from psn_session import SessionError

            raise SessionError("No PSN account found for that Online ID. Check the spelling.")

        if response.status_code in (400, 401):
            try:
                data = response.json()
            except ValueError:
                data = None
            if isinstance(data, dict) and data.get("error") in ("invalid_grant", "invalid_token"):
                from psnawp_api.core.psnawp_exceptions import PSNAWPInvalidTokenError

                raise PSNAWPInvalidTokenError("Sony rejected the session.")

    # PSNAWP 3.0.3 assumes error bodies are nested dictionaries. Let its normal
    # status mapping run without parsing or exposing arbitrary response text.
    status = Response()
    status.status_code = response.status_code
    response_checker(status)


def lookup(
    online_id: str | None,
    *,
    auth=False,
    signed_in=False,
    no_session=False,
    cookies: Path | None = None,
) -> tuple[int, str | None] | None:
    """Return the account number and optional Online ID, or None on session replacement."""
    from psn_session import (
        SESSION_URL,
        SessionError,
        SignInRequired,
        load_session,
        locked_session,
        save_session,
    )

    # Requests normalizes standalone dot segments even when percent-encoded.
    if online_id in ("", ".", ".."):
        raise ValueError("An empty name, '.' or '..' cannot identify a profile in the request URL.")
    try:
        from psnawp_api import PSNAWP
        from psnawp_api.core.psnawp_exceptions import (
            PSNAWPAuthenticationError,
            PSNAWPBadRequestError,
            PSNAWPError,
            PSNAWPForbiddenError,
            PSNAWPInvalidTokenError,
            PSNAWPNotFoundError,
            PSNAWPServerError,
            PSNAWPTooManyRequestsError,
            PSNAWPUnauthorizedError,
        )
    except ImportError:
        raise RuntimeError("Use the Scripts virtual environment with PSNAWP installed.") from None

    def make_client(npsso: str):
        client = PSNAWP(npsso)
        client.authenticator.request_builder.session.hooks["response"].append(check_psn_response)
        return client

    def result(client, account: int) -> tuple[int, str | None]:
        if auth or online_id is not None:
            return account, None
        # Only --me needs the extra request. Reuse the verified account number.
        try:
            name = client.user(account_id=str(account)).online_id
            if isinstance(name, str) and name.strip() and name.isprintable():
                return account, name
        except PSNAWPTooManyRequestsError:
            print("Sony rate-limited the Online ID lookup. Try again later.", file=sys.stderr)
            return account, None
        except (PSNAWPError, OSError, ValueError, KeyError, TypeError):
            pass
        print("Could not retrieve your PSN Online ID. Showing account IDs only.", file=sys.stderr)
        return account, None

    rejected = (PSNAWPAuthenticationError, PSNAWPInvalidTokenError, PSNAWPUnauthorizedError)
    # PSNAWP debug records can include headers, token responses and the NPSSO.
    logger = logging.getLogger("psnawp")
    previous = logger.disabled
    logger.disabled = True
    try:
        one_shot = no_session or (cookies is not None and not auth)
        with nullcontext(None) if one_shot else locked_session(create=True) as path:
            saved = None if auth else load_session(path)
            if saved is None:
                if cookies is not None:
                    from psn_cookies import npsso_from_cookies

                    token = npsso_from_cookies(cookies)
                elif auth:
                    token = browser_login(signed_in=signed_in)
                else:
                    if not one_shot:
                        print("No saved PSN session. Sign in once to save it.", file=sys.stderr)
                    print(f"Paste the response from {SESSION_URL}", file=sys.stderr)
                    token = read_npsso()
                client = make_client(token)
                if one_shot:
                    return result(client, get_account(client, online_id))

                # The saved account is always the owner, even on a first lookup of another player.
                owner = get_account(client, None)
                replacing = auth and path.is_file()
                save_session(path, owner, client.authenticator.token_response, token)
                if replacing:
                    print("PSN session updated.", file=sys.stderr)
                    return None
                print("PSN session saved.", file=sys.stderr)
                return result(
                    client, owner if online_id is None else get_account(client, online_id)
                )

            # PSNAWP 3.0.3 checks access expiry before every request. It can rotate
            # the refresh token even when the subsequent profile lookup fails.
            client = make_client("")
            handler = client.authenticator
            tokens = saved["tokens"]
            handler.token_response = tokens.copy()
            cookie = saved.get("npsso")
            owner = saved["account_id"]
            renewal_notice = "Renewing PSN token…"
            refresh_attempted = False
            can_refresh = tokens["refresh_token_expires_at"] > time.time()
            if can_refresh or handler.access_token_expiration_time > time.time():
                for attempt in range(2):
                    refresh_attempted = handler.access_token_expiration_time <= time.time()
                    if refresh_attempted:
                        print(renewal_notice, file=sys.stderr, flush=True)
                    prior = handler.token_response
                    wrong_owner = False
                    try:
                        account = get_account(client, online_id)
                        if online_id is None and account != owner:
                            wrong_owner = True
                            raise SignInRequired("The saved account changed.")
                        return result(client, account)
                    except rejected:
                        if (
                            not can_refresh
                            or refresh_attempted
                            or attempt
                            or handler.token_response is not prior
                        ):
                            break
                        # An otherwise valid access token was rejected early. Refresh once.
                        handler.token_response["access_token_expires_at"] = 0
                    except PSNAWPBadRequestError:
                        if not refresh_attempted or handler.token_response is not prior:
                            raise
                        break
                    finally:
                        if handler.token_response is not prior and not wrong_owner:
                            save_session(path, owner, handler.token_response, cookie)

            if not cookie:
                raise SignInRequired("The saved session expired or was rejected.")
            if not refresh_attempted:
                print(renewal_notice, file=sys.stderr, flush=True)
            client = make_client(cookie)
            try:
                account = get_account(client, None)
            except PSNAWPBadRequestError:
                # A bad profile request after a successful token exchange isn't a login failure.
                if client.authenticator.token_response is not None:
                    raise
                raise SignInRequired("Could not renew the saved PSN session.") from None
            if account != owner:
                raise SignInRequired("Recovery returned a different account.")
            save_session(path, owner, client.authenticator.token_response, cookie)
            return result(client, account if online_id is None else get_account(client, online_id))
    except SessionError:
        raise
    except rejected:
        if cookies is not None:
            raise RuntimeError("Invalid cookies. Sign in and export fresh Sony cookies.") from None
        raise SignInRequired("Sony rejected the session.") from None
    except PSNAWPForbiddenError:
        raise RuntimeError("Sony denied access to this request.") from None
    except (PSNAWPNotFoundError, PSNAWPServerError):
        raise RuntimeError("PSN could not complete the request. Try again later.") from None
    except PSNAWPTooManyRequestsError:
        raise RuntimeError("Sony rate-limited the lookup. Try again later.") from None
    except PSNAWPBadRequestError:
        raise RuntimeError("Sony rejected the request. Check the lookup details.") from None
    except OSError:
        raise RuntimeError("PSN lookup failed. Check your connection and try again.") from None
    except Exception:
        # Raw request exceptions can contain credentials or a response body.
        raise RuntimeError("PSN lookup failed unexpectedly. Try again later.") from None
    finally:
        logger.disabled = previous


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    from psn_session import valid_npsso

    parser = argparse.ArgumentParser(
        description=__doc__, usage="%(prog)s ACTION [options]", allow_abbrev=False
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--auth", action="store_true", help="sign in and save or update the session"
    )
    source.add_argument(
        "--npsso", action="store_true", help="already signed in? Open Sony’s NPSSO page"
    )
    source.add_argument("--logout", action="store_true", help="delete the local session")
    source.add_argument("--me", action="store_true", help="show your PSN Online ID and account IDs")
    source.add_argument(
        "--user",
        "-u",
        metavar="NAME",
        nargs="?",
        const="",
        help="look up a player or omit NAME to paste it",
    )
    parser.add_argument(
        "--cookies",
        type=Path,
        metavar="FILE",
        help="save a Netscape/JSON login, or use once with -u/--me",
    )
    parser.add_argument(
        "--no-session",
        action="store_true",
        help="skip the saved session for this lookup",
    )
    # Avoid repeating a misplaced credential in argparse's error output.
    argv = sys.argv[1:] if argv is None else argv
    for index, arg in enumerate(argv):
        if arg.startswith("--npsso=") or (
            arg == "--npsso"
            and index + 1 < len(argv)
            and (not argv[index + 1].startswith("-") or valid_npsso(argv[index + 1]))
        ):
            parser.error("--npsso takes no value. Paste the response at the masked prompt.")
    args = parser.parse_args(argv)
    is_lookup = args.me or args.user is not None
    if args.cookies is not None:
        if args.logout or args.npsso:
            parser.error("--cookies cannot be combined with --logout or --npsso")
        args.auth = not is_lookup
    elif args.npsso:
        args.auth = True
    elif not (args.auth or args.logout or is_lookup):
        parser.error("choose --auth, --npsso, --cookies FILE, --me, --user NAME or --logout")
    if args.no_session and not is_lookup:
        parser.error("--no-session requires --me or --user")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.logout:
            from psn_session import locked_session

            with locked_session() as path:
                if path is not None:
                    path.unlink(missing_ok=True)
            print("Local PSN session cleared.", file=sys.stderr)
            return 0
        if args.user == "":
            args.user = terminal_input("PSN Online ID: ", masked=False)
        result = lookup(
            args.user,
            auth=args.auth,
            signed_in=args.npsso,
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

    if result is None:
        return 0
    account, name = result
    if name is not None:
        print(f"PSN Online ID: {name}")
    encoded = base64.b64encode(account.to_bytes(8, "little")).decode("ascii")
    print(f"Hex (Saves): {account:016x}")
    print(f"Decimal (PSN Account ID): {account}")
    print(f"Base64 (Chiaki): {encoded}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
