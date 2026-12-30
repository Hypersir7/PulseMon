"""Stacked pages: Monitor (the main mockup), Processes, GPU and Settings."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .cards import CpuCard, GpuCard, MemoryCard
from .icons import app_pixmap, make_icon
from .process_table import ProcessCard
from .telemetry import Sample
from .theme import (
    CARD_BORDER,
    GREEN,
    MUTED,
    TEXT,
    TEXT_SOFT,
    font,
)
from .widgets import Card, SegmentedToggle


def _label(text: str, size: float, weight: int, color: str, parent=None) -> QLabel:
    lab = QLabel(text, parent)
    lab.setFont(font(size, weight))
    lab.setStyleSheet(f"color: {color}; background: transparent;")
    return lab


# --------------------------------------------------------------------------- #
#  Monitor page                                                                #
# --------------------------------------------------------------------------- #
class MonitorPage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(18)
        self.cpu_card = CpuCard(self)
        self.memory_card = MemoryCard(self)
        self.gpu_card = GpuCard(self)
        row.addWidget(self.cpu_card, 100)
        row.addWidget(self.memory_card, 103)
        row.addWidget(self.gpu_card, 106)
        layout.addLayout(row)

        self.process_card = ProcessCard("Top Memory Processes", limit=60, parent=self)
        self.process_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.process_card, 1)

    def update_sample(self, sample: Sample) -> None:
        self.cpu_card.set_sample(sample)
        self.memory_card.set_sample(sample)
        self.gpu_card.set_sample(sample)
        self.process_card.set_data(sample.processes)


# --------------------------------------------------------------------------- #
#  Processes page (full list)                                                  #
# --------------------------------------------------------------------------- #
class ProcessesPage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.process_card = ProcessCard("All Processes", limit=150, parent=self)
        layout.addWidget(self.process_card, 1)

    def update_sample(self, sample: Sample) -> None:
        self.process_card.set_data(sample.processes)


# --------------------------------------------------------------------------- #
#  GPU page                                                                    #
# --------------------------------------------------------------------------- #
class _StatTile(QFrame):
    def __init__(self, title: str, parent=None) -> None:
        super().__init__(parent)
        self.setStyleSheet(
            f"QFrame {{ background-color: #10171D; border: 1px solid #1F2A34; border-radius: 8px; }}"
        )
        self.setMinimumHeight(98)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 13, 16, 13)
        lay.setSpacing(2)
        self._title = _label(title.upper(), 11.5, 600, "#7E8D9E", self)
        self._title.setStyleSheet("color: #7E8D9E; background: transparent; border: none; letter-spacing: 1px;")
        self._value = _label("—", 25.0, 600, TEXT, self)
        self._value.setStyleSheet(f"color: {TEXT}; background: transparent; border: none;")
        self._sub = _label("", 12.5, 450, MUTED, self)
        self._sub.setStyleSheet(f"color: {MUTED}; background: transparent; border: none;")
        lay.addWidget(self._title)
        lay.addWidget(self._value)
        lay.addWidget(self._sub)
        lay.addStretch(1)

    def set(self, value: str, sub: str = "") -> None:
        self._value.setText(value)
        self._sub.setText(sub)


class _GpuAppRow(QFrame):
    def __init__(self, name: str, pid: int, mib: float, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(46)
        self.setStyleSheet(
            f"QFrame {{ background-color: #121A21; border: 1px solid #1E2832; border-radius: 8px; }}"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 16, 0)
        lay.setSpacing(12)
        icon = QLabel(self)
        icon.setFixedSize(24, 24)
        icon.setPixmap(app_pixmap(name, 48).scaled(24, 24, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        icon.setStyleSheet("background: transparent; border: none;")
        lay.addWidget(icon)
        name_label = _label(name, 15.0, 500, TEXT, self)
        name_label.setStyleSheet(f"color: {TEXT}; background: transparent; border: none;")
        lay.addWidget(name_label)
        pid_label = _label(f"PID {pid}", 13.0, 450, "#7F8E9E", self)
        pid_label.setStyleSheet("color: #7F8E9E; background: transparent; border: none;")
        lay.addWidget(pid_label)
        lay.addStretch(1)
        mem_label = _label(f"{round(mib)} MiB", 14.0, 500, "#C1CCD8", self)
        mem_label.setFont(font(14.0, 500, tabular=True))
        mem_label.setStyleSheet("color: #C1CCD8; background: transparent; border: none;")
        lay.addWidget(mem_label)


class GpuPage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(18)

        overview = Card(self)
        ov = QVBoxLayout(overview)
        ov.setContentsMargins(26, 22, 26, 24)
        ov.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(10)
        ic = QLabel(overview)
        ic.setPixmap(make_icon("nvidia", "#76B900", 28).pixmap(28, 28))
        ic.setStyleSheet("background: transparent; border: none;")
        head.addWidget(ic)
        self._title = _label("GPU Overview", 20.5, 600, TEXT, overview)
        head.addWidget(self._title)
        head.addStretch(1)
        self._live = _label("●  live • nvidia-smi", 13.0, 500, GREEN, overview)
        self._live.setStyleSheet(f"color: {GREEN}; background: transparent; border: none;")
        head.addWidget(self._live)
        ov.addLayout(head)
        ov.addSpacing(8)
        self._device = _label("Detecting NVIDIA GPU…", 25.0, 600, TEXT, overview)
        ov.addWidget(self._device)
        self._driver = _label("", 13.5, 450, MUTED, overview)
        ov.addWidget(self._driver)
        ov.addSpacing(14)

        tiles = QHBoxLayout()
        tiles.setSpacing(14)
        self._tile_temp = _StatTile("Temperature", overview)
        self._tile_util = _StatTile("Utilization", overview)
        self._tile_vram = _StatTile("VRAM used", overview)
        self._tile_apps = _StatTile("Compute processes", overview)
        for tile in (self._tile_temp, self._tile_util, self._tile_vram, self._tile_apps):
            tiles.addWidget(tile, 1)
        ov.addLayout(tiles)
        root.addWidget(overview)

        procs = Card(self)
        pl = QVBoxLayout(procs)
        pl.setContentsMargins(26, 22, 26, 22)
        pl.setSpacing(8)
        pl.addWidget(_label("GPU Compute Processes", 20.0, 600, TEXT, procs))
        note = _label("Live output of nvidia-smi --query-compute-apps (pid, process_name, used_memory).", 13.5, 450, MUTED, procs)
        note.setWordWrap(True)
        pl.addWidget(note)
        pl.addSpacing(6)
        self._apps_layout = QVBoxLayout()
        self._apps_layout.setSpacing(8)
        pl.addLayout(self._apps_layout)
        pl.addStretch(1)
        root.addWidget(procs, 1)
        self._last_apps_key: tuple = ()

    def update_sample(self, sample: Sample) -> None:
        gpu = sample.gpu
        if not gpu.available:
            self._device.setText("NVIDIA GPU unavailable")
            self._driver.setText("nvidia-smi could not be queried on this system.")
            self._live.setText("●  offline")
            self._live.setStyleSheet("color: #8E9BAB; background: transparent; border: none;")
            self._tile_temp.set("—")
            self._tile_util.set("—")
            self._tile_vram.set("—", "MiB")
            self._tile_apps.set("0", "processes")
            self._set_apps(())
            return
        self._device.setText(gpu.name)
        self._driver.setText(f"NVIDIA driver {gpu.driver}" if gpu.driver else "NVIDIA GPU")
        self._live.setText("●  live • nvidia-smi")
        self._live.setStyleSheet(f"color: {GREEN}; background: transparent; border: none;")
        self._tile_temp.set(f"{round(gpu.temp_c)}°C" if gpu.temp_c is not None else "—", "GPU die sensor")
        self._tile_util.set(f"{round(gpu.util_percent)}%", "GPU engine utilization")
        pct = (gpu.mem_used_mib / gpu.mem_total_mib * 100.0) if gpu.mem_total_mib else 0.0
        self._tile_vram.set(f"{round(gpu.mem_used_mib)} MiB", f"of {round(gpu.mem_total_mib)} MiB ({pct:.0f}%)")
        self._tile_apps.set(str(len(gpu.apps)), "active compute apps")
        self._set_apps(gpu.apps)

    def _set_apps(self, apps) -> None:
        key = tuple((a.pid, round(a.used_mib, 1), a.name) for a in apps)
        if key == self._last_apps_key:
            return
        self._last_apps_key = key
        while self._apps_layout.count():
            item = self._apps_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        if not apps:
            empty = _label("No active GPU compute processes. When an application uses CUDA or OptiX compute it will appear here with its VRAM usage.", 13.5, 450, MUTED)
            empty.setWordWrap(True)
            empty.setMinimumHeight(44)
            self._apps_layout.addWidget(empty)
            return
        for app in apps[:12]:
            self._apps_layout.addWidget(_GpuAppRow(app.name, app.pid, app.used_mib))


# --------------------------------------------------------------------------- #
#  Settings page                                                               #
# --------------------------------------------------------------------------- #
class SettingsPage(QWidget):
    interval_changed = pyqtSignal(int)

    _INTERVALS = [("1.0s", 1000), ("1.5s", 1500), ("2.0s", 2000), ("3.0s", 3000)]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(18)

        card = Card(self)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(28, 24, 28, 26)
        lay.setSpacing(8)
        lay.addWidget(_label("Settings", 20.5, 600, TEXT, card))
        desc = _label("PulseMon samples live telemetry from psutil and nvidia-smi. Nothing leaves your machine.", 13.5, 450, MUTED, card)
        desc.setWordWrap(True)
        lay.addWidget(desc)
        lay.addSpacing(14)

        lay.addWidget(_label("Refresh interval", 15.5, 600, TEXT, card))
        note = _label("How often CPU, memory, GPU and process data are polled. The interval shown in the top bar updates immediately.", 13.0, 450, MUTED, card)
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addSpacing(8)
        self._toggle = SegmentedToggle([k for k, _ in self._INTERVALS], "1.5s", height=38, font_px=14.0, min_seg_width=62, pad=3, parent=card)
        self._toggle.changed.connect(self._on_interval)
        lay.addWidget(self._toggle)
        lay.addSpacing(14)

        divider = QFrame(card)
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background-color: {CARD_BORDER}; border: none;")
        lay.addWidget(divider)
        lay.addSpacing(12)

        lay.addWidget(_label("Process protection", 15.5, 600, TEXT, card))
        prot = _label(
            "Rows marked Protected cannot be stopped. This covers root-owned and system processes "
            "(systemd, gnome-shell, Xorg, opencode and PulseMon's own process tree). Stop buttons are disabled "
            "while a protected row is selected, and Force Stop is blocked for it.",
            13.0, 450, TEXT_SOFT, card,
        )
        prot.setWordWrap(True)
        prot.setStyleSheet(f"color: {TEXT_SOFT}; background: transparent; line-height: 150%;")
        lay.addWidget(prot)
        lay.addSpacing(8)

        root.addWidget(card)

        about = Card(self)
        al = QVBoxLayout(about)
        al.setContentsMargins(28, 22, 28, 24)
        al.setSpacing(6)
        al.addWidget(_label("About PulseMon", 16.5, 600, TEXT, about))
        ver = _label("PulseMon 1.0.0 — PyQt6 desktop monitor with real live telemetry.", 13.0, 450, MUTED, about)
        ver.setWordWrap(True)
        al.addWidget(ver)
        root.addWidget(about)
        root.addStretch(1)

    def _on_interval(self, label: str) -> None:
        for key, ms in self._INTERVALS:
            if key == label:
                self.interval_changed.emit(ms)
                return
