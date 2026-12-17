"""
Tray Loop Dispatch
===================

Decides which thread creates and runs the tray icon.  Windows and Linux run
it on the caller's thread.  macOS has a single main loop, which pywebview
already owns, so the icon joins that loop.
"""
from __future__ import annotations

import sys
from typing import Any, Callable

if sys.platform == 'darwin':
    from .tray_macos import create_on_ui_thread, run_tray_icon
else:
    def create_on_ui_thread(factory: Callable[[], Any]) -> Any:
        """Run *factory* right here."""
        return factory()

    def run_tray_icon(icon: Any, setup: Callable[[Any], None]) -> None:
        """Run the icon's own loop until it is stopped."""
        icon.run(setup=setup)

__all__ = ['create_on_ui_thread', 'run_tray_icon']
