"""PulseMon entry point: ``python -m pulsecore.main``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QFontDatabase, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication

from . import __version__
from .icons import draw_named
from .theme import FONT_FAMILY
from .window import MainWindow

ROOT = Path(__file__).resolve().parent.parent
FONT_CANDIDATES = [
    ROOT / "assets" / "fonts" / "InterVariable.ttf",
    Path("/usr/share/fonts/truetype/inter/InterVariable.ttf"),
]


def _load_fonts() -> str:
    for path in FONT_CANDIDATES:
        if path.exists():
            font_id = QFontDatabase.addApplicationFont(str(path))
            if font_id >= 0:
                families = QFontDatabase.applicationFontFamilies(font_id)
                if families:
                    return families[0]
    # Fallback when the bundled font is missing.
    fallback = QFontDatabase.families()
    for name in ("Inter", "Inter Variable", "Noto Sans", "DejaVu Sans"):
        if name in fallback:
            return name
    return "Sans Serif"


def _app_icon() -> QIcon:
    icon = QIcon()
    for size in (32, 48, 64, 128, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        draw_named(p, QRectF(0, 0, size, size), "pulse_logo", "#4FD1C5", max(2.0, size * 0.075))
        p.end()
        icon.addPixmap(pm)
    return icon


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pulsemon", description="PulseMon live system telemetry dashboard")
    parser.add_argument("--version", action="version", version=f"PulseMon {__version__}")
    args = parser.parse_args(argv)

    app = QApplication(sys.argv[:1])
    app.setApplicationName("PulseMon")
    app.setApplicationDisplayName("PulseMon")
    app.setOrganizationName("PulseMon")
    app.setStyle("Fusion")

    family = _load_fonts()
    if family != FONT_FAMILY:
        # Emergency fallback if the bundled Inter font could not be loaded.
        import pulsecore.theme as theme_module
        theme_module.FONT_FAMILY = family

    app.setWindowIcon(_app_icon())
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
