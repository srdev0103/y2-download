"""Runs changes to the app's native window on its UI thread.

pywebview's native window (an NSWindow on a Mac, a WinForms Form on Windows)
may only be changed on the UI thread, but the page's calls arrive on others.
"""
from __future__ import annotations

import logging
from typing import Callable

import config

log = logging.getLogger(__name__)


def run(window, apply: Callable[[object], None], on_ui_thread: bool = False) -> bool:
    """Call apply(native window) on the UI thread. Pass on_ui_thread=True when
    already there (a before_show handler). False if there is no window to change."""
    native = getattr(window, 'native', None)
    if native is None or not (config.IS_MAC or config.IS_WINDOWS):
        return False
    if on_ui_thread:
        apply(native)
    elif config.IS_MAC:
        from PyObjCTools import AppHelper
        AppHelper.callAfter(apply, native)
    else:
        from System import Action
        native.Invoke(Action(lambda: apply(native)))
    return True


def fit_on_screen(window, share: float = 0.94) -> None:
    """Before the window first shows: shrink it to fit the screen's free area
    (minus the Dock, menu bar or taskbar), so all its edges can be reached to
    resize it. On a small or high-scaling screen (a laptop at 150% on Windows)
    the usual size can be taller than the screen. Call on the UI thread."""
    def apply(win):
        try:
            if config.IS_MAC:
                import AppKit
                screen = win.screen() or AppKit.NSScreen.mainScreen()
                if screen is None:
                    return
                area, frame = screen.visibleFrame(), win.frame()
                w = min(frame.size.width, area.size.width * share)
                h = min(frame.size.height, area.size.height * share)
                log.info('Window %dx%d on a %dx%d screen area: %s', frame.size.width, frame.size.height,
                         area.size.width, area.size.height, 'fits' if (w, h) == (frame.size.width, frame.size.height) else f'now {w:.0f}x{h:.0f}')
                if (w, h) != (frame.size.width, frame.size.height):
                    win.setFrame_display_(AppKit.NSMakeRect(
                        area.origin.x + (area.size.width - w) / 2,
                        area.origin.y + (area.size.height - h) / 2, w, h), False)
            else:
                from System.Drawing import Size
                from System.Windows.Forms import Screen

                area = Screen.FromHandle(win.Handle).WorkingArea  # physical pixels, like win.Size
                w = min(win.Width, int(area.Width * share))
                h = min(win.Height, int(area.Height * share))
                log.info('Window %dx%d on a %dx%d screen area: %s', win.Width, win.Height,
                         area.Width, area.Height, 'fits' if (w, h) == (win.Width, win.Height) else f'now {w}x{h}')
                if (w, h) != (win.Width, win.Height):
                    win.Size = Size(w, h)  # the window is centred when it first shows
        except Exception:  # keep the usual size
            log.exception('Could not fit the window on the screen')

    run(window, apply, on_ui_thread=True)
