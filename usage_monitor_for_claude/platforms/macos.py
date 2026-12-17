"""
macOS Backend
==============

macOS implementations of the platform API.  PyObjC is imported inside the
functions that need it, so this module imports on every system.
"""
from __future__ import annotations

import functools
import locale
import os
import platform
import plistlib
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from PIL import ImageFont

from ..instance_id import config_dir_suffix, effective_config_dir, is_default_config_dir

__all__ = [
    'DIAGNOSTIC_PACKAGES', 'TOOLTIP_MAX_LENGTH', 'ask_yes_no', 'autostart_supported', 'diagnostic_display_rows',
    'diagnostic_post_init_rows', 'diagnostic_runtime_rows', 'diagnostic_system_rows', 'double_click_seconds',
    'get_idle_seconds', 'install_tray_activate_handler', 'install_tray_click_handler', 'is_autostart_enabled',
    'is_screensaver_running', 'is_workstation_locked', 'load_font', 'no_window_kwargs', 'prepare_gui_environment',
    'register_notification_identity', 'set_autostart', 'set_dpi_awareness', 'setup_console', 'show_error_box',
    'show_notification', 'show_topmost_error', 'show_warning_box', 'sync_autostart_path', 'system_time_format',
    'taskbar_uses_light_theme', 'tray_activate_callback', 'watch_theme_change',
]

DIAGNOSTIC_PACKAGES = ('pywebview', 'pystray', 'Pillow', 'requests', 'pyobjc-core')
TOOLTIP_MAX_LENGTH: int | None = None

LAUNCH_AGENTS = Path.home() / 'Library' / 'LaunchAgents'
_AGENT_LABEL = 'com.sqasimhamdani.usage-monitor-for-claude'

# An app started from Finder gets a minimal PATH that does not contain the CLI.
_CLI_DIRECTORIES = (str(Path.home() / '.local' / 'bin'), '/opt/homebrew/bin', '/usr/local/bin')

_DEFAULT_DOUBLE_CLICK_SECONDS = 0.4
_THEME_POLL_SECONDS = 5.0
_TEXT_FONT = '/System/Library/Fonts/Supplemental/Arial Bold.ttf'
_SYMBOL_FONT = '/System/Library/Fonts/Apple Symbols.ttf'

# Title and message are passed as arguments, never pasted into the script text.
_ALERT_SCRIPT = (
    'on run argv\n'
    'display dialog (item 2 of argv) with title (item 1 of argv) buttons {"OK"} default button "OK" with icon caution\n'
    'end run'
)
_QUESTION_SCRIPT = (
    'on run argv\n'
    'display dialog (item 2 of argv) with title (item 1 of argv) buttons {"No", "Yes"} default button "No"\n'
    'return button returned of result\n'
    'end run'
)

_activate_callbacks: list[Callable[[], None]] = []


def no_window_kwargs() -> dict[str, Any]:
    """Return no keyword arguments: there are no console windows to hide."""
    return {}


def show_error_box(message: str, title: str) -> None:
    """Show a modal error dialog, falling back to stderr."""
    if _run_applescript(_ALERT_SCRIPT, title, message) is None:
        print(f'{title}: {message}', file=sys.stderr, flush=True)


def show_warning_box(message: str, title: str) -> None:
    """Show a modal warning dialog."""
    show_error_box(message, title)


def show_topmost_error(message: str, title: str) -> None:
    """Show an error dialog, used while no window exists yet."""
    show_error_box(message, title)


def ask_yes_no(message: str, title: str) -> bool:
    """Ask a yes/no question.  Declines when no dialog can be shown."""
    return _run_applescript(_QUESTION_SCRIPT, title, message) == 'Yes'


def _run_applescript(script: str, title: str, message: str) -> str | None:
    try:
        result = subprocess.run(
            ['/usr/bin/osascript', '-e', script, title, message[:2000]],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
        )
    except OSError:
        return None

    return result.stdout.strip() if result.returncode == 0 else None


def system_time_format() -> str:
    """Return ``'24h'`` or ``'12h'`` for the user's clock setting."""
    if _read_global_default('AppleICUForce24HourTime') == '1':
        return '24h'
    if _read_global_default('AppleICUForce12HourTime') == '1':
        return '12h'
    try:
        pattern = locale.nl_langinfo(locale.T_FMT)
    except (AttributeError, ValueError):
        return '24h'

    return '12h' if ('%p' in pattern or '%I' in pattern) else '24h'


def _read_global_default(key: str) -> str | None:
    try:
        result = subprocess.run(['/usr/bin/defaults', 'read', '-g', key], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None

    return result.stdout.strip() if result.returncode == 0 else None


def double_click_seconds() -> float:
    """Return the default double-click interval in seconds."""
    return _DEFAULT_DOUBLE_CLICK_SECONDS


def get_idle_seconds() -> float:
    """Return seconds since the last keyboard or mouse input, 0.0 on failure."""
    try:
        import Quartz

        return float(Quartz.CGEventSourceSecondsSinceLastEventType(Quartz.kCGEventSourceStateCombinedSessionState, Quartz.kCGAnyInputEventType))
    except Exception:
        return 0.0


def is_workstation_locked() -> bool:
    """Return True if the screen is locked."""
    try:
        import Quartz

        session = Quartz.CGSessionCopyCurrentDictionary()
    except Exception:
        return False

    return bool(session and session.get('CGSSessionScreenIsLocked'))


def is_screensaver_running() -> bool:
    """Return False: the lock that follows the screensaver is reported above."""
    return False


@functools.lru_cache(maxsize=None)
def load_font(size: int, symbol: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load font at given size. Use symbol=True for Unicode glyphs not in the text face."""
    try:
        return ImageFont.truetype(_SYMBOL_FONT if symbol else _TEXT_FONT, size)
    except OSError:
        return ImageFont.load_default()


def taskbar_uses_light_theme() -> bool:
    """Return True unless macOS is in Dark mode."""
    return _read_global_default('AppleInterfaceStyle') != 'Dark'


def watch_theme_change(callback: Callable[[], None]) -> None:
    """Block the current thread and call *callback* whenever Light/Dark mode changes."""
    previous = taskbar_uses_light_theme()
    while True:
        time.sleep(_THEME_POLL_SECONDS)
        current = taskbar_uses_light_theme()
        if current == previous:
            continue

        previous = current
        try:
            callback()
        except Exception:
            pass


def autostart_supported() -> bool:
    """Return True: a LaunchAgent can start both the app and a source checkout."""
    return True


def is_autostart_enabled() -> bool:
    """Return True if this instance has a LaunchAgent."""
    return _agent_file().is_file()


def set_autostart(enable: bool) -> None:
    """Create or remove the LaunchAgent that starts the app at login."""
    path = _agent_file()
    if not enable:
        path.unlink(missing_ok=True)
        return

    LAUNCH_AGENTS.mkdir(parents=True, exist_ok=True)
    path.write_bytes(plistlib.dumps(_agent_entry()))


def sync_autostart_path() -> None:
    """Rewrite the LaunchAgent if the app has been moved."""
    try:
        stored = plistlib.loads(_agent_file().read_bytes())
    except (OSError, ValueError):
        return

    if stored != _agent_entry():
        set_autostart(True)


def _agent_file() -> Path:
    return LAUNCH_AGENTS / f'{_AGENT_LABEL}{config_dir_suffix()}.plist'


def _agent_entry() -> dict[str, Any]:
    frozen = getattr(sys, 'frozen', False)
    arguments = [sys.executable]
    if not frozen:
        arguments += ['-m', 'usage_monitor_for_claude']
    if not is_default_config_dir():
        arguments.append(f'--config-dir={effective_config_dir()}')

    entry: dict[str, Any] = {'Label': f'{_AGENT_LABEL}{config_dir_suffix()}', 'ProgramArguments': arguments, 'RunAtLoad': True}
    if not frozen:
        entry['WorkingDirectory'] = str(Path(__file__).resolve().parent.parent.parent)

    return entry


def prepare_gui_environment() -> None:
    """Add the usual Claude CLI locations to ``PATH``."""
    parts = os.environ.get('PATH', '').split(os.pathsep)
    parts += [directory for directory in _CLI_DIRECTORIES if directory not in parts]
    os.environ['PATH'] = os.pathsep.join(parts)


def set_dpi_awareness() -> None:
    """No-op: AppKit works in points on every display."""


def register_notification_identity() -> bool:
    """No-op that reports no registered identity."""
    return False


def show_notification(icon: Any, message: str, title: str, identity_registered: bool) -> None:
    """Show a notification through the tray icon."""
    icon.notify(message, title)


def setup_console() -> None:
    """Enable verbose console output."""
    os.environ['PYWEBVIEW_LOG'] = 'DEBUG'


def install_tray_click_handler(icon: Any, on_single_click: Callable[[], None], on_double_click: Callable[[], None]) -> bool:
    """Report that double-click is unavailable; the quick action stays in the menu."""
    return False


def install_tray_activate_handler(on_activate: Callable[[], None]) -> bool:
    """Run *on_activate* on a left-click of the menu bar icon; a right-click opens the menu."""
    _activate_callbacks[:] = [on_activate]

    return True


def tray_activate_callback() -> Callable[[], None] | None:
    """Return the left-click action, or None if none was installed."""
    return _activate_callbacks[0] if _activate_callbacks else None


def diagnostic_system_rows() -> list[tuple[str, str]]:
    """Return the platform's rows for the System section."""
    return [('OS', f'macOS {platform.mac_ver()[0]}'), ('Architecture', platform.machine())]


def diagnostic_display_rows() -> list[tuple[str, str]]:
    """Return the platform's rows for the Display section."""
    return [('Menu bar theme', 'light' if taskbar_uses_light_theme() else 'dark')]


def diagnostic_runtime_rows() -> list[tuple[str, str]]:
    """Return the platform's rows for the Runtimes section."""
    return [('Web view', 'WKWebView (system)')]


def diagnostic_post_init_rows() -> list[tuple[str, str]]:
    """Return rows that are only available once the GUI toolkit has loaded."""
    return []
