"""Custom-painted telemetry cards: CPU, Memory & Swap, NVIDIA GPU Engine."""

from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PyQt6.QtWidgets import QSizePolicy, QWidget

from .icons import app_pixmap, draw_named
from .telemetry import GpuInfo, Sample
from .theme import (
    CARD,
    CARD_BORDER,
    ENERGY_RAMP,
    MUTED,
    TEXT,
    TEXT_SOFT,
    TRACK,
    TRACK_DARK,
    font,
    mix,
    qc,
    ramp,
)

# Colour progressions for the segmented memory meter (positional across blocks).
MEM_RAMP: list[tuple[float, str]] = [
    (0.00, "#34D399"),
    (0.16, "#4ADE80"),
    (0.32, "#A3E635"),
    (0.45, "#FDE047"),
    (0.56, "#F5A623"),
    (0.76, "#F59E0B"),
    (1.00, "#F6AD55"),
]

# GPU speedometer progression along the 240 degree arc.
GPU_T_RAMP: list[tuple[float, str]] = [
    (0.00, "#34D399"),
    (0.15, "#4ADE80"),
    (0.30, "#A3E635"),
    (0.45, "#FDE047"),
    (0.60, "#FACC15"),
    (0.75, "#F59E0B"),
    (0.88, "#F97316"),
    (1.00, "#EF4444"),
]

ARC_START = 210.0
ARC_SPAN = -240.0


# --------------------------------------------------------------------------- #
#  Painting helpers                                                            #
# --------------------------------------------------------------------------- #
def _begin_paint(widget: QWidget) -> QPainter:
    p = QPainter(widget)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    return p


def _card_background(p: QPainter, w: float, h: float, radius: float = 10.0) -> None:
    p.setPen(QPen(qc(CARD_BORDER), 1.0))
    p.setBrush(qc(CARD))
    p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), radius, radius)


def _draw_temp_pill(p: QPainter, card_w: float, temp: float | None, text_override: str | None = None) -> None:
    pill_w, pill_h = 82.0, 31.0
    x = card_w - 22.0 - pill_w
    y = 18.0
    r = QRectF(x, y, pill_w, pill_h)
    p.setPen(QPen(qc("#2C3946"), 1.0))
    p.setBrush(qc("#1E2731"))
    p.drawRoundedRect(r, 8.0, 8.0)
    draw_named(p, QRectF(x + 12.0, y + 8.0, 15.0, 15.0), "thermometer", "#B7C3D0", 1.5)
    label = text_override if text_override is not None else (f"{round(temp)}°C" if temp is not None else "--°C")
    p.setFont(font(14.5, 550, tabular=True))
    p.setPen(qc("#DCE5EE"))
    p.drawText(
        QRectF(x + 32.0, y, pill_w - 38.0, pill_h),
        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
        label,
    )


def _polar(cx: float, cy: float, radius: float, angle_deg: float) -> QPointF:
    theta = math.radians(angle_deg)
    return QPointF(cx + radius * math.cos(theta), cy - radius * math.sin(theta))


def _draw_gradient_arc(
    p: QPainter,
    cx: float,
    cy: float,
    radius: float,
    start_deg: float,
    span_deg: float,
    width: float,
    color_at,
    steps: int = 160,
) -> None:
    """Draw a thick, rounded-cap arc whose colour varies smoothly along it."""
    arc_rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
    pen = QPen()
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    p.setBrush(Qt.BrushStyle.NoBrush)
    step_deg = span_deg / steps
    for i in range(steps):
        t = (i + 0.5) / steps
        pen.setColor(color_at(t))
        p.setPen(pen)
        # Small overlap hides antialiasing seams between adjacent slices.
        p.drawArc(arc_rect, int(round((start_deg + span_deg * i / steps) * 16)), int(round(step_deg * 1.08 * 16)))
    # Round caps at both ends.
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color_at(1.0))
    p.drawEllipse(_polar(cx, cy, radius, start_deg + span_deg), width / 2.0, width / 2.0)
    p.setBrush(color_at(0.0))
    p.drawEllipse(_polar(cx, cy, radius, start_deg), width / 2.0, width / 2.0)


def _smooth_path(points: list[QPointF]) -> QPainterPath:
    path = QPainterPath()
    if not points:
        return path
    path.moveTo(points[0])
    n = len(points)
    for i in range(n - 1):
        p0 = points[i - 1] if i > 0 else points[i]
        p1 = points[i]
        p2 = points[i + 1]
        p3 = points[i + 2] if i + 2 < n else p2
        c1 = QPointF(p1.x() + (p2.x() - p0.x()) / 6.0, p1.y() + (p2.y() - p0.y()) / 6.0)
        c2 = QPointF(p2.x() - (p3.x() - p1.x()) / 6.0, p2.y() - (p3.y() - p1.y()) / 6.0)
        path.cubicTo(c1, c2, p2)
    return path


# --------------------------------------------------------------------------- #
#  CPU card                                                                    #
# --------------------------------------------------------------------------- #
class CpuCard(QWidget):
    """Header + 240° utilisation gauge + sparkline + per-core block meters."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._sample: Sample | None = None
        self.setFixedHeight(306)
        self.setMinimumWidth(320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_sample(self, sample: Sample) -> None:
        self._sample = sample
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        w, h = float(self.width()), float(self.height())
        p = _begin_paint(self)
        _card_background(p, w, h)

        sample = self._sample
        cpu_pct = sample.cpu_percent if sample else 0.0
        cores = list(sample.cpu_cores) if sample else []
        temp = sample.cpu_temp if sample else None
        history = list(sample.cpu_history) if sample else []

        # ---------------- Header ----------------
        draw_named(p, QRectF(22, 17, 31, 31), "chip", "#AAB6C4", 2.2)
        p.setFont(font(22.5, 600))
        p.setPen(qc(TEXT))
        p.drawText(
            QRectF(65, 15, 160, 35),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            "CPU",
        )
        _draw_temp_pill(p, w, temp)

        # ---------------- Arc gauge ----------------
        cx = w / 2.0
        cy = 132.0
        radius = 73.0
        thickness = 10.0
        arc_rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)

        track_pen = QPen(qc(TRACK), thickness)
        track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(track_pen)
        p.drawArc(arc_rect, int(ARC_START * 16), int(ARC_SPAN * 16))

        pct = max(0.0, min(100.0, cpu_pct))
        span = ARC_SPAN * pct / 100.0
        if abs(span) > 0.1:
            grad = QLinearGradient(cx - radius, cy + radius * 0.55, cx + radius * 0.25, cy - radius)
            grad.setColorAt(0.0, qc("#2DD4A0"))
            grad.setColorAt(0.45, qc("#34D399"))
            grad.setColorAt(0.8, qc("#4FD1C5"))
            grad.setColorAt(1.0, qc("#67E8F9"))
            fill_pen = QPen(QBrush(grad), thickness)
            fill_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(fill_pen)
            p.drawArc(arc_rect, int(ARC_START * 16), int(span * 16))

        p.setPen(qc("#F4F8FB"))
        p.setFont(font(34.0, 650, tabular=True))
        p.drawText(QRectF(cx - 90, cy - 30, 180, 46), int(Qt.AlignmentFlag.AlignCenter), f"{round(pct)}%")

        # ---------------- Sparkline ----------------
        spark = QRectF(24.0, 180.0, w - 48.0, 28.0)
        if not history:
            history = [max(0.0, cpu_pct)]
        h_min, h_max = min(history), max(history)
        rng = h_max - h_min
        if rng >= 3.0 and h_max >= 6.0:
            # Scale to the live band (with breathing room) so the waveform
            # always reads clearly, no matter how idle the machine is.
            y_lo = max(0.0, h_min - rng * 0.30)
            y_hi = h_max + rng * 0.15
        else:
            y_lo = 0.0
            y_hi = max(10.0, h_max * 1.12, cpu_pct * 1.05)
        span_y = max(0.001, y_hi - y_lo)
        pts: list[QPointF] = []
        count = len(history)
        for i, value in enumerate(history):
            x = spark.left() + spark.width() * (i / max(1, count - 1))
            norm = max(0.0, min(1.0, (value - y_lo) / span_y))
            y = spark.bottom() - norm * spark.height()
            pts.append(QPointF(x, y))
        if len(pts) == 1:
            pts.append(QPointF(spark.right(), pts[0].y()))
        spark_path = _smooth_path(pts)
        line_grad = QLinearGradient(spark.left(), 0.0, spark.right(), 0.0)
        line_grad.setColorAt(0.0, qc("#34D399"))
        line_grad.setColorAt(0.42, qc("#7DE36F"))
        line_grad.setColorAt(0.68, qc("#C9E24A"))
        line_grad.setColorAt(0.86, qc("#F2C14E"))
        line_grad.setColorAt(1.0, qc("#F6AD55"))
        p.save()
        p.setClipRect(spark.adjusted(-2, -4, 2, 4))
        spark_pen = QPen(QBrush(line_grad), 2.3)
        spark_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        spark_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(spark_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(spark_path)
        p.restore()

        # ---------------- Per-core block meters ----------------
        area_x = 24.0
        area_w = w - 48.0
        blocks_top = 219.0
        blocks_h = 53.0
        n = max(1, len(cores))
        gap = max(2.6, min(5.0, area_w * 0.0125 if n <= 16 else area_w * 0.006))
        col_w = (area_w - gap * (n - 1)) / n
        segments = 8
        seg_gap = 1.6 if col_w > 12 else 1.1
        seg_h = (blocks_h - seg_gap * (segments - 1)) / segments
        label_font = font(10.0 if n <= 16 else 8.0 if n <= 24 else 6.5, 500, tabular=True)
        p.setFont(label_font)
        for i in range(n):
            x = area_x + i * (col_w + gap)
            util = max(0.0, min(100.0, cores[i] if i < len(cores) else 0.0))
            lit = int(round(util / 100.0 * segments))
            lit = max(0, min(segments, lit))
            for j in range(segments):
                y = blocks_top + (segments - 1 - j) * (seg_h + seg_gap)
                t = j / (segments - 1)
                vivid = ramp(ENERGY_RAMP, t)
                if j < lit:
                    color = vivid
                else:
                    color = mix("#1F282B", vivid, 0.34)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(color)
                p.drawRoundedRect(QRectF(x, y, col_w, seg_h), 1.6, 1.6)
            p.setPen(qc("#8593A2"))
            p.drawText(
                QRectF(x - 4, blocks_top + blocks_h + 4, col_w + 8, 14),
                int(Qt.AlignmentFlag.AlignCenter),
                str(i + 1),
            )
        p.end()


# --------------------------------------------------------------------------- #
#  Memory & Swap card                                                          #
# --------------------------------------------------------------------------- #
class MemoryCard(QWidget):
    """RAM segmented meter, availability readout and swap progress bar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._sample: Sample | None = None
        self.setFixedHeight(306)
        self.setMinimumWidth(330)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_sample(self, sample: Sample) -> None:
        self._sample = sample
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        w, h = float(self.width()), float(self.height())
        p = _begin_paint(self)
        _card_background(p, w, h)

        s = self._sample
        if s is not None:
            used_gb, total_gb, avail_gb = s.mem_used_gb, s.mem_total_gb, s.mem_available_gb
            mem_pct = s.mem_percent
            swap_used, swap_total, swap_pct = s.swap_used_gb, s.swap_total_gb, s.swap_percent
        else:
            used_gb = total_gb = avail_gb = mem_pct = swap_used = swap_total = swap_pct = 0.0

        pad = 22.0
        content_w = w - pad * 2.0

        # ---------------- Header ----------------
        draw_named(p, QRectF(22, 17, 31, 31), "ram", "#AAB6C4", 2.1)
        p.setFont(font(20.5, 600))
        p.setPen(qc(TEXT))
        p.drawText(
            QRectF(62, 15, w - 84, 36),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            "Memory & Swap",
        )

        # ---------------- RAM row ----------------
        ram_y = 104.0
        p.setFont(font(16.0, 600))
        p.setPen(qc(TEXT))
        p.drawText(
            QRectF(pad, ram_y - 13, 100, 26),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            "RAM",
        )
        p.setFont(font(14.5, 500, tabular=True))
        p.setPen(qc("#9BA9B9"))
        p.drawText(
            QRectF(pad + 100, ram_y - 13, content_w - 100, 26),
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            f"{used_gb:.1f} / {total_gb:.1f} GB ({round(mem_pct)}%)",
        )

        # ---------------- 16-block meter ----------------
        blocks = 16
        gap = 3.0
        block_w = (content_w - gap * (blocks - 1)) / blocks
        meter_y = 123.0
        meter_h = 27.0
        pct = max(0.0, min(100.0, mem_pct))
        lit = int(round(pct / 100.0 * blocks))
        lit = max(0, min(blocks, lit))
        for i in range(blocks):
            x = pad + i * (block_w + gap)
            if i < lit:
                color = ramp(MEM_RAMP, i / (blocks - 1))
            else:
                color = qc(TRACK_DARK)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(QRectF(x, meter_y, block_w, meter_h), 3.5, 3.5)

        # ---------------- Available row ----------------
        avail_y = 172.0
        label_font = font(15.0, 550)
        value_font = font(15.0, 500, tabular=True)
        p.setFont(label_font)
        p.setPen(qc(TEXT_SOFT))
        avail_text = f"Available {avail_gb:.1f} GB"
        p.drawText(
            QRectF(pad, avail_y - 12, content_w, 24),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            avail_text,
        )

        # ---------------- Divider ----------------
        p.setPen(QPen(qc(CARD_BORDER), 1.0))
        p.drawLine(QPointF(pad, 207.5), QPointF(w - pad, 207.5))

        # ---------------- Swap row ----------------
        swap_y = 233.0
        p.setFont(font(16.0, 600))
        p.setPen(qc(TEXT))
        p.drawText(
            QRectF(pad, swap_y - 13, 100, 26),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            "Swap",
        )
        p.setFont(font(14.5, 500, tabular=True))
        p.setPen(qc("#9BA9B9"))
        p.drawText(
            QRectF(pad + 100, swap_y - 13, content_w - 100, 26),
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            f"{swap_used:.1f} / {swap_total:.1f} GB",
        )

        # ---------------- Swap bar ----------------
        bar_y, bar_h = 253.0, 11.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(TRACK))
        p.drawRoundedRect(QRectF(pad, bar_y, content_w, bar_h), bar_h / 2.0, bar_h / 2.0)
        spct = max(0.0, min(100.0, swap_pct))
        if spct > 0.2 and content_w > 12:
            fill_w = max(bar_h, content_w * spct / 100.0)
            fill_w = min(content_w, fill_w)
            sgrad = QLinearGradient(pad, 0.0, pad + fill_w, 0.0)
            sgrad.setColorAt(0.0, qc("#99A5B3"))
            sgrad.setColorAt(1.0, qc("#7F8C9B"))
            p.setBrush(QBrush(sgrad))
            p.drawRoundedRect(QRectF(pad, bar_y, fill_w, bar_h), bar_h / 2.0, bar_h / 2.0)

        p.end()


# --------------------------------------------------------------------------- #
#  NVIDIA GPU card                                                             #
# --------------------------------------------------------------------------- #
class GpuCard(QWidget):
    """Speedometer gauge, VRAM meter and compute-process list."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._sample: Sample | None = None
        self.setFixedHeight(306)
        self.setMinimumWidth(340)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_sample(self, sample: Sample) -> None:
        self._sample = sample
        self.update()

    @property
    def gpu(self) -> GpuInfo | None:
        return self._sample.gpu if self._sample is not None else None

    def paintEvent(self, event) -> None:  # noqa: N802
        w, h = float(self.width()), float(self.height())
        p = _begin_paint(self)
        _card_background(p, w, h)

        s = self._sample
        gpu: GpuInfo | None = s.gpu if s is not None else None
        available = bool(gpu and gpu.available)
        pad = 22.0
        content_w = w - pad * 2.0

        # ---------------- Header ----------------
        draw_named(p, QRectF(20, 16, 32, 32), "nvidia", "#76B900", 2.0)
        p.setFont(font(20.5, 600))
        p.setPen(qc(TEXT))
        p.drawText(
            QRectF(60, 15, w - 178, 36),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            "NVIDIA GPU Engine",
        )
        _draw_temp_pill(p, w, gpu.temp_c if available else None)

        # ---------------- Speedometer arc ----------------
        cx = w / 2.0
        cy = 130.0
        radius = 72.0
        thickness = 8.5
        arc_rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)

        track_pen = QPen(qc(TRACK), thickness)
        track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(track_pen)
        p.drawArc(arc_rect, int(ARC_START * 16), int(ARC_SPAN * 16))

        util = max(0.0, min(100.0, gpu.util_percent)) if available else 0.0

        # Tick marks inside the arc.
        tick_count = 32
        for i in range(tick_count + 1):
            t = i / tick_count
            angle = ARC_START + ARC_SPAN * t
            major = i % 4 == 0
            inner = radius - 10.0
            outer = radius - (16.8 if major else 14.2)
            tc = ramp(GPU_T_RAMP, t)
            tc.setAlphaF(0.82 if major else 0.50)
            tick_pen = QPen(tc, 1.7 if major else 1.3)
            tick_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(tick_pen)
            p.drawLine(_polar(cx, cy, inner, angle), _polar(cx, cy, outer, angle))

        util_frac = util / 100.0
        if available and util_frac > 0.004:
            span = ARC_SPAN * util_frac
            _draw_gradient_arc(
                p, cx, cy, radius, ARC_START, span, thickness,
                lambda t: ramp(GPU_T_RAMP, min(1.0, util_frac * t)),
            )

        # Needle (painted beneath the centre percentage so text stays crisp).
        if available:
            needle_angle = ARC_START + ARC_SPAN * util_frac
            start_pt = _polar(cx, cy, 25.0, needle_angle)
            end_pt = _polar(cx, cy, radius - 11.0, needle_angle)
            ngrad = QLinearGradient(start_pt, end_pt)
            ngrad.setColorAt(0.0, qc("#FFE9C7", 0.55))
            ngrad.setColorAt(0.55, qc("#FCD34D"))
            ngrad.setColorAt(1.0, qc("#F59E0B"))
            # soft glow
            p.setPen(QPen(qc("#FBBF24", 0.18), 8.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(start_pt, end_pt)
            p.setPen(QPen(QBrush(ngrad), 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(start_pt, end_pt)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc("#FDE68A"))
            p.drawEllipse(end_pt, 3.1, 3.1)
            p.setBrush(qc("#FCD34D"))
            p.drawEllipse(start_pt, 2.0, 2.0)

        # Centre percentage (painted above the needle so it stays legible).
        p.setPen(qc("#F4F8FB"))
        p.setFont(font(32.5, 650, tabular=True))
        p.drawText(QRectF(cx - 90, cy - 29, 180, 46), int(Qt.AlignmentFlag.AlignCenter), f"{round(util)}%")

        # ---------------- VRAM readout ----------------
        vram_y = 188.0
        mem_used = gpu.mem_used_mib if available else 0.0
        mem_total = gpu.mem_total_mib if available else 0.0
        p.setFont(font(16.0, 600))
        p.setPen(qc(TEXT))
        p.drawText(
            QRectF(pad, vram_y - 12, 90, 24),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            "VRAM",
        )
        p.setFont(font(14.5, 500, tabular=True))
        p.setPen(qc("#9BA9B9"))
        right_label = f"{round(mem_used)} / {round(mem_total)} MiB" if available else "-- / -- MiB"
        p.drawText(
            QRectF(pad + 90, vram_y - 12, content_w - 90, 24),
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            right_label,
        )

        # Thin segmented VRAM bar.
        bar_y, bar_h = 201.0, 7.0
        segs = 44
        seg_gap = 1.5
        seg_w = (content_w - seg_gap * (segs - 1)) / segs
        vram_pct = (mem_used / mem_total * 100.0) if mem_total > 0 else 0.0
        vram_pct = max(0.0, min(100.0, vram_pct))
        lit = int(round(vram_pct / 100.0 * segs))
        if vram_pct > 0.02 and lit == 0:
            lit = 1
        for i in range(segs):
            x = pad + i * (seg_w + seg_gap)
            if i < lit:
                color = ramp([(0.0, "#34D399"), (0.45, "#4ADE80"), (0.8, "#84E36B"), (1.0, "#A3E635")], i / max(1, segs - 1))
            else:
                color = qc(TRACK)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(QRectF(x, bar_y, seg_w, bar_h), 2.0, 2.0)

        # ---------------- Compute process rows ----------------
        rows_top = 221.0
        row_w = content_w
        apps = list(gpu.apps) if available else []
        if not available:
            self._draw_empty_row(p, pad, rows_top, row_w, "GPU telemetry unavailable")
        elif not apps:
            self._draw_empty_row(p, pad, rows_top, row_w, "No active compute processes")
        else:
            shown = apps[:3]
            n = len(shown)
            row_h = 30.0 if n <= 2 else 22.0
            row_gap = 6.0 if n <= 2 else 4.0
            max_mem = max(a.used_mib for a in shown) or 1.0
            for idx, app in enumerate(shown):
                y = rows_top + idx * (row_h + row_gap)
                row_rect = QRectF(pad, y, row_w, row_h)
                clip = QPainterPath()
                clip.addRoundedRect(row_rect, 6.0, 6.0)
                p.save()
                p.setClipPath(clip)
                # Base
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(qc("#16242B"))
                p.drawRect(row_rect)
                # Relative fill bar (caps at 82% so right-hand value stays legible)
                frac = max(0.0, min(1.0, app.used_mib / max_mem)) * 0.82
                fill_w = row_w * frac
                if fill_w > 1.0:
                    fg = QLinearGradient(pad, 0.0, pad + max(fill_w, 1.0), 0.0)
                    fg.setColorAt(0.0, qc("#1C5847"))
                    fg.setColorAt(1.0, qc("#2C7C5F"))
                    p.setBrush(QBrush(fg))
                    p.drawRect(QRectF(pad, y, fill_w, row_h))
                p.restore()
                p.setPen(QPen(qc("#4FD1C5", 0.07), 1.0))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(row_rect.adjusted(0.5, 0.5, -0.5, -0.5), 6.0, 6.0)

                icon_sz = 18 if row_h >= 28 else 15
                icon_y = y + (row_h - icon_sz) / 2.0
                pm = app_pixmap(app.name, 32)
                p.drawPixmap(QRectF(pad + 10.0, icon_y, icon_sz, icon_sz), pm, QRectF(pm.rect()))
                name_font = font(14.0 if row_h >= 28 else 12.5, 500)
                p.setFont(name_font)
                p.setPen(qc(TEXT))
                mem_font = font(13.5 if row_h >= 28 else 12.0, 500, tabular=True)
                fm_mem = QFontMetrics(mem_font)
                mem_text = f"{round(app.used_mib)} MiB"
                mem_w = fm_mem.horizontalAdvance(mem_text)
                name_x = pad + 36.0
                name_w = row_w - 36.0 - mem_w - 26.0
                p.drawText(
                    QRectF(name_x, y, max(10.0, name_w), row_h),
                    int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                    fm_mem.elidedText(app.name, Qt.TextElideMode.ElideRight, int(max(10.0, name_w))),
                )
                p.setFont(mem_font)
                p.setPen(qc("#C1CCD8"))
                p.drawText(
                    QRectF(pad + row_w - mem_w - 10.0, y, mem_w + 2.0, row_h),
                    int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                    mem_text,
                )
            if len(apps) > 3:
                p.setFont(font(10.5, 500))
                p.setPen(qc(MUTED))
                p.drawText(
                    QRectF(pad, h - 13, content_w, 12),
                    int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                    f"+{len(apps) - 3} more",
                )
        p.end()

    @staticmethod
    def _draw_empty_row(p: QPainter, x: float, y: float, w: float, text: str) -> None:
        r = QRectF(x, y, w, 30.0)
        p.setPen(QPen(qc("#26323D"), 1.0))
        p.setBrush(qc("#131D25"))
        p.drawRoundedRect(r, 6.0, 6.0)
        draw_named(p, QRectF(x + 10.0, y + 7.0, 16.0, 16.0), "gpu_board", "#647486", 1.5)
        p.setFont(font(13.0, 500))
        p.setPen(qc("#7F8E9E"))
        p.drawText(
            QRectF(x + 34.0, y, w - 44.0, 30.0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            text,
        )
