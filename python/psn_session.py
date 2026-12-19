"""Private, single-account session storage for psn_account_id.py."""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SESSION_URL = "https://ca.account.sony.com/api/v1/ssocookie"
WINDOWS = os.name == "nt"
FILENAME = "session.dat" if WINDOWS else "session.json"
MAX_SIZE = 128 * 1024


class SessionError(RuntimeError):
    """A safe message for the terminal. Never include stored values."""


class SignInRequired(SessionError):
    def __init__(self, reason: str) -> None:
        super().__init__(f"{reason} Sign in again with --auth, --npsso or --cookies FILE.")


def valid_npsso(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{64}", value) is not None


def _session_folder() -> Path:
    configured = os.environ.get("PSNID_HOME")
    if not configured:
        return ROOT / ".psn-auth"
    try:
        home = Path(configured).expanduser()
        if home.is_absolute():
            # Resolve the parent only. The session directory itself must not be a link.
            return home.resolve() / ".psn-auth"
    except (OSError, RuntimeError):
        raise SessionError("Cannot resolve PSNID_HOME. Check the directory path.") from None
    raise SessionError("Set PSNID_HOME to an absolute directory path.")


def _check(path: Path, *, directory: bool = False) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    valid_type = stat.S_ISDIR if directory else stat.S_ISREG
    if (
        not valid_type(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise SessionError("Refusing a linked or invalid session path.")
    if not directory and info.st_nlink != 1:
        raise SessionError("Refusing a shared session file.")
    if not WINDOWS and (info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise SessionError("Check the owner and permissions of the PSN session path.")
    return True


def _git_root(path: Path) -> Path | None:
    """Find the checkout containing the session, including linked worktrees."""
    return next((parent for parent in path.parents if (parent / ".git").exists()), None)


def _verify_ignored(path: Path) -> None:
    repo = _git_root(path)
    if repo is not None:
        try:
            check = subprocess.run(
                ["git", "check-ignore", "--quiet", "--", path.relative_to(repo).as_posix()],
                cwd=repo,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise SessionError(
                "Unable to verify the Git ignore rule. Check your Git installation."
            ) from None
        if check.returncode:
            raise SessionError(
                "Git does not ignore the session file. Refusing to save credentials."
            )


def _lock(fd: int) -> None:
    try:
        if WINDOWS:
            import msvcrt

            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise SessionError(
            "Cannot lock the session. Check for another running PSN command."
        ) from None


@contextmanager
def locked_session(*, create: bool = False):
    """Keep the lock separate from the file replaced on refresh or removed on logout."""
    folder = _session_folder()
    path = folder / FILENAME
    exists = _check(folder, directory=True)
    if create:
        _verify_ignored(path)
        if not exists:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            _check(folder, directory=True)
    elif not exists:
        yield None
        return
    lock = folder / "session.lock"
    _check(lock)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        _lock(fd)
        _check(path)
        yield path
    finally:
        os.close(fd)


def _windows_data(data: bytes, *, encrypt: bool) -> bytes:
    # DPAPI binds the encrypted file to the current Windows user. Never fall back to plaintext.
    try:
        import win32crypt

        if encrypt:
            return win32crypt.CryptProtectData(data, "PSN session", None, None, None, 1)
        return win32crypt.CryptUnprotectData(data, None, None, None, 1)[1]
    except Exception:
        raise SessionError(
            "Windows could not protect or unlock the session. Check pywin32 and your Windows account."
        ) from None


def token_fields(response: dict) -> dict:
    """Keep only values needed by PSNAWP's access-token and refresh paths."""
    if not isinstance(response, dict):
        raise SignInRequired("Invalid PSN session data.")
    result = {}
    for name in ("access_token", "refresh_token"):
        value = response.get(name)
        expiry = response.get(name + "_expires_at")
        if (
            not isinstance(value, str)
            or not value.isascii()
            or not value.isprintable()
            or not value
            or " " in value
            or len(value) > 32768
            or type(expiry) not in (float, int)
            or not 0 < expiry < 1e12
        ):
            raise SignInRequired("Invalid PSN session data.")
        result[name] = value
        result[name + "_expires_at"] = expiry
    return result


def load_session(path: Path | None) -> dict | None:
    if path is None or not _check(path):
        return None
    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_SIZE + 1)
        if len(data) > MAX_SIZE:
            raise ValueError
        record = json.loads(_windows_data(data, encrypt=False) if WINDOWS else data)
        if not isinstance(record, dict) or not isinstance(record.get("tokens"), dict):
            raise ValueError
        record["tokens"] = token_fields(record["tokens"])
        account = record.get("account_id")
        if isinstance(account, bool) or not isinstance(account, int) or not 0 < account < 1 << 64:
            raise ValueError
        if "npsso" in record and not valid_npsso(record["npsso"]):
            raise ValueError
        return record
    except (ValueError, UnicodeError, RecursionError):
        raise SignInRequired("Invalid PSN session file.") from None


def save_session(path: Path, account: int, tokens: dict, npsso: str | None = None) -> None:
    _verify_ignored(path)
    _check(path)
    record = {"account_id": account, "tokens": token_fields(tokens)}
    if npsso:
        record["npsso"] = npsso
    data = (json.dumps(record, indent=2) + "\n").encode()
    if WINDOWS:
        data = _windows_data(data, encrypt=True)
    if len(data) > MAX_SIZE:
        raise SessionError("PSN session is too large to save.")
    stream = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".session-", delete=False)
    staged = Path(stream.name)
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)
