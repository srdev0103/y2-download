"""Window opacity: the whole window, contents included, drawn see-through.

The window keeps working as usual at any opacity: clicks and typing still go
to it, not to what shows through.

- Mac: NSWindow alphaValue.
- Windows: the form's Opacity, which makes it a layered window while below 100%.
"""
from __future__ import annotations

import logging
from typing import Callable

import config
import native

log = logging.getLogger(__name__)

# Below this the window gets hard to find again on a busy screen.
MIN_PERCENT, MAX_PERCENT = 30, 100


def clamp(percent) -> int:
    """A whole percentage within the allowed range (100 for anything unreadable)."""
    try:
        value = round(float(percent))
    except (TypeError, ValueError, OverflowError):
        return MAX_PERCENT
    return max(MIN_PERCENT, min(MAX_PERCENT, value))


def set_opacity(window, percent, on_ui_thread: bool = False,
                after_restyle: Callable[[], None] | None = None) -> None:
    """Draw the window at percent opacity (30-100).

    after_restyle runs on the UI thread when Windows switches the window into
    or out of layered mode (crossing 100%), for settings to apply again."""
    alpha = clamp(percent) / 100
    if config.IS_MAC:
        def apply(win):
            win.setAlphaValue_(alpha)
    else:
        def apply(win):
            was_layered = win.Opacity < 1
            win.Opacity = alpha
            if after_restyle and was_layered != (alpha < 1):
                after_restyle()
    if native.run(window, apply, on_ui_thread):
        log.debug('Window opacity %d%%', round(alpha * 100))
