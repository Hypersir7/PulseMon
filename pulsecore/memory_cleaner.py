"""``/tmp Disk Cleaner`` card: interactive checklist with skipped system entries."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .icons import draw_named
from .memory import TmpEntry, fmt_size
from .theme import CARD_BORDER, MUTED, TEXT, font, qc
from .widgets import Card, PillButton, TextButton

ROW_HEIGHT = 42
ROW_GAP = 3
HEADER_HEIGHT = 62
FOOTER_HEIGHT = 60

ROW_LEFT_INSET = 14
ROW_RIGHT_INSET = 10
CHECKBOX_X = 12.0
CHECKBOX_SIZE = 18.0
ICON_X = 42.0
ICON_SIZE = 22.0
NAME_X = 74.0
RIGHT_PAD = 14.0

FOLDER_COLOR = "#E9A84B"
FILE_COLOR = "#B7C6D8"
LOCKED_COLOR = "#566578"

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

_SUMMARY_QSS = """
QLabel {
    background-color: #14252B;
    border: 1px solid #24434A;
    border-radius: 12px;
    padding: 3px 11px;
    color: #9FDAD4;
}
"""


# --------------------------------------------------------------------------- #
#  Checklist row                                                               #
# --------------------------------------------------------------------------- #
class TmpEntryRow(QWidget):
    toggled = pyqtSignal(str, bool)  # path, checked

    def __init__(self, entry: TmpEntry, checked: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._entry = entry
        self._checked = bool(checked) and entry.safe
        self._hover = False
        self.setFixedHeight(ROW_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        if entry.safe:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip(f"{entry.path}\nClick to toggle selection")
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.setToolTip(f"{entry.path}\nSkipped: {entry.reason}")

    @property
    def entry(self) -> TmpEntry:
        return self._entry

    def is_checked(self) -> bool:
        return self._checked

    def set_checked(self, checked: bool) -> None:
        value = bool(checked) and self._entry.safe
        if value != self._checked:
            self._checked = value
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
        if (
            self._entry.safe
            and self.isEnabled()
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self._checked = not self._checked
            self.update()
            self.toggled.emit(self._entry.path, self._checked)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        w, h = float(self.width()), float(self.height())
        entry = self._entry
        safe = entry.safe

        if safe and self._hover:
            bg, border = qc("#18222D"), qc("#2B3948")
        elif safe:
            bg, border = qc("#121A21"), qc("#1B252F")
        else:
            bg, border = qc("#10161C"), qc("#18212A")

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        p.setPen(QPen(border, 1.0))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 8.0, 8.0)

        cy = h / 2.0

        # ---------------- Checkbox ----------------
        box = QRectF(CHECKBOX_X, cy - CHECKBOX_SIZE / 2.0, CHECKBOX_SIZE, CHECKBOX_SIZE)
        if safe and self._checked:
            p.setPen(QPen(qc("#7CEBE0"), 1.0))
            p.setBrush(qc("#4FD1C5"))
            p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 5.0, 5.0)
            draw_named(p, box.adjusted(3.0, 3.0, -3.0, -3.0), "check", "#0C1B1A", 2.2)
        elif safe:
            p.setPen(QPen(qc("#3B4A5A"), 1.0))
            p.setBrush(qc("#10171D"))
            p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 5.0, 5.0)
        else:
            p.setPen(QPen(qc("#222D39"), 1.0))
            p.setBrush(qc("#131B23"))
            p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 5.0, 5.0)
            p.setPen(QPen(qc("#465464"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(box.left() + 5.5, cy), QPointF(box.right() - 5.5, cy))

        # ---------------- Icon ----------------
        icon_rect = QRectF(ICON_X, cy - ICON_SIZE / 2.0, ICON_SIZE, ICON_SIZE)
        if not safe:
            draw_named(p, icon_rect.adjusted(2.0, 2.0, -2.0, -2.0), "lock", LOCKED_COLOR, 1.7)
        elif entry.is_dir:
            draw_named(p, icon_rect, "folder", FOLDER_COLOR, 1.6)
        else:
            draw_named(p, icon_rect.adjusted(1.0, 0.0, -1.0, 0.0), "file", FILE_COLOR, 1.6)

        # ---------------- Right-hand text ----------------
        left = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        right = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if safe:
            right_text = fmt_size(entry.size_bytes)
            right_font = font(14.0, 500, tabular=True)
            right_color = "#C7D2DD"
        else:
            right_text = entry.reason
            right_font = font(13.0, 450)
            right_color = "#66758A"
        fm_right = QFontMetrics(right_font)
        right_w = fm_right.horizontalAdvance(right_text)
        p.setFont(right_font)
        p.setPen(qc(right_color))
        p.drawText(
            QRectF(w - RIGHT_PAD - right_w - 4.0, 0.0, right_w + 6.0, h),
            right,
            right_text,
        )

        # ---------------- Name ----------------
        name_font = font(14.5, 500)
        p.setFont(name_font)
        p.setPen(qc("#E6EDF4" if safe else "#6A7889"))
        fm_name = QFontMetrics(name_font)
        name_w = max(24.0, w - NAME_X - (right_w + 24.0) - RIGHT_PAD)
        p.drawText(
            QRectF(NAME_X, 0.0, name_w, h),
            left,
            fm_name.elidedText(entry.name, Qt.TextElideMode.ElideRight, int(name_w)),
        )
        p.end()


# --------------------------------------------------------------------------- #
#  Card                                                                        #
# --------------------------------------------------------------------------- #
class TmpCleanerCard(Card):
    delete_requested = pyqtSignal(list)  # selected paths

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._entries: list[TmpEntry] = []
        self._rows: list[TmpEntryRow] = []
        self._unchecked: set[str] = set()
        self._scanning = False
        self._busy = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---------------- Header ----------------
        header = QWidget(self)
        header.setFixedHeight(HEADER_HEIGHT)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 0, 18, 0)
        hl.setSpacing(0)
        title = QLabel("/tmp Disk Cleaner", header)
        title.setFont(font(19.5, 600))
        title.setStyleSheet(f"color: {TEXT}; background: transparent; border: none;")
        hl.addWidget(title)
        hl.addStretch(1)
        self.summary_label = QLabel("0 KB selected", header)
        self.summary_label.setFont(font(12.5, 550, tabular=True))
        self.summary_label.setStyleSheet(_SUMMARY_QSS)
        self.summary_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        hl.addWidget(self.summary_label, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addWidget(header)

        divider = QFrame(self)
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background-color: {CARD_BORDER}; border: none;")
        outer.addWidget(divider)

        # ---------------- Checklist ----------------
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
        self._rows_layout.setContentsMargins(ROW_LEFT_INSET, 4, ROW_RIGHT_INSET, 6)
        self._rows_layout.setSpacing(ROW_GAP)
        self._rows_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self._empty = QLabel("Scanning /tmp…", self._content)
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setFixedHeight(120)
        self._empty.setFont(font(14.0, 450))
        self._empty.setStyleSheet(f"color: {MUTED}; background: transparent;")
        self._rows_layout.addWidget(self._empty)

        self.scroll.setWidget(self._content)
        outer.addWidget(self.scroll, 1)

        # ---------------- Footer ----------------
        footer = QWidget(self)
        footer.setFixedHeight(FOOTER_HEIGHT)
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(16, 0, 16, 0)
        fl.setSpacing(0)

        self.select_button = TextButton("Select Safe", parent=footer)
        self.select_button.clicked.connect(self.select_all_safe)
        fl.addWidget(self.select_button, 0, Qt.AlignmentFlag.AlignVCenter)
        fl.addStretch(1)

        self.delete_button = PillButton(
            "Delete Selected (0 KB)", "red", None, height=38, font_px=14.0, weight=600,
            padding=16, radius=9, parent=footer,
        )
        self.delete_button.setEnabled(False)
        self.delete_button.clicked.connect(self._on_delete_clicked)
        fl.addWidget(self.delete_button, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addWidget(footer)

        self._sync_empty()
        self._update_summary()

    # ------------------------------------------------------------------ API
    def set_scanning(self, scanning: bool) -> None:
        self._scanning = scanning
        self._sync_empty()
        self._update_summary()

    def set_entries(self, entries: list[TmpEntry]) -> None:
        self._entries = list(entries)
        safe_paths = {e.path for e in self._entries if e.safe}
        # Forget unchecked marks for entries that no longer exist.
        self._unchecked &= safe_paths
        self._rebuild_rows()
        self._update_summary()

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        for row in self._rows:
            row.setEnabled(not busy)
        self._update_summary()

    def selected_paths(self) -> list[str]:
        return [row.entry.path for row in self._rows if row.entry.safe and row.is_checked()]

    def selected_bytes(self) -> int:
        return sum(row.entry.size_bytes for row in self._rows if row.entry.safe and row.is_checked())

    def safe_paths(self) -> list[str]:
        return [e.path for e in self._entries if e.safe]

    def safe_entries(self) -> list[TmpEntry]:
        return [e for e in self._entries if e.safe]

    def select_all_safe(self) -> None:
        if self._busy:
            return
        self._unchecked.clear()
        for row in self._rows:
            row.set_checked(row.entry.safe)
        self._update_summary()

    # ------------------------------------------------------------- internals
    def _sync_empty(self) -> None:
        if self._rows:
            self._empty.hide()
            return
        self._empty.setText("Scanning /tmp…" if self._scanning else "No files found in /tmp.")
        self._empty.show()

    def _rebuild_rows(self) -> None:
        scroll_val = self.scroll.verticalScrollBar().value()
        for row in self._rows:
            self._rows_layout.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
        self._rows = []
        for entry in self._entries:
            checked = entry.safe and entry.path not in self._unchecked
            row = TmpEntryRow(entry, checked, self._content)
            row.toggled.connect(self._on_row_toggled)
            row.setEnabled(not self._busy)
            self._rows_layout.addWidget(row)
            self._rows.append(row)
        self._sync_empty()
        if self._rows:
            self._content.setMinimumHeight(len(self._rows) * (ROW_HEIGHT + ROW_GAP) + 14)
        else:
            self._content.setMinimumHeight(0)
        self._rows_layout.activate()
        QTimer.singleShot(0, lambda v=scroll_val: self.scroll.verticalScrollBar().setValue(v))

    def _on_row_toggled(self, path: str, checked: bool) -> None:
        if checked:
            self._unchecked.discard(path)
        else:
            self._unchecked.add(path)
        self._update_summary()

    def _on_delete_clicked(self) -> None:
        if self._busy:
            return
        paths = self.selected_paths()
        if paths:
            self.delete_requested.emit(paths)

    def _update_summary(self) -> None:
        checked_rows = [row for row in self._rows if row.entry.safe and row.is_checked()]
        total = sum(row.entry.size_bytes for row in checked_rows)
        count = len(checked_rows)
        self.summary_label.setText(f"{fmt_size(total)} selected")
        self.delete_button.setText(f"Delete Selected ({fmt_size(total)})")
        self.delete_button.setEnabled(count > 0 and not self._busy)
        self.delete_button.setToolTip("" if count > 0 else "Select at least one safe item to delete")
        has_safe = any(e.safe for e in self._entries)
        self.select_button.setEnabled(has_safe and not self._busy)
