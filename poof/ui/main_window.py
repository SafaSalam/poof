"""POOF! main window."""
from __future__ import annotations

import sys
import threading

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from ..config import Settings
from ..core.camera import CameraStatus, list_cameras
from ..core.pipeline import Pipeline
from ..core.state_machine import PresenceState, TriggerResult
from ..core.vcam import VCamStatus
from ..fx import REGISTRY
from . import theme
from .hotkeys import SHORTCUTS, HotkeyBridge
from .settings_panel import SettingsPanel
from .widgets import EffectCard, Logo, PreviewWidget, StatusPill, Toast, mask_view

HOTKEY_HINTS = {"poof": "⌃⇧P", "portal": "⌃⇧E"} if sys.platform == "darwin" else {"poof": "Ctrl+Shift+P", "portal": "Ctrl+Shift+E"}

SETUP_GUIDE = """
<h2 style='color:#FF3D9A'>Use POOF! in Zoom, Meet or Teams</h2>
<ol>
<li><b>Install a virtual camera driver (once).</b><br>
Windows: install <b>OBS Studio 28+</b> from obsproject.com — it registers the <i>OBS Virtual Camera</i>
device. You do not need to keep OBS open.<br>
macOS: install OBS 30+, open it once and press <i>Start Virtual Camera</i> to approve the system extension.<br>
Linux: <code>sudo modprobe v4l2loopback devices=1 exclusive_caps=1 card_label=POOF</code></li>
<li><b>Click “START VIRTUAL CAMERA”</b> in POOF! — the pill turns green.</li>
<li>In your meeting app open <b>Settings → Video → Camera</b> and pick <b>OBS Virtual Camera</b>
(or <i>Unity Video Capture</i> / <i>POOF</i> depending on the driver).</li>
<li>Keep POOF! running and trigger effects with the buttons or the hotkeys — even while the meeting
window has focus (system-wide hotkeys).</li>
</ol>
<p><b>Tip:</b> choose your <i>real</i> webcam as POOF!'s input; meeting apps should use the virtual one.
For a perfect vanish with your real room as background, use <i>Capture clean plate</i> while out of frame.</p>
"""


class MainWindow(QMainWindow):
    camerasFound = Signal(object)
    vcamStarted = Signal(bool)

    def __init__(self, pipeline: Pipeline, settings: Settings) -> None:
        super().__init__()
        self.pipeline = pipeline
        self.settings = settings
        self.selected = settings.selected_effect if settings.selected_effect in REGISTRY else "poof"
        self.view = "processed"
        self.setWindowTitle("POOF! — Cinematic Virtual Camera")
        self.setMinimumSize(760, 520)
        self._fit_to_screen()
        self.setStyleSheet(theme.QSS)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(22, 16, 22, 18)
        outer.setSpacing(14)

        # ---------------------------------------------------------------- header
        header = QHBoxLayout()
        header.setSpacing(10)
        brand = QVBoxLayout()
        brand.setSpacing(0)
        brand.addWidget(Logo())
        sub = QLabel("CINEMATIC VIRTUAL CAMERA")
        sub.setObjectName("subtitle")
        brand.addWidget(sub)
        header.addLayout(brand)
        header.addStretch(1)
        self.pill_cam = StatusPill("Webcam")
        self.pill_vcam = StatusPill("Virtual cam")
        self.pill_seg = StatusPill("AI")
        self.pill_fps = StatusPill("FPS")
        self.pill_lat = StatusPill("Latency")
        for pill in (self.pill_cam, self.pill_vcam, self.pill_seg, self.pill_fps, self.pill_lat):
            header.addWidget(pill)
        header.addSpacing(6)
        self.vcam_btn = QPushButton("START VIRTUAL CAMERA")
        self.vcam_btn.setObjectName("vcamButton")
        self.vcam_btn.setCursor(Qt.PointingHandCursor)
        self.vcam_btn.clicked.connect(self._toggle_vcam)
        header.addWidget(self.vcam_btn)
        self.settings_btn = QPushButton("⚙")
        self.settings_btn.setObjectName("iconButton")
        self.settings_btn.setCheckable(True)
        self.settings_btn.setToolTip("Settings")
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        header.addWidget(self.settings_btn)
        outer.addLayout(header)

        # ---------------------------------------------------------------- body
        body = QHBoxLayout()
        body.setSpacing(18)
        outer.addLayout(body, 1)
        main = QVBoxLayout()
        main.setSpacing(14)
        body.addLayout(main, 1)

        # preview toolbar
        bar = QHBoxLayout()
        self.view_group = QButtonGroup(self)
        for key, text in (("processed", "Processed"), ("original", "Original"), ("mask", "AI mask")):
            b = QPushButton(text)
            b.setObjectName("ghost")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(key == "processed")
            b.clicked.connect(lambda _=False, k=key: self._set_view(k))
            self.view_group.addButton(b)
            bar.addWidget(b)
        bar.addStretch(1)
        self.rehearse_btn = QPushButton("🎬  Rehearse")
        self.rehearse_btn.setObjectName("ghost")
        self.rehearse_btn.setCheckable(True)
        self.rehearse_btn.setCursor(Qt.PointingHandCursor)
        self.rehearse_btn.setToolTip("Preview effects privately: the virtual camera keeps showing the live state.")
        self.rehearse_btn.toggled.connect(self._toggle_rehearsal)
        bar.addWidget(self.rehearse_btn)
        self.hide_btn = QPushButton("👻  Hide instantly")
        self.hide_btn.setObjectName("ghost")
        self.hide_btn.setCursor(Qt.PointingHandCursor)
        self.hide_btn.setToolTip("Go invisible with no effect — handy before joining a call to make an entrance.")
        self.hide_btn.clicked.connect(lambda: self._report(self.pipeline.stage.hide_instantly()))
        bar.addWidget(self.hide_btn)
        main.addLayout(bar)

        self.preview = PreviewWidget()
        main.addWidget(self.preview, 1)
        self.toast = Toast(self.preview)

        # effect cards
        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.card_group = QButtonGroup(self)
        self.card_group.setExclusive(True)
        self.cards: dict[str, EffectCard] = {}
        for eid, cls in REGISTRY.items():
            card = EffectCard(eid, cls.name, cls.tagline, cls.accent, HOTKEY_HINTS.get(eid, ""))
            card.setChecked(eid == self.selected)
            # one click plays the effect: vanish if visible, appear if invisible
            card.clicked.connect(lambda _=False, k=eid: self._play_selected(k))
            self.card_group.addButton(card)
            self.cards[eid] = card
            cards.addWidget(card)
        main.addLayout(cards)

        # main controls
        controls = QHBoxLayout()
        controls.setSpacing(12)
        self.enter_btn = self._big("ENTER", "enterButton", lambda: self._report(self.pipeline.stage.request_enter(self.selected)))
        self.exit_btn = self._big("EXIT", "exitButton", lambda: self._report(self.pipeline.stage.request_exit(self.selected)))
        self.random_btn = self._big("RANDOM", "randomButton", lambda: self._report(self.pipeline.stage.request_random()))
        self.reset_btn = self._big("RESET", "resetButton", lambda: self._report(self.pipeline.stage.reset()))
        for b, stretch in ((self.enter_btn, 3), (self.exit_btn, 3), (self.random_btn, 2), (self.reset_btn, 1)):
            controls.addWidget(b, stretch)
        main.addLayout(controls)

        # settings drawer
        self.panel = SettingsPanel(settings)
        self.panel.setVisible(False)
        body.addWidget(self.panel)
        self.settings_btn.toggled.connect(self.panel.setVisible)
        self.panel.changed.connect(self._settings_changed)
        self.panel.refreshCameras.connect(self._scan_cameras)
        self.panel.capturePlate.connect(self._capture_plate)
        self.panel.showHelp.connect(self._show_help)

        # shortcuts
        self.hotkeys = HotkeyBridge()
        self.hotkeys.action.connect(self._on_hotkey)
        for name, (seq, _, label) in SHORTCUTS.items():
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ApplicationShortcut)
            sc.activated.connect(lambda n=name: self.hotkeys.fire(n))
        self._apply_global_hotkeys(settings.global_hotkeys)

        # wiring + timers
        self.camerasFound.connect(self._cameras_found)
        self.vcamStarted.connect(self._vcam_started)
        self._frame_timer = QTimer(self)
        self._frame_timer.timeout.connect(self._tick_frame)
        self._frame_timer.start(33)
        self._stats_timer = QTimer(self)
        self._stats_timer.timeout.connect(self._tick_stats)
        self._stats_timer.start(250)
        self._last_state = None
        self._scan_cameras()
        self._apply_compact()
        QTimer.singleShot(1200, lambda: self.toast.show_message(
            "Click an effect to vanish · click again to reappear  (or Ctrl+Shift+P)", "info", 5000))
        if settings.vcam_autostart:
            QTimer.singleShot(600, self._toggle_vcam)

    # ------------------------------------------------------------------ helpers
    def _big(self, text: str, name: str, fn) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName(name)
        b.setProperty("role", "big")
        b.setCursor(Qt.PointingHandCursor)
        b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        b.clicked.connect(fn)
        return b

    def _report(self, r: TriggerResult) -> None:
        self.toast.show_message(r.message, "ok" if r.ok else "warn")

    def _select(self, eid: str) -> None:
        self.selected = eid
        self.settings.selected_effect = eid
        self.toast.show_message(f"{REGISTRY[eid].name} selected", "info", 900)

    def _play_selected(self, eid: str) -> None:
        self.selected = eid
        self.settings.selected_effect = eid
        self.cards[eid].setChecked(True)
        self._report(self.pipeline.stage.toggle(eid))

    def _set_view(self, key: str) -> None:
        self.view = key
        self.preview.view = key

    def _toggle_rehearsal(self, on: bool) -> None:
        self.pipeline.set_rehearsal(on)
        self.preview.badge = "REHEARSAL · NOT ON AIR" if on else ""
        self.toast.show_message("Rehearsal on — your meeting sees nothing" if on else "Rehearsal off — live again",
                                "info")

    def _on_hotkey(self, name: str) -> None:
        stage = self.pipeline.stage
        if name == "poof":
            self.cards["poof"].setChecked(True)
            self.selected = "poof"
            self._report(stage.request_exit("poof"))
        elif name == "entrance":
            self._report(stage.request_enter("portal"))
        elif name == "random":
            self._report(stage.request_random())
        elif name == "exit_selected":
            self._report(stage.request_exit(self.selected))
        elif name == "enter_selected":
            self._report(stage.request_enter(self.selected))
        elif name == "cancel":
            r = stage.cancel()
            if r.ok:
                self._report(r)

    def _apply_global_hotkeys(self, on: bool) -> None:
        if on:
            self.hotkeys.start_global()
        else:
            self.hotkeys.stop_global()
            self.hotkeys.global_message = "System-wide hotkeys off — shortcuts work while POOF! is focused."
        self.panel.hotkey_status.setText(self.hotkeys.global_message)

    # ------------------------------------------------------------------ cameras
    def _scan_cameras(self) -> None:
        def work():
            try:
                cams = list_cameras()
            except Exception:
                cams = []
            self.camerasFound.emit(cams)

        threading.Thread(target=work, daemon=True, name="poof-camscan").start()

    def _cameras_found(self, cams) -> None:
        self.panel.set_cameras(cams, self.settings.camera_index)

    def _capture_plate(self) -> None:
        self.pipeline.capture_clean_plate(3.0)
        self.toast.show_message("Step out of frame — learning your empty room for 3 s…", "info", 3000)

    def _show_help(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("POOF! setup guide")
        box.setTextFormat(Qt.RichText)
        box.setText(SETUP_GUIDE)
        box.setStyleSheet(f"QMessageBox {{ background: {theme.BG_RAISED}; }} QLabel {{ min-width: 520px; }}")
        box.exec()

    # --------------------------------------------------------------- settings
    def _settings_changed(self, s: Settings) -> None:
        s.selected_effect = self.selected
        hotkeys_changed = s.global_hotkeys != self.settings.global_hotkeys
        self.settings = s
        self.pipeline.apply_settings(s)
        if hotkeys_changed:
            self._apply_global_hotkeys(s.global_hotkeys)
        s.save()

    # ---------------------------------------------------------------- vcam
    def _toggle_vcam(self) -> None:
        if self.pipeline.vcam.running:
            self.pipeline.stop_virtual_camera()
            self.toast.show_message("Virtual camera stopped", "info")
            return
        self.vcam_btn.setEnabled(False)
        self.vcam_btn.setText("STARTING…")

        def work():
            ok = self.pipeline.start_virtual_camera()
            self.vcamStarted.emit(ok)

        threading.Thread(target=work, daemon=True, name="poof-vcam-start").start()

    def _vcam_started(self, ok: bool) -> None:
        self.vcam_btn.setEnabled(True)
        if ok:
            self.toast.show_message("You're on air — pick the virtual camera in your meeting app", "ok", 2600)
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Virtual camera unavailable")
        box.setTextFormat(Qt.RichText)
        box.setText("<b>POOF! couldn't start the virtual camera.</b><br><br>"
                    f"{self.pipeline.vcam.message}<br><br>"
                    "You can keep using POOF! in <b>preview-only mode</b> — everything works, it just isn't "
                    "sent to meeting apps yet.")
        box.setStyleSheet(f"QMessageBox {{ background: {theme.BG_RAISED}; }} QLabel {{ min-width: 460px; }}")
        guide = box.addButton("Setup guide", QMessageBox.HelpRole)
        box.addButton("Continue in preview-only", QMessageBox.AcceptRole)
        box.exec()
        if box.clickedButton() is guide:
            self._show_help()

    # ----------------------------------------------------------------- timers
    def _tick_frame(self) -> None:
        pf, _ = self.pipeline.preview.get()
        if pf is not None:
            if self.view == "original":
                img = pf.original
            elif self.view == "mask":
                img = mask_view(pf.original, pf.mask)
            else:
                img = pf.processed
            self.preview.set_frame(img)
        stage = self.pipeline.stage
        state = stage.state
        eff = stage.active_effect
        self.preview.state = state.value
        self.preview.progress = stage.progress if eff is not None else 0.0
        self.preview.effect_name = f"{eff.name} · {'ENTRANCE' if eff.direction == 'in' else 'EXIT'}" if eff else ""
        cam = self.pipeline.camera.status
        if cam == CameraStatus.LIVE and pf is not None and pf.stale:
            self.preview.banner = "Camera stalled — holding last frame"
        elif cam in (CameraStatus.DISCONNECTED, CameraStatus.CONNECTING) and pf is not None and pf.original is not pf.processed:
            self.preview.banner = "Camera disconnected — reconnecting…  (virtual camera stays live)"
        else:
            self.preview.banner = ""
        if state != self._last_state:
            self._last_state = state
            busy = state.busy
            self.enter_btn.setEnabled(not busy and state == PresenceState.INVISIBLE)
            self.exit_btn.setEnabled(not busy and state.shown)
            self.random_btn.setEnabled(not busy)

    def _tick_stats(self) -> None:
        st = self.pipeline.stats
        cam = self.pipeline.camera
        level = {CameraStatus.LIVE: "ok", CameraStatus.CONNECTING: "warn", CameraStatus.DISCONNECTED: "bad"}.get(cam.status, "off")
        size = f"{cam.actual_size[0]}×{cam.actual_size[1]}" if cam.actual_size and cam.status == CameraStatus.LIVE else cam.status.value
        self.pill_cam.set(f"{size} · {st.capture_fps:.0f}fps" if cam.status == CameraStatus.LIVE else size, level)
        vs = self.pipeline.vcam.status
        self.pill_vcam.set({VCamStatus.LIVE: "ON AIR", VCamStatus.STARTING: "starting", VCamStatus.ERROR: "error",
                            VCamStatus.OFF: "off"}[vs],
                           {VCamStatus.LIVE: "ok", VCamStatus.STARTING: "warn", VCamStatus.ERROR: "bad"}.get(vs, "off"))
        self.pill_vcam.setToolTip(self.pipeline.vcam.message)
        live = vs == VCamStatus.LIVE
        if self.vcam_btn.isEnabled():
            self.vcam_btn.setText("■  STOP VIRTUAL CAMERA" if live else "▶  START VIRTUAL CAMERA")
        if self.vcam_btn.property("live") != live:
            self.vcam_btn.setProperty("live", live)
            self.vcam_btn.style().unpolish(self.vcam_btn)
            self.vcam_btn.style().polish(self.vcam_btn)
        if st.segmentation_error:
            self.pill_seg.set("error", "bad")
            self.pill_seg.setToolTip(st.segmentation_error)
        else:
            self.pill_seg.set(f"{st.seg_ms:.0f} ms · {'person' if st.person_present else 'no person'}",
                              "ok" if st.person_present else "warn")
            self.pill_seg.setToolTip(f"Segmentation model: {self.pipeline.segmentation.active_model}")
        fps = st.output_fps if live else st.render_fps
        self.pill_fps.set(f"{fps:.0f}", "ok" if fps >= 23 else "warn" if fps >= 15 else "bad")
        self.pill_fps.setToolTip(
            f"Render {st.render_fps:.1f} fps ({st.render_ms:.1f} ms avg, {st.render_max_ms:.0f} ms max)\n"
            f"Capture {st.capture_fps:.1f} fps · Segmentation {st.seg_fps:.1f} fps ({st.seg_ms:.1f} ms)\n"
            f"Virtual camera {st.output_fps:.1f} fps · dropped camera frames {st.dropped_camera}")
        self.pill_lat.set(f"{st.latency_ms:.0f} ms", "ok" if st.latency_ms < 120 else "warn" if st.latency_ms < 250 else "bad")
        self.preview.fps_text = f"{fps:.0f} FPS · {st.latency_ms:.0f} MS"

    # ------------------------------------------------------------- layout
    def _fit_to_screen(self) -> None:
        """Open at a size that fits the screen (laptops, 125-150 % display scaling)."""
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            self.resize(1280, 800)
            return
        avail = screen.availableGeometry()
        w = min(1440, int(avail.width() * 0.94))
        h = min(900, int(avail.height() * 0.92))
        self.resize(w, h)
        self.move(avail.left() + (avail.width() - w) // 2, avail.top() + (avail.height() - h) // 2)
        if avail.width() < 1100 or avail.height() < 680:
            self.setWindowState(Qt.WindowMaximized)

    def _apply_compact(self) -> None:
        """Drop secondary chrome when the window is small so the controls never get cut off."""
        w, h = self.width(), self.height()
        self.pill_lat.setVisible(w >= 1380)
        self.pill_fps.setVisible(w >= 1280)  # FPS/latency are also shown on the preview HUD
        self.pill_seg.setVisible(w >= 1120)
        compact = h < 760 or w < 1100
        for card in self.cards.values():
            card.set_compact(compact)
        for b in (self.enter_btn, self.exit_btn, self.random_btn, self.reset_btn):
            if b.property("compact") != compact:
                b.setProperty("compact", compact)
                b.style().unpolish(b)
                b.style().polish(b)

    # ------------------------------------------------------------------ close
    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._apply_compact()
        if self.toast.isVisible():
            par = self.toast.parentWidget()
            self.toast.move((par.width() - self.toast.width()) // 2, par.height() - self.toast.height() - 40)

    def closeEvent(self, e) -> None:
        self.settings.selected_effect = self.selected
        self.settings.save()
        self.hotkeys.stop_global()
        self._frame_timer.stop()
        self._stats_timer.stop()
        self.pipeline.stop()
        super().closeEvent(e)
