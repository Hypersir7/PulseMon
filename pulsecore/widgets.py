"""Reusable PulseMon widgets: cards, painted buttons, toasts, toggles."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QGraphicsDropShadowEffect,
    QSizePolicy,
    QWidget,
)

from .icons import draw_named
from .theme import AMBER, CARD, CARD_BORDER, GREEN, MUTED, RED, TEXT, font, qc


# --------------------------------------------------------------------------- #
#  Card container                                                              #
# --------------------------------------------------------------------------- #
class Card(QFrame):
    """Flat dark card with a 1px border and 10px rounded corners."""

    def __init__(self, parent: QWidget | None = None, radius: int = 10) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.setStyleSheet(
            f"""
            QFrame#card {{
                background-color: {CARD};
                border: 1px solid {CARD_BORDER};
                border-radius: {radius}px;
            }}
            """
        )


# --------------------------------------------------------------------------- #
#  Painted pill buttons                                                        #
# --------------------------------------------------------------------------- #
_BUTTON_VARIANTS: dict[str, dict[str, str]] = {
    "amber": {
        "bg": "#B7791F", "hover": "#C98A2C", "press": "#96600F",
        "border": "#E0A43A", "border_hover": "#F0B44C",
        "text": "#FFF8EE",
        "dis_bg": "#3A3223", "dis_border": "#4A3E2A", "dis_text": "#8B7D66",
    },
    "red": {
        "bg": "#9B2C2C", "hover": "#B23434", "press": "#7F2222",
        "border": "#D04A4A", "border_hover": "#E25C5C",
        "text": "#FFEAEA",
        "dis_bg": "#352325", "dis_border": "#483033", "dis_text": "#8F6F72",
    },
    "red_dark": {
        "bg": "#3A1D21", "hover": "#4B2328", "press": "#2E1518",
        "border": "#9B2C2C", "border_hover": "#B93A3A",
        "text": "#F87171",
        "dis_bg": "#261F24", "dis_border": "#3B2A30", "dis_text": "#84686C",
    },
    "gray": {
        "bg": "#2D3743", "hover": "#374453", "press": "#242D37",
        "border": "#3F4C5B", "border_hover": "#4D5D6E",
        "text": "#E6EDF3",
        "dis_bg": "#232B33", "dis_border": "#2D3640", "dis_text": "#6E7B88",
    },
    "dark": {
        "bg": "#1A232D", "hover": "#24303C", "press": "#141C25",
        "border": "#2C3946", "border_hover": "#3A4A5B",
        "text": "#E6EDF4",
        "dis_bg": "#171F27", "dis_border": "#242E39", "dis_text": "#6E7C8A",
    },
    "soft_amber": {
        "bg": "#1B242E", "hover": "#242F3B", "press": "#151D25",
        "border": "#33404E", "border_hover": "#8A6A2C",
        "text": "#F0A954",
        "dis_bg": "#161D25", "dis_border": "#252F3A", "dis_text": "#5E6B78",
    },
    "teal": {
        "bg": "#143235", "hover": "#1B4245", "press": "#0F282A",
        "border": "#2F8C86", "border_hover": "#45B3AB",
        "text": "#8FEDE2",
        "dis_bg": "#18252A", "dis_border": "#274247", "dis_text": "#5A7A7E",
    },
    "amber_soft": {
        "bg": "#2A2115", "hover": "#382B19", "press": "#211A11",
        "border": "#7A5A22", "border_hover": "#A57A2E",
        "text": "#F6C177",
        "dis_bg": "#1E1C18", "dis_border": "#332D22", "dis_text": "#87765F",
    },
}


class PillButton(QAbstractButton):
    """Flat rounded button with optional vector icon, painted by hand."""

    def __init__(
        self,
        text: str,
        variant: str = "amber",
        icon: str | None = None,
        *,
        height: int = 32,
        font_px: float = 13.5,
        weight: int = 600,
        padding: int = 14,
        icon_size: int = 14,
        radius: int = 8,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setText(text)
        self._variant = _BUTTON_VARIANTS[variant]
        self._icon = icon
        self._height = height
        self._font_px = font_px
        self._weight = weight
        self._padding = padding
        self._icon_size = icon_size
        self._radius = radius
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(height)

    def _font(self):
        return font(self._font_px, self._weight)

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self._font())
        width = fm.horizontalAdvance(self.text()) + self._padding * 2
        if self._icon:
            width += self._icon_size + 7
        return QSize(width, self._height)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            self.setCursor(Qt.CursorShape.PointingHandCursor if self.isEnabled() else Qt.CursorShape.ArrowCursor)
            self.update()

    def enterEvent(self, event: QEvent) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        v = self._variant
        enabled = self.isEnabled()
        hovered = self.underMouse() and enabled
        pressed = self.isDown() and enabled
        if not enabled:
            bg, border, fg = qc(v["dis_bg"]), qc(v["dis_border"]), qc(v["dis_text"])
        else:
            bg = qc(v["press"] if pressed else v["hover"] if hovered else v["bg"])
            border = qc(v["border_hover"] if hovered else v["border"])
            fg = qc(v["text"])

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        p.setPen(QPen(border, 1.0))
        p.setBrush(QBrush(bg))
        p.drawRoundedRect(rect, self._radius, self._radius)

        f = self._font()
        p.setFont(f)
        fm = QFontMetrics(f)
        text = self.text()
        tw = fm.horizontalAdvance(text)
        content_w = tw + (self._icon_size + 7 if self._icon else 0)
        x = (self.width() - content_w) / 2.0
        cy = self.height() / 2.0
        if self._icon:
            ir = QRectF(x, cy - self._icon_size / 2.0, self._icon_size, self._icon_size)
            draw_named(p, ir, self._icon, fg, max(1.4, self._icon_size * 0.115))
            x += self._icon_size + 7
        p.setPen(fg)
        p.drawText(
            QRectF(x, 0, tw + 4, self.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            text,
        )
        p.end()


# --------------------------------------------------------------------------- #
#  Small round / flat icon buttons                                             #
# --------------------------------------------------------------------------- #
class CircleButton(QAbstractButton):
    """26px circular window control button (minimise / maximise / close)."""

    def __init__(self, icon: str, variant: str = "dark", size: int = 26, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._icon = icon
        self._variant = variant
        self._size = size
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def _colors(self) -> tuple[QColor, QColor, QColor]:
        hovered = self.underMouse()
        if self._variant == "close":
            return (
                qc("#D8662A" if hovered else "#C05621"),
                qc("#E77A3E" if hovered else "#D06A2C"),
                qc("#FFFFFF"),
            )
        return (
            qc("#33414F" if hovered else "#27313C"),
            qc("#425265" if hovered else "#303C49"),
            qc("#DCE5EE" if hovered else "#A8B6C5"),
        )

    def enterEvent(self, event: QEvent) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        bg, border, fg = self._colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(0.5, 0.5, self._size - 1.0, self._size - 1.0)
        p.setPen(QPen(border, 1.0))
        p.setBrush(bg)
        p.drawEllipse(r)
        inset = self._size * 0.25
        draw_named(p, r.adjusted(inset, inset, -inset, -inset), self._icon, fg, 1.9)
        p.end()


class FlatIconButton(QAbstractButton):
    """Borderless square icon button with a soft hover plate."""

    def __init__(
        self,
        icon: str,
        *,
        size: int = 34,
        icon_size: int = 18,
        color: str = "#A9B7C6",
        hover_bg: str = "#1A242D",
        radius: int = 8,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon = icon
        self._icon_size = icon_size
        self._color = color
        self._hover_bg = QColor(hover_bg)
        self._radius = radius
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def enterEvent(self, event: QEvent) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self.underMouse():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._hover_bg)
            p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), self._radius, self._radius)
        inset = (self.width() - self._icon_size) / 2.0
        draw_named(
            p,
            QRectF(inset, inset, self._icon_size, self._icon_size),
            self._icon,
            self._color,
            max(1.6, self._icon_size * 0.11),
        )
        p.end()


# --------------------------------------------------------------------------- #
#  Segmented toggle                                                            #
# --------------------------------------------------------------------------- #
class SegmentedToggle(QWidget):
    """Small segmented pill control, e.g. ``Sort [RAM][CPU]``."""

    changed = pyqtSignal(str)

    def __init__(
        self,
        options: list[str],
        current: str | None = None,
        *,
        height: int = 34,
        font_px: float = 13.5,
        min_seg_width: int = 46,
        pad: int = 3,
        accent: str = "slate",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._options = options
        self._current = current or options[0]
        self._height = height
        self._font_px = font_px
        self._pad = pad
        self._accent = accent
        self._seg_widths: list[int] = []
        fm = QFontMetrics(font(font_px, 600))
        for opt in options:
            self._seg_widths.append(max(min_seg_width, fm.horizontalAdvance(opt) + 24))
        self.setFixedSize(sum(self._seg_widths) + pad * 2 + 2, height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def current(self) -> str:
        return self._current

    def set_current(self, value: str, emit: bool = True) -> None:
        if value not in self._options or value == self._current:
            return
        self._current = value
        self.update()
        if emit:
            self.changed.emit(value)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            x = event.position().x() - self._pad
            acc = 0
            for opt, width in zip(self._options, self._seg_widths):
                if acc <= x < acc + width:
                    self.set_current(opt)
                    break
                acc += width
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        outer = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        p.setPen(QPen(qc("#26313D"), 1.0))
        p.setBrush(qc("#1C2630"))
        radius = 8.0
        p.drawRoundedRect(outer, radius, radius)
        f = font(self._font_px, 600)
        p.setFont(f)
        x = self._pad + 1.0
        for opt, width in zip(self._options, self._seg_widths):
            seg = QRectF(x, self._pad, width, self.height() - self._pad * 2)
            selected = opt == self._current
            if selected:
                if self._accent == "teal":
                    p.setPen(QPen(qc("#3B8F8B"), 1.0))
                    p.setBrush(qc("#235054"))
                    p.drawRoundedRect(seg.adjusted(0.5, 0.5, -0.5, -0.5), 6.0, 6.0)
                    p.setPen(qc("#EAF7F6"))
                else:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(qc("#344352"))
                    p.drawRoundedRect(seg, 6.5, 6.5)
                    p.setPen(qc(TEXT))
            else:
                p.setPen(qc(MUTED))
            p.drawText(seg, int(Qt.AlignmentFlag.AlignCenter), opt)
            x += width
        p.end()


# --------------------------------------------------------------------------- #
#  Flat text button + RAM buffer badge                                         #
# --------------------------------------------------------------------------- #
class TextButton(QAbstractButton):
    """Borderless text-only button (e.g. ``Select Safe``)."""

    def __init__(
        self,
        text: str,
        *,
        color: str = "#5EEAD4",
        hover_color: str = "#99F6E4",
        disabled_color: str = "#5C6C7A",
        font_px: float = 14.0,
        weight: int = 550,
        padding: int = 8,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setText(text)
        self._color = color
        self._hover_color = hover_color
        self._disabled_color = disabled_color
        self._font_px = font_px
        self._weight = weight
        self._padding = padding
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def _font(self):
        return font(self._font_px, self._weight)

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self._font())
        return QSize(fm.horizontalAdvance(self.text()) + self._padding * 2, 34)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            self.update()

    def enterEvent(self, event: QEvent) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        enabled = self.isEnabled()
        if not enabled:
            color = qc(self._disabled_color)
        elif self.isDown():
            color = qc(self._color)
        elif self.underMouse():
            color = qc(self._hover_color)
        else:
            color = qc(self._color)
        p.setFont(self._font())
        p.setPen(color)
        p.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter), self.text())
        p.end()


class BufferBadge(QWidget):
    """Live top-bar pill: ``RAM Buffer Safe (+X.X GB)``.

    Headroom is ``available - swap_used``.  The state is safe only when the
    machine still has more than 512 MiB free after covering all used swap.
    """

    size_changed = pyqtSignal()
    SAFETY_MARGIN_BYTES = 512 * 1024 * 1024

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._available: float | None = None
        self._swap_used = 0.0
        self._headroom = 0.0
        self._safe: bool | None = None
        self._text = "RAM Buffer …"
        self.setFixedHeight(30)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def _font(self):
        return font(13.5, 600, tabular=True)

    def set_memory(self, available_bytes: float, swap_used_bytes: float) -> None:
        self._available = float(available_bytes)
        self._swap_used = float(swap_used_bytes)
        headroom = self._available - self._swap_used
        safe = self._available > self._swap_used + self.SAFETY_MARGIN_BYTES
        gb = abs(headroom) / (1024 ** 3)
        sign = "+" if headroom >= 0 else "-"
        if safe:
            text = f"RAM Buffer Safe ({sign}{gb:.1f} GB)"
        else:
            text = f"RAM Buffer Tight ({sign}{gb:.1f} GB)"
        self._headroom = headroom
        if safe != self._safe or text != self._text:
            self._safe = safe
            self._text = text
            self.updateGeometry()
            self.update()
            self.size_changed.emit()

    def is_safe(self) -> bool | None:
        """True/False once telemetry arrived, ``None`` before the first sample."""
        return self._safe

    def text(self) -> str:
        return self._text

    def headroom_bytes(self) -> float:
        return self._headroom

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self._font())
        return QSize(27 + fm.horizontalAdvance(self._text) + 13, 30)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        if self._safe is None:
            bg, border, dot, text = "#1B242E", "#2E3A47", "#7E8C9C", "#A7B4C3"
        elif self._safe:
            bg, border, dot, text = "#11291F", "#2C6B4A", "#34D97A", "#8FE6C2"
        else:
            bg, border, dot, text = "#2E2118", "#8A5A1B", "#F6AD55", "#F6C177"
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        p.setPen(QPen(qc(border), 1.0))
        p.setBrush(qc(bg))
        p.drawRoundedRect(rect, 8.0, 8.0)
        cy = self.height() / 2.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(dot, 0.20))
        p.drawEllipse(QRectF(11.0, cy - 7.0, 14.0, 14.0))
        p.setBrush(qc(dot))
        p.drawEllipse(QRectF(15.0, cy - 3.0, 6.0, 6.0))
        p.setFont(self._font())
        p.setPen(qc(text))
        p.drawText(
            QRectF(27.0, 0.0, self.width() - 38.0, self.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._text,
        )
        p.end()


# --------------------------------------------------------------------------- #
#  Toast                                                                       #
# --------------------------------------------------------------------------- #
class Toast(QWidget):
    """Floating notification card shown above the dashboard after an action."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._message = ""
        self._kind = "success"
        self._font = font(13.5, 550)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(34)
        shadow.setOffset(0, 8)
        shadow.setColor(qc("#000000", 0.55))
        self.setGraphicsEffect(shadow)
        self.hide()

    def message(self) -> str:
        return self._message

    def show_message(self, text: str, kind: str = "success", duration_ms: int = 3200) -> None:
        self._message = text
        self._kind = kind
        fm = QFontMetrics(self._font)
        width = min(760, fm.horizontalAdvance(text) + 86)
        self.setFixedSize(max(280, width), 46)
        self._timer.start(duration_ms)
        self.reposition()
        self.show()
        self.raise_()
        self.update()

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        x = (parent.width() - self.width()) // 2
        y = parent.height() - 88
        self.move(x, y)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        r = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        accent = GREEN if self._kind == "success" else RED if self._kind == "error" else AMBER
        bg = qc("#17222B")
        p.setPen(QPen(qc(accent, 0.55), 1.0))
        p.setBrush(bg)
        p.drawRoundedRect(r, 11, 11)
        # leading icon disc
        cy = self.height() / 2.0
        cx = 26.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(accent, 0.16))
        p.drawEllipse(QRectF(cx - 12, cy - 12, 24, 24))
        icon = "check" if self._kind == "success" else "warning"
        draw_named(p, QRectF(cx - 8, cy - 8, 16, 16), icon, qc(accent), 2.0)
        p.setFont(self._font)
        p.setPen(qc("#E9EFF5"))
        p.drawText(
            QRectF(48, 0, self.width() - 62, self.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._message,
        )
        p.end()
