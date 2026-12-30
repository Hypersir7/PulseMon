"""Vector icons painted with QPainter plus themed application icon lookup.

Everything is drawn at runtime so the UI stays crisp at any HiDPI scale and
does not depend on an icon theme being configured for Qt (``QIcon.fromTheme``
is unreliable on minimal desktops / Xvfb).
"""

from __future__ import annotations

import math
import os
from functools import lru_cache

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)

from .theme import font, qc

# --------------------------------------------------------------------------- #
#  Low level drawing helpers                                                   #
# --------------------------------------------------------------------------- #
def _pen(color: QColor, width: float) -> QPen:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _pt(rect: QRectF, nx: float, ny: float) -> QPointF:
    return QPointF(rect.x() + rect.width() * nx, rect.y() + rect.height() * ny)


def _gear_path(rect: QRectF, teeth: int = 8) -> QPainterPath:
    cx = rect.x() + rect.width() / 2
    cy = rect.y() + rect.height() / 2
    r_out = min(rect.width(), rect.height()) * 0.47
    r_root = min(rect.width(), rect.height()) * 0.355
    r_hole = min(rect.width(), rect.height()) * 0.155
    step = 2 * math.pi / teeth
    poly: list[QPointF] = []
    for i in range(teeth):
        a = i * step - math.pi / 2
        for da, r in (
            (-0.30 * step, r_root),
            (-0.17 * step, r_out),
            (0.17 * step, r_out),
            (0.30 * step, r_root),
        ):
            poly.append(QPointF(cx + math.cos(a + da) * r, cy + math.sin(a + da) * r))
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill)
    path.addPolygon(QPolygonF(poly))
    path.closeSubpath()
    path.addEllipse(QPointF(cx, cy), r_hole, r_hole)
    return path


# --------------------------------------------------------------------------- #
#  Vector icon painters                                                        #
# --------------------------------------------------------------------------- #
def _draw_hamburger(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setPen(_pen(c, s))
    for ny in (0.3, 0.5, 0.7):
        p.drawLine(_pt(r, 0.16, ny), _pt(r, 0.84, ny))


def _draw_pulse_logo(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    br = r.width() * 0.26
    grad = QLinearGradient(r.topLeft(), r.bottomRight())
    grad.setColorAt(0.0, qc("#1D3D43"))
    grad.setColorAt(1.0, qc("#132C33"))
    p.setPen(QPen(qc("#4FD1C5", 0.32), max(1.0, r.width() * 0.035)))
    p.setBrush(QBrush(grad))
    p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), br, br)

    wave = QPainterPath()
    pts = [(0.17, 0.55), (0.33, 0.55), (0.42, 0.28), (0.52, 0.76), (0.61, 0.43), (0.70, 0.55), (0.84, 0.55)]
    wave.moveTo(_pt(r, *pts[0]))
    for nx, ny in pts[1:]:
        wave.lineTo(_pt(r, nx, ny))
    wg = QLinearGradient(r.topLeft(), r.topRight())
    wg.setColorAt(0.0, qc("#5EEAD4"))
    wg.setColorAt(0.55, qc("#4FD1C5"))
    wg.setColorAt(1.0, qc("#F6AD55"))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(QBrush(wg), max(1.5, r.width() * 0.085)))
    p.drawPath(wave)


def _draw_chip(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setPen(_pen(c, s))
    p.setBrush(Qt.BrushStyle.NoBrush)
    w = r.width()
    p.drawRoundedRect(QRectF(r.x() + 0.23 * w, r.y() + 0.23 * w, 0.54 * w, 0.54 * w), 0.11 * w, 0.11 * w)
    p.drawRoundedRect(QRectF(r.x() + 0.39 * w, r.y() + 0.39 * w, 0.22 * w, 0.22 * w), 0.05 * w, 0.05 * w)
    for off in (0.36, 0.50, 0.64):
        p.drawLine(_pt(r, off, 0.06), _pt(r, off, 0.23))
        p.drawLine(_pt(r, off, 0.77), _pt(r, off, 0.94))
        p.drawLine(_pt(r, 0.06, off), _pt(r, 0.23, off))
        p.drawLine(_pt(r, 0.77, off), _pt(r, 0.94, off))


def _draw_thermometer(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setPen(_pen(c, s))
    p.setBrush(Qt.BrushStyle.NoBrush)
    w, h = r.width(), r.height()
    tube = QRectF(r.x() + 0.38 * w, r.y() + 0.08 * h, 0.24 * w, 0.62 * h)
    p.drawRoundedRect(tube, 0.12 * w, 0.12 * w)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawEllipse(QPointF(r.x() + 0.5 * w, r.y() + 0.72 * h), 0.22 * w, 0.22 * w)
    p.setPen(_pen(c, max(1.2, s * 0.9)))
    p.drawLine(_pt(r, 0.5, 0.34), _pt(r, 0.5, 0.70))


def _draw_ram_icon(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setPen(_pen(c, s))
    p.setBrush(Qt.BrushStyle.NoBrush)
    w, h = r.width(), r.height()
    body = QRectF(r.x() + 0.07 * w, r.y() + 0.24 * h, 0.86 * w, 0.5 * h)
    p.drawRoundedRect(body, 0.07 * w, 0.07 * w)
    for nx in (0.22, 0.42, 0.62):
        p.setBrush(c)
        p.setPen(Qt.PenStyle.NoPen)
        chip = QRectF(r.x() + nx * w, r.y() + 0.37 * h, 0.16 * w, 0.24 * h)
        p.drawRoundedRect(chip, 0.025 * w, 0.025 * w)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(c, s))
    for nx in (0.2, 0.36, 0.52, 0.68, 0.8):
        p.drawLine(_pt(r, nx, 0.74), _pt(r, nx, 0.9))


def _draw_nvidia_eye(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    w, h = r.width(), r.height()
    p.save()
    # Outer swoosh / eye silhouette.
    outer = QPainterPath()
    outer.moveTo(_pt(r, 0.02, 0.54))
    outer.cubicTo(_pt(r, 0.24, 0.20), _pt(r, 0.62, 0.10), _pt(r, 0.98, 0.38))
    outer.cubicTo(_pt(r, 0.80, 0.76), _pt(r, 0.42, 0.92), _pt(r, 0.15, 0.78))
    outer.cubicTo(_pt(r, 0.34, 0.84), _pt(r, 0.64, 0.74), _pt(r, 0.82, 0.48))
    outer.cubicTo(_pt(r, 0.58, 0.28), _pt(r, 0.28, 0.36), _pt(r, 0.02, 0.54))
    outer.closeSubpath()
    grad = QLinearGradient(r.topLeft(), r.bottomRight())
    grad.setColorAt(0.0, qc("#A3E635"))
    grad.setColorAt(0.45, qc("#76B900"))
    grad.setColorAt(1.0, qc("#4D8B00"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(grad))
    p.drawPath(outer)

    # Inner "pupil" swirl drawn as a thick open arc.
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(qc("#151C23"), max(1.4, w * 0.08)))
    inner = QRectF(r.x() + 0.25 * w, r.y() + 0.33 * h, 0.55 * w, 0.38 * h)
    p.drawArc(inner, 20 * 16, 260 * 16)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(qc("#76B900"))
    p.drawEllipse(QPointF(r.x() + 0.53 * w, r.y() + 0.5 * h), 0.075 * w, 0.09 * h)
    p.restore()


def _draw_monitor_heart(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setPen(_pen(c, s))
    p.setBrush(Qt.BrushStyle.NoBrush)
    w, h = r.width(), r.height()
    p.drawRoundedRect(QRectF(r.x() + 0.1 * w, r.y() + 0.16 * h, 0.8 * w, 0.58 * h), 0.11 * w, 0.11 * w)
    p.drawLine(_pt(r, 0.5, 0.74), _pt(r, 0.5, 0.88))
    p.drawLine(_pt(r, 0.34, 0.88), _pt(r, 0.66, 0.88))
    ecg = QPainterPath()
    pts = [(0.2, 0.45), (0.35, 0.45), (0.43, 0.3), (0.52, 0.6), (0.6, 0.39), (0.68, 0.45), (0.8, 0.45)]
    ecg.moveTo(_pt(r, *pts[0]))
    for nx, ny in pts[1:]:
        ecg.lineTo(_pt(r, nx, ny))
    p.setPen(_pen(c, max(1.4, s * 0.9)))
    p.drawPath(ecg)


def _draw_clipboard(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setPen(_pen(c, s))
    p.setBrush(Qt.BrushStyle.NoBrush)
    w, h = r.width(), r.height()
    p.drawRoundedRect(QRectF(r.x() + 0.19 * w, r.y() + 0.17 * h, 0.62 * w, 0.72 * h), 0.09 * w, 0.09 * w)
    # clip
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(r.x() + 0.36 * w, r.y() + 0.08 * h, 0.28 * w, 0.18 * h), 0.05 * w, 0.05 * w)
    p.setBrush(c)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPath(clip)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(c, max(1.3, s * 0.85)))
    for ny, x1 in ((0.42, 0.67), (0.56, 0.67), (0.70, 0.56)):
        p.drawLine(_pt(r, 0.34, ny), _pt(r, x1, ny))


def _draw_gpu_board(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setPen(_pen(c, s))
    p.setBrush(Qt.BrushStyle.NoBrush)
    w, h = r.width(), r.height()
    board = QRectF(r.x() + 0.12 * w, r.y() + 0.2 * h, 0.76 * w, 0.6 * h)
    p.drawRoundedRect(board, 0.1 * w, 0.1 * w)
    for ny in (0.34, 0.5, 0.66):
        p.drawLine(_pt(r, 0.03, ny), _pt(r, 0.12, ny))
        p.drawLine(_pt(r, 0.88, ny), _pt(r, 0.97, ny))
    f = font(max(6.5, h * 0.3), 700)
    p.setFont(f)
    p.setPen(c)
    p.drawText(board, int(Qt.AlignmentFlag.AlignCenter), "GPU")


def _draw_gear(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawPath(_gear_path(r))


def _draw_search(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(c, s))
    p.drawEllipse(QPointF(r.x() + 0.43 * r.width(), r.y() + 0.43 * r.height()), 0.26 * r.width(), 0.26 * r.height())
    p.drawLine(_pt(r, 0.63, 0.63), _pt(r, 0.86, 0.86))


def _draw_lock(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setBrush(c)
    p.setPen(Qt.PenStyle.NoPen)
    w, h = r.width(), r.height()
    p.drawRoundedRect(QRectF(r.x() + 0.2 * w, r.y() + 0.44 * h, 0.6 * w, 0.46 * h), 0.1 * w, 0.1 * w)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(c, max(1.4, s)))
    p.drawArc(QRectF(r.x() + 0.3 * w, r.y() + 0.09 * h, 0.4 * w, 0.54 * h), 0, 180 * 16)


def _draw_warning(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(c, s))
    w, h = r.width(), r.height()
    tri = QPainterPath()
    tri.moveTo(_pt(r, 0.5, 0.08))
    tri.lineTo(_pt(r, 0.94, 0.88))
    tri.lineTo(_pt(r, 0.06, 0.88))
    tri.closeSubpath()
    p.drawPath(tri)
    p.drawLine(_pt(r, 0.5, 0.36), _pt(r, 0.5, 0.6))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawEllipse(_pt(r, 0.5, 0.73), max(1.0, s * 0.58), max(1.0, s * 0.58))


def _draw_exclamation(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(c, s))
    p.drawEllipse(_pt(r, 0.5, 0.5), 0.38 * r.width(), 0.38 * r.height())
    p.drawLine(_pt(r, 0.5, 0.28), _pt(r, 0.5, 0.55))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawEllipse(_pt(r, 0.5, 0.72), max(1.0, s * 0.6), max(1.0, s * 0.6))


def _draw_stop_square(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawRoundedRect(QRectF(r.x() + 0.26 * r.width(), r.y() + 0.26 * r.height(), 0.48 * r.width(), 0.48 * r.height()), 0.12 * r.width(), 0.12 * r.width())


def _draw_arrow_up(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    poly = QPolygonF([_pt(r, 0.5, 0.24), _pt(r, 0.86, 0.74), _pt(r, 0.14, 0.74)])
    p.drawPolygon(poly)


def _draw_arrow_down(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    poly = QPolygonF([_pt(r, 0.5, 0.76), _pt(r, 0.86, 0.26), _pt(r, 0.14, 0.26)])
    p.drawPolygon(poly)


def _draw_minus(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setPen(_pen(c, max(1.6, s)))
    p.drawLine(_pt(r, 0.32, 0.5), _pt(r, 0.68, 0.5))


def _draw_maximize(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(c, max(1.4, s * 0.82)))
    w, h = r.width(), r.height()
    p.drawRoundedRect(QRectF(r.x() + 0.34 * w, r.y() + 0.34 * h, 0.32 * w, 0.32 * h), 0.03 * w, 0.03 * w)


def _draw_close(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setPen(_pen(c, max(1.6, s)))
    p.drawLine(_pt(r, 0.32, 0.32), _pt(r, 0.68, 0.68))
    p.drawLine(_pt(r, 0.68, 0.32), _pt(r, 0.32, 0.68))


def _draw_check(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(c, s))
    path = QPainterPath()
    path.moveTo(_pt(r, 0.2, 0.52))
    path.lineTo(_pt(r, 0.42, 0.72))
    path.lineTo(_pt(r, 0.82, 0.3))
    p.drawPath(path)


def _draw_memory_chip(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setPen(_pen(c, s))
    p.setBrush(Qt.BrushStyle.NoBrush)
    w, h = r.width(), r.height()
    chip = QRectF(r.x() + 0.18 * w, r.y() + 0.18 * h, 0.64 * w, 0.64 * h)
    p.drawRoundedRect(chip, 0.1 * w, 0.1 * w)
    for ny in (0.36, 0.5, 0.64):
        p.drawLine(_pt(r, 0.04, ny), _pt(r, 0.18, ny))
        p.drawLine(_pt(r, 0.82, ny), _pt(r, 0.96, ny))
    for nx in (0.36, 0.64):
        p.drawLine(_pt(r, nx, 0.04), _pt(r, nx, 0.18))
        p.drawLine(_pt(r, nx, 0.82), _pt(r, nx, 0.96))
    f = font(max(5.4, h * 0.27), 700)
    p.setFont(f)
    p.setPen(c)
    p.drawText(chip, int(Qt.AlignmentFlag.AlignCenter), "RAM")


def _draw_swap(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    w, h = r.width(), r.height()
    cx, cy = r.x() + 0.5 * w, r.y() + 0.5 * h
    radius = 0.31 * min(w, h)
    arc_rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(c, s))

    def arrow_head(angle_deg: float) -> None:
        theta = math.radians(angle_deg)
        px = cx + radius * math.cos(theta)
        py = cy - radius * math.sin(theta)
        # Tangent for travel with decreasing Qt angle (clockwise on screen).
        dx, dy = math.sin(theta), math.cos(theta)
        tip = QPointF(px + dx * 0.10 * w, py + dy * 0.10 * w)
        back = QPointF(px - dx * 0.02 * w, py - dy * 0.02 * w)
        nx, ny = -dy, dx
        a = QPointF(back.x() + nx * 0.095 * w, back.y() + ny * 0.095 * h)
        b = QPointF(back.x() - nx * 0.095 * w, back.y() - ny * 0.095 * h)
        head = QPolygonF([tip, a, b])
        p.save()
        p.setPen(_pen(c, s))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawLine(back, tip)
        p.drawPolyline(head)
        p.restore()

    p.drawArc(arc_rect, 18 * 16, 146 * 16)
    arrow_head(18.0)
    p.drawArc(arc_rect, 198 * 16, 146 * 16)
    arrow_head(198.0)


def _draw_tmp_disk(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    w, h = r.width(), r.height()
    x, y = r.x(), r.y()
    path = QPainterPath()
    path.moveTo(x + 0.16 * w, y + 0.10 * h)
    path.lineTo(x + 0.60 * w, y + 0.10 * h)
    path.lineTo(x + 0.84 * w, y + 0.34 * h)
    path.lineTo(x + 0.84 * w, y + 0.90 * h)
    path.lineTo(x + 0.16 * w, y + 0.90 * h)
    path.closeSubpath()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(c, s))
    p.drawPath(path)
    # notched corner + contact pad
    p.setPen(_pen(c, max(1.2, s * 0.8)))
    p.drawLine(QPointF(x + 0.60 * w, y + 0.10 * h), QPointF(x + 0.60 * w, y + 0.34 * h))
    p.drawLine(QPointF(x + 0.60 * w, y + 0.34 * h), QPointF(x + 0.84 * w, y + 0.34 * h))
    pad = QRectF(x + 0.30 * w, y + 0.48 * h, 0.40 * w, 0.24 * h)
    p.setBrush(c)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(pad, 0.03 * w, 0.03 * w)


def _draw_folder(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    w, h = r.width(), r.height()
    x, y = r.x(), r.y()
    back = QPainterPath()
    back.moveTo(x + 0.08 * w, y + 0.24 * h)
    back.lineTo(x + 0.38 * w, y + 0.24 * h)
    back.lineTo(x + 0.47 * w, y + 0.34 * h)
    back.lineTo(x + 0.92 * w, y + 0.34 * h)
    back.lineTo(x + 0.92 * w, y + 0.88 * h)
    back.lineTo(x + 0.08 * w, y + 0.88 * h)
    back.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c.darker(128))
    p.drawPath(back)
    front = QPainterPath()
    front.addRoundedRect(QRectF(x + 0.08 * w, y + 0.38 * h, 0.84 * w, 0.50 * h), 0.08 * w, 0.08 * w)
    p.setBrush(c)
    p.drawPath(front)
    p.setBrush(qc("#FFFFFF", 0.16))
    p.drawRoundedRect(QRectF(x + 0.11 * w, y + 0.42 * h, 0.78 * w, 0.08 * h), 0.03 * w, 0.03 * w)


def _draw_file(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    w, h = r.width(), r.height()
    x, y = r.x(), r.y()
    path = QPainterPath()
    path.moveTo(x + 0.24 * w, y + 0.08 * h)
    path.lineTo(x + 0.60 * w, y + 0.08 * h)
    path.lineTo(x + 0.80 * w, y + 0.28 * h)
    path.lineTo(x + 0.80 * w, y + 0.92 * h)
    path.lineTo(x + 0.24 * w, y + 0.92 * h)
    path.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawPath(path)
    fold = QPolygonF([
        QPointF(x + 0.60 * w, y + 0.08 * h),
        QPointF(x + 0.80 * w, y + 0.28 * h),
        QPointF(x + 0.60 * w, y + 0.28 * h),
    ])
    p.setBrush(qc("#0E1318", 0.30))
    p.drawPolygon(fold)
    p.setPen(_pen(qc("#0E1318", 0.42), max(1.1, s * 0.7)))
    p.drawLine(QPointF(x + 0.36 * w, y + 0.48 * h), QPointF(x + 0.68 * w, y + 0.48 * h))
    p.drawLine(QPointF(x + 0.36 * w, y + 0.62 * h), QPointF(x + 0.68 * w, y + 0.62 * h))
    p.drawLine(QPointF(x + 0.36 * w, y + 0.76 * h), QPointF(x + 0.56 * w, y + 0.76 * h))


def _draw_sparkle(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    def star(cx: float, cy: float, outer: float) -> None:
        inner = outer * 0.30
        poly: list[QPointF] = []
        for i in range(8):
            ang = -math.pi / 2 + i * math.pi / 4
            rad = outer if i % 2 == 0 else inner
            poly.append(QPointF(cx + math.cos(ang) * rad, cy + math.sin(ang) * rad))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawPolygon(QPolygonF(poly))

    size = min(r.width(), r.height())
    star(r.x() + 0.40 * size, r.y() + 0.56 * size, 0.36 * size)
    star(r.x() + 0.78 * size, r.y() + 0.22 * size, 0.16 * size)


def _draw_ai_chip(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    w, h = r.width(), r.height()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(c, s))
    chip = QRectF(r.x() + 0.16 * w, r.y() + 0.16 * h, 0.68 * w, 0.68 * h)
    p.drawRoundedRect(chip, 0.13 * w, 0.13 * w)
    for ny in (0.38, 0.62):
        p.drawLine(_pt(r, 0.03, ny), _pt(r, 0.16, ny))
        p.drawLine(_pt(r, 0.84, ny), _pt(r, 0.97, ny))
        p.drawLine(_pt(r, ny, 0.03), _pt(r, ny, 0.16))
        p.drawLine(_pt(r, ny, 0.84), _pt(r, ny, 0.97))
    cx, cy = r.x() + 0.5 * w, r.y() + 0.5 * h
    outer, inner = 0.19 * w, 0.055 * w
    poly: list[QPointF] = []
    for i in range(8):
        ang = -math.pi / 2 + i * math.pi / 4
        rad = outer if i % 2 == 0 else inner
        poly.append(QPointF(cx + math.cos(ang) * rad, cy + math.sin(ang) * rad))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawPolygon(QPolygonF(poly))


def _draw_trash(p: QPainter, r: QRectF, c: QColor, s: float) -> None:
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(c, s))
    w, h = r.width(), r.height()
    x, y = r.x(), r.y()
    p.drawLine(QPointF(x + 0.16 * w, y + 0.26 * h), QPointF(x + 0.84 * w, y + 0.26 * h))
    p.drawLine(QPointF(x + 0.38 * w, y + 0.26 * h), QPointF(x + 0.40 * w, y + 0.14 * h))
    p.drawLine(QPointF(x + 0.40 * w, y + 0.14 * h), QPointF(x + 0.60 * w, y + 0.14 * h))
    p.drawLine(QPointF(x + 0.60 * w, y + 0.14 * h), QPointF(x + 0.62 * w, y + 0.26 * h))
    body = QPainterPath()
    body.moveTo(x + 0.24 * w, y + 0.26 * h)
    body.lineTo(x + 0.29 * w, y + 0.88 * h)
    body.lineTo(x + 0.71 * w, y + 0.88 * h)
    body.lineTo(x + 0.76 * w, y + 0.26 * h)
    p.drawPath(body)
    p.setPen(_pen(c, max(1.2, s * 0.8)))
    p.drawLine(QPointF(x + 0.42 * w, y + 0.40 * h), QPointF(x + 0.44 * w, y + 0.74 * h))
    p.drawLine(QPointF(x + 0.58 * w, y + 0.40 * h), QPointF(x + 0.56 * w, y + 0.74 * h))


_DRAWERS = {
    "hamburger": _draw_hamburger,
    "menu": _draw_hamburger,
    "pulse_logo": _draw_pulse_logo,
    "chip": _draw_chip,
    "thermometer": _draw_thermometer,
    "ram": _draw_ram_icon,
    "nvidia": _draw_nvidia_eye,
    "monitor_heart": _draw_monitor_heart,
    "clipboard": _draw_clipboard,
    "gpu_board": _draw_gpu_board,
    "gear": _draw_gear,
    "search": _draw_search,
    "lock": _draw_lock,
    "warning": _draw_warning,
    "exclamation": _draw_exclamation,
    "stop_square": _draw_stop_square,
    "arrow_up": _draw_arrow_up,
    "arrow_down": _draw_arrow_down,
    "minus": _draw_minus,
    "maximize": _draw_maximize,
    "close": _draw_close,
    "check": _draw_check,
    "memory_chip": _draw_memory_chip,
    "swap": _draw_swap,
    "tmp_disk": _draw_tmp_disk,
    "folder": _draw_folder,
    "file": _draw_file,
    "sparkle": _draw_sparkle,
    "ai_chip": _draw_ai_chip,
    "trash": _draw_trash,
}


def draw_named(p: QPainter, rect: QRectF, name: str, color: str | QColor = "#FFFFFF", stroke: float = 2.0) -> None:
    """Draw a named vector icon into ``rect`` with an already-antialiased painter."""
    drawer = _DRAWERS.get(name)
    if drawer is None:
        return
    p.save()
    drawer(p, rect, qc(color), stroke)
    p.restore()


@lru_cache(maxsize=256)
def make_icon(name: str, color: str = "#FFFFFF", size: int = 18, stroke: float = 1.8) -> QIcon:
    """Return a cached QIcon for one of the built-in vector glyphs."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    draw_named(p, QRectF(0, 0, size, size), name, color, stroke)
    p.end()
    return QIcon(pm)


# --------------------------------------------------------------------------- #
#  Themed application icons                                                    #
# --------------------------------------------------------------------------- #
_ICON_DIRS = [
    "/usr/share/icons/Papirus/48x48/apps",
    "/usr/share/icons/Yaru/48x48/apps",
    "/usr/share/icons/hicolor/48x48/apps",
    os.path.expanduser("~/.local/share/icons/hicolor/48x48/apps"),
    "/usr/share/pixmaps",
]

_EXPLICIT_ICONS = {
    "opencode": "/usr/share/icons/hicolor/48x48/apps/opencode.png",
    "opencode-cli": "/usr/share/icons/hicolor/48x48/apps/opencode.png",
}

_ALIASES = {
    "chrome": ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"],
    "google-chrome": ["google-chrome", "chromium"],
    "google-chrome-stable": ["google-chrome", "chromium"],
    "chromium": ["chromium", "chromium-browser"],
    "chromium-browser": ["chromium-browser", "chromium"],
    "code": ["vscode", "code", "code-oss", "visual-studio-code"],
    "vscode": ["vscode", "code"],
    "code-insiders": ["vscode", "code"],
    "blender": ["Blender", "blender"],
    "python": ["python", "python3.11", "python3.10", "python3.9"],
    "python3": ["python", "python3.11", "python3.10", "python3.9"],
    "docker": ["docker-desktop", "docker"],
    "dockerd": ["docker-desktop", "docker"],
    "containerd": ["docker-desktop", "docker"],
    "gnome-shell": ["org.gnome.Shell", "org.gnome.Console", "utilities-terminal"],
    "nautilus": ["org.gnome.Nautilus", "nautilus"],
    "ptyxis": ["org.gnome.Ptyxis", "org.gnome.Console", "utilities-terminal"],
    "org.gnome.nautilus": ["org.gnome.Nautilus", "nautilus"],
    "org.gnome.ptyxis": ["org.gnome.Ptyxis"],
    "firefox": ["firefox"],
    "firefox-esr": ["firefox-esr", "firefox"],
    "xorg": ["xorg", "Xorg"],
    "xwayland": ["xwayland", "Xwayland"],
    "systemd": ["utilities-system-monitor", "preferences-system"],
    "systemd-journald": ["utilities-system-monitor", "preferences-system"],
    "systemd-logind": ["utilities-system-monitor", "preferences-system"],
    "pipewire": ["multimedia-volume-control", "audio-volume-high"],
    "wireplumber": ["multimedia-volume-control", "audio-volume-high"],
    "gnome-control-center": ["org.gnome.Settings", "preferences-system"],
    "gnome-terminal-server": ["org.gnome.Terminal", "utilities-terminal", "org.gnome.Console"],
    "gnome-terminal": ["org.gnome.Terminal", "utilities-terminal", "org.gnome.Console"],
    "bash": ["utilities-terminal", "org.gnome.Console"],
    "zsh": ["utilities-terminal", "org.gnome.Console"],
    "sh": ["utilities-terminal", "org.gnome.Console"],
    "fish": ["utilities-terminal", "org.gnome.Console"],
    "sshd": ["preferences-system-network", "network-server"],
    "networkmanager": ["preferences-system-network", "network-wired"],
    "pulseaudio": ["multimedia-volume-control", "audio-volume-high"],
    "telegram": ["telegram", "telegram-desktop"],
    "telegram-desktop": ["telegram", "telegram-desktop"],
    "discord": ["discord"],
    "slack": ["slack"],
    "spotify": ["spotify"],
    "vlc": ["vlc"],
    "mpv": ["mpv"],
    "gimp": ["gimp"],
    "inkscape": ["inkscape"],
    "obs": ["obs", "com.obsproject.Studio"],
    "steam": ["steam"],
    "thunderbird": ["thunderbird"],
    "libreoffice": ["libreoffice"],
    "soffice": ["libreoffice"],
    "gnome-calculator": ["org.gnome.Calculator", "gnome-calculator"],
    "gnome-text-editor": ["org.gnome.TextEditor", "org.gnome.TextEditor"],
    "java": ["java", "java-openjdk"],
    "node": ["node", "nodejs"],
    "npm": ["npm", "node"],
    "flatpak": ["flatpak"],
    "snapd": ["snap-store", "utilities-system-monitor"],
    "packagekitd": ["system-software-update", "utilities-system-monitor"],
}

_INDEX: dict[str, str] | None = None
_FALLBACK_COLORS = [
    "#3B82F6", "#8B5CF6", "#EC4899", "#F97316", "#EAB308",
    "#22C55E", "#14B8A6", "#06B6D4", "#6366F1", "#EF4444",
]


def _build_index() -> dict[str, str]:
    global _INDEX
    if _INDEX is not None:
        return _INDEX
    index: dict[str, str] = {}
    for d in _ICON_DIRS:
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name.lower())
        except OSError:
            continue
        for entry in entries:
            try:
                if not entry.is_file():
                    continue
            except OSError:
                continue
            base, ext = os.path.splitext(entry.name)
            if ext.lower() not in (".svg", ".png", ".xpm"):
                continue
            index.setdefault(base.lower(), entry.path)
    _INDEX = index
    return index


def _normalise_name(name: str) -> str:
    n = os.path.basename(name.strip()).lower()
    if n.endswith(".exe"):
        n = n[:-4]
    if n.startswith("python") and (n[6:].startswith(".") or n[6:].isdigit() or n == "python"):
        return "python"
    if n.startswith("google-chrome"):
        return "google-chrome"
    return n


def _resolve_icon_file(name: str) -> str | None:
    index = _build_index()
    raw = os.path.basename(name.strip())
    norm = _normalise_name(name)
    if norm in _EXPLICIT_ICONS and os.path.exists(_EXPLICIT_ICONS[norm]):
        return _EXPLICIT_ICONS[norm]
    candidates: list[str] = []
    candidates.append(norm)
    candidates.extend(c.lower() for c in _ALIASES.get(norm, []))
    candidates.append(raw.lower())
    candidates.append(raw.lower().replace(" ", "-"))
    # Common desktop-id variants.
    candidates.append(f"org.gnome.{raw}")
    for cand in candidates:
        path = index.get(cand.lower())
        if path:
            return path
    return None


@lru_cache(maxsize=4)
def _ai_app_icon() -> QIcon:
    """Crisp generated icon for ollama / llama-server rows."""
    icon = QIcon()
    for size in (24, 32, 48, 64):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        r = QRectF(0.5, 0.5, size - 1, size - 1)
        grad = QLinearGradient(r.topLeft(), r.bottomRight())
        grad.setColorAt(0.0, qc("#1E4A4E"))
        grad.setColorAt(1.0, qc("#0F2A30"))
        p.setPen(QPen(qc("#3BB8AE", 0.75), max(1.0, size * 0.04)))
        p.setBrush(QBrush(grad))
        p.drawRoundedRect(r, size * 0.27, size * 0.27)
        p.setFont(font(size * 0.42, 700))
        p.setPen(qc("#8FF0E4"))
        p.drawText(r, int(Qt.AlignmentFlag.AlignCenter), "AI")
        p.end()
        icon.addPixmap(pm)
    return icon


@lru_cache(maxsize=512)
def _fallback_icon(name: str) -> QIcon:
    icon = QIcon()
    letter = (name.strip()[:1] or "?").upper()
    base = _FALLBACK_COLORS[sum(ord(ch) for ch in name.lower()) % len(_FALLBACK_COLORS)]
    for size in (24, 32, 48, 64):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(0.5, 0.5, size - 1, size - 1)
        grad = QLinearGradient(r.topLeft(), r.bottomRight())
        grad.setColorAt(0.0, qc(base).lighter(118))
        grad.setColorAt(1.0, qc(base).darker(128))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawRoundedRect(r, size * 0.27, size * 0.27)
        f = font(size * 0.52, 700)
        p.setFont(f)
        p.setPen(qc("#FFFFFF", 0.95))
        p.drawText(r, int(Qt.AlignmentFlag.AlignCenter), letter)
        p.end()
        icon.addPixmap(pm)
    return icon


@lru_cache(maxsize=512)
def app_icon(name: str) -> QIcon:
    """Return a themed icon for a process name, or a clean generated monogram."""
    lower = (name or "").strip().lower()
    if lower in ("ollama", "llama-server") or lower.startswith("llama-server"):
        return _ai_app_icon()
    path = _resolve_icon_file(name or "")
    if path:
        icon = QIcon(path)
        if not icon.isNull():
            return icon
    return _fallback_icon(name or "?")


def app_pixmap(name: str, size: int = 24) -> QPixmap:
    """Return a crisp 24px (or custom) pixmap of an application's icon."""
    return app_icon(name).pixmap(size, size)
