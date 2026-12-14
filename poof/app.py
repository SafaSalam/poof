"""Entry point: ``python -m poof`` (or the ``poof`` console script)."""
from __future__ import annotations

import argparse
import logging
import os
import sys


def parse_args(argv=None):
    ap = argparse.ArgumentParser(prog="poof", description="POOF! — real-time AI virtual camera & cinematic effects")
    ap.add_argument("--camera", type=int, help="webcam index to open (overrides saved setting)")
    ap.add_argument("--vcam", action="store_true", help="start the virtual camera immediately")
    ap.add_argument("--reset-settings", action="store_true", help="ignore saved settings")
    ap.add_argument("--verbose", "-v", action="store_true")
    ap.add_argument("--dev-source", metavar="PATH",
                    help="DEVELOPER/TEST ONLY: loop an image or video instead of the webcam "
                         "(used for CI screenshots on machines without a camera)")
    ap.add_argument("--screenshot", metavar="PNG", help="DEVELOPER: save a window screenshot after a few seconds and quit")
    ap.add_argument("--screenshot-action", default="", help="DEVELOPER: action to trigger before --screenshot (exit|enter|hide)")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    os.environ.setdefault("GLOG_minloglevel", "2")  # quiet MediaPipe

    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    from .config import Settings
    from .core.camera import LoopingFileSource, open_opencv_camera
    from .core.pipeline import Pipeline
    from .ui.main_window import MainWindow

    settings = Settings() if args.reset_settings else Settings.load()
    if args.camera is not None:
        settings.camera_index = args.camera
    if args.vcam:
        settings.vcam_autostart = True

    open_fn = open_opencv_camera
    if args.dev_source:
        path = args.dev_source
        open_fn = lambda i, w, h, fps: LoopingFileSource(path, w, h, fps)  # noqa: E731
        settings.mirror = False

    app = QApplication(sys.argv[:1])
    app.setApplicationName("POOF!")
    app.setFont(QFont("Segoe UI" if sys.platform.startswith("win") else app.font().family(), 10))
    pipeline = Pipeline(settings, open_fn=open_fn)
    pipeline.start()
    win = MainWindow(pipeline, settings)
    win.show()

    if args.screenshot:
        def act():
            if args.screenshot_action == "exit":
                pipeline.stage.request_exit(win.selected)
            elif args.screenshot_action == "enter":
                pipeline.stage.hide_instantly()
                pipeline.stage.request_enter(win.selected)

        def shoot():
            win.grab().save(args.screenshot)
            app.quit()

        QTimer.singleShot(int(os.environ.get("POOF_SHOT_WARMUP_MS", "4000")), act)
        QTimer.singleShot(int(os.environ.get("POOF_SHOT_WARMUP_MS", "4000")) + int(os.environ.get("POOF_SHOT_DELAY_MS", "900")), shoot)
    code = app.exec()
    pipeline.stop()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
