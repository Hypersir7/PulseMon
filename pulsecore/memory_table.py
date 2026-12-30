"""Per-Process Swap & RAM card for the Memory tab.

Rows are sorted by per-process ``VmSwap`` (from ``/proc/<pid>/status``) or RSS,
tag ``ollama`` / ``llama-server`` processes as AI Models with an Unload action,
and send SIGTERM directly from the row's Stop button.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QFontMetrics, QLinearGradient, QPainter, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .icons import app_pixmap, draw_named, make_icon
from .telemetry import ProcInfo
from .theme import CARD_BORDER, MUTED, TEXT, TRACK, font, qc
from .widgets import Card, PillButton, SegmentedToggle

# Reference row width; every column is positioned proportionally to it.
BASE_W = 800.0
X_PID = 12.0
X_ICON = 86.0
X_NAME = 117.0
RAM_RIGHT = 392.0
SWAP_RIGHT = 500.0
BAR_X = 512.0
BAR_W = 28.0
X_STATUS = 548.0
ACTION_RIGHT = 768.0
ACTION_W = 70.0
# Keep the action column clear of the status pill's widest label (AI Model).
X_ACTION = ACTION_RIGHT - ACTION_W

ROW_HEIGHT = 44
ROW_GAP = 4
HEADER_HEIGHT = 36

ROW_LEFT_INSET = 14
ROW_RIGHT_INSET = 10
SCROLLBAR_RESERVE = 8

_STATUS_STYLES: dict[str, dict[str, str]] = {
    "running": {
        "text": "Running", "bg": "#143A31", "border": "#2A6653",
        "fg": "#4ADE9B", "accent": "#34D399", "icon": "dot",
    },
    "gpu": {
        "text": "GPU", "bg": "#3D2C0F", "border": "#8A631B",
        "fg": "#F6AD55", "accent": "#F6AD55", "icon": "dot",
    },
    "ai": {
        "text": "AI Model", "bg": "#123A3E", "border": "#2E7D7A",
        "fg": "#7EE8DD", "accent": "#5EEAD4", "icon": "sparkle",
    },
    "protected": {
        "text": "Protected", "bg": "#2A3A4B", "border": "#465E78",
        "fg": "#A9BED6", "accent": "#9FB6CF", "icon": "lock",
    },
}

_BADGE_FONT = font(13.0, 550)
_BADGE_FM = QFontMetrics(_BADGE_FONT)


def action_kind(proc: ProcInfo) -> str:
    """Return ``protected``, ``ai`` or ``stop`` for a process row."""
    if proc.protected:
        return "protected"
    if proc.is_ai:
        return "ai"
    return "stop"


def badge_kind(proc: ProcInfo) -> str:
    return action_kind(proc) if action_kind(proc) != "stop" else ("gpu" if proc.gpu_active else "running")


def _badge_width(kind: str) -> float:
    style = _STATUS_STYLES.get(kind, _STATUS_STYLES["running"])
    tw = _BADGE_FM.horizontalAdvance(style["text"])
    return 12.0 + 11.0 + 6.0 + tw + 13.0


def _draw_badge(p: QPainter, x: float, cy: float, kind: str) -> None:
    style = _STATUS_STYLES.get(kind, _STATUS_STYLES["running"])
    width = _badge_width(kind)
    height = 25.0
    p.setPen(QPen(qc(style["border"]), 1.0))
    p.setBrush(qc(style["bg"]))
    p.drawRoundedRect(QRectF(x, cy - height / 2.0, width, height), height / 2.0, height / 2.0)

    accent = qc(style["accent"])
    ix = x + 12.0
    if style["icon"] == "dot":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawEllipse(QRectF(ix + 1.0, cy - 3.5, 7.0, 7.0))
        tx = ix + 11.0 + 6.0
    elif style["icon"] == "sparkle":
        draw_named(p, QRectF(ix - 1.0, cy - 6.0, 13.0, 12.0), "sparkle", accent, 1.5)
        tx = ix + 11.0 + 6.0
    else:
        draw_named(p, QRectF(ix, cy - 5.5, 11.0, 11.0), "lock", accent, 1.4)
        tx = ix + 11.0 + 6.0
    p.setFont(_BADGE_FONT)
    p.setPen(qc(style["fg"]))
    p.drawText(
        QRectF(tx, cy - 10.0, width - (tx - x) - 5.0, 20.0),
        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
        style["text"],
    )


# --------------------------------------------------------------------------- #
#  Table header                                                                #
# --------------------------------------------------------------------------- #
class MemoryProcessHeader(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(HEADER_HEIGHT)

    def paintEvent(self, event) -> None:  # noqa: N802
        w, h = float(self.width()), float(self.height())
        avail = max(1.0, w - ROW_LEFT_INSET - ROW_RIGHT_INSET - SCROLLBAR_RESERVE)
        k = max(0.4, avail / BASE_W)

        def X(v: float) -> float:
            return ROW_LEFT_INSET + v * k

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        p.setPen(QPen(qc("#1F2A34"), 1.0))
        p.drawLine(QRectF(ROW_LEFT_INSET, h - 1.0, avail, 0.0).topLeft(), QRectF(ROW_LEFT_INSET, h - 1.0, avail, 0.0).topRight())

        header_font = font(13.0, 550)
        p.setFont(header_font)
        p.setPen(qc("#A7B4C3"))
        left = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        right = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        center = int(Qt.AlignmentFlag.AlignCenter)

        p.drawText(QRectF(X(X_PID), 0, 70.0, h), left, "PID")
        fm = QFontMetrics(header_font)
        arrow_x = X(X_PID) + fm.horizontalAdvance("PID") + 6.0
        draw_named(p, QRectF(arrow_x, h / 2.0 - 4.5, 9.0, 9.0), "arrow_up", "#8997A8", 1.4)
        p.drawText(QRectF(X(X_ICON), 0, 120.0, h), left, "Process")
        p.drawText(QRectF(X(240.0), 0, X(RAM_RIGHT) - X(240.0), h), right, "RAM")
        p.drawText(QRectF(X(392.0), 0, X(SWAP_RIGHT) - X(392.0), h), right, "Swap")
        p.drawText(QRectF(X(X_STATUS), 0, 110.0, h), left, "Status")
        p.drawText(QRectF(X(X_ACTION), 0, X(ACTION_W), h), center, "Action")
        p.end()


# --------------------------------------------------------------------------- #
#  Process row                                                                 #
# --------------------------------------------------------------------------- #
class MemoryProcessRow(QWidget):
    stop_clicked = pyqtSignal(object)
    unload_clicked = pyqtSignal(object)

    def __init__(self, proc: ProcInfo, max_swap_mb: float, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._proc = proc
        self._max_swap = max(0.001, max_swap_mb)
        self._kind = action_kind(proc)
        self._hover = False
        self._button: PillButton | None = None
        self.setFixedHeight(ROW_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._ensure_button()
        self._sync_tooltip()

    # ------------------------------------------------------------------ API
    @property
    def proc(self) -> ProcInfo:
        return self._proc

    def update_data(self, proc: ProcInfo, max_swap_mb: float) -> None:
        new_kind = action_kind(proc)
        self._proc = proc
        self._max_swap = max(0.001, max_swap_mb)
        if new_kind != self._kind:
            if self._button is not None:
                self._button.hide()
                self._button.setParent(None)
                self._button.deleteLater()
                self._button = None
            self._kind = new_kind
            self._ensure_button()
        self._sync_tooltip()
        self.update()

    # ------------------------------------------------------------- internals
    def _sync_tooltip(self) -> None:
        proc = self._proc
        tip = (
            f"{proc.name} (PID {proc.pid}) • RAM {proc.ram_mb:,.0f} MB • "
            f"Swap {proc.swap_mb:,.0f} MB"
        )
        if proc.is_ai:
            tip += "\nAI runtime — Unload stops loaded ollama models / llama-server"
        if self._button is None and proc.protected:
            tip += "\nProtected processes cannot be stopped"
        self.setToolTip(tip)

    def _ensure_button(self) -> None:
        if self._kind == "protected":
            self._button = None
            return
        if self._kind == "ai":
            btn = PillButton(
                "Unload", "teal", None, height=28, font_px=12.8, weight=600,
                padding=12, radius=8, parent=self,
            )
            btn.setToolTip("Unload AI model (ollama stop / llama-server SIGTERM)")
            btn.clicked.connect(lambda: self.unload_clicked.emit(self._proc))
        else:
            btn = PillButton(
                "Stop", "soft_amber", None, height=28, font_px=12.8, weight=600,
                padding=12, radius=8, parent=self,
            )
            btn.setToolTip("Stop process (SIGTERM)")
            btn.clicked.connect(lambda: self.stop_clicked.emit(self._proc))
        self._button = btn
        self._place_button()
        btn.show()

    def _place_button(self) -> None:
        if self._button is None:
            return
        w = max(1, self.width())
        k = max(0.4, w / BASE_W)
        bw = max(58, int(round(ACTION_W * k)))
        self._button.setFixedSize(bw, 28)
        right = int(round(ACTION_RIGHT * k))
        self._button.move(right - bw, (self.height() - 28) // 2)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place_button()

    def enterEvent(self, event: QEvent) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        w, h = float(self.width()), float(self.height())
        proc = self._proc
        if self._hover:
            bg, border = qc("#18222D"), qc("#2B3948")
        else:
            bg, border = qc("#121A21"), qc("#1B252F")

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.setPen(QPen(border, 1.0))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 8.0, 8.0)

        k = max(0.4, w / BASE_W)

        def X(v: float) -> float:
            return v * k

        cy = h / 2.0
        left = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        right = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        # PID (kept clear of the app icon even for 7-digit PIDs)
        p.setFont(font(13.2, 500, tabular=True))
        p.setPen(qc("#DDE6EF"))
        p.drawText(QRectF(X(X_PID), 0, max(16.0, X(X_ICON - X_PID - 6.0)), h), left, str(proc.pid))

        # App icon
        pm = app_pixmap(proc.name, 48)
        p.drawPixmap(QRectF(X(X_ICON), cy - 11.0, 22.0, 22.0), pm, QRectF(pm.rect()))

        # Name
        name_font = font(14.5, 500)
        p.setFont(name_font)
        p.setPen(qc("#E9EFF5"))
        fm_name = QFontMetrics(name_font)
        name_w = max(20.0, X(320.0 - X_NAME))
        p.drawText(
            QRectF(X(X_NAME), 0, name_w, h),
            left,
            fm_name.elidedText(proc.name, Qt.TextElideMode.ElideRight, int(name_w)),
        )

        # RAM
        p.setFont(font(14.0, 500, tabular=True))
        p.setPen(qc("#DDE6EF"))
        p.drawText(QRectF(X(240.0), 0, X(RAM_RIGHT - 240.0), h), right, f"{proc.ram_mb:,.0f} MB")

        # Swap value + tiny usage bar
        p.drawText(QRectF(X(392.0), 0, X(SWAP_RIGHT - 392.0), h), right, f"{proc.swap_mb:,.0f} MB")
        bx, bw, bh = X(BAR_X), X(BAR_W), 4.0
        by = cy - bh / 2.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(TRACK))
        p.drawRoundedRect(QRectF(bx, by, bw, bh), 2.0, 2.0)
        if proc.swap_mb > 0.01:
            frac = max(0.08, min(1.0, proc.swap_mb / self._max_swap))
            fw = min(bw, max(bh, bw * frac))
            grad = QLinearGradient(bx, 0.0, bx + bw, 0.0)
            grad.setColorAt(0.0, qc("#F6AD55"))
            grad.setColorAt(1.0, qc("#F59E0B"))
            p.setBrush(QBrush(grad))
            p.drawRoundedRect(QRectF(bx, by, fw, bh), 2.0, 2.0)

        # Status pill
        _draw_badge(p, X(X_STATUS), cy, badge_kind(proc))

        # Protected rows show a lock plate instead of an action button.
        if self._kind == "protected":
            cx = X((X_ACTION + ACTION_RIGHT) / 2.0)
            box = QRectF(cx - 14.0, cy - 14.0, 28.0, 28.0)
            p.setPen(QPen(qc("#2A3642"), 1.0))
            p.setBrush(qc("#18212B"))
            p.drawRoundedRect(box, 8.0, 8.0)
            draw_named(p, QRectF(cx - 7.0, cy - 7.0, 14.0, 14.0), "lock", "#7E93AB", 1.5)
        p.end()


# --------------------------------------------------------------------------- #
#  Card (toolbar + table)                                                      #
# --------------------------------------------------------------------------- #
_SCROLL_QSS = """
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 2px 0px 4px 0px; }
QScrollBar::handle:vertical { background: #2B3946; border-radius: 3px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: #3A4B5C; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; background: transparent; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { height: 0px; }
"""

_SEARCH_QSS = """
QLineEdit {
    background-color: #10171D;
    border: 1px solid #26313D;
    border-radius: 8px;
    color: #E6EDF4;
    padding-left: 6px;
    padding-right: 10px;
    selection-background-color: #2D5F5B;
    selection-color: #F2F7F9;
}
QLineEdit:hover { border-color: #313F4E; }
QLineEdit:focus { border-color: #3F7672; background-color: #111A21; }
"""


class PerProcessSwapCard(Card):
    stop_requested = pyqtSignal(object)
    unload_requested = pyqtSignal(object)

    def __init__(self, limit: int = 60, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._limit = limit
        self._all: list[ProcInfo] = []
        self._filter = ""
        self._sort_key = "Swap"
        self._visible: list[ProcInfo] = []
        self._order: list[int] = []
        self._kinds: list[str] = []
        self._rows: list[MemoryProcessRow] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---------------- Toolbar ----------------
        toolbar = QWidget(self)
        toolbar.setFixedHeight(66)
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(22, 0, 22, 0)
        tb.setSpacing(0)

        self.title_label = QLabel("Per-Process Swap & RAM", toolbar)
        self.title_label.setFont(font(19.5, 600))
        self.title_label.setStyleSheet(f"color: {TEXT}; background: transparent;")
        tb.addWidget(self.title_label)
        tb.addStretch(1)

        self.search = QLineEdit(toolbar)
        self.search.setPlaceholderText("Search...")
        self.search.setFixedSize(224, 36)
        self.search.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.search.setFont(font(14.0, 450))
        self.search.setStyleSheet(_SEARCH_QSS)
        self.search.addAction(make_icon("search", "#748498", 16, 1.8), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setClearButtonEnabled(False)
        tb.addWidget(self.search)
        tb.addSpacing(14)

        sort_label = QLabel("Sort", toolbar)
        sort_label.setFont(font(14.0, 450))
        sort_label.setStyleSheet("color: #93A1B1; background: transparent;")
        tb.addWidget(sort_label)
        tb.addSpacing(8)

        self.sort_toggle = SegmentedToggle(
            ["Swap", "RAM"], "Swap", height=34, font_px=13.5,
            min_seg_width=48, pad=3, accent="teal", parent=toolbar,
        )
        tb.addWidget(self.sort_toggle)
        outer.addWidget(toolbar)

        divider = QFrame(self)
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background-color: {CARD_BORDER}; border: none;")
        outer.addWidget(divider)

        self.header = MemoryProcessHeader(self)
        outer.addWidget(self.header)

        # ---------------- Table ----------------
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.scroll.setStyleSheet(_SCROLL_QSS)
        self.scroll.viewport().setStyleSheet("background: transparent;")

        self._content = QWidget()
        self._content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._content.setStyleSheet("background: transparent;")
        self._rows_layout = QVBoxLayout(self._content)
        self._rows_layout.setContentsMargins(ROW_LEFT_INSET, 2, ROW_RIGHT_INSET, 8)
        self._rows_layout.setSpacing(ROW_GAP)
        self._rows_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self._empty = QLabel("No processes match your search.", self._content)
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setFixedHeight(120)
        self._empty.setFont(font(14.0, 450))
        self._empty.setStyleSheet(f"color: {MUTED}; background: transparent;")
        self._empty.hide()
        self._rows_layout.addWidget(self._empty)

        self.scroll.setWidget(self._content)
        outer.addWidget(self.scroll, 1)

        # ---------------- Signals ----------------
        self.search.textChanged.connect(self.set_filter)
        self.sort_toggle.changed.connect(self.set_sort_key)

    # ------------------------------------------------------------------ API
    def set_data(self, processes) -> None:
        self._all = list(processes)
        self._apply_view()

    def set_filter(self, text: str) -> None:
        new_filter = text.strip().lower()
        if new_filter == self._filter:
            return
        self._filter = new_filter
        self._apply_view(force_rebuild=True, reset_scroll=True)

    def set_sort_key(self, key: str) -> None:
        key = "RAM" if key.upper().startswith("RAM") else "Swap"
        if key == self._sort_key:
            return
        self._sort_key = key
        self._apply_view(force_rebuild=True, reset_scroll=True)

    # ------------------------------------------------------------- internals
    def _compute_visible(self) -> list[ProcInfo]:
        items = self._all
        query = self._filter
        if query:
            items = [
                p for p in items
                if query in p.name.lower() or query in str(p.pid) or query in p.username.lower()
            ]
        if self._sort_key == "RAM":
            items = sorted(items, key=lambda p: (p.ram_mb, p.swap_mb), reverse=True)
        else:
            items = sorted(items, key=lambda p: (p.swap_mb, p.ram_mb), reverse=True)
        return items[: self._limit]

    def _apply_view(self, force_rebuild: bool = False, reset_scroll: bool = False) -> None:
        items = self._compute_visible()
        self._visible = items
        new_order = [p.pid for p in items]
        kinds = [action_kind(p) for p in items]
        max_swap = max((p.swap_mb for p in items), default=0.0)

        same_view = (
            not force_rebuild
            and new_order == self._order
            and kinds == self._kinds
            and len(self._rows) == len(items)
        )
        if same_view:
            for row, proc in zip(self._rows, items):
                row.update_data(proc, max_swap)
            return
        self._rebuild(items, kinds, max_swap, reset_scroll)

    def _rebuild(self, items: list[ProcInfo], kinds: list[str], max_swap: float, reset_scroll: bool) -> None:
        scroll_val = self.scroll.verticalScrollBar().value()
        for row in self._rows:
            self._rows_layout.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
        self._rows = []
        self._order = [p.pid for p in items]
        self._kinds = list(kinds)

        if not items:
            self._content.setMinimumHeight(132)
            self._empty.show()
        else:
            self._empty.hide()
            for proc in items:
                row = MemoryProcessRow(proc, max_swap, self._content)
                row.stop_clicked.connect(self.stop_requested.emit)
                row.unload_clicked.connect(self.unload_requested.emit)
                self._rows_layout.addWidget(row)
                self._rows.append(row)
            self._content.setMinimumHeight(len(items) * (ROW_HEIGHT + ROW_GAP) + 10)

        self._rows_layout.activate()
        if reset_scroll:
            self.scroll.verticalScrollBar().setValue(0)
        else:
            QTimer.singleShot(0, lambda v=scroll_val: self.scroll.verticalScrollBar().setValue(v))
