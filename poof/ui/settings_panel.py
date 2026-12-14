"""Collapsible settings drawer."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSlider, QVBoxLayout, QWidget)

from ..config import BACKGROUND_MODES, FPS_CHOICES, RESOLUTIONS, SEGMENTATION_MODELS, Settings
from ..core.camera import CameraInfo


def _section(text: str) -> QLabel:
    lab = QLabel(text.upper())
    lab.setObjectName("sectionTitle")
    return lab


def _label(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setStyleSheet("color: #C9B8EA; font-size: 12px; font-weight: 600;")
    return lab


class LabeledSlider(QWidget):
    valueChanged = Signal(float)

    def __init__(self, lo: float, hi: float, value: float, fmt: str = "{:.1f}×", steps: int = 100) -> None:
        super().__init__()
        self.lo, self.hi, self.fmt, self.steps = lo, hi, fmt, steps
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, steps)
        self.value_label = QLabel()
        self.value_label.setFixedWidth(46)
        self.value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.value_label.setStyleSheet("color: #F3ECFF; font-weight: 700;")
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.value_label)
        self.slider.valueChanged.connect(self._changed)
        self.set_value(value)

    def value(self) -> float:
        return self.lo + (self.hi - self.lo) * self.slider.value() / self.steps

    def set_value(self, v: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(int(round((v - self.lo) / (self.hi - self.lo) * self.steps)))
        self.slider.blockSignals(False)
        self.value_label.setText(self.fmt.format(self.value()))

    def _changed(self, _) -> None:
        self.value_label.setText(self.fmt.format(self.value()))
        self.valueChanged.emit(self.value())


class SettingsPanel(QFrame):
    changed = Signal(object)  # Settings
    refreshCameras = Signal()
    capturePlate = Signal()
    showHelp = Signal()

    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("settingsPanel")
        self.setFixedWidth(330)
        self._s = settings
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 14, 6, 14)
        head = QHBoxLayout()
        title = QLabel("Settings")
        title.setStyleSheet("font-size: 18px; font-weight: 800; padding-left: 12px;")
        head.addWidget(title)
        head.addStretch(1)
        help_btn = QPushButton("Setup guide")
        help_btn.setObjectName("ghost")
        help_btn.clicked.connect(self.showHelp)
        head.addWidget(help_btn)
        head.addSpacing(8)
        outer.addLayout(head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(14, 4, 14, 8)
        lay.setSpacing(8)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        # ---- camera
        lay.addWidget(_section("Webcam"))
        row = QHBoxLayout()
        self.camera = QComboBox()
        row.addWidget(self.camera, 1)
        refresh = QPushButton("↻")
        refresh.setObjectName("iconButton")
        refresh.setToolTip("Re-scan cameras")
        refresh.clicked.connect(self.refreshCameras)
        row.addWidget(refresh)
        lay.addLayout(row)
        self.camera_warning = QLabel("")
        self.camera_warning.setObjectName("hint")
        self.camera_warning.setWordWrap(True)
        self.camera_warning.hide()
        lay.addWidget(self.camera_warning)
        grid = QHBoxLayout()
        self.cam_res = QComboBox()
        self.cam_res.addItems(list(RESOLUTIONS))
        self.cam_fps = QComboBox()
        self.cam_fps.addItems([str(f) for f in FPS_CHOICES])
        c1, c2 = QVBoxLayout(), QVBoxLayout()
        c1.addWidget(_label("Resolution"))
        c1.addWidget(self.cam_res)
        c2.addWidget(_label("FPS"))
        c2.addWidget(self.cam_fps)
        grid.addLayout(c1, 2)
        grid.addLayout(c2, 1)
        lay.addLayout(grid)
        self.mirror = QCheckBox("Mirror image")
        lay.addWidget(self.mirror)

        # ---- output
        lay.addWidget(_section("Virtual camera output"))
        grid = QHBoxLayout()
        self.out_res = QComboBox()
        self.out_res.addItems(list(RESOLUTIONS))
        self.out_fps = QComboBox()
        self.out_fps.addItems([str(f) for f in FPS_CHOICES])
        c1, c2 = QVBoxLayout(), QVBoxLayout()
        c1.addWidget(_label("Resolution"))
        c1.addWidget(self.out_res)
        c2.addWidget(_label("FPS"))
        c2.addWidget(self.out_fps)
        grid.addLayout(c1, 2)
        grid.addLayout(c2, 1)
        lay.addLayout(grid)
        lay.addWidget(_label("Driver"))
        self.backend = QComboBox()
        for key, text in (("auto", "Automatic"), ("obs", "OBS Virtual Camera"), ("unitycapture", "Unity Capture"),
                          ("v4l2loopback", "v4l2loopback (Linux)")):
            self.backend.addItem(text, key)
        lay.addWidget(self.backend)
        self.autostart = QCheckBox("Start virtual camera on launch")
        lay.addWidget(self.autostart)

        # ---- effects
        lay.addWidget(_section("Effects"))
        lay.addWidget(_label("Effect duration"))
        self.duration = LabeledSlider(0.5, 2.0, settings.duration_scale, "{:.1f}×", 30)
        lay.addWidget(self.duration)
        lay.addWidget(_label("Particle density"))
        self.density = LabeledSlider(0.25, 2.0, settings.particle_density, "{:.0%}", 35)
        lay.addWidget(self.density)
        self.shake = QCheckBox("Camera shake on impacts")
        lay.addWidget(self.shake)
        self.start_hidden = QCheckBox("Start invisible (make an entrance)")
        lay.addWidget(self.start_hidden)

        # ---- background
        lay.addWidget(_section("Background"))
        self.bg_mode = QComboBox()
        for key, text in BACKGROUND_MODES.items():
            self.bg_mode.addItem(text, key)
        lay.addWidget(self.bg_mode)
        row = QHBoxLayout()
        self.bg_image_btn = QPushButton("Choose image…")
        self.bg_image_btn.setObjectName("ghost")
        self.bg_image_btn.clicked.connect(self._choose_image)
        row.addWidget(self.bg_image_btn)
        self.plate_btn = QPushButton("Capture clean plate")
        self.plate_btn.setObjectName("ghost")
        self.plate_btn.setToolTip("Step out of frame, click, and stay out for ~3 seconds.\n"
                                  "POOF! learns the empty room so you vanish without a trace.")
        self.plate_btn.clicked.connect(self.capturePlate)
        row.addWidget(self.plate_btn)
        lay.addLayout(row)
        self.bg_hint = QLabel("")
        self.bg_hint.setObjectName("hint")
        self.bg_hint.setWordWrap(True)
        lay.addWidget(self.bg_hint)

        # ---- segmentation
        lay.addWidget(_section("Segmentation"))
        self.model = QComboBox()
        for key, text in SEGMENTATION_MODELS.items():
            self.model.addItem(text, key)
        lay.addWidget(self.model)
        lay.addWidget(_label("Temporal smoothing"))
        self.smoothing = LabeledSlider(0.0, 1.0, settings.mask_smoothing, "{:.0%}", 20)
        lay.addWidget(self.smoothing)
        lay.addWidget(_label("Edge softness (hair)"))
        self.softness = LabeledSlider(0.0, 1.0, settings.edge_softness, "{:.0%}", 20)
        lay.addWidget(self.softness)

        # ---- shortcuts
        lay.addWidget(_section("Shortcuts"))
        self.global_keys = QCheckBox("System-wide hotkeys")
        lay.addWidget(self.global_keys)
        self.hotkey_status = QLabel("")
        self.hotkey_status.setObjectName("hint")
        self.hotkey_status.setWordWrap(True)
        lay.addWidget(self.hotkey_status)
        keys = QLabel(
            "<table cellspacing=4>"
            "<tr><td><b>Ctrl+Shift+P</b></td><td>POOF! disappear</td></tr>"
            "<tr><td><b>Ctrl+Shift+E</b></td><td>Dramatic (portal) entrance</td></tr>"
            "<tr><td><b>Ctrl+Shift+R</b></td><td>Random effect</td></tr>"
            "<tr><td><b>Ctrl+Shift+X / N</b></td><td>Exit / enter with selected</td></tr>"
            "<tr><td><b>Esc</b></td><td>Cancel active effect</td></tr></table>")
        keys.setStyleSheet("color: #A493C4; font-size: 11px;")
        lay.addWidget(keys)
        lay.addStretch(1)

        self._load(settings)
        for w in (self.camera, self.cam_res, self.cam_fps, self.out_res, self.out_fps, self.backend, self.bg_mode, self.model):
            w.currentIndexChanged.connect(self._emit)
        for w in (self.mirror, self.autostart, self.shake, self.start_hidden, self.global_keys):
            w.toggled.connect(self._emit)
        for w in (self.duration, self.density, self.smoothing, self.softness):
            w.valueChanged.connect(self._emit)

    # ---------------------------------------------------------------------
    def _load(self, s: Settings) -> None:
        widgets = (self.cam_res, self.cam_fps, self.out_res, self.out_fps, self.backend, self.bg_mode, self.model,
                   self.mirror, self.autostart, self.shake, self.start_hidden, self.global_keys)
        for w in widgets:
            w.blockSignals(True)
        self.cam_res.setCurrentText(s.camera_resolution)
        self.cam_fps.setCurrentText(str(s.camera_fps))
        self.out_res.setCurrentText(s.output_resolution)
        self.out_fps.setCurrentText(str(s.output_fps))
        self.backend.setCurrentIndex(max(0, self.backend.findData(s.vcam_backend)))
        self.bg_mode.setCurrentIndex(max(0, self.bg_mode.findData(s.background_mode)))
        self.model.setCurrentIndex(max(0, self.model.findData(s.segmentation_model)))
        self.mirror.setChecked(s.mirror)
        self.autostart.setChecked(s.vcam_autostart)
        self.shake.setChecked(s.screen_shake)
        self.start_hidden.setChecked(s.start_invisible)
        self.global_keys.setChecked(s.global_hotkeys)
        for w in widgets:
            w.blockSignals(False)
        self._update_bg_hint()

    def set_cameras(self, cams: list[CameraInfo], current: int) -> None:
        self.camera.blockSignals(True)
        self.camera.clear()
        if not cams:
            self.camera.addItem(f"Camera {current}", current)
        for c in cams:
            self.camera.addItem(c.name + ("  (virtual)" if c.is_virtual else ""), c.index)
        idx = self.camera.findData(current)
        self.camera.setCurrentIndex(max(0, idx))
        self.camera.blockSignals(False)
        virt = [c for c in cams if c.index == current and c.is_virtual]
        self.camera_warning.setText("⚠ This is a virtual camera — POOF! would be filming itself. Pick your real webcam."
                                    if virt else "")
        self.camera_warning.setVisible(bool(virt))

    def _update_bg_hint(self) -> None:
        mode = self.bg_mode.currentData()
        self.bg_image_btn.setVisible(mode == "image")
        self.plate_btn.setVisible(mode in ("original", "blur"))
        self.bg_hint.setText({
            "original": "Your real room. POOF! learns what's behind you as you move; for a flawless vanish, "
                        "use “Capture clean plate” once.",
            "blur": "Soft-focus version of your room.",
            "cinematic": "Animated deep-space nebula.",
            "green": "Solid chroma green — key it out in OBS or any app that supports green screens.",
            "image": f"Using: {self._s.background_image or 'no image chosen yet'}",
        }.get(mode, ""))

    def _choose_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose background image", "", "Images (*.png *.jpg *.jpeg *.bmp *.webp)")
        if path:
            self._s = replace(self._s, background_image=path)
            self._emit()

    def _emit(self, *_) -> None:
        s = replace(
            self._s,
            camera_index=int(self.camera.currentData() if self.camera.currentData() is not None else self._s.camera_index),
            camera_resolution=self.cam_res.currentText(),
            camera_fps=int(self.cam_fps.currentText()),
            mirror=self.mirror.isChecked(),
            output_resolution=self.out_res.currentText(),
            output_fps=int(self.out_fps.currentText()),
            vcam_backend=self.backend.currentData(),
            vcam_autostart=self.autostart.isChecked(),
            duration_scale=round(self.duration.value(), 2),
            particle_density=round(self.density.value(), 2),
            screen_shake=self.shake.isChecked(),
            start_invisible=self.start_hidden.isChecked(),
            background_mode=self.bg_mode.currentData(),
            segmentation_model=self.model.currentData(),
            mask_smoothing=round(self.smoothing.value(), 2),
            edge_softness=round(self.softness.value(), 2),
            global_hotkeys=self.global_keys.isChecked(),
        ).clamp()
        self._s = s
        self._update_bg_hint()
        self.changed.emit(s)
