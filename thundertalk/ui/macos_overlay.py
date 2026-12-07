"""Native Space policy for the non-activating dictation panel."""
from __future__ import annotations

import logging
import sys

from PySide6.QtGui import QGuiApplication

from thundertalk.core.audio_diagnostics import audio_diagnostic

log = logging.getLogger(__name__)


def prepare_overlay(widget) -> None:
    """Discard a hidden native panel left in the previous fullscreen Space.

    A QWidget being visible and its NSWindow belonging to the active Space
    are separate states. Recreate only the native surface, before showing;
    keep the widget, position, timers and recording state intact.
    """
    if sys.platform != "darwin" or QGuiApplication.platformName() != "cocoa":
        return
    if widget.windowHandle() is None or widget.isVisible():
        return
    try:
        import objc
        window = objc.objc_object(c_void_p=int(widget.winId())).window()
        if window is not None:
            _recreate_hidden_window(widget, window)
    except Exception as exc:
        audio_diagnostic("hud_space_refresh_failed", error=type(exc).__name__)


def _recreate_hidden_window(widget, window) -> None:
    if not widget.isVisible() and not window.isOnActiveSpace():
        widget.destroy()
        audio_diagnostic("hud_space_recreated")


def configure_overlay(widget) -> None:
    # winId is an NSView only with the Cocoa platform (not offscreen tests).
    if sys.platform != "darwin" or QGuiApplication.platformName() != "cocoa":
        return
    try:
        import AppKit
        import objc

        view = objc.objc_object(c_void_p=int(widget.winId()))
        window = view.window()
        if window is None:
            log.warning("HUD native window unavailable")
            return
        configure_window(window, AppKit)
    except Exception as exc:
        audio_diagnostic("hud_native_failed", error=type(exc).__name__)
        # A visual courtesy must never interrupt recording or text insertion.
        log.warning("HUD native Space configuration failed", exc_info=True)


def configure_window(window, kit) -> None:
    """Keep Qt's panel and level; change only Space and activation policy."""
    before = int(window.collectionBehavior())
    behavior = before & ~(
        kit.NSWindowCollectionBehaviorMoveToActiveSpace
        | kit.NSWindowCollectionBehaviorFullScreenPrimary
        | kit.NSWindowCollectionBehaviorFullScreenNone
    )
    behavior |= (kit.NSWindowCollectionBehaviorCanJoinAllSpaces
                 | kit.NSWindowCollectionBehaviorFullScreenAuxiliary)
    # Since macOS 13, joining another application's fullscreen Space has an
    # explicit policy. Request it even while our own main window is open.
    # Do not rely on closing ThunderTalk's settings window to switch the app
    # to Accessory activation policy.
    join_apps = getattr(kit, "NSWindowCollectionBehaviorCanJoinAllApplications", 0)
    if join_apps:
        behavior &= ~(getattr(kit, "NSWindowCollectionBehaviorPrimary", 0)
                      | getattr(kit, "NSWindowCollectionBehaviorAuxiliary", 0))
        behavior |= join_apps
    # Qt.Tool creates an NSPanel. Do not replace Qt's native object or delegate.
    if window.isKindOfClass_(kit.NSPanel):
        if not window.styleMask() & kit.NSWindowStyleMaskNonactivatingPanel:
            window.setStyleMask_(window.styleMask() | kit.NSWindowStyleMaskNonactivatingPanel)
        window.setBecomesKeyOnlyIfNeeded_(True)
        window.setHidesOnDeactivate_(False)
    if behavior != before:                    # called three times per show: act and log once
        window.setCollectionBehavior_(behavior)
        log.debug("HUD native class=%s behavior=%#x->%#x style=%#x level=%s can_key=%s",
                  window.className(), before, int(window.collectionBehavior()),
                  int(window.styleMask()), window.level(), window.canBecomeKeyWindow())
