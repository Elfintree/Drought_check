"""Розрахунок індексів, часток площі під посухою та висновків по роках.

Вхід: папка data/<область>_<роки>/ із завантаженими даними.
Вихід: папка results/ у ній — years.csv, districts.csv, grids.npz, results.json.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from . import config
from . import indices as ix
from .regions import Region, grid_masks, load_region

log = logging.getLogger("drought.analysis")
# клітинки поза областю — NaN; попередження про порожні середні там очікувані
warnings.filterwarnings("ignore", "Mean of empty slice", RuntimeWarning)
warnings.filterwarnings("ignore", "All-NaN slice encountered", RuntimeWarning)


# --- Допоміжне ---------------------------------------------------------------------

def months_of(season: str) -> list[int]:
    a, b = config.SEASONS[season]
    return list(range(a, b + 1))


def wshare(values: np.ndarray, sel: np.ndarray, w: np.ndarray, thr: float) -> float:
    """Частка площі (зважена cos(lat)) серед клітинок sel зі значенням ≤ thr."""
    ok = sel & np.isfinite(values)
    tot = w[ok].sum()
    return float(w[ok & (values <= thr)].sum() / tot) if tot > 0 else np.nan


def wmean(values: np.ndarray, sel: np.ndarray, w: np.ndarray) -> float:
    ok = sel & np.isfinite(values)
    tot = w[ok].sum()
    return float((values[ok] * w[ok]).sum() / tot) if tot > 0 else np.nan


def _manifest_ok(root: Path) -> dict:
    p = root / "manifest.json"
    if not p.exists():
        return {}
    files = json.loads(p.read_text(encoding="utf-8"))["files"]
    return {k: v for k, v in files.items() if v.get("qc", {}).get("ok")}


# --- Завантаження сирих даних ------------------------------------------------------------

def load_terraclimate(root: Path, ok: dict):
    import xarray as xr
    years = sorted({int(k.split("_")[-1][:4]) for k in ok if k.startswith("terraclimate/")})
    years = [y for y in years if all(f"terraclimate/{v}_{y}.nc" in ok for v in config.TERRACLIMATE_VARS)]
    if not years:
        raise RuntimeError("Немає жодного повного року TerraClimate — спершу запустіть завантаження.")
    data = {v: [] for v in config.TERRACLIMATE_VARS}
    lat = lon = None
    for y in years:
        for v in config.TERRACLIMATE_VARS:
            with xr.open_dataset(root / f"terraclimate/{v}_{y}.nc") as ds:
                data[v].append(ds[v].values.astype("float32"))
                if lat is None:
                    lat, lon = ds["lat"].values, ds["lon"].values
    arr = {v: np.stack(a) for v, a in data.items()}   # (рік, 12, y, x)
    return np.array(years), lat, lon, arr


def load_chirps(root: Path, ok: dict):
    import rasterio
    files = sorted(k for k in ok if k.startswith("chirps/"))
    if not files:
        return None
    recs = {}
    lat = lon = None
    for k in files:
        _, y, m = Path(k).stem.split("_")
        with rasterio.open(root / k) as src:
            a = src.read(1)
            if lat is None:
                tr = src.transform
                lat = tr.f + tr.e * (np.arange(src.height) + 0.5)
                lon = tr.c + tr.a * (np.arange(src.width) + 0.5)
        recs[(int(y), int(m))] = a
    years = sorted({y for y, _ in recs})
    arr = np.full((len(years), 12) + next(iter(recs.values())).shape, np.nan, "float32")
    for (y, m), a in recs.items():
        arr[years.index(y), m - 1] = a
    return np.array(years), lat, lon, arr


def load_vhi(root: Path, ok: dict):
    if "vhi/vhi_weekly.csv" not in ok:
        return None
    return pd.read_csv(root / "vhi/vhi_weekly.csv")


def load_edo(root: Path, ok: dict, region: Region):
    import xarray as xr
    out = {}
    for k in sorted(x for x in ok if x.startswith("edo/")):
        y = int(Path(k).stem.split("_")[1])
        with xr.open_dataset(root / k) as ds:
            mask, _, w = grid_masks(region, ds["lat"].values, ds["lon"].values)
            vals = []
            for t in range(ds.sizes["time"]):
                m = pd.Timestamp(ds["time"].values[t]).month
                if m in months_of("main"):
                    vals.append(wmean(ds["smian"].values[t], mask, w))
            if len(vals) == 15:       # 15 декад квітня–серпня
                out[y] = float(np.nanmean(vals))
    return out


def load_era5(root: Path, ok: dict):
    out = {}
    for k in sorted(x for x in ok if x.startswith("era5/era5_")):
        rec = json.loads((root / k).read_text(encoding="utf-8"))
        y = int(Path(k).stem.split("_")[1])
        out[y] = {"time": pd.to_datetime(rec["time"]),
                  "t": np.array(rec["t"], float), "p": np.array(rec["p"], float),
                  "et0": np.array(rec["et0"], float), "points": rec["points"]}
    return out


# --- Основний розрахунок -------------------------------------------------------------

def season_sum(arr: np.ndarray, season: str) -> np.ndarray:
    idx = [m - 1 for m in months_of(season)]
    return arr[:, idx].sum(axis=1)      # NaN, якщо бракує місяця


def compute(root: Path, years_requested: tuple[int, int] | None = None) -> dict:
    root = Path(root)
    man = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if years_requested is None:
        years_requested = tuple(man["years_requested"])
    y1, y2 = years_requested
    norm = (config.NORM_START, config.NORM_END)
    region = load_region(root)
    ok = _manifest_ok(root)
    res_dir = root / "results"
    res_dir.mkdir(exist_ok=True)

    # 1. TerraClimate: основа індексів
    tc_years, lat, lon, tc = load_terraclimate(root, ok)
    mask, ids, w = grid_masks(region, lat, lon)
    tmean = (tc["tmax"] + tc["tmin"]) / 2
    d = tc["ppt"] - tc["pet"]
    spei = {s: ix.standardize_grid(season_sum(d, s), tc_years, norm, "spei") for s in config.SEASONS}
    p_main = season_sum(tc["ppt"], "main")
    spi_tc = ix.standardize_grid(p_main, tc_years, norm, "spi")
    p_year = tc["ppt"].sum(axis=1)
    pet_year = tc["pet"].sum(axis=1)
    t_year = tmean.mean(axis=1)
    ai = ix.aridity_index(p_year, pet_year)
    dm = ix.de_martonne(p_year, t_year)
    is_norm = (tc_years >= norm[0]) & (tc_years <= norm[1])

    rows = {}
    for i, y in enumerate(tc_years):
        r = {"year": int(y), "source_main": "TerraClimate"}
        for s in config.SEASONS:
            r[f"share_{s}"] = wshare(spei[s][i], mask, w, config.DRY_CELL)
        r["share_severe"] = wshare(spei["main"][i], mask, w, config.SEVERE)
        r["share_extreme"] = wshare(spei["main"][i], mask, w, config.EXTREME)
        r["spei_mean"] = wmean(spei["main"][i], mask, w)
        r["spi_tc_mean"] = wmean(spi_tc[i], mask, w)
        r["spi_tc_share"] = wshare(spi_tc[i], mask, w, config.DRY_CELL)
        r["p_season"] = wmean(p_main[i], mask, w)
        r["pet_season"] = wmean(season_sum(tc["pet"], "main")[i], mask, w)
        r["p_year"] = wmean(p_year[i], mask, w)
        r["pet_year"] = wmean(pet_year[i], mask, w)
        r["t_year"] = wmean(t_year[i], mask, w)
        r["ai"] = r["p_year"] / r["pet_year"]
        r["de_martonne"] = r["p_year"] / (r["t_year"] + 10)
        for dd in region.districts:
            sel = ids == dd.number
            r[f"d{dd.number}_share"] = wshare(spei["main"][i], sel, w, config.DRY_CELL)
            r[f"d{dd.number}_spring"] = wshare(spei["spring"][i], sel, w, config.DRY_CELL)
            r[f"d{dd.number}_summer"] = wshare(spei["summer"][i], sel, w, config.DRY_CELL)
        rows[int(y)] = r
    p_norm = float(np.nanmean([rows[int(y)]["p_season"] for y in tc_years[is_norm]]))
    for r in rows.values():
        r["p_anom_pct"] = 100 * (r["p_season"] / p_norm - 1)

    # 2. CHIRPS v3: незалежна перевірка опадів і поточний рік
    ch = load_chirps(root, ok)
    chirps_info = {}
    if ch is not None:
        c_years, c_lat, c_lon, c_arr = ch
        c_mask, c_ids, c_w = grid_masks(region, c_lat, c_lon)
        c_main = season_sum(c_arr, "main")
        c_spi = ix.standardize_grid(c_main, c_years, norm, "spi")
        c_norm_idx = (c_years >= norm[0]) & (c_years <= norm[1])
        c_pmean = np.array([wmean(c_main[i], c_mask, c_w) for i in range(len(c_years))])
        c_pnorm = float(np.nanmean(c_pmean[c_norm_idx]))
        jja = c_arr[:, [5, 6, 7]].sum(axis=1)
        jja_norm_grid = np.nanmean(jja[c_norm_idx], axis=0)
        for i, y in enumerate(c_years):
            r = rows.setdefault(int(y), {"year": int(y)})
            r["chirps_share"] = wshare(c_spi[i], c_mask, c_w, config.DRY_CELL)
            r["chirps_spi_mean"] = wmean(c_spi[i], c_mask, c_w)
            r["chirps_p_season"] = float(c_pmean[i])
            r["chirps_p_anom_pct"] = 100 * (c_pmean[i] / c_pnorm - 1) if np.isfinite(c_pmean[i]) else np.nan
            if np.isfinite(jja[i][c_mask]).all():
                r["chirps_jja_pct"] = 100 * wmean(jja[i], c_mask, c_w) / wmean(jja_norm_grid, c_mask, c_w)
                pct_d = [100 * wmean(jja[i], c_ids == dd.number, c_w) /
                         wmean(jja_norm_grid, c_ids == dd.number, c_w) for dd in region.districts]
                r["chirps_jja_pct_min"] = float(np.nanmin(pct_d))
                r["chirps_jja_pct_max"] = float(np.nanmax(pct_d))
                pct_cells = 100 * jja[i][c_mask] / jja_norm_grid[c_mask]
                r["chirps_jja_cell_p10"] = float(np.nanpercentile(pct_cells, 10))
                r["chirps_jja_cell_p90"] = float(np.nanpercentile(pct_cells, 90))
        chirps_info = {"p_norm": c_pnorm, "years": [int(c_years[0]), int(c_years[-1])]}

    # 3. NOAA VHI: середнє за тижні квітня–серпня (тижні 14–35)
    vhi = load_vhi(root, ok)
    if vhi is not None:
        sel = vhi[(vhi.week >= 14) & (vhi.week <= 35)]
        g = sel.groupby("year")["VHI"].agg(["mean", "count"])
        for y, rr in g.iterrows():
            if rr["count"] >= 18:          # щонайменше 18 із 22 тижнів
                rows.setdefault(int(y), {"year": int(y)})["vhi_mean"] = float(rr["mean"])

    # 4. Copernicus EDO: аномалія вологості ґрунту
    for y, v in load_edo(root, ok, region).items():
        rows.setdefault(int(y), {"year": int(y)})["sma_mean"] = v

    # 5. ERA5: ГТК і SPEI в точках
    era = load_era5(root, ok)
    points = None
    if era:
        e_years = np.array(sorted(era))
        points = era[e_years[0]]["points"]
        npt = len(points)
        dmain = np.full((len(e_years), npt), np.nan)
        pjja = np.full((len(e_years), npt), np.nan)
        for i, y in enumerate(e_years):
            e = era[y]
            mon = e["time"].month.values
            in_main = (mon >= 4) & (mon <= 8)
            complete_main = in_main.sum() == 153
            complete_jja = ((mon >= 6) & (mon <= 8)).sum() == 92
            g_all, g_sp, g_su = [], [], []
            for j in range(npt):
                t, p = e["t"][j], e["p"][j]
                g_all.append(ix.gtk(p, t) if complete_main and (mon == 10).any() else np.nan)
                g_sp.append(ix.gtk(p, t, (mon >= 4) & (mon <= 6)))
                g_su.append(ix.gtk(p, t, (mon >= 7) & (mon <= 8)) if complete_main else np.nan)
                if complete_main:
                    dmain[i, j] = np.nansum(p[in_main]) - np.nansum(e["et0"][j][in_main])
                if complete_jja:
                    pjja[i, j] = np.nansum(p[(mon >= 6) & (mon <= 8)])
            r = rows.setdefault(int(y), {"year": int(y)})
            # ГТК за весь теплий період потребує даних до кінця жовтня
            r["gtk"] = float(np.nanmean(g_all)) if np.isfinite(g_all).any() else np.nan
            r["gtk_spring"] = float(np.nanmean(g_sp)) if np.isfinite(g_sp).any() else np.nan
            r["gtk_summer"] = float(np.nanmean(g_su)) if np.isfinite(g_su).any() else np.nan
            for dd in region.districts:
                vals = [g_all[j] for j in range(npt) if points[j]["district"] == dd.number]
                r[f"d{dd.number}_gtk"] = float(np.nanmean(vals)) if vals and np.isfinite(vals).any() else np.nan
        e_spei = ix.standardize_grid(dmain, e_years, norm, "spei")
        e_norm = (e_years >= norm[0]) & (e_years <= norm[1])
        jja_norm = np.nanmean(pjja[e_norm], axis=0)
        for i, y in enumerate(e_years):
            r = rows[int(y)]
            if np.isfinite(e_spei[i]).any():
                r["era5_share"] = float(np.mean(e_spei[i] <= config.DRY_CELL))
                r["era5_spei_mean"] = float(np.nanmean(e_spei[i]))
            if np.isfinite(pjja[i]).all():
                r["era5_jja_pct"] = float(100 * np.nanmean(pjja[i]) / np.nanmean(jja_norm))
                r["era5_jja_pct_min"] = float(100 * np.nanmin(pjja[i] / jja_norm))
                r["era5_jja_pct_max"] = float(100 * np.nanmax(pjja[i] / jja_norm))

    df = pd.DataFrame(sorted(rows.values(), key=lambda r: r["year"])).set_index("year", drop=False)
    df = df.loc[(df.index >= min(y1, norm[0])) & (df.index <= y2)]
    df = apply_verdicts(df, set(int(y) for y in tc_years), region)
    df = df.loc[(df.index >= y1) & (df.index <= y2)]

    # 6. Підсумки для презентації й методології
    tc_in = [int(y) for y in tc_years if y1 <= y <= y2]
    idx_in = np.array([list(tc_years).index(y) for y in tc_in])
    freq_spring = np.nanmean(spei["spring"][idx_in] <= config.DRY_CELL, axis=0) * 100
    freq_summer = np.nanmean(spei["summer"][idx_in] <= config.DRY_CELL, axis=0) * 100
    freq_spring[~mask] = np.nan
    freq_summer[~mask] = np.nan

    districts = []
    for dd in region.districts:
        sel = ids == dd.number
        col = df.get(f"d{dd.number}_share")
        n_dry = int((col >= config.AREA_SHARE).sum()) if col is not None else 0
        districts.append({
            "number": dd.number, "code": dd.code, "name_uk": dd.name_uk, "name_en": dd.name_en,
            "drought_years": n_dry,
            "drought_years_list": [int(y) for y in df.index if col is not None and col.get(y, 0) >= config.AREA_SHARE],
            "spring_years": int((df.get(f"d{dd.number}_spring") >= config.AREA_SHARE).sum()),
            "summer_years": int((df.get(f"d{dd.number}_summer") >= config.AREA_SHARE).sum()),
            "ai_norm": wmean(np.nanmean(ai[is_norm], axis=0), sel, w),
            "dm_norm": wmean(np.nanmean(dm[is_norm], axis=0), sel, w),
            "p_year_norm": wmean(np.nanmean(p_year[is_norm], axis=0), sel, w),
            "t_year_norm": wmean(np.nanmean(t_year[is_norm], axis=0), sel, w),
            "gtk_norm": _norm_mean(df, f"d{dd.number}_gtk", norm),
            "cells": int(sel.sum()),
        })
    pd.DataFrame(districts).drop(columns=["drought_years_list"]).to_csv(
        res_dir / "districts.csv", index=False, encoding="utf-8-sig")
    df.to_csv(res_dir / "years.csv", index=False, encoding="utf-8-sig")

    np.savez_compressed(res_dir / "grids.npz", lat=lat, lon=lon, mask=mask, ids=ids,
                        years=tc_years, spei_main=spei["main"].astype("float32"),
                        spei_spring=spei["spring"].astype("float32"),
                        spei_summer=spei["summer"].astype("float32"),
                        freq_spring=freq_spring.astype("float32"), freq_summer=freq_summer.astype("float32"),
                        ai_norm=np.nanmean(ai[is_norm], axis=0).astype("float32"),
                        dm_norm=np.nanmean(dm[is_norm], axis=0).astype("float32"))

    summary = build_summary(df, districts, region, tc_years, (y1, y2), mask, w, ai, dm, p_year,
                            t_year, is_norm, chirps_info, man, points)
    summary["yields"] = load_yields(region, df)
    (res_dir / "results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=_js),
                                          encoding="utf-8")
    log.info("Результати: %s", res_dir)
    return summary


def _norm_mean(df, col, norm):
    if col not in df:
        return np.nan
    s = df.loc[(df.index >= norm[0]) & (df.index <= norm[1]), col]
    return float(s.mean()) if s.notna().any() else np.nan


def _js(o):
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o))


# --- Правила висновків -------------------------------------------------------------------

def _flag(v) -> bool:
    return bool(np.isfinite(v) and v >= config.AREA_SHARE)


def confirmations(r: pd.Series) -> list[str]:
    out = []
    if _flag(r.get("chirps_share", np.nan)):
        out.append("CHIRPS")
    v = r.get("vhi_mean", np.nan)
    if np.isfinite(v) and v < config.VHI_DRY:
        out.append("VHI")
    v = r.get("sma_mean", np.nan)
    if np.isfinite(v) and v <= config.SMA_DRY:
        out.append("ґрунт")
    return out


def verdict_for(r: pd.Series, in_main: bool, n_districts: int) -> tuple[str, list[str]]:
    """Повертає (ключ висновку, список підтверджень)."""
    if not in_main:
        c, e = r.get("chirps_share", np.nan), r.get("era5_share", np.nan)
        if not (np.isfinite(c) and np.isfinite(e)):
            return "not_assessed", []
        fc, fe = _flag(c), _flag(e)
        if fc != fe:
            return "not_assessed", []
        return ("prelim_drought" if fc else "prelim_none"), []
    base = _flag(r["share_main"])
    shifted = [_flag(r[f"share_{s}"]) for s in ("early", "late") if np.isfinite(r.get(f"share_{s}", np.nan))]
    conf = confirmations(r)
    if any(f != base for f in shifted):
        return "borderline", conf
    if base:
        return ("drought" if conf else "unconfirmed"), conf
    if any(_flag(r.get(f"d{k}_share", np.nan)) for k in range(1, n_districts + 1)):
        return "local", conf
    return "none", conf


def apply_verdicts(df: pd.DataFrame, main_years: set[int], region: Region) -> pd.DataFrame:
    df = df.copy()
    keys, confs = [], []
    for y, r in df.iterrows():
        k, c = verdict_for(r, int(y) in main_years, len(region.districts))
        keys.append(k)
        confs.append(", ".join(c))
    df["verdict_key"] = keys
    df["verdict"] = [config.VERDICTS[k] for k in keys]
    df["confirmed_by"] = confs
    df["drought_flag"] = df["share_main"].apply(_flag) if "share_main" in df else False
    df["spring_flag"] = df["share_spring"].apply(_flag) if "share_spring" in df else False
    df["summer_flag"] = df["share_summer"].apply(_flag) if "share_summer" in df else False
    return df


DROUGHT_KEYS = ("drought", "unconfirmed", "prelim_drought")


# --- Підсумок ------------------------------------------------------------------------

def build_summary(df, districts, region, tc_years, yr, mask, w, ai, dm, p_year, t_year, is_norm,
                  chirps_info, man, points) -> dict:
    tc_in = [y for y in df.index if y in set(int(t) for t in tc_years)]
    dry = [int(y) for y in df.index if df.at[y, "verdict_key"] in DROUGHT_KEYS]
    dry_main = [int(y) for y in tc_in if df.at[y, "verdict_key"] in ("drought", "unconfirmed")]
    severe_rank = sorted(dry_main, key=lambda y: -df.at[y, "share_main"])
    half = (yr[0] + yr[1]) // 2
    first = [y for y in dry_main if y <= half]
    second = [y for y in dry_main if y > half]
    spring_years = [int(y) for y in tc_in if df.at[y, "spring_flag"]]
    summer_years = [int(y) for y in tc_in if df.at[y, "summer_flag"]]
    ai_norm = wmean(np.nanmean(ai[is_norm], axis=0), mask, w)
    dm_norm = wmean(np.nanmean(dm[is_norm], axis=0), mask, w)
    prelim = [int(y) for y in df.index if df.at[y, "verdict_key"].startswith("prelim")
              or df.at[y, "verdict_key"] == "not_assessed"]
    sources = man.get("summary", {})
    return {
        "region": {"code": region.code, "name_uk": region.name_uk, "name_en": region.name_en,
                   "nominative": region.nominative, "genitive": region.genitive,
                   "locative": region.locative},
        "years": list(yr), "norm": [config.NORM_START, config.NORM_END],
        "tc_last_year": int(max(tc_years)),
        "assessed_years": len(tc_in),
        "drought_years": dry, "drought_years_main": dry_main, "severe_rank": severe_rank,
        "borderline_years": [int(y) for y in df.index if df.at[y, "verdict_key"] == "borderline"],
        "local_years": [int(y) for y in df.index if df.at[y, "verdict_key"] == "local"],
        "unconfirmed_years": [int(y) for y in df.index if df.at[y, "verdict_key"] == "unconfirmed"],
        "prelim_years": prelim,
        "first_half": [yr[0], half], "drought_first_half": first, "drought_second_half": second,
        "spring_years": spring_years, "summer_years": summer_years,
        "ai_norm": ai_norm, "ai_class": ix.ai_class(ai_norm),
        "dm_norm": dm_norm, "dm_class": ix.de_martonne_class(dm_norm),
        "gtk_norm": _norm_mean(df, "gtk", (config.NORM_START, config.NORM_END)),
        "gtk_spring_norm": _norm_mean(df, "gtk_spring", (config.NORM_START, config.NORM_END)),
        "gtk_summer_norm": _norm_mean(df, "gtk_summer", (config.NORM_START, config.NORM_END)),
        "p_year_norm": wmean(np.nanmean(p_year[is_norm], axis=0), mask, w),
        "t_year_norm": wmean(np.nanmean(t_year[is_norm], axis=0), mask, w),
        "p_season_norm": float(df.loc[(df.index >= config.NORM_START) & (df.index <= config.NORM_END),
                                      "p_season"].mean()) if "p_season" in df else np.nan,
        "districts": districts,
        "chirps": chirps_info,
        "era5_points": len(points) if points else 0,
        "cells": int(mask.sum()),
        "source_summary": sources,
        "computed_at": dt.datetime.now().isoformat(timespec="seconds"),
    }


# --- Урожайність (необов'язково, вручну) --------------------------------------------------

def yields_path(region: Region) -> Path:
    return config.INPUTS_DIR / f"yields_{region.slug}.csv"


def load_yields(region: Region, df: pd.DataFrame) -> dict | None:
    """CSV зі стовпцями year,crop,yield (ц/га). Повертає середні в посушливі й інші роки."""
    p = yields_path(region)
    if not p.exists():
        return None
    y = pd.read_csv(p)
    y = y[y["year"].isin(df.index)]
    if y.empty:
        return None
    flags = df["verdict_key"].isin(DROUGHT_KEYS)
    out = []
    for crop, g in y.groupby("crop", sort=False):
        dry = g[g["year"].map(flags).fillna(False).astype(bool)]["yield"]
        wet = g[~g["year"].map(flags).fillna(False).astype(bool)]["yield"]
        if len(dry) and len(wet):
            out.append({"crop": crop, "dry": float(dry.mean()), "other": float(wet.mean()),
                        "n_dry": int(len(dry)), "n_other": int(len(wet)),
                        "loss_pct": float(100 * (1 - dry.mean() / wet.mean()))})
    return {"crops": out, "source": str(p.name)} if out else None


def run(root: Path) -> dict:
    return compute(root)
