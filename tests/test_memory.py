"""Tests for the Memory tab: backend policy, workers and UI interactions.

Run with:
    QT_QPA_PLATFORM=offscreen PYTHONPATH=. .venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import shutil
import socket
import stat
import subprocess
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from pulsecore import memory as mem  # noqa: E402
from pulsecore.memory_cards import SwapControlCard, SystemRamCard, TmpDiskCard  # noqa: E402
from pulsecore.memory_cleaner import TmpCleanerCard  # noqa: E402
from pulsecore.memory_page import MemoryPage  # noqa: E402
from pulsecore.memory_table import PerProcessSwapCard, action_kind, badge_kind  # noqa: E402
from pulsecore.telemetry import GpuInfo, ProcInfo, Sample, is_ai_process  # noqa: E402
from pulsecore.widgets import BufferBadge  # noqa: E402

APP = QApplication.instance() or QApplication([])
MIB = 1024 ** 2
GIB = 1024 ** 3


# --------------------------------------------------------------------------- #
#  Helpers                                                                     #
# --------------------------------------------------------------------------- #
def wait_until(predicate, timeout: float = 4.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        APP.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    APP.processEvents()
    return bool(predicate())


def make_proc(
    pid: int,
    name: str,
    *,
    ram_mb: float = 10.0,
    swap_mb: float = 0.0,
    protected: bool = False,
    gpu_active: bool = False,
    user: str = "user",
) -> ProcInfo:
    return ProcInfo(
        pid=pid, name=name, username=user, ram_mb=ram_mb, mem_percent=ram_mb / 160.0,
        cpu_percent=1.0, status="sleeping", protected=protected, gpu_active=gpu_active,
        swap_mb=swap_mb,
    )


def make_sample(
    processes=(),
    *,
    mem_available_gb: float = 6.0,
    swap_used_gb: float = 1.0,
    tmp_fstype: str = "tmpfs",
) -> Sample:
    total_gb = 15.9
    mem_used = total_gb - mem_available_gb
    return Sample(
        timestamp=time.time(),
        cpu_percent=12.0, cpu_cores=(6.0, 18.0), cpu_temp=46.0, cpu_history=(10.0, 12.0),
        core_count=2,
        mem_total_gb=total_gb, mem_used_gb=mem_used, mem_available_gb=mem_available_gb,
        mem_percent=mem_used / total_gb * 100.0,
        swap_used_gb=swap_used_gb, swap_total_gb=4.0, swap_percent=swap_used_gb / 4.0 * 100.0,
        gpu=GpuInfo(available=False), processes=tuple(processes),
        mem_active_gb=4.5, mem_cached_gb=5.5, mem_buffers_gb=0.4, mem_free_gb=3.0,
        mem_available_bytes=int(mem_available_gb * GIB),
        swap_used_bytes=int(swap_used_gb * GIB), swap_total_bytes=4 * GIB,
        tmp_total_bytes=8 * GIB, tmp_used_bytes=512 * MIB, tmp_free_bytes=7.5 * GIB,
        tmp_percent=6.25, tmp_fstype=tmp_fstype,
    )


class TmpFixture:
    """Temporary directory mimicking /tmp with safe and protected entries."""

    def __init__(self) -> None:
        self.root = tempfile.mkdtemp(prefix="pulsecore-tmp-")
        self.safe_file = os.path.join(self.root, "session-cache.bin")
        with open(self.safe_file, "wb") as fh:
            fh.write(b"x" * (256 * 1024))
        self.safe_dir = os.path.join(self.root, "old-build")
        os.makedirs(os.path.join(self.safe_dir, "nested"))
        with open(os.path.join(self.safe_dir, "nested", "artifact.o"), "wb") as fh:
            fh.write(b"y" * (64 * 1024))
        with open(os.path.join(self.root, "small.txt"), "w") as fh:
            fh.write("hello")
        os.makedirs(os.path.join(self.root, ".X11-unix"))
        open(os.path.join(self.root, ".X0-lock"), "w").close()
        open(os.path.join(self.root, "service.lock"), "w").close()
        os.makedirs(os.path.join(self.root, "systemd-private-abc"))
        os.symlink(self.safe_file, os.path.join(self.root, "link-to-cache"))
        self.sock_path = os.path.join(self.root, "daemon.sock")
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(self.sock_path)
        self.fifo_path = os.path.join(self.root, "pipe.fifo")
        os.mkfifo(self.fifo_path)

    def cleanup(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass
        shutil.rmtree(self.root, ignore_errors=True)


# --------------------------------------------------------------------------- #
#  Pure logic                                                                  #
# --------------------------------------------------------------------------- #
class SwapSafetyTests(unittest.TestCase):
    def test_margin_boundary(self) -> None:
        swap = 1 * GIB
        self.assertFalse(mem.swap_flush_safe(swap + 512 * MIB, swap))
        self.assertTrue(mem.swap_flush_safe(swap + 512 * MIB + 1, swap))
        self.assertFalse(mem.swap_flush_safe(swap, swap))
        self.assertFalse(mem.swap_flush_safe(0, swap))

    def test_fmt_size(self) -> None:
        self.assertEqual(mem.fmt_size(0), "0 B")
        self.assertEqual(mem.fmt_size(900), "900 B")
        self.assertEqual(mem.fmt_size(2 * 1024), "2 KB")
        self.assertEqual(mem.fmt_size(5 * MIB), "5 MB")
        self.assertEqual(mem.fmt_size(int(1.6 * GIB)), "1.6 GB")


class TmpClassifyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.uid = os.getuid()

    def test_safe_regular_and_dir(self) -> None:
        self.assertEqual(mem.classify_tmp_entry("cache.bin", stat.S_IFREG | 0o600, self.uid, self.uid), (True, ""))
        self.assertEqual(mem.classify_tmp_entry("build-dir", stat.S_IFDIR | 0o700, self.uid, self.uid), (True, ""))

    def test_system_sockets_and_locks(self) -> None:
        for name in (".X11-unix", ".ICE-unix", ".XIM-unix", ".font-unix", ".Test-unix"):
            safe, reason = mem.classify_tmp_entry(name, stat.S_IFDIR | 0o1777, self.uid, self.uid)
            self.assertFalse(safe, name)
            self.assertIn("skip", reason)
        for name in (".X0-lock", ".X99-lock", "dbus.lock", "thing.lck", "systemd-private-xyz", "snap-private-tmp"):
            safe, _ = mem.classify_tmp_entry(name, stat.S_IFREG | 0o600, self.uid, self.uid)
            self.assertFalse(safe, name)

    def test_special_modes_and_foreign_owner(self) -> None:
        self.assertFalse(mem.classify_tmp_entry("x.sock", stat.S_IFSOCK | 0o600, self.uid, self.uid)[0])
        self.assertFalse(mem.classify_tmp_entry("x.pipe", stat.S_IFIFO | 0o600, self.uid, self.uid)[0])
        self.assertFalse(mem.classify_tmp_entry("x.link", stat.S_IFLNK | 0o777, self.uid, self.uid)[0])
        self.assertFalse(mem.classify_tmp_entry("root.dat", stat.S_IFREG | 0o600, 0, self.uid)[0])


class TmpScanDeleteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = TmpFixture()

    def tearDown(self) -> None:
        self.fx.cleanup()

    def test_scan_orders_safe_by_size_and_skips_system(self) -> None:
        entries = mem.scan_tmp(self.fx.root)
        safe = [e for e in entries if e.safe]
        skipped = [e for e in entries if not e.safe]
        self.assertEqual([e.name for e in safe], ["session-cache.bin", "old-build", "small.txt"])
        self.assertEqual(safe[0].size_bytes, 256 * 1024)
        self.assertFalse(safe[0].is_dir)
        self.assertEqual(safe[1].size_bytes, 64 * 1024)
        self.assertTrue(safe[1].is_dir)
        skipped_names = {e.name for e in skipped}
        self.assertTrue({".X11-unix", ".X0-lock", "service.lock", "systemd-private-abc", "link-to-cache", "daemon.sock", "pipe.fifo"} <= skipped_names)
        self.assertEqual(mem.reclaimable_bytes(entries), 256 * 1024 + 64 * 1024 + 5)
        # Skipped entries never carry a deletable size.
        self.assertTrue(all(e.size_bytes == 0 and e.reason for e in skipped))

    def test_delete_revalidates_and_only_touches_safe_entries(self) -> None:
        entries = mem.scan_tmp(self.fx.root)
        unsafe_paths = [e.path for e in entries if not e.safe]
        outside = tempfile.mkdtemp(prefix="pulsecore-outside-")
        target = os.path.join(outside, "keep.txt")
        with open(target, "w") as fh:
            fh.write("keep")
        try:
            paths = [self.fx.safe_file, self.fx.safe_dir, *unsafe_paths, target, os.path.join(self.fx.root, "missing.bin")]
            result = mem.delete_tmp_entries(paths, self.fx.root)
            self.assertEqual(result.deleted, 2)
            self.assertEqual(result.freed_bytes, 256 * 1024 + 64 * 1024)
            self.assertFalse(os.path.exists(self.fx.safe_file))
            self.assertFalse(os.path.exists(self.fx.safe_dir))
            self.assertTrue(os.path.exists(self.fx.root + "/small.txt"))
            # Everything unsafe survives, plus outside files.
            for p in unsafe_paths:
                self.assertTrue(os.path.exists(p) or os.path.islink(p), p)
            self.assertTrue(os.path.exists(target))
            self.assertGreaterEqual(len(result.errors), 1 + len(unsafe_paths))
            self.assertTrue(os.path.isdir(self.fx.root))
        finally:
            shutil.rmtree(outside, ignore_errors=True)

    def test_clean_all_removes_safe_entries_only(self) -> None:
        result = mem.delete_tmp_entries([e.path for e in mem.scan_tmp(self.fx.root) if e.safe], self.fx.root)
        self.assertEqual(result.deleted, 3)
        remaining = {e.name for e in mem.scan_tmp(self.fx.root)}
        self.assertNotIn("small.txt", remaining)
        self.assertIn(".X11-unix", remaining)
        self.assertIn("service.lock", remaining)


class AiUnloadLogicTests(unittest.TestCase):
    def test_ai_detection(self) -> None:
        self.assertTrue(is_ai_process("ollama"))
        self.assertTrue(is_ai_process("llama-server"))
        self.assertTrue(is_ai_process("llama-server-2"))
        self.assertFalse(is_ai_process("python3"))
        self.assertTrue(make_proc(1, "ollama").is_ai)
        self.assertEqual(action_kind(make_proc(1, "ollama")), "ai")
        self.assertEqual(action_kind(make_proc(1, "llama-server")), "ai")
        self.assertEqual(action_kind(make_proc(1, "ollama", protected=True)), "protected")
        self.assertEqual(badge_kind(make_proc(1, "ollama")), "ai")
        self.assertEqual(badge_kind(make_proc(1, "chrome", gpu_active=True)), "gpu")
        self.assertEqual(badge_kind(make_proc(1, "chrome")), "running")
        self.assertEqual(action_kind(make_proc(1, "chrome")), "stop")

    def test_parse_ollama_ps(self) -> None:
        self.assertEqual(mem.parse_ollama_ps("NAME    ID    SIZE    PROCESSOR    UNTIL\n"), [])
        table = (
            "NAME               ID              SIZE      PROCESSOR    UNTIL\n"
            "llama3.1:8b        abc123def       5.2 GB    100% GPU     4 minutes from now\n"
            "qwen2.5-coder:7b   987654321       4.7 GB    100% CPU     2 minutes from now\n"
            "llama3.1:8b        abc123def       5.2 GB    100% GPU     4 minutes from now\n"
        )
        self.assertEqual(mem.parse_ollama_ps(table), ["llama3.1:8b", "qwen2.5-coder:7b"])

    def test_list_ollama_models(self) -> None:
        with mock.patch.object(mem, "_run_cli", return_value=(0, "NAME ID SIZE PROCESSOR UNTIL\nphi3:mini x 2 GB CPU now\n", "")) as run:
            models, errors = mem.list_ollama_models()
        self.assertEqual(models, ["phi3:mini"])
        self.assertEqual(errors, [])
        run.assert_called_once_with(["ollama", "ps"], 3.0)
        with mock.patch.object(mem, "_run_cli", return_value=None):
            models, errors = mem.list_ollama_models()
        self.assertEqual(models, [])
        self.assertEqual(errors, ["ollama CLI not found"])

    def test_stop_ollama_models(self) -> None:
        calls: list[list[str]] = []

        def fake_run(cmd, timeout):
            calls.append(cmd)
            if cmd == ["ollama", "ps"]:
                return 0, "NAME ID SIZE PROCESSOR UNTIL\nllama3:8b a 5 GB GPU now\nqwen:7b b 4 GB CPU now\n", ""
            return 0, "stopped", ""

        with mock.patch.object(mem, "_run_cli", side_effect=fake_run):
            stopped, errors = mem.stop_ollama_models()
        self.assertEqual(stopped, ["llama3:8b", "qwen:7b"])
        self.assertEqual(errors, [])
        self.assertEqual(calls, [["ollama", "ps"], ["ollama", "stop", "llama3:8b"], ["ollama", "stop", "qwen:7b"]])

    def test_unload_without_models_or_llama(self) -> None:
        with mock.patch.object(mem, "_run_cli", return_value=(0, "NAME ID\n", "")):
            with mock.patch("pulsecore.memory.psutil.process_iter", return_value=iter([])):
                ok, message = mem.unload_ai(None)
        self.assertTrue(ok)
        self.assertIn("No active AI", message)

    def test_unload_all_stops_ollama_and_terminates_llama(self) -> None:
        ps_calls = []

        def fake_run(cmd, timeout):
            ps_calls.append(cmd)
            if cmd == ["ollama", "ps"]:
                return 0, "NAME ID SIZE PROCESSOR UNTIL\nllama3:8b a 5 GB GPU now\n", ""
            return 0, "ok", ""

        fake_llama = mock.Mock()
        fake_llama.info = {"pid": 777, "name": "llama-server"}
        fake_llama.terminate = mock.Mock()
        fake_llama.name.return_value = "llama-server"
        real_proc = mock.Mock()
        real_proc.info = {"pid": 888, "name": "chrome"}

        def fake_process(pid):
            if pid == 777:
                return fake_llama
            raise AssertionError(pid)

        with mock.patch.object(mem, "_run_cli", side_effect=fake_run), \
             mock.patch("pulsecore.memory.psutil.process_iter", return_value=iter([real_proc, fake_llama])), \
             mock.patch("pulsecore.memory.psutil.Process", side_effect=fake_process):
            ok, message = mem.unload_ai(None)
        self.assertTrue(ok)
        self.assertIn("Unloaded llama3:8b", message)
        self.assertIn("Stopped llama-server (PID 777)", message)
        self.assertIn(["ollama", "stop", "llama3:8b"], ps_calls)
        fake_llama.terminate.assert_called_once()

    def test_unload_target_llama_server(self) -> None:
        proc = make_proc(555, "llama-server")
        fake = mock.Mock()
        fake.name.return_value = "llama-server"
        with mock.patch("pulsecore.memory.psutil.Process", return_value=fake):
            ok, message = mem.unload_ai(proc)
        self.assertTrue(ok)
        fake.terminate.assert_called_once()
        self.assertIn("PID 555", message)

    def test_unload_target_ollama_uses_ollama_stop(self) -> None:
        proc = make_proc(42, "ollama")
        with mock.patch.object(mem, "stop_ollama_models", return_value=(["phi3:mini"], [])) as stop:
            ok, message = mem.unload_ai(proc)
        stop.assert_called_once()
        self.assertTrue(ok)
        self.assertIn("Unloaded phi3:mini", message)

    def test_unload_rejects_non_ai_target(self) -> None:
        ok, message = mem.unload_ai(make_proc(10, "chrome"))
        self.assertFalse(ok)
        self.assertIn("not an AI runtime", message)

    def test_unload_reports_missing_cli(self) -> None:
        with mock.patch.object(mem, "_run_cli", return_value=None):
            with mock.patch("pulsecore.memory.psutil.process_iter", return_value=iter([])):
                ok, message = mem.unload_ai(None)
        self.assertFalse(ok)
        self.assertIn("ollama CLI not found", message)


class SwapFlushLogicTests(unittest.TestCase):
    def test_flush_runs_exact_pkexec_command(self) -> None:
        with mock.patch.object(mem.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess(mem.SWAP_FLUSH_CMD, 0, "", "")
            ok, message = mem.flush_swap()
        self.assertTrue(ok)
        self.assertIn("flushed", message.lower())
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["pkexec", "sh", "-c", "swapoff -a && swapon -a"])
        self.assertEqual(kwargs["timeout"], 180.0)

    def test_flush_cancel_and_missing_pkexec(self) -> None:
        with mock.patch.object(mem.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess(mem.SWAP_FLUSH_CMD, 126, "", "Error executing command as another user: Request dismissed")
            ok, message = mem.flush_swap()
        self.assertFalse(ok)
        self.assertIn("not authorized", message)
        with mock.patch.object(mem.subprocess, "run", side_effect=FileNotFoundError):
            ok, message = mem.flush_swap()
        self.assertFalse(ok)
        self.assertIn("pkexec is not installed", message)
        with mock.patch.object(mem.subprocess, "run", side_effect=subprocess.TimeoutExpired(mem.SWAP_FLUSH_CMD, 180)):
            ok, message = mem.flush_swap()
        self.assertFalse(ok)
        self.assertIn("timed out", message)


# --------------------------------------------------------------------------- #
#  Widget / UI interaction tests                                               #
# --------------------------------------------------------------------------- #
class BufferBadgeTests(unittest.TestCase):
    def test_safe_and_tight_states(self) -> None:
        badge = BufferBadge()
        self.assertIsNone(badge.is_safe())
        badge.set_memory(6 * GIB, 1 * GIB)
        self.assertTrue(badge.is_safe())
        self.assertEqual(badge.text(), "RAM Buffer Safe (+5.0 GB)")
        self.assertAlmostEqual(badge.headroom_bytes(), 5 * GIB)
        badge.set_memory(int(1.2 * GIB), 1 * GIB)  # only 205 MB buffer
        self.assertFalse(badge.is_safe())
        self.assertEqual(badge.text(), "RAM Buffer Tight (+0.2 GB)")
        badge.set_memory(int(0.8 * GIB), 1 * GIB)  # negative net headroom
        self.assertFalse(badge.is_safe())
        self.assertEqual(badge.text(), "RAM Buffer Tight (-0.2 GB)")
        badge.set_memory(2 * GIB, 1 * GIB)  # >512 MB buffer
        self.assertTrue(badge.is_safe())
        self.assertEqual(badge.text(), "RAM Buffer Safe (+1.0 GB)")


class MemoryCardTests(unittest.TestCase):
    def test_system_ram_card_accepts_sample(self) -> None:
        card = SystemRamCard()
        card.set_sample(make_sample())
        self.assertIsNotNone(card._sample)

    def test_swap_card_button_gated_by_safety(self) -> None:
        card = SwapControlCard()
        fired = []
        card.flush_requested.connect(lambda: fired.append(True))
        card.set_sample(make_sample(mem_available_gb=1.4, swap_used_gb=1.0))  # 400 MB buffer
        self.assertFalse(card.is_safe())
        self.assertFalse(card.button.isEnabled())
        QTest.mouseClick(card.button, Qt.MouseButton.LeftButton)
        self.assertEqual(fired, [])
        card.set_sample(make_sample(mem_available_gb=6.0, swap_used_gb=1.0))
        self.assertTrue(card.is_safe())
        self.assertTrue(card.button.isEnabled())
        card.set_busy(True)
        self.assertFalse(card.button.isEnabled())
        self.assertEqual(card.button.text(), "Flushing…")
        card.set_busy(False)
        self.assertEqual(card.button.text(), "Flush Swap")
        QTest.mouseClick(card.button, Qt.MouseButton.LeftButton)
        self.assertEqual(fired, [True])

    def test_tmp_card_reclaim_label_and_clean_signal(self) -> None:
        card = TmpDiskCard()
        fired = []
        card.clean_requested.connect(lambda: fired.append(True))
        card.set_sample(make_sample())
        card.set_reclaimable(100 * MIB)
        self.assertEqual(card._reclaim_bytes, 100 * MIB)
        QTest.mouseClick(card.button, Qt.MouseButton.LeftButton)
        self.assertEqual(fired, [True])


class MemoryTableTests(unittest.TestCase):
    def setUp(self) -> None:
        self.card = PerProcessSwapCard(limit=60)
        self.card.resize(820, 500)
        self.procs = [
            make_proc(10, "chrome", ram_mb=500, swap_mb=10),
            make_proc(11, "ollama", ram_mb=200, swap_mb=0),
            make_proc(12, "gnome-shell", ram_mb=100, swap_mb=90, protected=True),
            make_proc(13, "llama-server", ram_mb=900, swap_mb=5),
            make_proc(14, "python", ram_mb=50, swap_mb=40),
        ]
        self.card.set_data(self.procs)

    def tearDown(self) -> None:
        self.card.deleteLater()

    def test_default_sort_by_swap_and_ai_tagging(self) -> None:
        self.assertEqual([p.pid for p in self.card._visible], [12, 14, 10, 13, 11])
        self.assertEqual([action_kind(p) for p in self.card._visible], ["protected", "stop", "stop", "ai", "ai"])
        rows = {row.proc.pid: row for row in self.card._rows}
        self.assertEqual(rows[11]._button.text(), "Unload")
        self.assertEqual(rows[13]._button.text(), "Unload")
        self.assertEqual(rows[10]._button.text(), "Stop")
        self.assertIsNone(rows[12]._button)

    def test_sort_by_ram(self) -> None:
        self.card.set_sort_key("RAM")
        self.assertEqual([p.pid for p in self.card._visible], [13, 10, 11, 12, 14])
        self.assertEqual(self.card._rows[0].proc.name, "llama-server")
        self.card.set_sort_key("Swap")
        self.assertEqual(self.card._visible[0].pid, 12)

    def test_search_filters_and_empty_state(self) -> None:
        self.card.set_filter("ollama")
        self.assertEqual([p.pid for p in self.card._visible], [11])
        self.card.set_filter("llama")
        # "ollama" also contains "llama"; both AI runtimes match.
        self.assertEqual([p.pid for p in self.card._visible], [13, 11])
        self.card.set_filter("server")
        self.assertEqual([p.pid for p in self.card._visible], [13])
        self.card.set_filter("gnome")
        self.assertEqual([p.pid for p in self.card._visible], [12])
        self.card.set_filter("zzz-nothing")
        self.assertEqual(self.card._visible, [])
        self.assertTrue(self.card._empty.isVisibleTo(self.card))
        self.card.set_filter("")
        self.assertEqual(len(self.card._visible), 5)

    def test_row_buttons_emit_signals(self) -> None:
        stopped, unloaded = [], []
        self.card.stop_requested.connect(stopped.append)
        self.card.unload_requested.connect(unloaded.append)
        rows = {row.proc.pid: row for row in self.card._rows}
        QTest.mouseClick(rows[10]._button, Qt.MouseButton.LeftButton)
        QTest.mouseClick(rows[11]._button, Qt.MouseButton.LeftButton)
        self.assertEqual([p.pid for p in stopped], [10])
        self.assertEqual([p.pid for p in unloaded], [11])


class MemoryPageFlowTests(unittest.TestCase):
    """Drive the full MemoryPage against a temp /tmp fixture and mocked workers."""

    def setUp(self) -> None:
        self.fx = TmpFixture()
        self.patcher = mock.patch.object(mem, "TMP_DIR", self.fx.root)
        self.patcher.start()
        self.page = MemoryPage()
        self.page.resize(1128, 674)
        self.page.show()
        self.toasts: list[tuple[str, str]] = []
        self.page.toast_requested.connect(lambda m, k: self.toasts.append((m, k)))
        self.refreshes = []
        self.page.refresh_requested.connect(lambda: self.refreshes.append(True))

    def tearDown(self) -> None:
        self.page.shutdown()
        self.page.close()
        self.page.deleteLater()
        wait_until(lambda: not self.page.active_workers(), 2.0)
        self.patcher.stop()
        self.fx.cleanup()

    def _activate(self) -> None:
        self.page.set_active(True)
        self.assertTrue(wait_until(lambda: not self.page._scanning and len(self.page._entries) > 0))
        QTest.qWait(20)

    def test_sample_updates_cards_and_table(self) -> None:
        sample = make_sample([make_proc(10, "chrome", ram_mb=500, swap_mb=10), make_proc(11, "ollama", ram_mb=200)])
        self.page.update_sample(sample)
        self.assertEqual(self.page.ram_card._sample, sample)
        self.assertTrue(self.page.swap_card.is_safe())
        self.assertEqual(len(self.page.process_card._visible), 2)
        tight = make_sample([], mem_available_gb=1.2, swap_used_gb=1.0)
        self.page.update_sample(tight)
        self.assertFalse(self.page.swap_card.is_safe())
        self.assertFalse(self.page.swap_card.button.isEnabled())

    def test_tmp_scan_and_selected_delete(self) -> None:
        self._activate()
        cleaner: TmpCleanerCard = self.page.cleaner_card
        self.assertEqual(self.page.tmp_card._reclaim_bytes, 256 * 1024 + 64 * 1024 + 5)
        by_name = {row.entry.name: row for row in cleaner._rows}
        # Unsafe rows are skipped, unchecked and not clickable.
        locked = by_name[".X11-unix"]
        self.assertFalse(locked.entry.safe)
        self.assertFalse(locked.is_checked())
        QTest.mouseClick(locked, Qt.MouseButton.LeftButton, pos=locked.rect().center())
        self.assertFalse(locked.is_checked())
        self.assertEqual(len(cleaner.selected_paths()), 3)

        # Uncheck small.txt, then delete the remaining selection through the worker.
        small = by_name["small.txt"]
        QTest.mouseClick(small, Qt.MouseButton.LeftButton, pos=small.rect().center())
        self.assertFalse(small.is_checked())
        self.assertEqual(sorted(os.path.basename(p) for p in cleaner.selected_paths()), ["old-build", "session-cache.bin"])
        self.assertTrue(cleaner.delete_button.isEnabled())

        cleaner._on_delete_clicked()
        self.assertTrue(wait_until(lambda: self.page._entries and all(e.name != "session-cache.bin" for e in self.page._entries) and not self.page._scanning, 5.0))
        QTest.qWait(30)
        self.assertFalse(os.path.exists(self.fx.safe_file))
        self.assertFalse(os.path.exists(self.fx.safe_dir))
        self.assertTrue(os.path.exists(os.path.join(self.fx.root, "small.txt")))
        self.assertTrue(os.path.exists(os.path.join(self.fx.root, ".X11-unix")))
        names = [row.entry.name for row in cleaner._rows]
        self.assertIn("small.txt", names)
        self.assertNotIn("session-cache.bin", names)
        self.assertTrue(any(k == "success" for _, k in self.toasts))
        self.assertGreaterEqual(len(self.refreshes), 1)

    def test_select_safe_rechecks_everything_and_clean_button_removes_safe(self) -> None:
        self._activate()
        cleaner = self.page.cleaner_card
        cleaner.select_all_safe()  # no-op while already all checked
        for row in cleaner._rows:
            if row.entry.safe:
                QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=row.rect().center())
        self.assertEqual(cleaner.selected_paths(), [])
        self.assertFalse(cleaner.delete_button.isEnabled())
        self.assertTrue(cleaner.select_button.isEnabled())
        QTest.mouseClick(cleaner.select_button, Qt.MouseButton.LeftButton)
        self.assertEqual(len(cleaner.selected_paths()), 3)

        # Clean /tmp (top card) deletes every safe entry and triggers a rescan.
        QTest.mouseClick(self.page.tmp_card.button, Qt.MouseButton.LeftButton)
        self.assertTrue(wait_until(lambda: self.page._entries and not any(e.safe for e in self.page._entries) and not self.page._scanning, 5.0))
        QTest.qWait(30)
        remaining = {row.entry.name for row in cleaner._rows}
        self.assertNotIn("small.txt", remaining)
        self.assertNotIn("session-cache.bin", remaining)
        self.assertIn(".X0-lock", remaining)
        self.assertIn("daemon.sock", remaining)
        self.assertEqual(cleaner.selected_paths(), [])
        self.assertFalse(cleaner.delete_button.isEnabled())

    def test_swap_flush_worker_success_and_failure(self) -> None:
        self.page.update_sample(make_sample(mem_available_gb=6.0, swap_used_gb=1.0))
        with mock.patch.object(mem, "flush_swap", return_value=(True, "Swap flushed (swapoff + swapon complete)")) as flush:
            QTest.mouseClick(self.page.swap_card.button, Qt.MouseButton.LeftButton)
            self.assertTrue(wait_until(lambda: not self.page.swap_card._busy and any("flushed" in m for m, _ in self.toasts)))
            flush.assert_called_once()
        self.assertFalse(self.page.swap_card._busy)
        self.assertTrue(self.page.swap_card.button.isEnabled())
        self.assertGreaterEqual(len(self.refreshes), 1)

        self.toasts.clear()
        with mock.patch.object(mem, "flush_swap", return_value=(False, "Swap flush not authorized: Request dismissed")):
            self.page.flush_swap()
            self.assertTrue(wait_until(lambda: any(k == "error" for _, k in self.toasts)))
        self.assertIn("not authorized", self.toasts[-1][0])
        self.assertTrue(self.page.swap_card.button.isEnabled())

    def test_swap_flush_blocked_when_unsafe(self) -> None:
        self.page.update_sample(make_sample(mem_available_gb=1.3, swap_used_gb=1.0))
        with mock.patch.object(mem, "flush_swap") as flush:
            self.page.flush_swap()
        flush.assert_not_called()
        self.assertEqual(self.toasts[-1][1], "error")
        self.assertFalse(self.page.swap_card.button.isEnabled())

    def test_ai_unload_busy_state_and_toast(self) -> None:
        busy: list[bool] = []
        self.page.ai_busy_changed.connect(busy.append)
        with mock.patch.object(mem, "unload_ai", return_value=(True, "Unloaded llama3:8b")) as unload:
            self.page.unload_ai(None)
            self.assertTrue(self.page.is_ai_busy())
            # Second click while busy is ignored (no duplicate worker).
            self.page.unload_ai(None)
            self.assertTrue(wait_until(lambda: not self.page.is_ai_busy()))
            unload.assert_called_once_with(None)
        self.assertEqual(busy, [True, False])
        self.assertIn(("Unloaded llama3:8b", "success"), self.toasts)

    def test_row_stop_sends_sigterm(self) -> None:
        proc = ProcInfo(
            pid=42424, name="python", username="user", ram_mb=10, mem_percent=0.1,
            cpu_percent=0.0, status="sleeping", protected=False, gpu_active=False, swap_mb=5,
        )
        with mock.patch("pulsecore.memory_page.os.kill") as kill:
            self.page._on_stop_requested(proc)
        kill.assert_called_once_with(proc.pid, 15)  # SIGTERM
        self.assertEqual(self.toasts[-1][1], "success")
        self.assertIn("SIGTERM", self.toasts[-1][0])
        protected = make_proc(1, "systemd", protected=True)
        with mock.patch("pulsecore.memory_page.os.kill") as kill:
            self.page._on_stop_requested(protected)
        kill.assert_not_called()


class MainWindowMemoryTests(unittest.TestCase):
    """Sidebar placement, top-bar page mode and wiring through MainWindow."""

    def setUp(self) -> None:
        from pulsecore.window import MainWindow, Sidebar

        self.Sidebar = Sidebar
        self.fx = TmpFixture()
        self.patcher = mock.patch.object(mem, "TMP_DIR", self.fx.root)
        self.patcher.start()
        self.win = MainWindow()
        self.win.resize(1369, 768)
        self.win.show()
        self.win._service.stop()
        self.win._service.wait(2500)

    def tearDown(self) -> None:
        self.win.close()
        wait_until(lambda: not self.win.memory_page.active_workers(), 2.5)
        self.win.deleteLater()
        QTest.qWait(10)
        self.patcher.stop()
        self.fx.cleanup()

    def test_sidebar_order_and_memory_nav(self) -> None:
        keys = [k for k, _, _ in self.Sidebar.NAV_ITEMS]
        self.assertEqual(keys, ["monitor", "processes", "memory", "gpu", "settings"])
        labels = {k: label for k, _, label in self.Sidebar.NAV_ITEMS}
        self.assertEqual(labels["memory"], "Memory")
        self.assertIn("memory", self.win.sidebar._buttons)
        self.assertTrue(self.win.sidebar._buttons["memory"].isVisible())

    def test_page_mode_swaps_topbar_controls(self) -> None:
        bar = self.win.topbar
        # Monitor page keeps the original Stop / Force Stop controls.
        self.win.set_page("monitor")
        self.assertFalse(bar.stop_button.isHidden())
        self.assertFalse(bar.force_button.isHidden())
        self.assertTrue(bar.buffer_badge.isHidden())
        self.assertTrue(bar.unload_button.isHidden())

        self.win.set_page("memory")
        self.assertIs(self.win.stack.currentWidget(), self.win.memory_page)
        self.assertTrue(self.win.sidebar._buttons["memory"]._active)
        self.assertTrue(bar.stop_button.isHidden())
        self.assertTrue(bar.force_button.isHidden())
        self.assertFalse(bar.buffer_badge.isHidden())
        self.assertFalse(bar.unload_button.isHidden())
        self.assertTrue(self.win.memory_page._active)
        QTest.qWait(40)

        # Nothing overlaps: badge | 8px | unload | 14px | menu | ... | close.
        QTest.qWait(30)
        badge, unload, menu = bar.buffer_badge.geometry(), bar.unload_button.geometry(), bar.menu_button.geometry()
        self.assertGreater(badge.x(), 100)
        self.assertEqual(unload.x() - badge.right() - 1, 8)
        self.assertEqual(menu.x() - unload.right() - 1, 14)
        self.assertTrue(bar.close_button.geometry().right() < bar.width())

        # Back to Monitor restores the original actions.
        self.win.set_page("monitor")
        self.assertFalse(bar.stop_button.isHidden())
        self.assertFalse(bar.force_button.isHidden())
        self.assertTrue(bar.buffer_badge.isHidden())
        self.assertTrue(bar.unload_button.isHidden())
        self.assertFalse(self.win.memory_page._active)

    def test_sample_updates_topbar_badge_and_memory_page(self) -> None:
        self.win.set_page("memory")
        sample = make_sample(
            [make_proc(101, "ollama", ram_mb=300, swap_mb=40), make_proc(102, "chrome", ram_mb=500, swap_mb=12)],
            mem_available_gb=6.0, swap_used_gb=1.0,
        )
        self.win._on_sample(sample)
        bar = self.win.topbar
        self.assertEqual(bar.buffer_badge.text(), "RAM Buffer Safe (+5.0 GB)")
        self.assertTrue(bar.buffer_badge.is_safe())
        self.assertEqual([p.pid for p in self.win.memory_page.process_card._visible], [101, 102])
        self.assertEqual(self.win.memory_page.process_card._rows[0]._button.text(), "Unload")
        self.assertIn("RAM Buffer Safe", bar.buffer_badge.text())
        self.assertNotIn("+5.0 GB", bar.stop_button.text())

        self.win._on_sample(make_sample([], mem_available_gb=1.25, swap_used_gb=1.0))
        self.assertFalse(bar.buffer_badge.is_safe())
        self.assertEqual(bar.buffer_badge.text(), "RAM Buffer Tight (+0.2 GB)")
        self.assertFalse(self.win.memory_page.swap_card.button.isEnabled())

    def test_topbar_unload_ai_button_drives_page_worker(self) -> None:
        self.win.set_page("memory")
        bar = self.win.topbar
        with mock.patch.object(mem, "unload_ai", return_value=(True, "Unloaded llama3:8b")) as unload:
            QTest.mouseClick(bar.unload_button, Qt.MouseButton.LeftButton)
            self.assertTrue(wait_until(lambda: not self.win.memory_page.is_ai_busy()))
            unload.assert_called_once_with(None)
        self.assertEqual(bar.unload_button.text(), "Unload AI")
        self.assertTrue(bar.unload_button.isEnabled())
        self.assertGreater(bar.unload_button.x(), bar.buffer_badge.x())

    def test_memory_scan_only_runs_when_page_is_active(self) -> None:
        mp = self.win.memory_page
        self.assertFalse(mp._active)
        self.assertEqual(mp._entries, [])
        self.win.set_page("memory")
        self.assertTrue(mp._active)
        self.assertTrue(wait_until(lambda: not mp._scanning and len(mp._entries) > 0))
        self.assertTrue(any(e.safe for e in mp._entries))


if __name__ == "__main__":
    unittest.main()
