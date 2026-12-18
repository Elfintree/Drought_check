"""Завантаження відкритих даних для області в data/<область>_<роки>/.

Кожен файл фіксується в manifest.json разом із результатом перевірки якості.
Повторний запуск пропускає файли, що вже є й пройшли перевірку, і довантажує решту.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import shutil
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import requests

from . import config
from .regions import (Region, era5_points, grid_masks, load_cod_ab, region_from_geojson,
                      region_subset_geojson)

log = logging.getLogger("drought.download")
UA = "drought-check/1.0 (open-data research script)"
RETRY_STATUS = {429, 500, 502, 503, 504}


class Unavailable(Exception):
    """Джерело ще (або вже) не має даних за цей період."""


# --- HTTP із повторними спробами --------------------------------------------------

_session_local = threading.local()


def _session() -> requests.Session:
    s = getattr(_session_local, "s", None)
    if s is None:
        s = requests.Session()
        s.headers["User-Agent"] = UA
        _session_local.s = s
    return s


def fetch(url: str, params: dict | None = None, tries: int = 8, timeout: int = 180,
          base_wait: float = 4.0, sleep=time.sleep) -> requests.Response:
    """GET із повторами на 429/5xx і мережевих помилках; поважає Retry-After."""
    last = None
    for attempt in range(tries):
        try:
            r = _session().get(url, params=params, timeout=timeout)
        except requests.RequestException as e:  # мережевий збій
            last = e
            wait = base_wait * 2 ** attempt
        else:
            if r.status_code == 404:
                raise Unavailable(f"404: {r.url}")
            if r.status_code not in RETRY_STATUS:
                r.raise_for_status()
                return r
            last = requests.HTTPError(f"{r.status_code}: {r.text[:200]}")
            ra = r.headers.get("Retry-After")
            if ra and ra.isdigit():
                wait = float(ra)
            elif r.status_code == 429:
                wait = max(30.0, base_wait * 2 ** attempt)   # хвилинні ліміти
            else:
                wait = base_wait * 2 ** attempt
            if r.status_code == 429 and "Daily" in r.text:
                raise RuntimeError(f"Добовий ліміт запитів вичерпано: {url}")
        wait = min(wait, 300.0)
        log.warning("Спроба %d/%d не вдалася (%s), чекаю %.0f с", attempt + 1, tries, last, wait)
        sleep(wait)
    raise RuntimeError(f"Не вдалося отримати {url}: {last}")


# --- Маніфест ---------------------------------------------------------------------

class Manifest:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.data.setdefault("files", {})
        self.data.setdefault("missing", {})

    def ok(self, rel: str, root: Path) -> bool:
        e = self.data["files"].get(rel)
        return bool(e and e.get("qc", {}).get("ok") and (root / rel).exists())

    def add(self, rel: str, **info):
        with self.lock:
            info["saved_at"] = dt.datetime.now().isoformat(timespec="seconds")
            self.data["files"][rel] = info
            self.data["missing"].pop(rel, None)

    def miss(self, rel: str, reason: str):
        with self.lock:
            self.data["missing"][rel] = reason

    def save(self):
        with self.lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1, default=_jsonable),
                           encoding="utf-8")
            tmp.replace(self.path)


def _jsonable(o):
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, (set, tuple)):
        return list(o)
    raise TypeError(type(o))


# --- Допоміжне -----------------------------------------------------------------------

def region_dir_for(region: Region, y1: int, y2: int) -> Path:
    return config.DATA_DIR / f"{region.slug}_{y1}-{y2}"


def years_to_fetch(y1: int, y2: int) -> list[int]:
    """Запитаний діапазон плюс норма 1991–2020 (без неї індекси не порахувати)."""
    return sorted(set(range(y1, y2 + 1)) | set(range(config.NORM_START, config.NORM_END + 1)))


def _today() -> dt.date:
    return dt.date.today()


def _qc_grid(arr: np.ndarray, mask: np.ndarray, lo: float, hi: float, min_cover=0.95,
             robust: bool = False) -> dict:
    """arr: (t, y, x). Частка валідних клітинок області та діапазон значень."""
    inside = arr[:, mask]
    finite = np.isfinite(inside)
    cover = float(finite.all(axis=0).mean()) if inside.size else 0.0
    vals = inside[finite]
    vmin = float(vals.min()) if vals.size else float("nan")
    vmax = float(vals.max()) if vals.size else float("nan")
    # robust: діапазон перевіряється за 0,5–99,5 перцентилями (поодинокі викиди моделі не бракують файл)
    clo, chi = (np.percentile(vals, [0.5, 99.5]) if robust and vals.size else (vmin, vmax))
    ok = cover >= min_cover and vals.size > 0 and clo >= lo and chi <= hi
    return {"ok": bool(ok), "coverage": round(cover, 4), "min": round(vmin, 3),
            "max": round(vmax, 3), "cells": int(mask.sum())}


# --- 1. Межі ------------------------------------------------------------------------

def ensure_boundaries_zip() -> Path:
    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    z = config.CACHE_DIR / "ukr_admin_boundaries.geojson.zip"
    if not z.exists() or not zipfile.is_zipfile(z):
        log.info("Завантажую межі OCHA COD-AB…")
        r = fetch(config.COD_AB_URL, timeout=600)
        z.write_bytes(r.content)
    return z


def resolve_region(query: str) -> Region:
    adm1, adm2 = load_cod_ab(ensure_boundaries_zip())
    return region_from_geojson(adm1, adm2, query)


def get_boundaries(region: Region, root: Path, man: Manifest):
    b = root / "boundaries"
    b.mkdir(parents=True, exist_ok=True)
    adm1, adm2 = load_cod_ab(ensure_boundaries_zip())
    a1, a2 = region_subset_geojson(adm1, adm2, region.code)
    for name, obj in (("adm1.geojson", a1), ("adm2.geojson", a2)):
        (b / name).write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    qc = {"ok": len(a1["features"]) == 1 and len(a2["features"]) > 0,
          "districts": len(a2["features"]),
          "area_km2": round(_area(region.geom))}
    man.add("boundaries/adm2.geojson", source="OCHA COD-AB", url=config.COD_AB_PAGE, qc=qc)
    man.add("boundaries/adm1.geojson", source="OCHA COD-AB", url=config.COD_AB_PAGE, qc=qc)


def _area(geom) -> float:
    from .regions import union_area_km2
    return union_area_km2(geom)


# --- 2. TerraClimate --------------------------------------------------------------------

def get_terraclimate(region: Region, root: Path, man: Manifest, years, workers=4):
    import xarray as xr
    out = root / "terraclimate"
    out.mkdir(exist_ok=True)
    w, s, e, n = region.bbox
    jobs = []
    for y in years:
        for v in config.TERRACLIMATE_VARS:
            rel = f"terraclimate/{v}_{y}.nc"
            if not man.ok(rel, root):
                jobs.append((y, v, rel))
    lim = {"ppt": (0, 1500), "pet": (0, 500), "tmax": (-40, 55), "tmin": (-50, 40)}

    def one(y, v, rel):
        url = config.TERRACLIMATE_NCSS.format(var=v, year=y)
        params = {"var": v, "north": n, "south": s, "west": w, "east": e, "temporal": "all",
                  "accept": "netcdf"}
        try:
            r = fetch(url, params=params, tries=6)
        except Unavailable:
            man.miss(rel, "рік ще не опубліковано в TerraClimate")
            return
        if len(r.content) < 1000:
            man.miss(rel, "сервер повернув порожню відповідь (рік не опубліковано)")
            return
        path = root / rel
        path.write_bytes(r.content)
        with xr.open_dataset(path) as ds:
            a = ds[v].values.astype(float)
            mask, _, _ = grid_masks(region, ds["lat"].values, ds["lon"].values)
            ntime = ds.sizes["time"]
        qc = _qc_grid(a, mask, *lim[v])
        qc["months"] = int(ntime)
        qc["ok"] = qc["ok"] and ntime == 12
        man.add(rel, source="TerraClimate", url=r.url, bytes=len(r.content), qc=qc)

    _run(jobs, one, workers, "TerraClimate")


# --- 3. CHIRPS v3 -------------------------------------------------------------------------

def _gdal_env():
    import rasterio
    return rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                        CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".cog,.tif",
                        GDAL_HTTP_MAX_RETRY="8", GDAL_HTTP_RETRY_DELAY="5",
                        GDAL_HTTP_TIMEOUT="120", GDAL_HTTP_USERAGENT=UA)


def get_chirps(region: Region, root: Path, man: Manifest, years, workers=2):
    import rasterio
    from rasterio.windows import from_bounds
    out = root / "chirps"
    out.mkdir(exist_ok=True)
    today = _today()
    w, s, e, n = region.bbox
    jobs = []
    for y in years:
        if y < config.CHIRPS_FIRST_YEAR:
            continue
        for m in config.MONTHS_NEEDED:
            if (y, m) >= (today.year, today.month):
                continue  # місяць ще не завершився
            rel = f"chirps/chirps_{y}_{m:02d}.tif"
            if not man.ok(rel, root):
                jobs.append((y, m, rel))

    def one(y, m, rel):
        url = config.CHIRPS_COG.format(year=y, month=m)
        for attempt in range(5):
            try:
                with _gdal_env(), rasterio.open("/vsicurl/" + url) as src:
                    win = from_bounds(w, s, e, n, src.transform).round_offsets().round_lengths()
                    a = src.read(1, window=win).astype("float32")
                    tr = src.window_transform(win)
                    crs = src.crs
                break
            except rasterio.errors.RasterioIOError as ex:
                if "404" in str(ex):
                    man.miss(rel, "місяць ще не опубліковано в CHIRPS v3")
                    return
                time.sleep(10 * (attempt + 1))
        else:
            man.miss(rel, "не вдалося прочитати після 5 спроб")
            return
        a[a < 0] = np.nan
        path = root / rel
        with rasterio.open(path, "w", driver="GTiff", height=a.shape[0], width=a.shape[1], count=1,
                           dtype="float32", crs=crs, transform=tr, nodata=np.nan,
                           compress="deflate") as dst:
            dst.write(a, 1)
        lat = tr.f + tr.e * (np.arange(a.shape[0]) + 0.5)
        lon = tr.c + tr.a * (np.arange(a.shape[1]) + 0.5)
        mask, _, _ = grid_masks(region, lat, lon)
        qc = _qc_grid(a[None], mask, 0, 1500)
        man.add(rel, source="CHIRPS v3", url=url, qc=qc)

    _run(jobs, one, workers, "CHIRPS v3")


# --- 4. NOAA STAR VHI --------------------------------------------------------------------

def get_vhi(region: Region, root: Path, man: Manifest, years):
    rel = "vhi/vhi_weekly.csv"
    path = root / rel
    fresh = path.exists() and (time.time() - path.stat().st_mtime) < 7 * 86400
    if man.ok(rel, root) and (fresh or max(years) < _today().year):
        return
    pid = config.NOAA_PROVINCE.get(region.code)
    if pid is None:
        man.miss(rel, "для області немає провінції NOAA")
        return
    url = config.VHI_URL.format(pid=pid, y1=max(1982, min(years)), y2=max(years))
    r = fetch(url)
    text = r.text
    head = text.split("\n", 1)[0]
    hint = config.NOAA_NAME_HINT[region.code]
    rows = []
    for line in text.splitlines():
        line = re.sub(r"<[^>]+>", "", line).strip().rstrip(",")
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 7 and parts[0].isdigit():
            y, wk = int(parts[0]), int(parts[1])
            vals = [float(p) for p in parts[2:]]
            vals = [np.nan if v == -1 else v for v in vals]
            rows.append((y, wk, *vals))
    path.parent.mkdir(exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("year,week,SMN,SMT,VCI,TCI,VHI\n")
        for row in rows:
            f.write(",".join("" if (isinstance(v, float) and np.isnan(v)) else str(v) for v in row) + "\n")
    vhi = np.array([r_[6] for r_ in rows], float)
    yrs = sorted({r_[0] for r_ in rows if not np.isnan(r_[6])})
    qc = {"ok": hint.lower() in head.lower() and len(yrs) > 20 and np.nanmax(vhi) <= 100,
          "province_header": re.sub(r"<[^>]+>", " ", head)[:120], "years_with_data": len(yrs),
          "first_year": yrs[0] if yrs else None, "last_year": yrs[-1] if yrs else None}
    man.add(rel, source="NOAA STAR VHI", url=url, qc=qc)


# --- 5. Copernicus EDO Soil Moisture Index Anomaly -----------------------------------------

_edo_index: dict | None = None


def _edo_files() -> dict[int, str]:
    global _edo_index
    if _edo_index is None:
        html = fetch(config.EDO_LIST_URL).text
        names = set(re.findall(r'href="(smian_m_eul_(\d{4})0101_\d{8}_t\.nc)"', html))
        _edo_index = {int(y): n for n, y in names}
    return _edo_index


def get_edo(region: Region, root: Path, man: Manifest, years, workers=3):
    out = root / "edo"
    out.mkdir(exist_ok=True)
    jobs = []
    for y in years:
        if y < config.EDO_FIRST_YEAR:
            continue
        rel = f"edo/smia_{y}.nc"
        if man.ok(rel, root) and y < _today().year:
            continue
        jobs.append((y, rel))
    if not jobs:
        return
    files = _edo_files()
    w, s, e, n = region.bbox

    def one(y, rel):
        import fsspec
        import h5py
        import xarray as xr
        if y not in files:
            man.miss(rel, "рік відсутній в архіві EDO")
            return
        url = config.EDO_LIST_URL + files[y]
        last = None
        for attempt in range(5):
            try:
                fs = fsspec.filesystem("http", headers={"User-Agent": UA})
                with fs.open(url, block_size=2 ** 18, cache_type="none") as fh, h5py.File(fh, "r") as h:
                    lat = h["lat"][:]
                    lon = h["lon"][:]
                    tdays = h["time"][:]
                    units = h["time"].attrs["units"].decode()
                    yi = np.where((lat <= n) & (lat >= s))[0]
                    xi = np.where((lon >= w) & (lon <= e))[0]
                    t0, t1 = 6, min(27, len(tdays))       # декади березня–вересня
                    a = h["smian"][t0:t1, yi[0]:yi[-1] + 1, xi[0]:xi[-1] + 1].astype("float32")
                break
            except Exception as ex:  # noqa: BLE001 — мережа/HDF5
                last = ex
                time.sleep(15 * (attempt + 1))
        else:
            man.miss(rel, f"не вдалося прочитати: {last}")
            return
        a[a > 1e19] = np.nan
        base = dt.date.fromisoformat(units.split("since")[1].strip()[:10])
        dates = [base + dt.timedelta(days=int(d)) for d in tdays[t0:t1]]
        ds = xr.Dataset({"smian": (("time", "lat", "lon"), a)},
                        coords={"time": np.array(dates, dtype="datetime64[ns]"),
                                "lat": lat[yi], "lon": lon[xi]})
        ds.to_netcdf(root / rel)
        mask, _, _ = grid_masks(region, lat[yi], lon[xi])
        qc = _qc_grid(a, mask, -10, 10, min_cover=0.9, robust=True)
        qc["dekads"] = len(dates)
        if y < _today().year:
            qc["ok"] = qc["ok"] and len(dates) == 21
        man.add(rel, source="Copernicus EDO SMIA v3.0.2", url=url, qc=qc)

    _run(jobs, one, workers, "EDO SMA")


# --- 6. ERA5 через Open-Meteo ---------------------------------------------------------------

def get_era5(region: Region, root: Path, man: Manifest, years):
    out = root / "era5"
    out.mkdir(exist_ok=True)
    pts = era5_points(region)
    (out / "points.json").write_text(json.dumps(pts, ensure_ascii=False), encoding="utf-8")
    today = _today()
    last_day = today - dt.timedelta(days=7)
    for y in years:
        rel = f"era5/era5_{y}.json"
        start = dt.date(y, 3, 1)
        end = min(dt.date(y, 10, 31), last_day)
        if end < start:
            continue
        if man.ok(rel, root):
            e = man.data["files"][rel]
            if e.get("end") == end.isoformat() and e.get("npoints") == len(pts):
                continue
        params = {"latitude": ",".join(str(p["lat"]) for p in pts),
                  "longitude": ",".join(str(p["lon"]) for p in pts),
                  "start_date": start.isoformat(), "end_date": end.isoformat(),
                  "daily": "temperature_2m_mean,precipitation_sum,et0_fao_evapotranspiration",
                  "models": "era5", "timezone": "Europe/Kyiv"}
        r = fetch(config.OPEN_METEO_URL, params=params, tries=10, base_wait=10)
        js = r.json()
        js = js if isinstance(js, list) else [js]
        rec = {"time": js[0]["daily"]["time"], "points": pts,
               "t": [j["daily"]["temperature_2m_mean"] for j in js],
               "p": [j["daily"]["precipitation_sum"] for j in js],
               "et0": [j["daily"]["et0_fao_evapotranspiration"] for j in js]}
        (root / rel).write_text(json.dumps(rec), encoding="utf-8")
        t = np.array(rec["t"], float)
        p = np.array(rec["p"], float)
        ok = (len(js) == len(pts) and np.isfinite(t).mean() > 0.98 and np.nanmin(p) >= 0
              and -40 < np.nanmin(t) and np.nanmax(t) < 45)
        man.add(rel, source="ERA5 (Open-Meteo)", url=config.OPEN_METEO_URL, end=end.isoformat(),
                npoints=len(pts), qc={"ok": bool(ok), "finite": round(float(np.isfinite(t).mean()), 4),
                                      "days": len(rec["time"])})
        man.save()


# --- Оркестрування ---------------------------------------------------------------------------

def _run(jobs, fn, workers, label):
    if not jobs:
        log.info("%s: усе вже завантажено", label)
        return
    log.info("%s: завантажую %d файлів", label, len(jobs))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(fn, *j): j for j in jobs}
        for i, f in enumerate(as_completed(futs), 1):
            try:
                f.result()
            except Exception as e:  # noqa: BLE001 — фіксуємо й ідемо далі
                log.error("%s %s: %s", label, futs[f], e)
            if i % 20 == 0:
                log.info("%s: %d/%d", label, i, len(jobs))


SOURCES = ("boundaries", "terraclimate", "chirps", "vhi", "edo", "era5")


def download(region_query: str, y1: int, y2: int, sources=SOURCES) -> Path:
    region = resolve_region(region_query)
    root = region_dir_for(region, y1, y2)
    root.mkdir(parents=True, exist_ok=True)
    man = Manifest(root / "manifest.json")
    man.data.update({"region": {"code": region.code, "name_uk": region.name_uk,
                                "name_en": region.name_en, "bbox": region.bbox},
                     "years_requested": [y1, y2], "norm": [config.NORM_START, config.NORM_END]})
    years = years_to_fetch(y1, y2)
    steps = {"boundaries": lambda: get_boundaries(region, root, man),
             "terraclimate": lambda: get_terraclimate(region, root, man, years),
             "chirps": lambda: get_chirps(region, root, man, years),
             "vhi": lambda: get_vhi(region, root, man, years),
             "edo": lambda: get_edo(region, root, man, years),
             "era5": lambda: get_era5(region, root, man, years)}
    for name in sources:
        try:
            steps[name]()
        except Exception as e:  # noqa: BLE001
            log.error("Джерело %s: %s", name, e)
            man.data.setdefault("errors", {})[name] = str(e)
        else:
            man.data.setdefault("errors", {}).pop(name, None)
        man.save()
    summarize(man, root)
    man.save()
    return root


def summarize(man: Manifest, root: Path):
    """Зведення по джерелах: роки з даними, частка файлів, що пройшли перевірку."""
    summ = {}
    for rel, e in man.data["files"].items():
        src = rel.split("/")[0]
        m = re.search(r"_(\d{4})", rel)
        s = summ.setdefault(src, {"files": 0, "qc_ok": 0, "years": set()})
        s["files"] += 1
        s["qc_ok"] += int(bool(e.get("qc", {}).get("ok")))
        if m:
            s["years"].add(int(m.group(1)))
    for src, s in summ.items():
        ys = sorted(s.pop("years"))
        s["first_year"], s["last_year"] = (ys[0], ys[-1]) if ys else (None, None)
    summ["missing_count"] = len(man.data["missing"])
    man.data["summary"] = summ
    for src, s in summ.items():
        if isinstance(s, dict):
            log.info("%-12s файлів %4d, перевірку пройшли %4d, роки %s–%s", src, s["files"],
                     s["qc_ok"], s["first_year"], s["last_year"])


def remove_region_data(root: Path):
    shutil.rmtree(root, ignore_errors=True)
