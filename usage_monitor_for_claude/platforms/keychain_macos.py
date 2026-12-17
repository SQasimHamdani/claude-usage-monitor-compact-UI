"""
macOS Keychain
===============

Reads the login Claude Code stores in the Keychain.  **Read-only**: the only
command run is ``security find-generic-password``, so this app cannot change
or delete the login.  The value is kept in memory only.
"""
from __future__ import annotations

import hashlib
import subprocess
import threading
import time
from pathlib import Path

__all__ = ['forget_stored_credentials', 'keychain_service_names', 'read_stored_credentials']

_SECURITY = '/usr/bin/security'
_SERVICE = 'Claude Code-credentials'
# The poll loop asks for the token every second; do not start a process that often.
_CACHE_SECONDS = 10.0
# Long enough to answer a Keychain permission prompt.
_TIMEOUT = 30.0

_lock = threading.Lock()
_cache: dict[tuple[str, ...], tuple[float, str | None]] = {}


def keychain_service_names(config_dir: Path, is_default: bool) -> tuple[str, ...]:
    """Return the Keychain item names that can hold the login for *config_dir*.

    Claude Code appends a hash of a custom config directory to the name.  The
    plain name belongs to the default directory only, so a second account can
    never be answered with the first account's login.
    """
    digest = hashlib.sha256(str(config_dir).encode('utf-8')).hexdigest()[:8]
    hashed = f'{_SERVICE}-{digest}'

    return (_SERVICE, hashed) if is_default else (hashed,)


def read_stored_credentials(config_dir: Path, is_default: bool) -> str | None:
    """Return the credentials JSON from the Keychain, or None."""
    names = keychain_service_names(config_dir, is_default)
    with _lock:
        cached = _cache.get(names)
        if cached and time.monotonic() - cached[0] < _CACHE_SECONDS:
            return cached[1]

        secret = None
        for name in names:
            secret = _find_password(name)
            if secret:
                break
        _cache[names] = (time.monotonic(), secret)

        return secret


def forget_stored_credentials() -> None:
    """Drop the cached value, so that the next read sees a refreshed login."""
    with _lock:
        _cache.clear()


def _find_password(service: str) -> str | None:
    try:
        result = subprocess.run(
            [_SECURITY, 'find-generic-password', '-s', service, '-w'],
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None

    if result.returncode != 0:
        return None

    return result.stdout.strip() or None
