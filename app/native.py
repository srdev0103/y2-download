"""Runs changes to the app's native window on its UI thread.

pywebview's native window (an NSWindow on a Mac, a WinForms Form on Windows)
may only be changed on the UI thread, but the page's calls arrive on others.
"""
from __future__ import annotations

from typing import Callable

import config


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
