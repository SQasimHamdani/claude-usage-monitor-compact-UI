"""
macOS Smoke Test
=================

Runs the real app on a Mac with made-up usage data: menu bar icon, popup,
screenshot, quit.  Not part of the unit tests; no request leaves the machine.

Run:  python tests/macos_smoke.py screenshot.png
"""
from __future__ import annotations

import datetime
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ['CLAUDE_CONFIG_DIR'] = tempfile.mkdtemp()
os.environ['PYWEBVIEW_LOG'] = 'debug'

import webview  # type: ignore[import-untyped]  # no type stubs available

from usage_monitor_for_claude import app as app_module
from usage_monitor_for_claude import cache as cache_module
from usage_monitor_for_claude import popup as popup_module
from usage_monitor_for_claude.platforms import load_font
from usage_monitor_for_claude.platforms.tray import create_on_ui_thread

failures: list[str] = []


def in_hours(hours: float) -> str:
    return (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=hours)).isoformat()


cache_module.fetch_usage = lambda: {
    'five_hour': {'utilization': 36.0, 'resets_at': in_hours(2)},
    'seven_day': {'utilization': 100.0, 'resets_at': in_hours(72)},
}
cache_module.fetch_profile = lambda: {'account': {'uuid': 'smoke'}, 'organization': {'organization_type': 'claude_max'}}
cache_module.read_access_token = lambda: 'smoke-test-placeholder'
cache_module.fetch_prepaid_credits = lambda *_args: None
popup_module.read_subscription_type = lambda: 'max'


def wait_for(condition, seconds: float = 30.0) -> None:
    deadline = time.time() + seconds
    while not condition():
        if time.time() > deadline:
            dump_threads()
            raise TimeoutError('timed out')
        time.sleep(0.2)


def dump_threads() -> None:
    """Print what every thread is doing and how far the popup got."""
    names = {thread.ident: thread.name for thread in threading.enumerate()}
    for ident, frame in sys._current_frames().items():
        print(f'--- {names.get(ident, ident)}', flush=True)
        print(''.join(traceback.format_stack(frame)[-6:]), flush=True)
    for popup in opened:
        state = {name: getattr(popup, name, None) for name in ('_prepared', '_shown', '_running', '_loaded')}
        print(f'popup: {state}', flush=True)
    for window in webview.windows:
        events = {name: getattr(window.events, name).is_set() for name in ('initialized', 'shown', 'before_load', 'loaded')}
        print(f'window {window.uid}: {window.real_url} {events}', flush=True)


opened: list = []


def drive(screenshot: str) -> None:
    original = popup_module.UsagePopup._initialise

    def initialise(popup) -> None:
        opened.append(popup)
        original(popup)

    popup_module.UsagePopup._initialise = initialise
    try:
        app = create_on_ui_thread(app_module.UsageMonitorForClaude)
        runner = threading.Thread(target=app.run, daemon=True)
        runner.start()
        wait_for(lambda: app.cache.usage)
        for attempt in (1, 2):
            app._popup_closed_at = 0.0
            app.on_show_popup()
            wait_for(lambda: len(opened) == attempt and opened[-1]._shown)
            time.sleep(2)
            window = opened[-1]._window
            frame = window.native.frame()
            print(f'opening {attempt}: size {frame.size.width}x{frame.size.height} at {frame.origin.x},{frame.origin.y}', flush=True)
            print('text:', window.evaluate_js('document.body.innerText.replace(/\\s+/g, " ")'), flush=True)
            clipped = window.evaluate_js("[...document.querySelectorAll('.compact-label')].filter(e => e.scrollWidth > e.clientWidth).length")
            if clipped:
                failures.append(f'{clipped} bar label(s) are cut off')
            subprocess.run(['screencapture', '-x', screenshot], check=False)
            opened[-1]._close()
            time.sleep(1)
        app.on_quit()
        runner.join(10)
        if runner.is_alive():
            failures.append('the app did not stop on quit')
    except Exception:
        failures.append(traceback.format_exc())
    finally:
        for window in list(webview.windows):
            window.destroy()


# A font without the glyph draws the same box for it as for any unknown character.
_symbols = load_font(36, symbol=True)
if bytes(_symbols.getmask('\u2715')) == bytes(_symbols.getmask('\U0010fffd')):
    failures.append('the symbol font cannot draw the blocked sign')

threading.excepthook = lambda args: failures.append(f'{args.exc_type.__name__}: {args.exc_value}')
webview.create_window('', html='', hidden=True)
webview.start(func=drive, args=(sys.argv[1] if len(sys.argv) > 1 else 'smoke.png',))
if failures:
    print('\n'.join(failures), flush=True)
    sys.exit(1)
print('smoke test passed', flush=True)
