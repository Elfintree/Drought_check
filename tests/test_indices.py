import numpy as np
import pytest

from drought import indices as ix


def test_lmoments_match_lmoments3():
    lm3 = pytest.importorskip("lmoments3")
    rng = np.random.default_rng(1)
    x = rng.normal(50, 20, 30)
    l1, l2, t3 = ix.sample_lmoments(x)
    ref = lm3.lmom_ratios(x, nmom=3)
    assert l1 == pytest.approx(ref[0])
    assert l2 == pytest.approx(ref[1])
    assert t3 == pytest.approx(ref[2])


def test_glo_cdf_matches_lmoments3():
    lm3 = pytest.importorskip("lmoments3")
    from lmoments3 import distr
    rng = np.random.default_rng(2)
    x = rng.gamma(4, 20, 30) - 150
    xi, a, k = ix.glo_fit(x)
    p = distr.glo.lmom_fit(x)
    assert xi == pytest.approx(p["loc"], rel=1e-6)
    assert a == pytest.approx(p["scale"], rel=1e-6)
    # lmoments3 використовує scipy-параметр c = −k? звіряємо саму функцію розподілу
    q = np.linspace(x.min(), x.max(), 7)
    assert ix.glo_cdf(q, xi, a, k) == pytest.approx(distr.glo.cdf(q, **p), abs=1e-6)


def test_spei_is_standard_normal_on_reference():
    rng = np.random.default_rng(3)
    d = rng.normal(-200, 60, 30)
    s = ix.spei_series(d, d)
    assert abs(np.mean(s)) < 0.1
    assert 0.85 < np.std(s) < 1.15
    assert np.argmin(s) == np.argmin(d)


def test_spei_extreme_values_clipped():
    ref = np.random.default_rng(4).normal(0, 1, 30)
    s = ix.spei_series(np.array([-100.0, 100.0]), ref)
    assert s[0] == -ix.CLIP and s[1] == ix.CLIP


def test_spi_monotone_and_centered():
    rng = np.random.default_rng(5)
    p = rng.gamma(5, 40, 30)
    s = ix.spi_series(np.sort(p), p)
    assert np.all(np.diff(s) >= 0)
    assert abs(np.median(s)) < 0.2


def test_standardize_grid_keeps_nan_outside():
    years = np.arange(1991, 2026)
    rng = np.random.default_rng(6)
    x = rng.normal(0, 1, (years.size, 2, 2))
    x[:, 0, 0] = np.nan
    out = ix.standardize_grid(x, years, (1991, 2020), "spei")
    assert np.isnan(out[:, 0, 0]).all()
    assert np.isfinite(out[:, 1, 1]).all()


def test_gtk_simple_case():
    # 100 днів по 20 °C, 1 мм на добу: ГТК = 100 / (0,1 * 2000) = 0,5
    t = np.r_[np.full(20, 5.0), np.full(100, 20.0), np.full(20, 5.0)]
    p = np.r_[np.zeros(20), np.ones(100), np.zeros(20)]
    assert ix.gtk(p, t) == pytest.approx(0.5, rel=0.05)


def test_gtk_cold_year_is_nan():
    assert np.isnan(ix.gtk(np.ones(50), np.full(50, 5.0)))


@pytest.mark.parametrize("v,cls", [(0.3, "дуже сильна посуха"), (0.6, "посушливо"),
                                   (0.9, "недостатнє зволоження"), (1.2, "достатнє зволоження"),
                                   (1.5, "надмірне зволоження")])
def test_gtk_classes(v, cls):
    assert ix.gtk_class(v) == cls


def test_ai_and_de_martonne():
    assert ix.aridity_index(450, 900) == pytest.approx(0.5)
    assert ix.ai_class(0.45) == "напіваридний"
    assert ix.ai_class(0.7) == "гумідний"
    assert ix.de_martonne(500, 10) == pytest.approx(25)
    assert ix.de_martonne_class(18) == "посушливий"
