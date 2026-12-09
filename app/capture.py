"""Keeps the app's window out of screen sharing, recordings and screenshots.

The window stays on screen and works as usual for the person using it; only
captures leave it out, for as long as the setting is on (it is by default).
Nothing else is touched: no app is closed and screen recorders keep running.

- Mac: the window is marked as not shareable (NSWindow sharingType "none").
  Full-screen shares, single-window shares and screenshots show nothing there.
- Windows 10 (version 2004) and 11: the window is excluded from capture
  (SetWindowDisplayAffinity with WDA_EXCLUDEFROMCAPTURE). Older Windows shows
  a black box in its place instead.
"""
from __future__ import annotations

import logging

import config
import native

log = logging.getLogger(__name__)

_NS_SHARING_NONE, _NS_SHARING_READ_ONLY = 0, 1
_WDA_NONE, _WDA_EXCLUDEFROMCAPTURE = 0x00, 0x11


def set_hidden(window, hidden: bool, on_ui_thread: bool = False) -> None:
    """Leave the window out of captures, or let captures show it again.

    Pass on_ui_thread=True when already on the window's UI thread."""
    if config.IS_MAC:
        def apply(win):
            win.setSharingType_(_NS_SHARING_NONE if hidden else _NS_SHARING_READ_ONLY)
    else:
        def apply(win):
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.WinDLL('user32', use_last_error=True)
            user32.SetWindowDisplayAffinity.argtypes = (wintypes.HWND, wintypes.DWORD)
            user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
            hwnd = win.Handle.ToInt64()
            if not user32.SetWindowDisplayAffinity(hwnd, _WDA_EXCLUDEFROMCAPTURE if hidden else _WDA_NONE):
                log.warning('Could not change screen-capture protection (Windows error %s)', ctypes.get_last_error())

    if native.run(window, apply, on_ui_thread):
        log.info('Window %s screen captures', 'left out of' if hidden else 'shown in')
