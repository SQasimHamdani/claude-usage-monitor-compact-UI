"""
macOS Menu Bar Icon
====================

Runs the pystray icon inside pywebview's AppKit loop and adapts it:

* every AppKit call made from a worker thread is moved to the main thread,
* every menu or click action is moved off the main thread, so that it can
  wait for the popup without deadlocking,
* a left-click opens the popup and a right-click opens the menu,
* the icon is drawn from the full-size image, so it is sharp on Retina.

This reaches into pystray's private methods; the version is pinned in
``requirements-macos.txt``.
"""
from __future__ import annotations

import io
import threading
from typing import Any, Callable

from .macos import tray_activate_callback
from .main_thread_macos import post_to_main, run_on_main

__all__ = ['adapt_icon', 'create_on_ui_thread', 'run_tray_icon', 'status_item_center']

# Height of the menu bar image in points.
_ICON_POINTS = 18

_icons: list[Any] = []
_handler_classes: list[Any] = []


def create_on_ui_thread(factory: Callable[[], Any]) -> Any:
    """Run *factory*, which builds AppKit objects, on the main thread."""
    return run_on_main(factory)


def run_tray_icon(icon: Any, setup: Callable[[Any], None]) -> None:
    """Attach *icon* to the running AppKit loop and block until it is stopped."""
    stopped = threading.Event()

    def start() -> None:
        import AppKit

        # Menu bar app: no Dock icon, no application menu.
        AppKit.NSApplication.sharedApplication().setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
        adapt_icon(icon, stopped)
        icon.run_detached(setup=setup)

    run_on_main(start)
    stopped.wait()


def status_item_center() -> float | None:
    """Return the screen x-coordinate of the icon's centre.  Main thread only."""
    if not _icons:
        return None
    window = _icons[0]._status_item.button().window()
    if window is None:
        return None
    frame = window.frame()

    return frame.origin.x + frame.size.width / 2


def adapt_icon(icon: Any, stopped: threading.Event) -> None:
    """Replace the pystray methods that would misbehave under a foreign main loop."""
    _icons[:] = [icon]
    original_show, original_hide = icon._show, icon._hide
    original_title, original_menu = icon._update_title, icon._update_menu
    original_handler = icon._handler

    def draw_image() -> None:
        if icon._icon_image is None:
            icon._icon_image = _to_ns_image(icon.icon)
            icon._status_item.button().setImage_(icon._icon_image)

    def update_icon() -> None:
        icon._icon_image = None
        if icon.visible:
            draw_image()
            icon._icon_valid = True

    def update_menu() -> None:
        original_menu()
        _route_clicks(icon)

    def menu_handler(item: Any) -> Callable[[Any], None]:
        action = original_handler(item)

        return lambda source: _in_background(lambda: action(source))

    def stop_icon() -> None:
        # pystray's own version stops the whole application, popup host included.
        post_to_main(lambda: icon._status_bar.removeStatusItem_(icon._status_item))
        stopped.set()

    # Posted, never awaited: stop() joins the setup thread, so a setup thread
    # waiting for the main thread could deadlock against it.
    icon._assert_image = draw_image
    icon._show = lambda: post_to_main(original_show)
    icon._hide = lambda: post_to_main(original_hide)
    icon._update_title = lambda: post_to_main(original_title)
    icon._update_icon = lambda: post_to_main(update_icon)
    icon._update_menu = lambda: post_to_main(update_menu)
    icon._handler = menu_handler
    icon._stop = stop_icon


def _in_background(function: Callable[[], Any]) -> None:
    threading.Thread(target=function, daemon=True).start()


def _to_ns_image(image: Any) -> Any:
    import AppKit
    import Foundation

    buffer = io.BytesIO()
    image.save(buffer, 'png')
    data = buffer.getvalue()
    ns_image = AppKit.NSImage.alloc().initWithData_(Foundation.NSData.dataWithBytes_length_(data, len(data)))
    ns_image.setSize_((_ICON_POINTS, _ICON_POINTS))

    return ns_image


def _route_clicks(icon: Any) -> None:
    """Take the menu off the status item so that a left-click can do something else."""
    import AppKit

    handler = _click_handler(icon)
    button = icon._status_item.button()
    icon._status_item.setMenu_(None)
    button.setTarget_(handler)
    button.setAction_(b'clicked:')
    button.sendActionOn_(AppKit.NSEventMaskLeftMouseUp | AppKit.NSEventMaskRightMouseUp)


def _click_handler(icon: Any) -> Any:
    handler = getattr(icon, '_click_handler', None)
    if handler is not None:
        return handler

    if not _handler_classes:
        _handler_classes.append(_define_handler_class())
    handler = _handler_classes[0].alloc().init()
    handler.icon = icon
    icon._click_handler = handler

    return handler


def _define_handler_class() -> Any:
    import AppKit
    import Foundation
    import objc

    class UsageMonitorClickHandler(Foundation.NSObject):
        @objc.namedSelector(b'clicked:')
        def clicked(self, sender: Any) -> None:
            event = AppKit.NSApplication.sharedApplication().currentEvent()
            secondary = event is not None and (
                event.type() == AppKit.NSEventTypeRightMouseUp or event.modifierFlags() & AppKit.NSEventModifierFlagControl
            )
            callback = tray_activate_callback()
            menu_handle = getattr(self.icon, '_menu_handle', None)
            if not secondary and callback is not None:
                _in_background(callback)
            elif menu_handle:
                self.icon._status_item.popUpStatusItemMenu_(menu_handle[0])

    return UsageMonitorClickHandler
