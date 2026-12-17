"""
Credential Store Dispatch
==========================

Claude Code keeps its login in ``.credentials.json`` on Windows and Linux,
and in the Keychain on macOS.  This returns the Keychain copy where there is
one; None means "read the file".
"""
from __future__ import annotations

import sys
from pathlib import Path

if sys.platform == 'darwin':
    from .keychain_macos import forget_stored_credentials, read_stored_credentials
else:
    def read_stored_credentials(config_dir: Path, is_default: bool) -> str | None:
        """Return None: the credentials live in the file on this system."""
        return None

    def forget_stored_credentials() -> None:
        """No-op: the file is read fresh every time."""

__all__ = ['forget_stored_credentials', 'read_stored_credentials']
