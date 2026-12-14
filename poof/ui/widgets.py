"""Custom-painted widgets: logo, status pills, effect cards, live preview, toasts."""
from __future__ import annotations

import math

import cv2
import numpy as np
from PySide6.QtCore import (QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QRadialGradient)
from PySide6.QtWidgets import QAbstractButton, QGraphicsOpacityEffect, QLabel, QSizePolicy, QWidget

from . import theme


def qcolor(rgb, a: int = 255) -> QColor:
    return QColor(rgb[0], rgb[1], rgb[2], a)


class Logo(QWidget):
    """Gradient "POOF!" wordmark with a little smoke puff."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(170, 52)
        self._t = 0.0
        timer = QTimer(self)
        timer.timeout.connect(self._tick)
        timer.start(50)

    def _tick(self) -> None:
        self._t += 0.05
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(190, 54)

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont(self.font())
        f.setPixelSize(36)
        f.setWeight(QFont.Black)
        f.setItalic(True)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 1)
        path = QPainterPath()
        path.addText(QPointF(4, 40), f, "POOF!")
        shift = (math.sin(self._t) + 1) * 0.5
        g = QLinearGradient(0, 0, 170, 0)
        g.setColorAt(0.0, QColor(theme.CYAN))
        g.setColorAt(0.35 + 0.2 * shift, QColor(theme.VIOLET))
        g.setColorAt(1.0, QColor(theme.PINK))
        glow = QColor(theme.PINK)
        for i, a in ((6, 25), (3, 45)):
            glow.setAlpha(a)
            p.setPen(QPen(glow, i, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(g))
        p.drawPath(path)
        # puff
        r = path.boundingRect()
        cx, cy = r.right() + 12, 16
        p.setBrush(QColor(255, 255, 255, 60 + int(40 * shift)))
        for dx, dy, rr in ((0, 0, 7), (8, -3, 6), (-7, 2, 5), (5, 5, 5)):
            p.drawEllipse(QPointF(cx + dx, cy + dy), rr, rr)


class StatusPill(QWidget):
    COLORS = {"ok": theme.GREEN, "warn": theme.AMBER, "bad": theme.RED, "off": theme.TEXT_FAINT, "info": theme.CYAN}

    def __init__(self, label: str, parent=None) -> None:
        super().__init__(parent)
        self.label = label
        self.value = "—"
        self.level = "off"
        self.setMinimumHeight(34)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._phase = 0.0
        t = QTimer(self)
        t.timeout.connect(self._pulse)
        t.start(60)

    def _pulse(self) -> None:
        if self.level in ("ok", "warn"):
            self._phase += 0.12
            self.update()

    def set(self, value: str, level: str) -> None:
        if (value, level) != (self.value, self.level):
            self.value, self.level = value, level
            self.updateGeometry()
            self.update()

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        return QSize(fm.horizontalAdvance(self.label.upper()) + fm.horizontalAdvance(self.value) + 52, 34)

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(QColor(theme.BG_RAISED))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        col = QColor(self.COLORS.get(self.level, theme.TEXT_FAINT))
        cy = r.center().y()
        if self.level in ("ok", "warn"):
            halo = QColor(col)
            halo.setAlpha(int(60 + 50 * math.sin(self._phase)))
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawEllipse(QPointF(16, cy), 7, 7)
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawEllipse(QPointF(16, cy), 4, 4)
        f = QFont(self.font())
        f.setPixelSize(10)
        f.setWeight(QFont.Bold)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 1.2)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT_FAINT))
        lw = p.fontMetrics().horizontalAdvance(self.label.upper())
        p.drawText(QRectF(28, 0, lw + 4, r.height()), Qt.AlignVCenter | Qt.AlignLeft, self.label.upper())
        f.setPixelSize(12)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 0)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(34 + lw, 0, r.width() - lw - 40, r.height()), Qt.AlignVCenter | Qt.AlignLeft, self.value)


# ---------------------------------------------------------------------------- icons
def _draw_icon(p: QPainter, kind: str, rect: QRectF, color: QColor, t: float) -> None:
    c = rect.center()
    s = min(rect.width(), rect.height()) / 2
    p.save()
    p.setPen(Qt.NoPen)
    if kind == "poof":
        p.setBrush(color)
        for dx, dy, rr in ((-0.45, 0.15, 0.38), (0.0, -0.15, 0.5), (0.45, 0.12, 0.4), (0.0, 0.3, 0.42)):
            wob = 1 + 0.06 * math.sin(t * 3 + dx * 5)
            p.drawEllipse(QPointF(c.x() + dx * s, c.y() + dy * s), rr * s * wob, rr * s * wob)
        p.setBrush(QColor(255, 255, 255, 220))
        for i in range(5):
            a = t * 1.5 + i * 1.256
            p.drawEllipse(QPointF(c.x() + math.cos(a) * s * 0.95, c.y() + math.sin(a) * s * 0.75), 2, 2)
    elif kind == "teleport":
        path = QPainterPath()
        pts = [(0.15, -0.95), (-0.45, 0.1), (-0.02, 0.1), (-0.18, 0.95), (0.48, -0.15), (0.05, -0.15), (0.25, -0.95)]
        path.moveTo(c.x() + pts[0][0] * s, c.y() + pts[0][1] * s)
        for x, y in pts[1:]:
            path.lineTo(c.x() + x * s, c.y() + y * s)
        path.closeSubpath()
        glow = QColor(color)
        glow.setAlpha(int(90 + 60 * math.sin(t * 6)))
        p.setPen(QPen(glow, 6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(color)
        p.drawPath(path)
    elif kind == "magic_dust":
        def star(x, y, r):
            path = QPainterPath()
            for i in range(8):
                a = i * math.pi / 4 - math.pi / 2
                rr = r if i % 2 == 0 else r * 0.32
                pt = QPointF(x + math.cos(a) * rr, y + math.sin(a) * rr)
                path.moveTo(pt) if i == 0 else path.lineTo(pt)
            path.closeSubpath()
            p.drawPath(path)
        p.setBrush(color)
        star(c.x() - 0.15 * s, c.y() + 0.05 * s, s * (0.62 + 0.06 * math.sin(t * 4)))
        p.setBrush(QColor(255, 240, 200))
        star(c.x() + 0.55 * s, c.y() - 0.5 * s, s * (0.25 + 0.08 * math.sin(t * 5 + 1)))
        star(c.x() + 0.5 * s, c.y() + 0.55 * s, s * (0.18 + 0.06 * math.sin(t * 6 + 2)))
    elif kind == "portal":
        for i, (rx, a) in enumerate(((0.95, 255), (0.7, 170), (0.45, 110))):
            col = QColor(color)
            col.setAlpha(a)
            p.setPen(QPen(col, 3.2 - i * 0.6))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, rx * s, rx * s * 0.62)
        p.setPen(QPen(QColor(255, 255, 255, 230), 2.5, Qt.SolidLine, Qt.RoundCap))
        a0 = int((t * 160) % 360 * 16)
        p.drawArc(QRectF(c.x() - s, c.y() - s * 0.62, 2 * s, 2 * s * 0.62), a0, 60 * 16)
    p.restore()


class EffectCard(QAbstractButton):
    """Big, selectable effect tile with an animated vector icon and a glow on hover/selection."""

    triggered = Signal(str)

    def __init__(self, effect_id: str, title: str, tagline: str, accent: tuple[int, int, int], hotkey: str = "", parent=None):
        super().__init__(parent)
        self.effect_id, self.title, self.tagline, self.accent, self.hotkey = effect_id, title, tagline, accent, hotkey
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self._compact = False
        self.setMinimumSize(140, 128)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._glow = 0.0
        self._t = 0.0
        self._anim = QVariantAnimation(self, duration=220, easingCurve=QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._set_glow)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(40)
        self.toggled.connect(lambda _: self._animate())
        self.setToolTip(f"{title} — {tagline}\nClick to play: vanish if you're visible, appear if you're invisible")

    def sizeHint(self) -> QSize:
        return QSize(200, 84 if self._compact else 128)

    def set_compact(self, on: bool) -> None:
        if on != self._compact:
            self._compact = on
            self.setMinimumSize(140, 84 if on else 128)
            self.setMaximumHeight(84 if on else 128)
            self.updateGeometry()
            self.update()

    def _set_glow(self, v) -> None:
        self._glow = float(v)
        self.update()

    def _tick(self) -> None:
        self._t += 0.04 * (1 + 2 * self._glow)
        if self._glow > 0.01 or self.isChecked():
            self.update()

    def _animate(self) -> None:
        target = 1.0 if (self.underMouse() or self.isChecked()) else 0.0
        self._anim.stop()
        self._anim.setStartValue(self._glow)
        self._anim.setEndValue(target)
        self._anim.start()

    def enterEvent(self, e) -> None:
        self._animate()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self._animate()
        super().leaveEvent(e)

    def mouseDoubleClickEvent(self, e) -> None:
        self.triggered.emit(self.effect_id)

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        acc = qcolor(self.accent)
        g = self._glow
        sel = self.isChecked()
        # outer glow
        if g > 0.01:
            for i in range(4, 0, -1):
                c = QColor(acc)
                c.setAlpha(int(22 * g * (5 - i) / 4))
                p.setPen(QPen(c, i * 2.5))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(r, 18, 18)
        bg = QLinearGradient(r.topLeft(), r.bottomRight())
        bg.setColorAt(0, QColor(theme.BG_CARD))
        tint = QColor(acc)
        tint.setAlpha(int(30 + 60 * g))
        bg.setColorAt(1, QColor.fromRgbF(
            0.08 + tint.redF() * 0.18 * (0.5 + g), 0.05 + tint.greenF() * 0.12 * (0.5 + g), 0.13 + tint.blueF() * 0.2 * (0.5 + g)))
        border = QColor(acc) if sel else QColor(theme.BORDER)
        if not sel:
            border = QColor.fromRgbF(
                border.redF() * (1 - g) + acc.redF() * g * 0.7,
                border.greenF() * (1 - g) + acc.greenF() * g * 0.7,
                border.blueF() * (1 - g) + acc.blueF() * g * 0.7)
        p.setPen(QPen(border, 2 if sel else 1.2))
        p.setBrush(QBrush(bg))
        p.drawRoundedRect(r, 18, 18)
        # radial light behind icon
        if self._compact:
            icon_r = QRectF(r.left() + 12, r.center().y() - 20, 40, 40)
        else:
            icon_r = QRectF(r.left() + 16, r.top() + 16, 46, 46)
        rg = QRadialGradient(icon_r.center(), 40)
        halo = QColor(acc)
        halo.setAlpha(int(60 + 90 * g))
        rg.setColorAt(0, halo)
        rg.setColorAt(1, QColor(0, 0, 0, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(rg)
        p.drawEllipse(icon_r.center(), 40, 40)
        _draw_icon(p, self.effect_id, icon_r, acc, self._t)
        # text
        f = QFont(self.font())
        f.setPixelSize(15 if self._compact else 17)
        f.setWeight(QFont.Black)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 1.5)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT))
        if self._compact:
            p.drawText(QRectF(icon_r.right() + 12, r.top(), r.width() - 70, r.height()), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        else:
            p.drawText(QRectF(r.left() + 16, r.top() + 68, r.width() - 24, 24), Qt.AlignLeft | Qt.AlignVCenter, self.title)
            f.setPixelSize(11)
            f.setWeight(QFont.Normal)
            f.setLetterSpacing(QFont.AbsoluteSpacing, 0)
            p.setFont(f)
            p.setPen(QColor(theme.TEXT_DIM))
            p.drawText(QRectF(r.left() + 16, r.top() + 92, r.width() - 24, 18), Qt.AlignLeft | Qt.AlignVCenter, self.tagline)
        if self.hotkey and not self._compact:
            f.setPixelSize(10)
            f.setWeight(QFont.Bold)
            p.setFont(f)
            fm = p.fontMetrics()
            tw = fm.horizontalAdvance(self.hotkey) + 14
            kr = QRectF(r.right() - tw - 12, r.top() + 14, tw, 20)
            p.setPen(QPen(QColor(255, 255, 255, 40), 1))
            p.setBrush(QColor(0, 0, 0, 90))
            p.drawRoundedRect(kr, 6, 6)
            p.setPen(QColor(theme.TEXT_DIM))
            p.drawText(kr, Qt.AlignCenter, self.hotkey)
        if sel and not self._compact:
            f.setPixelSize(9)
            f.setWeight(QFont.Black)
            f.setLetterSpacing(QFont.AbsoluteSpacing, 1.5)
            p.setFont(f)
            p.setPen(acc)
            p.drawText(QRectF(r.right() - 90, r.bottom() - 24, 78, 16), Qt.AlignRight | Qt.AlignVCenter, "SELECTED")


def bgr_to_qimage(img: np.ndarray) -> QImage:
    img = np.ascontiguousarray(img)
    h, w = img.shape[:2]
    q = QImage(img.data, w, h, img.strides[0], QImage.Format_BGR888)
    q._keep = img  # keep the buffer alive as long as the QImage
    return q


STATE_COLORS = {
    "IDLE": theme.TEXT_DIM, "VISIBLE": theme.GREEN, "ENTERING": theme.CYAN,
    "DISAPPEARING": theme.PINK, "INVISIBLE": theme.VIOLET,
}


class PreviewWidget(QWidget):
    """Letter-boxed live preview with rounded corners and HUD overlays."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 180)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._img: QImage | None = None
        self.state = "IDLE"
        self.progress = 0.0
        self.effect_name = ""
        self.badge = ""  # e.g. "REHEARSAL"
        self.banner = ""
        self.fps_text = ""
        self.view = "processed"

    def set_frame(self, img: np.ndarray) -> None:
        self._img = bgr_to_qimage(img)
        self.update()

    def _target(self) -> QRectF:
        r = QRectF(self.rect())
        if self._img is None:
            iw, ih = 16, 9
        else:
            iw, ih = self._img.width(), self._img.height()
        s = min(r.width() / iw, r.height() / ih)
        w, h = iw * s, ih * s
        return QRectF(r.left() + (r.width() - w) / 2, r.top() + (r.height() - h) / 2, w, h)

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        t = self._target()
        clip = QPainterPath()
        clip.addRoundedRect(t, 20, 20)
        # frame glow by state
        col = QColor(STATE_COLORS.get(self.state, theme.VIOLET))
        for i in range(5, 0, -1):
            c = QColor(col)
            c.setAlpha(int(14 * (6 - i)))
            p.setPen(QPen(c, i * 3))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(t, 20, 20)
        p.save()
        p.setClipPath(clip)
        if self._img is not None:
            p.drawImage(t, self._img)
        else:
            p.fillRect(t, QColor(theme.BG_CARD))
        # top gradient for HUD legibility
        g = QLinearGradient(t.topLeft(), QPointF(t.left(), t.top() + 70))
        g.setColorAt(0, QColor(0, 0, 0, 120))
        g.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(t.left(), t.top(), t.width(), 70), g)
        p.restore()
        p.setPen(QPen(QColor(255, 255, 255, 30), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(t, 20, 20)

        f = QFont(self.font())
        f.setPixelSize(11)
        f.setWeight(QFont.Black)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 1.5)
        p.setFont(f)
        fm = p.fontMetrics()

        def chip(x, y, text, color, fill_alpha=150):
            w = fm.horizontalAdvance(text) + 26
            rr = QRectF(x, y, w, 26)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(10, 5, 18, fill_alpha))
            p.drawRoundedRect(rr, 13, 13)
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(x + 12, y + 13), 3.5, 3.5)
            p.setPen(QColor(theme.TEXT))
            p.drawText(rr.adjusted(20, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, text)
            return w

        x = t.left() + 16
        y = t.top() + 14
        x += chip(x, y, self.state, STATE_COLORS.get(self.state, theme.VIOLET)) + 8
        if self.view != "processed":
            x += chip(x, y, self.view.upper() + " VIEW", theme.AMBER) + 8
        if self.badge:
            x += chip(x, y, self.badge, theme.GOLD) + 8
        if self.fps_text:
            w = fm.horizontalAdvance(self.fps_text) + 26
            chip(t.right() - w - 16, y, self.fps_text, theme.CYAN)

        if self.banner:
            f2 = QFont(f)
            f2.setPixelSize(14)
            p.setFont(f2)
            fm2 = p.fontMetrics()
            w = fm2.horizontalAdvance(self.banner) + 40
            br = QRectF(t.center().x() - w / 2, t.center().y() - 22, w, 44)
            p.setPen(QPen(QColor(theme.AMBER), 1))
            p.setBrush(QColor(20, 10, 30, 210))
            p.drawRoundedRect(br, 22, 22)
            p.setPen(QColor(theme.TEXT))
            p.drawText(br, Qt.AlignCenter, self.banner)
            p.setFont(f)

        if self.progress > 0:
            bar = QRectF(t.left() + 20, t.bottom() - 18, t.width() - 40, 5)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 40))
            p.drawRoundedRect(bar, 2.5, 2.5)
            fill = QRectF(bar.left(), bar.top(), bar.width() * self.progress, bar.height())
            gg = QLinearGradient(bar.topLeft(), bar.topRight())
            gg.setColorAt(0, QColor(theme.VIOLET))
            gg.setColorAt(1, QColor(theme.PINK))
            p.setBrush(gg)
            p.drawRoundedRect(fill, 2.5, 2.5)
            if self.effect_name:
                p.setPen(QColor(theme.TEXT))
                p.drawText(QRectF(bar.left(), bar.top() - 24, bar.width(), 20), Qt.AlignLeft | Qt.AlignVCenter, self.effect_name)


def mask_view(frame: np.ndarray, mask: np.ndarray | None) -> np.ndarray:
    """Visualise the segmentation: person in colour, background tinted purple."""
    if mask is None:
        return (frame * 0.3).astype(np.uint8)
    tint = np.zeros_like(frame)
    tint[:] = (90, 20, 60)
    a = mask.astype(np.float32)
    out = cv2.blendLinear(frame, tint, a, 1 - a)
    edges = cv2.Canny((mask * 255).astype(np.uint8), 60, 160)
    out[edges > 0] = (154, 61, 255)
    return out


class Toast(QLabel):
    """Pill-shaped transient message that fades in and out over the preview."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._fx = QGraphicsOpacityEffect(self)
        self._fx.setOpacity(0.0)
        self.setGraphicsEffect(self._fx)
        self._anim = QPropertyAnimation(self._fx, b"opacity", self)
        self._hide = QTimer(self, singleShot=True)
        self._hide.timeout.connect(self._fade_out)
        self.hide()

    def show_message(self, text: str, kind: str = "info", ms: int = 1800) -> None:
        color = {"info": theme.VIOLET, "ok": theme.GREEN, "warn": theme.AMBER, "error": theme.RED}.get(kind, theme.VIOLET)
        self.setText(text)
        self.setStyleSheet(
            f"background: rgba(20,10,32,235); border: 1px solid {color}; border-radius: 18px;"
            f"padding: 9px 20px; font-size: 14px; font-weight: 700; color: {theme.TEXT};")
        self.adjustSize()
        par = self.parentWidget()
        self.move((par.width() - self.width()) // 2, par.height() - self.height() - 40)
        self.show()
        self.raise_()
        self._anim.stop()
        self._anim.setDuration(160)
        self._anim.setStartValue(self._fx.opacity())
        self._anim.setEndValue(1.0)
        self._anim.start()
        self._hide.start(ms)

    def _fade_out(self) -> None:
        self._anim.stop()
        self._anim.setDuration(400)
        self._anim.setStartValue(self._fx.opacity())
        self._anim.setEndValue(0.0)
        self._anim.start()
