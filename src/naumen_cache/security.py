"""Local bearer credentials and exclusive application access to a database."""

from __future__ import annotations

import ctypes
import errno
import hmac
import os
import re
import secrets
import stat
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

_TOKEN_FORMAT = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)


class SecurityError(RuntimeError):
    """The local security operation could not be completed."""


class LeaseBusy(SecurityError):
    """Another cooperating process already holds the lease."""


def ensure_private_directory(path: Path) -> None:
    """Create per-user state storage or validate the existing directory."""
    try:
        path.mkdir(parents=True, mode=0o700, exist_ok=True)
        details = path.lstat()
        if path.is_junction() or not stat.S_ISDIR(details.st_mode):
            raise SecurityError("Local state path must be a regular directory")
        if sys.platform != "win32" and (details.st_uid != os.getuid() or details.st_mode & 0o077):
            raise SecurityError(
                "Local state directory must be owned and accessible only by the user"
            )
    except OSError as exc:
        raise SecurityError("Could not open the local state directory") from exc


def _lock_file(handle: BinaryIO) -> None:
    try:
        if sys.platform == "win32":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        if exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
            raise LeaseBusy("Another process holds the local lease") from None
        raise SecurityError("Could not lock the lease file") from exc


@contextmanager
def _exclusive_file(path: Path) -> Iterator[None]:
    ensure_private_directory(path.parent)
    if path.is_symlink() or path.is_junction():
        raise SecurityError("Local lease path cannot be a symbolic link")
    try:
        flags = os.O_RDWR | os.O_CREAT
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        descriptor = os.open(path, flags, 0o600)
    except OSError as exc:
        raise SecurityError("Could not open the local lease file") from exc
    # Keep the lease file itself present. Closing the handle releases the OS lock.
    with os.fdopen(descriptor, "r+b") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise SecurityError("Local lease must be a regular file")
        _lock_file(handle)
        yield


@contextmanager
def database_lease(path: Path) -> Iterator[None]:
    """Hold for the life of a database server or a single offline operation."""
    if path.is_symlink() or path.parent.is_symlink() or path.parent.is_junction():
        raise SecurityError("Local database path cannot be a symbolic link")
    canonical = path.resolve()
    with _exclusive_file(canonical.with_name(f"{canonical.name}.lease")):
        yield


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.c_uint32),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def _dpapi(data: bytes, *, decrypt: bool) -> bytes:
    """Use current-user Windows DPAPI with no interactive prompt."""
    if sys.platform != "win32":
        raise SecurityError("Windows DPAPI is unavailable on this platform")
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    transform = crypt32.CryptUnprotectData if decrypt else crypt32.CryptProtectData
    transform.argtypes = (
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(_DataBlob),
    )
    transform.restype = ctypes.c_int
    kernel32.LocalFree.argtypes = (ctypes.c_void_p,)
    kernel32.LocalFree.restype = ctypes.c_void_p
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source = _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    target = _DataBlob()
    protect_ui_forbidden = 0x01
    if not transform(
        ctypes.byref(source), None, None, None, None, protect_ui_forbidden, ctypes.byref(target)
    ):
        raise SecurityError("Windows DPAPI could not process the local credential")
    try:
        return ctypes.string_at(target.pbData, target.cbData)
    finally:
        if target.pbData:
            if decrypt:
                ctypes.memset(target.pbData, 0, target.cbData)
            kernel32.LocalFree(target.pbData)


def _read_credential(path: Path) -> bytes:
    flags = os.O_RDONLY
    for option in ("O_BINARY", "O_NOFOLLOW", "O_NONBLOCK"):
        flags |= getattr(os, option, 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, "rb") as handle:
        details = os.fstat(handle.fileno())
        if not stat.S_ISREG(details.st_mode) or details.st_size > 65536:
            raise SecurityError("Invalid local credential file")
        if sys.platform != "win32" and (details.st_uid != os.getuid() or details.st_mode & 0o077):
            raise SecurityError("Local credential file must be owned and readable only by the user")
        return handle.read(65537)


def _write_credential(path: Path, value: bytes) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=".credential-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def ensure_token(path: Path) -> str:
    """Read the persistent credential, provisioning it on first use."""
    token_path = path.absolute()
    lock = token_path.with_name(f"{token_path.name}.lease")
    with _exclusive_file(lock):
        try:
            if token_path.is_symlink():
                raise SecurityError("Local credential path is a symbolic link")
            try:
                stored = _read_credential(token_path)
            except FileNotFoundError:
                token = secrets.token_urlsafe(32)
                value = token.encode("ascii")
                if os.name == "nt":
                    value = _dpapi(value, decrypt=False)
                _write_credential(token_path, value)
                return token
            if os.name == "nt":
                stored = _dpapi(stored, decrypt=True)
            token = stored.decode("ascii")
        except (OSError, UnicodeError) as exc:
            raise SecurityError("Could not read or create the local credential") from exc
        if _TOKEN_FORMAT.fullmatch(token) is None:
            raise SecurityError("Invalid local credential")
        return token


def verify_bearer(header: str | None, token: str) -> bool:
    if header is None:
        return False
    scheme, _, supplied = header.partition(" ")
    if scheme.lower() != "bearer" or _TOKEN_FORMAT.fullmatch(supplied) is None:
        return False
    return hmac.compare_digest(supplied, token)
