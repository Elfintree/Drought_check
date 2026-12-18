"""Карти для слайдів (PNG): SPEI посушливих років, частота весняних і літніх посух."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import BoundaryNorm, ListedColormap  # noqa: E402

from .regions import Region  # noqa: E402

FONT = "Calibri"
plt.rcParams["font.family"] = [FONT, "Arial", "DejaVu Sans"]

# Категорії SPEI: від екстремальної посухи до вологого
SPEI_BOUNDS = [-10, -2.0, -1.5, -1.0, 1.0, 10]
SPEI_COLORS = ["7F2704", "C2571A", "F0A35E", "EDEAE4", "4E9A8F"]
SPEI_LABELS = ["екстремальна (≤ −2)", "сильна (−2…−1,5)", "помірна (−1,5…−1)", "близько до норми",
               "вологіше за норму (> 1)"]
FREQ_COLORS = ["F7EBDD", "EFCB9F", "E3A363", "C9712F", "9A4A17", "5E2A0B"]
FREQ_BOUNDS = [0, 10, 15, 20, 25, 30, 101]


def _hex(c: str) -> str:
    return "#" + c


def _iter_polys(geom):
    if geom.geom_type == "Polygon":
        yield geom
    else:
        yield from geom.geoms


def _outline(ax, geom, lw, color):
    for poly in _iter_polys(geom):
        x, y = poly.exterior.xy
        ax.plot(x, y, color=color, lw=lw, solid_joinstyle="round")


def _frame(region: Region, width_in: float):
    w, s, e, n = region.geom.bounds
    k = 1 / np.cos(np.deg2rad((s + n) / 2))
    pad = 0.03 * max(e - w, n - s)
    h_in = width_in * (n - s + 2 * pad) * k / (e - w + 2 * pad)
    fig = plt.figure(figsize=(width_in, h_in), dpi=220)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(w - pad, e + pad)
    ax.set_ylim(s - pad, n + pad)
    ax.set_aspect(k)
    ax.axis("off")
    return fig, ax


def aspect_ratio(region: Region) -> float:
    """Висота/ширина карти."""
    w, s, e, n = region.geom.bounds
    k = 1 / np.cos(np.deg2rad((s + n) / 2))
    pad = 0.03 * max(e - w, n - s)
    return (n - s + 2 * pad) * k / (e - w + 2 * pad)


def _clip_grid(lat, lon, grid, mask):
    g = np.where(mask, grid, np.nan)
    return np.ma.masked_invalid(g)


def _districts(ax, region: Region, numbers=True, fs=9):
    for d in region.districts:
        _outline(ax, d.geom, 0.6, "#FFFFFF")
    _outline(ax, region.geom, 1.1, "#3B3B3B")
    if numbers:
        for d in region.districts:
            p = d.geom.representative_point()
            ax.text(p.x, p.y, str(d.number), ha="center", va="center", fontsize=fs, fontweight="bold",
                    color="#2B2B2B", bbox=dict(boxstyle="circle,pad=0.25", fc="white", ec="#3B3B3B", lw=0.6))


def spei_map(path: Path, region: Region, lat, lon, grid, mask, width_in=3.0, numbers=True, fs=9):
    fig, ax = _frame(region, width_in)
    cmap = ListedColormap([_hex(c) for c in SPEI_COLORS])
    norm = BoundaryNorm(SPEI_BOUNDS, cmap.N)
    ax.pcolormesh(lon, lat, _clip_grid(lat, lon, grid, mask), cmap=cmap, norm=norm, shading="nearest")
    _districts(ax, region, numbers, fs)
    fig.savefig(path, transparent=True)
    plt.close(fig)
    return path


def freq_map(path: Path, region: Region, lat, lon, freq, mask, width_in=4.2, fs=11):
    fig, ax = _frame(region, width_in)
    cmap = ListedColormap([_hex(c) for c in FREQ_COLORS])
    norm = BoundaryNorm(FREQ_BOUNDS, cmap.N)
    ax.pcolormesh(lon, lat, _clip_grid(lat, lon, freq, mask), cmap=cmap, norm=norm, shading="nearest")
    _districts(ax, region, True, fs)
    fig.savefig(path, transparent=True)
    plt.close(fig)
    return path


def freq_legend():
    labels = ["< 10 %", "10–15 %", "15–20 %", "20–25 %", "25–30 %", "≥ 30 %"]
    return list(zip(FREQ_COLORS, labels))


def spei_legend():
    return list(zip(SPEI_COLORS, SPEI_LABELS))
