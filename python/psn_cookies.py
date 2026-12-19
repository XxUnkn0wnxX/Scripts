"""Import an explicit cookie export for one request to Sony's session page."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests

from psn_session import SESSION_URL, SessionError, valid_npsso

ENDPOINT = urlsplit(SESSION_URL)
MAX_EXPORT_BYTES = 8 * 1024 * 1024
MAX_HEADER_BYTES = 16 * 1024
INVALID = (
    "Invalid cookies. Sign in to PlayStation and export fresh cookies for ca.account.sony.com."
)


def _rows(text: str):
    if text.lstrip().startswith(("[", "{")):
        rows = json.loads(text)
        if isinstance(rows, dict):
            rows = rows.get("cookies")
        if not isinstance(rows, list):
            raise ValueError
        for row in rows:
            if isinstance(row, dict):
                yield row
        return

    # Netscape cookies.txt is tab-separated. HttpOnly entries look like comments.
    for line in text.splitlines():
        if line.startswith("#HttpOnly_"):
            line = line.removeprefix("#HttpOnly_")
        elif not line or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 7:
            continue
        domain, subdomains, path, secure, expiry, name, value = fields
        if subdomains not in ("TRUE", "FALSE") or secure not in ("TRUE", "FALSE"):
            continue
        if expiry and not re.fullmatch(r"[0-9]{1,16}", expiry):
            continue
        yield {
            "domain": domain,
            "hostOnly": subdomains == "FALSE",
            "path": path,
            "expirationDate": int(expiry or 0),
            "name": name,
            "value": value,
        }


def _eligible(row: dict, now: float) -> bool:
    domain = row.get("domain")
    path = row.get("path")
    if not isinstance(domain, str) or not isinstance(path, str) or not path.startswith("/"):
        return False
    host_only = row.get("hostOnly", not domain.startswith("."))
    host = domain.lower().removeprefix(".")
    if not isinstance(host_only, bool) or (host_only and domain.startswith(".")):
        return False
    if host != ENDPOINT.hostname and (host_only or host not in ("account.sony.com", "sony.com")):
        return False
    prefix = path if path.endswith("/") else path + "/"
    if path != ENDPOINT.path and not ENDPOINT.path.startswith(prefix):
        return False
    expiry = row.get("expirationDate", row.get("expires", 0))
    if row.get("session") is True and expiry in (None, -1):
        expiry = 0
    if type(expiry) not in (int, float):
        return False
    if expiry != 0 and not now < expiry < 1e12:
        return False
    name, value = row.get("name"), row.get("value")
    return (
        isinstance(name, str)
        and re.fullmatch(r"[!#$%&'*+.^_\x60|~0-9A-Za-z-]+", name) is not None
        and isinstance(value, str)
        and re.fullmatch(r"[\x21-\x3a\x3c-\x7e]+", value) is not None
    )


def _load_cookies(path: Path) -> dict[str, str]:
    try:
        path = path.expanduser()
        if not path.is_file():
            raise OSError
        with path.open("rb") as stream:
            data = stream.read(MAX_EXPORT_BYTES + 1)
    except (OSError, RuntimeError):
        raise SessionError(
            "Cannot read the cookie export. Pass --cookies a readable file."
        ) from None
    if len(data) > MAX_EXPORT_BYTES:
        raise SessionError("Cookie export too large. Export only Sony cookies.")
    cookies = {}
    size = 0
    now = time.time()
    try:
        for row in _rows(data.decode("utf-8-sig")):
            if not _eligible(row, now):
                continue
            name, value = row["name"], row["value"]
            if name in cookies:
                if cookies[name] != value:
                    raise SessionError("Invalid cookies. Export just one signed-in Sony profile.")
                continue
            size += len(name) + len(value) + 3
            if size > MAX_HEADER_BYTES:
                raise SessionError("Cookie header too large. Export only Sony cookies.")
            cookies[name] = value
    except (ValueError, RecursionError):
        raise SessionError(INVALID) from None
    if not cookies:
        raise SessionError(INVALID)
    return cookies


def npsso_from_cookies(path: Path) -> str:
    """Use the export in memory only. Never forward cookies to a redirect target."""
    cookies = _load_cookies(path)
    try:
        with requests.Session() as session:
            session.trust_env = False
            response = session.get(
                SESSION_URL, cookies=cookies, allow_redirects=False, timeout=(5, 15), verify=True
            )
            if response.status_code == 429:
                raise SessionError("Sony rate-limited the cookie check. Try again later.")
            if response.status_code >= 500:
                raise SessionError("Sony's session page is unavailable. Try again later.")
            if response.status_code != 200:
                raise SessionError(INVALID)
            payload = response.json()
    except (ValueError, RecursionError):
        raise SessionError(INVALID) from None
    except requests.RequestException:
        raise SessionError(
            "Could not reach Sony to check the cookies. Check your connection."
        ) from None
    if not isinstance(payload, dict) or not valid_npsso(payload.get("npsso")):
        raise SessionError(INVALID)
    return payload["npsso"]
