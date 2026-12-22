"""Small, quiet animations for the QColab panel.

Everything here is optional decoration: each helper checks ``Motion.enabled`` and, when animations are
off (Advanced settings, or no screen), simply applies the end state. Effects that are only needed while an
animation plays (opacity, glow) are removed again afterwards, so the idle panel renders exactly like a
panel without animations.
"""

import os

from qgis.PyQt.QtCore import (QAbstractAnimation, QEasingCurve, QParallelAnimationGroup, QPointF,
                              QPropertyAnimation, QRectF, QSequentialAnimationGroup, Qt, QTimer,
                              QVariantAnimation)
from qgis.PyQt.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPixmap, QPolygonF
from qgis.PyQt.QtWidgets import QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QSizePolicy, QWidget

ORANGE = QColor("#FF8A1E")
GREEN = QColor("#6CC077")
LINE = QColor("#302E2A")


def _ease(name):
    return getattr(QEasingCurve.Type, name)


def _start(anim):
    anim.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
    return anim


class AccentBar(QWidget):
    """A 2 px hairline under the header with a light that sweeps across it.

    ``sweep()`` crosses once (panel opens, a run finishes); ``loop(True)`` keeps it moving while Colab works.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(2)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._pos = -1.0                       # -1 = no light, 0..1 = centre of the light
        self._color = ORANGE
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(-0.25)
        self._anim.setEndValue(1.25)
        self._anim.valueChanged.connect(self._moved)
        self._anim.finished.connect(lambda: self._moved(-1.0))

    def _moved(self, value):
        self._pos = float(value)
        self.update()

    def sweep(self, color=ORANGE, ms=900):
        if self._anim.loopCount() == -1 and self._anim.state() == QAbstractAnimation.State.Running:
            return
        self._color = QColor(color)
        self._anim.stop()
        self._anim.setLoopCount(1)
        self._anim.setDuration(ms)
        self._anim.setEasingCurve(_ease("InOutCubic"))
        self._anim.start()

    def loop(self, on, color=ORANGE):
        self._anim.stop()
        if on:
            self._color = QColor(color)
            self._anim.setLoopCount(-1)
            self._anim.setDuration(1500)
            self._anim.setEasingCurve(_ease("InOutSine"))
            self._anim.start()
        else:
            self._moved(-1.0)

    def paintEvent(self, _event):
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, LINE)
        if self._pos > -1.0:
            c = self._pos * w
            half = max(60.0, w * 0.22)
            g = QLinearGradient(QPointF(c - half, 0), QPointF(c + half, 0))
            clear = QColor(self._color)
            clear.setAlpha(0)
            g.setColorAt(0.0, clear)
            g.setColorAt(0.5, self._color)
            g.setColorAt(1.0, clear)
            p.fillRect(0, 0, w, h, g)
        p.end()


class LogoMark(QWidget):
    """The QCO logo. ``play()`` draws it once: the green Q turns in, the orange-yellow ribbon follows the
    loop, the arrow flies into its gap and a light runs over the finished mark.

    The parts come from tools/cut_logo.py and share one 544 x 249 canvas; at rest the whole logo is shown.
    """

    W, H = 544.0, 249.0
    MS = 1900
    # logo coordinates: centre of each ring, and the line where the C hands over to the last ring
    RING_Q, RING_C, RING_O = QPointF(110, 111), QPointF(272, 111), QPointF(434, 111)
    HANDOVER = ((352, 0), (348, 32), (324, 92), (328, 125), (352, 176), (358, 249))

    def __init__(self, icons, width, parent=None):
        super().__init__(parent)
        self.setFixedSize(width, round(width * self.H / self.W))
        self._src = {k: QPixmap(os.path.join(icons, k + ".png")) for k in ("logo", "logo_q", "logo_co", "logo_arrow")}
        self._scaled, self._dpr = {}, 0
        self._t = 1.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(self.MS)
        self._anim.valueChanged.connect(self._moved)
        self._anim.finished.connect(lambda: self._moved(1.0))
        edge = [QPointF(*xy) for xy in self.HANDOVER]
        self._left, self._right = QPainterPath(), QPainterPath()
        self._left.addPolygon(QPolygonF([QPointF(0, 0)] + edge + [QPointF(0, self.H)]))
        self._right.addPolygon(QPolygonF([QPointF(self.W, 0)] + edge + [QPointF(self.W, self.H)]))
        self._left.closeSubpath()
        self._right.closeSubpath()

    def _moved(self, value):
        self._t = float(value)
        self.update()

    def play(self):
        self._anim.stop()
        self._moved(0.0)
        self._anim.start()

    def stop(self):
        self._anim.stop()
        self._moved(1.0)

    @staticmethod
    def _phase(t, start, end, ease="InOutCubic"):
        t = min(1.0, max(0.0, (t - start) / (end - start)))
        return QEasingCurve(_ease(ease)).valueForProgress(t)

    @staticmethod
    def _wedge(centre, start, sweep):
        """A pie slice (degrees, counter-clockwise from 3 o'clock) that uncovers a ring."""
        path = QPainterPath()
        path.moveTo(centre)
        path.arcTo(QRectF(centre.x() - 200, centre.y() - 200, 400, 400), start, sweep)
        path.closeSubpath()
        return path

    def _pix(self, key):
        dpr = self.devicePixelRatioF()
        if dpr != self._dpr:
            self._scaled, self._dpr = {}, dpr
        if key not in self._scaled:            # one good downscale instead of a rough one per frame
            pm = self._src[key].scaled(round(self.width() * dpr), round(self.height() * dpr),
                                       Qt.AspectRatioMode.IgnoreAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
            self._scaled[key] = pm
        return self._scaled[key]

    def paintEvent(self, _event):
        t = self._t
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if t >= 1.0:
            p.drawPixmap(0, 0, self._pix("logo"))
            p.end()
            return
        k = self.width() / self.W

        def part(key, clip=None, dx=0.0, dy=0.0, opacity=1.0):
            p.save()
            p.setOpacity(opacity)
            if clip is not None:
                p.scale(k, k)
                p.setClipPath(clip)
                p.scale(1 / k, 1 / k)
            p.drawPixmap(QPointF(dx * k, dy * k), self._pix(key))
            p.restore()

        ring_q = self._phase(t, 0.0, 0.34)
        ring_c = self._phase(t, 0.20, 0.45, "InQuad")
        ring_o = self._phase(t, 0.45, 0.72, "OutCubic")
        arrow = self._phase(t, 0.52, 0.78, "OutBack")
        shine = self._phase(t, 0.78, 1.0, "InOutSine")
        if shine > 0:
            self._draw_shine(p, shine)
            p.end()
            return
        if ring_c > 0:
            part("logo_co", self._wedge(self.RING_C, 45, 285 * ring_c).intersected(self._left))
        if ring_o > 0:
            part("logo_co", self._wedge(self.RING_O, 235, -360 * ring_o).intersected(self._right))
        if ring_q > 0:
            part("logo_q", self._wedge(self.RING_Q, -75, -330 * ring_q))
        if arrow > 0:                          # flies along its own axis, from the lower right
            away = 1.0 - arrow
            part("logo_arrow", None, 95 * away, 120 * away, min(1.0, arrow * 1.6))
        p.end()

    def _draw_shine(self, p, pos):
        pm = QPixmap(self._pix("logo"))
        q = QPainter(pm)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        c = (-0.2 + 1.4 * pos) * self.width()
        g = QLinearGradient(QPointF(c - 14, 0), QPointF(c + 14, 8))
        g.setColorAt(0.0, QColor(255, 255, 255, 0))
        g.setColorAt(0.5, QColor(255, 255, 255, 150))
        g.setColorAt(1.0, QColor(255, 255, 255, 0))
        q.fillRect(self.rect(), g)
        q.end()
        p.drawPixmap(0, 0, pm)


class Motion:
    """Animation helpers bound to one panel. ``enabled`` can be switched at any time."""

    def __init__(self, owner, enabled=True):
        self.owner = owner                     # a QObject that parents the long-lived animations
        self.enabled = enabled
        self._pulses = {}                      # widget -> looping colour animation
        self._reveals = {}                     # widget -> running open/close animation
        self._counts = {}                      # label -> running number animation
        self._glow = None

    def live(self, widget):
        """Animate only when animations are on and the panel is actually on screen."""
        return self.enabled and widget is not None and widget.window().isVisible()

    # ---------------------------------------------------------------- opening
    def intro(self, widgets, logo=None, bar=None, step_ms=60, ms=320):
        """Cards fade in one after another, top to bottom; the logo draws itself; the accent light sweeps."""
        widgets = [w for w in widgets if w is not None and not w.isHidden()]
        if not widgets or not self.live(widgets[0]):
            return
        for i, w in enumerate(widgets):
            self.fade_in(w, ms=ms, delay=i * step_ms)
        if logo is not None:
            logo.play()
        if bar is not None:
            QTimer.singleShot(140, lambda: bar.sweep(ms=1000))

    # ---------------------------------------------------------------- show / hide
    def fade_in(self, widget, ms=280, delay=0):
        """Fade a widget in. The opacity effect is removed when done (it can blur child widgets)."""
        if not self.live(widget) or widget.graphicsEffect() is not None:
            return
        eff = QGraphicsOpacityEffect(widget)
        eff.setOpacity(0.0)
        widget.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", widget)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(ms)
        anim.setEasingCurve(_ease("OutCubic"))

        def done():
            if widget.graphicsEffect() is eff:
                widget.setGraphicsEffect(None)

        anim.finished.connect(done)
        if delay:
            QTimer.singleShot(delay, lambda: _start(anim))
        else:
            _start(anim)

    def reveal(self, widget, show, ms=240):
        """Show or hide a block by opening/closing its height (and fading it in when it opens)."""
        running = self._reveals.pop(widget, None)
        if running is not None:
            running.stop()
            widget.setMaximumHeight(16777215)
        if not self.live(widget) or widget.isHidden() != show:
            widget.setVisible(show)
            widget.setMaximumHeight(16777215)
            return
        if show:
            widget.setMaximumHeight(0)
            widget.setVisible(True)
            target = max(widget.sizeHint().height(), widget.minimumSizeHint().height())
            start, end = 0, target
            self.fade_in(widget, ms=ms + 80)
        else:
            start, end = widget.height(), 0
        anim = QPropertyAnimation(widget, b"maximumHeight", self.owner)
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.setDuration(ms)
        anim.setEasingCurve(_ease("OutCubic") if show else _ease("InCubic"))

        def done():
            if self._reveals.get(widget) is anim:
                del self._reveals[widget]
            if not show:
                widget.setVisible(False)
            widget.setMaximumHeight(16777215)

        anim.finished.connect(done)
        self._reveals[widget] = anim
        anim.start()

    # ---------------------------------------------------------------- attention
    def pulse(self, widget, on, color="#FF8A1E", dim="#7A3D08", style="font-weight: 700;", ms=900):
        """A slow breathing colour on a small label (the step that is running, the 'checking' dot)."""
        if on and self.enabled and widget in self._pulses:
            return                             # already breathing: do not restart (no flicker)
        old = self._pulses.pop(widget, None)
        if old is not None:
            old.stop()
            old.deleteLater()
        if not on or not self.enabled:
            return
        anim = QVariantAnimation(self.owner)
        anim.setStartValue(QColor(color))
        anim.setKeyValueAt(0.5, QColor(dim))
        anim.setEndValue(QColor(color))
        anim.setDuration(ms)
        anim.setLoopCount(-1)
        anim.setEasingCurve(_ease("InOutSine"))
        anim.valueChanged.connect(lambda c: widget.setStyleSheet(f"color: {QColor(c).name()}; {style}"))
        self._pulses[widget] = anim
        anim.start()

    def stop_pulses(self):
        for anim in self._pulses.values():
            anim.stop()
            anim.deleteLater()
        self._pulses.clear()

    def stop_all(self):
        self.stop_pulses()
        for widget, anim in list(self._reveals.items()):
            anim.stop()
            widget.setMaximumHeight(16777215)
        self._reveals.clear()
        for anim in self._counts.values():
            anim.stop()
        self._counts.clear()

    def glow(self, button, color=ORANGE, times=2):
        """A soft orange halo that swells and fades around a button: 'you can press me now'."""
        if not self.live(button) or not button.isVisible() or button.graphicsEffect() is not None:
            return
        if self._glow is not None and self._glow.state() == QAbstractAnimation.State.Running:
            return
        eff = QGraphicsDropShadowEffect(button)
        eff.setOffset(0, 0)
        eff.setColor(QColor(color))
        eff.setBlurRadius(0)
        button.setGraphicsEffect(eff)
        seq = QSequentialAnimationGroup(button)
        for _ in range(times):
            up = QPropertyAnimation(eff, b"blurRadius")
            up.setStartValue(0.0)
            up.setEndValue(26.0)
            up.setDuration(380)
            up.setEasingCurve(_ease("OutCubic"))
            down = QPropertyAnimation(eff, b"blurRadius")
            down.setStartValue(26.0)
            down.setEndValue(0.0)
            down.setDuration(520)
            down.setEasingCurve(_ease("InOutSine"))
            seq.addAnimation(up)
            seq.addAnimation(down)

        def done():
            if button.graphicsEffect() is eff:
                button.setGraphicsEffect(None)
            self._glow = None

        seq.finished.connect(done)
        self._glow = seq
        _start(seq)

    def count_up(self, label, template, value, animate=True, ms=650):
        """Let a number in a label run from 0 up to its value ('✓ Done in 27 s')."""
        old = self._counts.pop(label, None)
        if old is not None:
            old.stop()
        try:
            target = int(value)
        except (TypeError, ValueError):
            label.setText(template.format(secs=value))
            return
        if not animate or not self.live(label) or target <= 1:
            label.setText(template.format(secs=value))
            return
        anim = QVariantAnimation(self.owner)
        anim.setStartValue(0)
        anim.setEndValue(target)
        anim.setDuration(ms)
        anim.setEasingCurve(_ease("OutCubic"))
        anim.valueChanged.connect(lambda v: label.setText(template.format(secs=int(v))))
        anim.finished.connect(lambda: label.setText(template.format(secs=value)))
        anim.finished.connect(lambda: self._counts.pop(label, None))
        self._counts[label] = anim
        _start(anim)

    def shake(self, widget, ms=360):
        """A small sideways nudge, used when the result is a failure."""
        if not self.live(widget) or not widget.isVisible():
            return
        group = QParallelAnimationGroup(widget)
        anim = QVariantAnimation(widget)
        anim.setDuration(ms)
        anim.setStartValue(0.0)
        for k, x in ((0.15, -5.0), (0.35, 4.0), (0.55, -3.0), (0.75, 2.0)):
            anim.setKeyValueAt(k, x)
        anim.setEndValue(0.0)
        base = widget.contentsMargins()

        def step(x):
            x = int(float(x))
            widget.setContentsMargins(base.left() + max(x, 0), base.top(), base.right() + max(-x, 0),
                                      base.bottom())

        anim.valueChanged.connect(step)
        anim.finished.connect(lambda: widget.setContentsMargins(base))
        group.addAnimation(anim)
        _start(group)
