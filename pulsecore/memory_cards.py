"""Top row of the Memory tab: System RAM, Swap Control and /tmp RAM Disk cards."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

from .icons import draw_named
from .memory import fmt_size, swap_flush_safe
from .telemetry import Sample
from .theme import CARD, CARD_BORDER, MUTED, TEXT, TEXT_SOFT, TRACK_DARK, font, qc, ramp
from .widgets import PillButton

GIB = 1024 ** 3

PAD = 22.0
BLOCKS = 20
BLOCK_GAP = 3.0
BAR_Y = 102.0
BAR_H = 26.0
READOUT_RECT = (PAD, 70.0, 24.0)  # x, y, height
ICON_RECT = (20.0, 15.0, 32.0, 32.0)
TITLE_RECT = (62.0, 13.0, 36.0)  # x, y, height
BOX_Y, BOX_H, BOX_GAP = 150.0, 74.0, 8.0
BUTTON_H, BUTTON_BOTTOM = 46.0, 20.0
CARD_HEIGHT = 248

READOUT_COLOR = "#9BA9B9"
RAM_RAMP: list[tuple[float, str]] = [
    (0.00, "#34D399"),
    (0.16, "#4ADE80"),
    (0.32, "#A3E635"),
    (0.45, "#FDE047"),
    (0.56, "#F5A623"),
    (0.76, "#F59E0B"),
    (1.00, "#F6AD55"),
]
SWAP_RAMP: list[tuple[float, str]] = [
    (0.00, "#F6AD55"),
    (0.50, "#F59E0B"),
    (1.00, "#FBBF24"),
]
TMP_RAMP: list[tuple[float, str]] = [
    (0.00, "#F59E0B"),
    (0.22, "#FDE047"),
    (0.46, "#34D399"),
    (0.72, "#2DD4BF"),
    (1.00, "#22D3EE"),
]


# --------------------------------------------------------------------------- #
#  Shared painting helpers                                                     #
# --------------------------------------------------------------------------- #
def _begin_paint(widget: QWidget) -> QPainter:
    p = QPainter(widget)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    return p


def _card_background(p: QPainter, w: float, h: float) -> None:
    p.setPen(QPen(qc(CARD_BORDER), 1.0))
    p.setBrush(qc(CARD))
    p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 10.0, 10.0)


def _draw_header(p: QPainter, w: float, icon: str, title: str, icon_color: str = "#AAB6C4", stroke: float = 2.1) -> None:
    ix, iy, iw, ih = ICON_RECT
    draw_named(p, QRectF(ix, iy, iw, ih), icon, icon_color, stroke)
    tx, ty, th = TITLE_RECT
    p.setFont(font(20.5, 600))
    p.setPen(qc(TEXT))
    p.drawText(
        QRectF(tx, ty, max(40.0, w - tx - PAD), th),
        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
        title,
    )


def _draw_readout(p: QPainter, w: float, text: str) -> None:
    x, y, height = READOUT_RECT
    p.setFont(font(14.5, 500, tabular=True))
    p.setPen(qc(READOUT_COLOR))
    p.drawText(
        QRectF(x, y, w - x - PAD, height),
        int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
        text,
    )


def _draw_segmented_bar(
    p: QPainter,
    w: float,
    percent: float,
    ramp_stops: list[tuple[float, str]],
    empty_color: str,
) -> None:
    content_w = w - PAD * 2.0
    block_w = (content_w - BLOCK_GAP * (BLOCKS - 1)) / BLOCKS
    pct = max(0.0, min(100.0, percent))
    lit = int(round(pct / 100.0 * BLOCKS))
    if pct > 0.2 and lit == 0:
        lit = 1
    lit = max(0, min(BLOCKS, lit))
    empty = qc(empty_color)
    for i in range(BLOCKS):
        x = PAD + i * (block_w + BLOCK_GAP)
        color = ramp(ramp_stops, i / (BLOCKS - 1)) if i < lit else empty
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(x, BAR_Y, block_w, BAR_H), 4.0, 4.0)


def _draw_safety_row(p: QPainter, w: float, state: str) -> None:
    """``state`` is one of ``pending``, ``safe`` or ``unsafe``."""
    cy = 151.0
    if state == "safe":
        accent, text = "#4ADE80", "Safe • >512 MB buffer"
    elif state == "unsafe":
        accent, text = "#F6AD55", "Unsafe • <512 MB buffer"
    else:
        accent, text = "#8E9BAB", "Checking swap buffer…"
    cx = PAD + 8.5
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(qc(accent, 0.18))
    p.drawEllipse(QRectF(cx - 8.5, cy - 8.5, 17.0, 17.0))
    if state == "unsafe":
        draw_named(p, QRectF(cx - 5.5, cy - 5.5, 11.0, 11.0), "warning", accent, 1.5)
    else:
        draw_named(p, QRectF(cx - 5.5, cy - 5.5, 11.0, 11.0), "check", accent, 1.9)
    p.setFont(font(14.0, 500))
    p.setPen(qc(accent))
    p.drawText(
        QRectF(PAD + 24.0, cy - 13.0, max(40.0, w - PAD * 2.0 - 24.0), 26.0),
        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
        text,
    )


# --------------------------------------------------------------------------- #
#  System RAM                                                                  #
# --------------------------------------------------------------------------- #
class SystemRamCard(QWidget):
    """Segmented RAM meter with Active / Cached / Buffers / Free breakdown."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._sample: Sample | None = None
        self.setFixedHeight(CARD_HEIGHT)
        self.setMinimumWidth(300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_sample(self, sample: Sample) -> None:
        self._sample = sample
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        w, h = float(self.width()), float(self.height())
        p = _begin_paint(self)
        _card_background(p, w, h)
        _draw_header(p, w, "ram", "System RAM")

        s = self._sample
        if s is not None:
            _draw_readout(p, w, f"{s.mem_used_gb:.1f} / {s.mem_total_gb:.1f} GB ({round(s.mem_percent)}%)")
            _draw_segmented_bar(p, w, s.mem_percent, RAM_RAMP, TRACK_DARK)
            boxes = [
                ("Active", s.mem_active_gb),
                ("Cached", s.mem_cached_gb),
                ("Buffers", s.mem_buffers_gb),
                ("Free", s.mem_free_gb),
            ]
        else:
            _draw_readout(p, w, "-- / -- GB (--%)")
            _draw_segmented_bar(p, w, 0.0, RAM_RAMP, TRACK_DARK)
            boxes = [("Active", None), ("Cached", None), ("Buffers", None), ("Free", None)]

        content_w = w - PAD * 2.0
        box_w = (content_w - BOX_GAP * 3.0) / 4.0
        for i, (label, value) in enumerate(boxes):
            x = PAD + i * (box_w + BOX_GAP)
            rect = QRectF(x, BOX_Y, box_w, BOX_H)
            p.setPen(QPen(qc("#222D38"), 1.0))
            p.setBrush(qc("#10171D"))
            p.drawRoundedRect(rect, 8.0, 8.0)

            p.setFont(font(12.5, 500))
            p.setPen(qc("#8E9BAB"))
            p.drawText(
                QRectF(x + 11.0, BOX_Y + 11.0, box_w - 18.0, 18.0),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                label,
            )
            p.setFont(font(16.5, 600, tabular=True))
            p.setPen(qc(TEXT))
            value_text = f"{value:.1f} GB" if value is not None else "—"
            p.drawText(
                QRectF(x + 11.0, BOX_Y + 35.0, box_w - 18.0, 28.0),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                value_text,
            )
        p.end()


# --------------------------------------------------------------------------- #
#  Swap Control                                                                #
# --------------------------------------------------------------------------- #
class SwapControlCard(QWidget):
    """Swap meter, live safety check and the privileged ``Flush Swap`` button."""

    flush_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._sample: Sample | None = None
        self._busy = False
        self.setFixedHeight(CARD_HEIGHT)
        self.setMinimumWidth(300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self.button = PillButton(
            "Flush Swap", "teal", "swap", height=int(BUTTON_H), font_px=15.0, weight=600,
            padding=18, icon_size=17, radius=10, parent=self,
        )
        self.button.setEnabled(False)
        self.button.clicked.connect(self.flush_requested.emit)

    # ------------------------------------------------------------------ API
    def set_sample(self, sample: Sample) -> None:
        self._sample = sample
        self._sync_button()
        self.update()

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.button.setText("Flushing…" if busy else "Flush Swap")
        self._sync_button()
        self.update()

    def is_safe(self) -> bool:
        s = self._sample
        return bool(s is not None and swap_flush_safe(s.mem_available_bytes, s.swap_used_bytes))

    # ------------------------------------------------------------- internals
    def _sync_button(self) -> None:
        self.button.setEnabled(self.is_safe() and not self._busy)
        if self.is_safe() or self._sample is None:
            self.button.setToolTip("Runs: pkexec sh -c \"swapoff -a && swapon -a\"")
        else:
            self.button.setToolTip("Blocked: at least 512 MB of RAM must remain free after covering used swap")

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        bw = max(1, int(round(self.width() - PAD * 2.0)))
        self.button.setGeometry(int(PAD), int(round(self.height() - BUTTON_BOTTOM - BUTTON_H)), bw, int(BUTTON_H))

    def paintEvent(self, event) -> None:  # noqa: N802
        w, h = float(self.width()), float(self.height())
        p = _begin_paint(self)
        _card_background(p, w, h)
        _draw_header(p, w, "swap", "Swap Control")

        s = self._sample
        if s is not None:
            if s.swap_total_bytes > 0:
                _draw_readout(p, w, f"{s.swap_used_gb:.1f} / {s.swap_total_gb:.1f} GB ({round(s.swap_percent)}%)")
            else:
                _draw_readout(p, w, "No swap configured")
            _draw_segmented_bar(p, w, s.swap_percent, SWAP_RAMP, "#262A22")
            state = "safe" if swap_flush_safe(s.mem_available_bytes, s.swap_used_bytes) else "unsafe"
        else:
            _draw_readout(p, w, "-- / -- GB (--%)")
            _draw_segmented_bar(p, w, 0.0, SWAP_RAMP, "#262A22")
            state = "pending"
        _draw_safety_row(p, w, state)
        p.end()


# --------------------------------------------------------------------------- #
#  /tmp RAM Disk                                                               #
# --------------------------------------------------------------------------- #
class TmpDiskCard(QWidget):
    """``/tmp`` usage meter, reclaimable estimate and the ``Clean /tmp`` button."""

    clean_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._sample: Sample | None = None
        self._reclaim_bytes: int | None = None
        self._scanning = False
        self._busy = False
        self.setFixedHeight(CARD_HEIGHT)
        self.setMinimumWidth(300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self.button = PillButton(
            "Clean /tmp", "amber_soft", "trash", height=int(BUTTON_H), font_px=15.0, weight=600,
            padding=18, icon_size=16, radius=10, parent=self,
        )
        self.button.clicked.connect(self.clean_requested.emit)

    # ------------------------------------------------------------------ API
    def set_sample(self, sample: Sample) -> None:
        self._sample = sample
        self.update()

    def set_reclaimable(self, size_bytes: int | None) -> None:
        self._reclaim_bytes = size_bytes
        self.update()

    def set_scanning(self, scanning: bool) -> None:
        # Keep the previous estimate visible during periodic rescans; the
        # "Scanning /tmp…" state only shows while no estimate exists yet.
        self._scanning = scanning
        self.update()

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.button.setText("Cleaning…" if busy else "Clean /tmp")
        self.button.setEnabled(not busy)
        self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        bw = max(1, int(round(self.width() - PAD * 2.0)))
        self.button.setGeometry(int(PAD), int(round(self.height() - BUTTON_BOTTOM - BUTTON_H)), bw, int(BUTTON_H))

    def paintEvent(self, event) -> None:  # noqa: N802
        w, h = float(self.width()), float(self.height())
        p = _begin_paint(self)
        _card_background(p, w, h)
        _draw_header(p, w, "tmp_disk", "/tmp RAM Disk")

        s = self._sample
        if s is not None and s.tmp_total_bytes > 0:
            used_gb = s.tmp_used_bytes / GIB
            total_gb = s.tmp_total_bytes / GIB
            kind = s.tmp_fstype or "disk"
            _draw_readout(p, w, f"{used_gb:.1f} / {total_gb:.1f} GB ({kind})")
            _draw_segmented_bar(p, w, s.tmp_percent, TMP_RAMP, "#1C383E")
        else:
            _draw_readout(p, w, "-- / -- GB")
            _draw_segmented_bar(p, w, 0.0, TMP_RAMP, "#1C383E")

        cy = 151.0
        if self._scanning:
            text, color = "Scanning /tmp…", MUTED
        elif self._reclaim_bytes is None:
            text, color = "— safe to reclaim", MUTED
        elif self._reclaim_bytes <= 0:
            text, color = "Nothing safe to reclaim", TEXT_SOFT
        else:
            text, color = f"{fmt_size(self._reclaim_bytes)} safe to reclaim", TEXT_SOFT
        p.setFont(font(14.0, 500, tabular=True))
        p.setPen(qc(color))
        p.drawText(
            QRectF(PAD, cy - 13.0, w - PAD * 2.0, 26.0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            text,
        )
        p.end()
