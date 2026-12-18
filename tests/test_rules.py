import numpy as np
import pandas as pd

from drought.analysis import confirmations, verdict_for, wshare


def row(**kw):
    base = {"share_main": 0.2, "share_early": 0.2, "share_late": 0.2, "chirps_share": np.nan,
            "vhi_mean": np.nan, "sma_mean": np.nan, "d1_share": 0.1, "d2_share": 0.1,
            "era5_share": np.nan}
    base.update(kw)
    return pd.Series(base)


def test_confirmed_drought():
    k, c = verdict_for(row(share_main=0.7, share_early=0.6, share_late=0.8, vhi_mean=35), True, 2)
    assert k == "drought" and c == ["VHI"]


def test_unconfirmed_drought():
    k, c = verdict_for(row(share_main=0.7, share_early=0.6, share_late=0.8, chirps_share=0.3,
                           vhi_mean=55, sma_mean=-0.2), True, 2)
    assert k == "unconfirmed" and c == []


def test_borderline_when_shift_changes_conclusion():
    assert verdict_for(row(share_main=0.55, share_early=0.4, share_late=0.7), True, 2)[0] == "borderline"
    assert verdict_for(row(share_main=0.45, share_early=0.4, share_late=0.6), True, 2)[0] == "borderline"


def test_local_drought():
    assert verdict_for(row(share_main=0.3, d2_share=0.6), True, 2)[0] == "local"


def test_no_drought():
    assert verdict_for(row(), True, 2)[0] == "none"


def test_preliminary_year_rules():
    assert verdict_for(row(chirps_share=0.7, era5_share=0.6), False, 2)[0] == "prelim_drought"
    assert verdict_for(row(chirps_share=0.1, era5_share=0.2), False, 2)[0] == "prelim_none"
    assert verdict_for(row(chirps_share=0.7, era5_share=0.2), False, 2)[0] == "not_assessed"
    assert verdict_for(row(chirps_share=0.7), False, 2)[0] == "not_assessed"


def test_confirmation_thresholds():
    assert confirmations(row(chirps_share=0.5)) == ["CHIRPS"]
    assert confirmations(row(vhi_mean=40.0)) == []          # потрібно строго < 40
    assert confirmations(row(sma_mean=-1.0)) == ["ґрунт"]


def test_weighted_share():
    v = np.array([[-2.0, 0.0], [-1.0, np.nan]])
    sel = np.ones_like(v, bool)
    w = np.array([[1.0, 1.0], [2.0, 2.0]])
    assert wshare(v, sel, w, -1.0) == 0.75
