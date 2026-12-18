"""Кліматичні індекси: SPEI (логістичний розподіл, L-моменти), SPI (гамма), ГТК, AI, де Мартонна."""
from __future__ import annotations

import numpy as np
from scipy import stats
from scipy.special import ndtri

CLIP = 3.5  # обмеження стандартизованих значень


# --- L-моменти та узагальнений логістичний розподіл (Hosking, 1997) -------------------

def sample_lmoments(x: np.ndarray) -> tuple[float, float, float]:
    """Незміщені вибіркові L-моменти: (λ1, λ2, τ3)."""
    x = np.sort(np.asarray(x, float))
    x = x[np.isfinite(x)]
    n = x.size
    if n < 3:
        return np.nan, np.nan, np.nan
    i = np.arange(1, n + 1)
    b0 = x.mean()
    b1 = np.sum((i - 1) / (n - 1) * x) / n
    b2 = np.sum((i - 1) * (i - 2) / ((n - 1) * (n - 2)) * x) / n
    l1 = b0
    l2 = 2 * b1 - b0
    l3 = 6 * b2 - 6 * b1 + b0
    return l1, l2, (l3 / l2 if l2 > 0 else np.nan)


def glo_fit(x: np.ndarray) -> tuple[float, float, float]:
    """Параметри GLO (ξ, α, k) методом L-моментів."""
    l1, l2, t3 = sample_lmoments(x)
    if not np.isfinite(t3) or l2 <= 0:
        return np.nan, np.nan, np.nan
    k = -t3
    if abs(k) < 1e-6:
        return l1, l2, 0.0
    if abs(k) >= 1:
        return np.nan, np.nan, np.nan
    kp = k * np.pi
    alpha = l2 * np.sin(kp) / kp
    xi = l1 - alpha * (1.0 / k - np.pi / np.sin(kp))
    return xi, alpha, k


def glo_cdf(x, xi, alpha, k):
    x = np.asarray(x, float)
    if not np.isfinite(alpha):
        return np.full_like(x, np.nan)
    z = (x - xi) / alpha
    if k == 0:
        y = z
    else:
        arg = 1 - k * z
        with np.errstate(invalid="ignore", divide="ignore"):
            y = np.where(arg > 0, -np.log(np.where(arg > 0, arg, 1)) / k,
                         np.inf if k > 0 else -np.inf)
    return 1.0 / (1.0 + np.exp(-y))


def to_normal(F: np.ndarray) -> np.ndarray:
    F = np.clip(np.asarray(F, float), 1e-7, 1 - 1e-7)
    return np.clip(ndtri(F), -CLIP, CLIP)


def spei_series(d: np.ndarray, ref: np.ndarray) -> np.ndarray:
    """SPEI для ряду водного балансу d (P−PET); розподіл підібрано за ref (норма)."""
    ref = ref[np.isfinite(ref)]
    if ref.size < 10:
        return np.full_like(np.asarray(d, float), np.nan)
    xi, a, k = glo_fit(ref)
    out = to_normal(glo_cdf(d, xi, a, k))
    return np.where(np.isfinite(d), out, np.nan)


def spi_series(p: np.ndarray, ref: np.ndarray) -> np.ndarray:
    """SPI: гамма-розподіл (максимальна правдоподібність) з урахуванням нульових сум."""
    p = np.asarray(p, float)
    ref = ref[np.isfinite(ref)]
    if ref.size < 10:
        return np.full_like(p, np.nan)
    q = np.mean(ref <= 0)
    pos = ref[ref > 0]
    if pos.size < 8 or np.allclose(pos, pos[0]):
        return np.full_like(p, np.nan)
    a, _, scale = stats.gamma.fit(pos, floc=0)
    F = q + (1 - q) * stats.gamma.cdf(np.where(p > 0, p, 0), a, scale=scale)
    F = np.where(p <= 0, q / 2 if q > 0 else 1e-7, F)
    return np.where(np.isfinite(p), to_normal(F), np.nan)


def standardize_grid(x: np.ndarray, years: np.ndarray, norm: tuple[int, int], kind: str) -> np.ndarray:
    """x: (рік, y, x) або (рік, точка). Стандартизація по кожній клітинці окремо."""
    ref_idx = (years >= norm[0]) & (years <= norm[1])
    flat = x.reshape(x.shape[0], -1)
    out = np.full_like(flat, np.nan, dtype=float)
    fn = spei_series if kind == "spei" else spi_series
    for j in range(flat.shape[1]):
        col = flat[:, j]
        if np.isfinite(col[ref_idx]).sum() >= 10:
            out[:, j] = fn(col, col[ref_idx])
    return out.reshape(x.shape)


# --- ГТК Селянинова ---------------------------------------------------------------------

def active_period(t: np.ndarray, base: float = 10.0, window: int = 5) -> tuple[int, int] | None:
    """Індекси першого й останнього дня, коли ковзна 5-денна середня температура > base."""
    t = np.asarray(t, float)
    if t.size < window:
        return None
    k = np.ones(window) / window
    tt = np.convolve(np.nan_to_num(t, nan=-99), k, mode="same")
    idx = np.where(tt > base)[0]
    if idx.size == 0:
        return None
    return int(idx[0]), int(idx[-1])


def gtk(p: np.ndarray, t: np.ndarray, sel: np.ndarray | None = None, base: float = 10.0) -> float:
    """ГТК = ΣR / (0,1·ΣT) за період стійко вище base; sel — додаткова маска днів (сезон)."""
    p = np.asarray(p, float)
    t = np.asarray(t, float)
    per = active_period(t, base)
    if per is None:
        return np.nan
    days = np.zeros(t.size, bool)
    days[per[0]:per[1] + 1] = True
    if sel is not None:
        days &= sel
    warm = days & (t > base)
    st = np.nansum(t[warm])
    if st <= 0:
        return np.nan
    return float(np.nansum(p[days]) / (0.1 * st))


def gtk_class(v: float) -> str:
    if not np.isfinite(v):
        return "—"
    if v < 0.4:
        return "дуже сильна посуха"
    if v < 0.7:
        return "посушливо"
    if v < 1.0:
        return "недостатнє зволоження"
    if v <= 1.3:
        return "достатнє зволоження"
    return "надмірне зволоження"


# --- Річні індекси ------------------------------------------------------------------------

def aridity_index(p_year, pet_year):
    return np.asarray(p_year, float) / np.asarray(pet_year, float)


def ai_class(v: float) -> str:
    if v < 0.05:
        return "гіпераридний"
    if v < 0.20:
        return "аридний"
    if v < 0.50:
        return "напіваридний"
    if v <= 0.65:
        return "сухий субгумідний"
    return "гумідний"


def de_martonne(p_year, t_year):
    return np.asarray(p_year, float) / (np.asarray(t_year, float) + 10.0)


def de_martonne_class(v: float) -> str:
    if v < 10:
        return "аридний"
    if v < 20:
        return "посушливий"
    if v < 24:
        return "середземноморський"
    if v < 28:
        return "напівгумідний"
    if v < 35:
        return "гумідний"
    return "дуже гумідний"
