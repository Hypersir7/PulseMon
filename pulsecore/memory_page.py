"""Memory tab: RAM breakdown, swap control, /tmp disk cleaner and AI unload."""

from __future__ import annotations

import os
import signal
import time

from PyQt6.QtCore import QThread, QTimer, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from .memory import (
    AiUnloadWorker,
    SwapFlushWorker,
    TmpDeleteWorker,
    TmpDeletionResult,
    TmpEntry,
    TmpScanWorker,
    fmt_size,
    reclaimable_bytes,
)
from .memory_cards import SwapControlCard, SystemRamCard, TmpDiskCard
from .memory_cleaner import TmpCleanerCard
from .memory_table import PerProcessSwapCard
from .telemetry import ProcInfo, Sample

GAP = 16


class MemoryPage(QWidget):
    """Composite Memory workspace wired to background workers."""

    toast_requested = pyqtSignal(str, str)  # message, kind
    refresh_requested = pyqtSignal()
    ai_busy_changed = pyqtSignal(bool)

    TMP_RESCAN_INTERVAL = 15.0

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._sample: Sample | None = None
        self._entries: list[TmpEntry] = []
        self._workers: list[QThread] = []
        self._scan_worker: TmpScanWorker | None = None
        self._delete_worker: TmpDeleteWorker | None = None
        self._swap_worker: SwapFlushWorker | None = None
        self._ai_worker: AiUnloadWorker | None = None
        self._last_scan = 0.0
        self._scanning = False
        self._deleting = False
        self._ai_busy = False
        self._active = False
        self._shut_down = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(GAP)

        # ---------------- Top row: three live cards ----------------
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(GAP)
        self.ram_card = SystemRamCard(self)
        self.swap_card = SwapControlCard(self)
        self.tmp_card = TmpDiskCard(self)
        top.addWidget(self.ram_card, 1)
        top.addWidget(self.swap_card, 1)
        top.addWidget(self.tmp_card, 1)
        layout.addLayout(top)

        # ---------------- Bottom row: process table + /tmp cleaner ----------------
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(GAP)
        self.process_card = PerProcessSwapCard(parent=self)
        self.process_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.cleaner_card = TmpCleanerCard(self)
        self.cleaner_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        bottom.addWidget(self.process_card, 66)
        bottom.addWidget(self.cleaner_card, 34)
        layout.addLayout(bottom, 1)

        # ---------------- Wiring ----------------
        self.swap_card.flush_requested.connect(self.flush_swap)
        self.tmp_card.clean_requested.connect(self.clean_all_safe)
        self.cleaner_card.delete_requested.connect(self.delete_paths)
        self.process_card.stop_requested.connect(self._on_stop_requested)
        self.process_card.unload_requested.connect(self._on_unload_requested)

    # ------------------------------------------------------------------ page API
    def set_active(self, active: bool) -> None:
        self._active = bool(active)
        if self._active:
            self.maybe_rescan_tmp(force=not self._entries)

    def update_sample(self, sample: Sample) -> None:
        self._sample = sample
        self.ram_card.set_sample(sample)
        self.swap_card.set_sample(sample)
        self.tmp_card.set_sample(sample)
        self.process_card.set_data(sample.processes)
        if self._active and not self._shut_down:
            self.maybe_rescan_tmp()

    # --------------------------------------------------------------- /tmp scan
    def maybe_rescan_tmp(self, force: bool = False) -> None:
        if self._shut_down or self._scanning or self._deleting:
            return
        if force or (time.monotonic() - self._last_scan) >= self.TMP_RESCAN_INTERVAL:
            self._start_scan()

    def _start_scan(self) -> None:
        if self._shut_down or self._scanning or self._deleting:
            return
        self._scanning = True
        self.tmp_card.set_scanning(True)
        self.cleaner_card.set_scanning(True)
        worker = TmpScanWorker(parent=self)
        self._scan_worker = worker
        self._track(worker)
        worker.done.connect(self._on_scan_done)
        worker.finished.connect(self._on_scan_finished)
        worker.start()

    def _on_scan_done(self, entries: list[TmpEntry]) -> None:
        self._entries = list(entries)
        self._last_scan = time.monotonic()
        self.tmp_card.set_scanning(False)
        self.tmp_card.set_reclaimable(reclaimable_bytes(self._entries))
        self.cleaner_card.set_scanning(False)
        self.cleaner_card.set_entries(self._entries)

    def _on_scan_finished(self) -> None:
        self._scanning = False
        self._scan_worker = None
        # A rescan may have been requested while the worker was winding down.
        if self._active and not self._shut_down and (time.monotonic() - self._last_scan) >= self.TMP_RESCAN_INTERVAL:
            self._start_scan()

    # ------------------------------------------------------------- /tmp delete
    def delete_paths(self, paths: list[str]) -> None:
        if self._shut_down or self._deleting or not paths:
            return
        self._deleting = True
        self.tmp_card.set_busy(True)
        self.cleaner_card.set_busy(True)
        worker = TmpDeleteWorker(list(paths), parent=self)
        self._delete_worker = worker
        self._track(worker)
        worker.done.connect(self._on_delete_done)
        worker.finished.connect(self._on_delete_finished)
        worker.start()

    def clean_all_safe(self) -> None:
        """``Clean /tmp``: delete every safe entry from the latest scan."""
        if self._shut_down or self._deleting:
            return
        if self._scanning:
            self.toast_requested.emit("Still scanning /tmp — try again in a moment", "info")
            return
        paths = [e.path for e in self._entries if e.safe]
        if not paths:
            self.toast_requested.emit("No safe /tmp entries to clean", "info")
            self.maybe_rescan_tmp(force=True)
            return
        self.delete_paths(paths)

    def _on_delete_done(self, result: TmpDeletionResult) -> None:
        if result.deleted:
            text = f"Cleaned {result.deleted} item{'s' if result.deleted != 1 else ''} — freed {fmt_size(result.freed_bytes)}"
            if result.errors:
                text += f" ({len(result.errors)} skipped)"
                self.toast_requested.emit(text, "info")
            else:
                self.toast_requested.emit(text, "success")
        elif result.errors:
            self.toast_requested.emit(result.errors[0], "error")
        else:
            self.toast_requested.emit("Nothing was deleted", "info")

    def _on_delete_finished(self) -> None:
        self._deleting = False
        self._delete_worker = None
        self.tmp_card.set_busy(False)
        self.cleaner_card.set_busy(False)
        self.refresh_requested.emit()
        self._last_scan = 0.0
        self._start_scan()

    # -------------------------------------------------------------- swap flush
    def flush_swap(self) -> None:
        if self._shut_down or self._swap_worker is not None:
            return
        if not self.swap_card.is_safe():
            self.toast_requested.emit("Swap flush blocked: keep >512 MB RAM buffer after covering swap", "error")
            return
        self.swap_card.set_busy(True)
        worker = SwapFlushWorker(parent=self)
        self._swap_worker = worker
        self._track(worker)
        worker.done.connect(self._on_swap_done)
        worker.finished.connect(self._on_swap_finished)
        worker.start()

    def _on_swap_done(self, ok: bool, message: str) -> None:
        self.swap_card.set_busy(False)
        self.toast_requested.emit(message, "success" if ok else "error")
        self.refresh_requested.emit()
        if ok:
            QTimer.singleShot(1200, self.refresh_requested.emit)

    def _on_swap_finished(self) -> None:
        self._swap_worker = None

    # ----------------------------------------------------------------- AI unload
    def is_ai_busy(self) -> bool:
        return self._ai_busy

    def unload_ai(self, target: ProcInfo | None = None) -> None:
        """Unload loaded ollama models and/or llama-server (all when ``target`` is None)."""
        if self._shut_down:
            return
        if self._ai_busy:
            self.toast_requested.emit("AI unload already in progress…", "info")
            return
        self._ai_busy = True
        self.ai_busy_changed.emit(True)
        worker = AiUnloadWorker(target, parent=self)
        self._ai_worker = worker
        self._track(worker)
        worker.done.connect(self._on_ai_done)
        worker.finished.connect(self._on_ai_finished)
        worker.start()

    def _on_ai_done(self, ok: bool, message: str) -> None:
        self.toast_requested.emit(message, "success" if ok else "error")
        self.refresh_requested.emit()
        if ok:
            QTimer.singleShot(900, self.refresh_requested.emit)
            QTimer.singleShot(2000, self.refresh_requested.emit)

    def _on_ai_finished(self) -> None:
        self._ai_worker = None
        self._ai_busy = False
        self.ai_busy_changed.emit(False)

    def _on_unload_requested(self, proc: ProcInfo) -> None:
        if proc.protected:
            return
        self.unload_ai(proc)

    # ----------------------------------------------------------- row stop action
    def _on_stop_requested(self, proc: ProcInfo) -> None:
        if proc.protected:
            return
        try:
            os.kill(proc.pid, signal.SIGTERM)
            self.toast_requested.emit(f"SIGTERM sent to {proc.name} (PID {proc.pid})", "success")
        except ProcessLookupError:
            self.toast_requested.emit(f"{proc.name} (PID {proc.pid}) is no longer running", "error")
        except PermissionError:
            self.toast_requested.emit(f"Permission denied: cannot stop {proc.name} (PID {proc.pid})", "error")
        except OSError as exc:
            self.toast_requested.emit(f"Could not stop {proc.name}: {exc.strerror or exc}", "error")
        self.refresh_requested.emit()

    # ------------------------------------------------------------- worker tracking
    def _track(self, worker: QThread) -> None:
        self._workers.append(worker)
        worker.finished.connect(lambda w=worker: self._forget(w))

    def _forget(self, worker: QThread) -> None:
        if worker in self._workers:
            self._workers.remove(worker)

    def active_workers(self) -> list[QThread]:
        return [w for w in self._workers if w.isRunning()]

    def shutdown(self) -> None:
        """Wait briefly for background workers before the window is destroyed."""
        self._shut_down = True
        for worker in list(self._workers):
            try:
                if worker.isRunning():
                    worker.wait(1500)
            except RuntimeError:
                pass
