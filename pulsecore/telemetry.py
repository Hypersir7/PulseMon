"""Live system telemetry collection (psutil + nvidia-smi) on a worker thread."""

from __future__ import annotations

import os
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass, field

import psutil
from PyQt6.QtCore import QThread, pyqtSignal

GIB = 1024 ** 3
MIB = 1024 ** 2

# Processes that must never be stopped from the UI.
PROTECTED_NAMES = {
    "systemd", "gnome-shell", "xorg", "xwayland", "opencode", "opencode-cli",
    "init", "kthreadd", "sudo", "gdm", "gdm3", "sddm", "sshd", "dbus-daemon",
    "systemd-journald", "systemd-logind", "systemd-udevd", "polkitd",
    "pipewire", "wireplumber", "networkmanager", "snapd", "upowerd",
    "packagekitd", "rtkit-daemon", "accounts-daemon", "avahi-daemon",
    "cron", "rsyslogd", "udisksd", "wpa_supplicant", "modemmanager",
    "switcheroo-control", "power-profiles-daemon", "displaymanager",
    "pulseaudio", "systemd-resolved", "systemd-timesyncd", "thermald",
    "irqbalance", "kerneloops", "unattended-upgr", "apparmor",
}

GPU_NAME_LABELS = {
    "python3.12": "python3",
    "python3.11": "python3",
    "python3.10": "python3",
    "python3.13": "python3",
    "python": "python3",
}

# Local AI runtimes surfaced as "AI Model" on the Memory tab.
AI_PROCESS_NAMES = frozenset({"ollama", "llama-server"})


def is_ai_process(name: str) -> bool:
    lower = (name or "").strip().lower()
    return lower in AI_PROCESS_NAMES or lower.startswith("llama-server")


@dataclass(frozen=True)
class GpuApp:
    pid: int
    name: str
    path: str
    used_mib: float


@dataclass(frozen=True)
class GpuInfo:
    available: bool = False
    name: str = ""
    driver: str = ""
    temp_c: float | None = None
    util_percent: float = 0.0
    mem_used_mib: float = 0.0
    mem_total_mib: float = 0.0
    apps: tuple[GpuApp, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ProcInfo:
    pid: int
    name: str
    username: str
    ram_mb: float
    mem_percent: float
    cpu_percent: float
    status: str
    protected: bool
    gpu_active: bool
    gpu_mib: float = 0.0
    swap_mb: float = 0.0

    @property
    def is_ai(self) -> bool:
        return is_ai_process(self.name)

    @property
    def badge(self) -> str:
        if self.protected:
            return "protected"
        if self.gpu_active:
            return "gpu_active"
        return "running"


@dataclass(frozen=True)
class Sample:
    timestamp: float
    cpu_percent: float
    cpu_cores: tuple[float, ...]
    cpu_temp: float | None
    cpu_history: tuple[float, ...]
    core_count: int
    mem_total_gb: float
    mem_used_gb: float
    mem_available_gb: float
    mem_percent: float
    swap_used_gb: float
    swap_total_gb: float
    swap_percent: float
    gpu: GpuInfo
    processes: tuple[ProcInfo, ...]
    # Detailed memory breakdown + exact byte counts for the Memory tab.
    mem_active_gb: float = 0.0
    mem_cached_gb: float = 0.0
    mem_buffers_gb: float = 0.0
    mem_free_gb: float = 0.0
    mem_available_bytes: int = 0
    swap_used_bytes: int = 0
    swap_total_bytes: int = 0
    tmp_total_bytes: int = 0
    tmp_used_bytes: int = 0
    tmp_free_bytes: int = 0
    tmp_percent: float = 0.0
    tmp_fstype: str = ""


# --------------------------------------------------------------------------- #
#  Platform probes                                                             #
# --------------------------------------------------------------------------- #
def _read_cpu_temp() -> float | None:
    try:
        temps = psutil.sensors_temperatures(fahrenheit=False)
    except Exception:
        temps = {}
    for key in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "cpu-thermal", "soc_thermal", "acpitz"):
        entries = temps.get(key)
        if not entries:
            continue
        if key == "coretemp":
            for entry in entries:
                if "package" in (entry.label or "").lower() and entry.current:
                    return float(entry.current)
        valid = [float(e.current) for e in entries if getattr(e, "current", None)]
        if valid:
            return max(valid) if key == "coretemp" else valid[0]
    # Fallback to sysfs thermal zones.
    try:
        for zone in sorted(os.listdir("/sys/class/thermal")):
            if not zone.startswith("thermal_zone"):
                continue
            with open(f"/sys/class/thermal/{zone}/type", encoding="utf-8") as fh:
                ztype = fh.read().strip().lower()
            if ztype in ("x86_pkg_temp", "tcpu", "cpu-thermal", "cpu_thermal"):
                with open(f"/sys/class/thermal/{zone}/temp", encoding="utf-8") as fh:
                    return int(fh.read().strip()) / 1000.0
    except OSError:
        pass
    return None


def _read_vm_swap_mb(pid: int) -> float:
    """Read per-process swapped-out memory from ``/proc/<pid>/status``."""
    try:
        with open(f"/proc/{pid}/status", "rb") as fh:
            for raw in fh:
                if raw.startswith(b"VmSwap:"):
                    return float(raw.split()[1]) / 1024.0
    except (OSError, ValueError, IndexError):
        pass
    return 0.0


def _fstype_for_path(path: str) -> str:
    """Return the filesystem type of the mount containing ``path``."""
    target = os.path.realpath(path)
    best_mount, best_fstype = "", ""
    try:
        with open("/proc/mounts", encoding="utf-8") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) < 3:
                    continue
                mount = parts[1].replace("\\040", " ")
                if target == mount or target.startswith(mount.rstrip("/") + "/"):
                    if len(mount) >= len(best_mount):
                        best_mount, best_fstype = mount, parts[2]
    except OSError:
        return ""
    return best_fstype


def _run(cmd: list[str], timeout: float = 1.5) -> tuple[int, str] | None:
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.returncode, proc.stdout.strip()


def _gpu_snapshot() -> GpuInfo:
    base = ["nvidia-smi"]
    gpu_res = _run(base + [
        "--query-gpu=name,temperature.gpu,utilization.gpu,memory.used,memory.total,driver_version",
        "--format=csv,noheader,nounits",
    ])
    if gpu_res is None or gpu_res[0] != 0 or not gpu_res[1]:
        return GpuInfo(available=False)
    first_line = gpu_res[1].splitlines()[0]
    parts = [p.strip() for p in first_line.split(",")]
    if len(parts) < 5:
        return GpuInfo(available=False)

    def num(text: str, default: float = 0.0) -> float:
        try:
            return float(text)
        except (TypeError, ValueError):
            return default

    name = parts[0]
    temp = num(parts[1], float("nan"))
    util = max(0.0, min(100.0, num(parts[2])))
    mem_used = max(0.0, num(parts[3]))
    mem_total = max(0.0, num(parts[4]))
    driver = parts[5] if len(parts) > 5 else ""

    apps: list[GpuApp] = []
    apps_res = _run(base + [
        "--query-compute-apps=pid,process_name,used_memory",
        "--format=csv,noheader,nounits",
    ])
    if apps_res and apps_res[0] == 0 and apps_res[1]:
        for raw_line in apps_res[1].splitlines():
            chunks = [c.strip() for c in raw_line.split(",")]
            if len(chunks) < 3:
                continue
            try:
                pid = int(chunks[0])
            except ValueError:
                continue
            mem = num(chunks[-1], 0.0)
            path = ",".join(chunks[1:-1]).strip()
            base_name = os.path.basename(path.replace("\\", "/")) if path else ""
            if not base_name or base_name.lower() in ("[not supported]", "[n/a]", "n/a"):
                try:
                    with open(f"/proc/{pid}/comm", encoding="utf-8") as fh:
                        base_name = fh.read().strip()
                except OSError:
                    base_name = f"pid {pid}"
            label = GPU_NAME_LABELS.get(base_name.lower(), base_name)
            apps.append(GpuApp(pid=pid, name=label, path=path, used_mib=mem))
    apps.sort(key=lambda a: a.used_mib, reverse=True)
    return GpuInfo(
        available=True,
        name=name,
        driver=driver,
        temp_c=None if temp != temp else temp,
        util_percent=util,
        mem_used_mib=mem_used,
        mem_total_mib=mem_total,
        apps=tuple(apps),
    )


# --------------------------------------------------------------------------- #
#  Sampler                                                                     #
# --------------------------------------------------------------------------- #
class Sampler:
    """Stateful collector; must be primed once before repeated ``collect`` calls."""

    def __init__(self, history_len: int = 48) -> None:
        self._history: deque[float] = deque(maxlen=history_len)
        self._total_mem = psutil.virtual_memory().total
        self.protected_pids = self._compute_protected_pids()
        self._tmp_dir = "/tmp"
        self._tmp_fstype = _fstype_for_path(self._tmp_dir)
        self._primed = False

    @staticmethod
    def _compute_protected_pids() -> set[int]:
        pids: set[int] = {1, os.getpid()}
        try:
            current = psutil.Process(os.getpid())
            for parent in current.parents():
                pids.add(parent.pid)
        except (psutil.Error, OSError):
            pass
        return pids

    def prime(self) -> None:
        """Prime CPU counters, collect a short real history for the sparkline."""
        if self._primed:
            return
        self._primed = True
        try:
            psutil.cpu_percent(interval=None)
            psutil.cpu_percent(percpu=True, interval=None)
        except Exception:
            pass
        # Prime per-process CPU counters.
        for proc in psutil.process_iter(["pid"]):
            try:
                proc.cpu_percent(None)
            except (psutil.Error, OSError):
                continue
        # Sample the recent real CPU activity quickly so the sparkline already
        # has a live waveform when the first frame is shown.
        for _ in range(20):
            time.sleep(0.03)
            try:
                value = psutil.cpu_percent(interval=None)
            except Exception:
                break
            self._history.append(max(0.0, min(100.0, value)))

    def collect(self) -> Sample:
        if not self._primed:
            self.prime()

        cpu = max(0.0, min(100.0, float(psutil.cpu_percent(interval=None))))
        cores = tuple(max(0.0, min(100.0, float(c))) for c in psutil.cpu_percent(percpu=True, interval=None))
        self._history.append(cpu)

        vm = psutil.virtual_memory()
        sw = psutil.swap_memory()
        used = max(0, vm.total - vm.available)
        try:
            tmpdu = psutil.disk_usage(self._tmp_dir)
            tmp_total, tmp_used, tmp_free = tmpdu.total, tmpdu.used, tmpdu.free
            tmp_percent = float(tmpdu.percent)
        except OSError:
            tmp_total = tmp_used = tmp_free = 0
            tmp_percent = 0.0

        gpu = _gpu_snapshot()
        gpu_by_pid: dict[int, float] = {}
        for app in gpu.apps:
            gpu_by_pid[app.pid] = gpu_by_pid.get(app.pid, 0.0) + app.used_mib

        processes: list[ProcInfo] = []
        for proc in psutil.process_iter(["pid", "name", "username", "memory_info"]):
            try:
                info = proc.info
                pid = int(info["pid"])
                name = info.get("name") or f"pid {pid}"
                username = info.get("username") or "—"
                mem_info = info.get("memory_info")
                rss = float(mem_info.rss) if mem_info is not None else 0.0
                if rss <= 0:
                    continue
                try:
                    cpu_pct = float(proc.cpu_percent(None))
                except (psutil.Error, OSError):
                    cpu_pct = 0.0
                lower = name.lower()
                protected = (
                    pid in self.protected_pids
                    or username == "root"
                    or lower in PROTECTED_NAMES
                )
                gpu_active = pid in gpu_by_pid
                processes.append(ProcInfo(
                    pid=pid,
                    name=name,
                    username=username,
                    ram_mb=rss / MIB,
                    mem_percent=(rss / self._total_mem * 100.0) if self._total_mem else 0.0,
                    cpu_percent=max(0.0, cpu_pct),
                    status="sleeping",
                    protected=protected,
                    gpu_active=gpu_active,
                    gpu_mib=gpu_by_pid.get(pid, 0.0),
                    swap_mb=_read_vm_swap_mb(pid),
                ))
            except (psutil.NoSuchProcess, psutil.ZombieProcess, psutil.AccessDenied, OSError):
                continue

        return Sample(
            timestamp=time.time(),
            cpu_percent=cpu,
            cpu_cores=cores,
            cpu_temp=_read_cpu_temp(),
            cpu_history=tuple(self._history),
            core_count=len(cores) or 1,
            mem_total_gb=vm.total / GIB,
            mem_used_gb=used / GIB,
            mem_available_gb=vm.available / GIB,
            mem_percent=(used / vm.total * 100.0) if vm.total else 0.0,
            swap_used_gb=sw.used / GIB,
            swap_total_gb=sw.total / GIB,
            swap_percent=float(sw.percent),
            gpu=gpu,
            processes=tuple(processes),
            mem_active_gb=vm.active / GIB,
            mem_cached_gb=vm.cached / GIB,
            mem_buffers_gb=vm.buffers / GIB,
            mem_free_gb=vm.free / GIB,
            mem_available_bytes=int(vm.available),
            swap_used_bytes=int(sw.used),
            swap_total_bytes=int(sw.total),
            tmp_total_bytes=int(tmp_total),
            tmp_used_bytes=int(tmp_used),
            tmp_free_bytes=int(tmp_free),
            tmp_percent=tmp_percent,
            tmp_fstype=self._tmp_fstype,
        )


class TelemetryService(QThread):
    """Background thread emitting a fresh :class:`Sample` every interval."""

    sample_ready = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self, interval_ms: int = 1500, parent=None) -> None:
        super().__init__(parent)
        self._interval_s = max(0.2, interval_ms / 1000.0)
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._sampler = Sampler()

    def set_interval_ms(self, interval_ms: int) -> None:
        self._interval_s = max(0.2, interval_ms / 1000.0)
        self._wake.set()

    def refresh_now(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def run(self) -> None:  # noqa: D401 - QThread entry point
        self._sampler.prime()
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                sample = self._sampler.collect()
                self.sample_ready.emit(sample)
            except Exception as exc:  # keep the UI alive even if a probe hiccups
                self.error.emit(str(exc))
            elapsed = time.monotonic() - started
            wait_for = max(0.05, self._interval_s - elapsed)
            self._wake.wait(wait_for)
            self._wake.clear()
