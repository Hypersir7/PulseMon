# PulseMon

A dark, frameless Linux desktop dashboard for live system telemetry, built with **Python + PyQt6**.

PulseMon samples the machine every 1.5 seconds (configurable in Settings) using `psutil` and
`nvidia-smi`, and renders everything with hand-painted vector widgets — no external images or
web views required.

## Features

- **Monitor tab:** CPU, memory and GPU overview cards, per-core load, temperatures, sparklines,
  and a top-memory process list with **Stop** (SIGTERM) and **Force Stop** (confirm → SIGKILL).
- **Processes tab:** searchable, sortable list of all running processes with the same actions.
- **Memory tab:** live RAM and swap meters with safe headroom checks, one-click **Flush Swap**,
  `/tmp` usage and a safety-aware **/tmp Disk Cleaner**, per-process swap usage, and an
  **Unload AI** action for Ollama and `llama-server` models.
- **GPU tab:** NVIDIA adapter statistics, compute applications and VRAM usage.
- **Settings tab:** telemetry refresh interval (1.0 / 1.5 / 2.0 / 3.0 s) and app info.
- **Frameless native UI:** custom sidebar, vector icons, bundled Inter font and an offscreen-
  testable Qt architecture.

### Safety notes

- Protected system processes (root-owned or critical desktop services) cannot be stopped from
  the UI.
- **Flush Swap** runs `pkexec` and is disabled unless available RAM exceeds used swap by at
  least 512 MB.
- The `/tmp` cleaner skips system sockets/locks, live sockets, symlinks, FIFOs, non-owned files
  and protected system entries, and re-validates every path before deletion.

## Requirements

- Linux (developed on Ubuntu) with Python 3.10+
- [PyQt6](https://pypi.org/project/PyQt6/) and [psutil](https://pypi.org/project/psutil/)
  (see `requirements.txt`)
- Optional: `nvidia-smi` for GPU telemetry, the `ollama` CLI / `llama-server` for AI unloading,
  and `pkexec` + `swapoff`/`swapon` for **Flush Swap**

## Installation

```bash
git clone https://github.com/Hypersir7/PulseMon.git
cd PulseMon
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

The bundled Inter font (`assets/fonts/InterVariable.ttf`) and app icon are included in the
repository.

## Usage

```bash
./run.sh
```

`run.sh` starts `python -m pulsecore.main` from any working directory, preferring the project's
`.venv` and falling back to the system `python3` if no virtualenv is present.

### Desktop launcher

`PulseMon.desktop` can be launched directly from the project folder. To install it for your
application menu with portable absolute paths:

```bash
./install.sh
```

Uninstall by removing `~/.local/share/applications/pulsemon.desktop`.

## Tests

```bash
QT_QPA_PLATFORM=offscreen PYTHONPATH=. .venv/bin/python -m unittest discover -s tests -v
```

The suite covers swap-safety gating, `/tmp` classification/scanning/deletion against temporary
fixtures, `ollama ps` parsing and unload flows with mocked CLIs, sample rendering, the Memory
table/toolbar, and `MainWindow` page-mode wiring. UI tests use the `offscreen` Qt platform and
never touch the real `/tmp` or the network.

## Project layout

```text
run.sh                    launcher (uses .venv when available)
install.sh                installs a desktop entry for the current user
PulseMon.desktop          portable desktop entry
requirements.txt          Python dependencies
assets/                   Inter font, app icon
pulsecore/
  main.py                 entry point, font/app icon setup
  window.py               frameless window, sidebar, top bar, page wiring
  telemetry.py            sampler + TelemetryService (1.5 s QThread)
  theme.py                palette, fonts, color ramps
  icons.py                vector icon set (QPainter)
  widgets.py              Card, PillButton, BufferBadge, Toast, toggles…
  cards.py                CPU / Memory / GPU cards (Monitor page)
  pages.py                Monitor, Processes, GPU, Settings pages
  process_table.py        live process table + Force Stop popup
  memory.py               /tmp scan & delete, swap flush, AI unload, Qt workers
  memory_cards.py         System RAM / Swap Control / /tmp RAM Disk cards
  memory_table.py         Per-Process Swap & RAM table
  memory_cleaner.py       /tmp Disk Cleaner checklist
  memory_page.py          Memory tab composition + worker orchestration
tests/
  test_memory.py          backend + UI tests
```

## License

Licensed under the [MIT License](LICENSE). © 2026 Hypersir7.
