"""Design tokens, fonts and small colour helpers shared across PulseMon."""

from __future__ import annotations

from PyQt6.QtGui import QColor, QFont

# --------------------------------------------------------------------------- #
#  Palette (sampled from the PulseMon design)                                  #
# --------------------------------------------------------------------------- #
BG = "#0E1318"
CARD = "#151C23"
CARD_BORDER = "#232D38"
SIDEBAR_BG = "#11171D"
TOPBAR_BG = "#12181F"

TEXT = "#E9EFF5"
TEXT_SOFT = "#C7D2DD"
MUTED = "#8E9BAB"
DIM = "#647386"

TEAL = "#4FD1C5"
TEAL_DARK = "#1A3336"
TEAL_BORDER = "#3BB8AE"
GREEN = "#34D399"
LIME = "#A3E635"
YELLOW = "#FDE047"
AMBER = "#F6AD55"
ORANGE = "#F59E0B"
RED = "#F87171"
RED_DARK = "#9B2C2C"
AMBER_BTN = "#B7791F"

TRACK = "#26313D"
TRACK_DARK = "#1D252E"
SURFACE_2 = "#1B242E"
SELECT_BG = "#142B2D"

# --------------------------------------------------------------------------- #
#  Fonts                                                                       #
# --------------------------------------------------------------------------- #
FONT_FAMILY = "Inter Variable"


def font(px: float, weight: int = 450, *, tabular: bool = False) -> QFont:
    """Return an Inter font with a specific pixel size and weight.

    PulseMon bundles InterVariable.ttf.  The variable ``wght`` axis is set
    explicitly so every weight renders correctly with Qt 6.12.  ``tabular``
    enables Inter's tabular-figure feature for aligned numeric readouts.
    """
    f = QFont(FONT_FAMILY)
    f.setPixelSize(max(1, int(round(px))))
    weight = int(max(100, min(900, weight)))
    f.setWeight(QFont.Weight(weight))
    try:
        f.setVariableAxis(QFont.Tag(b"wght"), float(weight))
        if tabular:
            f.setFeature(QFont.Tag(b"tnum"), 1)
    except (AttributeError, TypeError):  # pragma: no cover - older Qt fallback
        pass
    f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return f


# --------------------------------------------------------------------------- #
#  Colour helpers                                                              #
# --------------------------------------------------------------------------- #
def qc(value: str | QColor, alpha: float | None = None) -> QColor:
    """Create a QColor from a hex string / QColor, optionally overriding alpha."""
    c = QColor(value) if isinstance(value, str) else QColor(value)
    if alpha is not None:
        c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def mix(a: str | QColor, b: str | QColor, t: float) -> QColor:
    """Linearly interpolate between two colours (t=0 -> a, t=1 -> b)."""
    ca, cb = qc(a), qc(b)
    t = max(0.0, min(1.0, t))
    return QColor(
        round(ca.red() + (cb.red() - ca.red()) * t),
        round(ca.green() + (cb.green() - ca.green()) * t),
        round(ca.blue() + (cb.blue() - ca.blue()) * t),
        round(ca.alpha() + (cb.alpha() - ca.alpha()) * t),
    )


def ramp(stops: list[tuple[float, str]], t: float) -> QColor:
    """Sample a multi-stop colour ramp at position ``t`` in [0, 1]."""
    t = max(0.0, min(1.0, t))
    for i in range(len(stops) - 1):
        p0, c0 = stops[i]
        p1, c1 = stops[i + 1]
        if p0 <= t <= p1:
            local = 0.0 if p1 == p0 else (t - p0) / (p1 - p0)
            return mix(c0, c1, local)
    return qc(stops[-1][1])


# Shared green -> lime -> yellow -> amber ramp used by meters and sparklines.
ENERGY_RAMP: list[tuple[float, str]] = [
    (0.00, "#34D399"),
    (0.24, "#4ADE80"),
    (0.42, "#A3E635"),
    (0.62, "#FDE047"),
    (0.82, "#F59E0B"),
    (1.00, "#F6AD55"),
]

# Green -> yellow -> orange -> red speedometer ramp for the GPU gauge.
GPU_RAMP: list[tuple[float, str]] = [
    (0.00, "#34D399"),
    (0.20, "#6EE7A0"),
    (0.42, "#D9F99D"),
    (0.60, "#FDE047"),
    (0.78, "#FB923C"),
    (0.92, "#F97316"),
    (1.00, "#FB7185"),
]
