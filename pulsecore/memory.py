"""Memory-tab backend: /tmp scanning & cleanup, swap flush and AI unload.

Everything that can block (disk walks, deletion, ``pkexec`` and ``ollama``
calls) lives here and is executed from :class:`QThread` workers by the UI, so
the dashboard never freezes while an action is running.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from dataclasses import dataclass

import psutil
from PyQt6.QtCore import QThread, pyqtSignal

from .telemetry import ProcInfo

TMP_DIR = "/tmp"
SAFETY_MARGIN_BYTES = 512 * 1024 * 1024
GIB = 1024 ** 3
MIB = 1024 ** 2

# Command executed through pkexec to flush swap.  Fixed literal, never built
# from user input.
SWAP_FLUSH_CMD = ["pkexec", "sh", "-c", "swapoff -a && swapon -a"]

# /tmp entries owned by the desktop session or system services.  They are
# always listed as skipped (disabled) and are never eligible for deletion.
_X11_SOCKET_DIRS = {".X11-unix", ".XIM-unix", ".ICE-unix", ".font-unix", ".Test-unix"}
_SYSTEM_TMP_NAMES = _X11_SOCKET_DIRS | {".Xauthority", ".ICEauthority", "systemd-private", "snap-private-tmp"}
_SYSTEM_TMP_PREFIXES = ("systemd-private-", "snap-private-tmp", "tmux-", "ssh-", "pulse-", "dbus-")


# --------------------------------------------------------------------------- #
#  Formatting / policy helpers                                                 #
# --------------------------------------------------------------------------- #
def fmt_size(num_bytes: float) -> str:
    """Human-readable size, e.g. ``920 MB`` / ``1.6 GB``."""
    b = max(0, int(num_bytes))
    if b >= GIB:
        return f"{b / GIB:.1f} GB"
    if b >= MIB:
        return f"{round(b / MIB):,} MB"
    if b >= 1024:
        return f"{round(b / 1024):,} KB"
    return f"{b} B"


def swap_flush_safe(available_bytes: float, swap_used_bytes: float) -> bool:
    """Flushing swap is only allowed while ``available > swap_used + 512 MiB``."""
    return available_bytes > swap_used_bytes + SAFETY_MARGIN_BYTES


def classify_tmp_entry(name: str, mode: int, uid: int, current_uid: int | None = None) -> tuple[bool, str]:
    """Return ``(safe_to_delete, reason)`` for a top-level /tmp entry.

    ``reason`` is empty for safe entries and a short skip label such as
    ``"socket (skip)"`` or ``"lock (skip)"`` otherwise.
    """
    if current_uid is None:
        current_uid = os.getuid()
    if name in _X11_SOCKET_DIRS:
        return False, "socket (skip)"
    if name in _SYSTEM_TMP_NAMES or name.startswith(_SYSTEM_TMP_PREFIXES):
        return False, "system (skip)"
    # X server lock files (.X0-lock, .X1-lock, ...) and generic .lock/.lck files.
    if (name.startswith(".X") and name.endswith("-lock")) or name.endswith((".lock", ".lck")):
        return False, "lock (skip)"
    if stat.S_ISLNK(mode):
        return False, "symlink (skip)"
    if stat.S_ISSOCK(mode):
        return False, "socket (skip)"
    if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
        return False, "special (skip)"
    if uid != current_uid:
        return False, "system (skip)"
    return True, ""


# --------------------------------------------------------------------------- #
#  /tmp disk cleaner                                                           #
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class TmpEntry:
    name: str
    path: str
    size_bytes: int
    is_dir: bool
    safe: bool
    reason: str = ""

    @property
    def locked(self) -> bool:
        return not self.safe


@dataclass(frozen=True)
class TmpDeletionResult:
    deleted: int
    freed_bytes: int
    errors: tuple[str, ...] = ()


def _tree_size(root: str, budget: int = 20000) -> int:
    """Apparent size of ``root`` without following symlinks (budget-limited)."""
    total = 0
    seen = 0
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    seen += 1
                    if seen > budget:
                        return total
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            if current == root:
                raise
            # Unreadable subdirectory: keep whatever we measured so far.
    return total


def scan_tmp(tmp_dir: str | None = None, max_safe: int = 80, max_skipped: int = 24) -> list[TmpEntry]:
    """Scan immediate children of ``tmp_dir`` (default: module ``TMP_DIR``).

    Safe-to-delete entries come first (largest first), followed by skipped
    system sockets / locks (smallest name order first).
    """
    tmp_dir = tmp_dir or TMP_DIR
    current_uid = os.getuid()
    safe_entries: list[TmpEntry] = []
    skipped: list[TmpEntry] = []
    try:
        with os.scandir(tmp_dir) as it:
            children = list(it)
    except OSError:
        return []

    for child in children:
        name = child.name
        path = os.path.join(tmp_dir, name)
        try:
            st = child.stat(follow_symlinks=False)
        except OSError:
            continue
        mode = st.st_mode
        safe, reason = classify_tmp_entry(name, mode, st.st_uid, current_uid)
        is_dir = stat.S_ISDIR(mode)
        size = 0
        if safe:
            if is_dir:
                try:
                    size = _tree_size(path)
                except OSError:
                    size = 0
            else:
                size = int(st.st_size)
        entry = TmpEntry(name=name, path=path, size_bytes=size, is_dir=is_dir, safe=safe, reason=reason)
        (safe_entries if safe else skipped).append(entry)

    safe_entries.sort(key=lambda e: (-e.size_bytes, e.name.lower()))
    skipped.sort(key=lambda e: e.name.lower())
    return safe_entries[:max_safe] + skipped[:max_skipped]


def reclaimable_bytes(entries: list[TmpEntry]) -> int:
    return sum(e.size_bytes for e in entries if e.safe)


def delete_tmp_entries(paths: list[str], tmp_dir: str | None = None) -> TmpDeletionResult:
    """Delete selected top-level /tmp entries after re-validating each one.

    The safety classification is repeated immediately before deletion so a
    path that morphed into a socket, symlink, lock or another user's file is
    always refused.  Only direct children of ``tmp_dir`` are accepted.
    """
    tmp_dir = tmp_dir or TMP_DIR
    tmp_real = os.path.realpath(tmp_dir)
    current_uid = os.getuid()
    deleted = 0
    freed = 0
    errors: list[str] = []

    for raw in paths:
        if not raw:
            continue
        path = os.path.abspath(raw)
        if os.path.realpath(os.path.dirname(path)) != tmp_real:
            errors.append(f"{os.path.basename(path)}: refused (outside {tmp_dir})")
            continue
        name = os.path.basename(path)
        try:
            st = os.lstat(path)
        except FileNotFoundError:
            continue
        except OSError as exc:
            errors.append(f"{name}: {exc.strerror or exc}")
            continue
        safe, _reason = classify_tmp_entry(name, st.st_mode, st.st_uid, current_uid)
        if not safe:
            errors.append(f"{name}: skipped (unsafe)")
            continue
        try:
            if stat.S_ISDIR(st.st_mode):
                size = _tree_size(path)
                shutil.rmtree(path)
            else:
                size = int(st.st_size)
                os.unlink(path)
            deleted += 1
            freed += size
        except OSError as exc:
            errors.append(f"{name}: {exc.strerror or exc}")

    return TmpDeletionResult(deleted=deleted, freed_bytes=int(freed), errors=tuple(errors))


# --------------------------------------------------------------------------- #
#  Swap flush                                                                  #
# --------------------------------------------------------------------------- #
def flush_swap(timeout: float = 180.0) -> tuple[bool, str]:
    """Run ``pkexec sh -c "swapoff -a && swapon -a"`` and report the outcome."""
    try:
        proc = subprocess.run(
            SWAP_FLUSH_CMD, capture_output=True, text=True, timeout=timeout, check=False
        )
    except FileNotFoundError:
        return False, "pkexec is not installed"
    except subprocess.TimeoutExpired:
        return False, "Swap flush timed out"
    except OSError as exc:
        return False, f"Could not run pkexec: {exc}"
    if proc.returncode == 0:
        return True, "Swap flushed (swapoff + swapon complete)"
    detail = (proc.stderr or proc.stdout or "").strip().splitlines()
    first = detail[0].strip() if detail else ""
    if proc.returncode in (126, 127):
        return False, f"Swap flush not authorized: {first or 'authentication cancelled'}"
    if first:
        return False, f"Swap flush failed: {first}"
    return False, f"Swap flush failed (exit code {proc.returncode})"


# --------------------------------------------------------------------------- #
#  AI unload (ollama stop + llama-server SIGTERM)                              #
# --------------------------------------------------------------------------- #
def _run_cli(cmd: list[str], timeout: float) -> tuple[int, str, str] | None:
    """Run a CLI tool; ``None`` means the executable was not found."""
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError:
        return None
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, "", str(exc)
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def parse_ollama_ps(output: str) -> list[str]:
    """Extract loaded model names from ``ollama ps`` table output."""
    models: list[str] = []
    lines = [ln.strip() for ln in output.splitlines() if ln.strip()]
    for line in lines[1:]:
        parts = line.split()
        if parts:
            models.append(parts[0])
    return list(dict.fromkeys(models))


def list_ollama_models() -> tuple[list[str], list[str]]:
    """Return ``(loaded_models, errors)`` from ``ollama ps``."""
    res = _run_cli(["ollama", "ps"], 3.0)
    if res is None:
        return [], ["ollama CLI not found"]
    code, out, err = res
    if code != 0:
        text = (err or out).strip()
        first = text.splitlines()[0].strip() if text else ""
        return [], [first or f"ollama ps exited with code {code}"]
    return parse_ollama_ps(out), []


def stop_ollama_models() -> tuple[list[str], list[str]]:
    """Stop every model currently loaded by the ollama server."""
    models, errors = list_ollama_models()
    stopped: list[str] = []
    for model in models:
        res = _run_cli(["ollama", "stop", model], 10.0)
        if res is None:
            errors.append("ollama CLI not found")
            break
        code, out, err = res
        if code == 0:
            stopped.append(model)
        else:
            text = (err or out).strip()
            first = text.splitlines()[0].strip() if text else ""
            errors.append(first or f"ollama stop {model} exited with code {code}")
    return stopped, errors


def _stop_llama_server(pid: int) -> tuple[bool, str]:
    try:
        proc = psutil.Process(pid)
        if not proc.name().lower().startswith("llama-server"):
            return False, f"PID {pid} is no longer a llama-server process"
        proc.terminate()
        return True, f"Stopped llama-server (PID {pid})"
    except psutil.NoSuchProcess:
        return False, f"llama-server (PID {pid}) is no longer running"
    except (psutil.Error, OSError) as exc:
        return False, f"Could not stop llama-server (PID {pid}): {exc}"


def unload_ai(target: ProcInfo | None = None) -> tuple[bool, str]:
    """Unload AI memory: ``ollama stop`` for loaded models, SIGTERM llama-server.

    With ``target`` set, only that row is unloaded (an ollama server unloads the
    models it hosts via ``ollama stop``; a llama-server process is terminated).
    Without a target every loaded ollama model and every llama-server is
    unloaded (the top-bar ``Unload AI`` button).
    """
    stopped_models: list[str] = []
    stopped_llama: list[int] = []
    errors: list[str] = []
    target_is_ollama = False

    if target is not None:
        name = (target.name or "").strip().lower()
        if name.startswith("llama-server"):
            ok, message = _stop_llama_server(target.pid)
            if ok:
                stopped_llama.append(target.pid)
            else:
                errors.append(message)
        elif name == "ollama":
            target_is_ollama = True
            stopped_models, model_errors = stop_ollama_models()
            errors.extend(model_errors)
        else:
            return False, f"{target.name} is not an AI runtime"
    else:
        stopped_models, model_errors = stop_ollama_models()
        errors.extend(model_errors)
        try:
            for proc in psutil.process_iter(["pid", "name"]):
                pname = (proc.info.get("name") or "").strip().lower()
                if not pname.startswith("llama-server"):
                    continue
                ok, message = _stop_llama_server(int(proc.info["pid"]))
                if ok:
                    stopped_llama.append(int(proc.info["pid"]))
                elif "no longer running" not in message.lower():
                    errors.append(message)
        except (psutil.Error, OSError) as exc:
            errors.append(str(exc))

    parts: list[str] = []
    if stopped_models:
        parts.append("Unloaded " + ", ".join(stopped_models))
    if stopped_llama:
        parts.append("Stopped llama-server (PID " + ", ".join(str(p) for p in stopped_llama) + ")")

    if parts:
        message = " • ".join(parts)
        if errors:
            message += " — " + "; ".join(errors)
        return True, message
    if errors:
        return False, "; ".join(errors)
    if target_is_ollama:
        return True, "No loaded ollama models to unload"
    return True, "No active AI models or llama-server processes to unload"


# --------------------------------------------------------------------------- #
#  Qt workers                                                                  #
# --------------------------------------------------------------------------- #
class TmpScanWorker(QThread):
    done = pyqtSignal(object)  # list[TmpEntry]

    def __init__(self, tmp_dir: str | None = None, max_safe: int = 80, parent=None) -> None:
        super().__init__(parent)
        self._tmp_dir = tmp_dir
        self._max_safe = max_safe

    def run(self) -> None:  # noqa: D401
        try:
            entries = scan_tmp(self._tmp_dir, self._max_safe)
        except Exception:  # keep the UI responsive even if /tmp vanished
            entries = []
        self.done.emit(entries)


class TmpDeleteWorker(QThread):
    done = pyqtSignal(object)  # TmpDeletionResult

    def __init__(self, paths: list[str], tmp_dir: str | None = None, parent=None) -> None:
        super().__init__(parent)
        self._paths = list(paths)
        self._tmp_dir = tmp_dir

    def run(self) -> None:  # noqa: D401
        try:
            result = delete_tmp_entries(self._paths, self._tmp_dir)
        except Exception as exc:  # pragma: no cover - defensive
            result = TmpDeletionResult(0, 0, (str(exc),))
        self.done.emit(result)


class SwapFlushWorker(QThread):
    done = pyqtSignal(bool, str)

    def run(self) -> None:  # noqa: D401
        try:
            ok, message = flush_swap()
        except Exception as exc:  # pragma: no cover - defensive
            ok, message = False, str(exc)
        self.done.emit(ok, message)


class AiUnloadWorker(QThread):
    done = pyqtSignal(bool, str)

    def __init__(self, target: ProcInfo | None = None, parent=None) -> None:
        super().__init__(parent)
        self._target = target

    def run(self) -> None:  # noqa: D401
        try:
            ok, message = unload_ai(self._target)
        except Exception as exc:  # pragma: no cover - defensive
            ok, message = False, str(exc)
        self.done.emit(ok, message)
