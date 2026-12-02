"""Local credential and cross-process lease checks."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from naumen_cache.security import (
    LeaseBusy,
    SecurityError,
    database_lease,
    ensure_private_directory,
    ensure_token,
    verify_bearer,
)


def test_token_is_persistent_and_only_authorizes_exact_bearer(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "access.token"
    token = ensure_token(path)
    assert len(token) == 43
    assert ensure_token(path) == token
    assert verify_bearer(f"Bearer {token}", token)
    assert verify_bearer(f"bearer {token}", token)
    assert not verify_bearer(None, token)
    assert not verify_bearer(f"Basic {token}", token)
    assert not verify_bearer(f"Bearer {token[:-1]}", token)
    assert not verify_bearer(f"Bearer {token} ", token)
    assert not verify_bearer(f"Bearer {'A' * 43}", token)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX owner-only credential file")
def test_posix_token_permissions(tmp_path: Path) -> None:
    path = tmp_path / "access.token"
    ensure_token(path)
    assert path.stat().st_mode & 0o777 == 0o600
    path.chmod(0o644)
    with pytest.raises(SecurityError, match="only by the user"):
        ensure_token(path)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows DPAPI runtime")
def test_windows_dpapi_encrypts_and_reads_binary_credentials(tmp_path: Path) -> None:
    path = tmp_path / "access.token"
    token = ensure_token(path)
    assert token.encode("ascii") not in path.read_bytes()
    assert ensure_token(path) == token


def test_invalid_credential_is_never_replaced(tmp_path: Path) -> None:
    path = tmp_path / "access.token"
    path.write_bytes(b"invalid")
    if os.name != "nt":
        path.chmod(0o600)
    with pytest.raises(SecurityError):
        ensure_token(path)
    assert path.read_bytes() == b"invalid"


def test_database_lease_is_process_wide_and_canonical(tmp_path: Path) -> None:
    database = tmp_path / "cache.sqlite3"
    alias = tmp_path / "alias" / ".." / database.name
    command = [
        sys.executable,
        "-c",
        (
            "from naumen_cache.security import database_lease; "
            "from pathlib import Path; import sys\n"
            "with database_lease(Path(sys.argv[1])): pass"
        ),
        str(alias),
    ]
    with database_lease(database):
        with pytest.raises(LeaseBusy), database_lease(alias):
            pytest.fail("the active database accepted another lease")
        blocked = subprocess.run(command, capture_output=True, check=False, timeout=5)
        assert blocked.returncode != 0
        assert b"LeaseBusy" in blocked.stderr
    subprocess.run(command, capture_output=True, check=True, timeout=5)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX directory modes")
def test_private_state_directory_rejects_unsafe_access(tmp_path: Path) -> None:
    private = tmp_path / "state"
    ensure_private_directory(private)
    assert private.stat().st_mode & 0o777 == 0o700
    private.chmod(0o755)
    with pytest.raises(SecurityError, match="owned and accessible only by the user"):
        ensure_token(private / "access.token")
    with (
        pytest.raises(SecurityError, match="owned and accessible only by the user"),
        database_lease(private / "cache.sqlite3"),
    ):
        pytest.fail("the lease accepted public state storage")
