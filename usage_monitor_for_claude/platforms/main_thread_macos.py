"""
macOS Main Thread
==================

AppKit objects may only be touched on the main thread.  Everything that does
so goes through here.  PyObjC is imported inside the functions, so this
module imports on every system.
"""
from __future__ import annotations

import threading
from typing import Any, Callable

__all__ = ['post_to_main', 'run_on_main']

# A main loop that stops answering must not hang a worker thread for good.
_MAIN_THREAD_TIMEOUT = 5.0


def post_to_main(function: Callable[[], Any]) -> None:
    """Queue *function* on the main thread without waiting for it."""
    from PyObjCTools import AppHelper

    AppHelper.callAfter(function)


def run_on_main(function: Callable[[], Any]) -> Any:
    """Run *function* on the main thread and return its result.

    Raises
    ------
    TimeoutError
        If the main loop does not run it in time.
    """
    import Foundation

    if Foundation.NSThread.isMainThread():
        return function()

    done = threading.Event()
    outcome: dict[str, Any] = {}

    def call() -> None:
        try:
            outcome['result'] = function()
        except Exception as exc:
            outcome['error'] = exc
        finally:
            done.set()

    post_to_main(call)
    if not done.wait(_MAIN_THREAD_TIMEOUT):
        raise TimeoutError('The macOS main thread did not respond')
    if 'error' in outcome:
        raise outcome['error']

    return outcome.get('result')
