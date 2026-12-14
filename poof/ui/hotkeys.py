"""Keyboard shortcuts: always-on in-app shortcuts plus optional system-wide hotkeys.

System-wide hotkeys (so you can trigger effects while Zoom/Meet/Teams has focus) use
``pynput``:
  * Windows — works out of the box, no admin rights needed.
  * macOS   — needs Accessibility (and Input Monitoring) permission for your terminal / app
              in System Settings → Privacy & Security.
  * Linux   — works on X11; Wayland compositors block global key capture.
If the listener can't start, POOF! keeps the in-app shortcuts and tells the user why.
ESC (cancel) is deliberately in-app only so POOF! never swallows Escape in other apps.
"""
from __future__ import annotations

import logging
import sys
import time

from PySide6.QtCore import QObject, Signal

log = logging.getLogger(__name__)

# action -> (Qt key sequence, pynput hotkey string, human label)
SHORTCUTS = {
    "poof": ("Ctrl+Shift+P", "<ctrl>+<shift>+p", "POOF disappearance"),
    "entrance": ("Ctrl+Shift+E", "<ctrl>+<shift>+e", "Dramatic entrance"),
    "random": ("Ctrl+Shift+R", "<ctrl>+<shift>+r", "Random effect"),
    "exit_selected": ("Ctrl+Shift+X", "<ctrl>+<shift>+x", "Exit with selected effect"),
    "enter_selected": ("Ctrl+Shift+N", "<ctrl>+<shift>+n", "Enter with selected effect"),
    "cancel": ("Esc", None, "Cancel / reset active effect"),
}


class HotkeyBridge(QObject):
    """Receives actions from any thread and re-emits them on the Qt thread (queued)."""

    action = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._last: dict[str, float] = {}
        self._listener = None
        self.global_status = "off"
        self.global_message = ""

    def fire(self, name: str) -> None:
        # The same key press can arrive from both the Qt shortcut and the global hook.
        now = time.monotonic()
        if now - self._last.get(name, 0.0) < 0.35:
            return
        self._last[name] = now
        self.action.emit(name)

    def start_global(self) -> bool:
        self.stop_global()
        try:
            from pynput import keyboard  # type: ignore
        except Exception as exc:
            self.global_status = "unavailable"
            self.global_message = f"Global hotkeys need the 'pynput' package ({exc}). In-app shortcuts still work."
            return False
        mapping = {combo: (lambda n=name: self.fire(n)) for name, (_, combo, _) in SHORTCUTS.items() if combo}
        try:
            self._listener = keyboard.GlobalHotKeys(mapping)
            self._listener.daemon = True
            self._listener.start()
        except Exception as exc:
            self._listener = None
            self.global_status = "unavailable"
            hint = {
                "darwin": "Grant Accessibility + Input Monitoring permission in System Settings → Privacy & Security.",
                "linux": "Global hotkeys require an X11 session (Wayland blocks them).",
            }.get(sys.platform, "")
            self.global_message = f"System-wide hotkeys unavailable: {exc}. {hint} In-app shortcuts still work."
            return False
        self.global_status = "on"
        self.global_message = "System-wide hotkeys active — they work while your meeting app has focus."
        return True

    def stop_global(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
        self._listener = None
        self.global_status = "off"
