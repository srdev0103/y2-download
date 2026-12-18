"""Mac: Y2 has no Dock icon; a menu bar icon brings the window back or quits.

Info.plist already says LSUIElement (no Dock icon, no menu bar), but pywebview
makes the app a regular one when it loads, so hide_from_dock() turns it back
into an accessory app. Without a Dock icon (or a place in Cmd-Tab) a window
behind others could not be found again, so install() adds the menu bar icon.
"""
from __future__ import annotations

import logging

import config

log = logging.getLogger(__name__)

_keep = []  # the status item and its menu target live as long as the app


def hide_from_dock() -> None:
    """Call before webview.start(), on the main thread."""
    if not config.IS_MAC:
        return
    import AppKit
    import webview.platforms.cocoa  # noqa: F401  (sets the app regular on import; undo that after)

    AppKit.NSApplication.sharedApplication().setActivationPolicy_(
        AppKit.NSApplicationActivationPolicyAccessory)


def install(window) -> None:
    """Add the menu bar icon. Call on the UI thread (a before_show handler)."""
    if not config.IS_MAC or _keep:
        return
    try:
        _install(window)
    except Exception:  # the window still works without it
        log.exception('Could not add the menu bar icon')


def _install(window) -> None:
    import AppKit
    from Foundation import NSObject

    app = AppKit.NSApplication.sharedApplication()

    class Target(NSObject):
        def show_(self, _sender):
            win = window.native
            if win is None:
                return
            if win.isMiniaturized():
                win.deminiaturize_(None)
            win.makeKeyAndOrderFront_(None)
            app.activateIgnoringOtherApps_(True)

        def quit_(self, _sender):
            app.terminate_(None)

    target = Target.alloc().init()
    menu = AppKit.NSMenu.alloc().init()
    for title, action, key in ((f'Show {config.APP_NAME}', 'show:', ''), (None, None, None),
                               (f'Quit {config.APP_NAME}', 'quit:', 'q')):
        if title is None:
            menu.addItem_(AppKit.NSMenuItem.separatorItem())
            continue
        item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, key)
        item.setTarget_(target)
        menu.addItem_(item)

    item = AppKit.NSStatusBar.systemStatusBar().statusItemWithLength_(AppKit.NSSquareStatusItemLength)
    item.button().setImage_(_icon(AppKit))
    item.button().setToolTip_(config.APP_NAME)
    item.button().setAccessibilityLabel_(config.APP_NAME)
    item.setMenu_(menu)
    _keep.extend((item, menu, target))
    log.info('Menu bar icon added')


def _icon(AppKit):
    """The app's logo (a download arrow knocked out of a rounded square) as a template image,
    so macOS colours it for light and dark menu bars."""
    size = 18.0

    def draw(rect):
        k = 15.0 / 24  # the logo's 24-unit drawing in a 15 pt square, centred
        ox = oy = (size - 15.0) / 2

        def pt(x, y):  # logo units (y down) -> image points (y up)
            return AppKit.NSMakePoint(ox + x * k, size - (oy + y * k))

        AppKit.NSColor.blackColor().set()
        AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            AppKit.NSMakeRect(ox, oy, 15.0, 15.0), 4.0, 4.0).fill()
        ctx = AppKit.NSGraphicsContext.currentContext()
        ctx.setCompositingOperation_(AppKit.NSCompositingOperationClear)
        arrow = AppKit.NSBezierPath.bezierPath()
        arrow.setLineWidth_(2.6 * k)
        arrow.setLineCapStyle_(AppKit.NSLineCapStyleRound)
        arrow.setLineJoinStyle_(AppKit.NSLineJoinStyleRound)
        arrow.moveToPoint_(pt(12, 4)); arrow.lineToPoint_(pt(12, 15))
        arrow.moveToPoint_(pt(6.5, 10)); arrow.lineToPoint_(pt(12, 15.5)); arrow.lineToPoint_(pt(17.5, 10))
        arrow.moveToPoint_(pt(5, 20)); arrow.lineToPoint_(pt(19, 20))
        arrow.stroke()
        return True

    image = AppKit.NSImage.imageWithSize_flipped_drawingHandler_(AppKit.NSMakeSize(size, size), False, draw)
    image.setTemplate_(True)
    return image
