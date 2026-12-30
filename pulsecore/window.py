"""Main window: frameless chrome, left sidebar, top bar and page wiring."""

from __future__ import annotations

import os
import signal

from PyQt6.QtCore import QPoint, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFontMetrics, QKeySequence, QPainter, QPen, QShortcut
from PyQt6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QMenu,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .icons import draw_named
from .memory_page import MemoryPage
from .pages import GpuPage, MonitorPage, ProcessesPage, SettingsPage
from .process_table import ForceStopPopup
from .telemetry import ProcInfo, Sample, TelemetryService
from .theme import BG, SIDEBAR_BG, TEXT, TOPBAR_BG, font, qc
from .widgets import BufferBadge, CircleButton, FlatIconButton, PillButton, Toast


# --------------------------------------------------------------------------- #
#  Sidebar                                                                     #
# --------------------------------------------------------------------------- #
class SidebarButton(QAbstractButton):
    """Stacked icon + label navigation button with teal active state."""

    def __init__(self, icon: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._icon = icon
        self._label = label
        self._active = False
        self.setFixedSize(52, 64)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def set_active(self, active: bool) -> None:
        if self._active != active:
            self._active = active
            self.update()

    def sizeHint(self):  # noqa: N802
        return self.size()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        if self._active:
            p.setPen(QPen(qc("#3BB8AE", 0.9), 1.1))
            p.setBrush(qc("#1A3336"))
            p.drawRoundedRect(rect, 10.0, 10.0)
        elif self.underMouse():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc("#18212A"))
            p.drawRoundedRect(rect, 10.0, 10.0)

        icon_color = "#4FD1C5" if self._active else ("#A8B5C4" if self.underMouse() else "#7E8C9C")
        draw_named(p, QRectF(15.0, 10.0, 22.0, 22.0), self._icon, icon_color, 1.9)

        label_color = "#5EEAD4" if self._active else ("#AAB7C6" if self.underMouse() else "#8492A2")
        p.setFont(font(10.5, 550))
        p.setPen(qc(label_color))
        p.drawText(
            QRectF(0.0, 38.0, self.width(), 18.0),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
            self._label,
        )
        p.end()


class Sidebar(QWidget):
    page_selected = pyqtSignal(str)
    toggle_requested = pyqtSignal()

    NAV_ITEMS = [
        ("monitor", "monitor_heart", "Monitor"),
        ("processes", "clipboard", "Processes"),
        ("memory", "memory_chip", "Memory"),
        ("gpu", "gpu_board", "GPU"),
        ("settings", "gear", "Settings"),
    ]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(64)
        self._buttons: dict[str, SidebarButton] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 11, 6, 10)
        lay.setSpacing(0)

        self.hamburger = FlatIconButton("hamburger", size=40, icon_size=18, color="#A9B7C6", hover_bg="#18222B", radius=9, parent=self)
        self.hamburger.setToolTip("Toggle sidebar")
        self.hamburger.clicked.connect(self.toggle_requested.emit)
        lay.addWidget(self.hamburger, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(35)

        for key, icon, label in self.NAV_ITEMS:
            btn = SidebarButton(icon, label, self)
            btn.clicked.connect(lambda _=False, k=key: self.page_selected.emit(k))
            self._buttons[key] = btn
            lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignHCenter)
            lay.addSpacing(17)

        lay.addStretch(1)
        self.gear_button = FlatIconButton("gear", size=40, icon_size=22, color="#8997A7", hover_bg="#18222B", radius=9, parent=self)
        self.gear_button.setToolTip("Settings")
        self.gear_button.clicked.connect(lambda: self.page_selected.emit("settings"))
        lay.addWidget(self.gear_button, 0, Qt.AlignmentFlag.AlignHCenter)

    def set_active(self, key: str) -> None:
        for k, btn in self._buttons.items():
            btn.set_active(k == key)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), qc(SIDEBAR_BG))
        p.setPen(QPen(qc("#18212A"), 1.0))
        p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        p.end()


# --------------------------------------------------------------------------- #
#  Top bar                                                                     #
# --------------------------------------------------------------------------- #
class TopBar(QWidget):
    stop_clicked = pyqtSignal()
    force_clicked = pyqtSignal()
    unload_ai_clicked = pyqtSignal()
    menu_clicked = pyqtSignal()
    minimize_clicked = pyqtSignal()
    maximize_clicked = pyqtSignal()
    close_clicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(46)
        self._interval_text = "1.5s"
        self._mode = "default"
        self._drag_offset: QPoint | None = None

        self.stop_button = PillButton(
            "Stop", "amber", "stop_square", height=30, font_px=13.5, weight=600,
            padding=14, icon_size=12, radius=8, parent=self,
        )
        self.force_button = PillButton(
            "Force Stop", "red", "exclamation", height=30, font_px=13.5, weight=600,
            padding=14, icon_size=14, radius=8, parent=self,
        )
        self.stop_button.setEnabled(False)
        self.force_button.setEnabled(False)

        # Memory-page controls (shown in place of Stop / Force Stop).
        self.buffer_badge = BufferBadge(self)
        self.buffer_badge.size_changed.connect(self._layout_controls)
        self.unload_button = PillButton(
            "Unload AI", "teal", "ai_chip", height=30, font_px=13.5, weight=600,
            padding=13, icon_size=14, radius=8, parent=self,
        )
        self.unload_button.setToolTip("Stop loaded ollama models and llama-server processes")
        self.unload_button.clicked.connect(self.unload_ai_clicked.emit)
        self.buffer_badge.hide()
        self.unload_button.hide()

        self.menu_button = FlatIconButton("hamburger", size=30, icon_size=17, color="#9DABBA", hover_bg="#1C2732", radius=7, parent=self)
        self.menu_button.setToolTip("Menu")
        self.min_button = CircleButton("minus", parent=self)
        self.max_button = CircleButton("maximize", parent=self)
        self.close_button = CircleButton("close", "close", parent=self)
        self.min_button.setToolTip("Minimize")
        self.max_button.setToolTip("Maximize")
        self.close_button.setToolTip("Close")

        self.stop_button.clicked.connect(self.stop_clicked.emit)
        self.force_button.clicked.connect(self.force_clicked.emit)
        self.menu_button.clicked.connect(self.menu_clicked.emit)
        self.min_button.clicked.connect(self.minimize_clicked.emit)
        self.max_button.clicked.connect(self.maximize_clicked.emit)
        self.close_button.clicked.connect(self.close_clicked.emit)

    def set_interval(self, interval_ms: int) -> None:
        self._interval_text = f"{interval_ms / 1000.0:.1f}s"
        self.update()

    def set_actions_enabled(self, enabled: bool) -> None:
        self.stop_button.setEnabled(enabled)
        self.force_button.setEnabled(enabled)
        tip = "" if enabled else "Select a stoppable process to enable this action"
        self.stop_button.setToolTip(tip)
        self.force_button.setToolTip(tip)

    def set_mode(self, mode: str) -> None:
        """``"memory"`` swaps Stop / Force Stop for the RAM badge + Unload AI."""
        mode = "memory" if mode == "memory" else "default"
        if mode == self._mode:
            return
        self._mode = mode
        memory = mode == "memory"
        self.stop_button.setVisible(not memory)
        self.force_button.setVisible(not memory)
        self.buffer_badge.setVisible(memory)
        self.unload_button.setVisible(memory)
        self._layout_controls()

    def set_ai_busy(self, busy: bool) -> None:
        self.unload_button.setText("Unloading…" if busy else "Unload AI")
        self.unload_button.setEnabled(not busy)
        self._layout_controls()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._layout_controls()

    def _layout_controls(self) -> None:
        w, h = self.width(), self.height()
        if w <= 1:
            return
        close_w = self.close_button.width()
        x = w - 10 - close_w
        self.close_button.move(x, (h - close_w) // 2)
        x -= 8 + self.max_button.width()
        self.max_button.move(x, (h - self.max_button.height()) // 2)
        x -= 8 + self.min_button.width()
        self.min_button.move(x, (h - self.min_button.height()) // 2)
        x -= 10 + self.menu_button.width()
        self.menu_button.move(x, (h - self.menu_button.height()) // 2)

        if self._mode == "memory":
            uw, uh = self.unload_button.sizeHint().width(), self.unload_button.height()
            ux = x - 14 - uw
            self.unload_button.resize(uw, uh)
            self.unload_button.move(ux, (h - uh) // 2)
            bw, bh = self.buffer_badge.sizeHint().width(), self.buffer_badge.height()
            bx = ux - 8 - bw
            self.buffer_badge.resize(bw, bh)
            self.buffer_badge.move(bx, (h - bh) // 2)
            return

        fw, fh = self.force_button.sizeHint().width(), self.force_button.height()
        fx = x - 18 - fw
        self.force_button.move(fx, (h - fh) // 2)
        sw, sh = self.stop_button.sizeHint().width(), self.stop_button.height()
        sx = fx - 8 - sw
        self.stop_button.move(sx, (h - sh) // 2)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            window = self.window()
            handle = window.windowHandle() if window is not None else None
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
            self._drag_offset = event.globalPosition().toPoint() - window.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.window().move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.maximize_clicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        w, h = float(self.width()), float(self.height())
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        p.setPen(QPen(qc("#1B242D"), 1.0))
        p.setBrush(qc(TOPBAR_BG))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 10.0, 10.0)

        # Left: pulse badge + wordmark
        draw_named(p, QRectF(14.0, 9.0, 28.0, 28.0), "pulse_logo", "#4FD1C5", 2.0)
        p.setFont(font(22.5, 600))
        p.setPen(qc("#BFCAD6"))
        p.drawText(
            QRectF(50.0, 0.0, 100.0, h),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            "pulse",
        )

        # Centre: PulseMon  ●  1.5s
        title = "PulseMon"
        interval = self._interval_text
        f_title = font(15.5, 600)
        f_interval = font(14.0, 450, tabular=True)
        fm_title = QFontMetrics(f_title)
        fm_interval = QFontMetrics(f_interval)
        tw = fm_title.horizontalAdvance(title)
        iw = fm_interval.horizontalAdvance(interval)
        dot = 8.0
        gap1, gap2 = 9.0, 9.0
        total = tw + gap1 + dot + gap2 + iw
        x = w / 2.0 - total / 2.0
        cy = h / 2.0

        p.setFont(f_title)
        p.setPen(qc(TEXT))
        p.drawText(
            QRectF(x, 0.0, tw + 4.0, h),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            title,
        )
        dot_cx = x + tw + gap1 + dot / 2.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc("#22C55E", 0.20))
        p.drawEllipse(QRectF(dot_cx - 7.0, cy - 7.0, 14.0, 14.0))
        p.setBrush(qc("#34D97A"))
        p.drawEllipse(QRectF(dot_cx - dot / 2.0, cy - dot / 2.0, dot, dot))
        p.setFont(f_interval)
        p.setPen(qc("#93A1B2"))
        p.drawText(
            QRectF(x + tw + gap1 + dot + gap2, 0.0, iw + 6.0, h),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            interval,
        )
        p.end()


# --------------------------------------------------------------------------- #
#  Main window                                                                 #
# --------------------------------------------------------------------------- #
class MainWindow(QMainWindow):
    def __init__(self, interval_ms: int = 1500) -> None:
        super().__init__()
        self._interval_ms = interval_ms
        self._sample: Sample | None = None
        self._page_key = "monitor"

        self.setWindowTitle("PulseMon")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setMinimumSize(1240, 720)
        self.resize(1369, 768)
        self.setStyleSheet(
            """
            QToolTip {
                background-color: #1B242E;
                color: #DCE5EE;
                border: 1px solid #2F3D4C;
                border-radius: 4px;
                padding: 5px 8px;
                font-size: 12px;
            }
            """
        )

        root = QWidget(self)
        root.setObjectName("root")
        root.setStyleSheet(f"#root {{ background-color: {BG}; }}")
        self.setCentralWidget(root)

        root_lay = QHBoxLayout(root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        self.sidebar = Sidebar(root)
        root_lay.addWidget(self.sidebar)

        self._main = QWidget(root)
        main_lay = QVBoxLayout(self._main)
        main_lay.setContentsMargins(24, 16, 24, 10)
        main_lay.setSpacing(0)

        self.topbar = TopBar(self._main)
        self.topbar.set_interval(interval_ms)
        main_lay.addWidget(self.topbar)
        main_lay.addSpacing(22)

        self.stack = QStackedWidget(self._main)
        self.stack.setStyleSheet("QStackedWidget { background: transparent; border: none; }")
        main_lay.addWidget(self.stack, 1)
        root_lay.addWidget(self._main, 1)

        self.monitor_page = MonitorPage(self.stack)
        self.processes_page = ProcessesPage(self.stack)
        self.memory_page = MemoryPage(self.stack)
        self.gpu_page = GpuPage(self.stack)
        self.settings_page = SettingsPage(self.stack)
        self._pages: dict[str, QWidget] = {
            "monitor": self.monitor_page,
            "processes": self.processes_page,
            "memory": self.memory_page,
            "gpu": self.gpu_page,
            "settings": self.settings_page,
        }
        for page in self._pages.values():
            self.stack.addWidget(page)

        self.toast = Toast(self)
        self.popup = ForceStopPopup(self)

        self._service = TelemetryService(interval_ms, self)
        self._service.sample_ready.connect(self._on_sample)
        self._service.error.connect(self._on_telemetry_error)

        self._wire_signals()
        self.set_page("monitor")
        self._center_on_screen()

    # ------------------------------------------------------------------ setup
    def _wire_signals(self) -> None:
        self.sidebar.page_selected.connect(self.set_page)
        self.sidebar.toggle_requested.connect(self.toggle_sidebar)

        self.topbar.stop_clicked.connect(self._on_top_stop)
        self.topbar.force_clicked.connect(self._on_top_force)
        self.topbar.menu_clicked.connect(self._show_menu)
        self.topbar.minimize_clicked.connect(self.showMinimized)
        self.topbar.maximize_clicked.connect(self._toggle_maximize)
        self.topbar.close_clicked.connect(self.close)

        for card in (self.monitor_page.process_card, self.processes_page.process_card):
            card.stop_requested.connect(self._stop_process)
            card.force_requested.connect(self._confirm_force)
            card.selection_changed.connect(self._on_selection_changed)

        self.popup.confirmed.connect(self._kill_process)
        self.settings_page.interval_changed.connect(self._set_interval)

        self.topbar.unload_ai_clicked.connect(self._on_top_unload_ai)
        self.memory_page.toast_requested.connect(self.toast.show_message)
        self.memory_page.refresh_requested.connect(self._refresh_now)
        self.memory_page.ai_busy_changed.connect(self.topbar.set_ai_busy)

        for seq, slot in (("F5", self._refresh_now), ("Ctrl+Q", self.close)):
            shortcut = QShortcut(QKeySequence(seq), self)
            shortcut.activated.connect(slot)

    def _center_on_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        width = min(self.width(), max(self.minimumWidth(), avail.width() - 24))
        height = min(self.height(), max(self.minimumHeight(), avail.height() - 24))
        self.resize(width, height)
        x = avail.x() + (avail.width() - width) // 2
        y = avail.y() + max(0, (avail.height() - height) // 2)
        self.move(x, y)

    # ------------------------------------------------------------- navigation
    def set_page(self, key: str) -> None:
        if key not in self._pages:
            return
        self._page_key = key
        self.stack.setCurrentWidget(self._pages[key])
        self.sidebar.set_active(key)
        self.topbar.set_mode("memory" if key == "memory" else "default")
        self.memory_page.set_active(key == "memory")
        if self.popup.isVisible():
            self.popup._proc = None
            self.popup.hide()
        if key == "gpu" and self._sample is not None:
            self.gpu_page.update_sample(self._sample)
        if key == "memory" and self._sample is not None:
            self.memory_page.update_sample(self._sample)
        self._sync_actions()

    def toggle_sidebar(self) -> None:
        self.sidebar.setVisible(not self.sidebar.isVisible())
        QTimer.singleShot(0, self._reposition_overlays)

    def _active_card(self):
        if self._page_key == "monitor":
            return self.monitor_page.process_card
        if self._page_key == "processes":
            return self.processes_page.process_card
        return None

    def _sync_actions(self) -> None:
        card = self._active_card()
        proc = card.selected_process() if card is not None else None
        enabled = bool(proc is not None and not proc.protected)
        self.topbar.set_actions_enabled(enabled)
        if card is not None and proc is not None and proc.protected:
            tip = "Protected processes cannot be stopped"
            self.topbar.stop_button.setToolTip(tip)
            self.topbar.force_button.setToolTip(tip)

    def _on_selection_changed(self, proc: ProcInfo | None) -> None:
        if self.popup.isVisible():
            self.popup._proc = None
            self.popup.hide()
        self._sync_actions()

    # -------------------------------------------------------------- telemetry
    def _on_sample(self, sample: Sample) -> None:
        self._sample = sample
        self.monitor_page.update_sample(sample)
        self.processes_page.update_sample(sample)
        self.memory_page.update_sample(sample)
        self.gpu_page.update_sample(sample)
        self.topbar.buffer_badge.set_memory(sample.mem_available_bytes, sample.swap_used_bytes)
        self._sync_actions()

    def _on_telemetry_error(self, message: str) -> None:
        # Keep the dashboard alive; surface a single concise toast.
        if not self.toast.isVisible():
            self.toast.show_message(f"Telemetry error: {message}", "error")

    def _refresh_now(self) -> None:
        if self._service.isRunning():
            self._service.refresh_now()

    def _set_interval(self, ms: int) -> None:
        self._interval_ms = ms
        self.topbar.set_interval(ms)
        self._service.set_interval_ms(ms)

    # ---------------------------------------------------------- stop actions
    def _on_top_stop(self) -> None:
        card = self._active_card()
        if card is None:
            return
        proc = card.selected_process()
        if proc is not None and not proc.protected:
            self._stop_process(proc)

    def _on_top_force(self) -> None:
        card = self._active_card()
        if card is None:
            return
        proc = card.selected_process()
        if proc is not None and not proc.protected:
            self._confirm_force(proc)

    def _on_top_unload_ai(self) -> None:
        self.memory_page.unload_ai(None)

    def _stop_process(self, proc: ProcInfo) -> None:
        if proc.protected:
            return
        try:
            os.kill(proc.pid, signal.SIGTERM)
            self.toast.show_message(f"SIGTERM sent to {proc.name} (PID {proc.pid})", "success")
        except ProcessLookupError:
            self.toast.show_message(f"{proc.name} (PID {proc.pid}) is no longer running", "error")
        except PermissionError:
            self.toast.show_message(f"Permission denied: cannot stop {proc.name} (PID {proc.pid})", "error")
        except OSError as exc:
            self.toast.show_message(f"Could not stop {proc.name}: {exc.strerror or exc}", "error")
        self._service.refresh_now()

    def _confirm_force(self, proc: ProcInfo) -> None:
        if proc.protected:
            return
        self.popup.ask(proc)

    def _kill_process(self, proc: ProcInfo) -> None:
        if proc.protected:
            return
        try:
            os.kill(proc.pid, signal.SIGKILL)
            self.toast.show_message(f"SIGKILL sent to {proc.name} (PID {proc.pid})", "success")
        except ProcessLookupError:
            self.toast.show_message(f"{proc.name} (PID {proc.pid}) is no longer running", "error")
        except PermissionError:
            self.toast.show_message(f"Permission denied: cannot kill {proc.name} (PID {proc.pid})", "error")
        except OSError as exc:
            self.toast.show_message(f"Could not kill {proc.name}: {exc.strerror or exc}", "error")
        self._service.refresh_now()

    # ---------------------------------------------------------- window chrome
    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _show_menu(self) -> None:
        menu = QMenu(self)
        menu.setWindowFlags(
            menu.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint
        )
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        menu.setStyleSheet(
            """
            QMenu {
                background-color: #151C23;
                border: 1px solid #2B3744;
                border-radius: 8px;
                padding: 6px;
                color: #E6EDF4;
                font-size: 13px;
            }
            QMenu::item { padding: 7px 28px 7px 12px; border-radius: 5px; background: transparent; }
            QMenu::item:selected { background-color: #22313B; }
            QMenu::separator { height: 1px; background: #26313D; margin: 5px 4px; }
            """
        )
        act_refresh = menu.addAction("Refresh now")
        act_refresh.setShortcut(QKeySequence("F5"))
        act_refresh.triggered.connect(self._refresh_now)
        act_sidebar = menu.addAction("Toggle sidebar")
        act_sidebar.triggered.connect(self.toggle_sidebar)
        menu.addSeparator()
        act_about = menu.addAction("About PulseMon")
        act_about.triggered.connect(
            lambda: self.toast.show_message("PulseMon 1.0.0 — live telemetry via psutil + nvidia-smi", "info")
        )
        menu.addSeparator()
        act_quit = menu.addAction("Quit")
        act_quit.setShortcut(QKeySequence("Ctrl+Q"))
        act_quit.triggered.connect(self.close)
        pos = self.topbar.menu_button.mapToGlobal(
            QPoint(self.topbar.menu_button.width() - 170, self.topbar.menu_button.height() + 8)
        )
        menu.exec(pos)

    def _reposition_overlays(self) -> None:
        if self.popup.isVisible():
            self.popup.reposition()
        if self.toast.isVisible():
            self.toast.reposition()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._reposition_overlays()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape and self.popup.isVisible():
            self.popup._on_cancel()
            event.accept()
            return
        super().keyPressEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._service.isRunning():
            self._service.start()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._service.stop()
        self._service.wait(2500)
        self.memory_page.shutdown()
        super().closeEvent(event)
