"""Process table, process card toolbar, status pills and the Force Stop popup."""

from __future__ import annotations

from functools import lru_cache

from PyQt6.QtCore import QEvent, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPen,
)
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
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
from .theme import (
    CARD,
    CARD_BORDER,
    MUTED,
    TEAL,
    TEXT,
    TRACK,
    font,
    qc,
)
from .widgets import Card, PillButton, SegmentedToggle

# Reference row width used when sampling the design; all columns scale with it.
BASE_W = 1220.0
X_PID = 10.0
X_ICON = 88.0
X_NAME = 120.0
SEP1 = 348.0
X_STATUS = 366.0
SEP2 = 520.0
RAM_RIGHT = 691.0
BAR_X = 704.0
BAR_W = 90.0
SEP3 = 797.0
CPU_RIGHT = 868.0
SEP4 = 894.0
X_USER = 904.0

ROW_HEIGHT = 44
ROW_GAP = 4
HEADER_HEIGHT = 34
TABLE_MARGIN_LEFT = 20
TABLE_MARGIN_RIGHT = 10
ROW_MARGIN_RIGHT = 8

_STATUS_STYLES: dict[str, dict[str, str]] = {
    "running": {
        "text": "Running", "bg": "#143A31", "border": "#2A6653",
        "fg": "#4ADE9B", "accent": "#34D399", "icon": "dot",
    },
    "gpu_active": {
        "text": "GPU Active", "bg": "#3D2C0F", "border": "#8A631B",
        "fg": "#F6AD55", "accent": "#F6AD55", "icon": "dot",
    },
    "protected": {
        "text": "Protected", "bg": "#2A3A4B", "border": "#465E78",
        "fg": "#A9BED6", "accent": "#9FB6CF", "icon": "lock",
    },
}

_BADGE_FONT = font(13.0, 550)
_BADGE_FM = QFontMetrics(_BADGE_FONT)


@lru_cache(maxsize=8)
def _badge_layout(badge: str) -> tuple[str, float]:
    style = _STATUS_STYLES.get(badge, _STATUS_STYLES["running"])
    tw = _BADGE_FM.horizontalAdvance(style["text"])
    width = 12.0 + 11.0 + 7.0 + tw + 13.0
    return style["text"], width


def draw_badge(p: QPainter, x: float, cy: float, badge: str) -> None:
    """Paint a status pill vertically centred on ``cy`` starting at ``x``."""
    style = _STATUS_STYLES.get(badge, _STATUS_STYLES["running"])
    text, width = _badge_layout(badge)
    height = 25.0
    rect = QRectF(x, cy - height / 2.0, width, height)
    p.setPen(QPen(qc(style["border"]), 1.0))
    p.setBrush(qc(style["bg"]))
    p.drawRoundedRect(rect, height / 2.0, height / 2.0)

    p.setFont(_BADGE_FONT)
    accent = qc(style["accent"])
    ix = x + 12.0
    if style["icon"] == "dot":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawEllipse(QRectF(ix + 1.0, cy - 3.5, 7.0, 7.0))
        tx = ix + 7.0 + 7.0
    else:
        draw_named(p, QRectF(ix, cy - 5.5, 11.0, 11.0), "lock", accent, 1.4)
        tx = ix + 11.0 + 7.0
    p.setPen(qc(style["fg"]))
    p.drawText(
        QRectF(tx, cy - 10.0, width - (tx - x) - 6.0, 20.0),
        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
        text,
    )


# --------------------------------------------------------------------------- #
#  Paint helpers                                                               #
# --------------------------------------------------------------------------- #
def _bar_gradient(x: float, width: float) -> QLinearGradient:
    g = QLinearGradient(x, 0.0, x + width, 0.0)
    g.setColorAt(0.0, qc("#34D399"))
    g.setColorAt(0.35, qc("#7BE26F"))
    g.setColorAt(0.7, qc("#F5C84C"))
    g.setColorAt(1.0, qc("#F59E0B"))
    return g


# --------------------------------------------------------------------------- #
#  Table header                                                                #
# --------------------------------------------------------------------------- #
class ProcessTableHeader(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(HEADER_HEIGHT)

    def paintEvent(self, event) -> None:  # noqa: N802
        w, h = float(self.width()), float(self.height())
        k = max(0.5, (w - TABLE_MARGIN_LEFT - TABLE_MARGIN_RIGHT) / BASE_W)
        x0 = float(TABLE_MARGIN_LEFT)

        def X(v: float) -> float:
            return x0 + v * k

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        # column separators
        p.setPen(QPen(qc("#202A34"), 1.0))
        for sep in (SEP1, SEP2, SEP3, SEP4):
            p.drawLine(QRectF(X(sep), 5.0, 0.0, h - 10.0).topLeft(), QRectF(X(sep), 5.0, 0.0, h - 10.0).bottomLeft())

        p.setFont(font(13.5, 550))
        p.setPen(qc("#A7B4C3"))
        vcenter = int(Qt.AlignmentFlag.AlignVCenter)
        left = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        right = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        pid_text = "PID"
        p.drawText(QRectF(X(X_PID), 0, 60, h), left, pid_text)
        fm = QFontMetrics(font(13.5, 550))
        arrow_x = X(X_PID) + fm.horizontalAdvance(pid_text) + 7.0
        draw_named(p, QRectF(arrow_x, h / 2.0 - 4.5, 9.0, 9.0), "arrow_up", "#8997A8", 1.4)
        p.drawText(QRectF(X(X_ICON), 0, 150, h), left, "Process")
        p.drawText(QRectF(X(X_STATUS), 0, 110, h), left, "Status")
        p.drawText(QRectF(X(X_STATUS), 0, RAM_RIGHT - X_STATUS, h), right, "RAM")
        p.drawText(QRectF(X(SEP3), 0, CPU_RIGHT - SEP3, h), right, "CPU %")
        p.drawText(QRectF(X(X_USER), 0, max(20.0, w - X(X_USER) - x0), h), left, "User")
        p.end()


# --------------------------------------------------------------------------- #
#  Process row                                                                 #
# --------------------------------------------------------------------------- #
class ProcessRow(QWidget):
    clicked = pyqtSignal(object)

    def __init__(self, proc: ProcInfo, selected: bool, max_mem_pct: float, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._proc = proc
        self._selected = selected
        self._max_mem_pct = max(0.01, max_mem_pct)
        self._hover = False
        self.setFixedHeight(ROW_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setToolTip(f"{proc.name} (PID {proc.pid}) • {proc.username}")

    @property
    def proc(self) -> ProcInfo:
        return self._proc

    def update_data(self, proc: ProcInfo, selected: bool, max_mem_pct: float) -> None:
        self._proc = proc
        self._selected = selected
        self._max_mem_pct = max(0.01, max_mem_pct)
        self.update()

    def set_selected(self, selected: bool) -> None:
        if self._selected != selected:
            self._selected = selected
            self.update()

    def enterEvent(self, event: QEvent) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(self._proc)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        w, h = float(self.width()), float(self.height())
        proc = self._proc
        selected = self._selected

        if selected:
            bg, border, border_w = qc("#152D2F"), qc(TEAL), 1.35
        elif self._hover:
            bg, border, border_w = qc("#18222D"), qc("#2B3948"), 1.0
        else:
            bg, border, border_w = qc("#121A21"), qc("#1B252F"), 1.0

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        body = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        p.setPen(QPen(border, border_w))
        p.setBrush(bg)
        p.drawRoundedRect(body, 8.0, 8.0)

        k = max(0.5, w / BASE_W)

        def X(v: float) -> float:
            return v * k

        cy = h / 2.0
        left = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        right = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        # PID
        p.setFont(font(14.5, 500, tabular=True))
        p.setPen(qc("#DDE6EF"))
        p.drawText(QRectF(X(X_PID), 0, X(SEP1 - X_PID - 6), h), left, str(proc.pid))

        # App icon
        icon_rect = QRectF(X(X_ICON), cy - 12.0, 24.0, 24.0)
        pm = app_pixmap(proc.name, 48)
        p.drawPixmap(icon_rect, pm, QRectF(pm.rect()))

        # Name
        name_font = font(15.0, 500)
        p.setFont(name_font)
        p.setPen(qc("#E9EFF5"))
        fm_name = QFontMetrics(name_font)
        name_w = max(20.0, X(SEP1 - X_NAME - 10))
        p.drawText(
            QRectF(X(X_NAME), 0, name_w, h),
            left,
            fm_name.elidedText(proc.name, Qt.TextElideMode.ElideRight, int(name_w)),
        )

        # Status pill
        if proc.protected:
            badge = "protected"
        elif proc.gpu_active:
            badge = "gpu_active"
        else:
            badge = "running"
        draw_badge(p, X(X_STATUS), cy, badge)

        # RAM text + relative pill bar
        p.setFont(font(14.5, 500, tabular=True))
        p.setPen(qc("#DDE6EF"))
        ram_text = f"{proc.ram_mb:,.0f} MB ({proc.mem_percent:.1f}%)"
        p.drawText(QRectF(X(SEP2 - 4), 0, X(RAM_RIGHT) - X(SEP2 - 4) - 2, h), right, ram_text)

        bar_x, bar_w, bar_h = X(BAR_X), X(BAR_W), 5.0
        bar_y = cy - bar_h / 2.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(TRACK))
        p.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), bar_h / 2.0, bar_h / 2.0)
        frac = max(0.05, min(1.0, proc.mem_percent / self._max_mem_pct))
        fill_w = max(bar_h, bar_w * frac)
        fill_w = min(bar_w, fill_w)
        p.setBrush(QBrush(_bar_gradient(bar_x, bar_w)))
        p.drawRoundedRect(QRectF(bar_x, bar_y, fill_w, bar_h), bar_h / 2.0, bar_h / 2.0)

        # CPU %
        p.setFont(font(14.5, 500, tabular=True))
        p.setPen(qc("#DDE6EF"))
        p.drawText(QRectF(X(SEP3 + 3), 0, X(CPU_RIGHT) - X(SEP3 + 3), h), right, f"{proc.cpu_percent:.1f}%")

        # User
        user_font = font(14.5, 450)
        fm_user = QFontMetrics(user_font)
        user_w = max(20.0, w - X(X_USER) - 12.0)
        p.setFont(user_font)
        p.setPen(qc("#C3CED9"))
        p.drawText(
            QRectF(X(X_USER), 0, user_w, h),
            left,
            fm_user.elidedText(proc.username, Qt.TextElideMode.ElideRight, int(user_w)),
        )
        p.end()


# --------------------------------------------------------------------------- #
#  Scrollable table                                                            #
# --------------------------------------------------------------------------- #
_SCROLL_QSS = """
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 2px 1px 2px 0px; }
QScrollBar::handle:vertical { background: #2B3946; border-radius: 3px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: #3A4B5C; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; background: transparent; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { height: 0px; }
"""


class ProcessTable(QWidget):
    selection_changed = pyqtSignal(object)  # ProcInfo | None

    def __init__(self, limit: int = 60, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._limit = limit
        self._all: list[ProcInfo] = []
        self._filter = ""
        self._sort_key = "RAM"
        self._selected_pid: int | None = None
        self._order: list[int] = []
        self._rows: list[ProcessRow] = []
        self._visible: list[ProcInfo] = []
        self._suppress_autoselect = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.header = ProcessTableHeader(self)
        layout.addWidget(self.header)
        layout.addSpacing(2)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setStyleSheet(_SCROLL_QSS)
        self.scroll.viewport().setStyleSheet("background: transparent;")

        self._content = QWidget()
        self._content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._content.setStyleSheet("background: transparent;")
        self._rows_layout = QVBoxLayout(self._content)
        self._rows_layout.setContentsMargins(TABLE_MARGIN_LEFT, 0, ROW_MARGIN_RIGHT, 8)
        self._rows_layout.setSpacing(ROW_GAP)
        self._rows_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self._content)
        layout.addWidget(self.scroll, 1)

    # ------------------------------------------------------------------ API
    def selected_process(self) -> ProcInfo | None:
        for proc in self._visible:
            if proc.pid == self._selected_pid:
                return proc
        return None

    def set_filter(self, text: str) -> None:
        new_filter = text.strip().lower()
        if new_filter == self._filter:
            return
        self._filter = new_filter
        self._apply_view(force_rebuild=True, reset_scroll=True)

    def set_sort_key(self, key: str) -> None:
        key = "CPU" if key.upper().startswith("CPU") else "RAM"
        if key == self._sort_key:
            return
        self._sort_key = key
        self._apply_view(force_rebuild=True, reset_scroll=True)

    def set_data(self, processes: tuple[ProcInfo, ...] | list[ProcInfo]) -> None:
        self._all = list(processes)
        self._apply_view(force_rebuild=False)

    def clear_selection(self) -> None:
        self._selected_pid = None
        self._suppress_autoselect = True
        for row in self._rows:
            row.set_selected(False)
        self.selection_changed.emit(None)

    # -------------------------------------------------------------- internals
    def _compute_visible(self) -> list[ProcInfo]:
        items = self._all
        query = self._filter
        if query:
            items = [
                p for p in items
                if query in p.name.lower() or query in str(p.pid) or query in p.username.lower()
            ]
        if self._sort_key == "CPU":
            items = sorted(items, key=lambda p: (p.cpu_percent, p.ram_mb), reverse=True)
        else:
            items = sorted(items, key=lambda p: (p.ram_mb, p.cpu_percent), reverse=True)
        return items[: self._limit]

    def _apply_view(self, force_rebuild: bool = False, reset_scroll: bool = False) -> None:
        items = self._compute_visible()
        self._visible = items
        new_order = [p.pid for p in items]
        max_pct = max((p.mem_percent for p in items), default=0.01)
        max_pct = max(0.01, max_pct)

        selection_changed = False
        if force_rebuild:
            # An explicit filter / sort change: re-arm auto selection.
            self._suppress_autoselect = False

        if self._selected_pid is not None and self._selected_pid not in new_order:
            if force_rebuild:
                self._selected_pid = new_order[0] if new_order else None
            else:
                # The selected process exited or scrolled out of view. Never
                # silently arm the Stop buttons on an unrelated process.
                self._selected_pid = None
                self._suppress_autoselect = True
            selection_changed = True

        if self._selected_pid is None and new_order and not self._suppress_autoselect:
            self._selected_pid = new_order[0]
            selection_changed = True

        if not force_rebuild and new_order == self._order and len(self._rows) == len(items):
            for row, proc in zip(self._rows, items):
                row.update_data(proc, proc.pid == self._selected_pid, max_pct)
        else:
            self._rebuild(items, max_pct, reset_scroll)

        if selection_changed:
            self.selection_changed.emit(self.selected_process())

    def _rebuild(self, items: list[ProcInfo], max_pct: float, reset_scroll: bool) -> None:
        scroll_val = self.scroll.verticalScrollBar().value()
        while self._rows_layout.count():
            item = self._rows_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._rows = []
        self._order = [p.pid for p in items]

        if not items:
            empty = QLabel("No processes match your search.", self._content)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setFixedHeight(120)
            empty.setFont(font(14.0, 450))
            empty.setStyleSheet(f"color: {MUTED}; background: transparent;")
            self._rows_layout.addWidget(empty)
            self._content.setMinimumHeight(140)
        else:
            for proc in items:
                row = ProcessRow(proc, proc.pid == self._selected_pid, max_pct, self._content)
                row.clicked.connect(self._on_row_clicked)
                self._rows_layout.addWidget(row)
                self._rows.append(row)
            self._rows_layout.addStretch(1)
            self._content.setMinimumHeight(len(items) * (ROW_HEIGHT + ROW_GAP) + 10)

        self._rows_layout.activate()
        if reset_scroll:
            self.scroll.verticalScrollBar().setValue(0)
        else:
            QTimer.singleShot(0, lambda v=scroll_val: self.scroll.verticalScrollBar().setValue(v))

    def _on_row_clicked(self, proc: ProcInfo) -> None:
        if self._selected_pid == proc.pid:
            return
        self._selected_pid = proc.pid
        self._suppress_autoselect = False
        for row in self._rows:
            row.set_selected(row.proc.pid == proc.pid)
        # Look up the freshest data object for this PID.
        current = next((p for p in self._visible if p.pid == proc.pid), proc)
        self.selection_changed.emit(current)


# --------------------------------------------------------------------------- #
#  Process card (toolbar + table)                                              #
# --------------------------------------------------------------------------- #
_SEARCH_QSS = f"""
QLineEdit {{
    background-color: #10171D;
    border: 1px solid #26313D;
    border-radius: 8px;
    color: #E6EDF4;
    padding-left: 6px;
    padding-right: 10px;
    selection-background-color: #2D5F5B;
    selection-color: #F2F7F9;
}}
QLineEdit:hover {{ border-color: #313F4E; }}
QLineEdit:focus {{ border-color: #3F7672; background-color: #111A21; }}
"""


class ProcessCard(Card):
    stop_requested = pyqtSignal(object)
    force_requested = pyqtSignal(object)
    selection_changed = pyqtSignal(object)

    def __init__(
        self,
        title: str = "Top Memory Processes",
        *,
        limit: int = 60,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---------------- Toolbar ----------------
        toolbar = QWidget(self)
        toolbar.setFixedHeight(68)
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(22, 0, 60, 0)
        tb.setSpacing(0)

        self.title_label = QLabel(title, toolbar)
        self.title_label.setFont(font(20.0, 600))
        self.title_label.setStyleSheet(f"color: {TEXT}; background: transparent;")
        tb.addWidget(self.title_label)
        tb.addStretch(1)

        self.search = QLineEdit(toolbar)
        self.search.setPlaceholderText("Search...")
        self.search.setFixedSize(286, 36)
        self.search.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.search.setFont(font(14.5, 450))
        self.search.setStyleSheet(_SEARCH_QSS)
        self.search.addAction(make_icon("search", "#748498", 16, 1.8), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setClearButtonEnabled(False)
        tb.addWidget(self.search)
        tb.addSpacing(22)

        sort_label = QLabel("Sort", toolbar)
        sort_label.setFont(font(14.0, 450))
        sort_label.setStyleSheet(f"color: #93A1B1; background: transparent;")
        tb.addWidget(sort_label)
        tb.addSpacing(10)

        self.sort_toggle = SegmentedToggle(["RAM", "CPU"], "RAM", height=34, font_px=13.5, min_seg_width=44, pad=3, parent=toolbar)
        tb.addWidget(self.sort_toggle)
        tb.addSpacing(30)

        self.stop_button = PillButton("Stop (SIGTERM)", "amber", "stop_square", height=36, font_px=14.0, weight=600, padding=19, icon_size=13, parent=toolbar)
        self.stop_button.setEnabled(False)
        tb.addWidget(self.stop_button)
        tb.addSpacing(14)

        self.force_button = PillButton("Force Stop", "red", "exclamation", height=36, font_px=14.0, weight=600, padding=19, icon_size=15, parent=toolbar)
        self.force_button.setEnabled(False)
        tb.addWidget(self.force_button)

        outer.addWidget(toolbar)

        divider = QFrame(self)
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background-color: {CARD_BORDER}; border: none;")
        outer.addWidget(divider)

        self.table = ProcessTable(limit=limit, parent=self)
        outer.addWidget(self.table, 1)

        # ---------------- Signals ----------------
        self.search.textChanged.connect(self.table.set_filter)
        self.sort_toggle.changed.connect(self.table.set_sort_key)
        self.table.selection_changed.connect(self._on_selection_changed)
        self.stop_button.clicked.connect(self._on_stop_clicked)
        self.force_button.clicked.connect(self._on_force_clicked)

    # ------------------------------------------------------------------ API
    def set_data(self, processes) -> None:
        self.table.set_data(processes)

    def selected_process(self) -> ProcInfo | None:
        return self.table.selected_process()

    # -------------------------------------------------------------- internals
    def _on_selection_changed(self, proc: ProcInfo | None) -> None:
        enabled = proc is not None and not proc.protected
        self.stop_button.setEnabled(enabled)
        self.force_button.setEnabled(enabled)
        tip = "Protected processes cannot be stopped" if (proc is not None and proc.protected) else ""
        self.stop_button.setToolTip(tip)
        self.force_button.setToolTip(tip)
        self.selection_changed.emit(proc)

    def _on_stop_clicked(self) -> None:
        proc = self.selected_process()
        if proc is not None and not proc.protected:
            self.stop_requested.emit(proc)

    def _on_force_clicked(self) -> None:
        proc = self.selected_process()
        if proc is not None and not proc.protected:
            self.force_requested.emit(proc)


# --------------------------------------------------------------------------- #
#  Floating Force Stop confirmation card                                       #
# --------------------------------------------------------------------------- #
class ForceStopPopup(QWidget):
    """Floating dark confirmation card anchored to the bottom-right corner."""

    confirmed = pyqtSignal(object)
    cancelled = pyqtSignal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._proc: ProcInfo | None = None
        self.setFixedSize(304, 148)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.hide()

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(44)
        shadow.setOffset(0, 10)
        shadow.setColor(QColor(0, 0, 0, 190))
        self.setGraphicsEffect(shadow)

        self.cancel_button = PillButton("Cancel", "gray", None, height=36, font_px=14.5, weight=550, padding=20, radius=8, parent=self)
        self.cancel_button.setFixedWidth(124)
        self.cancel_button.move(22, 94)
        self.kill_button = PillButton("Force Kill", "red_dark", None, height=36, font_px=14.5, weight=600, padding=20, radius=8, parent=self)
        self.kill_button.setFixedWidth(124)
        self.kill_button.move(158, 94)

        self.cancel_button.clicked.connect(self._on_cancel)
        self.kill_button.clicked.connect(self._on_kill)

    def current_proc(self) -> ProcInfo | None:
        return self._proc

    def ask(self, proc: ProcInfo) -> None:
        self._proc = proc
        self.reposition()
        self.show()
        self.raise_()
        self.cancel_button.raise_()
        self.kill_button.raise_()
        self.update()

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        self.move(parent.width() - self.width() - 22, parent.height() - self.height() - 22)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._on_cancel()
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_cancel(self) -> None:
        proc = self._proc
        self._proc = None
        self.hide()
        self.cancelled.emit()

    def _on_kill(self) -> None:
        proc = self._proc
        self._proc = None
        self.hide()
        if proc is not None:
            self.confirmed.emit(proc)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        p.setPen(QPen(qc("#2C3A48"), 1.0))
        p.setBrush(qc(CARD))
        p.drawRoundedRect(rect, 12.0, 12.0)

        draw_named(p, QRectF(22.0, 26.0, 28.0, 28.0), "warning", "#EF4444", 2.0)

        p.setFont(font(15.5, 600))
        p.setPen(qc(TEXT))
        p.drawText(
            QRectF(62.0, 21.0, self.width() - 78.0, 24.0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            "Force Stop (SIGKILL)",
        )
        name = self._proc.name if self._proc is not None else ""
        pid = self._proc.pid if self._proc is not None else 0
        p.setFont(font(14.0, 450))
        p.setPen(qc("#94A2B2"))
        p.drawText(
            QRectF(62.0, 47.0, self.width() - 78.0, 22.0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            f"{name} • PID {pid}",
        )
        p.end()
