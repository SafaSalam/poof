"""Smoke test: the real Qt window builds, buttons drive the pipeline, hotkeys dispatch."""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from poof.config import Settings  # noqa: E402
from poof.core.state_machine import PresenceState  # noqa: E402
from test_pipeline import make  # noqa: E402


def test_window_buttons_and_hotkeys(monkeypatch, tmp_path):
    monkeypatch.setattr(Settings, "save", lambda self, path=None: None)
    from poof.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    s = Settings(camera_resolution="640x360", output_resolution="640x360", global_hotkeys=False)
    p, _ = make(s)
    p.start()
    win = MainWindow(p, s)
    win.show()
    try:
        def pump(sec):
            t0 = time.time()
            while time.time() - t0 < sec:
                app.processEvents()
                time.sleep(0.01)

        pump(0.8)
        assert win.preview._img is not None
        win.cards["teleport"].click()  # one click plays the effect
        assert win.selected == "teleport"
        assert p.director.state == PresenceState.DISAPPEARING
        win.exit_btn.click()  # rejected while busy, must not crash
        assert p.director.state == PresenceState.DISAPPEARING
        win.hotkeys.fire("cancel")
        pump(0.1)
        assert p.director.state == PresenceState.IDLE
        win.hotkeys.fire("poof")
        pump(3.0)
        assert p.director.state == PresenceState.INVISIBLE
        assert win.enter_btn.isEnabled() and not win.exit_btn.isEnabled()
        for view in ("original", "mask", "processed"):
            win._set_view(view)
            pump(0.1)
        win.rehearse_btn.setChecked(True)
        assert p.rehearsing
        win.rehearse_btn.setChecked(False)
        win.reset_btn.click()
        assert p.director.state == PresenceState.IDLE
        # small laptop window: every control must still be on screen
        win.resize(1024, 600)
        pump(0.3)
        br = win.reset_btn.mapTo(win, win.reset_btn.rect().bottomRight())
        assert br.x() <= win.width() and br.y() <= win.height()
    finally:
        win.close()
