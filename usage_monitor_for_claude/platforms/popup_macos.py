"""
macOS Popup Host
=================

Window mechanics for the popup on macOS: placement under the menu bar icon,
dismissal by a click elsewhere or Escape, and the pinned-popup drag.  All
coordinates are AppKit points, measured from the bottom-left of the screen.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable

from .main_thread_macos import post_to_main, run_on_main
from .tray_macos import status_item_center

__all__ = ['FRESH_HOST_ON_OPEN', 'OPEN_TIMEOUT', 'PREWARM_WINDOW', 'REUSE_WINDOW', 'WINDOW_KWARGS', 'PopupHost', 'popup_url', 'reload_popup']

WINDOW_KWARGS = {'resizable': False, 'shadow': True}
# A window per opening; the failures that make other systems keep one do not occur here.
REUSE_WINDOW = False
PREWARM_WINDOW = False
FRESH_HOST_ON_OPEN = False
OPEN_TIMEOUT = None

_MARGIN = 8
_CORNER_RADIUS = 12
_ESCAPE_KEY_CODE = 53
_WATCH_INTERVAL = 0.2


def popup_url(path: Path) -> str:
    """Return the popup document as a ``file://`` URI.

    A window opened while the app runs gets a bare path handed to WKWebView
    as it is, which loads nothing.
    """
    return path.as_uri()


def reload_popup(window: Any, path: Path) -> None:
    """Load the bundled popup document again."""
    window.load_url(popup_url(path))


class PopupHost:
    """Window mechanics for the popup on macOS."""

    def __init__(self, window: Any, width: int) -> None:
        self._window = window
        self._width = width
        self._height = 0
        self._dismissed = threading.Event()
        self._drag_offset = (0.0, 0.0)
        self._dragging = False

    def prepare(self) -> None:
        """Put the window on screen but fully transparent, so it can be measured."""
        run_on_main(self._style_window)
        self._window.show()

    def reveal(self) -> None:
        """Make the prepared window visible and give it the keyboard."""
        def show() -> None:
            import AppKit

            AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
            self._window.native.makeKeyAndOrderFront_(None)
            self._window.native.setAlphaValue_(1.0)

        post_to_main(show)

    def hide(self) -> None:
        """Take the popup off screen."""
        self._window.hide()

    def apply_geometry(self, height: int, *, keep_position: bool, width: int | None = None) -> None:
        """Resize to *height* and, unless *keep_position*, move under the menu bar icon."""
        if width is not None:
            self._width = width
        self._height = height

        post_to_main(lambda: self._place(keep_position))

    def watch_dismiss(self, should_dismiss: Callable[[], bool], is_running: Callable[[], bool]) -> None:
        """Block until the popup should close or :meth:`stop_watch` is called.

        A click in another app, Escape, and switching to another app all
        dismiss an unpinned popup.
        """
        self._dismissed.clear()
        monitors = run_on_main(lambda: self._add_monitors(should_dismiss))
        was_active = False
        try:
            while is_running() and not self._dismissed.wait(_WATCH_INTERVAL):
                active = run_on_main(_application_is_active)
                if was_active and not active and should_dismiss():
                    break
                was_active = active
        finally:
            post_to_main(lambda: _remove_monitors(monitors))

    def stop_watch(self) -> None:
        """Wake :meth:`watch_dismiss` so it can return."""
        self._dismissed.set()

    def begin_drag(self) -> bool:
        """Remember where the pointer grabbed the window."""
        def begin() -> None:
            mouse_x, mouse_y = _mouse_location()
            origin = self._window.native.frame().origin
            self._drag_offset = (mouse_x - origin.x, mouse_y - origin.y)

        run_on_main(begin)
        self._dragging = True

        return True

    def drag(self) -> bool:
        """Move the window so the pointer keeps its grab offset."""
        if not self._dragging:
            return False

        def move() -> None:
            mouse_x, mouse_y = _mouse_location()
            self._window.native.setFrameOrigin_((mouse_x - self._drag_offset[0], mouse_y - self._drag_offset[1]))

        post_to_main(move)

        return True

    def end_drag(self, height: int, width: int | None = None) -> None:
        """Finish a drag."""
        self._dragging = False

    def _style_window(self) -> None:
        import AppKit

        window = self._window.native
        window.setAlphaValue_(0.0)
        # Stay visible on every Space, like the menu bar itself.
        window.setCollectionBehavior_(AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces)
        window.setOpaque_(False)
        window.setBackgroundColor_(AppKit.NSColor.clearColor())
        content = window.contentView()
        content.setWantsLayer_(True)
        content.layer().setCornerRadius_(_CORNER_RADIUS)
        content.layer().setMasksToBounds_(True)

    def _place(self, keep_position: bool) -> None:
        import AppKit

        window = self._window.native
        frame = window.frame()
        screen = window.screen() or AppKit.NSScreen.mainScreen()
        visible = screen.visibleFrame()
        if keep_position:
            # Keep the top edge still while the height changes.
            x = frame.origin.x
            top = frame.origin.y + frame.size.height
        else:
            right = visible.origin.x + visible.size.width
            center = status_item_center()
            x = right - self._width - _MARGIN if center is None else center - self._width / 2
            x = max(visible.origin.x + _MARGIN, min(x, right - self._width - _MARGIN))
            top = visible.origin.y + visible.size.height - _MARGIN

        window.setFrame_display_(((x, top - self._height), (self._width, self._height)), True)

    def _add_monitors(self, should_dismiss: Callable[[], bool]) -> list[Any]:
        import AppKit

        def outside_click(event: Any) -> None:
            if should_dismiss():
                self._dismissed.set()

        def key_down(event: Any) -> Any:
            if event.keyCode() == _ESCAPE_KEY_CODE and should_dismiss():
                self._dismissed.set()
                return None

            return event

        mouse_mask = AppKit.NSEventMaskLeftMouseDown | AppKit.NSEventMaskRightMouseDown

        return [
            AppKit.NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(mouse_mask, outside_click),
            AppKit.NSEvent.addLocalMonitorForEventsMatchingMask_handler_(AppKit.NSEventMaskKeyDown, key_down),
        ]


def _remove_monitors(monitors: list[Any]) -> None:
    import AppKit

    for monitor in monitors:
        if monitor is not None:
            AppKit.NSEvent.removeMonitor_(monitor)


def _application_is_active() -> bool:
    import AppKit

    return bool(AppKit.NSApplication.sharedApplication().isActive())


def _mouse_location() -> tuple[float, float]:
    import AppKit

    point = AppKit.NSEvent.mouseLocation()

    return point.x, point.y
